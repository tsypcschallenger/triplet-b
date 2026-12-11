/* Live mode. When this page is served by twin/tools/ui_live/serve.py, it shows the running Twin, and through the Twin
   the Guardian and the City Brain. Opened any other way (from disk, or a plain static server) nothing here runs and the
   page keeps its sample data.
   Live: every sensor and its Guardian verdict, quarantine, congestion and its history, cars on the road and their speed,
   verdict counts, the links between the layers and the messages on them, units, incidents, alerts, the action log,
   the city clock, and the scenario buttons of the Test Book.
   Not live, and said so in the bar: the 3D traffic and crowd are drawn by the page, and the citizens and their profiles
   are prepared offline. Incidents are placed by zone on the drawing, which is not the Twin's own geometry.
   The console's own actions are off: in the triplet, actions come from the City Brain through the Guardian.
   Uses globals of index.html: S, SENSORS, KEYM, TYPE_NAME, ZONES, STATIONS, FIRE_B, mkSensor, mkAlert, render,
   renderPanelsKeepFocus, renderChrome, toast, $, $$, pad, clamp, lineChart, barChart, stepChart, camBars, routeTo. */
(function () {
  "use strict";
  const API = "/twin", POLL_MS = 2000, HIST = 24, KEEP_MSGS = 150, KEEP_ALERTS = 30, KEEP_LOGS = 40;
  const L = { on: false, since: "", seen: new Set(), outboxAfter: 0, verdict: {}, quarantined: [], traffic: null, conn: null,
              status: null, scenarios: [], lastRun: null, busy: false, errors: 0 };

  const get = p => fetch(API + p, { cache: "no-store" }).then(r => { if (!r.ok) throw new Error(`${p}: HTTP ${r.status}`); return r.json(); });
  const post = (p, body) => fetch(API + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
    .then(r => r.json().catch(() => ({})).then(j => ({ ok: r.ok, status: r.status, j })));

  /* ---------- extra sources: each view module (live-*.js) asks for what it shows ---------- */
  // use(name, url, every, apply, views): fetch `url` (a full path through this page's server: /twin/, /guardian/, /brain/)
  // every `every` polls; when its answer changes and one of `views` (rail tabs) is open, the panels are drawn again.
  // A source that fails keeps its last L.data[name] and sets L.down[name], so its widgets say the layer is not answering.
  const SOURCES = [], STARTERS = [];
  L.data = {}; L.down = {}; L.tick = 0;
  const use = (name, url, every, apply, views) => SOURCES.push({ name, url, every: every || 1, apply, views: views || [], last: "" });
  const onStart = fn => STARTERS.push(fn);
  const getAbs = p => fetch(p, { cache: "no-store" }).then(r => { if (!r.ok) throw new Error(`${p}: HTTP ${r.status}`); return r.json(); });
  async function pollSources() {
    const due = SOURCES.filter(s => L.tick % s.every === 0);
    await Promise.all(due.map(s => getAbs(s.url).then(j => {
      const text = JSON.stringify(j), wasDown = L.down[s.name];
      L.data[s.name] = j; L.down[s.name] = false; if (s.apply) s.apply(j);
      if ((text !== s.last || wasDown) && s.views.includes(S.domain)) L.dirty = true;
      s.last = text;
    }).catch(() => { if (!L.down[s.name] && s.views.includes(S.domain)) L.dirty = true; L.down[s.name] = true; })));
  }
  window.LIVE_CORE = { L, use, onStart, getAbs, post: (p, b) => post(p, b), postAbs: (p, body) => fetch(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then(r => r.json().catch(() => ({})).then(j => ({ ok: r.ok, status: r.status, j }))) };

  /* ---------- the page's types and the Twin's ---------- */
  const PAGE_TYPE = { rain_gauge: "rainfall" };
  const SKIP_TYPES = new Set(["unit_status"]);
  const safe = f => v => { try { return v === undefined || v === null || (typeof v === "number" && !isFinite(v)) ? "n/a" : f(v); } catch (e) { return "n/a"; } };
  KEYM.flow_meter = ["flow_rate_m3s", "Flow", v => v.toFixed(2) + " m3/s"];
  TYPE_NAME.flow_meter = "Flow meter";
  Object.keys(KEYM).forEach(t => { KEYM[t] = [KEYM[t][0], KEYM[t][1], safe(KEYM[t][2])]; });
  const KEPT_IDS = new Set(["wl-dip-1-2", "wl-dip-2-3", "aq-zone-01"]);   // the page reads these by name
  const verdictToStatus = t => t === "trusted" ? "trusted" : t === "untrusted" ? "distrusted" : null;

  function zoneSpot(zone, salt) {
    const z = ZONES.find(z => z.id === zone) || ZONES.find(z => z.id === "zone-03");
    const a = (salt * 2.399963) % (Math.PI * 2), r = 10 + (salt % 5) * 6;   // spread sensors of one zone around its anchor
    return [Math.round(z.x + Math.cos(a) * r), Math.round(z.y + Math.sin(a) * r)];
  }
  /* the Twin's streets in metres onto the drawing's south street: an approximate place along the street, not a map */
  const streetSpot = (x, zone) => zone && zone !== "zone-03" ? zoneSpot(zone, 0) : [Math.round(clamp(40 + ((x ?? 80) + 20) / 200 * 380, 20, 440)), 185];

  function histValue(s) {
    const m = s.m;
    return clamp(s.type === "air_quality" ? (m.aqi ?? 0) / 150 : s.type === "water_level" ? (m.level_m ?? 0) / 1.2 : s.type === "rainfall" ? (m.mm_per_hr ?? 0) / 40
      : s.type === "building_fire" ? (m.temp_c ?? 0) / 120 : s.type === "flow_meter" ? (m.flow_rate_m3s ?? 0) / 2 : (m.congestion_score ?? m.confidence ?? m.caller_confidence ?? .3), 0, 1);
  }
  const grow = (arr, v) => { arr.push(v); while (arr.length > HIST) arr.shift(); if (arr.length === 1) arr.push(v); };

  /* ---------- sensors ---------- */
  let nextSalt = 1;
  function applySensors(readings) {
    const live = new Set();
    readings.forEach(r => {
      if (SKIP_TYPES.has(r.type)) return;
      const type = PAGE_TYPE[r.type] || r.type;
      if (!KEYM[type]) return;
      live.add(r.sensor_id);
      let s = SENSORS.find(x => x.id === r.sensor_id);
      if (!s) {
        const [x, y] = zoneSpot(r.zone_id, nextSalt++);
        s = mkSensor(r.sensor_id, type, r.zone_id, x, y, { m: {}, approx: true });
        s.hist = [];
        SENSORS.push(s);
      }
      const v = { ...r.value };
      if (type === "rainfall") v.mm_per_hr = v.rainfall_mm_h ?? v.mm_per_hr;
      const fresh = s.seq !== r.sequence_no || !s.live;
      s.m = { ...s.m, ...v }; s.type = type; s.zone = r.zone_id; s.seq = r.sequence_no; s.live = true;
      s.interval = r.type === "water_level" || r.type === "flow_meter" ? 5 : s.interval;
      s.uptime = r.value.sim_time_s ?? s.uptime;
      if (fresh) {
        if (!s.live_hist) { s.hist = []; s.live_hist = true; s.recent = []; }
        grow(s.hist, histValue(s));
        s.recent.unshift({ seq: r.sequence_no, ts: r.timestamp, value: r.value, hmac: ((r.provenance || {}).hmac || "").slice(0, 12) });
        if (s.recent.length > 12) s.recent.length = 12;
      }
    });
    for (let i = SENSORS.length - 1; i >= 0; i--) if (!live.has(SENSORS[i].id) && !KEPT_IDS.has(SENSORS[i].id)) SENSORS.splice(i, 1);
    SENSORS.forEach(s => {
      const q = L.quarantined.some(d => s.id === d.device_id || s.id.startsWith(d.device_id + "-"));
      s.status = q ? "quarantined" : verdictToStatus(L.verdict[s.id]) || (s.live ? "trusted" : s.status);
      if (!live.has(s.id)) s.status = "quarantined";   // kept by name only: the Twin has not reported it
      delete s.fault;
    });
    const smoke = readings.some(r => r.type === "building_fire" && r.value.smoke_detected);
    FIRE_B.fire = smoke;
  }

  /* ---------- verdicts and the messages to the Guardian, from the outbox ---------- */
  function applyOutbox(page) {
    if ((page.latest || 0) < L.outboxAfter) { L.outboxAfter = 0; L.verdict = {}; }   // a restarted Twin numbers its outbox from 1 again
    const fresh = page.messages.filter(m => m.n > L.outboxAfter).reverse();
    L.outboxAfter = Math.max(L.outboxAfter, page.latest || 0);
    const count = { trusted: 0, untrusted: 0, other: 0 };
    fresh.forEach(m => {
      const t = m.outcome && m.outcome.trust;
      if (t) L.verdict[m.sensor_id] = t;
      count[t === "trusted" ? "trusted" : t === "untrusted" ? "untrusted" : "other"]++;
    });
    if (!fresh.length) return;
    const g = L.conn && L.conn.links.guardian, p50 = g && g.round_trip_ms ? g.round_trip_ms.p50 : null, last = fresh[fresh.length - 1];
    pushMsg({ from: "T", to: "G", layer: "G", ok: true, ms: p50, route: "POST /v1/readings",
      label: `readings ×${fresh.length}: ${count.trusted} trusted${count.untrusted ? `, ${count.untrusted} untrusted` : ""}`,
      body: JSON.stringify({ ...last, outcome: undefined }, null, 0),
      note: "Signed readings sent to the Guardian since the last look, with its verdicts. The signature is shown as a fingerprint." });
  }

  /* ---------- the timeline: alerts, incidents, the action log, the messages ---------- */
  const ACC = { car_pedestrian: ["accident", "Pedestrian struck"], car_car: ["crash", "Car crash"], flooded_car: ["flood", "Car caught in the flood"],
                trapped_pedestrian: ["flood", "Pedestrian trapped by water"] };
  const ZNAME = id => (ZONES.find(z => z.id === id) || {}).name || id || "the city";
  function alert(sev, title, desc, zone, x, y, kind, ts) {
    const a = mkAlert(sev, title, desc, zone || "", x, y, kind); a.at = new Date(ts); S.alerts.unshift(a);
    if (S.alerts.length > KEEP_ALERTS) S.alerts.length = KEEP_ALERTS;
  }
  function log(who, act, txt, trust, ok, ts) {
    S.logs.unshift({ t: new Date(ts), who, act, txt, trust, ok }); if (S.logs.length > KEEP_LOGS) S.logs.length = KEEP_LOGS;
  }
  function addIncident(id, kind, label, x, y, sev) {
    if (!id || S.incidents.some(i => i.id === id)) return;
    S.incidents.push({ id, kind, label, x, y, sev });
    if (!S.dispatch.incident) S.dispatch.incident = id;
  }
  function closeIncident(id) { S.incidents = S.incidents.filter(i => i.id !== id); }

  function applyEvent(e) {
    const d = e.data || {}, ts = e.ts, k = e.kind;
    if (e.layer === "twin") {
      if (k === "live_reset") { S.incidents = []; S.alerts = []; S.dispatch.incident = ""; alert("normal", `New run ${d.run_id}: ${d.scenario}`, `The Twin restarted its city (seed ${d.seed}).`, "", 240, 185, "unit", ts); return true; }
      if (k === "sim_incident") {
        const [kind, label] = ACC[d.accident_kind] || ["accident", "Incident"], [x, y] = streetSpot(d.x, d.zone_id);
        addIncident(d.accident_id, kind, label, x, y, "critical");
        alert("critical", label, `The engine records ${d.accident_kind || "an incident"} (${d.accident_id}). Ground truth: the other layers learn of it only through reports.`, d.zone_id || "zone-03", x, y, kind, ts);
        return true;
      }
      if (k === "emergency_call_reading") {
        const [x, y] = streetSpot(d.location && d.location.x, d.zone_id);
        alert("warning", `Emergency call: ${d.category}`, `Caller ${d.caller_id} reports ${d.incident_id} (confidence ${Math.round((d.caller_confidence || 0) * 100)}%). Sent to the Guardian as a signed reading.`, d.zone_id, x, y, "accident", ts);
        return true;
      }
      if (k === "building_fire_reading") {
        const [x, y] = [FIRE_B.x + FIRE_B.w / 2, FIRE_B.y + FIRE_B.d / 2];
        if (d.smoke_detected) addIncident(d.incident_id, "fire", `Building fire ${d.building_id || ""}`.trim(), x, y, "critical"); else closeIncident(d.incident_id);
        alert(d.smoke_detected ? "critical" : "normal", d.smoke_detected ? `Fire in building ${d.building_id || d.sensor_id}` : `Smoke gone: ${d.building_id || d.sensor_id}`, e.message, d.zone_id, x, y, "fire", ts);
        return true;
      }
      if (k === "actuator_call_received" || k === "actuator_rejected" || k === "actuator_call_replayed") {
        log(d.requesting_layer === "guardian" ? "Guardian" : "City Brain", d.action || "call", e.message, d.trust_ref || "", k === "actuator_call_received", ts);
        pushMsg({ from: d.requesting_layer === "guardian" ? "G" : "B", to: "T", layer: d.requesting_layer === "guardian" ? "G" : "B", ok: k === "actuator_call_received", ms: null,
          label: `${d.action || "call"}${k === "actuator_rejected" ? ", refused" : ""}`, route: `POST /tools/${d.action || ""}`, body: JSON.stringify(d), note: e.message, kind: "call" });
        return true;
      }
      if (k === "unit_dispatched") { log("Twin", "dispatch_unit", e.message, "", true, ts); alert("normal", e.message, "", "", 240, 185, "unit", ts); return true; }
      if (k === "device_quarantined" || k === "device_released") { log("Guardian", k === "device_quarantined" ? "quarantine" : "release", e.message, "", true, ts); alert("warning", e.message, d.reason || "", "", 240, 185, "guardian", ts); return true; }
      if (/^sim_(scene_cleared|fire_extinguished)$/.test(k)) { closeIncident(d.accident_id || d.incident_id); return true; }
      if (k === "scenario_started" || k === "scenario_finished" || k === "scenario_failed") {
        alert(k === "scenario_failed" ? "critical" : "normal", e.message, k === "scenario_started" ? "Started from the Test Book." : "", "", 240, 185, "unit", ts); return true;
      }
      return false;
    }
    if (e.layer === "guardian") {
      if (k === "verdict_issued" && d.status && d.status !== "trusted") {
        if (d.sensor_id) L.verdict[d.sensor_id] = d.status;
        const s = SENSORS.find(s => s.id === d.sensor_id), x = s ? s.x : 240, y = s ? s.y : 185;
        alert("warning", `Guardian: ${d.sensor_id} ${d.status}`, (d.reasons || []).join("; ") || e.message, d.zone_id, x, y, "guardian", ts);
        pushMsg({ from: "G", to: "T", layer: "G", kind: "event", ok: true, ms: null, label: `verdict ${d.status}: ${d.sensor_id}`, route: "WebSocket /v1/ws/timeline", body: JSON.stringify(d), note: e.message });
        return true;
      }
      if (k === "guardian_containment" || k === "guardian_alert" || k === "guardian_error") {
        if (k === "guardian_containment") log("Guardian", d.action || "containment", e.message, "", true, ts);
        alert(k === "guardian_error" ? "critical" : "warning", e.message.slice(0, 90), "", d.zone_id, 240, 185, "guardian", ts);
        pushMsg({ from: "G", to: "T", layer: "G", kind: "event", ok: k !== "guardian_error", ms: null, label: k.replace("guardian_", ""), route: "WebSocket /v1/ws/timeline", body: JSON.stringify(d), note: e.message });
        return true;
      }
      return false;
    }
    if (e.layer === "city_brain") {
      if (k === "incident_candidate" || k === "incident_reported") {
        alert("normal", `City Brain: ${d.incident_id || "incident"} ${k === "incident_reported" ? "reported" : "tracked"}`, e.message, "", 240, 185, "unit", ts);
        pushMsg({ from: "B", to: "B", layer: "B", ok: true, ms: null, label: `${k.replace("_", " ")} ${d.incident_id || ""}`, route: "City Brain", body: JSON.stringify({ incident_id: d.incident_id, code: d.code, decision_id: d.decision_id }), note: e.message });
        return true;
      }
      if (k === "response_plan_updated" || k === "actuator_called") {
        const acts = (d.alternatives || []).map(a => `${a.action} (${a.status})`).join(", ");
        log("City Brain", k === "actuator_called" ? "actuator_called" : "plan", acts ? `${e.message} ${acts}` : e.message, "", true, ts);
        return true;
      }
      return false;
    }
    return false;
  }

  function pushMsg(m) {
    if (!S.msgs) return;
    S.msgs.push({ id: ++S.msgN, t: new Date(), ok: true, kind: "call", ms: null, body: "", note: "", ...m });
    if (S.msgs.length > KEEP_MSGS) S.msgs.shift();
  }

  /* ---------- units ---------- */
  const UNIT_STATION = { ambulance: "hospital", fire: "fire", police: "police" };
  function applyUnits(units) {
    units.forEach(t => {
      const st = UNIT_STATION[t.unit_type] || "hospital";
      let u = S.units.find(u => u.id === t.unit_id) || S.units.find(u => u.st === st && !u.live);
      if (!u) return;
      u.id = t.unit_id; u.live = true; u.eta = t.eta_seconds || 0;
      const inc = S.incidents.find(i => i.id === t.incident_id) || S.incidents[0];
      if (t.status !== u.state) {
        u.state = t.status; u.inc = t.incident_id;
        if (t.status === "en_route" && inc) u.path = routeTo(u, inc.x, inc.y);
        if (t.status === "returning") { const s = STATIONS[u.st]; u.path = [[u.x, 185], [s.x, 185], [s.x, s.y]]; }
        if (t.status === "idle") { const s = STATIONS[u.st]; u.path = []; u.x = s.x; u.y = s.y; u.inc = null; }
      }
      if (t.status === "on_scene" && inc) { u.path = []; u.x = inc.x; u.y = inc.y; }   // the page's own arrival timer must not send it home
    });
  }

  /* ---------- the links, from GET /connection ---------- */
  const when = iso => iso ? new Date(iso).toLocaleTimeString("en-GB") : "never";
  const ms = v => v == null ? "n/a" : Math.round(v) + " ms";
  window.guardianLink = function () {
    const c = L.conn, g = c && c.links.guardian, q = SENSORS.filter(s => s.status !== "trusted").length;
    if (!g) return "";
    return ConnRow("Readings to the Guardian", "Twin to Guardian · POST /v1/readings, one batch per tick", g.reachable, `${num(L.outboxAfter)} sent<br>median ${ms(g.round_trip_ms && g.round_trip_ms.p50)}, ${g.messages_per_s.toFixed(1)}/s`)
      + ConnRow("Timeline stream", "Guardian to Twin · WebSocket /v1/ws/timeline", g.reachable, `last answer ${when(g.last_success)}`)
      + ConnRow("Containment tools", "Guardian to Twin · POST /tools/quarantine_device, isolate_sensor, clear_quarantine", true, `${L.quarantined.length} quarantined<br>${q} sensor${q === 1 ? "" : "s"} not trusted`)
      + ConnRow("Signatures", "HMAC-SHA256 on every reading, sequence_no rises per sensor", true, `${SENSORS.length} sensors`)
      + (g.last_error ? ConnRow("Last error", "", false, esc(g.last_error)) : "");
  };
  window.brainLink = function () {
    const c = L.conn, p = c && c.links.brain_pull, t = c && c.links.brain_timeline;
    if (!p) return "";
    return ConnRow("Reading pull", "Brain to Twin · GET /readings?cursor= or MCP list_readings", p.reachable, `${p.messages_per_s.toFixed(1)} readings/s<br>last pull ${when(p.last_success)}`)
      + ConnRow("Actions", "Brain to Twin · POST /actuators/{action} or MCP tools", true, `${S.logs.filter(l => l.who === "City Brain").length} in the log`)
      + ConnRow("Events for its timeline", "Twin to Brain · CloudEvents twin.&lt;kind&gt;", t.configured ? t.reachable !== false : true, t.configured ? `${t.messages_per_s.toFixed(1)}/s` : "off (the Brain pulls)")
      + ConnRow("Verdict check", "The Brain asks the Guardian about every reading it pulls; each action must cite a verdict (trust_ref)", true, "required");
  };
  window.camStats = (function (orig) {
    return function () { const r = orig(); if (L.on && L.traffic) { r.veh = L.traffic.cars_on_road; r.spd = L.traffic.avg_speed_kmh; } return r; };
  })(window.camStats);

  function applyConnection(c) {
    L.conn = c;
    const g = c.links.guardian, b = c.links.brain_pull, cap = (a, v) => { a.push(v); a.shift(); };
    cap(S.latG, g.round_trip_ms ? g.round_trip_ms.p50 : 0); cap(S.latB, 0);
    cap(S.tpG, g.messages_per_s); cap(S.tpB, b.messages_per_s);
    cap(S.upG, g.reachable ? 1 : 0); cap(S.upB, b.reachable ? 1 : 0);
  }

  /* ---------- the page's tick, live: the same redraw, no sample drift ---------- */
  function liveTick() {
    const set = (k, v) => $$(`[data-bind="${k}"]`).forEach(n => { const t = [...n.childNodes].find(c => c.nodeType === 3); if (t) t.nodeValue = v; else n.textContent = v; });
    const cong = Math.round(S.congestion * 100);
    set("cong", cong);
    SENSORS.forEach(s => { const km = KEYM[s.type]; if (km) set("sc-" + s.id, km[2](s.m[km[0]])); });
    const sel = SENSORS.find(s => s.id === S.sel);
    if (sel) {
      Object.entries(sel.m).forEach(([k, v]) => set("m-" + k, typeof v === "number" ? (Math.abs(v) < 5 && v % 1 ? v.toFixed(2) : Math.round(v * 10) / 10) : v));
      set("seq", sel.seq); set("uptime", `sim ${Math.round(sel.uptime)} s`);
      const km = KEYM[sel.type]; if (km) set("hero", km[2](sel.m[km[0]]));
      const ch = $('[data-chart="sensHist"]'); if (ch && sel.hist.length > 1) ch.innerHTML = stepChart(sel.hist);
    }
    const chart = (k, h) => { const el = $(`[data-chart="${k}"]`); if (el) el.innerHTML = h; };
    if (S.congHist.length > 1) { chart("congNow", lineChart(S.congHist, { h: 82, cur: .96 }) + `<div class="axis"><span>${L.congSince || "Earlier"}</span><span>Now</span></div>`); chart("congOv", lineChart(S.congHist, { h: 90, cur: .96 })); }
    if (S.aqiHist.length > 1) chart("aqiC", lineChart(S.aqiHist, { grad: false, color: "#4ade80", max: 100, h: 80 }));
    if (S.rainHist.length > 1) chart("rainC", barChart(S.rainHist.slice(-14), { h: 80, color: "#4f9cff" }));
    if (S.vehHist.length > 1) chart("vehC", lineChart(S.vehHist, { grad: false, color: "#40c9d9", h: 80, max: 160 }));
    if (S.spdHist.length > 1) chart("spdC", lineChart(S.spdHist, { grad: false, color: "#ffb84d", h: 80, max: 60 }));
    chart("camB", camBars()); chart("linkG", guardianLink()); chart("linkB", brainLink());
    const cs = camStats(); set("vehN", Math.round(cs.veh)); set("spdN", Math.round(cs.spd));
    if (typeof connRefresh === "function") connRefresh();
    const aq = SENSORS.find(s => s.id === "aq-zone-01"), rain = SENSORS.find(s => s.type === "rainfall");
    if (aq) set("aqi", Math.round(aq.m.aqi ?? 0)); if (rain) set("rain", (rain.m.mm_per_hr ?? 0).toFixed(1));
    ["wl-dip-1-2", "wl-dip-2-3"].forEach(id => { const s = SENSORS.find(x => x.id === id); if (!s) return; const lv = s.m.level_m ?? 0;
      set("lv-" + id, lv.toFixed(2) + " m"); set("rd-" + id, (s.m.road_depth_m ?? 0).toFixed(2));
      $$(`[data-bind-w="lv-${id}"]`).forEach(n => { n.style.width = clamp(lv / 1.2 * 100, 0, 100) + "%"; n.style.background = lv > .5 ? "var(--red)" : "var(--acc)"; }); });
    S.units.forEach(u => set("eta-" + u.id, Math.ceil(u.eta)));
    set("vt", S.verdicts.trusted);
    const t = simNow(), h = t.getHours(), rn = rain ? rain.m.mm_per_hr ?? 0 : 0;
    const wi = rn > 2 ? ["rain", "#6aa8ff", "Rain, " + rn.toFixed(0) + " mm/h"] : S.theme === "morning" ? ["sun", "#ffb84d", "Clear"] : ["cloud", "#9aa8ff", "Cloudy"];
    $("#wx").innerHTML = `${ic(wi[0], 16, wi[1])} <span>${h % 12 || 12}:${pad(t.getMinutes())} ${h < 12 ? "AM" : "PM"}</span>`;
    $("#wx").title = "Weather from the Twin's rain gauge. The clock is the Twin's city clock";
  }

  /* ---------- one look at the Twin ---------- */
  async function poll() {
    if (L.busy) return; L.busy = true;
    try {
      const q = (p, f) => get(p).then(f);
      const [status] = await Promise.all([
        get("/live/status"),
        q("/quarantine", r => { L.quarantined = r.devices; }),
        q("/connection", applyConnection),
        q(`/outbox?limit=500&after=${L.outboxAfter}`, applyOutbox),
      ]);
      L.status = status; L.traffic = status.traffic;
      const [sensors, units, stats, timeline, hist] = await Promise.all([
        get("/sensors"), get("/units"), get("/guardian/stats?window=3600"),
        get(`/timeline?limit=400${L.since ? "&since=" + encodeURIComponent(L.since) : ""}`), get("/live/congestion"),
      ]);
      applySensors(sensors.readings);
      let changed = false;
      timeline.events.forEach(e => {
        const key = e.ts + e.layer + e.kind + e.message;
        if (L.seen.has(key)) return; L.seen.add(key);
        if (e.ts > L.since) L.since = e.ts;
        if (applyEvent(e)) changed = true;
      });
      if (L.seen.size > 20000) L.seen = new Set([...L.seen].slice(-5000));
      applyUnits(units.units);
      await pollSources(); L.tick++;
      // numbers the Twin computed
      if (L.traffic) S.congestion = L.traffic.congestion_score;
      L.congPoints = hist.points; L.congSinceIso = hist.since;
      const pts = hist.points.map(p => p.congestion_score);
      S.congHist.length = 0; (pts.length ? pts.slice(-HIST) : []).forEach(v => S.congHist.push(v)); S.congHist.push(S.congestion);
      if (S.congHist.length === 1) S.congHist.push(S.congestion);
      L.congSince = hist.since ? "since " + new Date(hist.since).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "since this page opened";
      L.gstats = stats;
      const tot = stats.totals || {};
      S.verdicts = { trusted: tot.trusted || 0, distrusted: (tot.total || 0) - (tot.trusted || 0), quarantined: L.quarantined.length };
      const aq = SENSORS.find(s => s.id === "aq-zone-01"), rain = SENSORS.find(s => s.type === "rainfall");
      if (aq && aq.m.aqi != null) grow(S.aqiHist, aq.m.aqi); if (rain && rain.m.mm_per_hr != null) grow(S.rainHist, rain.m.mm_per_hr);
      if (L.traffic) { grow(S.vehHist, L.traffic.cars_on_road); grow(S.spdHist, L.traffic.avg_speed_kmh); }
      // the city clock: 08:00 at the start of a run, one city hour per simulated minute
      SIMBASE = 8 * 60; SIMMS = status.sim_time_s * 60 * 1000;
      if (S.paused !== !!status.paused || S.speed !== status.speed) { S.paused = !!status.paused; S.speed = status.speed; renderChrome(); }
      L.errors = 0;
      bar();
      if (changed || L.dirty) { L.dirty = false; renderPanelsKeepFocus(); renderChrome(); } else liveTick();
    } catch (err) {
      L.errors++; bar(String(err.message || err));
    } finally { L.busy = false; }
  }

  /* ---------- the live bar: what is live, the layers, the Test Book ---------- */
  function bar(error) {
    let el = document.getElementById("liveBar");
    if (!el) {
      el = document.createElement("div"); el.id = "liveBar";
      el.style.cssText = "position:fixed;left:50%;top:96px;transform:translateX(-50%);z-index:60;display:flex;gap:10px;align-items:center;"
        + "padding:6px 12px;border-radius:12px;background:rgba(20,21,32,.92);border:1px solid rgba(255,255,255,.12);color:#e8e9f2;font:12px system-ui;"
        + "box-shadow:0 6px 20px rgba(0,0,0,.35);max-width:96vw;flex-wrap:wrap;justify-content:center";
      document.body.appendChild(el);
      el.addEventListener("click", ev => { const b = ev.target.closest("[data-live-run]"); if (b) runScenario(b.dataset.liveRun); });
    }
    const c = L.conn, dot = (ok, name) => `<span title="${name}"><i style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px;background:${ok ? "#4ade80" : ok === null ? "#8b8b9c" : "#ff5a63"}"></i>${name}</span>`;
    const st = L.status || {}, run = L.lastRun;
    el.innerHTML = `<b style="color:#4ade80">LIVE</b>`
      + dot(L.errors === 0, "Twin") + dot(c ? c.links.guardian.reachable : null, "Guardian") + dot(c ? c.links.brain_pull.reachable : null, "City Brain")
      + `<span class="mut">run ${st.run_id ?? "?"} · ${esc(st.scenario || "")} · ${st.world || ""}</span>`
      + L.scenarios.map(s => `<button class="btn sm" data-live-run="${s.id}" title="${esc(s.name)} (seed ${s.seed})">${s.id.toUpperCase()}</button>`).join("")
      + (run ? `<span class="mut">${esc(run)}</span>` : "")
      + `<span class="mut" title="Cars and people on the map are drawn by the page; citizens and profiles are prepared offline. Incidents are placed by zone.">3D traffic illustrative</span>`
      + (error ? `<span style="color:#ff5a63">${esc(error.slice(0, 80))}</span>` : "");
  }

  async function runScenario(id) {
    const r = await post(`/scenarios/${id}/run`, { speed: 4 });
    L.lastRun = r.ok ? `${id.toUpperCase()} started (seed ${r.j.seed})` : `${id.toUpperCase()}: ${(r.j && r.j.detail) || "HTTP " + r.status}`;
    toast(L.lastRun); bar();
  }

  async function control(body) {
    const r = await post("/live/control", body);
    toast(r.ok ? (body.action === "speed" ? `Twin speed ${body.speed}x` : body.action === "pause" ? "Twin paused" : "Twin running") : `Twin refused: ${(r.j && r.j.detail) || "HTTP " + r.status}`);
    poll();
  }

  /* ---------- the console's own actions are off ---------- */
  const OFF = ["connCut", "quickDispatch", "dispatch", "recall", "pump", "pumpOn", "toggleBarrier", "broadcast", "quarantine", "clearq", "quarantineToggle", "fault", "acPower", "acMode"];
  function disableActions() {
    OFF.forEach(k => { if (typeof A[k] === "function") A[k] = () => toast("Live: actions come from the City Brain through the Guardian. This console watches."); });
  }

  /* ---------- the connection tab says its traffic is live ---------- */
  function liveConnectionTab() {
    if (typeof window.viewConnection !== "function") return;
    const orig = window.viewConnection;
    window.viewConnection = function () {
      const v = orig();
      v.right = v.right.replace("sample traffic, real routes", "live traffic").replace(/<button[^>]*data-act="connCut"[^>]*>[^<]*<\/button>/g, "");
      v.left = v.left.replace("Brain round trip, median", "Brain round trip: not measured by the Twin");
      v.left = v.left.replace("Sample values: the Twin does not measure round trips yet.", "From the Twin's GET /connection: the Guardian's send-to-verdict round trip and reachability, the Brain's pulls.");
      return v;
    };
    window.connTick = function () {};
    S.cut = { G: false, B: false };
    [S.latG, S.latB, S.tpG, S.tpB, S.upG, S.upB].forEach(a => a.fill(0));   // no sample history: the series start now
  }

  /* ---------- start: only when the Twin answers through this page's server ---------- */
  async function start() {
    try {
      const h = await fetch(API + "/health", { cache: "no-store" });
      if (!h.ok) return;
      L.scenarios = (await get("/scenarios")).scenarios;
    } catch (e) { return; }
    L.on = true; window.LIVE = L;
    S.alerts = []; S.incidents = []; S.logs = []; S.msgs = []; S.dispatch.incident = "";
    S.aqiHist.length = 0; S.rainHist.length = 0; S.vehHist.length = 0; S.spdHist.length = 0;
    FIRE_B.fire = false;
    disableActions(); liveConnectionTab();
    A.paused = () => control({ action: S.paused ? "resume" : "pause" });
    A.speed = el => control({ action: "speed", speed: +el.dataset.v });
    STARTERS.forEach(fn => { try { fn(); } catch (e) { console.error("live module", e); } });
    window.tick = liveTick;
    await poll(); render(); renderChrome();
    setInterval(poll, POLL_MS);
  }
  start();
})();
