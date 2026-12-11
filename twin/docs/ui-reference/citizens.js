/* Citizens tab: simulated citizens move between places in the city, and say what they are doing.
   All people, names and messages are invented sample data (no real person).
   Exposes: viewCitizens(), czStep(dt), czDraw(g), czHits(hits), and the actions A.czSel / A.czClear.
   Uses globals of index.html: S, Card, Stat, lineChart, ic, P, Pw, clamp, lerp, pad, simNow, RM, render. */
(function () {
  "use strict";
  // the roles of the Twin's agents (engine/decision/schema.py), with the places each tends to go
  const GROUPS = [
    { id: "worker", ab: "Wo", n: "Worker", col: "#6c7cff", w: 36, go: { office: 5, station: 2, cafe: 1.5, market: 1, home: 1.5 } },
    { id: "student", ab: "St", n: "Student", col: "#4ade80", w: 16, go: { school: 5, cafe: 1.5, park: 1.5, station: 1, theatre: .5, home: 1.5 } },
    { id: "retiree", ab: "Re", n: "Retiree", col: "#5eead4", w: 16, go: { park: 3, market: 2.5, cafe: 2, hospital: 1, home: 2 } },
    { id: "parent", ab: "Pa", n: "Parent", col: "#ff7a90", w: 16, go: { school: 3, park: 2.5, market: 2, home: 2 } },
    { id: "freelancer", ab: "Fr", n: "Freelancer", col: "#ffb84d", w: 16, go: { cafe: 3, avenue: 2, park: 1.5, station: 1, theatre: 1, home: 1.5 } },
  ];
  // places in demo-world metres (the real map snaps them to its streets)
  const PLACES = {
    office: { n: "the office tower", t: "Office", x: 300, y: 128 },
    station: { n: "the metro station", t: "Station", x: 150, y: 176 },
    school: { n: "the school", t: "School", x: 120, y: 98 },
    market: { n: "the market", t: "Market", x: 335, y: 232 },
    park: { n: "the park", t: "Park", x: 82, y: 226 },
    cafe: { n: "the café on the avenue", t: "Café", x: 205, y: 150 },
    theatre: { n: "the theatre", t: "Theatre", x: 262, y: 246 },
    hospital: { n: "the hospital", t: "Hospital", x: 392, y: 190 },
    avenue: { n: "the avenue", t: "Avenue", x: 240, y: 167 },
    home: { n: "home", t: "Home" },
  };
  const HOMES = [[96, 140], [410, 124], [112, 256], [426, 250], [180, 112], [350, 270], [60, 180], [300, 190]];
  // the seven traits every agent of the Twin carries, 0 to 1 (engine/decision/schema.py)
  const TRAITS = ["urgency", "risk_aversion", "sociability", "routine", "thrift", "health_focus", "curiosity"];
  const topTrait = c => Object.entries(c.traits).sort((a, b) => b[1] - a[1])[0];

  let seed = 20261211; const rnd = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296;
  const pickW = (items, w) => { let t = rnd() * w.reduce((a, b) => a + b, 0); for (let i = 0; i < items.length; i++) { t -= w[i]; if (t <= 0) return items[i]; } return items[0]; };
  const pick = a => a[Math.floor(rnd() * a.length)];

  const CZ = { list: [], q: [], cur: null, curAt: 0, nextMsg: 0, nextGen: 0, lastUi: 0, accT: 0 };
  window.CZ = CZ;
  (function init() {
    const N = 100, tot = GROUPS.reduce((a, b) => a + b.w, 0);
    for (let i = 0; i < N; i++) {
      let t = rnd() * tot, g = GROUPS[0]; for (const q of GROUPS) { t -= q.w; if (t <= 0) { g = q; break; } }
      const home = HOMES[Math.floor(rnd() * HOMES.length)], j = [home[0] + (rnd() - .5) * 20, home[1] + (rnd() - .5) * 20];
      CZ.list.push({ id: i, face: "data/faces/f" + String(i + 1).padStart(3, "0") + ".jpg", no: 1000 + Math.floor(rnd() * 8999), g, home: j, x: j[0], y: j[1], at: "home", to: null, path: null, dwell: rnd() * 3, traits: Object.fromEntries(TRAITS.map(t => [t, Math.round(rnd() * 100) / 100])), dec: null, trail: [{ p: "home", t: "Home" }], speed: 11 + rnd() * 6 });
    }
  })();

  const placeOf = (c, k) => k === "home" ? { n: "home", t: "Home", x: c.home[0], y: c.home[1] } : PLACES[k];
  const clock = () => { const t = simNow(); return pad(t.getHours()) + ":" + pad(t.getMinutes()); };

  function leave(c) {
    const keys = Object.keys(c.g.go).filter(k => k !== c.at), w = keys.map(x => c.g.go[x]), sum = w.reduce((a, b) => a + b, 0);
    const k = pickW(keys, w), dst = placeOf(c, k), p = x => Math.round(c.g.go[x] / sum * 100) / 100;
    // what the Twin reports for a decision: the chosen place with its probability, and the alternatives
    c.dec = { to: k, p: p(k), alts: keys.filter(x => x !== k).sort((a, b) => c.g.go[b] - c.g.go[a]).slice(0, 3).map(x => ({ k: x, p: p(x) })) };
    c.to = k; c.path = [[c.x, c.y], [dst.x, c.y], [dst.x, dst.y]]; c.seg = 0; c.segT = 0; c.at = null;
  }
  function arrive(c) {
    c.at = c.to; c.to = null; c.path = null; c.dwell = c.at === "home" ? 4 + rnd() * 8 : 6 + rnd() * 16; c.trail.push({ p: c.at, t: placeOf(c, c.at).t, clock: clock() }); if (c.trail.length > 5) c.trail.shift();
  }

  /* ---------- messages: what the model would write for one citizen ----------
     Every period one citizen is picked and the model is sent: their role and traits, what they are doing now and
     what is happening in the city. Here the text is written by rules from the same inputs (sample), so the screen
     behaves as it will with the real model; the inputs are shown under each message. */
  function eventNow() {
    const open = k => S.alerts.some(a => a.kind === k && !a.ack);
    if (open("fire")) return { k: "fire", t: "a fire in block B" };
    if (open("flood")) return { k: "flood", t: "a flooded street near the drain" };
    if (open("accident")) return { k: "accident", t: "a pedestrian struck on the south street" };
    if (S.congestion > .62) return { k: "jam", t: "heavy traffic on the avenue" };
    return { k: "none", t: "nothing unusual" };
  }
  function composeMsg(c) {
    const ev = eventNow(), tr = c.traits, [tn, tv] = topTrait(c), dest = c.at || c.to, pl = placeOf(c, dest);
    const doing = c.at ? (c.at === "home" ? "I'm at home" : "I'm at " + pl.n) : (c.to === "home" ? "I'm heading home" : "I'm heading to " + pl.n);
    const tone = [];
    if (!c.at && tr.urgency >= .7) tone.push("I'm in a hurry");
    if (!c.at && tr.urgency <= .25) tone.push("there's no rush today");
    if (tr.sociability >= .7 && ["cafe", "park", "avenue"].includes(dest)) tone.push("maybe I'll meet someone I know");
    if (tr.thrift >= .7 && dest === "market") tone.push("I want a good price");
    if (tr.health_focus >= .7 && ["park", "hospital"].includes(dest)) tone.push("I try to stay active every day");
    if (tr.curiosity >= .7 && ["theatre", "avenue"].includes(dest)) tone.push("I like to see what's new");
    if (tr.routine >= .7) tone.push("same as every day");
    const cautious = tr.risk_aversion >= .5, react = ({
      jam: cautious ? ["The traffic is heavy, so I'm choosing a quieter street.", "Too many cars on the avenue, I'm taking a side street."] : ["The traffic is heavy, it will take longer.", "Slow traffic today, I'll just wait it out."],
      fire: ["I can smell smoke, I'm keeping away from block B.", "Fire trucks are heading east, I'm avoiding that block.", "There's smoke over block B, I hope everyone is safe."],
      flood: ["The street near the drain is flooded, I'm going around.", "Water on the road by the drain, I'm taking another way."],
      accident: cautious ? ["I saw the ambulance, I'm being extra careful at crossings.", "After that accident I'm waiting for the green."] : ["There was an accident on the south street, I hope they are fine."],
    })[ev.k];
    const text = doing + (tone.length ? ", " + tone[Math.floor(rnd() * tone.length)] : "") + "." + (react && rnd() < .4 ? " " + pick(react) : "");
    const prompt = `role ${c.g.n.toLowerCase()} · strongest trait ${tn.replace(/_/g, " ")} ${tv.toFixed(2)} · doing: ${c.at ? "at " : "heading to "}${pl.t.toLowerCase()} · city: ${ev.t}`;
    return { c, text, tag: pl.t, t: clock(), prompt };
  }
  let lastSpoke = null;
  function genMsg() {
    let c = CZ.list.find(x => x.id === S.czSel) && rnd() < .5 ? CZ.list.find(x => x.id === S.czSel) : pick(CZ.list);
    if (c === lastSpoke) c = pick(CZ.list);
    lastSpoke = c; CZ.q.push(composeMsg(c)); if (CZ.q.length > 6) CZ.q.shift();
  }

  function czStep(dt) {
    dt = Math.min(dt, .2); CZ.accT += dt;
    CZ.list.forEach(c => {
      if (c.at) { c.dwell -= dt; if (c.dwell <= 0) leave(c); return; }
      let left = c.speed * dt * (S.congestion > .62 && rnd() < .01 ? .6 : 1);
      while (left > 0 && c.path) {
        const a = c.path[c.seg], b = c.path[c.seg + 1], L = Math.hypot(b[0] - a[0], b[1] - a[1]) || .001, rem = L * (1 - c.segT);
        if (left >= rem) { left -= rem; c.seg++; c.segT = 0; c.x = b[0]; c.y = b[1]; if (c.seg >= c.path.length - 1) { arrive(c); break; } }
        else { c.segT += left / L; c.x = lerp(a[0], b[0], c.segT); c.y = lerp(a[1], b[1], c.segT); left = 0; }
      }
    });
    const now = performance.now();
    if (now >= CZ.nextGen) { CZ.nextGen = now + 4500; genMsg(); }
    if (now >= CZ.nextMsg && CZ.q.length) { CZ.cur = CZ.q.shift(); CZ.curAt = now; CZ.nextMsg = now + 3400; showMsg(); }
    if (now - CZ.lastUi > 1500) { CZ.lastUi = now; refreshUi(); }
  }

  /* ---------- UI ---------- */
  const avatar = (c, big) => `<span class="cz-av ${big ? "big" : ""}" style="border-color:${c.g.col}"><img src="${c.face}" alt="" loading="lazy" draggable="false"></span>`;
  const status = c => c.at ? (c.at === "home" ? "At home" : "At " + PLACES[c.at].t.toLowerCase()) : "Heading to " + (c.to === "home" ? "home" : PLACES[c.to].t.toLowerCase());
  function showMsg() {
    const el = document.getElementById("czmsg"); if (!el || !CZ.cur) return; const m = CZ.cur, c = m.c;
    el.classList.remove("in"); void el.offsetWidth;
    el.innerHTML = `<div class="cz-mh">${avatar(c, 1)}<div><b>Citizen #${c.no}</b><small>${c.g.n} · ${esc(m.tag || "")}</small></div><span class="cz-t">${m.t}</span></div><div class="cz-q">“${esc(m.text)}”</div><div class="cz-mf"><span>${esc(status(c))}</span><span class="cz-sim">model message · sample</span></div><div class="mut" style="font-size:11px;margin-top:8px;line-height:1.4">Sent to the model: ${esc(m.prompt)}</div>`;
    el.classList.add("in"); el.dataset.id = c.id; el.setAttribute("data-act", "czSel");
  }
  function listHtml() {
    const sel = S.czSel, rows = CZ.list.slice().sort((a, b) => (b.id === sel) - (a.id === sel) || a.no - b.no);
    return rows.map(c => `<div class="cz-row ${sel === c.id ? "on" : ""}" data-act="czSel" data-id="${c.id}">${avatar(c)}<div class="cz-i"><b>Citizen #${c.no}</b><small>${c.g.n} · ${esc(status(c))}</small></div><span class="cz-m" title="Strongest trait"><i style="background:${c.g.col}"></i>${topTrait(c)[0].replace(/_/g, " ")} ${topTrait(c)[1].toFixed(1)}</span></div>`).join("");
  }
  function leftHtml() {
    const L = CZ.list, moving = L.filter(c => !c.at).length, dest = {};
    L.forEach(c => { const k = c.at || c.to; dest[k] = (dest[k] || 0) + 1; });
    const ks = Object.keys(dest).sort((a, b) => dest[b] - dest[a]), mx = dest[ks[0]];
    const sel = L.find(c => c.id === S.czSel);
    const pc = v => Math.round(v * 100) + "%", nm = k => k === "home" ? "Home" : PLACES[k].t;
    const detail = sel ? Card(`Citizen #${sel.no}`, `<div class="cz-det">${avatar(sel)}<div><b>${sel.g.n}</b><small>${esc(status(sel))}</small></div><button class="btn sm" data-act="czClear">Close</button></div>
      <div class="cz-traits">${TRAITS.map(t => `<div class="cz-bar"><span>${t.replace(/_/g, " ")}</span><u><s style="width:${sel.traits[t] * 100}%"></s></u><em>${sel.traits[t].toFixed(2)}</em></div>`).join("")}</div>
      ${sel.dec ? `<div class="cz-last">Chose ${esc(nm(sel.dec.to))}, ${pc(sel.dec.p)}<small>Other options: ${sel.dec.alts.map(a => esc(nm(a.k)) + " " + pc(a.p)).join(", ")}</small></div>` : ""}
      <div class="cz-trail">${sel.trail.map(t => `<span>${esc(t.t)}${t.clock ? `<em>${t.clock}</em>` : ""}</span>`).join("<i>→</i>")}${sel.to ? `<i>→</i><span class="nx">${esc(placeOf(sel, sel.to).t)}</span>` : ""}</div>`) : "";
    return detail + `<div class="grid2">${Stat("net", L.length, "", "Citizens")}${Stat("car", moving, "", "On the move")}${Stat("shield", L.filter(c => c.at === "home").length, "", "At home")}${Stat("clock", L.filter(c => c.at && c.at !== "home").length, "", "At a place")}</div>` +
      Card("Where citizens are", ks.map(k => `<div class="cz-bar"><span>${k === "home" ? "Home" : PLACES[k].t}</span><u><s style="width:${dest[k] / mx * 100}%"></s></u><em>${dest[k]}</em></div>`).join("")) +
      Card("Roles", `<div class="cz-groups">${GROUPS.map(g => `<span><i style="background:${g.col}"></i>${g.n}<b>${L.filter(c => c.g === g).length}</b></span>`).join("")}</div>`);
  }
  function refreshUi() {
    if (S.domain !== "citizens") return;
    const l = document.getElementById("czleft"), li = document.getElementById("czlist"); if (l) l.innerHTML = leftHtml();
    if (li) { const top = li.scrollTop; li.innerHTML = listHtml(); li.scrollTop = top; }
  }
  window.viewCitizens = function () {
    const right = `<section class="card cz-feed"><div class="ct"><span>Citizen messages</span><span class="mut" style="font-weight:400;font-size:11px">written by the model, sample</span></div><div class="cz-msg" id="czmsg" title="Click to follow this citizen"><div class="cz-wait">Waiting for the next message…</div></div></section>
      <section class="card cz-listcard"><div class="ct"><span>Citizens</span><span class="mut" style="font-weight:400;font-size:11px">${CZ.list.length} · sample</span></div><div class="cz-list" id="czlist">${listHtml()}</div></section>`;
    setTimeout(() => { if (CZ.cur) showMsg(); }, 0);
    return { left: `<div id="czleft" style="display:contents">${leftHtml()}</div>`, right, bottom: "", low: false };
  };
  window.czStep = czStep;

  /* ---------- map ---------- */
  function pos(c, z) { return Pw(c.x, c.y, z); }
  /* a speech card with the citizen's photo and a tail, outlined in the group colour */
  const IMG = {};
  const faceImg = c => { let im = IMG[c.id]; if (!im) { im = IMG[c.id] = new Image(); im.src = c.face; } return im; };
  function wrap(g, text, maxW) { const words = text.split(" "), lines = []; let cur = ""; words.forEach(w => { const t = cur ? cur + " " + w : w; if (g.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t; }); if (cur) lines.push(cur); return lines.slice(0, 3); }
  function drawBubble(g, m, q) {
    const c = m.c, age = (performance.now() - CZ.curAt) / 1000, a = clamp(Math.min(age * 5, (3.3 - age) * 4), 0, 1);
    g.save(); g.globalAlpha = a; g.font = "12px system-ui,sans-serif";
    const lines = wrap(g, m.text, 190), tw = Math.max(...lines.map(l => g.measureText(l).width)), av = 38, pad = 9, w = av + pad * 3 + Math.max(tw, 90), h = Math.max(av + pad * 2, 20 + lines.length * 15 + pad * 2 - 6);
    const x = clamp(q[0] - w / 2, 8, W - w - 8), y = q[1] - 18 - h, tx = clamp(q[0], x + 18, x + w - 18);
    g.shadowColor = "rgba(0,0,0,.5)"; g.shadowBlur = 14; g.shadowOffsetY = 4; g.fillStyle = "rgba(18,19,36,.95)";
    g.beginPath(); g.roundRect(x, y, w, h, 14); g.moveTo(tx - 7, y + h); g.lineTo(tx, y + h + 9); g.lineTo(tx + 7, y + h); g.fill(); g.shadowColor = "transparent"; g.strokeStyle = c.g.col; g.lineWidth = 1.2; g.stroke();
    const ax = x + pad, ay = y + pad, im = faceImg(c);
    g.save(); g.beginPath(); g.roundRect(ax, ay, av, av, 10); g.clip(); if (im.complete && im.naturalWidth) g.drawImage(im, ax, ay, av, av); else { g.fillStyle = c.g.col; g.fillRect(ax, ay, av, av); } g.restore();
    g.strokeStyle = c.g.col; g.lineWidth = 2; g.beginPath(); g.roundRect(ax, ay, av, av, 10); g.stroke();
    g.textAlign = "left"; g.fillStyle = "#9aa0cf"; g.font = "600 10px system-ui,sans-serif"; g.fillText("Citizen #" + c.no + " · " + c.g.n, ax + av + pad, y + pad + 9);
    g.fillStyle = "#fff"; g.font = "12px system-ui,sans-serif"; lines.forEach((l, k) => g.fillText(l, ax + av + pad, y + pad + 25 + k * 15));
    g.restore();
  }
  window.czDraw = function (g, hits) {
    if (S.domain !== "citizens") return;
    const sel = CZ.list.find(c => c.id === S.czSel), r = clamp(2.2 + CAM.z * 1.8, 2.6, 5.2);
    // places
    Object.keys(PLACES).forEach(k => { if (k === "home") return; const p = PLACES[k], q = Pw(p.x, p.y, 2); if (q[0] < -1e4) return; g.fillStyle = "rgba(14,15,30,.82)"; g.strokeStyle = "rgba(143,155,255,.5)"; g.lineWidth = 1; g.font = "600 10px system-ui,sans-serif"; const w = g.measureText(p.t).width + 14; g.beginPath(); g.roundRect(q[0] - w / 2, q[1] - 22, w, 17, 8); g.fill(); g.stroke(); g.fillStyle = "#cfd4ff"; g.textAlign = "center"; g.fillText(p.t, q[0], q[1] - 10); g.textAlign = "left"; g.fillStyle = "rgba(143,155,255,.9)"; g.beginPath(); g.arc(q[0], q[1] - 2, 2.4, 0, 7); g.fill(); });
    if (sel && sel.path) { g.save(); g.setLineDash([5, 5]); g.strokeStyle = sel.g.col; g.lineWidth = 1.6; g.beginPath(); let first = true; [[sel.x, sel.y], ...sel.path.slice(sel.seg + 1)].forEach(pt => { const q = Pw(pt[0], pt[1], 2); if (first) { g.moveTo(q[0], q[1]); first = false; } else g.lineTo(q[0], q[1]); }); g.stroke(); g.restore(); }
    CZ.list.forEach(c => { const q = pos(c, 3); if (q[0] < -1e4) return; const on = c.id === S.czSel;
      if (on) { g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.beginPath(); g.arc(q[0], q[1], r + 5, 0, 7); g.stroke(); }
      g.fillStyle = c.g.col; g.globalAlpha = c.at ? .75 : 1; g.beginPath(); g.arc(q[0], q[1], on ? r + 1.5 : r, 0, 7); g.fill(); g.globalAlpha = 1; g.strokeStyle = "rgba(8,9,20,.85)"; g.lineWidth = 1; g.stroke();
      hits.push({ x: q[0], y: q[1], r: 9, id: c.id, label: `Citizen #${c.no} · ${c.g.n} · ${status(c)}`, kind: "cz" }); });
    // the citizen who is speaking
    const m = CZ.cur; if (m && performance.now() - CZ.curAt < 3300) { const q = pos(m.c, 3); if (q[0] > -1e4) drawBubble(g, m, q); }
  };
  A.czSel = el => { const id = +el.dataset.id; S.czSel = S.czSel === id ? null : id; const c = CZ.list.find(c => c.id === id); if (c && S.czSel != null && !RM.on) { /* keep camera */ } refreshUi(); };
  A.czClear = () => { S.czSel = null; refreshUi(); };
})();
