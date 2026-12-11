/* Live views: Traffic, Sensors, Emergency, Environment, Guardian and the bottom chart, drawn from the running triplet
   (twin/docs/ui-widget-sources.md). Every widget shows the Twin's or a partner's data, a labelled estimate, or nothing.
   Runs only in live mode (live.js); opened any other way the page keeps its sample views.
   Sources: Twin /responses, /flood, /live/agents, /estimates/forecast, /estimates/risk; Guardian /api/sensors and
   /api/threat through this page's server, which adds the key. Uses globals of index.html and window.LIVE_CORE. */
(function () {
  "use strict";
  const C = window.LIVE_CORE;
  if (!C) return;
  const { L, use, onStart, postAbs } = C;

  use("responses", "/twin/responses", 1, null, ["traffic", "emergency"]);
  use("flood", "/twin/flood", 1, j => { (j.zones || []).forEach(z => { S.pumps[z.id] = !!z.pump_on; }); }, ["environment"]);
  use("agents", "/twin/live/agents", 2, null, ["traffic", "citizens"]);
  use("forecast", "/twin/estimates/forecast", 5, null, ["traffic"]);
  use("risk", "/twin/estimates/risk", 3, null, ["emergency"]);
  use("gsensors", "/guardian/api/sensors", 1, null, ["guardian", "sensors"]);
  use("threat", "/guardian/api/threat", 1, null, ["guardian"]);

  const pct = v => v == null ? "n/a" : Math.round(v * 100) + "%";
  const GTYPE = { rain_gauge: "Rain gauge", unit_status: "Unit status", flow_meter: "Flow meter" };   // Guardian type ids the page does not name
  const silent = layer => `<div class="mut" style="font-size:11.5px;padding:6px 0">The ${layer} is not answering: nothing to show.</div>`;
  const estimate = () => Pill("Estimate (rule-based)", "a");
  const since = () => L.congSince || "since this page opened";

  /* ---------- Traffic ---------- */
  function forecastCard() {
    const f = L.data.forecast;
    if (!f) return Card("Congestion forecast", L.down.forecast ? silent("Twin") : `<div class="mut">Waiting for the Twin.</div>`, { right: estimate() });
    if (!f.available || !(f.forecast || []).length)
      return Card("Congestion forecast", `<div class="mut" style="font-size:11.5px">Not enough history yet: the trend needs ${f.method ? f.method.min_points : "a few"} city hours of congestion.</div>`, { right: estimate() });
    const rows = f.forecast.map(p => `<tr><td>+${p.horizon_h} h <span class="mut">(${pad(p.city_hour)}:00)</span></td><td><b>${pct(p.congestion_score)}</b></td><td class="mut">${pct(p.low)} to ${pct(p.high)}</td></tr>`).join("");
    const m = f.method || {};
    return Card("Congestion forecast", `<table class="tbl"><thead><tr><th>Horizon</th><th>Congestion</th><th>Band</th></tr></thead><tbody>${rows}</tbody></table>`
      + `<details style="margin-top:6px"><summary class="mut" style="font-size:11px">How it is estimated</summary><div class="mut" style="font-size:11px;line-height:1.5">`
      + `The recent trend of the city's congestion (last ${esc(m.trend_points || "")} city hours) blended with this city's hour-of-day profile. `
      + `Trend weight ${esc(m.trend_weight || "")}. Band: ${esc(m.band || "")}. Computed by the Twin.</div></details>`, { right: estimate() });
  }
  function highlights() {
    const cams = SENSORS.filter(s => s.type === "traffic_camera" && s.live).slice(0, 3);
    const crit = S.alerts.find(a => a.sev === "critical");
    const thumbs = cams.map((s, i) => CamThumb(s.id, `${Math.round(s.m.vehicle_count ?? 0)} vehicles · ${Math.round(s.m.avg_speed_kmh ?? 0)} km/h`,
      { seed: 3 + i * 6, size: i ? [160, 90] : [320, 160], at: [s.x, s.y] }));
    if (crit) thumbs.push(CamThumb(crit.kind === "fire" ? "Fire" : "Incident", crit.title, { seed: 5, size: [160, 90], at: [crit.x, crit.y], fm: "close" }));
    return Card("Recent Highlights", (thumbs[0] || `<div class="mut">No camera reading yet.</div>`)
      + (thumbs.length > 1 ? `<div class="grid2" style="margin-top:8px">${thumbs.slice(1, 3).join("")}</div>` : "")
      + `<div class="mut" style="font-size:11px;margin-top:6px">Pictures are drawn by the page; the captions are the cameras' own readings.</div>`);
  }
  function viewTraffic() {
    const cong = Math.round(S.congestion * 100);
    const resp = ((L.data.responses || {}).responses) || [];
    const agents = (L.data.agents || {}).agents;
    const peds = agents ? agents.filter(a => a.kind !== "car").length : "n/a";
    const left = [
      Card("City congestion", `<div class="grid2" style="grid-template-columns:110px 1fr;align-items:center"><div><div class="mut" style="margin-bottom:6px">${ic("car", 18)}</div><div class="big" data-bind="cong">${cong}<small> %</small></div><div class="mut" style="font-size:11px;margin-top:4px">Mean over the cameras</div></div><div data-chart="congNow">${lineChart(S.congHist, { h: 82, cur: .96 })}<div class="axis"><span>${since()}</span><span>Now</span></div></div></div>`),
      `<div class="grid2">${Stat("barrier", resp.filter(r => r.road_closed).length, "", "Roads closed")}${Stat("warn", S.incidents.length, "", "Open incidents")}</div>`,
      Card("Vehicles on the road", `<div class="big" data-bind="vehN">${Math.round(camStats().veh)}</div><div data-chart="vehC">${lineChart(S.vehHist, { grad: false, color: "#40c9d9", h: 80, max: Math.max(10, ...S.vehHist) })}</div><div class="axis"><span>Earlier</span><span>Now</span></div>`),
      Card("Average speed", `<div class="big" data-bind="spdN">${Math.round(camStats().spd)}<small> km/h</small></div><div data-chart="spdC">${lineChart(S.spdHist, { grad: false, color: "#ffb84d", h: 80, max: 60 })}</div><div class="axis"><span>Earlier</span><span>Now</span></div>`),
      Card("Cameras compared", `<div data-chart="camB">${camBars()}</div>`),
      Card("Traffic cameras", `<table class="tbl"><thead><tr><th>Camera</th><th>Vehicles</th><th>Speed</th><th>Congestion</th><th>Verdict</th></tr></thead><tbody>${SENSORS.filter(s => s.type === "traffic_camera").map(s => `<tr><td class="mono">${s.id}</td><td>${Math.round(s.m.vehicle_count ?? 0)}</td><td>${Math.round(s.m.avg_speed_kmh ?? 0)} km/h</td><td>${pct(s.m.congestion_score)}</td><td class="${s.status === "trusted" ? "grn" : "red"}">${s.status}</td></tr>`).join("")}</tbody></table>`),
      Card("On the road", `<div class="grid3">${Stat("car", L.traffic ? L.traffic.cars_on_road : "n/a", "", "Cars")}${Stat("user", peds, "", "Pedestrians")}${Stat("siren", S.units.filter(u => u.state !== "idle").length, "", "Units active")}</div>`),
      forecastCard(),
    ];
    return { left: left.join(""), right: highlights() + AlertsPanel(), bottom: Timeline() };
  }

  /* ---------- Sensors: the readings as sent, and the Guardian's own view of the sensor ---------- */
  function guardianSensor(id) {
    const g = ((L.data.gsensors || {}).sensors || []).find(x => x.sensor_id === id);
    if (!g) return L.down.gsensors ? `<div class="kv2">Guardian<b class="mut">not answering</b></div>` : `<div class="kv2">Guardian<b class="mut">not seen yet</b></div>`;
    return `<div class="kv2">Guardian trust<b class="${g.trust === "trusted" ? "grn" : "red"}">${esc(g.trust)} (${(g.trust_score ?? 0).toFixed(2)})</b></div>`
      + `<div class="kv2">State<b>${esc(g.state)}</b></div><div class="kv2">Strikes<b>${g.strikes ?? 0}</b></div>`
      + `<div class="kv2">Last verdict<b class="mono">${esc(g.verdict_id || "none")}</b></div>`
      + (g.contained ? `<div class="kv2">Contained<b class="red">${esc(typeof g.contained === "string" ? g.contained : JSON.stringify(g.contained))}</b></div>` : "");
  }
  const origSensors = window.viewSensors;
  function viewSensors() {
    const v = origSensors();
    const s = SENSORS.find(x => x.id === S.sel) || SENSORS[0];
    if (!s) return v;
    v.left = v.left.replace("Reading history, 24 h", "Reading history, last readings")
      .replace(/<span>00:00<\/span><span>12:00<\/span><span>18:00<\/span><span>Now<\/span>/, "<span>Earlier</span><span>Now</span>")
      .replace(/<div class="kv2">HMAC<b class="grn">valid<\/b><\/div>/, `<div class="kv2">HMAC<b class="mono">${esc(((s.recent || [])[0] || {}).hmac || "n/a")}...</b></div>${guardianSensor(s.id)}`);
    if (S.selTab !== "Overview" && S.selTab !== "Settings") {
      const km = KEYM[s.type];
      const rows = (s.recent || []).map(r => `<tr><td class="mono">${r.seq}</td><td class="mut">${new Date(r.ts).toLocaleTimeString("en-GB")}</td><td>${km ? km[2](r.value[km[0]] ?? (s.type === "rainfall" ? r.value.rainfall_mm_h : undefined)) : ""}</td><td class="mono mut">${esc(r.hmac)}...</td></tr>`).join("");
      v.left = v.left.replace(/<table class="tbl">[\s\S]*?<\/table>/, `<table class="tbl"><thead><tr><th>seq</th><th>time</th><th>${km ? km[1] : "value"}</th><th>hmac</th></tr></thead><tbody>${rows || `<tr><td colspan="4" class="mut">No reading since this page opened.</td></tr>`}</tbody></table>`);
    }
    return v;
  }

  /* ---------- Emergency: plus the risk by place ---------- */
  function riskCard() {
    const r = L.data.risk;
    if (!r) return Card("Risk by place", L.down.risk ? silent("Twin") : `<div class="mut">Waiting for the Twin.</div>`, { right: estimate() });
    const w = r.weights || {};
    const rows = (r.zones || []).slice().sort((a, b) => b.risk - a.risk).map(z => `<div style="padding:7px 0"><div class="row between"><span>${esc(ZNAME(z.zone_id))}</span><span style="color:${z.risk > .7 ? "var(--red)" : z.risk > .45 ? "var(--amb)" : "var(--grn)"}">${pct(z.risk)}</span></div><div class="pbar" style="margin-top:5px"><i style="width:${Math.round(z.risk * 100)}%;background:${z.risk > .7 ? "var(--red)" : z.risk > .45 ? "var(--amb)" : "var(--grn)"}"></i></div><div class="mut" style="font-size:10.5px;margin-top:3px">${Object.entries(z.parts || {}).map(([k, v]) => `${k} ${pct(v)}`).join(" · ")}</div></div>`).join("");
    return Card("Risk by place", rows + `<div class="mut" style="font-size:11px;margin-top:6px">Weights: ${Object.entries(w).map(([k, v]) => `${k} ${v}`).join(", ")}. Computed by the Twin.</div>`, { right: estimate() });
  }
  const ZNAME = id => (ZONES.find(z => z.id === id) || {}).name || id;
  const origEmergency = window.viewEmergency;
  function viewEmergency() { const v = origEmergency(); v.left += riskCard(); return v; }

  /* ---------- Environment: pump states from the Twin ---------- */
  const origEnvironment = window.viewEnvironment;
  function viewEnvironment() {
    const v = origEnvironment();
    v.right = v.right.replace("Pump toggles send set_pump_state to the Twin.", "Pump states from the Twin. Pumps are switched by the City Brain through the Guardian.");
    return v;
  }

  /* ---------- Guardian: its verdict counts, threat level and per-sensor trust, with the operator release ---------- */
  function byType() {
    const bt = (L.gstats || {}).by_type || {};
    const rows = Object.entries(bt).map(([t, c]) => { const bad = (c.total || 0) - (c.trusted || 0), tot = c.total || 1;
      return `<div style="padding:5px 0"><div class="row between" style="font-size:11.5px;margin-bottom:4px"><span>${esc(GTYPE[t] || TYPE_NAME[t] || t)}</span><span class="mut">${c.total}</span></div><div style="display:flex;height:7px;border-radius:4px;overflow:hidden;background:rgba(255,255,255,.06)"><i style="width:${c.trusted / tot * 100}%;background:#4ade80"></i><i style="width:${bad / tot * 100}%;background:#ff5a63"></i></div></div>`; }).join("");
    return (rows || `<div class="mut">No verdict in the last hour.</div>`) + `<div class="legend" style="margin-top:6px"><span><i style="background:#4ade80"></i>Trusted</span><span><i style="background:#ff5a63"></i>Not trusted</span></div>`;
  }
  function containment() {
    const gs = (L.data.gsensors || {}).sensors;
    if (!gs) return Card("Containment", L.down.gsensors ? silent("Guardian") + L.quarantined.map(d => `<div class="mono">${esc(d.device_id)} <span class="mut">quarantined at the Twin</span></div>`).join("") : `<div class="mut">Waiting for the Guardian.</div>`);
    const held = g => !!(g.contained || g.cut_off) || g.trust !== "trusted";
    const silentOnes = gs.filter(g => g.state === "NOT_SEEN").length;   // registered with the Guardian, never sent a reading
    const list = gs.filter(g => g.state !== "NOT_SEEN").sort((a, b) => held(b) - held(a));
    return Card("Containment", list.map(g => `<div class="unit" style="grid-template-columns:16px 1fr auto">${stIc(g.trust === "trusted" ? "#4ade80" : "#ff5a63")}<div><div class="mono">${esc(g.sensor_id)}</div><div class="mut" style="font-size:11px">${esc(g.trust)} ${(g.trust_score ?? 0).toFixed(2)} · ${esc(g.state)}${g.strikes ? ` · ${g.strikes} strikes` : ""}${g.contained ? " · contained" : ""}</div></div>${g.contained || g.cut_off ? `<button class="btn sm pri" data-act="liveRelease" data-id="${esc(g.sensor_id)}">Release</button>` : ""}</div>`).join("")
      + (silentOnes ? `<div class="mut" style="font-size:11px;margin-top:6px">${silentOnes} more registered with the Guardian, no reading yet (emergency callers send only when they call).</div>` : ""),
      { right: `<span class="mut" style="font-weight:400;font-size:11px">from the Guardian</span>` });
  }
  function viewGuardian() {
    const tot = ((L.gstats || {}).totals) || {}, total = tot.total || 0, trusted = tot.trusted || 0, th = L.data.threat;
    const left = [
      Card("Verdicts, last hour", total ? `<div class="row" style="gap:18px">${donut([{ v: trusted, c: "#4ade80" }, { v: total - trusted, c: "#ff5a63" }], { center: Math.round(trusted / total * 100) + "%" })}<div style="display:flex;flex-direction:column;gap:6px"><div><span class="grn">${num(trusted)}</span> trusted</div><div><span class="red">${num(total - trusted)}</span> not trusted</div><div class="mut">${L.quarantined.length} quarantined at the Twin</div></div></div>` : `<div class="mut">No verdict in the last hour.</div>`),
      `<div class="grid2">${Stat("shield", th ? th.level : "n/a", "", "Threat level (Guardian)")}${Stat("shield", th ? th.contained : "n/a", "", "Sensors contained")}</div>`,
      Card("Verdicts by sensor type", byType()),
    ];
    return { left: left.join(""), right: sentCard() + containment() + AlertsPanel(["guardian"]), bottom: Timeline() };
  }
  async function release(el) {
    const id = el.dataset.id;
    const r = await postAbs(`/guardian/api/sensors/${encodeURIComponent(id)}/actions`, { action: "clear_quarantine", reason: "operator release from the Twin UI" });
    toast(r.ok ? `Guardian released ${id}` : `Guardian refused: ${(r.j && (r.j.detail || r.j.message)) || "HTTP " + r.status}`);
  }

  /* ---------- the bottom chart: the city's congestion per simulated minute, as the Twin recorded it ---------- */
  function Timeline() {
    const pts = (L.congPoints || []).slice(-96), n = Math.max(pts.length, 1);
    const bars = pts.map((p, i) => { const v = p.congestion_score || 0, x = 4 + i * 92 / n;
      return `<rect x="${x.toFixed(2)}%" y="${(50 - v * 46).toFixed(1)}" width="${Math.max(.4, 92 / n * .6).toFixed(2)}%" height="${(v * 46).toFixed(1)}" fill="${v > .66 ? "#ff5a63" : v > .4 ? "#ffb84d" : "#5b5b6e"}" rx="1"/>`; }).join("");
    return `<div class="timeline"><div class="tl-h"><span>City congestion per simulated minute, ${esc(since())}, scale 0 to 100%</span><span>Live</span></div><svg viewBox="0 0 100 50" preserveAspectRatio="none">${bars}</svg>${pts.length ? "" : `<div class="mut" style="font-size:11px">No point recorded yet in this run.</div>`}</div>`;
  }

  onStart(() => {
    Object.assign(window, { viewTraffic, viewSensors, viewEmergency, viewEnvironment, viewGuardian, Timeline });
    A.liveRelease = release;
    S.cursorHour = null;
  });
})();
