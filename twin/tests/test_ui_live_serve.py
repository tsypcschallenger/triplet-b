"""twin/tools/ui_live/serve.py: the HTML UI's server forwards Twin calls with the operator key and nothing else."""
import importlib.util
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("ui_live_serve", Path(__file__).resolve().parents[1] / "tools" / "ui_live" / "serve.py")
serve = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(serve)


class FakeTwin(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def _reply(self, body=None):
        FakeTwin.seen.append((self.command, self.path, self.headers.get("X-Operator-Key"), body))
        out = json.dumps({"ok": True, "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        self._reply()

    def do_POST(self):
        self._reply(self.rfile.read(int(self.headers.get("Content-Length") or 0)))


@pytest.fixture()
def stack(tmp_path):
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>ui</title>")
    twin = ThreadingHTTPServer(("127.0.0.1", 0), FakeTwin)
    ui = serve.make_server(0, f"http://127.0.0.1:{twin.server_port}", "secret-op-key", tmp_path)
    for s in (twin, ui):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    FakeTwin.seen = []
    yield f"http://127.0.0.1:{ui.server_port}"
    twin.shutdown()
    ui.shutdown()


def call(url, method="GET", body=None):
    req = urllib.request.Request(url, data=body, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_get_is_forwarded_with_the_key_added_server_side(stack):
    status, body = call(stack + "/twin/live/status?x=1")
    assert status == 200 and json.loads(body)["path"] == "/live/status?x=1"
    assert FakeTwin.seen == [("GET", "/live/status?x=1", "secret-op-key", None)]
    assert b"secret-op-key" not in body


def test_the_page_itself_is_served(stack):
    status, body = call(stack + "/index.html")
    assert status == 200 and b"<title>ui</title>" in body and FakeTwin.seen == []


def test_only_scenario_runs_and_the_live_control_may_be_posted(stack):
    assert call(stack + "/twin/scenarios/t1/run", "POST", b'{"speed":8}')[0] == 200
    assert call(stack + "/twin/live/control", "POST", b'{"paused":true}')[0] == 200
    assert call(stack + "/twin/actuators/call", "POST", b"{}")[0] == 403
    assert call(stack + "/twin/simulators/ignite_fire", "POST", b"{}")[0] == 403
    assert [s[1] for s in FakeTwin.seen] == ["/scenarios/t1/run", "/live/control"]


def test_paths_that_climb_out_are_not_forwarded():
    assert serve.twin_path("/twin/../etc/passwd") is None
    assert serve.twin_path("/index.html") is None
    assert serve.twin_path("/twin/sensors") == "/sensors"


def test_an_unreachable_twin_is_a_502(tmp_path):
    ui = serve.make_server(0, "http://127.0.0.1:9", "k", tmp_path)
    threading.Thread(target=ui.serve_forever, daemon=True).start()
    try:
        status, body = call(f"http://127.0.0.1:{ui.server_port}/twin/health")
        assert status == 502 and b"twin_unreachable" in body
    finally:
        ui.shutdown()
