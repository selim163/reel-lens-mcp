"""Model download against a local fake Hugging Face Hub that stalls on purpose.

Regression for the Windows practice test in December 2026: huggingface_hub hung forever when
the CDN connection stalled, so the first transcript never finished.
"""

import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import pytest

from reel_lens import models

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
                if self.path == f"/api/models/{REPO}/revision/main?blobs=true":
                    return self._send(200, json.dumps(state.listing()).encode(), "application/json")
                prefix = f"/{REPO}/resolve/{SHA}/"
                name = self.path[len(prefix):] if self.path.startswith(prefix) else None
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

        def _send(self, code, body, kind):
            self.send_response(code)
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
