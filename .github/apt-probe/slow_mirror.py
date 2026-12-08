"""Local stand-in for a slow Ubuntu mirror: proxies archive.ubuntu.com, but trickles the files
whose path matches SLOW (a regex), at 1 kB every 2 s, so apt's 15 s stall timeout never fires."""
import http.server, os, re, sys, time, urllib.request
SLOW = re.compile(sys.argv[2])
UPSTREAM = "http://archive.ubuntu.com"
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        try:
            with urllib.request.urlopen(UPSTREAM + self.path, timeout=30) as r:
                body = r.read(); code = r.status
        except urllib.error.HTTPError as e:
            body = b""; code = e.code
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if SLOW.search(self.path):
            sys.stderr.write(f"slow: {self.path}\n")
            for i in range(0, len(body), 1024):
                self.wfile.write(body[i:i + 1024]); self.wfile.flush(); time.sleep(2)
        else:
            self.wfile.write(body)
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
