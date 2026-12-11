"""Serve the HTML Twin UI (twin/docs/ui-reference/) wired to a running Twin.

The page asks for /twin/<path>; this forwards the call to TWIN_URL with the operator key added here, so the key never
reaches the browser. GET is forwarded for any Twin path; POST only for the operator's own controls: starting a scenario
and the live speed and pause control. Everything else is the page's static files. Standard library only.

    TWIN_URL=http://127.0.0.1:8011 TWIN_OPERATOR_KEY=... python serve.py [--port 8090]
"""
from __future__ import annotations

import argparse
import os
import re
import urllib.error
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UI_DIR = Path(__file__).resolve().parents[2] / "docs" / "ui-reference"
PREFIX = "/twin/"
POST_ALLOWED = (re.compile(r"^/scenarios/[A-Za-z0-9_-]+/run$"), re.compile(r"^/live/control$"))
MAX_BODY = 64 * 1024


def twin_path(path: str) -> str | None:
    """The Twin path a page path asks for, or None when it is not a Twin call."""
    if not path.startswith(PREFIX):
        return None
    rest = "/" + path[len(PREFIX):]
    return None if ".." in rest.split("?", 1)[0] else rest


def post_allowed(path: str) -> bool:
    return any(p.match(path.split("?", 1)[0]) for p in POST_ALLOWED)


class Handler(SimpleHTTPRequestHandler):
    twin_url = ""
    operator_key = ""

    def log_message(self, fmt, *args):   # quiet: the page polls every two seconds
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        target = twin_path(self.path)
        if target is None:
            return super().do_GET()
        self._forward("GET", target, None)

    def do_POST(self):
        target = twin_path(self.path)
        if target is None or not post_allowed(target):
            return self._answer(403, b'{"error":"not_allowed","message":"only scenario runs and the live control"}')
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._answer(413, b'{"error":"payload_too_large"}')
        self._forward("POST", target, self.rfile.read(length) if length else b"{}")

    def _forward(self, method: str, target: str, body: bytes | None) -> None:
        headers = {"Accept": "application/json"}
        if self.operator_key:
            headers["X-Operator-Key"] = self.operator_key
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.twin_url + target, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                self._answer(resp.status, resp.read())
        except urllib.error.HTTPError as exc:
            self._answer(exc.code, exc.read())
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            self._answer(502, ('{"error":"twin_unreachable","message":"%s"}' % type(exc).__name__).encode())

    def _answer(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_server(port: int, twin_url: str, operator_key: str, ui_dir: Path = UI_DIR) -> ThreadingHTTPServer:
    handler = type("LiveHandler", (Handler,), {"twin_url": twin_url.rstrip("/"), "operator_key": operator_key})
    return ThreadingHTTPServer(("127.0.0.1", port), partial(handler, directory=str(ui_dir)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--ui-dir", type=Path, default=UI_DIR, help="the page's folder (default: twin/docs/ui-reference)")
    args = ap.parse_args()
    twin = os.environ.get("TWIN_URL", "http://127.0.0.1:8011")
    server = make_server(args.port, twin, os.environ.get("TWIN_OPERATOR_KEY", ""), args.ui_dir)
    print(f"Twin UI on http://127.0.0.1:{args.port}/ , live from {twin}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
