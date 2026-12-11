/* Connection tab: how the Guardian and the City Brain talk to the Twin.
   The routes, the kinds of message and the rules are the Twin's real ones (twin/INTERFACE.md).
   The traffic, counts and timings are SAMPLE values: the Twin does not measure round trips yet.
   Clicks on the console (quarantine, dispatch, pump, barrier) also appear here, through pushLog.
   Uses globals of index.html: S, SENSORS, Card, Stat, Pill, esc, pad, clamp, guardianLink, brainLink, A, render, $. */
(function () {
  "use strict";
  const COL = { G: "#ffb84d", B: "#8f9bff", T: "#8b8b9c" }, X = { B: 90, T: 270, G: 450 }, W = 540, NAME = { B: "City Brain", T: "Twin", G: "Guardian" };
  const N = 60, flat = v => Array(N).fill(v);
  S.msgs = []; S.msgN = 0; S.connSel = null; S.connFilter = "all"; S.cut = { G: false, B: false }; S.connT = 0;
  S.latG = flat(34); S.latB = flat(14); S.tpG = flat(10); S.tpB = flat(3); S.upG = flat(1); S.upB = flat(1);
  let lastPull = 3;

  const rnd = Math.random, pick = a => a[Math.floor(rnd() * a.length)], clock = d => `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  const med = a => { const s = a.slice().sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };
  const p95 = a => { const s = a.slice().sort((x, y) => x - y); return s[Math.floor(s.length * .95)]; };
  const sid = () => pick(SENSORS).id;

  function push(m) { const o = { id: ++S.msgN, t: new Date(), ok: true, kind: "call", ms: null, body: "", note: "", ...m }; S.msgs.push(o); if (S.msgs.length > 150) S.msgs.shift(); return o; }
  const pair = (req, back) => { push(req); if (req.ok !== false) push({ ...back, from: req.to, to: req.from, kind: "return", layer: req.layer, route: req.route }); };

  /* ---------- sample traffic, one step per tick (1 s) ---------- */
  window.connTick = function () {
    const tick = ++S.connT, ok = SENSORS.filter(s => s.status !== "quarantined").length, cutG = S.cut.G, cutB = S.cut.B;
    // Twin to Guardian: one batch of signed readings per tick
    const batch = Math.max(3, Math.round(ok * (.35 + rnd() * .3))), msG = cutG ? 1500 : 24 + rnd() * 22;
    push({ from: "T", to: "G", layer: "G", ok: !cutG, ms: msG, label: cutG ? `readings ×${batch}, no answer` : `readings ×${batch} · ${Math.round(msG)} ms`, route: "POST /v1/readings",
      body: `{"sensor_id":"${sid()}","sensor_type":"…","value":{…},"sequence_no":${S.link.cursor},"hmac":"…"}  ×${batch}`,
      note: cutG ? "The Guardian did not answer in time. The Twin logs delivery_failed and tries again on the next tick." : "One batch per tick. Each reading carries its sensor id, a rising sequence number and an HMAC-SHA256 signature. Answer: 200." });
    if (cutG && tick % 3 === 0) push({ from: "T", to: "T", layer: "-", ok: false, label: "delivery_failed (guardian)", route: "Twin event", body: `{"kind":"delivery_failed","target":"guardian"}`, note: "Recorded in the Twin's own event log." });
    // Guardian to Twin: its timeline events, over the WebSocket
    if (!cutG && rnd() < .45) push({ from: "G", to: "T", layer: "G", kind: "event", ms: 6 + rnd() * 8, label: "verdict_issued", route: "WebSocket /v1/ws/timeline", body: `{"kind":"verdict_issued","sensor_id":"${sid()}","verdict":"trusted"}`, note: "Pushed by the Guardian; the Twin keeps it for its merged timeline." });
    // City Brain: pulls the readings, then asks the Guardian about each one
    if (!cutB && tick % 2 === 0) {
      const m = 2 + Math.floor(rnd() * 5), msB = 8 + rnd() * 12; lastPull = m;
      pair({ from: "B", to: "T", layer: "B", ms: msB, label: `pull readings · cursor ${S.link.cursor.toLocaleString("en-US")}`, route: `GET /readings?cursor=${S.link.cursor}`, body: `(cursor ${S.link.cursor}, limit 100)`, note: "The Brain pulls; the Twin never pushes to it. The cursor is the absolute position in the Twin's stream." },
           { label: `${m} readings, next_cursor ${(S.link.cursor + m).toLocaleString("en-US")}`, ms: msB, body: `{"readings":[…${m}],"next_cursor":${S.link.cursor + m},"stream_id":"…"}`, note: "stream_id changes when the Twin restarts." });
      if (cutG) { push({ from: "B", to: "G", layer: "B", kind: "direct", ok: false, label: `verdict request ×${m}, no answer`, route: "POST /v1/verdicts/request", body: "(no reply)", note: "Straight from the Brain to the Guardian, not through the Twin." });
        if (tick % 4 === 0) push({ from: "B", to: "B", layer: "B", ok: false, label: "no verdict in 2 s: degraded", route: "Brain", body: "", note: "A reading with no verdict costs the Brain its verdict deadline and puts it in degraded mode." }); }
      else pair({ from: "B", to: "G", layer: "B", kind: "direct", ms: 40 + rnd() * 40, label: `verdict request ×${m}`, route: "POST /v1/verdicts/request", body: `{"sensor_id":"…","sequence_no":…} ×${m}`, note: "Straight from the Brain to the Guardian, not through the Twin. It checks every reading it pulls." },
                { label: `verdicts ×${m}: trusted`, body: `{"verdict":"trusted","verdict_id":"verdict-${String(100 + tick).padStart(6, "0")}"} ×${m}`, ms: 40 + rnd() * 40, note: "The verdict id becomes the trust_ref the Brain must cite in any action." });
    }
    // Twin to Brain: its events, as CloudEvents
    if (tick % 5 === 0) { const kind = pick(["emergency_call_reading", "building_fire_reading", "unit_status", "actuator_call_received"]);
      push({ from: "T", to: "B", layer: "B", ok: !cutB, ms: cutB ? 1500 : 10 + rnd() * 10, label: cutB ? `twin.${kind}, no answer` : `twin.${kind}`, route: "POST {BRAIN_URL}/api/events", body: `{"type":"twin.${kind}","source":"twin","data":{…}}`, note: "The Twin's own events as CloudEvents, without ground truth, for the Brain's timeline." }); }
    // an action from the Brain, now and then
    if (!cutB && !cutG && rnd() < .04) { const u = pick(["amb1", "fire1", "pol1"]), eta = 8 + Math.floor(rnd() * 20);
      pair({ from: "B", to: "T", layer: "B", ms: 9, label: `dispatch_unit ${u}`, route: "POST /actuators/dispatch_unit", body: `{"action":"dispatch_unit","params":{"unit_type":"…","zone_id":"…","incident_id":"…"},"trust_ref":"verdict-${String(100 + tick).padStart(6, "0")}","nonce":"…","provenance":{"hmac":"…"}}`, note: "Signed, with the Guardian verdict it relies on. A call older than 30 s is refused; the same nonce runs once." },
           { label: `dispatched, ETA ${eta} s`, body: `{"status":"dispatched","unit_id":"${u}","eta_minutes":${(eta / 60).toFixed(2)}}`, ms: 9, note: "" }); }
    // a containment call from the Guardian, now and then
    if (!cutG && rnd() < .03) { const s = pick(SENSORS).id;
      pair({ from: "G", to: "T", layer: "G", ms: 12, label: `quarantine_device ${s}`, route: "POST /tools/quarantine_device", body: `{"action":"quarantine_device","params":{"device_id":"${s}"}}`, note: "The Guardian's own containment. Its calls are authenticated with an API key." },
           { label: "ok, device quarantined", body: `{"status":"ok","current_state":{…}}`, ms: 12, note: "" }); }
    // the series
    const cap = (a, v) => { a.push(v); a.shift(); };
    cap(S.latG, msG); cap(S.latB, cutB ? 0 : 10 + rnd() * 12); cap(S.tpG, cutG ? 0 : batch); cap(S.tpB, cutB ? 0 : lastPull); cap(S.upG, cutG ? 0 : 1); cap(S.upB, cutB ? 0 : 1);
  };

  /* ---------- what the console does, as the Twin sees it ---------- */
  window.connFromLog = function (who, act, txt, trust, ok) {
    if (!S.msgs) return;
    if (who === "Guardian") pair({ from: "G", to: "T", layer: "G", ms: 11, label: `${act} ${txt.split(" ")[0]}`, route: `POST /tools/${act}`, body: JSON.stringify({ action: act, note: txt }), note: "Containment decided by the Guardian." }, { label: "ok", body: `{"status":"ok"}`, ms: 11 });
    else if (who === "Brain") pair({ from: "B", to: "T", layer: "B", ms: 9, label: act, route: `POST /actuators/${act}`, body: JSON.stringify({ action: act, note: txt }), note: "An action of the City Brain." }, { label: "ok", body: `{"status":"ok"}`, ms: 9 });
    else push({ from: "T", to: "T", layer: "-", ok: ok !== false, label: who === "Operator" ? `operator: ${act}` : `${act} ${txt.split(" ")[0]}`, route: who === "Operator" ? "Operator console, Twin's own door POST /actuators/call" : "Twin", body: txt, note: who === "Operator" ? "A click on the console, sent to the Twin with the trust_ref of the latest Guardian verdict." : "An event of the Twin." });
  };

  /* ---------- drawing ---------- */
  function multi(series, { w = 280, h = 92, max = null, unit = "" } = {}) {
    const n = series[0].vals.length, mx = max || Math.max(10, ...series.flatMap(s => s.vals)) * 1.12, XX = i => 6 + (w - 12) * i / (n - 1), YY = v => 6 + (h - 18) * (1 - v / mx);
    let g = ""; for (let i = 0; i <= 3; i++) g += `<line x1="0" x2="${w}" y1="${6 + (h - 18) * i / 3}" y2="${6 + (h - 18) * i / 3}" stroke="#fff" stroke-opacity=".05"/>`;
    series.forEach(s => { g += `<polyline points="${s.vals.map((v, i) => XX(i).toFixed(1) + "," + YY(v).toFixed(1)).join(" ")}" fill="none" stroke="${s.color}" stroke-width="1.7" stroke-linejoin="round"/>`; });
    g += `<text x="${w - 4}" y="12" text-anchor="end" fill="#6f7390" font-size="9">${Math.round(mx)}${unit}</text>`;
    return `<svg viewBox="0 0 ${w} ${h}" style="width:100%">${g}</svg><div class="axis"><span>60 s ago</span><span>Now</span></div>`;
  }
  const legend = rows => `<div class="legend" style="margin-top:4px">${rows.map(r => `<span><i style="background:${r[1]}"></i>${r[0]}</span>`).join("")}</div>`;
  const strip = a => `<div style="display:flex;gap:2px">${a.map(v => `<i style="flex:1;height:14px;border-radius:2px;background:${v ? "#4ade80" : "#ff5a63"}"></i>`).join("")}</div>`;

  function seqSvg(list) {
    const RH = 36, top = 46, H = top + list.length * RH + 8;
    let g = "";
    ["B", "T", "G"].forEach(k => { g += `<rect x="${X[k] - 46}" y="4" width="92" height="24" rx="8" fill="#1c1d2b" stroke="${COL[k]}" stroke-opacity=".7"/><text x="${X[k]}" y="20" text-anchor="middle" fill="#e8e9f2" font-size="11" font-weight="600">${NAME[k]}</text><line x1="${X[k]}" x2="${X[k]}" y1="30" y2="${H}" stroke="${COL[k]}" stroke-opacity=".35" stroke-dasharray="3 4"/>`; });
    list.forEach((m, i) => {
      const y = top + i * RH + 18, op = (.42 + .58 * (i + 1) / list.length).toFixed(2), col = !m.ok ? "#ff5a63" : m.layer === "G" ? COL.G : m.layer === "B" ? COL.B : COL.T, sel = S.connSel === m.id;
      const dash = m.kind === "return" ? "5 3" : m.kind === "direct" ? "1.5 3" : "", da = dash ? ` stroke-dasharray="${dash}"` : "";
      g += `<g opacity="${op}">${sel ? `<rect x="0" y="${y - 17}" width="${W}" height="${RH}" fill="#6c7cff" fill-opacity=".14"/>` : ""}<text x="4" y="${y + 3}" fill="#6f7390" font-size="9.5" font-family="ui-monospace,monospace">${clock(m.t)}</text>`;
      if (m.from === m.to) {
        const x = X[m.from];
        g += `<path d="M${x} ${y - 8} H${x + 28} V${y + 8} H${x + 8}" fill="none" stroke="${col}" stroke-width="1.5"/><path d="M${x + 8} ${y + 8} l7 -4 v8 z" fill="${col}"/><text x="${x + 34}" y="${y + 4}" fill="#dfe1f0" font-size="10.5" style="paint-order:stroke;stroke:#14151f;stroke-width:3px">${esc(m.label)}</text>`;
      } else {
        const dir = X[m.to] > X[m.from] ? 1 : -1, a = X[m.from] + dir * 6, b = X[m.to] - dir * 6;
        g += `<line x1="${a}" x2="${b}" y1="${y}" y2="${y}" stroke="${col}" stroke-width="1.6"${da}/><path d="M${b} ${y} l${-dir * 7} -4 v8 z" fill="${col}"/><text x="${(a + b) / 2}" y="${y - 6}" text-anchor="middle" fill="#dfe1f0" font-size="10.5" style="paint-order:stroke;stroke:#14151f;stroke-width:3px">${esc(m.label)}</text>`;
      }
      g += `<rect data-act="connSel" data-id="${m.id}" x="0" y="${y - 17}" width="${W}" height="${RH}" fill="transparent" style="cursor:pointer"/></g>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;display:block">${g}</svg>`;
  }
  function detail() {
    const m = S.msgs.find(x => x.id === S.connSel);
    if (!m) return `<div class="mut" style="font-size:12px;padding:6px 0">Click an arrow to see what was sent.</div>`;
    const row = (k, v) => `<div class="kv2">${k}<b>${v}</b></div>`;
    return row("When", clock(m.t)) + row("From to", `${NAME[m.from]} to ${NAME[m.to]}`) + row("Route", `<span class="mono" style="font-size:11px">${esc(m.route)}</span>`) + row("Time", m.ms == null ? "-" : (m.ok ? Math.round(m.ms) + " ms" : "no answer"))
      + row("Result", m.ok ? "answered" : `<span class="red">failed</span>`) + (m.note ? `<div class="mut" style="font-size:11.5px;line-height:1.5;margin:8px 0 2px">${esc(m.note)}</div>` : "")
      + (m.body ? `<pre class="mono" style="white-space:pre-wrap;word-break:break-all;font-size:10.5px;color:var(--mut);margin:8px 0 0;background:var(--panel2);padding:8px;border-radius:8px">${esc(m.body)}</pre>` : "");
  }
  const visible = () => S.msgs.filter(m => S.connFilter === "all" || m.layer === S.connFilter).slice(-14);
  const lastMin = () => { const t = Date.now() - 60000; return S.msgs.filter(m => m.t.getTime() >= t); };
  const stats = () => { const lm = lastMin(); return `<div class="grid2">${Stat("clock", Math.round(med(S.latG)), "ms", "Guardian round trip, median")}${Stat("clock", Math.round(med(S.latB)), "ms", "Brain round trip, median")}${Stat("net", lm.length, "", "Messages, last minute")}${Stat("warn", lm.filter(m => !m.ok).length, "", "Failed, last minute")}</div>`; };

  const TYPES = [
    ["Twin to Guardian", "Signed sensor readings, one batch per tick", "POST /v1/readings"],
    ["Guardian to Twin", "Its timeline events: verdicts, containment, alerts", "WebSocket /v1/ws/timeline"],
    ["Guardian to Twin", "Containment: quarantine_device, isolate_sensor, clear_quarantine", "POST /tools/{action}"],
    ["Brain to Twin", "Pull the readings by cursor", "GET /readings?cursor= or MCP list_readings"],
    ["Brain to Guardian", "A verdict request for every reading it pulls (not through the Twin)", "POST /v1/verdicts/request"],
    ["Brain to Twin", "Actions that cite a verdict (trust_ref): dispatch_unit, recall_unit, broadcast_alert, set_pump_state, set_barrier_state", "POST /actuators/{action} or MCP"],
    ["Twin to Brain", "The Twin's own events as CloudEvents twin.<kind>", "POST {BRAIN_URL}/api/events"],
  ];
  const cutBtn = k => `<button class="btn sm ${S.cut[k] ? "dan" : ""}" data-act="connCut" data-v="${k}">${S.cut[k] ? "Restore" : "Cut"} the ${NAME[k]} link</button>`;

  /* ---------- the tab ---------- */
  window.viewConnection = function () {
    const left = [
      stats(),
      Card("Guardian link", `<div data-chart="linkG">${guardianLink()}</div>`),
      Card("Brain link", `<div data-chart="linkB">${brainLink()}</div>`),
      Card("Round trip, ms", `<div data-chart="connLat">${multi([{ vals: S.latG, color: COL.G }, { vals: S.latB, color: COL.B }], { unit: " ms" })}</div>${legend([["Twin to Guardian, readings", COL.G], ["Brain to Twin, pull", COL.B]])}<div class="mut" style="font-size:11px;margin-top:6px">Time from request to answer, as the Twin would see it.</div>`),
      Card("Throughput, readings per second", `<div data-chart="connTp">${multi([{ vals: S.tpG, color: COL.G }, { vals: S.tpB, color: COL.B }])}</div>${legend([["Pushed to the Guardian", COL.G], ["Pulled by the Brain", COL.B]])}`),
      Card("Reachable, last 60 s", `<div data-chart="connUp"><div class="mut" style="font-size:11px;margin-bottom:3px">Guardian</div>${strip(S.upG)}<div class="mut" style="font-size:11px;margin:8px 0 3px">City Brain</div>${strip(S.upB)}</div><div class="mut" style="font-size:11px;margin-top:8px">Sample values: the Twin does not measure round trips yet.</div>`),
    ];
    const right = [
      Card(`Messages between the layers ${Pill("sample traffic, real routes", "a")}`,
        `<div class="row" style="gap:6px;margin-bottom:8px;flex-wrap:wrap">${[["all", "All"], ["G", "Guardian"], ["B", "Brain"]].map(([k, n]) => `<button class="btn sm ${S.connFilter === k ? "pri" : ""}" data-act="connFilter" data-v="${k}">${n}</button>`).join("")}<span style="flex:1"></span>${cutBtn("G")}${cutBtn("B")}</div>
         <div data-chart="seq">${seqSvg(visible())}</div>
         <div class="legend" style="margin-top:6px"><span><i style="background:${COL.G}"></i>Guardian</span><span><i style="background:${COL.B}"></i>Brain</span><span><i style="background:${COL.T}"></i>Twin only</span><span><i style="background:#ff5a63"></i>Failed</span><span>Dashed: answer · Dotted: direct, not through the Twin</span></div>`),
      Card("The message", `<div data-chart="connDetail">${detail()}</div>`),
      Card("Who sends what", `<table class="tbl"><thead><tr><th>Direction</th><th>What</th></tr></thead><tbody>${TYPES.map(t => `<tr><td style="white-space:nowrap">${t[0]}</td><td>${esc(t[1])}<div class="mut mono" style="font-size:10.5px">${esc(t[2])}</div></td></tr>`).join("")}</tbody></table>`),
    ];
    return { left: left.join(""), right: right.join(""), bottom: "", wide: true };
  };

  /* ---------- live refresh, called each tick ---------- */
  window.connRefresh = function () {
    if (S.domain !== "connection") return;
    const set = (k, h) => { const el = $(`[data-chart="${k}"]`); if (el) el.innerHTML = h; };
    set("seq", seqSvg(visible())); set("connDetail", detail());
    set("connLat", multi([{ vals: S.latG, color: COL.G }, { vals: S.latB, color: COL.B }], { unit: " ms" })); set("connTp", multi([{ vals: S.tpG, color: COL.G }, { vals: S.tpB, color: COL.B }]));
    set("connUp", `<div class="mut" style="font-size:11px;margin-bottom:3px">Guardian</div>${strip(S.upG)}<div class="mut" style="font-size:11px;margin:8px 0 3px">City Brain</div>${strip(S.upB)}`);
  };

  A.connSel = el => { S.connSel = S.connSel === +el.dataset.id ? null : +el.dataset.id; window.connRefresh(); };
  A.connFilter = el => { S.connFilter = el.dataset.v; render(); };
  A.connCut = el => { S.cut[el.dataset.v] = !S.cut[el.dataset.v]; push({ from: "T", to: "T", layer: "-", ok: !S.cut[el.dataset.v], label: `${NAME[el.dataset.v]} link ${S.cut[el.dataset.v] ? "cut" : "restored"}`, route: "Demo control", body: "", note: "A demo switch: it stops the answers of that layer, so you can see what the Twin and the other layer do." }); render(); };
})();
