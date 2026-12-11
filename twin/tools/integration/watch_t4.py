import json, time, urllib.request
from collections import Counter
env = dict(l.strip().split("=", 1) for l in open("secrets.env") if "=" in l)
T, H = "http://127.0.0.1:8011", {"X-Operator-Key": env["TWIN_OPERATOR_KEY"], "Content-Type": "application/json"}
def call(path, body=None):
    return json.load(urllib.request.urlopen(urllib.request.Request(T + path, data=None if body is None else json.dumps(body).encode(), headers=H), timeout=20))
print("started:", call("/scenarios/t4/run", {"speed": 1}).get("name"), flush=True)
time.sleep(3)
while call("/live/status")["sim_time_s"] > 60: time.sleep(1)
while call("/live/status")["sim_time_s"] < 330: time.sleep(5)
ev = call("/timeline?limit=20000&routine=true")["events"]
g = [e for e in ev if e.get("layer") == "guardian"]
vs = Counter(e["data"].get("status") for e in g if e["kind"] in ("verdict_issued", "verdict_routine"))
print("sim time", call("/live/status")["sim_time_s"], "| verdicts", dict(vs))
print("quarantined at the Twin:", [d["device_id"] for d in call("/quarantine")["devices"]])
rej = [e for e in g if e["data"].get("status") == "rejected"]
print("rejected:", Counter((e["data"].get("device_id"), (e["data"].get("reason") or "")[:50]) for e in rej).most_common(5))
print("twin saw:", sorted({e["kind"] for e in ev if e["kind"].startswith("sim_")}))
