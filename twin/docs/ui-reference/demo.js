/* The proof page (demo.html): one seeded run followed across the three layers, with what was imported to run it.
   Everything shown is read from the layers through the page's proxy (serve.py), which adds each layer's key on the server.
   Nothing here is computed: an event is shown when a layer logged it, a step lights when its event exists.
   Small parts, one job each: api, steps (the strip), panes (one per layer), imports, run (the button), poll (the loop). */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hhmmss = ts => (ts || "").slice(11, 19);
  const SCENARIO = "t1", SPEED = 8;

  /* ---- api: read-only GETs through the proxy, one POST each for the run ---- */
  const get = path => fetch(path).then(r => (r.ok ? r.json() : Promise.reject(r.status)));
  const post = (path, body) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
    .then(async r => ({ ok: r.ok, status: r.status, j: await r.json().catch(() => ({})) }));

  const state = { events: [], since: "", audit: [], threat: null, brain: null, status: null, cities: null, profile: null, live: null,
                  lit: {}, seen: new Set(), feedback: "", bRun: 0, bIncidents: {}, baseReset: null, armed: false };

  /* ---- steps: eight facts, each lit by an event a layer logged since the run began ---- */
  const STEPS = [
    { id: "incident", layer: "twin", what: "The Twin simulates the incident",
      find: ev => ev.find(e => e.layer === "twin" && e.kind === "sim_incident"), detail: e => e.message },
    { id: "verdicts", layer: "guardian", what: "The Guardian judges the signed readings",
      find: ev => ev.find(e => e.layer === "guardian" && e.kind === "verdict_issued"),
      detail: (_e, ev) => `${ev.filter(x => x.layer === "guardian" && x.kind === "verdict_issued").length} verdicts so far` },
    { id: "reported", layer: "brain", what: "The Brain lists the incident",
      find: ev => ev.find(e => e.layer === "city_brain" && e.kind === "incident_reported"), detail: e => e.message },
    { id: "chosen", layer: "brain", what: "The Brain picks a response and asks the Guardian",
      find: ev => ev.find(e => e.layer === "city_brain" && e.kind === "actuator_called"), detail: e => e.message },
    { id: "audited", layer: "guardian", what: "The Guardian audits the call",
      find: () => state.audit.find(e => e.kind === "brain_call_allowed"),
      detail: e => `${((e.data || {}).checks || []).filter(c => c.ok).length} of ${((e.data || {}).checks || []).length} checks passed on ${(e.data || {}).trust_ref || "a trusted verdict"}` },
    { id: "carried", layer: "twin", what: "The Twin carries it out",
      find: ev => ev.find(e => e.layer === "twin" && e.kind === "actuator_call_received" && /dispatch_unit|set_barrier_state|set_pump_state/.test(e.message)),
      detail: e => e.message.replace("city_brain called", "Twin accepted").replace(/CIVIS decision \S+: /, "") },
    { id: "arrived", layer: "twin", what: "The unit reaches the scene",
      find: ev => ev.find(e => e.layer === "twin" && e.kind === "sim_unit_arrived"), detail: e => e.message },
    { id: "outcome", layer: "brain", what: "The Brain sees the outcome",
      find: () => (state.feedback ? { ts: state.feedbackAt, message: `Twin feedback: ${state.feedback}` } : null), detail: e => e.message },
  ];
  const LAYER_NAME = { twin: "Twin", guardian: "Guardian", brain: "City Brain" };

  function buildSteps() {
    $("steps").innerHTML = STEPS.map((s, i) => `<div class="step ${s.layer}" id="step-${s.id}"><div class="who">${i + 1} · ${LAYER_NAME[s.layer]}</div>`
      + `<div class="what">${esc(s.what)}</div><div class="detail" id="d-${s.id}">waiting</div><div class="at" id="a-${s.id}"></div></div>`).join("");
  }

  function lightSteps() {
    const ev = state.events;
    let done = 0;
    for (const s of STEPS) {
      const hit = s.find(ev);
      const el = $("step-" + s.id);
      if (!hit) { el.classList.remove("done"); $("d-" + s.id).textContent = "waiting"; $("a-" + s.id).textContent = ""; continue; }
      done++;
      $("d-" + s.id).textContent = String(s.detail(hit, ev) || "").slice(0, 150);
      $("a-" + s.id).textContent = hhmmss(hit.ts) ? hhmmss(hit.ts) + " UTC" : "";
      if (!state.lit[s.id]) { state.lit[s.id] = true; el.classList.add("pulse"); setTimeout(() => el.classList.remove("pulse"), 1700); }
      el.classList.add("done");
    }
    const v = $("verdict");
    if (done === STEPS.length) { v.className = "ok"; v.textContent = "All eight steps happened, across the Twin, the Guardian and the City Brain, from one seeded run."; }
    else { v.className = ""; v.textContent = done ? `${done} of ${STEPS.length} steps so far` : ""; }
  }

  /* ---- panes: what each layer logged, newest first; a row flashes the first time it appears ---- */
  function rows(el, items) {
    el.innerHTML = items.map(r => `<div class="row ${state.seen.has(r.key) ? "" : "new"}">${r.html}</div>`).join("") || `<div class="tiny">nothing yet</div>`;
    items.forEach(r => state.seen.add(r.key));
  }
  const evRow = e => ({ key: e.ts + e.kind + (e.message || ""), html: `<span class="t">${hhmmss(e.ts)}</span> <span class="k">${esc(e.kind)}</span> ${esc(e.message)}` });

  const TWIN_KINDS = new Set(["scenario_started", "live_reset", "sim_incident", "sim_witness_noticed", "sim_camera_anomaly", "emergency_call_reading",
    "actuator_call_received", "unit_dispatched", "sim_unit_arrived", "sim_scene_cleared"]);

  function twinPane() {
    const mine = state.events.filter(e => e.layer === "twin" && TWIN_KINDS.has(e.kind)).slice(-14).reverse();
    $("twin-sub").textContent = state.status ? `run ${state.status.run_id} · ${state.status.scenario} · seed ${state.status.seed} · ${state.status.world}` : "";
    rows($("twin"), mine.map(evRow));
  }

  function guardianPane() {
    const t = state.threat || {};
    const level = t.level || t.threat_level || (t.threat && t.threat.level) || "";
    $("guardian-sub").innerHTML = level ? `threat <b>${esc(level)}</b>` : "";
    const verdicts = state.events.filter(e => e.layer === "guardian" && e.kind === "verdict_issued");
    const calls = state.audit.filter(e => String(e.kind).startsWith("brain_call")).slice(0, 6);
    const items = calls.map(e => {
      const d = e.data || {};
      const chips = (d.checks || []).map(c => `<span class="chip ${c.ok ? "" : "no"}">${esc(c.check)}${c.ok ? "" : " failed"}</span>`).join("");
      return { key: "a" + e.ts + (d.call_id || ""), html: `<span class="t">${hhmmss(e.ts)}</span> <span class="k">${esc(e.kind.replace("brain_call_", "call "))}</span> ${esc(d.action || "")}<br>${chips}` };
    });
    items.push({ key: "vcount" + verdicts.length, html: `<span class="tiny">${verdicts.length} trust verdicts issued in this run</span>` });
    rows($("guardian"), items);
  }

  function brainPane() {
    const b = state.brain || {};
    $("brain-sub").innerHTML = b.actuation_enabled === undefined ? "" : `sends through the Guardian: <b>${b.actuation_enabled ? "on" : "off"}</b>`;
    const out = [];
    Object.values(state.bIncidents).forEach(i => {
      out.push({ key: "i" + i.incident_id, html: `<span class="k">${esc(i.incident_id)}</span> from ${(i.reports || []).length} signed reports` });
      (i.responses || []).forEach(r => {
        const codes = r.reason_codes || [], what = codes.includes("RESPONSE_ALREADY_OBSERVED") ? "carried out, the Twin's feedback shows it"
          : r.status === "candidate_only" ? "chosen, being sent" : `held back: ${esc(codes[0] || r.status)}`;
        if (!codes.includes("RESPONSE_ALREADY_OBSERVED") && r.status !== "candidate_only" && codes.includes("INCIDENT_ALREADY_CLEARED")) return;
        out.push({ key: "r" + i.incident_id + r.action + r.status + (r.actuator_id || ""),
          html: `&nbsp;&nbsp;${esc(r.action)} ${esc((r.params || {}).unit_type || r.actuator_id || "")}: <b>${what}</b>` }); });
    });
    (b.executions || []).filter(x => state.audit.some(a => (a.data || {}).call_id === x.call_id)).slice(-6).reverse().forEach(x => out.push({ key: "x" + x.call_id + x.attempt,
      html: `<span class="k">sent</span> ${esc(x.action)} ${esc(x.actuator_id || "")}: Guardian <b>${esc(x.guardian || "?")}</b>, Twin <b>${esc(x.outcome)}</b>` }));
    state.events.filter(e => e.layer === "city_brain" && (e.kind === "incident_reported" || e.kind === "actuator_called")).slice(-4).reverse().forEach(e => out.push(evRow(e)));
    rows($("brain"), out);
  }

  /* ---- imports: the map and the profile that this run used, with where they came from ---- */
  function importsPane() {
    const c = state.cities, s = state.status;
    if (!c || !s) { $("imports").innerHTML = `<div class="tiny">reading the Twin</div>`; return; }
    const city = (c.cities || []).find(x => x.name === s.world && x.slug !== "two-blocks");
    $("mapname").textContent = city ? city.name + " (real OpenStreetMap)" : (s.world || "");
    if (!city) { $("imports").innerHTML = `<div class="tiny">The hand-built two-block map is loaded: nothing was imported.</div>`; return; }
    const k = city.counts || {}, p = state.profile, pop = city.population || {};
    const map = `<div class="sec">Map import</div><div class="kv">`
      + `<span>City package</span><span>${esc(city.slug)}</span>`
      + `<span>Built</span><span>${esc(city.built_at)} (builder v${esc(city.builder_version)})</span>`
      + `<span>Streets</span><span>${k.nodes} junctions, ${k.edges} street segments</span>`
      + `<span>Buildings</span><span>${k.buildings} (${esc((city.building_sources || []).join(" + "))})</span>`
      + `<span>Services</span><span>${k.stations} stations, ${k.zones} zones, ${k.drains} drains</span>`
      + `<span>Residents</span><span>${esc(pop.residents)} (${esc(pop.source)}, ${esc(pop.year)})</span>`
      + `<span>Source</span><span>${esc(city.attribution)}</span></div>`;
    let prof = `<div class="sec">Profile import</div><div class="tiny">no profile read yet</div>`;
    if (p) {
      const st = p.stances || {}, src = p.source || {};
      prof = `<div class="sec">Profile import</div><div class="kv">`
        + `<span>Kind</span><span>${esc(p.kind)}${p.built_at ? ", built " + esc(p.built_at) : ""}</span>`
        + `<span>Source</span><span>${esc(src.label)}</span>`
        + `<span>Read</span><span>${esc(src.comments_read)} comments from ${esc(src.videos)} videos, ${esc(src.about_traffic)} about traffic</span>`
        + `<span>Stances</span><span>${esc(st.violation_common)} say rules are broken, ${esc(st.violation_rare)} followed, ${esc((st.neutral || 0) + (st.unclear || 0))} neutral</span>`
        + `<span>Kept</span><span>counts and ${(p.messages || []).length} AI-written examples only: no names, no comment text</span>`
        + `<span>Live messages</span><span>${state.live ? (state.live.enabled ? "worker on" + (state.live.killed ? ", killed" : "") + `, ${state.live.calls_today} calls today of ${state.live.daily_budget}` : "off") : "unknown"}</span></div>`;
    }
    $("imports").innerHTML = map + prof;
  }

  /* ---- run: load the real map if needed, then start the seeded case ---- */
  async function run() {
    const btn = $("run"); btn.disabled = true; btn.textContent = "Starting";
    try {
      const c = state.cities || await get("/twin/cities");
      const city = (c.cities || []).find(x => x.slug !== "two-blocks");
      const s = await get("/twin/live/status");
      if (city && s.world !== city.name) {
        for (let i = 0; i < 20; i++) { const r = await post(`/twin/cities/${encodeURIComponent(city.slug)}/load`, {}); if (r.ok) break; await new Promise(res => setTimeout(res, 3000)); }
        await new Promise(res => setTimeout(res, 20000));   // the Guardian re-reads the new city's sensors
      }
      state.lit = {}; state.seen = new Set(); state.feedback = ""; state.bIncidents = {};
      const r = await post(`/twin/scenarios/${SCENARIO}/run`, { speed: SPEED });
      if (r.ok) $("seed").textContent = r.j.seed;
      btn.textContent = r.ok ? "Run again" : "Could not start: " + ((r.j && r.j.detail) || r.status);
    } catch (e) { btn.textContent = "Run the seeded case"; }
    btn.disabled = false;
  }

  /* ---- poll: every second the three layers, every few seconds the imports ---- */
  async function tick() {
    const [tl, au, th, br, st] = await Promise.allSettled([get("/twin/timeline?limit=1000"), get("/guardian/api/audit"), get("/guardian/api/threat"),
      get("/brain/phase2/status"), get("/twin/live/status")]);
    if (tl.status === "fulfilled") {
      const all = tl.value.events || [];
      const resets = all.filter(e => e.kind === "live_reset");
      state.since = resets.length ? resets[resets.length - 1].ts : "";
      // a clean slate until a run starts after this page opened: what an earlier run left behind is not shown as this case
      if (state.baseReset === null) state.baseReset = state.since;   // the run that was last when the page opened
      else if (state.since !== state.baseReset) state.armed = true;
      state.events = state.armed ? all.filter(e => !state.since || e.ts >= state.since).sort((a, b) => (a.ts < b.ts ? -1 : 1)) : [];
    }
    if (au.status === "fulfilled") state.audit = state.armed ? (au.value.events || []).filter(e => !state.since || e.ts >= state.since) : [];
    if (th.status === "fulfilled") state.threat = th.value;
    if (br.status === "fulfilled") {
      state.brain = br.value;
      // the Brain's own view empties when the Twin's run ends, so what it showed during the run is kept here
      if (!state.armed) state.bIncidents = {};
      if (br.value.twin_run_id !== state.bRun) { state.bRun = br.value.twin_run_id; state.bIncidents = {}; state.feedback = ""; }
      (state.armed ? br.value.incidents || [] : []).forEach(i => {
        const was = state.bIncidents[i.incident_id], good = r => r.status === "candidate_only" || (r.reason_codes || []).includes("RESPONSE_ALREADY_OBSERVED"),
          key = r => r.action + (r.actuator_id || (r.params || {}).unit_type || "");
        // a response seen chosen or carried out stays that way: later the Brain only says the incident is cleared
        i.responses = i.responses || [];
        if (was) (was.responses || []).filter(good).forEach(p => { const k = (i.responses || []).findIndex(r => key(r) === key(p)); if (k < 0) i.responses.push(p); else if (!good(i.responses[k])) i.responses[k] = p; });
        state.bIncidents[i.incident_id] = i;
        const a = i.assessment || {}, ph = a.twin_reported_phase || (a.lifecycle !== "reports_under_assessment" ? a.lifecycle : "");
        if (ph && !state.feedback) { state.feedback = ph; state.feedbackAt = new Date().toISOString(); }
      });
    }
    if (st.status === "fulfilled") state.status = st.value;
    $("layers").innerHTML = [["Twin", st.status === "fulfilled"], ["Guardian", th.status === "fulfilled"], ["City Brain", br.status === "fulfilled"]]
      .map(([n, ok]) => `<span class="badge ${ok ? "live" : "off"}">${n} ${ok ? "LIVE" : "down"}</span>`).join(" ");
    lightSteps(); twinPane(); guardianPane(); brainPane();
  }

  async function slow() {
    try {
      state.cities = await get("/twin/cities");
      const s = state.status, city = state.cities.cities.find(x => s && x.name === s.world && x.slug !== "two-blocks");
      state.profile = city ? await get(`/twin/cities/${encodeURIComponent(city.slug)}/profile`).catch(() => null) : null;
      state.live = await get("/twin/live-messages/status").catch(() => null);
    } catch (e) { /* the next pass tries again */ }
    importsPane();
  }

  buildSteps();
  $("run").addEventListener("click", run);
  tick().then(slow);
  setInterval(tick, 1000);
  setInterval(slow, 5000);
})();
