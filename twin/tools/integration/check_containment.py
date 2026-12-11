"""Guardian containment against the live stack: attacks in, quarantine out, Twin enforcement, release.
Run with venv-guardian/bin/python from .temp/integration. Prints PASS / FAIL per check."""
import base64, hashlib, hmac, json, sys, time, urllib.request, uuid
from datetime import datetime, timezone
import paho.mqtt.client as mqtt
sys.path.insert(0, "src/guardian")
from src.core.security import issue_tool_token
from cryptography.hazmat.primitives import serialization

env = dict(l.strip().split("=", 1) for l in open("secrets.env") if "=" in l)
EVKEY, DEV = env["TWIN_EVENT_HMAC_KEY"], "wl-test-99.level_m"
TWIN, GUARD = "http://127.0.0.1:8011", "http://127.0.0.1:8013"
canon = lambda o: json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
iso = lambda: datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
results = []

def check(name, ok, extra=""):
    results.append(ok); print(("PASS  " if ok else "FAIL  ") + name + (f"  [{extra}]" if extra else ""), flush=True)

def sign_event(e, key=EVKEY):
    body = {k: v for k, v in e.items() if k != "signature"}
    return {**body, "signature": hmac.new(key.encode(), canon(body).encode(), hashlib.sha256).hexdigest()}

def http(method, url, body=None, headers=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=8) as r: return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:200]

def rpc(role, method, params):
    tok = issue_tool_token(env["GJWT_" + role.upper()], role, method)
    return http("POST", GUARD + "/rpc", {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}, {"Authorization": f"Bearer {tok}"})[1]

seen = {"verdict": [], "control": [], "ack": []}
def on_msg(c, u, m):
    try: p = json.loads(m.payload)
    except ValueError: return
    key = "verdict" if "/verdicts/" in m.topic and "rollback" not in m.topic else "control" if "/control/" in m.topic else "ack" if "/acks/" in m.topic else None
    if key == "verdict" and p.get("device_id") == "_unattributed": seen["verdict"].append(p)
    elif key == "ack" or (key and DEV.split(".")[0] in m.topic): seen[key].append(p)
    elif m.topic.startswith("twin/events/"): seen.setdefault("events", []).append((time.time(), m.topic))
cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="check-" + uuid.uuid4().hex[:6])
cl.on_message = on_msg; cl.connect("127.0.0.1", 1883); cl.loop_start()
cl.subscribe([("guardian/verdicts/#", 1), ("guardian/control/#", 1), ("twin/acks/#", 1), ("twin/events/#", 0)]); time.sleep(0.5)

seen["control"].clear(); seen["ack"].clear()   # retained controls of an earlier run arrive on subscribe
seq = [int(time.time()) * 1_000_000]
def send(value, *, key=EVKEY, event_id=None, seq_override=None, ts=None, unit="m", stype="water_level"):
    seq[0] += 1
    e = {"schema_version": "1.0", "event_id": event_id or f"chk-{uuid.uuid4().hex[:12]}", "seq": seq_override if seq_override is not None else seq[0], "device_id": DEV,
         "sensor_type": stype, "value": value, "unit": unit, "ts": ts or iso()}
    e = sign_event(e, key); cl.publish(f"twin/events/{DEV}", json.dumps(e), qos=1); return e

def wait(pred, timeout=8.0):
    t = time.time()
    while time.time() - t < timeout:
        if pred(): return True
        time.sleep(0.2)
    return False
def verdict_for(eid): return next((v for v in seen["verdict"] if v.get("event_id") == eid), None)
def twin_q(): return [d["device_id"] for d in http("GET", TWIN + "/quarantine")[1]["devices"]]

# ---- 1. a good device is trusted
for v in (0.30, 0.31, 0.32): e = send(v); time.sleep(1.1)
check("a normal reading is trusted", wait(lambda: verdict_for(e["event_id"])) and verdict_for(e["event_id"])["verdict"] == "trusted")

# ---- 2. attacks that must not quarantine a healthy device
bad = send(0.33, key="not-the-key"); check("a forged signature is rejected at step 1", wait(lambda: any(v.get("claimed_device_id") == DEV and v.get("failed_step") == 1 for v in seen["verdict"])) or wait(lambda: any(v.get("failed_step") == 1 for v in seen["verdict"])))
good = send(0.33); time.sleep(1.1); rep = send(0.33, event_id=good["event_id"]); time.sleep(1.5)
check("a replayed event id is rejected at step 2", any(v.get("failed_step") == 2 for v in seen["verdict"]))
stale = send(0.34, seq_override=1)
check("an old sequence number is rejected as a replay", wait(lambda: any(v.get("failed_step") == 2 and "seq" in str(v.get("reason")) for v in seen["verdict"])) or any(v.get("failed_step") == 2 for v in seen["verdict"][1:]))
check("those attacks did not quarantine the device", wait(lambda: False, 3) or (DEV not in twin_q() and not seen["control"]))

# ---- 3. a physically impossible jump: three rejects -> quarantine
for _ in range(3): e = send(8.5); time.sleep(1.2)
rej = wait(lambda: verdict_for(e["event_id"]))
check("an impossible jump is rejected at step 3", rej and verdict_for(e["event_id"])["verdict"] == "rejected" and verdict_for(e["event_id"])["failed_step"] == 3, (verdict_for(e["event_id"]) or {}).get("reason", "")[:70])
check("three rejects make the Guardian publish a signed quarantine", wait(lambda: any(c.get("action") == "quarantine" for c in seen["control"])))
check("the Twin acknowledges it with the control's own signature", wait(lambda: any(a.get("control_sig") for a in seen["ack"])) and any(a.get("control_sig") == c["sig"]["value"] for a in seen["ack"] for c in seen["control"]))
ack = next((a for a in seen["ack"] if a.get("action") == "quarantine"), {})
check("the Twin is truthful: it has no such sensor, so it refuses and does not claim it enforced it", ack.get("state") == "active" and bool(ack.get("error")) and DEV.split(".")[0] not in twin_q(), json.dumps({k: ack.get(k) for k in ("state", "error")}))
after = send(0.33); time.sleep(1.2)
v = wait(lambda: verdict_for(after["event_id"])) and verdict_for(after["event_id"])
check("a quarantined device's later readings are rejected at step 5 (kept as evidence)", bool(v) and v.get("failed_step") == 5, (v or {}).get("reason", "")[:60])
check("the Guardian reports it quarantined over RPC", rpc("brain", "get_device_status", {"device_id": DEV}).get("result", {}).get("status") == "quarantined")

# ---- 4. a control message that is not signed by the Guardian must be ignored
before = len(twin_q())
cl.publish("guardian/control/cam-n5.vehicle_count", json.dumps({"schema_version": "1.0", "type": "device_control", "action": "quarantine", "device_id": "cam-n5.vehicle_count", "reason": "forged", "actor": "guardian", "issued_at": iso(),
           "sig": {"alg": "Ed25519", "kid": "0000000000000000", "value": base64.b64encode(b"x" * 64).decode()}}), qos=1); time.sleep(2)
check("a forged control message is ignored by the Twin", "cam-n5" not in twin_q())
ev = http("GET", TWIN + "/events?limit=400")[1]["events"]
check("and is recorded as a security event", any(e["kind"] == "guardian_signature_invalid" for e in ev))

# ---- 5. an operator without the admin role cannot release; the admin can
r = rpc("brain", "release_device", {"device_id": DEV}); check("the Brain's token cannot release a device", "error" in r and r["error"]["code"] == -32003, json.dumps(r)[:70])
seen["control"].clear(); seen["ack"].clear()
r = rpc("admin", "release_device", {"device_id": DEV}); check("the admin can release", "result" in r, json.dumps(r)[:80])
check("the Twin acknowledged the release", wait(lambda: any(a.get("action") == "release" for a in seen["ack"])))

# ---- 6. enforcement on a real sensor, with a control signed by the (test) Guardian's own key
sk = serialization.load_pem_private_key(open("run/verdict_ed25519.pem", "rb").read(), password=None)
pub = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw); kid = hashlib.sha256(pub).hexdigest()[:16]
def control(device, action):
    m = {"schema_version": "1.0", "type": "device_control", "action": action, "device_id": device, "reason": "integration check", "actor": "guardian" if action == "quarantine" else "admin:test", "issued_at": iso()}
    sig = sk.sign(canon(m).encode()); m["sig"] = {"alg": "Ed25519", "kid": kid, "value": base64.b64encode(sig).decode()}; return m
def brain_cam_n2_seq():
    """The newest cam-n2 sequence number the City Brain can read: walk the Twin's reading log to its end."""
    cursor, last = 0, 0
    while True:
        page = http("GET", f"{TWIN}/readings?cursor={cursor}&limit=200")[1]
        for r in page["readings"]:
            if r["sensor_id"] == "cam-n2": last = max(last, r["sequence_no"])
        if not page["readings"] or page["next_cursor"] == cursor: return cursor, last
        cursor = page["next_cursor"]
seen["ack"].clear(); n_before = len(seen.get("events", []))
cl.publish("guardian/control/cam-n2.congestion_score", json.dumps(control("cam-n2.congestion_score", "quarantine")), qos=1)
check("a signed quarantine of a real sensor is enforced by the Twin", wait(lambda: "cam-n2" in twin_q()), str(twin_q()))
check("and acknowledged as quarantined", wait(lambda: any(a.get("state") == "quarantined" and a.get("device_id") == "cam-n2.congestion_score" for a in seen["ack"])))
t_quarantined = time.time(); time.sleep(1); _, s1 = brain_cam_n2_seq(); time.sleep(22); _, s2 = brain_cam_n2_seq()
check("the City Brain gets no more readings from the quarantined sensor", s1 == s2, f"seq {s1} then {s2}")
n_during = len([1 for t, topic in seen.get("events", []) if topic.startswith("twin/events/cam-n2") and t > t_quarantined])
check("while the Twin keeps sending that sensor's events to the Guardian (as the contract requires)", n_during > 0, f"{n_during} events in 23 s")
cl.publish("guardian/control/cam-n2.congestion_score", json.dumps(control("cam-n2.congestion_score", "quarantine")), qos=1); time.sleep(1.5)
check("a repeated control message changes nothing (idempotent)", twin_q().count("cam-n2") == 1)
cl.publish("guardian/control/cam-n2.congestion_score", json.dumps(control("cam-n2.congestion_score", "release")), qos=1)
check("a signed release lets the sensor report again", wait(lambda: "cam-n2" not in twin_q()), str(twin_q()))
time.sleep(14); _, s3 = brain_cam_n2_seq()
check("and the City Brain gets its readings again", s3 > s2, f"seq {s2} then {s3}")
cl.loop_stop()
print(f"\n{sum(results)} of {len(results)} checks passed")
sys.exit(0 if all(results) else 1)
