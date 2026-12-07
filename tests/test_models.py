"""Model download against a local fake Hugging Face Hub that stalls on purpose.

Regression for the Windows practice test in December 2026: huggingface_hub hung forever when
the CDN connection stalled, so the first transcript never finished. And for CI in December 2026:
Hugging Face answered 429 and all 12 attempts were spent in 1.6 s without a pause.
"""

import email.message
import email.utils
import hashlib
import http.server
import json
import socket
import threading
import time
from pathlib import Path

import anyio
import pytest

from reel_lens import models
from reel_lens import server as srv

REPO = "Org/tiny-model"
SHA = "0123456789abcdef0123456789abcdef01234567"
MODEL_BIN = bytes(range(256)) * 2048  # 512 KiB
FILES = {
    "config.json": b'{"alignment_heads": []}',
    "model.bin": MODEL_BIN,
    "tokenizer.json": b"{}",
    "vocabulary.txt": b"a\nb\n",
    "README.md": b"not needed",
}
FAST = models.FetchPolicy(window_s=0.5, min_bytes=1000, attempts=4, chunk=4096)


class FakeHub:
    def __init__(self):
        self.requests: list[tuple[str, str | None]] = []
        self.stalls_left = 0
        self.stall_mode = "silent"
        self.corrupt = False
        # Canned answers before the real one, per file name or "listing": (status, headers).
        # A list is used up one answer per request; a tuple is the answer every time.
        self.answers: dict[str, list | tuple] = {}

    def canned(self, key):
        answer = self.answers.get(key)
        if isinstance(answer, list):
            return answer.pop(0) if answer else None
        return answer

    def listing(self):
        siblings = []
        for name, data in FILES.items():
            entry = {"rfilename": name, "size": len(data)}
            if name == "model.bin":
                entry["lfs"] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
            siblings.append(entry)
        return {"sha": SHA, "siblings": siblings}


@pytest.fixture
def hub(monkeypatch):
    state = FakeHub()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):  # noqa: N802
            state.requests.append((self.path, self.headers.get("Range")))
            try:
                prefix = f"/{REPO}/resolve/{SHA}/"
                name = self.path[len(prefix):] if self.path.startswith(prefix) else None
                listing = self.path == f"/api/models/{REPO}/revision/main?blobs=true"
                canned = state.canned("listing" if listing else name)
                if canned:
                    return self._send(canned[0], b"not now", "text/plain", canned[1])
                if listing:
                    return self._send(200, json.dumps(state.listing()).encode(), "application/json")
                if name not in FILES:
                    return self._send(404, b"not found", "text/plain")
                data = FILES[name]
                if state.corrupt and name == "model.bin":
                    data = b"x" * len(data)
                start = 0
                if self.headers.get("Range"):
                    start = int(self.headers["Range"].split("=")[1].rstrip("-"))
                body = data[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if name == "model.bin" and state.stalls_left > 0:
                    state.stalls_left -= 1
                    sent = len(body) // 3
                    self.wfile.write(body[:sent])
                    self.wfile.flush()
                    # Hold the connection for 30 s: silent, or one byte every 0.1 s (never times out).
                    for _ in range(300):
                        time.sleep(0.1)
                        if state.stall_mode == "trickle" and sent < len(body):
                            self.wfile.write(body[sent : sent + 1])
                            self.wfile.flush()
                            sent += 1
                    return
                self.wfile.write(body)
            except (ConnectionError, OSError):
                pass

        def _send(self, code, body, kind, headers=None):
            self.send_response(code)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HF_ENDPOINT", f"http://127.0.0.1:{httpd.server_address[1]}")
    state.httpd = httpd
    yield state
    httpd.shutdown()
    httpd.server_close()


def test_download_writes_only_the_needed_files(hub, tmp_path):
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert path == tmp_path / "Org--tiny-model"
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert (path / "config.json").is_file() and (path / "vocabulary.txt").is_file()
    assert not (path / "README.md").exists()
    assert not list(path.glob("*.part"))
    assert (path / models.MARKER).is_file()


@pytest.mark.parametrize("mode", ["silent", "trickle"])
def test_stalled_download_resumes_instead_of_hanging(hub, tmp_path, mode):
    hub.stalls_left, hub.stall_mode = 2, mode
    started = time.monotonic()
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert time.monotonic() - started < 15
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    ranges = [r for p, r in hub.requests if p.endswith("/model.bin") and r]
    assert ranges, "a stalled attempt must resume with an HTTP Range request"
    assert all(int(r.split("=")[1].rstrip("-")) > 0 for r in ranges)


def test_endless_stall_gives_a_clear_error(hub, tmp_path):
    hub.stalls_left = 99
    policy = models.FetchPolicy(window_s=0.3, min_bytes=10**9, attempts=2, chunk=4096)
    started = time.monotonic()
    with pytest.raises(models.ModelDownloadError, match="kept stalling"):
        models.ensure_model(REPO, tmp_path, policy)
    assert time.monotonic() - started < 15
    assert not (tmp_path / "Org--tiny-model" / models.MARKER).exists()


def test_corrupt_download_is_rejected(hub, tmp_path):
    hub.corrupt = True
    with pytest.raises(models.ModelDownloadError, match="corrupted"):
        models.ensure_model(REPO, tmp_path, FAST)
    folder = tmp_path / "Org--tiny-model"
    assert not (folder / "model.bin").exists() and not (folder / "model.bin.part").exists()


def test_complete_model_needs_no_network(hub, tmp_path, monkeypatch):
    first = models.ensure_model(REPO, tmp_path, FAST)
    monkeypatch.setenv("HF_ENDPOINT", "http://127.0.0.1:9")  # nothing listens there
    assert models.ensure_model(REPO, tmp_path, FAST) == first


def test_unreachable_hub_explains_itself(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_ENDPOINT", "http://127.0.0.1:9")
    with pytest.raises(models.ModelDownloadError, match="internet connection"):
        models.ensure_model(REPO, tmp_path, FAST)


def test_local_model_folder_is_used_as_is(tmp_path):
    assert models.ensure_model(str(tmp_path), tmp_path / "unused") == tmp_path


def test_repo_for():
    assert models.repo_for("small") == "Systran/faster-whisper-small"
    assert models.repo_for("medium") == "Systran/faster-whisper-medium"
    assert models.repo_for("someone/custom-ct2") == "someone/custom-ct2"
    with pytest.raises(models.ModelDownloadError, match="Unknown Whisper model"):
        models.repo_for("gigantic")


def test_model_dir_is_a_safe_folder_name(tmp_path):
    assert models.model_dir(tmp_path, "Systran/faster-whisper-small") == tmp_path / "Systran--faster-whisper-small"
    assert Path(models.model_dir(tmp_path, "a/../b")).parent == tmp_path


@pytest.fixture
def pauses(monkeypatch):
    """Record the pauses instead of waiting."""
    taken: list[float] = []
    monkeypatch.setattr(models, "_sleep", taken.append)
    return taken


def requests_for(hub, name):
    return [p for p, _ in hub.requests if p.endswith("/" + name)]


RATE_LIMITED = {"RateLimit": '"resolvers";r=0;t=20', "RateLimit-Policy": '"fixed window";"resolvers";q=3000;w=300'}


def test_rate_limited_file_waits_as_long_as_the_hub_asks(hub, tmp_path, pauses):
    hub.answers["config.json"] = [(429, {"Retry-After": "7"}), (429, RATE_LIMITED), (503, {})]
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "config.json").read_bytes() == FILES["config.json"]
    assert (path / models.MARKER).is_file()
    # Retry-After 7 s; RateLimit t=20 plus one second; no hint: the backoff (1, 2, then 4 s).
    assert pauses == [7.0, 21.0, 4.0]
    assert len(requests_for(hub, "config.json")) == 4


def test_rate_limited_file_list_waits_too(hub, tmp_path, pauses):
    hub.answers["listing"] = [(429, {"RateLimit": '"api";r=0;t=3'})]
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / models.MARKER).is_file()
    assert pauses == [4.0]


def test_rate_limit_pauses_do_not_use_up_the_attempts(hub, tmp_path, pauses):
    hub.answers["model.bin"] = [(429, {})] * (FAST.attempts + 1)
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert pauses == [1, 2, 4, 8, 16]


def test_endless_rate_limit_gives_up_with_a_clear_message(hub, tmp_path, pauses):
    hub.answers["config.json"] = (429, {"Retry-After": "20"})
    with pytest.raises(models.ModelDownloadError) as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    message = str(caught.value)
    assert "limiting downloads" in message and "HTTP 429" in message
    assert "in about 1 minute;" in message
    assert "stalling" not in message
    assert pauses == [20.0, 20.0, 20.0]  # exactly the 60 s budget; a fourth would pass it
    assert sum(pauses) <= FAST.max_wait_s
    assert len(requests_for(hub, "config.json")) == 4
    assert not (tmp_path / "Org--tiny-model" / models.MARKER).exists()


def test_wait_longer_than_the_budget_gives_up_at_once(hub, tmp_path, pauses):
    hub.answers["listing"] = (429, {"Retry-After": "3600"})
    with pytest.raises(models.ModelDownloadError, match="in about 60 minutes"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert pauses == []
    assert len(hub.requests) == 1


def test_wait_the_budget_covers_is_taken_in_one_pause(hub, tmp_path, pauses):
    hub.answers["config.json"] = [(429, {"Retry-After": "45"})]
    models.ensure_model(REPO, tmp_path, models.FetchPolicy())
    assert pauses == [45.0]  # backoff_max_s caps only our own guesses, not what the Hub asks for


def test_backoff_without_hints_doubles_up_to_its_cap(hub, tmp_path, pauses):
    hub.answers["config.json"] = (503, {})
    policy = models.FetchPolicy(window_s=0.5, min_bytes=1000, attempts=4, chunk=4096,
                                backoff_s=1, backoff_max_s=8, max_wait_s=23)
    with pytest.raises(models.ModelDownloadError, match=r"HTTP 503\).*in a few minutes"):
        models.ensure_model(REPO, tmp_path, policy)
    assert pauses == [1, 2, 4, 8, 8]  # exactly the budget of 23 s; one more would pass it


def test_short_retry_after_still_backs_off(hub, tmp_path, pauses):
    hub.answers["config.json"] = [(429, {"Retry-After": "0"}), (429, {"Retry-After": "1"}), (429, {"Retry-After": "1"})]
    models.ensure_model(REPO, tmp_path, FAST)
    assert pauses == [1, 2, 4]


@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504])
def test_every_not_now_answer_pauses(hub, tmp_path, pauses, code):
    hub.answers["vocabulary.txt"] = [(code, {})]
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "vocabulary.txt").is_file()
    assert pauses == [1.0]


def test_the_budget_counts_for_the_whole_model(hub, tmp_path, pauses):
    hub.answers["listing"] = [(429, {"Retry-After": "40"})]
    hub.answers["config.json"] = [(429, {"Retry-After": "40"})]
    with pytest.raises(models.ModelDownloadError, match="limiting downloads"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert pauses == [40.0]


def test_default_budget_fits_claude_desktop_tool_calls(hub, tmp_path, pauses):
    """Claude Desktop ends a tool call after 180 s (Chat and Cowork, unless mcpToolTimeoutSec is
    set), and progress messages don't extend it. A six-minute wait cost the frames along with the
    transcript (independent review of #27). The download, the frames and the transcript need room."""
    policy = models.FetchPolicy()
    assert policy.max_wait_s <= 60
    assert policy.backoff_max_s <= policy.max_wait_s
    hub.answers["listing"] = (429, {"RateLimit": '"api";r=0;t=200'})  # within the Hub's 300 s window
    started = time.monotonic()
    with pytest.raises(models.ModelDownloadError, match="in about 4 minutes"):
        models.ensure_model(REPO, tmp_path, policy)
    assert pauses == []
    assert time.monotonic() - started < 5


def test_partial_download_resumes_after_a_rate_limit(hub, tmp_path, pauses):
    folder = tmp_path / "Org--tiny-model"
    folder.mkdir()
    (folder / "model.bin.part").write_bytes(MODEL_BIN[:100_000])
    hub.answers["model.bin"] = [(429, {"Retry-After": "2"})]
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert pauses == [2.0]
    ranges = [r for p, r in hub.requests if p.endswith("/model.bin")]
    assert ranges == ["bytes=100000-", "bytes=100000-"]


def test_refused_file_gives_a_clear_error(hub, tmp_path, pauses):
    """A 404 for one file used to end in FileNotFoundError for the missing .part file."""
    hub.answers["tokenizer.json"] = (404, {})
    with pytest.raises(models.ModelDownloadError, match=r"refused to send tokenizer.json .*HTTP 404"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert pauses == []
    assert len(requests_for(hub, "tokenizer.json")) == 1


def headers(**values):
    message = email.message.Message()
    for key, value in values.items():
        message[key.replace("_", "-")] = value
    return message


def test_server_wait_reads_retry_after_and_ratelimit():
    assert models.server_wait(headers(Retry_After="120")) == 120
    soon = email.utils.formatdate(time.time() + 90, usegmt=True)  # "... GMT", the usual form
    assert 85 <= models.server_wait(headers(Retry_After=soon)) <= 91
    past = email.utils.formatdate(time.time() - 600)  # "-0000": a date without a time zone
    assert models.server_wait(headers(Retry_After=past)) == 0
    assert models.server_wait(headers(RateLimit='"resolvers";r=0;t=55')) == 56
    assert models.server_wait(headers(RateLimit='"api";r=12;t=55')) is None  # requests left: not the reason
    assert models.server_wait(headers(RateLimit='"api";r=0;t=5, "resolvers";r=0;t=40')) == 41
    assert models.server_wait(headers(Retry_After="soon")) is None
    assert models.server_wait(headers()) is None
    assert models.server_wait(None) is None


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs time.tzset to switch the time zone")
def test_retry_after_date_without_zone_is_utc(monkeypatch):
    """A date marked -0000 is UTC, also on a computer that runs on another time zone."""
    for zone in ("Europe/Berlin", "Asia/Tokyo", "America/New_York"):
        # A context of its own: monkeypatch.undo() would also undo the autouse offline guard.
        with monkeypatch.context() as patch:
            patch.setenv("TZ", zone)
            time.tzset()
            try:
                soon = email.utils.formatdate(time.time() + 90)  # localtime=False writes "-0000"
                assert soon.endswith("-0000")
                assert 85 <= models.server_wait(headers(Retry_After=soon)) <= 91, zone
            finally:
                patch.undo()
                time.tzset()
    # The autouse offline guard from conftest must still be on (monkeypatch.undo() removed it).
    assert "Guard" in socket.socket.connect.__qualname__, socket.socket.connect.__qualname__


def test_rate_limit_reaches_the_model_with_frames(hub, tmp_path, pauses, clip, cache_env, monkeypatch):
    """The first transcript under a rate limit: frames still come, and the note says what to do."""
    hub.answers["config.json"] = (429, {"RateLimit": '"resolvers";r=0;t=239'})
    monkeypatch.setenv("REEL_LENS_WHISPER_MODEL", REPO)
    result = anyio.run(srv.server.call_tool, "watch_file", {"path": str(clip), "frames": 2})
    assert not result.is_error
    report = result.content[0].text
    assert "Transcript: failed (Hugging Face is limiting downloads" in report
    assert "Try again in about 4 minutes" in report
    assert "Frames and caption are still below" in report
    assert sum(1 for block in result.content if block.type == "image") == 2


@pytest.mark.integration
@pytest.mark.skipif(__import__("os").environ.get("REEL_LENS_INTEGRATION") != "1", reason="set REEL_LENS_INTEGRATION=1")
def test_temporary_measure_pinned_files(capsys):
    """TEMPORARY, removed in the next commit: Hugging Face can't be reached from the container that
    builds this change, so CI measures what the fixed file list will hold. For every repo faster-whisper
    knows: the revision of main, and for each file the model needs its size and SHA-256. LFS files
    take the SHA-256 the Hub publishes; regular files are downloaded, checked against size and git
    blob id, and hashed here."""
    import fnmatch
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from faster_whisper.utils import _MODELS

    def get(url):
        for _ in range(8):
            try:
                with urlopen(Request(url, headers={"User-Agent": models.USER_AGENT}), timeout=60) as r:
                    return r.read()
            except HTTPError as exc:
                if exc.code not in models.RETRY_LATER:
                    raise
                time.sleep(min(120.0, models.server_wait(exc.headers) or 10.0))
        raise RuntimeError(f"gave up on {url}")

    pins = {}
    for repo in sorted(set(_MODELS.values())):
        data = json.loads(get(f"https://huggingface.co/api/models/{repo}/revision/main?blobs=true"))
        sha = data["sha"]
        files = []
        for s in data["siblings"]:
            name = s["rfilename"]
            if not any(fnmatch.fnmatch(name, p) for p in models.ALLOW_PATTERNS):
                continue
            size = s["size"]
            lfs = s.get("lfs")
            if lfs:
                assert lfs["size"] == size
                digest = lfs["sha256"]
            else:
                body = get(f"https://huggingface.co/{repo}/resolve/{sha}/{name}")
                assert len(body) == size, (repo, name)
                blob = hashlib.sha1(b"blob %d\0" % len(body) + body).hexdigest()
                assert blob == s["blobId"], (repo, name)
                digest = hashlib.sha256(body).hexdigest()
            files.append([name, size, digest, s["blobId"], bool(lfs)])
        pins[repo] = {"sha": sha, "files": files}
    with capsys.disabled():
        print("\nPINS-BEGIN " + json.dumps(pins, sort_keys=True) + " PINS-END")
