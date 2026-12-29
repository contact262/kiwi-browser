#!/usr/bin/env python3
"""Server uji Range lokal: file sintetis 3 MiB, dukung 206/416,
mode abaikan-range via path /ignore. Hanya untuk test core lokal."""
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

DATA = bytes((i % 251) for i in range(3 * 1024 * 1024))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        rng = self.headers.get("Range", "")
        if self.path == "/ignore" or not rng.startswith("bytes="):
            self.send_response(200)
            self.send_header("Content-Length", str(len(DATA)))
            self.end_headers()
            self.wfile.write(DATA)
            return
        s, e = rng[6:].split("-", 1)
        start, end = int(s), int(e)
        if start >= len(DATA):
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(DATA)}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        end = min(end, len(DATA) - 1)
        body = DATA[start:end + 1]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(DATA)}")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", '"uji-1"')
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
