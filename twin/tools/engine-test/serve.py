"""A tiny local server for the engine test page. Run it yourself (it does not start anything else):

    cd .temp/engine-test
    TWIN_OPERATOR_KEY=<the Twin's key, if it has one> python3 serve.py

It serves the page, the three.js bundle and the mockup's map data, and passes everything under /twin/ to the Twin,
adding the operator key from the environment. So the page needs no CORS setting and never holds the key.
Reading (map, frames, agents) needs no key. Controls and building a city do, when the Twin has one set.

TWIN_URL   where the Twin is   (default http://127.0.0.1:8001)
PORT       where this listens  (default 8766, on 127.0.0.1 only)
"""
import http.client
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
UI = HERE.parent / "ui-redesign"
TWIN = urlsplit(os.environ.get("TWIN_URL", "http://127.0.0.1:8001"))
KEY = os.environ.get("TWIN_OPERATOR_KEY", "")
PORT = int(os.environ.get("PORT", "8766"))

PAGE = (HERE / "index.html", "text/html; charset=utf-8")
FILES = {
    "/": PAGE,
    "/index.html": PAGE,
    "/ui/three.bundle.js": (UI / "three.bundle.js", "text/javascript; charset=utf-8"),
    "/ui/real_map.js": (UI / "data" / "real_map.js", "text/javascript; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"   # no chunking to produce: a stream just ends when the connection closes

    def log_message(self, fmt, *args):
        path = getattr(self, "path", "")
        if "/stream/" not in path:   # a stream would log one line per connection and nothing else
            sys.stderr.write("%s %s  (%s)\n" % (getattr(self, "command", "-"), path, fmt % args if args else fmt))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path.startswith("/twin/"):
            return self.proxy()
        entry = FILES.get(path)
        if entry is None or not entry[0].is_file():
            return self.send_error(404, "not found")
        data = entry[0].read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", entry[1])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path.startswith("/twin/"):
            return self.proxy()
        self.send_error(404, "not found")

    def fail(self, status, message):
        body = json.dumps({"detail": message}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def proxy(self):
        path = self.path[len("/twin"):]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {}
        if body is not None:
            headers["Content-Type"] = self.headers.get("Content-Type", "application/json")
        if KEY:
            headers["X-Operator-Key"] = KEY
        conn = http.client.HTTPConnection(TWIN.hostname, TWIN.port or 80, timeout=10)
        try:
            conn.request(self.command, path, body, headers)
            resp = conn.getresponse()
        except OSError as exc:
            conn.close()
            return self.fail(502, f"cannot reach the Twin at {TWIN.geturl()} ({exc.strerror or exc})")
        ctype = resp.getheader("Content-Type") or "application/octet-stream"
        streaming = "event-stream" in ctype
        self.send_response(resp.status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if streaming and conn.sock is not None:
            conn.sock.settimeout(None)
        try:
            while True:
                chunk = resp.read1(65536) if streaming else resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass   # the browser went away
        finally:
            conn.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    print(f"Engine test page: http://127.0.0.1:{PORT}/")
    print(f"Twin: {TWIN.geturl()} · operator key: {'set' if KEY else 'not set (reading works, controls need it if the Twin has one)'}")
    try:
        Server(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
