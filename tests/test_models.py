"""Model download against a local fake Hugging Face Hub that stalls on purpose.

Regression for the Windows practice test in December 2026: huggingface_hub hung forever when
the CDN connection stalled, so the first transcript never finished. And for CI in December 2026:
Hugging Face answered 429 and all 12 attempts were spent in 1.6 s without a pause.
"""

import email.message
import email.utils
import fnmatch
import hashlib
import http.server
import json
import math
import re
import socket
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit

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
        self.corrupt_files: set[str] = set()  # served with every byte replaced, same length
        self.auth: list[tuple[str, str | None]] = []  # (path, Authorization header) per request
        self.header_names: list[list[str]] = []
        self.reject_tokens = False  # answer 401 to every request that carries a token
        self.redirects: dict[str, str] = {}  # file name -> Location of a 302
        self.extra: dict[str, bytes] = {}  # file name -> bytes sent after the real file, in the same answer
        # Canned answers before the real one, per file name or "listing": (status, headers[, reason]).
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
            state.auth.append((self.path, self.headers.get("Authorization")))
            state.header_names.append([key.lower() for key in self.headers.keys()])
            try:
                prefix = f"/{REPO}/resolve/{SHA}/"
                name = self.path[len(prefix):].split("?")[0] if self.path.startswith(prefix) else None
                listing = self.path == f"/api/models/{REPO}/revision/main?blobs=true"
                if state.reject_tokens and self.headers.get("Authorization"):
                    return self._send(401, b"Invalid credentials in Authorization header", "text/plain")
                if name in state.redirects and "?" not in self.path:
                    return self._send(302, b"", "text/plain", {"Location": state.redirects[name]})
                canned = state.canned("listing" if listing else name)
                if canned:
                    return self._send(canned[0], b"not now", "text/plain", *canned[1:])
                if listing:
                    return self._send(200, json.dumps(state.listing()).encode(), "application/json")
                if name not in FILES:
                    return self._send(404, b"not found", "text/plain")
                data = FILES[name] + state.extra.get(name, b"")
                if (state.corrupt and name == "model.bin") or name in state.corrupt_files:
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

        def _send(self, code, body, kind, headers=None, reason=None):
            self.send_response(code, reason)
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



# The fixed file list (plan item 5 A): known models need no call to the Hub's API, whose limit is
# lower than the one for file downloads (500 against 3,000 requests per 5 minutes without an account).


def pin_fake_repo(monkeypatch, files=None):
    """Pin the fake repo the way PINNED pins the real ones: revision, then name, size and SHA-256."""
    files = files or {name: data for name, data in FILES.items() if name != "README.md"}
    entry = (SHA, tuple((name, len(data), hashlib.sha256(data).hexdigest()) for name, data in files.items()))
    monkeypatch.setitem(models.PINNED, REPO, entry)


def test_pinned_model_downloads_without_the_api(hub, tmp_path, monkeypatch):
    pin_fake_repo(monkeypatch)
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert (path / "tokenizer.json").read_bytes() == FILES["tokenizer.json"]
    assert not (path / "README.md").exists()
    assert not [p for p, _ in hub.requests if p.startswith("/api/")], hub.requests
    assert json.loads((path / models.MARKER).read_text())["sha"] == SHA


def test_pinned_model_ignores_a_rate_limited_api(hub, tmp_path, monkeypatch, pauses):
    """With the file list in the code, a rate limit on the API alone doesn't matter any more."""
    pin_fake_repo(monkeypatch)
    hub.answers["listing"] = (429, {"Retry-After": "3600"})
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / models.MARKER).is_file()
    assert pauses == []


def test_pinned_small_files_are_checked_too(hub, tmp_path, monkeypatch):
    """Before, only files stored with Git LFS had a SHA-256; config and tokenizer went unchecked."""
    pin_fake_repo(monkeypatch)
    hub.corrupt_files = {"tokenizer.json"}
    with pytest.raises(models.ModelDownloadError, match="tokenizer.json was corrupted"):
        models.ensure_model(REPO, tmp_path, FAST)
    folder = tmp_path / "Org--tiny-model"
    assert not (folder / "tokenizer.json").exists() and not (folder / "tokenizer.json.part").exists()
    assert not (folder / models.MARKER).exists()


def test_unpinned_repo_still_reads_the_file_list(hub, tmp_path):
    """Any other faster-whisper model on the Hub (REEL_LENS_WHISPER_MODEL=org/name) works as before."""
    assert REPO not in models.PINNED
    models.ensure_model(REPO, tmp_path, FAST)
    assert hub.requests[0][0] == f"/api/models/{REPO}/revision/main?blobs=true"


@pytest.mark.parametrize("name", ["config.json", "model.bin"])
def test_file_already_in_the_folder_is_checked_against_the_pinned_hash(hub, tmp_path, monkeypatch, name):
    """A file left in the model folder (by an older reel-lens that checked only model.bin, an interrupted
    run or anything else) used to be taken on its size alone, and the folder was then marked ready."""
    pin_fake_repo(monkeypatch)
    folder = models.model_dir(tmp_path, REPO)
    folder.mkdir(parents=True)
    (folder / name).write_bytes(b"x" * len(FILES[name]))  # the right size, other bytes
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / name).read_bytes() == FILES[name]
    assert len(requests_for(hub, name)) == 1


def test_right_file_already_in_the_folder_is_not_downloaded_again(hub, tmp_path, monkeypatch):
    pin_fake_repo(monkeypatch)
    folder = models.model_dir(tmp_path, REPO)
    folder.mkdir(parents=True)
    (folder / "model.bin").write_bytes(MODEL_BIN)
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / models.MARKER).is_file()
    assert requests_for(hub, "model.bin") == []


def test_file_of_another_size_is_downloaded_again_without_a_hash(hub, tmp_path):
    """The API lists a SHA-256 only for LFS files; for the others the size is the only check."""
    folder = models.model_dir(tmp_path, REPO)
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(b"{}")
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "config.json").read_bytes() == FILES["config.json"]


def test_pinned_size_restarts_an_overlong_partial_file(hub, tmp_path, monkeypatch):
    """Only the pinned size tells a leftover .part that is too long from a finished one."""
    pin_fake_repo(monkeypatch)
    folder = models.model_dir(tmp_path, REPO)
    folder.mkdir(parents=True)
    (folder / "model.bin.part").write_bytes(MODEL_BIN + b"leftover")
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN


def test_download_stops_at_the_known_size(hub, tmp_path, monkeypatch):
    """A server that sends more than the file's size used to fill the disk until it stopped."""
    pin_fake_repo(monkeypatch)
    hub.extra["model.bin"] = b"y" * 300_000
    with pytest.raises(models.ModelDownloadError, match=r"more than the 524288 bytes model.bin should have"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert len(requests_for(hub, "model.bin")) == 1  # no point asking again
    folder = models.model_dir(tmp_path, REPO)
    assert not (folder / "model.bin.part").exists() and not (folder / "model.bin").exists()


def test_download_stops_at_one_byte_too_many(hub, tmp_path, monkeypatch):
    """The limit is the file's size itself, not the size plus a block (P2 mutant R09: one chunk of slack
    let a 1-byte overrun through, and the download was then retried until it 'kept stalling')."""
    pin_fake_repo(monkeypatch)
    hub.extra["model.bin"] = b"y"
    with pytest.raises(models.ModelDownloadError, match=r"more than the 524288 bytes model.bin should have"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert len(requests_for(hub, "model.bin")) == 1


def test_download_stops_at_the_known_size_when_resuming(hub, tmp_path, monkeypatch):
    """Bytes already in the .part file count toward the size (P2 mutant R10: counting only the bytes of
    the resumed answer let it overrun, and a second request was needed to notice)."""
    pin_fake_repo(monkeypatch)
    folder = models.model_dir(tmp_path, REPO)
    folder.mkdir(parents=True)
    (folder / "model.bin.part").write_bytes(MODEL_BIN[:400_000])
    hub.extra["model.bin"] = b"y" * 100
    with pytest.raises(models.ModelDownloadError, match=r"more than the 524288 bytes model.bin should have"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert [r for p, r in hub.requests if p.endswith("/model.bin")] == ["bytes=400000-"]
    assert not (folder / "model.bin.part").exists()


@pytest.mark.parametrize(
    "name",
    ["vocabulary./../../../escape.txt", "vocabulary.json\\..\\..\\escape.txt", "vocabulary.txt:stream", None],
)
def test_file_list_names_that_leave_the_model_folder_are_skipped(hub, tmp_path, monkeypatch, name):
    """The API's file list of an unpinned repo matches vocabulary.* by pattern; '*' also matches path
    separators, and Windows resolves '..' in such a name before it opens the file. A missing name (None)
    gave a TypeError instead of a message."""
    extra = {"rfilename": name, "size": 3}
    listing = hub.listing
    monkeypatch.setattr(hub, "listing", lambda: {**listing(), "siblings": listing()["siblings"] + [extra]})
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / models.MARKER).is_file()
    assert not [p for p, _ in hub.requests if "escape" in p or "stream" in p], hub.requests
    assert sorted(p.name for p in tmp_path.rglob("*")) == sorted(
        ["Org--tiny-model", models.MARKER, "config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
    )


def test_every_model_faster_whisper_knows_is_pinned():
    """If this fails after a faster-whisper update, pin the new repos: revision of main, and for each
    needed file its size and SHA-256 (the Hub lists it for LFS files; hash the others yourself)."""
    from faster_whisper.utils import _MODELS

    missing = sorted({repo for repo in _MODELS.values() if repo not in models.PINNED})
    assert not missing, missing
    assert models.repo_for("small") in models.PINNED  # the default model
    for repo, (revision, files) in models.PINNED.items():
        assert re.fullmatch(r"[0-9a-f]{40}", revision), repo
        names = [name for name, _, _ in files]
        assert len(names) == len(set(names)), repo
        assert {"config.json", "model.bin", "tokenizer.json"} <= set(names), repo
        assert any(name.startswith("vocabulary.") for name in names), repo
        for name, size, digest in files:
            assert any(fnmatch.fnmatch(name, pattern) for pattern in models.ALLOW_PATTERNS), (repo, name)
            assert isinstance(size, int) and size > 0, (repo, name)
            assert re.fullmatch(r"[0-9a-f]{64}", digest), (repo, name)


# HF_TOKEN (plan item 5 D): sent to the Hub for its higher limits, never to another host, never shown.

TOKEN = "test-token-1234567890-not-a-secret"


@pytest.fixture
def cdn(monkeypatch):
    """A second server on another port, like the CDN the Hub redirects large files to."""
    seen: list[tuple[str, str | None]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):  # noqa: N802
            seen.append((self.path, self.headers.get("Authorization")))
            if httpd.refuse:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            data = FILES[self.path.rsplit("/", 1)[-1]]
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    httpd.seen = seen
    httpd.refuse = False
    httpd.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_hf_token_goes_to_the_hub_and_not_to_redirect_targets(hub, cdn, tmp_path, monkeypatch, capfd):
    """urllib copies every header to wherever a redirect points, so the token used to reach other hosts."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    pin_fake_repo(monkeypatch)
    hub.redirects["model.bin"] = f"{cdn.url}/blobs/model.bin"  # another host: a CDN
    hub.redirects["config.json"] = f"/{REPO}/resolve/{SHA}/config.json?moved=1"  # same host
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert hub.auth and all(value == f"Bearer {TOKEN}" for _, value in hub.auth), hub.auth
    assert any(p.endswith("config.json?moved=1") for p, _ in hub.auth)  # kept on the same host
    assert cdn.seen == [("/blobs/model.bin", None)]
    assert TOKEN not in capfd.readouterr().err


def test_without_hf_token_no_authorization_is_sent(hub, tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    models.ensure_model(REPO, tmp_path, FAST)
    assert hub.auth and all(value is None for _, value in hub.auth)


@pytest.mark.parametrize("pinned", [False, True], ids=["file-list-refused", "file-refused"])
def test_rejected_hf_token_is_dropped_and_the_download_goes_on(hub, tmp_path, monkeypatch, capfd, pinned):
    """A stale HF_TOKEN set for other tools must not stop reel-lens: public models need no token."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    if pinned:
        pin_fake_repo(monkeypatch)
    hub.reject_tokens = True
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert hub.auth[0][1] == f"Bearer {TOKEN}"
    assert len(hub.auth) > 2 and all(value is None for _, value in hub.auth[1:])  # one refusal, then without
    err = capfd.readouterr().err
    assert "HF_TOKEN" in err and "401" in err and TOKEN not in err


@pytest.mark.parametrize("value", ["  ", f"{TOKEN}\r\nX-Injected: 1", f"two {TOKEN}", "tök"])
def test_hf_token_that_cannot_be_a_token_is_not_sent(hub, tmp_path, monkeypatch, capfd, value):
    """A line break would end the header and start another one; the token must not leak into errors."""
    monkeypatch.setenv("HF_TOKEN", value)
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / models.MARKER).is_file()
    assert all(auth is None for _, auth in hub.auth)
    assert not any("x-injected" in names for names in hub.header_names)
    assert TOKEN not in capfd.readouterr().err


def test_hf_token_never_appears_in_error_messages(hub, tmp_path, monkeypatch, pauses, capfd):
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    hub.answers["config.json"] = (429, {"Retry-After": "20"})
    with pytest.raises(models.ModelDownloadError) as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    assert TOKEN not in str(caught.value) and TOKEN not in repr(caught.value.__cause__)
    assert TOKEN not in capfd.readouterr().err


def test_refusal_by_a_redirect_target_keeps_the_token(hub, cdn, tmp_path, monkeypatch, capfd):
    """The CDN never gets the token, so its 403 says nothing about it; the token used to be dropped."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    pin_fake_repo(monkeypatch)
    hub.redirects["model.bin"] = f"{cdn.url}/blobs/model.bin"
    cdn.refuse = True
    with pytest.raises(models.ModelDownloadError, match=r"refused to send model.bin .*HTTP 403"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert all(value == f"Bearer {TOKEN}" for _, value in hub.auth), hub.auth
    assert cdn.seen == [("/blobs/model.bin", None)]
    assert "did not accept HF_TOKEN" not in capfd.readouterr().err


def test_hf_token_echoed_by_the_hub_is_hidden(hub, tmp_path, monkeypatch, capfd):
    """A server that got the token and puts it into its answer must not bring it into a message: the
    message reaches the tool result, and with it the chat."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    hub.answers["config.json"] = (418, {}, f"Echo Bearer {TOKEN}")
    with pytest.raises(models.ModelDownloadError, match="Echo Bearer <HF_TOKEN>") as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    assert TOKEN not in str(caught.value)
    err = capfd.readouterr().err
    assert "Echo Bearer <HF_TOKEN>" in err and TOKEN not in err


def test_hf_token_echoed_in_a_rate_limit_is_hidden_in_the_log(hub, tmp_path, monkeypatch, pauses, capfd):
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    hub.answers["config.json"] = [(429, {"Retry-After": "1"}, f"Echo Bearer {TOKEN}")]
    models.ensure_model(REPO, tmp_path, FAST)
    err = capfd.readouterr().err
    assert "answered 429 (Echo Bearer <HF_TOKEN>)" in err and TOKEN not in err


def test_hf_token_with_spaces_around_it_is_hidden_too(hub, tmp_path, monkeypatch, capfd):
    """hf_token() strips the value before it is sent, so the stripped value is what a server can echo
    (P2 mutant R24: _hide_token without strip() let it through)."""
    monkeypatch.setenv("HF_TOKEN", f"  {TOKEN}\n")
    hub.answers["config.json"] = (418, {}, f"Echo Bearer {TOKEN}")
    with pytest.raises(models.ModelDownloadError) as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    assert hub.auth[0][1] == f"Bearer {TOKEN}"  # the stripped value went out
    assert TOKEN not in str(caught.value)
    assert TOKEN not in capfd.readouterr().err


def test_short_hf_token_does_not_garble_messages(hub, tmp_path, monkeypatch):
    """A placeholder like HF_TOKEN=e is no secret, but replacing every 'e' made every message
    unreadable ('Hugging Fac<HF_TOKEN> r<HF_TOKEN>fus<HF_TOKEN>d ...')."""
    monkeypatch.setenv("HF_TOKEN", "e")
    hub.answers["config.json"] = (404, {})
    with pytest.raises(models.ModelDownloadError, match=r"Hugging Face refused to send config.json"):
        models.ensure_model(REPO, tmp_path, FAST)


def test_hf_token_echoed_in_a_listed_file_name_stays_out_of_the_log(hub, tmp_path, monkeypatch, capfd):
    """A server that got the token can echo it in the file list of an unpinned repo, as a file name that
    matches vocabulary.*. The log line for a wrong file already in the folder and the one for a refused
    token printed that name as it is; the module docstring and CLAUDE.md promise the value never reaches
    a log line, also when a server echoes it."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    name = f"vocabulary.{TOKEN}"
    extra = {"rfilename": name, "size": 3, "lfs": {"sha256": hashlib.sha256(b"abc").hexdigest(), "size": 3}}
    listing = hub.listing
    monkeypatch.setattr(hub, "listing", lambda: {**listing(), "siblings": listing()["siblings"] + [extra]})
    hub.answers[name] = [(401, {})]  # refuses the token once, then 404: the file is not on the fake Hub
    folder = models.model_dir(tmp_path, REPO)
    folder.mkdir(parents=True)
    (folder / name).write_bytes(b"xyz")  # the listed size, other bytes
    with pytest.raises(models.ModelDownloadError) as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    assert TOKEN not in str(caught.value)
    assert TOKEN not in capfd.readouterr().err


def test_listed_revision_that_is_not_a_commit_id_is_refused(hub, tmp_path, monkeypatch, capfd):
    """The revision from the file list goes into every file URL and the marker; a server could put
    anything there, the token included."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    listing = hub.listing
    monkeypatch.setattr(hub, "listing", lambda: {**listing(), "sha": f"main {TOKEN}"})
    with pytest.raises(models.ModelDownloadError, match="revision") as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    assert TOKEN not in str(caught.value) and TOKEN not in capfd.readouterr().err
    assert not (models.model_dir(tmp_path, REPO) / models.MARKER).exists()
    assert [p for p, _ in hub.requests] == [f"/api/models/{REPO}/revision/main?blobs=true"]


class _Recorder(http.server.ThreadingHTTPServer):
    """Answers every GET with `answer(handler)` and records the request headers."""

    def __init__(self, answer):
        self.seen: list[dict[str, str]] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802
                server.seen.append({k.lower(): v for k, v in self.headers.items()} | {"path": self.path})
                answer(self)

        server = self
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server_address[1]}"


def test_proxy_credentials_do_not_follow_a_redirect_past_the_proxy(hub, tmp_path, monkeypatch):
    """urllib puts the credentials of HTTP_PROXY into an ordinary header, which it copies into the request
    a redirect leads to. _Proxies sends requests to this machine past the proxy, so after a redirect to
    127.0.0.1 the proxy's user name and password went there in plain text (before #60 they went to the
    proxy). The same happens with only HTTPS_PROXY set and an https->http redirect to any host."""

    def serve_blob(h):  # what it answers doesn't matter; the request headers do
        h.send_response(404)
        h.send_header("Content-Length", "0")
        h.end_headers()

    local = _Recorder(serve_blob)

    def proxy_answer(h):  # the proxy's upstream answers with a redirect to a server on this machine
        h.send_response(302)
        h.send_header("Location", f"{local.url}/blobs/model.bin")
        h.send_header("Content-Length", "0")
        h.end_headers()

    proxy = _Recorder(proxy_answer)
    try:
        pin_fake_repo(monkeypatch)
        monkeypatch.setenv("HF_ENDPOINT", f"http://127.0.0.1:{hub.httpd.server_address[1]}")
        for var in ("NO_PROXY", "no_proxy", "HTTP_PROXY"):  # before setenv: Windows ignores case in names
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("http_proxy", proxy.url.replace("http://", "http://puser:p3-proxy-password@"))
        hub.redirects["model.bin"] = "http://cdn.example/blobs/model.bin"
        with pytest.raises(models.ModelDownloadError):
            models.ensure_model(REPO, tmp_path, FAST)
        assert proxy.seen and all("proxy-authorization" in s for s in proxy.seen), proxy.seen  # the proxy gets them
        assert local.seen, "the redirect target was not reached"
        assert not [s for s in local.seen if "proxy-authorization" in s], local.seen
    finally:
        for server in (local, proxy):
            server.shutdown()
            server.server_close()


@pytest.fixture
def proxy(hub, monkeypatch):
    """A forward proxy for plain HTTP, as HTTP_PROXY or the Windows proxy settings name it, with no
    NO_PROXY. It runs on another machine, so it can't reach this one's loopback; other hosts it serves."""
    seen: list[tuple[str, str | None]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):  # noqa: N802
            seen.append((self.path, self.headers.get("Authorization")))
            name = self.path.rsplit("/", 1)[-1]
            if urlsplit(self.path).hostname in ("127.0.0.1", "localhost") or name not in FILES:
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(FILES[name])))
            self.end_headers()
            self.wfile.write(FILES[name])

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{httpd.server_address[1]}")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    httpd.seen = seen
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_hf_token_never_goes_through_an_http_proxy(hub, proxy, tmp_path, monkeypatch, pauses, host):
    """A mirror on this machine over plain HTTP may get the token, but a proxy in between used to get it
    too, in plain text. Requests to this machine skip the proxy now; other hosts still go through it."""
    monkeypatch.setenv("HF_ENDPOINT", f"http://{host}:{hub.httpd.server_address[1]}")
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    pin_fake_repo(monkeypatch)
    hub.redirects["model.bin"] = "http://cdn.example/blobs/model.bin"
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "model.bin").read_bytes() == MODEL_BIN
    assert proxy.seen == [("http://cdn.example/blobs/model.bin", None)]
    assert hub.auth and all(value == f"Bearer {TOKEN}" for _, value in hub.auth), hub.auth


def test_open_sends_no_token_over_plain_http_to_another_machine(monkeypatch):
    """_open itself asks token_allowed, not only the redirect handler."""
    monkeypatch.setenv("HF_ENDPOINT", "http://mirror.example")
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append(request.get_header("Authorization"))
            raise URLError("stop here")

    monkeypatch.setattr(models, "build_opener", lambda *handlers: Opener())
    with pytest.raises(URLError):
        models._open("http://mirror.example/api/models/a/b", 1.0, token=TOKEN)
    assert sent == [None]


@pytest.mark.parametrize(
    ("endpoint", "url", "sent"),
    [
        ("https://huggingface.co", "https://huggingface.co/api/models/a/b", True),
        ("https://huggingface.co/", "https://HuggingFace.co:443/a/b/resolve/x/model.bin", True),
        ("https://huggingface.co", "https://cdn-lfs.hf.co/a/b", False),  # another host
        ("https://huggingface.co", "https://huggingface.co.evil.example/a", False),
        ("https://huggingface.co", "https://huggingface.co:8443/a", False),  # another port
        ("https://huggingface.co", "http://huggingface.co/a", False),  # not encrypted
        ("http://mirror.example", "http://mirror.example/a", False),  # unencrypted to another machine
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080/a", True),  # this machine (tests, local mirrors)
        ("http://127.0.0.1:8080", "http://127.0.0.1:8081/a", False),
        # urlsplit() reads the host after "@", http.client connects to the whole "name@host".
        ("https://huggingface.co", "https://cdn-lfs.hf.co@huggingface.co/a", False),
        ("https://huggingface.co", "https://user:pw@huggingface.co/a", False),
    ],
)
def test_hf_token_only_for_the_hub_itself(monkeypatch, endpoint, url, sent):
    monkeypatch.setenv("HF_ENDPOINT", endpoint)
    assert models.token_allowed(url) is sent


# Unusual waits from the Hub (plan item 5, probe P7): no exception, a pause or a clear message.


def test_superscript_digit_in_retry_after_backs_off(hub, tmp_path, pauses):
    """'²'.isdigit() is True in Python, but float('²') raises ValueError, so the transcript failed."""
    hub.answers["config.json"] = [(429, {"Retry-After": "\u00b2"})]
    path = models.ensure_model(REPO, tmp_path, FAST)
    assert (path / "config.json").read_bytes() == FILES["config.json"]
    assert pauses == [1.0]  # no usable hint: the backoff


@pytest.mark.parametrize(
    "answer",
    [
        {"Retry-After": "9" * 400},  # float() gives infinity, the message then raised OverflowError
        {"RateLimit": '"resolvers";r=0;t=' + "9" * 400},  # int too large to convert to float
        {"Retry-After": "9" * 5000},  # int() refuses more than 4,300 digits
        {"Retry-After": "Fri, 31 Dec 9999 23:59:59 GMT"},  # gave "in about 4223 million minutes"
    ],
)
def test_absurdly_long_wait_ends_with_a_clear_message(hub, tmp_path, pauses, answer):
    hub.answers["config.json"] = (429, answer)
    with pytest.raises(models.ModelDownloadError, match=r"HTTP 429.*Try again later;"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert pauses == []


@pytest.mark.parametrize(
    ("seconds", "when"),
    [(59, "in about 1 minute;"), (3600, "in about 60 minutes;"), (7200, "in about 120 minutes;"),
     (7201, "in about 3 hours;"), (48 * 3600, "in about 48 hours;"), (48 * 3600 + 1, "later;")],
)
def test_long_waits_are_told_in_hours(hub, tmp_path, pauses, seconds, when):
    hub.answers["listing"] = (429, {"Retry-After": str(seconds)})
    with pytest.raises(models.ModelDownloadError, match=f"Try again {when}"):
        models.ensure_model(REPO, tmp_path, FAST)


@pytest.mark.parametrize(
    "value",
    ["\u00b2", "\u00b3", "\u00b9", "\u0663", "9" * 400, "9" * 5000, "0" * 30 + "7", "1e400", "inf", "nan", "-5", "+5", "1.5", " 7 ", "0x10",
     "Fri, 31 Dec 9999 23:59:59 GMT", "Mon, 1 Jan 2026 00:00:00 +9999", "Mon, 1 Jan 99999999999999999999 00:00:00 GMT"],
)
def test_server_wait_gives_none_or_a_finite_wait(value):
    for answer in (headers(Retry_After=value), headers(RateLimit=f'"api";r=0;t={value}')):
        wait = models.server_wait(answer)
        assert wait is None or (math.isfinite(wait) and 0 <= wait <= models.LONGEST_HINT_S), (value, wait)
        models._not_now_message(429, wait)  # must not raise either



def test_server_wait_cuts_long_hints_to_seven_days():
    assert models.server_wait(headers(Retry_After="0" * 30 + "7")) == 7  # leading zeros are still seconds
    assert models.server_wait(headers(Retry_After="9" * 12)) == models.LONGEST_HINT_S
    assert models.server_wait(headers(Retry_After="9" * 5000)) == models.LONGEST_HINT_S
    assert models.server_wait(headers(RateLimit='"api";r=0;t=604799')) == models.LONGEST_HINT_S == 7 * 24 * 3600
    assert models.server_wait(headers(RateLimit='"api";r=0;t=' + "9" * 5000)) == models.LONGEST_HINT_S


def test_ratelimit_with_a_huge_remaining_count_gives_a_wait_or_none():
    """int() refuses more than 4,300 digits in r= too, not only in t=."""
    assert models.server_wait(headers(RateLimit='"api";r=' + "0" * 5000 + ";t=5")) == 6
    assert models.server_wait(headers(RateLimit='"api";r=' + "9" * 5000 + ";t=5")) is None


# From the security review, round 3 (M3): an echoed token in an overlong listed file name.
def _list_extra(hub, monkeypatch, name):
    listing = hub.listing
    extra = {"rfilename": name, "size": 3}
    monkeypatch.setattr(hub, "listing", lambda: {**listing(), "siblings": listing()["siblings"] + [extra]})


def test_hf_token_echoed_in_an_overlong_listed_file_name_stays_out_of_the_error(hub, tmp_path, monkeypatch, capfd):
    """A file name longer than the file system allows made Path.is_file() raise a plain OSError, which
    carries the full path, token included; server.py puts str(exc) into the tool result
    ("Transcript: failed ([Errno 36] File name too long: '.../vocabulary.<token>xxx')")."""
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    _list_extra(hub, monkeypatch, f"vocabulary.{TOKEN}" + "x" * 300)
    try:
        models.ensure_model(REPO, tmp_path, FAST)
    except Exception as exc:  # what server.py turns into the tool result: f"failed ({exc})"
        assert TOKEN not in str(exc), type(exc).__name__
    assert TOKEN not in capfd.readouterr().err


# From the test review, round 3 (H7, H8).
@pytest.mark.parametrize(("value", "hidden"), [("Zq8Xw3Pk", True), ("Zq8Xw3P", False)])
def test_hf_token_of_8_characters_is_hidden_and_7_is_not(hub, tmp_path, monkeypatch, capfd, value, hidden):
    """The limit in _hide_token is the documented one: 8 characters and more count as a token,
    under 8 as a placeholder (P2 mutant N02: `> 8` let an 8-character value through)."""
    monkeypatch.setenv("HF_TOKEN", value)
    hub.answers["config.json"] = (418, {}, f"Echo Bearer {value}")
    with pytest.raises(models.ModelDownloadError) as caught:
        models.ensure_model(REPO, tmp_path, FAST)
    err = capfd.readouterr().err
    for text in (str(caught.value), err):
        assert ("Echo Bearer <HF_TOKEN>" in text) is hidden
        assert (f"Echo Bearer {value}" in text) is not hidden


@pytest.mark.parametrize("revision", [None, 1234, SHA + "/../../x", SHA + "\n"])
def test_listed_revision_must_be_exactly_a_commit_id(hub, tmp_path, monkeypatch, revision):
    """A missing or non-text revision gives the same clear message, and a commit id with more after it
    is no commit id (it goes into every file URL and the marker)."""
    listing = hub.listing

    def changed():
        data = listing()
        if revision is None:
            data.pop("sha")
        else:
            data["sha"] = revision
        return data

    monkeypatch.setattr(hub, "listing", changed)
    with pytest.raises(models.ModelDownloadError, match="no valid revision"):
        models.ensure_model(REPO, tmp_path, FAST)
    assert not (models.model_dir(tmp_path, REPO) / models.MARKER).exists()
    assert [p for p, _ in hub.requests] == [f"/api/models/{REPO}/revision/main?blobs=true"]


@pytest.mark.parametrize(("length", "fetched"), [(128, True), (129, False)])
def test_listed_file_names_stop_at_128_characters(hub, tmp_path, monkeypatch, length, fetched):
    """The limit that keeps a listed name below the file system's (see the M3 test above) is 128
    characters: a name that long is still fetched, one character more is left out."""
    name = "vocabulary." + "x" * (length - len("vocabulary."))
    monkeypatch.setitem(FILES, name, b"abc")
    _list_extra(hub, monkeypatch, name)
    target = models.ensure_model(REPO, tmp_path, FAST)
    assert (target / name).is_file() is fetched
    assert any(name in path for path, _ in hub.requests) is fetched
