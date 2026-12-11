"""Run T1..T4 on the live stack, one after another, each with the seed the Test Book pins for it (GET /scenarios),
and summarise what each layer did. SEED=<n> runs them all with that seed instead."""
import json, os, subprocess, sys, time, urllib.request
env = dict(l.strip().split("=", 1) for l in open("secrets.env") if "=" in l)
TWIN, BRAIN = "http://127.0.0.1:8011", "http://127.0.0.1:8012"
H = {"X-Operator-Key": env["TWIN_OPERATOR_KEY"]}
def get(url, headers=None):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=15))
which = sys.argv[1:] or ["t1", "t2", "t3", "t4"]
speed = os.environ.get("SPEED", "8")
pinned = {s["id"]: s["seed"] for s in get(TWIN + "/scenarios", H)["scenarios"]}
for sid in which:
    t0 = time.time()
    seed = os.environ.get("SEED") or str(pinned[sid])
    p = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scenarios", "trigger.py"), sid, "--speed", speed, "--seed", seed],
                       env={**os.environ, "TWIN_URL": TWIN, "TWIN_OPERATOR_KEY": env["TWIN_OPERATOR_KEY"]}, capture_output=True, text=True, timeout=1800)
    seen = [l.split()[1:] for l in p.stdout.splitlines() if l.startswith("  seen")]
    missing = [" ".join(l.split()[1:3]) for l in p.stdout.splitlines() if l.startswith("  MISSING")]
    tl = get(TWIN + "/timeline?limit=8000&routine=true", H)["events"]
    g = [e for e in tl if e.get("layer") == "guardian" and e["kind"] in ("verdict_issued", "verdict_routine") and e["ts"] >= time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0))]
    from collections import Counter
    vs = Counter(e["data"].get("status") for e in g)
    calls = [e for e in g if "emergency_call" in str(e["data"].get("device_id"))]
    q = get(TWIN + "/quarantine")["devices"]
    st = get(BRAIN + "/phase2/status", {"Authorization": "Bearer " + env["BRAIN_SCENARIO_KEY"]})
    be = get(BRAIN + "/events?limit=300")["events"]
    plans = [e for e in be if e["kind"] == "response_plan_updated" and e["ts"] >= time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0))]
    findings = sorted({f for e in plans for f in e["data"].get("findings", [])}); objs = sorted({o for e in plans for o in e["data"].get("objectives", [])})
    acts = sorted({(a["action"], a["status"]) for e in plans for a in e["data"].get("alternatives", [])})
    print(f"\n=== {sid} (seed {seed}): {p.stdout.strip().splitlines()[-1] if p.stdout.strip() else p.stderr[:120]}  ({time.time()-t0:.0f}s)")
    print("  twin checks seen:", len(seen), "| missing:", missing)
    print("  guardian verdicts:", dict(vs), "| on emergency calls:", Counter(e['data'].get('status') for e in calls).most_common(3), "| quarantined at the Twin:", [d["device_id"] for d in q])
    print("  brain findings:", findings, "| objectives:", objs); print("  brain candidate responses:", acts)
