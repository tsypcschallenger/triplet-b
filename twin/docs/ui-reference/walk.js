/* Walk mode for the real map: a street-level camera that strolls along the real streets on its own,
   or that you steer (W A S D / arrows, drag to look). Loaded after realmap.js; hooks are called from index.html:
   rmWalkCam(camera) from updateCamera, rmWalkStep(dt) from the frame loop, A.walk from the map controls. */
(function () {
  "use strict";
  const EYE = 1.7, FOV_WALK = 68, FOV_ORBIT = 34, PACE = [["Walk", 1.7], ["Brisk", 3.4], ["Run", 6.5]];
  const WK = RM.walk = { on: false, blend: 0, dir: 1, auto: true, pace: 0, x: 0, z: 0, yaw: 0, pitch: -.03, lookYaw: 0, lookPitch: 0, lookIdle: 0, trail: [], cum: [], s: 0, node: -1, prev: -1, dist: 0, keys: {}, street: "", fov: FOV_WALK, hud: null, drag: null, dirty: true };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t, ease = t => t * t * (3 - 2 * t);
  const angd = (a, b) => ((b - a + 3 * Math.PI) % (2 * Math.PI)) - Math.PI;

  /* ----- walking graph: every street and footway ----- */
  function graph() {
    if (WK.G) return WK.G; const nodes = new Map(), list = [], adj = [], key = (x, z) => Math.round(x * 3) + "," + Math.round(z * 3);
    const node = (x, z) => { const k = key(x, z); let i = nodes.get(k); if (i == null) { i = list.length; nodes.set(k, i); list.push([x + RM.OX, z + RM.OZ]); adj.push([]); } return i; };
    REAL_MAP.roads.forEach((r, ri) => { for (let j = 0; j < r.p.length - 1; j++) { const a = node(r.p[j][0], r.p[j][1]), b = node(r.p[j + 1][0], r.p[j + 1][1]); if (a === b) continue; adj[a].push({ to: b, ri }); adj[b].push({ to: a, ri }); } });
    return (WK.G = { list, adj });
  }
  const WEIGHT = { major: 3, street: 2.6, walk: 1.8, foot: 1.4, service: .6 };
  function sideOffset(ri) { const r = REAL_MAP.roads[ri]; if (!r || r.t === "foot" || r.t === "walk") return 0; return clamp((r.w || 7) / 2 + 1.1, 2.2, 9); }

  /* ----- the trail: a polyline of centre-line points the walker follows ----- */
  function addPoint(x, z, ri) { const t = WK.trail, n = t.length; if (n && Math.hypot(x - t[n - 1][0], z - t[n - 1][1]) < .01) return; t.push([x, z, ri]); WK.cum.push(n ? WK.cum[n - 1] + Math.hypot(x - t[n - 1][0], z - t[n - 1][1]) : 0); }
  function extend() {
    const G = graph(); let guard = 0;
    while (WK.cum.length && WK.cum[WK.cum.length - 1] - WK.s < 90 && guard++ < 12) {
      const cur = WK.node, es = G.adj[cur]; if (!es.length) break;
      const hx = WK.trail.length > 1 ? WK.trail[WK.trail.length - 1][0] - WK.trail[WK.trail.length - 2][0] : Math.sin(WK.yaw), hz = WK.trail.length > 1 ? WK.trail[WK.trail.length - 1][1] - WK.trail[WK.trail.length - 2][1] : -Math.cos(WK.yaw), hl = Math.hypot(hx, hz) || 1;
      let cand = es.filter(e => e.to !== WK.prev); if (!cand.length) cand = es;
      const sc = cand.map(e => { const r = REAL_MAP.roads[e.ri], dx = G.list[e.to][0] - G.list[cur][0], dz = G.list[e.to][1] - G.list[cur][1], dl = Math.hypot(dx, dz) || 1, straight = (dx * hx + dz * hz) / (dl * hl);
        const seen = WK.visited.get(e.to) || 0; return (WEIGHT[r.t] || 1) * (1.2 + straight) * (r.n ? 1.3 : 1) / (1 + seen * 1.6) * (.7 + Math.random() * .6); });
      let tot = sc.reduce((a, b) => a + Math.max(.01, b), 0), pick = Math.random() * tot, k = 0; for (; k < sc.length - 1; k++) { pick -= Math.max(.01, sc[k]); if (pick <= 0) break; }
      const e = cand[k]; WK.prev = cur; WK.node = e.to; WK.visited.set(e.to, (WK.visited.get(e.to) || 0) + 1); addPoint(G.list[e.to][0], G.list[e.to][1], e.ri);
    }
  }
  function trim() { if (WK.s > 120 && WK.trail.length > 6) { let k = 0; while (k < WK.trail.length - 4 && WK.cum[k + 1] < WK.s - 30) k++; if (k > 0) { const base = WK.cum[k]; WK.trail.splice(0, k); WK.cum.splice(0, k); WK.cum = WK.cum.map(c => c - base); WK.s -= base; } } }
  function at(s) { const t = WK.trail, c = WK.cum; if (!t.length) return [WK.x, WK.z, 0]; s = clamp(s, 0, c[c.length - 1]); let i = 1; while (i < c.length - 1 && c[i] < s) i++; const a = t[i - 1], b = t[i], L = c[i] - c[i - 1] || 1, f = clamp((s - c[i - 1]) / L, 0, 1); return [lerp(a[0], b[0], f), lerp(a[1], b[1], f), b[2]]; }

  function startTrail(x, z, heading) {
    const G = graph(); let bi = 0, bd = 1e9; G.list.forEach((p, i) => { const d = Math.hypot(p[0] - x, p[1] - z) + (G.adj[i].length ? 0 : 1e3); if (d < bd) { bd = d; bi = i; } });
    WK.trail = []; WK.cum = []; WK.s = 0; WK.visited = new Map(); WK.node = bi; WK.prev = -1;
    // first leg: from where we stand to the nearest node, then follow the streets
    addPoint(x, z, -1); addPoint(G.list[bi][0], G.list[bi][1], G.adj[bi][0] ? G.adj[bi][0].ri : 0); WK.visited.set(bi, 1);
    extend();
  }

  /* ----- collision against real buildings (manual walking) ----- */
  function blocked(x, z) {
    const R = .55, pts = [[x, z], [x + R, z], [x - R, z], [x, z + R], [x, z - R]], b = RM.B || [];
    for (const q of pts) for (let i = 0; i < b.length; i++) { const bb = b[i]; const px = q[0] - RM.OX, pz = q[1] - RM.OZ, P = bb.p; let mnx = 1e9, mxx = -1e9, mnz = 1e9, mxz = -1e9; if (!bb._bb) { for (const v of P) { mnx = Math.min(mnx, v[0]); mxx = Math.max(mxx, v[0]); mnz = Math.min(mnz, v[1]); mxz = Math.max(mxz, v[1]); } bb._bb = [mnx, mxx, mnz, mxz]; } const B = bb._bb;
      if (px < B[0] || px > B[1] || pz < B[2] || pz > B[3]) continue; let ins = false; for (let a = 0, c = P.length - 1; a < P.length; c = a++) if ((P[a][1] > pz) !== (P[c][1] > pz) && px < (P[c][0] - P[a][0]) * (pz - P[a][1]) / (P[c][1] - P[a][1]) + P[a][0]) ins = !ins; if (ins) return true; }
    return false;
  }

  window.rmBlocked = blocked;
  window.rmBldAt = function (x, z) { const b = RM.B || [], px = x - RM.OX, pz = z - RM.OZ; for (let i = 0; i < b.length; i++) { const bb = b[i], P = bb.p; if (!bb._bb) { let mnx = 1e9, mxx = -1e9, mnz = 1e9, mxz = -1e9; for (const v of P) { mnx = Math.min(mnx, v[0]); mxx = Math.max(mxx, v[0]); mnz = Math.min(mnz, v[1]); mxz = Math.max(mxz, v[1]); } bb._bb = [mnx, mxx, mnz, mxz]; } const B = bb._bb; if (px < B[0] || px > B[1] || pz < B[2] || pz > B[3]) continue; let ins = false; for (let a = 0, c = P.length - 1; a < P.length; c = a++) if ((P[a][1] > pz) !== (P[c][1] > pz) && px < (P[c][0] - P[a][0]) * (pz - P[a][1]) / (P[c][1] - P[a][1]) + P[a][0]) ins = !ins; if (ins) return bb; } return null; };
  /* ----- stepping ----- */
  function nearestStreet() {
    const segs = rmSegs(), R = REAL_MAP.roads; let best = null, bd = 1e9;
    for (const s of segs) { const r = R[s[4]]; if (!r.n) continue; const dx = s[2] - s[0], dz = s[3] - s[1], L = dx * dx + dz * dz, t = L ? clamp(((WK.x - s[0]) * dx + (WK.z - s[1]) * dz) / L, 0, 1) : 0, d = Math.hypot(WK.x - (s[0] + dx * t), WK.z - (s[1] + dz * t)); if (d < bd) { bd = d; best = r; } }
    return bd < 45 ? best.n : "";
  }
  window.rmWalkStep = function (dt) {
    if (!WK.on) return; dt = Math.min(dt, .05);
    WK.blend = clamp(WK.blend + dt / 1.6 * WK.dir, 0, 1); if (WK.dir < 0 && WK.blend <= 0) { finishExit(); return; }
    const k = WK.keys, fwd = (k.w || k.arrowup ? 1 : 0) - (k.s || k.arrowdown ? 1 : 0), str = (k.d ? 1 : 0) - (k.a ? 1 : 0), turn = (k.arrowright ? 1 : 0) - (k.arrowleft ? 1 : 0), sprint = k.shift ? 2 : 1;
    if (turn) WK.yaw += turn * 1.7 * dt;
    if (WK.auto && (fwd || str)) { WK.auto = false; syncHud(); }
    const speed = PACE[WK.pace][1];
    if (WK.auto) {
      extend(); trim(); const prev = WK.s; WK.s = Math.min(WK.s + speed * dt, WK.cum[WK.cum.length - 1] - 1); WK.dist += WK.s - prev;
      const c = at(WK.s), a = at(WK.s + 1.5), b = at(WK.s - 1.5), tx = a[0] - b[0], tz = a[1] - b[1], tl = Math.hypot(tx, tz) || 1, off = sideOffset(c[2]) * .85;
      const nx = c[0] + (-tz / tl) * off, nz = c[1] + (tx / tl) * off; // right-hand side of the direction of travel
      WK.x += (nx - WK.x) * Math.min(1, dt * 6); WK.z += (nz - WK.z) * Math.min(1, dt * 6);
      const la = at(WK.s + clamp(speed * 2.4, 6, 18)), want = Math.atan2(la[0] - c[0], -(la[1] - c[1]));
      WK.yaw += clamp(angd(WK.yaw, want) * Math.min(1, dt * 4), -2.2 * dt, 2.2 * dt);
      WK.lookIdle += dt; if (WK.lookIdle > 2.2) { WK.lookYaw *= Math.exp(-dt * 2.2); WK.lookPitch *= Math.exp(-dt * 2.2); }
    } else {
      const sp = (k.shift ? 6.5 : 3.2) * dt, fx = Math.sin(WK.yaw), fz = -Math.cos(WK.yaw), rx = -fz, rz = fx, mx = (fx * fwd + rx * str) * sp, mz = (fz * fwd + rz * str) * sp;
      if (mx || mz) { WK.dist += Math.hypot(mx, mz); if (!blocked(WK.x + mx, WK.z + mz)) { WK.x += mx; WK.z += mz; } else if (!blocked(WK.x + mx, WK.z)) WK.x += mx; else if (!blocked(WK.x, WK.z + mz)) WK.z += mz; }
      const bx = RM.OX + REAL_MAP.bounds[0] + 6, ex = RM.OX + REAL_MAP.bounds[2] - 6, bz = RM.OZ + REAL_MAP.bounds[1] + 6, ez = RM.OZ + REAL_MAP.bounds[3] - 6; WK.x = clamp(WK.x, bx, ex); WK.z = clamp(WK.z, bz, ez);
    }
    // eye bob scales with the pace
    WK.bobT += dt * (WK.auto || fwd || str ? speed * (WK.auto ? 1 : (k.shift ? 2 : 1.1)) : 0) * 2.1; WK.bob = Math.sin(WK.bobT) * (.03 + .012 * WK.pace) * (WK.auto || fwd || str ? 1 : 0);
    WK.tick = (WK.tick + 1) % 12; if (WK.tick === 0) WK.street = nearestStreet();
    hud();
  };
  WK.bobT = 0; WK.bob = 0; WK.tick = 0; WK.visited = new Map();

  /* ----- camera ----- */
  function orbitPose() { const t = CAM.t2d, az = lerp(CAM.az, 0, t), pol = lerp(CAM.pol, .02, t), d = 900 / CAM.z; return { p: [CAM.x + d * Math.sin(pol) * Math.sin(az), d * Math.cos(pol), CAM.y + d * Math.sin(pol) * Math.cos(az)], l: [CAM.x, 0, CAM.y] }; }
  let lastNear = 0;
  window.rmWalkCam = function (c) {
    if (!WK.on) { if (c.fov !== FOV_ORBIT || c.near !== 2) { c.fov = FOV_ORBIT; c.near = 2; c.far = 4000; c.updateProjectionMatrix(); } return false; }
    const yaw = WK.yaw + WK.lookYaw, pit = clamp(WK.pitch + WK.lookPitch, -1.2, 1.1), eye = [WK.x, EYE + WK.bob, WK.z], look = [eye[0] + Math.sin(yaw) * Math.cos(pit) * 20, eye[1] + Math.sin(pit) * 20, eye[2] - Math.cos(yaw) * Math.cos(pit) * 20], o = orbitPose(), b = ease(WK.blend);
    c.near = .35; c.far = 2600; c.fov = lerp(FOV_ORBIT, WK.fov, b); c.aspect = W / H;
    c.position.set(lerp(o.p[0], eye[0], b), lerp(o.p[1], eye[1], b), lerp(o.p[2], eye[2], b)); c.lookAt(lerp(o.l[0], look[0], b), lerp(o.l[1], look[1], b), lerp(o.l[2], look[2], b));
    c.updateProjectionMatrix(); c.setViewOffset(W, H, -(centerX() - W / 2), 0, W, H); c.updateMatrixWorld(); return true;
  };

  /* ----- enter and leave ----- */
  function enter() {
    if (!RM.on || !RM.built) { toast("Walking needs the real map"); return; }
    if (WK.on && WK.dir > 0) return;
    if (!WK.on) {
      WK.on = true; WK.blend = 0; WK.auto = true; WK.dist = 0; WK.lookYaw = WK.lookPitch = 0;
      // start on the main avenue (or wherever the view is centred), facing along it
      const A = REAL_MAP.axis, s0 = A ? A.p[Math.floor(A.p.length * .4)] : [0, 0], sx = A ? s0[0] + RM.OX : CAM.x, sz = A ? s0[1] + RM.OZ : CAM.y;
      WK.x = sx; WK.z = sz; WK.yaw = A ? Math.atan2(A.p[Math.floor(A.p.length * .4) + 1][0] - s0[0], -(A.p[Math.floor(A.p.length * .4) + 1][1] - s0[1])) : 0; WK.street = "";
      startTrail(WK.x, WK.z, WK.yaw);
    }
    WK.dir = 1; RM.hover = RM.picked = null; $("#pcard").classList.add("hidden"); document.body.classList.add("walking"); ensureHud(); syncHud(); toast("Walking mode: Esc to leave");
  }
  function leave() { if (!WK.on) return; WK.dir = -1; WK.keys = {}; document.body.classList.remove("walking"); if (WK.hud) WK.hud.classList.add("off"); }
  function finishExit() { WK.on = false; WK.blend = 0; WK.dir = 1; GL.fogMul = 2.4; }
  window.rmWalkToggle = function () { WK.on && WK.dir > 0 ? leave() : enter(); };

  /* ----- input ----- */
  const typing = e => /^(input|textarea|select)$/i.test((e.target.tagName || "")) || e.target.isContentEditable;
  document.addEventListener("keydown", e => {
    if (!WK.on || typing(e)) return; const k = e.key.toLowerCase();
    if (k === "escape") { leave(); e.stopImmediatePropagation(); return; }
    if (k === " ") { e.preventDefault(); toggleAuto(); return; }
    if (k === "p") { cyclePace(); return; }
    if (["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright", "shift"].includes(k)) { WK.keys[k] = true; e.preventDefault(); }
  }, true);
  document.addEventListener("keyup", e => { const k = e.key.toLowerCase(); delete WK.keys[k]; });
  addEventListener("blur", () => { WK.keys = {}; });
  const cvEl = document.getElementById("map");
  const capt = (type, fn) => cvEl.addEventListener(type, e => { if (!WK.on) return; e.stopImmediatePropagation(); fn(e); }, true);
  capt("pointerdown", e => { WK.drag = { x: e.clientX, y: e.clientY }; cvEl.setPointerCapture(e.pointerId); cvEl.classList.add("drag"); });
  capt("pointermove", e => { if (!WK.drag) return; const dx = e.clientX - WK.drag.x, dy = e.clientY - WK.drag.y; WK.drag.x = e.clientX; WK.drag.y = e.clientY; const sens = WK.fov / 68 * .0042;
    if (WK.auto) { WK.lookYaw = clamp(WK.lookYaw + dx * sens, -2.4, 2.4); WK.lookPitch = clamp(WK.lookPitch - dy * sens, -.7, .6); WK.lookIdle = 0; } else { WK.yaw += dx * sens; WK.pitch = clamp(WK.pitch - dy * sens, -1.1, 1); } });
  const endDrag = () => { WK.drag = null; cvEl.classList.remove("drag"); };
  capt("pointerup", endDrag); capt("pointercancel", endDrag);
  capt("wheel", e => { e.preventDefault(); WK.fov = clamp(WK.fov * (e.deltaY < 0 ? .93 : 1.07), 40, 95); });
  capt("dblclick", () => { }); capt("contextmenu", e => e.preventDefault());

  function toggleAuto() {
    if (WK.auto) WK.auto = false; else { WK.auto = true; WK.lookYaw = WK.lookPitch = 0; startTrail(WK.x, WK.z, WK.yaw); }
    syncHud();
  }
  function cyclePace() { WK.pace = (WK.pace + 1) % PACE.length; syncHud(); }

  /* ----- HUD: street name, buttons, mini map ----- */
  const css = document.createElement("style"); css.textContent = `
  #walkhud{position:absolute;bottom:118px;transform:translateX(-50%);z-index:12;display:flex;flex-direction:column;align-items:center;gap:10px;transition:opacity .4s;pointer-events:none}
  #walkhud.off{opacity:0}
  #walkhud>*{flex:none}
  #walkhud .wst{padding:8px 18px;line-height:1.25;border-radius:20px;background:rgba(14,15,26,.82);border:1px solid var(--line);backdrop-filter:blur(12px);font-size:15px;font-weight:500;min-width:160px;text-align:center;transition:all .3s;white-space:nowrap}
  #walkhud .wst small{display:block;font-size:10.5px;font-weight:400;color:var(--mut);letter-spacing:.7px;text-transform:uppercase;margin-bottom:1px}
  #walkhud .bar{display:flex;gap:8px;pointer-events:auto}
  #walkhud button{padding:7px 13px;border-radius:16px;background:rgba(14,15,26,.82);border:1px solid var(--line);color:var(--text);font-size:12px;cursor:pointer;backdrop-filter:blur(10px);white-space:nowrap}
  #walkhud button:hover{border-color:var(--acc2)}
  #walkhud button.on{background:rgba(108,124,255,.22);border-color:rgba(108,124,255,.6)}
  #walkhud button.x{color:#ff9aa0;border-color:rgba(255,90,99,.4)}
  #walkhud .keys{font-size:11px;color:var(--mut);padding:5px 12px;border-radius:14px;background:rgba(14,15,26,.6)}
  #walkhud .keys b{color:var(--text);font-weight:500}
  #walkmini{position:absolute;left:calc(var(--lw) + 108px);bottom:122px;z-index:12;width:156px;height:156px;border-radius:50%;overflow:hidden;border:1px solid var(--line);background:rgba(10,12,24,.85);backdrop-filter:blur(8px);transition:opacity .4s}
  #walkmini.off{opacity:0;pointer-events:none}
  #walkmini canvas{width:100%;height:100%;display:block}
  body.walking #stage .scale,body.walking #banner,body.walking #pcard{opacity:0;pointer-events:none}
  body.walking .vig{opacity:.55}
  body.walking #map{cursor:grab}
  `; document.head.appendChild(css);
  function ensureHud() {
    if (WK.hud) { WK.hud.classList.remove("off"); WK.mini.classList.remove("off"); return; }
    const st = document.getElementById("stage"), h = document.createElement("div"); h.id = "walkhud";
    h.innerHTML = `<div class="wst"><small id="whDir">Heading N</small><span id="whSt">Walking</span></div>
      <div class="bar"><button id="whAuto"></button><button id="whPace"></button><button id="whExit" class="x">Leave</button></div>
      <div class="keys"><b>W A S D</b> or arrows walk · <b>drag</b> look · <b>scroll</b> zoom · <b>Shift</b> run · <b>Space</b> auto stroll · <b>Esc</b> leave</div>`;
    st.appendChild(h); WK.hud = h; const m = document.createElement("div"); m.id = "walkmini"; m.innerHTML = `<canvas width="312" height="312"></canvas>`; st.appendChild(m); WK.mini = m;
    h.querySelector("#whAuto").onclick = toggleAuto; h.querySelector("#whPace").onclick = cyclePace; h.querySelector("#whExit").onclick = leave;
    buildMini();
  }
  function syncHud() {
    if (!WK.hud) return; const a = WK.hud.querySelector("#whAuto"), p = WK.hud.querySelector("#whPace");
    a.textContent = WK.auto ? "Auto stroll: on" : "Resume auto stroll"; a.classList.toggle("on", WK.auto); p.textContent = "Pace: " + PACE[WK.pace][0];
  }
  const DIRS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  let lastStreet = null;
  function hud() {
    if (!WK.hud) return; WK.hud.style.left = centerX() + "px";
    const y = ((WK.yaw + WK.lookYaw) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI), d = DIRS[Math.round(y / (Math.PI / 4)) % 8];
    const dirEl = WK.hud.querySelector("#whDir"), stEl = WK.hud.querySelector("#whSt"); dirEl.textContent = `Heading ${d} · ${Math.round(WK.dist)} m walked`;
    if (WK.street !== lastStreet) { lastStreet = WK.street; stEl.textContent = WK.street || "Walking"; }
    drawMini();
  }
  function buildMini() {
    const c = document.createElement("canvas"), D = REAL_MAP, S2 = 312, b = D.bounds, k = (S2 - 16) / Math.max(b[2] - b[0], b[3] - b[1]); c.width = c.height = S2; const x = c.getContext("2d");
    x.lineCap = "round"; D.roads.forEach(r => { x.strokeStyle = r.t === "major" ? "rgba(160,170,255,.85)" : r.t === "foot" ? "rgba(120,150,200,.25)" : "rgba(130,140,200,.5)"; x.lineWidth = r.t === "major" ? 3 : r.t === "foot" ? 1 : 1.8; x.beginPath(); r.p.forEach((q, i) => { const px = S2 / 2 + (q[0] - (b[0] + b[2]) / 2) * k, py = S2 / 2 + (q[1] - (b[1] + b[3]) / 2) * k; i ? x.lineTo(px, py) : x.moveTo(px, py); }); x.stroke(); });
    x.fillStyle = "rgba(90,100,170,.45)"; D.buildings.forEach(bd => { if (!bd.real) return; x.beginPath(); bd.p.forEach((q, i) => { const px = S2 / 2 + (q[0] - (b[0] + b[2]) / 2) * k, py = S2 / 2 + (q[1] - (b[1] + b[3]) / 2) * k; i ? x.lineTo(px, py) : x.moveTo(px, py); }); x.fill(); });
    WK.miniBase = c; WK.miniK = k;
  }
  function drawMini() {
    const cvs = WK.mini && WK.mini.querySelector("canvas"); if (!cvs || !WK.miniBase) return; const x = cvs.getContext("2d"), S2 = 312, b = REAL_MAP.bounds, k = WK.miniK, lx = WK.x - RM.OX, lz = WK.z - RM.OZ;
    x.clearRect(0, 0, S2, S2); x.save(); x.translate(S2 / 2, S2 / 2); x.rotate(-(WK.yaw + WK.lookYaw)); x.translate(-(S2 / 2 + (lx - (b[0] + b[2]) / 2) * k), -(S2 / 2 + (lz - (b[1] + b[3]) / 2) * k)); x.drawImage(WK.miniBase, 0, 0); x.restore();
    // view cone, always pointing up because the map turns with you
    const g = x.createRadialGradient(S2 / 2, S2 / 2, 4, S2 / 2, S2 / 2, 110); g.addColorStop(0, "rgba(143,155,255,.55)"); g.addColorStop(1, "rgba(143,155,255,0)"); x.fillStyle = g; x.beginPath(); x.moveTo(S2 / 2, S2 / 2); const half = WK.fov * Math.PI / 360 * 1.3; x.arc(S2 / 2, S2 / 2, 110, -Math.PI / 2 - half, -Math.PI / 2 + half); x.closePath(); x.fill();
    x.fillStyle = "#fff"; x.strokeStyle = "#6c7cff"; x.lineWidth = 3; x.beginPath(); x.arc(S2 / 2, S2 / 2, 7, 0, 7); x.fill(); x.stroke();
    x.fillStyle = "rgba(255,255,255,.75)"; x.font = "600 18px system-ui,sans-serif"; x.textAlign = "center"; x.fillText("N", S2 / 2 + Math.sin(WK.yaw + WK.lookYaw) * 132, S2 / 2 - Math.cos(WK.yaw + WK.lookYaw) * 132 + 6);
  }
})();
