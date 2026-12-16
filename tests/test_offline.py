"""The offline guard in conftest.py: tests can't reach the internet, but can reach 127.0.0.1."""

import http.server
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from conftest import NetworkBlocked


def test_connecting_to_another_machine_fails_at_once(offline):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(2)  # 192.0.2.1 is a documentation address: without the guard this times out
    try:
        with pytest.raises(NetworkBlocked):
            sock.connect(("192.0.2.1", 80))
        with pytest.raises(NetworkBlocked):
            sock.connect_ex(("192.0.2.1", 80))
    finally:
        sock.close()
    assert offline.attempts == ["connect to 192.0.2.1:80"] * 2
    offline.attempts.clear()


def test_name_lookups_fail_at_once(offline):
    with pytest.raises(NetworkBlocked):
        socket.getaddrinfo("example.com", 443)
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("example.com", 443), timeout=2)
    with pytest.raises(NetworkBlocked):
        socket.gethostbyname("example.com")
    with pytest.raises(NetworkBlocked):
        socket.gethostbyname_ex("example.com")
    assert offline.attempts == ["name lookup of example.com"] * 4
    offline.attempts.clear()


def test_ipv6_is_guarded_too(offline):
    try:
        sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    except OSError:
        pytest.skip("no IPv6 on this machine")
    try:
        with pytest.raises(NetworkBlocked):
            sock.connect(("2001:db8::1", 80, 0, 0))
    finally:
        sock.close()
    offline.attempts.clear()


def test_local_servers_still_work(monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)

    class Hello(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hello)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        port = httpd.server_address[1]
        for host in ("127.0.0.1", "localhost"):
            with urllib.request.urlopen(f"http://{host}:{port}/", timeout=5) as response:
                assert response.read() == b"hello"
    finally:
        httpd.shutdown()


INNER_TESTS = """
import urllib.request

import pytest

from conftest import NetworkBlocked


def test_proxy_from_the_environment_is_not_used(offline):
    # With the proxy still set, urllib would connect to 127.0.0.1:9 and fail with URLError.
    with pytest.raises(NetworkBlocked):
        urllib.request.urlopen("https://example.com/", timeout=5)
    offline.attempts.clear()


def test_swallowed_error():
    try:
        urllib.request.urlopen("http://example.com/", timeout=5)
    except Exception:
        pass
"""


def test_guard_in_a_real_session(tmp_path, monkeypatch):
    """Runs the guard as pytest does: with a proxy in the environment, and with a test that
    catches the error. The proxy must be ignored, and the second test must still fail."""
    # An outer test selection must not silently exclude the guard's teardown check.
    monkeypatch.setenv("PYTEST_ADDOPTS", '-k "not test_swallowed_error"')
    shutil.copy(Path(__file__).with_name("conftest.py"), tmp_path / "conftest.py")
    (tmp_path / "test_inner.py").write_text(INNER_TESTS)
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)  # The child has its own test selection and temporary directory.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env[name] = "http://127.0.0.1:9"  # a local proxy is allowed by the connect check itself
    env.pop("NO_PROXY", None)
    env.pop("no_proxy", None)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    output = result.stdout + result.stderr
    # pytest counts the swallowing test as passed in its call and as an error at teardown
    assert re.search(r"\b2 passed, 1 error\b", output), output
    assert "ERROR at teardown of test_swallowed_error" in output, output
    assert "tests must stay offline, but this one tried: name lookup of example.com" in output, output
