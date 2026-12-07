"""Fetch Whisper models from the Hugging Face Hub, resumable and with stall detection.

huggingface_hub waits forever when a CDN connection stalls or slows to a trickle. That was
measured on Windows in December 2026 and turned the first transcript into an endless hang.
faster-whisper needs only a handful of files, so we download them ourselves: an attempt that
moves less than ``min_bytes`` within ``window_s`` seconds is dropped and resumed with an
HTTP Range request on a fresh connection. Large files are checked against their SHA-256.

When the Hub says "not now" (HTTP 429 rate limit, or a temporary 5xx), we pause before the next
try: as long as it asks for, else 1, 2, 4 ... seconds, within one time budget per model. Retrying at
once only used up the attempts in under two seconds (seen in CI in December 2026). The budget is
short on purpose: a tool call has to answer within the client's limit (Claude Desktop: 180 s), and
a note with the frames beats a timeout without them.
"""

from __future__ import annotations

import fnmatch
import hashlib
import http.client
import json
import math
import os
import re
import time
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from . import __version__
from .log import log

# The files faster_whisper.utils.download_model asks the Hub for.
ALLOW_PATTERNS = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*")
MARKER = "reel-lens-complete.json"
USER_AGENT = f"reel-lens-mcp/{__version__}"
# Answers that mean "not now": worth another try after a pause.
RETRY_LATER = frozenset({408, 429, 500, 502, 503, 504})
# Answers that won't change on another try.
REFUSED = frozenset({401, 403, 404})

_sleep = time.sleep  # tests replace it to record the pauses instead of waiting


class ModelDownloadError(Exception):
    """The model could not be downloaded. The message is meant for the model and the user."""


@dataclass(frozen=True)
class FetchPolicy:
    window_s: float = 15.0
    min_bytes: int = 1024 * 1024
    attempts: int = 12
    chunk: int = 1 << 16
    # Pauses after "not now" answers: what the Hub asks for, at least backoff_s * 2**n, at most
    # backoff_max_s unless the Hub asks for more, and max_wait_s in total per model. A wait the
    # budget can't cover ends the download at once, with a note saying when to try again.
    # 60 s leave the model download, frames and transcript room within Claude Desktop's 180 s
    # tool-call limit (Chat and Cowork, unless mcpToolTimeoutSec is set); Hugging Face's
    # rate-limit window is 300 s, so many 429s name a longer wait and end at once.
    backoff_s: float = 1.0
    backoff_max_s: float = 30.0
    max_wait_s: float = 60.0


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


def _open(url: str, timeout: float, headers: dict[str, str] | None = None):
    request = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urlopen(request, timeout=timeout)


def server_wait(headers) -> float | None:
    """Seconds the server asks us to wait, or None when it names no time.

    Reads Retry-After (seconds or an HTTP date) and Hugging Face's RateLimit header (IETF draft 9),
    e.g. '"resolvers";r=0;t=55': no requests left in that bucket, reset in 55 s. We wait one second
    more than t, because t counts whole seconds.
    """
    if headers is None:
        return None
    retry_after = (headers.get("Retry-After") or "").strip()
    if retry_after.isdigit():
        return float(retry_after)
    if retry_after:
        try:
            when = parsedate_to_datetime(retry_after)
        except (TypeError, ValueError):
            when = None
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, when.timestamp() - time.time())
    waits = []
    for item in (headers.get("RateLimit") or "").split(","):
        left = re.search(r";\s*r=(\d+)", item)
        reset = re.search(r";\s*t=(\d+)", item)
        if left and reset and int(left.group(1)) == 0:
            waits.append(int(reset.group(1)) + 1)
    return float(max(waits)) if waits else None


def _not_now_message(code: int, asked: float | None) -> str:
    if asked:
        minutes = max(1, math.ceil(asked / 60))
        when = f"in about {minutes} minute{'s' if minutes > 1 else ''}"
    else:
        when = "in a few minutes"
    if code == 429:
        return (
            "Hugging Face is limiting downloads from this internet connection right now (HTTP 429 Too Many "
            f"Requests), so the Whisper model could not be downloaded. Try again {when}; files already "
            "downloaded are kept. Shared connections (office, university, VPN, CI) reach the limit sooner."
        )
    return (
        f"Hugging Face is not answering normally right now (HTTP {code}), so the Whisper model could not "
        f"be downloaded. Try again {when}; files already downloaded are kept."
    )


class _Patience:
    """Pauses before the next try after a "not now" answer, within one time budget per model."""

    def __init__(self, policy: FetchPolicy) -> None:
        self.policy = policy
        self.waited = 0.0
        self.pauses = 0

    def wait(self, exc: HTTPError, what: str) -> None:
        """Sleep as long as the server asks (at least the backoff), or raise when the budget is spent."""
        asked = server_wait(exc.headers)
        backoff = min(self.policy.backoff_s * 2**self.pauses, self.policy.backoff_max_s)
        delay = max(asked or 0.0, backoff)
        if self.waited + delay > self.policy.max_wait_s:
            raise ModelDownloadError(_not_now_message(exc.code, asked)) from exc
        log(f"{what}: Hugging Face answered {exc.code} ({exc.reason}); trying again in {delay:.0f} s")
        _sleep(delay)
        self.pauses += 1
        self.waited += delay


def _listing(repo: str, timeout: float, patience: _Patience) -> tuple[str, list[dict]]:
    url = f"{endpoint()}/api/models/{quote(repo)}/revision/main?blobs=true"
    while True:
        try:
            with _open(url, timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            break
        except HTTPError as exc:
            if exc.code in REFUSED:
                raise ModelDownloadError(
                    f"The Whisper model {repo} does not exist on Hugging Face ({exc.code})."
                ) from exc
            if exc.code in RETRY_LATER:
                patience.wait(exc, f"{repo} file list")
                continue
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


def fetch_file(
    url: str,
    dest: Path,
    size: int | None,
    sha256: str | None,
    policy: FetchPolicy,
    patience: _Patience | None = None,
) -> None:
    """Download url to dest. Stalled attempts are resumed from the partial file.

    "Not now" answers (429, 5xx) don't count as attempts; they pause, within the patience budget.
    """
    patience = patience or _Patience(policy)
    part = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    attempt = 0
    while True:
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
            if exc.code in REFUSED:
                raise ModelDownloadError(
                    f"Hugging Face refused to send {dest.name} of the Whisper model (HTTP {exc.code}). "
                    "Check REEL_LENS_WHISPER_MODEL or try again later."
                ) from exc
            if exc.code in RETRY_LATER:
                patience.wait(exc, dest.name)
                continue
            last_error = exc
        except (_Stalled, URLError, OSError, http.client.HTTPException) as exc:
            last_error = exc
        attempt += 1
        done = part.stat().st_size if part.exists() else 0
        log(f"{dest.name}: attempt {attempt} interrupted ({last_error}); resuming at {done / 1e6:.0f} MB")
        if attempt >= policy.attempts:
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

    patience = _Patience(policy)
    sha, files = _listing(repo, policy.window_s, patience)
    target.mkdir(parents=True, exist_ok=True)
    total = sum(f.get("size") or 0 for f in files)
    log(f"downloading Whisper model '{model}' ({total / 1e6:.0f} MB) to {target}")
    started = time.monotonic()
    for item in files:
        name = item["rfilename"]
        dest = target / name
        lfs = item.get("lfs") or {}
        size = item.get("size") or lfs.get("size")
        if dest.is_file() and (size is None or dest.stat().st_size == size):
            continue
        url = f"{endpoint()}/{quote(repo)}/resolve/{sha}/{quote(name)}"
        fetch_file(url, dest, size, lfs.get("sha256"), policy, patience)
    (target / MARKER).write_text(json.dumps({"repo": repo, "sha": sha}), encoding="utf-8")
    log(f"Whisper model '{model}' ready after {time.monotonic() - started:.0f} s")
    return target
