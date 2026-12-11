/* Second phase of the build screen: the citizens.
   The comments shown are real public YouTube comments (text and like count only, no author), read once through the
   official API and kept in data/youtube.js. The profile numbers are the real result of labelling them. The citizens
   themselves are synthetic: a role and seven traits each, no real person.
   Used by globe.js:  const sim = ProfileSim.create({...});  sim.step(nowMs) is called every frame. */
(function () {
  "use strict";
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t, ease = t => t * t * (3 - 2 * t);
  const esc = s => String(s).replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const k = x => Math.round(x).toLocaleString("en-US");

  const Y = window.YT || null;
  // the roles of the Twin's agents (engine/decision/schema.py) and the mix used here: an assumption, not a measurement
  const ROLES = [{ n: "Worker", col: "#6c7cff", w: 36 }, { n: "Student", col: "#4ade80", w: 16 }, { n: "Retiree", col: "#5eead4", w: 16 }, { n: "Parent", col: "#ff7a90", w: 16 }, { n: "Freelancer", col: "#ffb84d", w: 16 }];
  const STANCE = { often: ["people break the rules", "negative"], follow: ["people follow the rules", "positive"], neutral: ["neutral", "neutral"] };
  const STAGES = [
    { t: "Pick the videos", w: .8, lines: ["trending in Tunisia: music, games and trailers, none about driving", "search traffic and accident videos, region Tunisia", "keep {videos} Tunisian videos, leave one out (its comments are about Egypt)"] },
    { t: "Read the comments", w: 8, lines: ["read the top comments of each video through the YouTube API", "text and like count only, no author is read", "{read} comments from {videos} videos"] },
    { t: "Keep what is about traffic", w: .9, lines: ["the model checks each comment: driving, road safety or crossing?", "keep {about} of {read}"] },
    { t: "Read what they say", w: 1, lines: ["{often} say people break the rules, {follow} say they follow them, {neutral} are neutral", "writing: Arabic letters {ar}%, Latin letters {lat}%"] },
    { t: "Set the risk values", w: 1, lines: ["only {side} comments take a side, the minimum is 30", "too few to move the values: the cautious default applies", "red-light runners 1%, non-yielding drivers and signal-ignoring walkers 2%"] },
    { t: "Create the citizens", w: 1, lines: ["{profiles} citizens, each with a role: worker, student, retiree, parent or freelancer", "seven traits each, from 0 to 1", "a home and a duty place on the map"] },
    { t: "Check and anonymise", w: .6, lines: ["no author, handle or link is kept; comment text stays in memory", "ready: {profiles} citizens"] },
  ];
  function rngf(seed) { let s = seed >>> 0 || 1; return () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296; }

  function create(o) {
    const { c, live, say, els, onDone, isSkip, baseDraw, ctx: g, size } = o, r = rngf(live ? 7 : 11);
    const nCit = (window.CZ && CZ.list && CZ.list.length) || 100, DUR = 17000, sm = Y ? Y.stances : { often: 0, follow: 0, neutral: 0 };
    const T = { read: Y ? Y.read : 0, about: Y ? Y.about : 0, often: sm.often, follow: sm.follow, neutral: sm.neutral, side: sm.often + sm.follow, videos: Y ? Y.videos.length : 0, profiles: nCit,
                ar: Y ? Math.round(Y.script.AR / (Y.script.AR + Y.script.LAT) * 100) : 0, residents: Y ? Y.population.residents : 0 };
    T.lat = 100 - T.ar;
    const total = STAGES.reduce((a, s) => a + s.w, 0); let acc = 0; STAGES.forEach(s => { s.a = acc / total; acc += s.w; s.b = acc / total; });
    const st = { p: 0, t0: null, last: null, stage: -1, line: 0, done: false, hold: 0, dash: null, dashAt: 0 };
    const feed = { el: null, cur: null, t0: 0, last: null, gap: 0 };

    function setStage(i, state, extra) { const el = els.bst.children[i + 1]; if (!el) return; el.className = "b-st " + state; if (extra) el.querySelector("small").textContent = extra; }
    const nDone = els.bst.children.length;
    els.bst.innerHTML = `<div class="b-st done"><span class="ic"></span><span class="tx">City built<small>${nDone} steps done</small></span></div>` + STAGES.map(s => `<div class="b-st"><span class="ic"></span><span class="tx">${esc(s.t)}<small>waiting</small></span></div>`).join("");
    els.title.textContent = "Citizens"; els.sub.innerHTML = `Phase 2 of 2 · <span style="color:var(--amb)">real YouTube comments, synthetic citizens</span>`; els.chip.textContent = "Creating the citizens";
    els.cntLabels[0].textContent = "Comments read"; els.cntLabels[1].textContent = "About traffic"; els.cntLabels[2].textContent = "Take a side"; els.cntLabels[3].textContent = "Citizens";
    els.tr.textContent = "YOUTUBE COMMENTS · NO AUTHORS"; els.foot.textContent = "Comments: public videos on YouTube, read through the official API, no author names. The citizens are synthetic: a role and seven traits each, no real person.";
    say("— phase 2: citizens —", "hd");
    if (!Y) say("comments file not found (data/youtube.js): no numbers to show", "wr");

    /* ----- one post at a time ----- */
    function showPost(now) {
      if (!Y) return;
      if (!feed.el) { feed.el = document.createElement("div"); feed.el.className = "rd"; els.view.appendChild(feed.el); }
      const pool = Y.sample.filter(x => x !== feed.last), q = pool[Math.floor(r() * pool.length)]; feed.last = q; feed.cur = q; feed.t0 = now;
      const v = Y.videos[q.v], rtl = q.lang === "AR", ttl = v.title.length > 46 ? v.title.slice(0, 45) + "…" : v.title;
      feed.el.className = "rd"; feed.el.innerHTML = `<div class="rd-h"><b>YouTube</b><span dir="auto">· ${esc(ttl)}</span><em>public comment</em></div><div class="rd-b" dir="${rtl ? "rtl" : "ltr"}"><div class="rd-x" style="font-size:14px;line-height:1.5">${esc(q.text)}</div></div><div class="rd-f"><span>${q.likes} like${q.likes === 1 ? "" : "s"}</span><span>${rtl ? "Arabic letters" : "Latin letters"}</span><span class="rd-tags"></span></div>`;
      void feed.el.offsetWidth; feed.el.classList.add("in"); say(`read a comment on "${ttl.length > 26 ? ttl.slice(0, 25) + "…" : ttl}"`);
    }
    function tickFeed(now) {
      if (!feed.cur) return; const age = (now - feed.t0) / 1000, q = feed.cur, tags = feed.el.querySelector(".rd-tags");
      if (age > .9 && !tags.dataset.d) { tags.dataset.d = 1; const s = STANCE[q.stance]; tags.innerHTML = `<i class="${s[1]}">${esc(s[0])}</i>`; }
      if (age > 2.6) { feed.el.classList.remove("in"); feed.el.classList.add("out"); feed.cur = null; feed.gap = now; }
    }

    /* ----- the profile numbers, shown once collection is done ----- */
    function showDash() {
      if (feed.el) feed.el.remove(); const box = document.createElement("div"); box.className = "b-dash"; els.view.appendChild(box); st.dash = box;
      const bar = (parts) => `<div class="dbar">${parts.map(p => `<s style="width:${p[1]}%;background:${p[2]}" title="${esc(p[0])} ${p[1]}%"></s>`).join("")}</div><div class="dleg">${parts.map(p => `<span><i style="background:${p[2]}"></i>${esc(p[0])} ${p[1]}%</span>`).join("")}</div>`;
      const tot = ROLES.reduce((a, b) => a + b.w, 0), pct = v => T.about ? Math.round(v / T.about * 100) : 0;
      box.innerHTML = `<div class="dh"><b id="dProf">0</b><span>citizens (synthetic)</span></div>
        <div class="dgrid">
          <div><small>Comments read</small><b data-n="${T.read}">0</b><em>${T.videos} Tunisian videos</em></div>
          <div><small>About traffic</small><b data-n="${T.about}">0</b><em>kept, of ${T.read}</em></div>
          <div><small>Take a side</small><b data-n="${T.side}">0</b><em>of those ${T.about}</em></div>
          <div><small>Needed</small><b data-n="30">0</b><em>to move the risk values</em></div>
          <div><small>Residents here</small><b data-n="${T.residents}">0</b><em>GHS-POP ${Y ? Y.population.year : ""}</em></div>
          <div><small>Roles</small><b data-n="${ROLES.length}">0</b><em>citizen types</em></div>
        </div>
        <div class="dsec"><h4>What the traffic comments say</h4>${bar([["People break the rules", pct(T.often), "#ffb84d"], ["People follow them", pct(T.follow), "#4ade80"], ["Neutral", pct(T.neutral), "#8087b4"]])}</div>
        <div class="dsec"><h4>Writing system</h4>${bar([["Arabic letters", T.ar, "#6c7cff"], ["Latin letters", T.lat, "#4ade80"]])}</div>
        <div class="dsec"><h4>Citizens by role (assumed mix)</h4><div class="dgroups">${ROLES.map(gr => `<div><span><i style="background:${gr.col}"></i>${esc(gr.n)}</span><u><s data-w="${gr.w / 36 * 100}" style="background:${gr.col}"></s></u><em>${Math.round(gr.w / tot * 100)}%</em></div>`).join("")}</div></div>
        <div class="dsec"><h4>Risk values used</h4><div class="dtopics"><i>Red-light runners <em>${Y ? Math.round(Y.risk.car_crash_risk * 100) : 1}%</em></i><i>Do not yield, ignore signals <em>${Y ? Math.round(Y.risk.ped_hit_risk * 100) : 2}%</em></i></div><div style="font-size:11px;color:var(--mut);margin-top:6px;line-height:1.45">Only ${T.side} comments take a side, under the minimum of 30, so the low default is kept.</div></div>`;
      requestAnimationFrame(() => { box.classList.add("on"); box.querySelectorAll(".dbar s").forEach((s, i) => { s.style.transform = "scaleX(0)"; requestAnimationFrame(() => { s.style.transform = ""; }); }); });
      st.dashAt = performance.now();
    }
    function updateDash(now) {
      const box = st.dash; if (!box) return; const t = clamp((now - st.dashAt) / 1400, 0, 1);
      box.querySelectorAll("[data-n]").forEach(b => { const v = +b.dataset.n * ease(t), d = +b.dataset.d || 0; b.textContent = (d ? v.toFixed(d) : k(v)) + (b.dataset.s || ""); });
      const pp = clamp((st.p - STAGES[5].a) / (STAGES[6].b - STAGES[5].a), 0, 1); box.querySelector("#dProf").textContent = k(T.profiles * ease(pp));
      const gp = clamp((st.p - STAGES[5].a) / (STAGES[5].b - STAGES[5].a), 0, 1); box.querySelectorAll(".dgroups s").forEach(s => { s.style.width = (+s.dataset.w * ease(gp)) + "%"; });
    }
    function lineVars(s) { return s.replace("{videos}", T.videos).replace("{read}", k(T.read)).replace("{about}", k(T.about)).replace("{often}", T.often).replace("{follow}", T.follow).replace("{neutral}", T.neutral).replace("{side}", T.side).replace("{ar}", T.ar).replace("{lat}", T.lat).replace(/\{profiles\}/g, k(T.profiles)); }

    function step(now) {
      if (st.t0 == null) { st.t0 = now; st.last = now; }
      const dt = Math.min(.05, (now - st.last) / 1000); st.last = now;
      if (!st.done) st.p = clamp(st.p + dt * 1000 / DUR * (isSkip() ? 5 : (window.PROFILE_SPEED || 1)), 0, 1);
      const p = st.p, i = STAGES.findIndex(s => p < s.b), si = i < 0 ? STAGES.length - 1 : i;
      if (si !== st.stage) { for (let q = Math.max(0, st.stage); q < si; q++) setStage(q, "done", "done"); st.stage = si; st.line = 0; say("▸ " + STAGES[si].t, "hd"); setStage(si, "run", "working…"); if (si === 2 && !st.dash) showDash(); }
      const S0 = STAGES[si], loc = clamp((p - S0.a) / (S0.b - S0.a), 0, 1), want = Math.min(S0.lines.length, Math.ceil(loc * S0.lines.length + .0001)); while (st.line < want) say(lineVars(S0.lines[st.line++])); setStage(si, "run", Math.round(loc * 100) + "%");
      if (p < STAGES[2].a && p > STAGES[1].a && !feed.cur && (!feed.gap || now - feed.gap > 500)) showPost(now); tickFeed(now);
      // numbers under the view
      const ph = i => ease(clamp((p - STAGES[i].a) / (STAGES[i].b - STAGES[i].a), 0, 1)), cnt = els.cnt;
      cnt[0].textContent = k(T.read * ph(1)); cnt[1].textContent = k(T.about * ph(2)); cnt[2].textContent = k(T.side * ph(3)); cnt[3].textContent = k(T.profiles * ph(5));
      els.ring.style.strokeDashoffset = els.CIRC * (1 - p); els.pct.textContent = Math.round(p * 100); els.eta.textContent = st.done ? "ready" : `about ${Math.ceil((1 - p) * DUR / 1000)} s left`;
      baseDraw(); const w = size().w, h = size().h; g.fillStyle = "rgba(7,8,18,.55)"; g.fillRect(0, 0, w, h);
      updateDash(performance.now());
      if (p >= 1 && !st.done) { st.done = true; for (let q = 0; q < STAGES.length; q++) setStage(q, "done", "done"); say(`citizens ready · ${k(T.profiles)} with roles and traits`, "ok"); }
      if (st.done) { st.hold += dt; if (st.hold > (isSkip() ? .4 : 3) && !st.fin) { st.fin = true; onDone(); } }
    }
    return { step };
  }
  window.ProfileSim = { create };
})();
