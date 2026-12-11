import json, re, urllib.request
from collections import Counter
env = dict(l.strip().split("=", 1) for l in open("secrets.env") if "=" in l)
ev = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8011/timeline?limit=20000&routine=true", headers={"X-Operator-Key": env["TWIN_OPERATOR_KEY"]}), timeout=30))["events"]
rej = [e for e in ev if e.get("layer") == "guardian" and e["data"].get("status") == "rejected"]
print(len(rej), "rejected")
print("by step:", Counter(e["data"].get("failed_step") for e in rej))
print("by reason:", Counter(re.sub(r"[0-9.]+", "N", (e["data"].get("reason") or ""))[:75] for e in rej).most_common(6))
print("by device:", Counter(e["data"].get("device_id") for e in rej).most_common(8))
first = {}
for e in rej:
    first.setdefault(e["data"]["device_id"], e)
for d, e in list(first.items())[:6]:
    print(" first for", d, "|", e["ts"][11:23], e["data"].get("failed_step"), (e["data"].get("reason") or "")[:120])
