"""The offline guard in conftest.py: tests can't reach the internet, but can reach 127.0.0.1."""

import http.server
import socket
import threading
import urllib.request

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
    assert offline.attempts == ["name lookup of example.com"] * 2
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
