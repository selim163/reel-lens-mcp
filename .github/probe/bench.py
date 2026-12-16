"""Throwaway: what one request to a local test site costs, piece by piece (medians of 30)."""

import http.client
import http.server
import socket
import ssl
import statistics
import sys
import threading
import time

import urllib3
import yt_dlp
import yt_dlp.networking._helper as helper


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(bytes(1024))
        self.wfile.flush()
        time.sleep(0.5)


httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
port = httpd.server_address[1]
url = f"http://127.0.0.1:{port}/x"


def timed(name, call, n=30):
    took = []
    for _ in range(n):
        began = time.perf_counter()
        call()
        took.append(time.perf_counter() - began)
    took.sort()
    print(f"{name:44} median {statistics.median(took) * 1000:8.2f} ms   max {took[-1] * 1000:8.2f} ms", flush=True)


def raw_connect():
    sock = socket.create_connection(("127.0.0.1", port), timeout=10)
    sock.close()


def by_http_client(first_piece=False):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/x")
    response = conn.getresponse()
    if first_piece:
        response.read1(1024)
    conn.close()


pool = urllib3.PoolManager()


def by_urllib3():
    response = pool.request("GET", url, preload_content=False, timeout=10)
    response.close()


def by_yt_dlp(first_piece=False):
    with yt_dlp.YoutubeDL({"quiet": True, "socket_timeout": 10}) as ydl:
        response = ydl.urlopen(url)
        if first_piece:
            response.read(1024)
        response.close()


print(sys.version, "|", ssl.OPENSSL_VERSION, "| yt-dlp", yt_dlp.version.__version__, "| urllib3", urllib3.__version__)
timed("getaddrinfo of 127.0.0.1", lambda: socket.getaddrinfo("127.0.0.1", port, 0, socket.SOCK_STREAM))
timed("connect and close", raw_connect)
timed("http.client: request, headers", by_http_client)
timed("http.client: request, headers, first piece", lambda: by_http_client(True))
timed("urllib3: request, headers", by_urllib3)
timed("yt-dlp make_ssl_context()", helper.make_ssl_context)
timed("YoutubeDL() alone", lambda: yt_dlp.YoutubeDL({"quiet": True}).close())
timed("YoutubeDL().urlopen: request, headers", by_yt_dlp)
timed("YoutubeDL().urlopen and the first piece", lambda: by_yt_dlp(True))
timed("thread start and join", lambda: (t := threading.Thread(target=lambda: None), t.start(), t.join()))
timed("time.sleep(0.1)", lambda: time.sleep(0.1), n=10)
