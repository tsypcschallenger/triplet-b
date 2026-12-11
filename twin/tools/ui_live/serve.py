"""Serve the HTML Twin UI (twin/docs/ui-reference/) wired to the running triplet.

The browser talks only to this server (plan 3.1). It forwards three prefixes, adding each layer's key here so no key
reaches the browser:

  /twin/<path>      to TWIN_URL with X-Operator-Key: TWIN_OPERATOR_KEY.
                    GET for any path; POST only for the operator's controls: a scenario run, the live control, and
                    the city picker (search, build, load).
  /guardian/<path>  to GUARDIAN_URL with X-Operator-Key: OPS_API_KEY (the Guardian's operator API).
                    GET only for the per-sensor trust, the threat summary and the audit; POST only to release a
                    contained sensor (`clear_quarantine`), the operator release control of plan 5.4.
  /brain/<path>     to BRAIN_URL with Authorization: Bearer BRAIN_SCENARIO_KEY. GET /phase2/status only.

Everything else is the page's static files. A partner whose URL is not set answers 503 not_configured.
Standard library only.

    TWIN_URL=... TWIN_OPERATOR_KEY=... GUARDIAN_URL=... OPS_API_KEY=... BRAIN_URL=... BRAIN_SCENARIO_KEY=... \\
      python serve.py [--port 8090]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

UI_DIR = Path(__file__).resolve().parents[2] / "docs" / "ui-reference"
MAX_BODY = 64 * 1024
ANY = re.compile(r"^/.*$")


class Upstream(NamedTuple):
    url: str
    headers: dict
    get: tuple            # path patterns a GET may ask for
    post: tuple = ()      # (path pattern, body check) pairs a POST may ask for


def _always(_body: dict) -> bool:
    return True


def _release_only(body: dict) -> bool:
    return body.get("action") == "clear_quarantine"


TWIN_GET = (ANY,)
TWIN_POST = tuple((re.compile(p), _always) for p in (
    r"^/scenarios/[A-Za-z0-9_-]+/run$", r"^/live/control$",
    r"^/cities/search$", r"^/cities/builds$", r"^/cities/[A-Za-z0-9._-]+/load$"))
GUARDIAN_GET = tuple(re.compile(p) for p in (r"^/api/sensors$", r"^/api/threat$", r"^/api/audit$", r"^/health$"))
GUARDIAN_POST = ((re.compile(r"^/api/sensors/[A-Za-z0-9._-]+/actions$"), _release_only),)
BRAIN_GET = (re.compile(r"^/phase2/status$"),)


def split(path: str) -> tuple[str, str] | None:
    """(layer, its path) for a forwarded path, or None for the page's own files or a path that climbs out."""
    for layer in ("twin", "guardian", "brain"):
        prefix = f"/{layer}/"
        if path.startswith(prefix):
            rest = "/" + path[len(prefix):]
            return None if ".." in rest.split("?", 1)[0] else (layer, rest)
    return None


def twin_path(path: str) -> str | None:
    s = split(path)
    return s[1] if s and s[0] == "twin" else None


class Handler(SimpleHTTPRequestHandler):
    upstreams: dict = {}

    def log_message(self, fmt, *args):   # quiet: the page polls every two seconds
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        s = split(self.path)
        if s is None:
            return super().do_GET()
        up = self._upstream(s[0])
        if up is None:
            return
        if not any(p.match(s[1].split("?", 1)[0]) for p in up.get):
            return self._refuse()
        self._forward(up, "GET", s[1], None)

    def do_POST(self):
        s = split(self.path)
        if s is None:
            return self._refuse()
        up = self._upstream(s[0])
        if up is None:
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._answer(413, b'{"error":"payload_too_large"}')
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._answer(400, b'{"error":"bad_json"}')
        path = s[1].split("?", 1)[0]
        if not any(p.match(path) and isinstance(body, dict) and check(body) for p, check in up.post):
            return self._refuse()
        self._forward(up, "POST", s[1], raw)

    def _upstream(self, layer: str) -> Upstream | None:
        up = self.upstreams.get(layer)
        if up is None:
            self._answer(503, ('{"error":"not_configured","message":"no URL for the %s"}' % layer).encode())
        return up

    def _refuse(self) -> None:
        self._answer(403, b'{"error":"not_allowed","message":"this page may not make that call"}')

    def _forward(self, up: Upstream, method: str, target: str, body: bytes | None) -> None:
        headers = {"Accept": "application/json", **up.headers}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(up.url + target, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                self._answer(resp.status, resp.read())
        except urllib.error.HTTPError as exc:
            self._answer(exc.code, exc.read())
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            self._answer(502, ('{"error":"unreachable","message":"%s"}' % type(exc).__name__).encode())

    def _answer(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_server(port: int, twin_url: str, operator_key: str, ui_dir: Path = UI_DIR,
                guardian: tuple[str, str] | None = None, brain: tuple[str, str] | None = None, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    """guardian and brain: (url, key), or None when that layer is not wired."""
    ups = {"twin": Upstream(twin_url.rstrip("/"), {"X-Operator-Key": operator_key} if operator_key else {}, TWIN_GET, TWIN_POST)}
    if guardian and guardian[0]:
        ups["guardian"] = Upstream(guardian[0].rstrip("/"), {"X-Operator-Key": guardian[1]}, GUARDIAN_GET, GUARDIAN_POST)
    if brain and brain[0]:
        ups["brain"] = Upstream(brain[0].rstrip("/"), {"Authorization": "Bearer " + brain[1]}, BRAIN_GET)
    handler = type("LiveHandler", (Handler,), {"upstreams": ups})
    return ThreadingHTTPServer((host, port), partial(handler, directory=str(ui_dir)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="127.0.0.1", help="address to listen on; the page holds every layer's key, so keep it local or put it behind your own sign-in")
    ap.add_argument("--ui-dir", type=Path, default=UI_DIR, help="the page's folder (default: twin/docs/ui-reference)")
    args = ap.parse_args()
    env = os.environ.get
    twin = env("TWIN_URL", "http://127.0.0.1:8011")
    server = make_server(args.port, twin, env("TWIN_OPERATOR_KEY", ""), args.ui_dir,
                         guardian=(env("GUARDIAN_URL", ""), env("OPS_API_KEY", "")),
                         brain=(env("BRAIN_URL", ""), env("BRAIN_SCENARIO_KEY", "")), host=args.host)
    wired = ", ".join(k for k, v in (("Guardian", env("GUARDIAN_URL")), ("Brain", env("BRAIN_URL"))) if v) or "no partner"
    print(f"Twin UI on http://{args.host}:{args.port}/ , live from {twin} ({wired} wired)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
