"""Fetch Whisper models from the Hugging Face Hub, resumable and with stall detection.

huggingface_hub waits forever when a CDN connection stalls or slows to a trickle. That was
measured on Windows in December 2026 and turned the first transcript into an endless hang.
faster-whisper needs only a handful of files, so we download them ourselves: an attempt that
moves less than ``min_bytes`` within ``window_s`` seconds is dropped and resumed with an
HTTP Range request on a fresh connection. Large files are checked against their SHA-256.
"""

from __future__ import annotations

import fnmatch
import hashlib
import http.client
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from . import __version__

# The files faster_whisper.utils.download_model asks the Hub for.
ALLOW_PATTERNS = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*")
MARKER = "reel-lens-complete.json"
USER_AGENT = f"reel-lens-mcp/{__version__}"


class ModelDownloadError(Exception):
    """The model could not be downloaded. The message is meant for the model and the user."""


@dataclass(frozen=True)
class FetchPolicy:
    window_s: float = 15.0
    min_bytes: int = 1024 * 1024
    attempts: int = 12
    chunk: int = 1 << 16


def endpoint() -> str:
    return os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")


def repo_for(model: str) -> str:
    """Map a size like 'small' to its Hub repo, the same way faster-whisper does."""
    if "/" in model:
        return model
    try:
        from faster_whisper.utils import _MODELS

        known = dict(_MODELS)
    except Exception:
        known = {}
    if model in known:
        return known[model]
    if known:
        raise ModelDownloadError(
            f"Unknown Whisper model {model!r}. Use one of {', '.join(sorted(known))} "
            "(REEL_LENS_WHISPER_MODEL)."
        )
    return f"Systran/faster-whisper-{model}"


def model_dir(models_root: Path, repo: str) -> Path:
    return models_root / re.sub(r"[^A-Za-z0-9._-]", "--", repo)


def _log(message: str) -> None:
    print(f"[reel-lens] {message}", file=sys.stderr, flush=True)


def _open(url: str, timeout: float, headers: dict[str, str] | None = None):
    request = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urlopen(request, timeout=timeout)


def _listing(repo: str, timeout: float) -> tuple[str, list[dict]]:
    url = f"{endpoint()}/api/models/{quote(repo)}/revision/main?blobs=true"
    try:
        with _open(url, timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise ModelDownloadError(f"The Whisper model {repo} does not exist on Hugging Face ({exc.code}).") from exc
        raise ModelDownloadError(f"Hugging Face answered {exc.code} for {repo}. Try again later.") from exc
    except (URLError, OSError, ValueError) as exc:
        raise ModelDownloadError(
            f"Could not reach Hugging Face to download the Whisper model ({exc}). "
            "Check the internet connection; after the first download everything runs offline."
        ) from exc
    wanted = [
        s for s in data.get("siblings") or []
        if any(fnmatch.fnmatch(s.get("rfilename", ""), p) for p in ALLOW_PATTERNS)
    ]
    if not any(s["rfilename"] == "model.bin" for s in wanted):
        raise ModelDownloadError(f"{repo} is not a faster-whisper model (no model.bin).")
    return data["sha"], wanted


class _Stalled(Exception):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_file(url: str, dest: Path, size: int | None, sha256: str | None, policy: FetchPolicy) -> None:
    """Download url to dest. Stalled attempts are resumed from the partial file."""
    part = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    for attempt in range(1, policy.attempts + 1):
        have = part.stat().st_size if part.exists() else 0
        if size is not None and have > size:
            part.unlink()
            have = 0
        if size is not None and have == size:
            break
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with _open(url, policy.window_s, headers) as response:
                if have and response.status != 206:
                    have = 0  # the server ignored the Range header, start over
                with part.open("ab" if have else "wb") as out:
                    window_start, window_bytes = time.monotonic(), 0
                    while True:
                        block = response.read1(policy.chunk)
                        if not block:
                            break
                        out.write(block)
                        window_bytes += len(block)
                        now = time.monotonic()
                        if now - window_start >= policy.window_s:
                            if window_bytes < policy.min_bytes:
                                raise _Stalled(f"only {window_bytes} bytes in {now - window_start:.0f} s")
                            window_start, window_bytes = now, 0
            if size is None or part.stat().st_size == size:
                break
            last_error = _Stalled(f"connection closed at {part.stat().st_size} of {size} bytes")
        except HTTPError as exc:
            if exc.code == 416 and size is not None and have >= size:
                break
            last_error = exc
            if exc.code in (401, 403, 404):
                break
        except (_Stalled, URLError, OSError, http.client.HTTPException) as exc:
            last_error = exc
        done = part.stat().st_size if part.exists() else 0
        _log(f"{dest.name}: attempt {attempt} interrupted ({last_error}); resuming at {done / 1e6:.0f} MB")
    else:
        raise ModelDownloadError(
            f"Downloading {dest.name} kept stalling ({last_error}). The connection to Hugging Face is "
            "too slow or keeps dropping. Try again later; the download resumes where it stopped."
        )
    if size is not None and part.stat().st_size != size:
        raise ModelDownloadError(f"Downloading {dest.name} failed ({last_error}). Try again later.")
    if sha256 and _sha256(part) != sha256:
        part.unlink()
        raise ModelDownloadError(f"{dest.name} was corrupted during download and was deleted. Try again.")
    part.replace(dest)


def ensure_model(model: str, models_root: Path, policy: FetchPolicy | None = None) -> Path:
    """Return a local directory with the faster-whisper model, downloading it if needed."""
    local = Path(model).expanduser()
    if local.is_dir():
        return local
    policy = policy or FetchPolicy()
    repo = repo_for(model)
    target = model_dir(models_root, repo)
    if (target / MARKER).is_file():
        return target

    sha, files = _listing(repo, policy.window_s)
    target.mkdir(parents=True, exist_ok=True)
    total = sum(f.get("size") or 0 for f in files)
    _log(f"downloading Whisper model '{model}' ({total / 1e6:.0f} MB) to {target}")
    started = time.monotonic()
    for item in files:
        name = item["rfilename"]
        dest = target / name
        lfs = item.get("lfs") or {}
        size = item.get("size") or lfs.get("size")
        if dest.is_file() and (size is None or dest.stat().st_size == size):
            continue
        url = f"{endpoint()}/{quote(repo)}/resolve/{sha}/{quote(name)}"
        fetch_file(url, dest, size, lfs.get("sha256"), policy)
    (target / MARKER).write_text(json.dumps({"repo": repo, "sha": sha}), encoding="utf-8")
    _log(f"Whisper model '{model}' ready after {time.monotonic() - started:.0f} s")
    return target
