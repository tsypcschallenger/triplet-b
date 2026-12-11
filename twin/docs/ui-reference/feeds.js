/* Camera feeds on the real map: each camera thumbnail shows the actual 3D scene from a pole-mounted camera at street level,
   re-rendered a few times a second (one feed per tick) and slowly panning like a patrol camera. */
(function () {
  "use strict";
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  let list = [], idx = 0, acc = 0, cam = null, vp = null, tmp = null;
  window.rmFeedsRefresh = function () { list = [...document.querySelectorAll("canvas[data-at]")]; idx = 0; };

  function roadDir(wx, wz) {
    const segs = rmSegs(); let best = null, bd = 1e9;
    for (const s of segs) { const dx = s[2] - s[0], dz = s[3] - s[1], L = dx * dx + dz * dz, t = L ? clamp(((wx - s[0]) * dx + (wz - s[1]) * dz) / L, 0, 1) : 0, d = Math.hypot(wx - (s[0] + dx * t), wz - (s[1] + dz * t)); if (d < bd) { bd = d; best = [dx, dz]; } }
    const l = best ? Math.hypot(best[0], best[1]) || 1 : 1; return best ? [best[0] / l, best[1] / l] : [1, 0];
  }
  function pose(c, t) {
    const mode = c.dataset.fm || "street", seed = +c.dataset.seed || 1; let tx, tz, th = 1.2, D = 26, H = 7, side = 4.5;
    if (mode === "fire") { const b = fireBox(); tx = b.x + b.w / 2; tz = b.y + b.d / 2; th = b.h * .5; D = 46; H = 8; side = 6; }
    else { const [x, y] = c.dataset.at.split(",").map(Number), w = Wp(x, y); tx = w[0]; tz = w[1]; if (rmBldAt(tx, tz)) { const n = rmNearRoad([tx, tz]); if (n) { tx = n.p[0]; tz = n.p[1]; } } if (mode === "close") { D = 24; H = 6.2; side = 3; } }
    const d = roadDir(tx, tz); let best = null, bs = -1;
    // try several spots along the street and keep the one that sees the most open street towards the target
    const skip = mode === "fire" ? rmBldAt(tx, tz) : null, ray = (px, pz, ang, dist, stop) => { const fx = tx - px, fz = tz - pz, a0 = Math.atan2(fz, fx) + ang, cx = Math.cos(a0), cz = Math.sin(a0); let n = 0; for (let m = 2; m <= dist; m += 2) { const y = H + (1.5 - H) * Math.min(1, m / 40), b = rmBldAt(px + cx * m, pz + cz * m); if (b && b !== skip && b.h > y - .3 && !(stop && m > stop)) break; n = m; } return n; };
    const cands = []; if (mode === "fire") { for (const r of [36, 50, 66]) for (let a = 0; a < 16; a++) cands.push([tx + Math.cos(a / 16 * 6.2832) * r, tz + Math.sin(a / 16 * 6.2832) * r, r / 50]); }
    else for (const sg of [-1, 1]) for (const k of [1, .75, 1.35, 1.8]) for (const sd of [0, side * .5, -side * .5]) cands.push([tx - d[0] * D * sg * k + (-d[1]) * sd, tz - d[1] * D * sg * k + d[0] * sd, k, sg]);
    for (const [px, pz, k, sg] of cands) { if (rmBldAt(px, pz)) continue;
      const dist = Math.hypot(tx - px, tz - pz), stop = 0, c0 = ray(px, pz, 0, 50, stop), cl = ray(px, pz, -.45, 40, 0), cr = ray(px, pz, .45, 40, 0);
      if (c0 < dist - 2) continue;
      const sc = c0 + cl * .6 + cr * .6 - Math.abs(k - 1) * 8 + (sg === 1 ? 1 : 0) - (mode === "fire" ? 0 : 0); if (sc > bs) { bs = sc; best = [px, pz, sg]; } }
    c._dbg = { bs, tx: Math.round(tx), tz: Math.round(tz), d: d.map(v => +v.toFixed(2)) };
    if (!best) best = [tx - d[0] * D, tz - d[1] * D, 1];
    const sway = Math.sin(t * .35 + seed) * .16, ca = Math.cos(sway), sa = Math.sin(sway), lx = tx - best[0], lz = tz - best[1];
    return { p: [best[0], H, best[1]], l: [best[0] + lx * ca - lz * sa, th, best[1] + lx * sa + lz * ca] };
  }
  window.rmFeedPose = pose;
  function render(c, t) {
    const r = GL.r, cvs = r.domElement, pr = r.getPixelRatio(); if (!cam) { cam = new THREE.PerspectiveCamera(66, 2, .5, 1400); vp = new THREE.Vector4(); tmp = document.createElement("canvas"); }
    const p = pose(c, t); cam.aspect = c.width / c.height; cam.position.set(...p.p); cam.lookAt(...p.l); cam.updateProjectionMatrix(); cam.updateMatrixWorld();
    const vw = c.width / pr, vh = c.height / pr, sa = r.shadowMap.autoUpdate; r.getViewport(vp);
    r.shadowMap.autoUpdate = false; r.setScissorTest(true); r.setViewport(0, 0, vw, vh); r.setScissor(0, 0, vw, vh); r.render(GL.scene, cam);
    const g = c.getContext("2d"); g.drawImage(cvs, 0, cvs.height - c.height, c.width, c.height, 0, 0, c.width, c.height);
    r.setScissorTest(false); r.setViewport(vp); r.shadowMap.autoUpdate = sa;
    // CCTV look: cool tint, scan lines, vignette, a little grain
    const W = c.width, H = c.height; g.fillStyle = "rgba(20,34,70,.16)"; g.fillRect(0, 0, W, H);
    g.fillStyle = "rgba(0,0,0,.16)"; for (let y = 0; y < H; y += 3) g.fillRect(0, y, W, 1);
    const vg = g.createRadialGradient(W / 2, H / 2, H * .3, W / 2, H / 2, W * .72); vg.addColorStop(0, "transparent"); vg.addColorStop(1, "rgba(0,0,0,.5)"); g.fillStyle = vg; g.fillRect(0, 0, W, H);
    g.fillStyle = "rgba(255,255,255,.04)"; for (let i = 0; i < 40; i++) g.fillRect(Math.random() * W, Math.random() * H, 1.5, 1);
  }
  window.rmFeedStep = function (dt, time) {
    if (!(RM.on && RM.built && GL.ready) || S.scale === "Building" || !list.length) return;
    const intro = document.getElementById("intro"); if (intro && !intro.classList.contains("gone")) return;
    acc += dt; if (acc < .16) return; acc = 0;
    for (let n = 0; n < list.length; n++) { const c = list[idx++ % list.length]; if (c.isConnected && c.offsetParent) { render(c, time); break; } }
  };
})();
