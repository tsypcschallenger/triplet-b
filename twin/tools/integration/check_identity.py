"""Brain reading id -> Guardian verdict, over the Guardian's JSON-RPC as the Brain would ask."""
import json, os, sys, urllib.request
sys.path.insert(0, "src/guardian")
from src.core.security import issue_tool_token
env = dict(l.strip().split("=", 1) for l in open("secrets.env") if "=" in l)
brain_secret = env["GJWT_BRAIN"]

def rpc(method, params):
    tok = issue_tool_token(brain_secret, "brain", method)
    req = urllib.request.Request("http://127.0.0.1:8013/rpc", data=json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=5))
    except urllib.error.HTTPError as e:
        return {"http_error": e.code, "body": e.read().decode()[:200]}

status = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8012/phase2/status", headers={"Authorization": "Bearer " + env["BRAIN_SCENARIO_KEY"]}), timeout=5))
tel = status["telemetry"]
print("brain telemetry entries:", len(tel))
ok = bad = 0
for t in tel[:40]:
    first = {"cam": "congestion_score", "wl": "level_m", "rain": "mm_per_hr", "aq": "aqi"}
    prefix = next((k for k in first if t["sensor_id"].startswith(k)), None)
    primary = prefix is not None and t["metric"] == first[prefix]
    event_id = t["reading_id"] if primary else f"{t['reading_id']}.{t['metric']}"
    r = rpc("get_trust_verdict", {"event_id": event_id})
    good = "result" in r
    ok += good; bad += not good
    if not good and bad <= 3: print("  MISS", t["sensor_id"], t["metric"], "->", json.dumps(r)[:160])
print(f"verdict found for {ok} of {ok + bad} brain readings")
r = rpc("get_trust_verdict", {"event_id": tel[0]["reading_id"]}); print("sample:", json.dumps(r)[:330])
print("health:", json.dumps(rpc("health", {})))
print("device status:", json.dumps(rpc("get_device_status", {"device_id": "cam-n2.congestion_score"})))
