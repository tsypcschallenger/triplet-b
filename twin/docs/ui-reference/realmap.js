/* ==========================================================================
   Real map layer: streets, buildings, trees and names from OpenStreetMap.
   data/real_map.js is made by prep_real_map.py (merged road polygons, heights
   with their source, generated filler that follows the street edge).
   Everything is in world metres like the demo grid (x east, z south, y up);
   the data is centred on the origin, so the layer is shifted to the demo's
   world centre. The demo simulation (cars, units, sensors, incidents) is
   mapped onto the real avenue with RW() and snapped to real features with Wp().
   Loaded before the main script; it only touches S, GL, CAM, P at call time.
   ========================================================================== */
const RM = { on: false, built: false, g: null, roadG: null, OX: 240, OZ: 180, axis: null, anchors: [], pin: new Map(), hover: null, picked: null, cars: [], B: [], names: [], mats: null, cur: null, fire: null, floodPos: [130, 262], graph: null, bounds: [0, 0, 0, 0] };

const RM_THEME = {
  night: { rgnd: 0x10121c, rwalk: 0x2c3150, rpark: 0x1c3a2c, rwater: 0x10305e, rservice: 0x3d4363, rstreet: 0x474d70, rmajor: 0x505678, rfoot: 0x69719a, rdeck: 0x6a72a0, rmark: 0xa6acd2,
    rroof: 0x7e89bd, rwall: 0x485078, rfroof: 0x5e6794, rfwall: 0x394063, rcrown: 0x2f6e4e, rtrunk: 0x2a1f18, redge: 0x9aa6ff, rfedge: 0x6672b8, rfade: 0x0b0c14,
    rmarkE: 0x4a5078, rroadE: 0x151830, rroofE: 0x1a2048, rwaterE: 0x0b2a6a, rwaterEI: .35, redgeO: .34, rfedgeO: .14, lampI: 1, poolI: .3, sunMul: 1, hemiMul: 1, sunX: -160, sunY: 340, sunZ: -120 },
  morning: { rgnd: 0xcdc7b6, rwalk: 0xe4dfd0, rpark: 0xa6cc98, rwater: 0x7db3e2, rservice: 0x8f939e, rstreet: 0x868a96, rmajor: 0x7a7e8a, rfoot: 0xf3eee0, rdeck: 0xd8d4c8, rmark: 0xf6f6f2,
    rroof: 0xfaf8f2, rwall: 0xd9d5c8, rfroof: 0xece8dc, rfwall: 0xc9c5b8, rcrown: 0x6aa86c, rtrunk: 0x5a4636, redge: 0x8a93b0, rfedge: 0xa9aec0, rfade: 0xb8c8de,
    rmarkE: 0x000000, rroadE: 0x000000, rroofE: 0x000000, rwaterE: 0x000000, rwaterEI: 0, redgeO: .38, rfedgeO: .22, lampI: 0, poolI: 0, sunMul: .8, hemiMul: 1.12, sunX: 60, sunY: 400, sunZ: 90 },
};
const RM_COLORS = ["rgnd", "rwalk", "rpark", "rwater", "rservice", "rstreet", "rmajor", "rfoot", "rdeck", "rmark", "rroof", "rwall", "rfroof", "rfwall", "rcrown", "rtrunk", "redge", "rfedge", "rfade", "rmarkE", "rroofE", "rwaterE", "rroadE"];

/* ----- mapping the demo world onto the real avenue ----- */
function rmAxis() {
  const a = REAL_MAP.axis; if (!a || a.p.length < 2) return null;
  const pts = a.p.map(p => [p[0] + RM.OX, p[1] + RM.OZ]), cum = [0], tan = [];
  for (let i = 0; i < pts.length - 1; i++) { const dx = pts[i + 1][0] - pts[i][0], dz = pts[i + 1][1] - pts[i][1], L = Math.hypot(dx, dz) || 1; cum.push(cum[i] + L); tan.push([dx / L, dz / L]); }
  tan.push(tan[tan.length - 1]);
  return { pts, cum, tan, len: cum[cum.length - 1], s0: a.s0, kl: clamp(a.sep / 16, .55, 1.6) };
}
/* demo (x, y) -> real world (x, z): along the avenue by x, across it by y (the demo avenue runs along y = 185 and its cross street sits at x = 240) */
function RW(x, y) {
  const A = RM.on && RM.axis; if (!A) return [x, y];
  const s = A.s0 + (x - 240); let i = 0;
  if (s >= A.len) i = A.pts.length - 2; else if (s > 0) { let lo = 0, hi = A.pts.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (A.cum[m] <= s) lo = m; else hi = m; } i = lo; }
  const t = A.tan[i], d = s - A.cum[i], lat = (y - 185) * A.kl;
  return [A.pts[i][0] + t[0] * d - t[1] * lat, A.pts[i][1] + t[1] * d + t[0] * lat];
}
/* the same, for things that sit on a feature (sensors, incidents, stations): snapped to the real road or building they belong to */
function Wp(x, y) {
  if (!RM.on) return [x, y];
  const k = x + "," + y; let v = RM.pin.get(k); if (!v) { v = rmPinFor(x, y); RM.pin.set(k, v); } return v.p;
}
function WpF(x, y) { if (!RM.on) return null; Wp(x, y); return RM.pin.get(x + "," + y).f; }
function Pw(x, y, z = 0) { const w = Wp(x, y); return P(w[0], w[1], z); }
function rmPinFor(x, y) {
  for (const a of RM.anchors) if (Math.hypot(a.x - x, a.y - y) < a.r) return { p: [a.cx, a.cz], f: { k: "b", i: a.i } };
  const q = RW(x, y); if (Math.abs(y - 185) <= 22) return { p: q, f: null };      // on the avenue already
  return rmSnapRoad(q);
}
function rmSegs() {
  if (RM.segs) return RM.segs; const out = [];
  REAL_MAP.roads.forEach((r, i) => { for (let j = 0; j < r.p.length - 1; j++) out.push([r.p[j][0] + RM.OX, r.p[j][1] + RM.OZ, r.p[j + 1][0] + RM.OX, r.p[j + 1][1] + RM.OZ, i]); }); return (RM.segs = out);
}
function rmNearRoad(q, skipFoot = true) {
  let best = null, bd = 1e9; const R = REAL_MAP.roads;
  for (const s of rmSegs()) { if (skipFoot && R[s[4]].t === "foot") continue;
    const dx = s[2] - s[0], dz = s[3] - s[1], L = dx * dx + dz * dz, t = L ? clamp(((q[0] - s[0]) * dx + (q[1] - s[1]) * dz) / L, 0, 1) : 0, px = s[0] + dx * t, pz = s[1] + dz * t, d = Math.hypot(q[0] - px, q[1] - pz);
    if (d < bd) { bd = d; best = { p: [px, pz], i: s[4], d }; } }
  return best;
}
function rmSnapRoad(q) { const n = rmNearRoad(q); return n ? { p: n.p, f: { k: "r", i: n.i } } : { p: q, f: null }; }
function fireBox() { return RM.on && RM.fire ? RM.fire : FIRE_B; }
function scaleCam(sc) { return RM.on ? rmCam(sc) : SCALE_CAM[sc]; }
function rmCam(sc) {
  const c = RW(240, 185), j = RW(205, 185);
  if (sc === "City") return { x: RM.OX, y: RM.OZ - 24, z: S.t2d ? .44 : .5 };
  if (sc === "District") return { x: c[0], y: c[1], z: 1.05 };
  return { x: j[0], y: j[1], z: 2.3 };
}
function rmClampCam(c) {
  const [x0, z0, x1, z1] = RM.bounds, m = 40; c.tx = clamp(c.tx, x0 + RM.OX - m, x1 + RM.OX + m); c.ty = clamp(c.ty, z0 + RM.OZ - m, z1 + RM.OZ + m);
}
const RM_ZOOM = [.4, 3.4];

/* ----- geometry helpers ----- */
function rmFlat(rings, y, mat) {
  const shapes = rings.map(r => { const s = new THREE.Shape(r[0].map(p => new THREE.Vector2(p[0], -p[1]))); for (let i = 1; i < r.length; i++) s.holes.push(new THREE.Path(r[i].map(p => new THREE.Vector2(p[0], -p[1])))); return s; });
  if (!shapes.length) return null;
  const geo = new THREE.ShapeGeometry(shapes); geo.rotateX(-Math.PI / 2); geo.translate(RM.OX, y, RM.OZ);
  const m = new THREE.Mesh(geo, mat); m.receiveShadow = true; return m;
}
function rmPrism(pts, depth, y0) {
  const sh = new THREE.Shape(pts.map(p => new THREE.Vector2(p[0] + RM.OX, -(p[1] + RM.OZ)))), g = new THREE.ExtrudeGeometry(sh, { depth, bevelEnabled: false });
  g.rotateX(-Math.PI / 2); g.translate(0, y0, 0); return g;
}
const rmAcc = () => ({ p: [], n: [] });
function rmAdd(acc, geo, onlyIdx) {
  const g = geo.index ? geo.toNonIndexed() : geo, P0 = g.attributes.position.array, N0 = g.attributes.normal.array;
  if (!onlyIdx) { for (let i = 0; i < P0.length; i++) { acc.p.push(P0[i]); acc.n.push(N0[i]); } return; }
  g.groups.forEach(gr => { if (gr.materialIndex !== onlyIdx.mi) return; for (let i = gr.start * 3; i < (gr.start + gr.count) * 3; i++) { onlyIdx.to.p.push(P0[i]); onlyIdx.to.n.push(N0[i]); } });
}
function rmAddExtrude(caps, sides, geo) { rmAdd(null, geo, { mi: 0, to: caps }); rmAdd(null, geo, { mi: 1, to: sides }); }
function rmMesh(acc, mat, shadow = true) {
  if (!acc.p.length) return null;
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(acc.p, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(acc.n, 3));
  const m = new THREE.Mesh(g, mat); m.castShadow = m.receiveShadow = shadow; return m;
}
function rmQuads(list, y, mat) {  // list of 4-point flat quads [[x,z] x4], world coords
  const pos = [], nor = [], idx = []; list.forEach((q, k) => { q.forEach(p => { pos.push(p[0], y, p[1]); nor.push(0, 1, 0); }); idx.push(k * 4, k * 4 + 2, k * 4 + 1, k * 4, k * 4 + 3, k * 4 + 2); });
  if (!list.length) return null;
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3)); g.setIndex(idx);
  const m = new THREE.Mesh(g, mat); m.receiveShadow = true; return m;
}
function rmCentroid(p) { let x = 0, z = 0; p.forEach(q => { x += q[0]; z += q[1]; }); return [x / p.length, z / p.length]; }
function rmMaterials() {
  const std = o => new THREE.MeshStandardMaterial(Object.assign({ roughness: .92, metalness: .03 }, o));
  const flat = (k, o = {}) => std(Object.assign({ roughness: .97, polygonOffset: true, polygonOffsetFactor: -k, polygonOffsetUnits: -k }, o));
  RM.mats = { rgnd: std({}), rwalk: flat(1), rpark: flat(1), rwater: flat(2, { roughness: .25, metalness: .1, emissive: 0x0b2a6a, emissiveIntensity: .35 }),
    rservice: flat(3, { emissive: 0x151830 }), rstreet: flat(4, { emissive: 0x151830 }), rmajor: flat(5, { emissive: 0x151830 }), rfoot: flat(7, { emissive: 0x1a1e3a }), rmark: flat(9, { roughness: .8, emissive: 0x3c4268, side: THREE.DoubleSide }), rdeck: std({}),
    rroof: std({ roughness: .62, metalness: .08, emissive: 0x1a2048 }), rwall: std({ roughness: .72, metalness: .05 }), rfroof: std({ roughness: .78, emissive: 0x0e1230 }), rfwall: std({ roughness: .85 }),
    rcrown: std({ roughness: .95 }), rtrunk: std({}), redge: new THREE.LineBasicMaterial({ color: 0x9aa6ff, transparent: true, opacity: .3 }), rfedge: new THREE.LineBasicMaterial({ color: 0x6672b8, transparent: true, opacity: .14 }) };
}
function rmTheme(k, snap) {
  if (!RM.built) return;
  const T = RM_THEME[S.theme]; if (!RM.cur) { RM.cur = {}; RM.tc = new THREE.Color(); for (const key in T) RM.cur[key] = RM_COLORS.includes(key) ? new THREE.Color(T[key]) : T[key]; }
  const c = RM.cur; for (const key in T) { if (RM_COLORS.includes(key)) c[key].lerp(RM.tc.set(T[key]), snap ? 1 : k); else c[key] += (T[key] - c[key]) * (snap ? 1 : k); }
  const M = RM.mats; ["rgnd", "rwalk", "rpark", "rwater", "rservice", "rstreet", "rmajor", "rfoot", "rdeck", "rmark", "rroof", "rwall", "rfroof", "rfwall", "rcrown", "rtrunk"].forEach(n => M[n].color.copy(c[n]));
  M.rmark.emissive.copy(c.rmarkE); ["rservice", "rstreet", "rmajor", "rfoot"].forEach(n => M[n].emissive.copy(c.rroadE)); M.rroof.emissive.copy(c.rroofE); M.rwater.emissive.copy(c.rwaterE); M.rwater.emissiveIntensity = c.rwaterEI;
  M.redge.color.copy(c.redge); M.redge.opacity = c.redgeO; M.rfedge.color.copy(c.rfedge); M.rfedge.opacity = c.rfedgeO;
  RM.fade.color.copy(c.rfade); RM.lampPts.material.opacity = c.lampI; RM.pools.material.opacity = c.poolI;
  if (RM.on) {   // lighting for the real view: a higher, softer sun by day so shadows stay short and light
    GL.sun.intensity *= c.sunMul; GL.hemi.intensity *= c.hemiMul; GL.sun.position.set(c.sunX, c.sunY, c.sunZ); if ("intensity" in GL.sun.shadow) GL.sun.shadow.intensity = S.theme === "morning" ? .55 : .8;
  }
}

/* ----- build ----- */
function buildReal() {
  const D = REAL_MAP, OX = RM.OX, OZ = RM.OZ, g = new THREE.Group(), R = GL.reg;
  rmMaterials(); const M = RM.mats; RM.bounds = D.bounds; RM.axis = rmAxis();
  const [bx0, bz0, bx1, bz1] = D.bounds, mg = 14, glowT = glowTexture();
  // base slab, and a soft ring of ground that fades into the distance
  const slab = new THREE.Mesh(new THREE.BoxGeometry(bx1 - bx0 + 2 * mg, 8, bz1 - bz0 + 2 * mg), M.rgnd); slab.position.set(OX + (bx0 + bx1) / 2, -4, OZ + (bz0 + bz1) / 2); slab.receiveShadow = true; g.add(slab);
  const edge = new THREE.LineSegments(new THREE.EdgesGeometry(slab.geometry), R.slabEdge); edge.position.copy(slab.position); g.add(edge);
  const fadeTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 128; const x = c.getContext("2d"), gr = x.createRadialGradient(64, 64, 20, 64, 64, 64); gr.addColorStop(0, "rgba(255,255,255,.85)"); gr.addColorStop(1, "rgba(255,255,255,0)"); x.fillStyle = gr; x.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(c); })();
  RM.fade = new THREE.MeshBasicMaterial({ map: fadeTex, color: 0x0e0f18, transparent: true, depthWrite: false, fog: false });
  const ring = new THREE.Mesh(new THREE.PlaneGeometry(2600, 2600).rotateX(-Math.PI / 2), RM.fade); ring.position.set(OX, -7.7, OZ); g.add(ring);
  // ground cover and surfaces
  const roadG = new THREE.Group(); RM.roadG = roadG; g.add(roadG);
  const A = D.areas, put = (grp, key, y, mat) => { const m = rmFlat(A[key] || [], y, mat); if (m) grp.add(m); return m; };
  put(g, "park", .1, M.rpark); put(g, "water", .08, M.rwater);
  put(roadG, "walk", .14, M.rwalk); put(roadG, "service", .24, M.rservice); put(roadG, "street", .3, M.rstreet); put(roadG, "major", .4, M.rmajor); put(roadG, "median", .46, M.rpark); RM.footM = put(roadG, "foot", .52, M.rfoot);
  // lane dashes and zebra crossings
  const dq = [], dw = .17; for (let i = 0; i < D.dashes.length; i += 4) { const x0 = D.dashes[i] + OX, z0 = D.dashes[i + 1] + OZ, x1 = D.dashes[i + 2] + OX, z1 = D.dashes[i + 3] + OZ, dx = x1 - x0, dz = z1 - z0, L = Math.hypot(dx, dz) || 1, nx = -dz / L * dw, nz = dx / L * dw; dq.push([[x0 + nx, z0 + nz], [x0 - nx, z0 - nz], [x1 - nx, z1 - nz], [x1 + nx, z1 + nz]]); }
  const zq = []; D.crossings.forEach(([x, z, ang, w]) => { const ca = Math.cos(ang), sa = Math.sin(ang), n = Math.max(2, Math.floor((w - 1) / 1.25)); for (let i = 0; i < n; i++) { const o = (i - (n - 1) / 2) * 1.25, cx = x + OX - sa * o, cz = z + OZ + ca * o; zq.push([[cx - ca * 1.6 - sa * .32, cz - sa * 1.6 + ca * .32], [cx - ca * 1.6 + sa * .32, cz - sa * 1.6 - ca * .32], [cx + ca * 1.6 + sa * .32, cz + sa * 1.6 - ca * .32], [cx + ca * 1.6 - sa * .32, cz + sa * 1.6 + ca * .32]]); } });
  [rmQuads(dq, .6, M.rmark), rmQuads(zq, .6, M.rmark)].forEach(m => m && roadG.add(m));
  // raised walkways (OSM marks them as buildings or bridges, so they are decks, not walls)
  const deckC = rmAcc(), deckS = rmAcc(); A.deck.forEach(r => { try { rmAddExtrude(deckC, deckS, rmPrism(r[0], .8, 4.2)); } catch (e) { } });
  [rmMesh(deckC, M.rdeck), rmMesh(deckS, M.rdeck)].forEach(m => m && g.add(m));
  // buildings: real footprints solid with crisp edges, generated ones calmer
  const Bs = D.buildings; RM.B = Bs.map((b, i) => { const c = rmCentroid(b.p), xs = b.p.map(p => p[0]), zs = b.p.map(p => p[1]); return Object.assign({ i, cx: c[0], cz: c[1], bb: [Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs)], sp: "" }, b); });
  const nearFill = (wp, minA, excl) => { let best = null, bd = 1e9; RM.B.forEach(b => { if (b.real || b.sp || excl.includes(b.i) || b.a < minA || b.a > 1500) return; const d = Math.hypot(b.cx + OX - wp[0], b.cz + OZ - wp[1]); if (d < bd) { bd = d; best = b; } }); return best; };
  const hospB = nearFill(RW(HOSP.x + HOSP.w / 2, HOSP.y + HOSP.d / 2), 380, []); if (hospB) hospB.sp = "hosp";
  const fireB = nearFill(RW(FIRE_B.x + FIRE_B.w / 2, FIRE_B.y + FIRE_B.d / 2), 300, []); if (fireB) fireB.sp = "fire";
  const fstn = nearFill(RW(STATIONS.fire.x, STATIONS.fire.y), 260, []); if (fstn) fstn.sp = "fstn";
  const pstn = nearFill(RW(STATIONS.police.x, STATIONS.police.y), 260, []); if (pstn) pstn.sp = "pstn";
  const sets = { 1: { c: rmAcc(), s: rmAcc(), e: rmAcc() }, 0: { c: rmAcc(), s: rmAcc(), e: rmAcc() } }, rr = rng(11);
  const edgesOf = (acc, geo) => { const e = new THREE.EdgesGeometry(geo, 30).attributes.position.array; for (let i = 0; i < e.length; i++) acc.p.push(e[i]); };
  RM.B.forEach(b => {
    if (b.sp === "hosp" || b.sp === "fire") return;
    const S2 = sets[b.real], tall = b.h > 28 && b.p.length <= 10, base = tall ? b.h * .68 : b.h, geo = rmPrism(b.p, base, .3);
    rmAddExtrude(S2.c, S2.s, geo); edgesOf(S2.e, geo); let top = .3 + base;
    if (tall) { const up = b.p.map(p => [b.cx + (p[0] - b.cx) * .7, b.cz + (p[1] - b.cz) * .7]), g2 = rmPrism(up, b.h - base, top); rmAddExtrude(S2.c, S2.s, g2); edgesOf(S2.e, g2); top += b.h - base; }
    if (b.a > 160 && rr() < .45) { const bw = 2.5 + rr() * 3, bd = 2.5 + rr() * 3, bg = new THREE.BoxGeometry(bw, 1.5, bd); bg.translate(b.cx + OX + (rr() - .5) * 4, top + .75, b.cz + OZ + (rr() - .5) * 4); rmAdd(S2.c, bg); }
  });
  [[1, M.rroof, M.rwall, M.redge], [0, M.rfroof, M.rfwall, M.rfedge]].forEach(([k, roof, wall, edgeM]) => {
    const S2 = sets[k], a = rmMesh(S2.c, roof), b = rmMesh(S2.s, wall); a && g.add(a); b && g.add(b);
    if (S2.e.p.length) { const eg = new THREE.BufferGeometry(); eg.setAttribute("position", new THREE.Float32BufferAttribute(S2.e.p, 3)); g.add(new THREE.LineSegments(eg, edgeM)); }
  });
  // the simulated hospital and the burning building are real generated buildings, drawn in their own colours
  const special = (b, mat, minH) => { const h = Math.max(b.h, minH), geo = rmPrism(b.p, h, .3), m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; g.add(m); g.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30), M.redge)); b.h = h; return m; };
  if (hospB) { special(hospB, R.hosp, 26); const cm = new THREE.MeshBasicMaterial({ color: 0x5cc8ff }); [[9, 1.2, 3], [3, 1.2, 9]].forEach(([w, h, d]) => { const c = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), cm); c.position.set(hospB.cx + OX, hospB.h + .9, hospB.cz + OZ); g.add(c); }); const hl = new THREE.PointLight(0x5cc8ff, 40, 70, 1.6); hl.position.set(hospB.cx + OX, hospB.h + 8, hospB.cz + OZ); g.add(hl); }
  if (fireB) { special(fireB, R.fire, 26); RM.fire = { x: fireB.bb[0] + OX, y: fireB.bb[1] + OZ, w: fireB.bb[2] - fireB.bb[0], d: fireB.bb[3] - fireB.bb[1], h: fireB.h }; if (GL.fireLight) { GL.fireLight.position.set(fireB.cx + OX, fireB.h + 6, fireB.cz + OZ); } }
  RM.anchors = [];
  const anc = (x, y, r, b) => { if (b) RM.anchors.push({ x, y, r, cx: b.cx + OX, cz: b.cz + OZ, i: b.i }); };
  anc(FIRE_B.x + FIRE_B.w / 2, FIRE_B.y + FIRE_B.d / 2, 14, fireB); anc(STATIONS.hospital.x, STATIONS.hospital.y, 8, hospB); anc(STATIONS.fire.x, STATIONS.fire.y, 8, fstn); anc(STATIONS.police.x, STATIONS.police.y, 8, pstn);
  RM.floodPos = rmSnapRoad(RW(130, 262)).p;
  // trees (decorative, planted by rule along streets, plus any mapped in OSM)
  const T = D.trees, tr = rng(13), tn = T.length;
  if (tn) {
    const trunk = new THREE.InstancedMesh(new THREE.CylinderGeometry(.3, .42, 2.6, 5), M.rtrunk, tn), crown = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(2.5, 0), M.rcrown, tn), tmp = new THREE.Object3D(), col = new THREE.Color();
    T.forEach((p, i) => { const s = .75 + tr() * .7; tmp.rotation.set(0, tr() * 6, 0); tmp.scale.setScalar(1); tmp.position.set(p[0] + OX, 1.3, p[1] + OZ); tmp.updateMatrix(); trunk.setMatrixAt(i, tmp.matrix); tmp.scale.set(s, s * 1.15, s); tmp.position.set(p[0] + OX, 2.6 + 2.2 * s, p[1] + OZ); tmp.updateMatrix(); crown.setMatrixAt(i, tmp.matrix); const v = .72 + tr() * .5; crown.setColorAt(i, col.setRGB(v, v * (.92 + tr() * .16), v * .9)); });
    crown.castShadow = true; roadG.add(trunk, crown);
  }
  // street lamps along the main streets, with a soft pool of light at night
  const lamps = []; D.roads.forEach(r => { if (r.t === "foot" || r.t === "service" || r.w < 7) return; let next = 14, side = 1; for (let j = 0; j < r.p.length - 1; j++) { const a = r.p[j], b = r.p[j + 1], dx = b[0] - a[0], dz = b[1] - a[1], L = Math.hypot(dx, dz); if (!L) continue; while (next < L) { const off = r.w / 2 + 1.3; lamps.push([a[0] + dx / L * next - dz / L * off * side + OX, a[1] + dz / L * next + dx / L * off * side + OZ]); side = -side; next += 38; } next -= L; } });
  if (lamps.length) {
    const poles = new THREE.InstancedMesh(new THREE.CylinderGeometry(.2, .28, 8, 5), new THREE.MeshStandardMaterial({ color: 0x3a3a4a }), lamps.length), tmp = new THREE.Object3D();
    RM.pools = new THREE.InstancedMesh(new THREE.PlaneGeometry(34, 34).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: glowT, color: 0xffc98a, transparent: true, opacity: .3, blending: THREE.AdditiveBlending, depthWrite: false }), lamps.length);
    const gp = new Float32Array(lamps.length * 3); lamps.forEach((l, i) => { tmp.position.set(l[0], 4, l[1]); tmp.updateMatrix(); poles.setMatrixAt(i, tmp.matrix); tmp.position.set(l[0], .9, l[1]); tmp.updateMatrix(); RM.pools.setMatrixAt(i, tmp.matrix); gp.set([l[0], 8.2, l[1]], i * 3); });
    const lg = new THREE.BufferGeometry(); lg.setAttribute("position", new THREE.BufferAttribute(gp, 3));
    RM.lampPts = new THREE.Points(lg, new THREE.PointsMaterial({ size: 8, map: glowT, color: 0xffd9a0, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false })); poles.castShadow = true;
    roadG.add(poles, RM.pools, RM.lampPts);
  } else { RM.pools = { material: {} }; RM.lampPts = { material: {} }; }
  // traffic lights at the junction where the demo cross street meets the avenue, and the congestion ribbon along the eastbound lane
  const sp = new Float32Array(12); GL.sigPos.forEach((p, i) => { const w = RW(p[0], p[1]); sp.set([w[0], 9.6, w[1]], i * 3);
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(.3, .3, 9, 6), new THREE.MeshStandardMaterial({ color: 0x3a3a4a })); pole.position.set(w[0], 4.5, w[1]); const hd = new THREE.Mesh(new THREE.BoxGeometry(1.3, 2.6, 1.3), new THREE.MeshStandardMaterial({ color: 0x15151c })); hd.position.set(w[0], 9.6, w[1]); roadG.add(pole, hd); });
  const sg = new THREE.BufferGeometry(); sg.setAttribute("position", new THREE.BufferAttribute(sp, 3)); sg.setAttribute("color", new THREE.BufferAttribute(GL.sigCol, 3));
  RM.sig = new THREE.Points(sg, new THREE.PointsMaterial({ size: 8, map: glowT, vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false })); roadG.add(RM.sig);
  const cq = []; for (let x = 255; x < 485; x += 10) { const a0 = RW(x, 171), a1 = RW(x, 183), b0 = RW(x + 10, 171), b1 = RW(x + 10, 183); cq.push([a0, a1, b1, b0]); }
  RM.cong = rmQuads(cq, .9, new THREE.MeshBasicMaterial({ color: 0xffb84d, transparent: true, opacity: .22, depthWrite: false, side: THREE.DoubleSide })); if (RM.cong) g.add(RM.cong);
  // the lamps' theme state needs the materials to exist
  GL.scene.add(g); RM.g = g; RM.built = true; RM.names = D.names; RM.landmarks = D.landmarks;
  rmTheme(1, true); rmInitCars();
}

/* ----- road graph: ambient traffic and the route of an emergency unit ----- */
function rmGraph() {
  if (RM.graph) return RM.graph; const nodes = new Map(), list = [], adj = [], key = (x, z) => Math.round(x * 4) + "," + Math.round(z * 4);
  const node = (x, z) => { const k = key(x, z); let i = nodes.get(k); if (i == null) { i = list.length; nodes.set(k, i); list.push([x, z]); adj.push([]); } return i; };
  REAL_MAP.roads.forEach((r, ri) => { if (r.t === "foot") return; for (let j = 0; j < r.p.length - 1; j++) { const a = node(r.p[j][0], r.p[j][1]), b = node(r.p[j + 1][0], r.p[j + 1][1]); if (a === b) continue; const L = Math.hypot(r.p[j + 1][0] - r.p[j][0], r.p[j + 1][1] - r.p[j][1]); adj[a].push({ to: b, L, ri }); adj[b].push({ to: a, L, ri }); } });
  return (RM.graph = { list, adj });
}
function rmNearNode(wx, wz) { const G = rmGraph(); let best = 0, bd = 1e9; G.list.forEach((p, i) => { const d = Math.hypot(p[0] + RM.OX - wx, p[1] + RM.OZ - wz); if (d < bd) { bd = d; best = i; } }); return best; }
function rmRoute(from, to) {
  const G = rmGraph(), a = rmNearNode(from[0], from[1]), b = rmNearNode(to[0], to[1]), dist = new Array(G.list.length).fill(1e9), prev = new Array(G.list.length).fill(-1), done = new Array(G.list.length).fill(false);
  dist[a] = 0; for (let n = 0; n < G.list.length; n++) { let u = -1, bd = 1e9; for (let i = 0; i < dist.length; i++) if (!done[i] && dist[i] < bd) { bd = dist[i]; u = i; } if (u < 0 || u === b) break; done[u] = true; G.adj[u].forEach(e => { if (dist[u] + e.L < dist[e.to]) { dist[e.to] = dist[u] + e.L; prev[e.to] = u; } }); }
  const path = []; for (let u = b; u >= 0; u = prev[u]) path.unshift([G.list[u][0] + RM.OX, G.list[u][1] + RM.OZ]);
  return [from, ...path, to];
}
function rmInitCars() {
  const G = rmGraph(), r = rng(17), R = REAL_MAP.roads; RM.cars = [];
  const ok = i => G.adj[i].some(e => { const rd = R[e.ri]; return rd.t === "street" || (rd.t === "major" && !rd.ow); });
  const starts = G.list.map((_, i) => i).filter(ok); if (!starts.length) return;
  for (let k = 0; k < 28; k++) { const a = starts[Math.floor(r() * starts.length)], es = G.adj[a].filter(e => { const rd = R[e.ri]; return rd.t === "street" || (rd.t === "major" && !rd.ow); }); if (!es.length) continue; const e = es[Math.floor(r() * es.length)]; RM.cars.push({ a, b: e.to, d: r() * e.L, v: 6 + r() * 5, len: 6 + r() * 2, col: CARCOL[Math.floor(r() * CARCOL.length)], ri: e.ri }); }
}
function rmCarPose(c, dt) {
  const G = rmGraph(), R = REAL_MAP.roads; let A = G.list[c.a], B = G.list[c.b], L = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1;
  c.d += c.v * dt;
  while (c.d > L) { c.d -= L; const nx = G.adj[c.b].filter(e => e.to !== c.a && (R[e.ri].t === "street" || (R[e.ri].t === "major" && !R[e.ri].ow))); const e = nx.length ? nx[Math.floor(Math.random() * nx.length)] : G.adj[c.b].find(e => e.to === c.a); if (!e) { c.d = 0; break; } c.a = c.b; c.b = e.to; c.ri = e.ri; A = G.list[c.a]; B = G.list[c.b]; L = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1; }
  const ux = (B[0] - A[0]) / L, uz = (B[1] - A[1]) / L, off = 2.3;
  return { fx: A[0] + ux * c.d - uz * off + RM.OX, fz: A[1] + uz * c.d + ux * off + RM.OZ, ux, uz };
}
/* an emergency unit follows the real streets from where it is to where it is going */
function rmMoveUnit(u, dt) {
  if (u.rp !== u.path) { u.rp = u.path; const last = u.path[u.path.length - 1], to = Wp(last[0], last[1]), from = u.rx != null ? [u.rx, u.rz] : Wp(u.x, u.y); u.rroute = rmRoute(from, to); u.rx = from[0]; u.rz = from[1]; u.ru = u.path[u.path.length - 1]; }
  const SP = 34 * dt; let left = SP;
  while (left > 0 && u.rroute.length) { const t = u.rroute[0], dx = t[0] - u.rx, dz = t[1] - u.rz, d = Math.hypot(dx, dz); if (d <= left) { u.rx = t[0]; u.rz = t[1]; u.rroute.shift(); left -= d; } else { u.rx += dx / d * left; u.rz += dz / d * left; u.rang = Math.atan2(dz, dx); left = 0; } }
  let rem = 0, px = u.rx, pz = u.rz; u.rroute.forEach(t => { rem += Math.hypot(t[0] - px, t[1] - pz); px = t[0]; pz = t[1]; }); u.eta = rem / 34;
  if (!u.rroute.length) { const last = u.ru; u.x = last[0]; u.y = last[1]; u.path = []; u.rp = null; u.rx = null; arrive(u); }
}
function unitWorld(u) { if (!RM.on) return [u.x, u.y]; if (u.rx != null && u.state !== "idle") return [u.rx, u.rz]; return Wp(u.x, u.y); }

/* ----- picking ----- */
function rmInPoly(pt, poly) { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const a = poly[i], b = poly[j]; if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0]) c = !c; } return c; }
function rmPick(mx, my) {
  if (!RM.built) return null; const cp = GL.cam.position; let best = null, bd = 1e9;
  RM.B.forEach(b => {
    const top = b.p.map(p => P(p[0] + RM.OX, p[1] + RM.OZ, b.h)), pt = [mx, my]; let hit = rmInPoly(pt, top);
    if (!hit) { const base = b.p.map(p => P(p[0] + RM.OX, p[1] + RM.OZ, .3)); for (let i = 0; i < b.p.length && !hit; i++) { const j = (i + 1) % b.p.length; if (rmInPoly(pt, [base[i], base[j], top[j], top[i]])) hit = true; } }
    if (hit) { const d = Math.hypot(b.cx + RM.OX - cp.x, b.cz + RM.OZ - cp.z); if (d < bd) { bd = d; best = { k: "b", i: b.i }; } }
  });
  if (best) return best;
  const gp = unP(mx, my), q = [gp[0], gp[1]], R = REAL_MAP.roads; let rb = null, rd = 1e9;
  for (const s of rmSegs()) { const rd0 = R[s[4]], dx = s[2] - s[0], dz = s[3] - s[1], L = dx * dx + dz * dz, t = L ? clamp(((q[0] - s[0]) * dx + (q[1] - s[1]) * dz) / L, 0, 1) : 0, d = Math.hypot(q[0] - (s[0] + dx * t), q[1] - (s[1] + dz * t)) - rd0.w / 2 - (rd0.t === "foot" ? .8 : 0); if (d < rd) { rd = d; rb = s[4]; } }
  return rb != null && rd < 1.2 ? { k: "r", i: rb } : null;
}
function rmLabel(sel) {
  if (sel.k === "r") { const r = REAL_MAP.roads[sel.i]; return (r.n || "Unnamed " + RM_ROADCLS[r.c]) + " · " + RM_ROADCLS[r.c]; }
  const b = RM.B[sel.i]; return rmBldName(b) + " · " + b.h.toFixed(0) + " m";
}
const RM_ROADCLS = { tertiary: "main road", secondary: "main road", primary: "main road", residential: "street", unclassified: "street", service: "service road", footway: "footpath", pedestrian: "pedestrian street", corridor: "walkway", path: "path", steps: "steps", living_street: "street", cycleway: "cycle path", track: "track" };
function rmBldName(b) { return b.sp === "hosp" ? "Hospital (simulated)" : b.sp === "fire" ? "Building B-03 (simulated fire)" : b.sp === "fstn" ? "Fire station (simulated)" : b.sp === "pstn" ? "Police station (simulated)" : b.n || (b.real ? "Building" : "Generated building"); }
function rmCard(sel) {
  const row = (a, b) => `<div class="pc-r"><span>${a}</span><b>${b}</b></div>`;
  if (sel.k === "r") {
    const r = REAL_MAP.roads[sel.i];
    return `<div class="pc-h"><div><div class="pc-t">${esc(r.n || "Unnamed " + RM_ROADCLS[r.c])}</div><div class="pc-s">${esc(r.na || "")}</div></div><button class="pc-x" data-act="pcardClose" aria-label="Close">×</button></div>` +
      row("Class", RM_ROADCLS[r.c]) + row("Width", r.w + " m (default for the class)") + row("Direction", r.ow ? "one way" : "two way") + row("Source", `<a href="https://www.openstreetmap.org/way/${+r.id}" target="_blank" rel="noopener noreferrer">OSM way ${+r.id}</a>`);
  }
  const b = RM.B[sel.i], c = [b.cx + RM.OX, b.cz + RM.OZ], near = SENSORS.filter(s => { const w = Wp(s.x, s.y); return Math.hypot(w[0] - c[0], w[1] - c[1]) < 32; }).map(s => s.id);
  const hsrc = { osm: "height tag from OSM", levels: "building:levels x 3.3 m, from OSM", est: "estimated: OSM has no height for it", gen: "generated" }[b.hs];
  return `<div class="pc-h"><div><div class="pc-t">${esc(rmBldName(b))}</div><div class="pc-s">${esc(b.na || "")}</div></div><button class="pc-x" data-act="pcardClose" aria-label="Close">×</button></div>` +
    row("Type", esc(b.am || (b.real ? b.k : "generated filler"))) + row("Height", b.h.toFixed(0) + " m") + `<div class="pc-n">${hsrc}</div>` + row("Footprint", b.a + " m²") +
    (b.real ? row("Source", `<a href="https://www.openstreetmap.org/way/${+b.id}" target="_blank" rel="noopener noreferrer">OSM way ${+b.id}</a>`) : `<div class="pc-n">Not a surveyed building. It fills the street edge so the map reads as a city.${b.sp ? " The simulation uses it as a stand-in for a demo site." : ""}</div>`) +
    (near.length ? row("Sensors", esc(near.join(", "))) : "");
}
function rmClick(mx, my) { const s = rmPick(mx, my); RM.picked = s; const el = $("#pcard"); if (!s) { el.classList.add("hidden"); return; } el.innerHTML = rmCard(s); el.classList.remove("hidden"); }
function rmClosePicked() { RM.picked = null; $("#pcard").classList.add("hidden"); }

/* ----- overlay (2D canvas): names, landmarks, highlight, compass, scale bar ----- */
function rmVisible(p) { const l = (S.collapsed ? 0 : 320) + 100, rr = W - currentRightWidth() - 30; return p[0] > l && p[0] < rr && p[1] > 110 && p[1] < H - 130 && !(p[0] > rr - 90 && p[1] < 190); }
function rmPxPerM() {
  const m = GL.cam.matrixWorld.elements, rx = m[0], rz = m[2], l = Math.hypot(rx, rz) || 1, a = P(CAM.x, CAM.y, 0), b = P(CAM.x + rx / l * 100, CAM.y + rz / l * 100, 0); return Math.hypot(b[0] - a[0], b[1] - a[1]) / 100;
}
function rmPathLabel(text, pts, px, fill, halo, used) {
  const g = ctx; g.font = `500 ${px}px system-ui`; const tw = g.measureText(text).width;
  const sc = pts.map(p => P(p[0] + RM.OX, p[1] + RM.OZ, .8)), cum = [0]; for (let i = 1; i < sc.length; i++) cum.push(cum[i - 1] + Math.hypot(sc[i][0] - sc[i - 1][0], sc[i][1] - sc[i - 1][1]));
  const L = cum[cum.length - 1]; if (L < tw * 1.15) return;
  const at = s => { let i = 1; while (i < cum.length - 1 && cum[i] < s) i++; const t = (s - cum[i - 1]) / ((cum[i] - cum[i - 1]) || 1); return [sc[i - 1][0] + (sc[i][0] - sc[i - 1][0]) * t, sc[i - 1][1] + (sc[i][1] - sc[i - 1][1]) * t]; };
  const mid = L / 2, a = at(mid - tw / 2), b = at(mid + tw / 2), c = at(mid); if (!rmVisible(c)) return;
  if (used.some(u => Math.hypot(u[0] - c[0], u[1] - c[1]) < tw * .6 + u[2])) return; used.push([c[0], c[1], tw * .6]);
  let ang = Math.atan2(b[1] - a[1], b[0] - a[0]); if (ang > Math.PI / 2 || ang < -Math.PI / 2) ang += Math.PI;
  g.save(); g.translate(c[0], c[1]); g.rotate(ang); g.lineWidth = 3.2; g.strokeStyle = halo; g.strokeText(text, 0, 0); g.fillStyle = fill; g.fillText(text, 0, 0); g.restore();
}
function rmUnder(time) {
  const g = ctx, day = S.theme === "morning", z = CAM.z;
  if (S.layers.zones) ZONES.forEach(zn => { const w = Wp(zn.x, zn.y), pts = []; for (let a = 0; a < 24; a++) pts.push(P(w[0] + Math.cos(a / 24 * 6.2832) * 58, w[1] + Math.sin(a / 24 * 6.2832) * 58, .6)); g.save(); g.setLineDash([5, 4]); poly(g, pts, "rgba(108,124,255,.07)", day ? "rgba(70,85,200,.7)" : "rgba(130,145,255,.6)"); g.restore(); const c = P(w[0], w[1], 0); g.fillStyle = day ? "#3a4690" : "#aab4ff"; g.font = "10px system-ui"; g.textAlign = "center"; g.fillText(zn.id, c[0], c[1]); });
  const hs = (sel, strong) => {
    if (!sel) return; g.save(); const col = day ? "70,85,200" : "150,165,255";
    if (sel.k === "b") { const b = RM.B[sel.i], top = b.p.map(p => P(p[0] + RM.OX, p[1] + RM.OZ, b.h)), base = b.p.map(p => P(p[0] + RM.OX, p[1] + RM.OZ, .3)); poly(g, base, `rgba(${col},.18)`, null); g.strokeStyle = `rgba(${col},.55)`; g.lineWidth = 1; b.p.forEach((_, i) => { g.beginPath(); g.moveTo(base[i][0], base[i][1]); g.lineTo(top[i][0], top[i][1]); g.stroke(); }); poly(g, top, `rgba(${col},${strong ? .3 : .2})`, null); g.strokeStyle = `rgba(${col},1)`; g.lineWidth = strong ? 2.4 : 1.8; g.beginPath(); top.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.stroke(); }
    else { const r = REAL_MAP.roads[sel.i], ppm = rmPxPerM(); g.lineCap = g.lineJoin = "round"; g.beginPath(); r.p.forEach((p, i) => { const q = P(p[0] + RM.OX, p[1] + RM.OZ, .8); i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]); }); g.strokeStyle = `rgba(${col},.28)`; g.lineWidth = Math.max(4, r.w * ppm * .8); g.stroke(); g.strokeStyle = `rgba(${col},1)`; g.lineWidth = strong ? 2.4 : 1.6; g.stroke(); }
    g.restore();
  };
  hs(RM.picked, true); if (!RM.picked || RM.hover && (RM.hover.k !== RM.picked.k || RM.hover.i !== RM.picked.i)) hs(RM.hover, false);
  // the feature an alert points at
  if (S.hl) { const al = S.alerts.find(a => a.id === S.hl), f = al && WpF(al.x, al.y); if (f) hs(f, true); }
  if (!S.layers.labels) return;
  const used = [], px = Math.round(clamp(8.5 + z * 1.7, 9, 13)), fill = day ? "#2a3250" : "#d2d8ff", halo = day ? "rgba(255,255,255,.92)" : "rgba(10,11,20,.88)";
  g.save(); g.textAlign = "center"; g.textBaseline = "middle"; g.lineJoin = "round";
  if (!RM.walk.on) RM.names.slice().sort((a, b) => b.len - a.len).forEach(nm => { if (nm.t !== "major" && z < 1.25) return; rmPathLabel(nm.n, nm.p, px, fill, halo, used); });
  g.restore();
  if (z > 1.15) RM.landmarks.forEach(l => { const p = P(l.x + RM.OX, l.z + RM.OZ, (l.h || 12) + 5); if (!rmVisible(p)) return; if (used.some(u => Math.hypot(u[0] - p[0], u[1] - p[1]) < 110)) return; used.push([p[0], p[1], 30]); chip(p[0], p[1], l.n.length > 26 ? l.n.slice(0, 25) + "…" : l.n, day ? "#4455c8" : "#8f9bff"); });
}
function rmOver(time) {
  const g = ctx, day = S.theme === "morning", rw = currentRightWidth(), lw = S.collapsed ? 0 : 320;
  // compass: the needle follows where north is on screen
  const c0 = P(CAM.x, CAM.y, 0), n0 = P(CAM.x, CAM.y - 100, 0); let ang = Math.atan2(n0[1] - c0[1], n0[0] - c0[0]);
  const cx = W - rw - 58, cy = 128; g.save(); g.fillStyle = day ? "rgba(19,19,27,.8)" : "rgba(19,19,27,.72)"; g.beginPath(); g.arc(cx, cy, 22, 0, 6.3); g.fill(); g.strokeStyle = "rgba(255,255,255,.18)"; g.stroke();
  g.translate(cx, cy); g.rotate(ang + Math.PI / 2); g.fillStyle = "#ff5a63"; g.beginPath(); g.moveTo(0, -15); g.lineTo(5, 3); g.lineTo(-5, 3); g.closePath(); g.fill(); g.fillStyle = "#cfd3ee"; g.beginPath(); g.moveTo(0, 15); g.lineTo(5, 3); g.lineTo(-5, 3); g.closePath(); g.fill(); g.restore();
  g.save(); g.translate(cx, cy); g.fillStyle = "#fff"; g.font = "bold 9px system-ui"; g.textAlign = "center"; g.fillText("N", Math.cos(ang) * 29 - 0, Math.sin(ang) * 29 + 3); g.restore();
  // scale bar
  if (RM.walk.on) return;
  const ppm = rmPxPerM(), nice = [10, 20, 50, 100, 200, 500, 1000]; let len = nice[0]; nice.forEach(n => { if (n * ppm <= 150) len = n; });
  const sx = lw + 112, sy = H - 138, pxl = len * ppm; g.save(); g.fillStyle = "rgba(19,19,27,.72)"; roundRect(g, sx - 8, sy - 18, pxl + 52, 26, 8); g.fill(); g.strokeStyle = "#e9e9f0"; g.lineWidth = 1.5; g.beginPath(); g.moveTo(sx, sy - 6); g.lineTo(sx, sy); g.lineTo(sx + pxl, sy); g.lineTo(sx + pxl, sy - 6); g.stroke(); g.fillStyle = "#e9e9f0"; g.font = "10px system-ui"; g.textAlign = "left"; g.fillText(len >= 1000 ? len / 1000 + " km" : len + " m", sx + pxl + 7, sy); g.restore();
}
