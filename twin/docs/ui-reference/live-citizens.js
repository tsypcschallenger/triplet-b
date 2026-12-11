/* Live Citizens tab: the Twin's own citizens (GET /live/agents), what they are doing and where, and the loaded city's
   profile (GET /cities/<slug>/profile, plan phase 7): roles, what residents say, a risk estimate and AI-written sample messages,
   each with its source and date. The prototype's citizens, faces and messages are invented sample data; in live mode they are not shown.
   A city with no package (the hand-built two blocks) has no profile, so those cards are not drawn. Runs only in live mode (live.js). Uses globals of index.html and window.LIVE_CORE. */
(function () {
  "use strict";
  const C = window.LIVE_CORE;
  if (!C) return;
  const { L, use, onStart, getAbs } = C;   // the "agents" source is registered by live-views.js

  /* The profile of the loaded city: the Twin's world name is the package's name, so find the package, then fetch its profile once. */
  let profileSlug = null;
  use("cities", "/twin/cities", 5, j => {
    const pkg = ((j || {}).cities || []).find(c => c.name && c.name === (L.status || {}).world && c.slug !== "two-blocks");
    const slug = pkg ? pkg.slug : null;
    if (slug === profileSlug) return;
    profileSlug = slug; L.data.profile = null; L.data.liveMsgs = []; L.down.profile = false; L.dirty = true;
    /* Free play: AI-written messages from the Twin's worker (rate limited, cached, budgeted, with a kill switch). Empty when it is off or fails: then nothing is shown. */
    if (slug) getAbs(`/twin/cities/${encodeURIComponent(slug)}/messages/live`).then(m => { if (profileSlug === slug) { L.data.liveMsgs = (m && m.messages) || []; L.dirty = true; } }).catch(() => {});
    if (slug) getAbs(`/twin/cities/${encodeURIComponent(slug)}/profile`).then(p => { if (profileSlug === slug) { L.data.profile = p; L.dirty = true; } })
      .catch(() => { if (profileSlug === slug) { L.down.profile = true; L.dirty = true; } });
  }, ["citizens"]);

  function profileCards() {
    const p = L.data.profile;
    if (L.down.profile) return [Card("City profile", `<div class="mut">The Twin did not give a profile: nothing to show.</div>`)];
    if (!p) return [];
    const src = (p.source || {}).label || "";
    const when = p.built_at ? `built ${esc(p.built_at)}` : "no comments read";
    const roles = Card("Roles", barChart(p.roles.map(r => r.count), { h: 80 })
      + `<div class="axis">${p.roles.map(r => `<span>${esc(r.role)}</span>`).join("")}</div>`
      + `<div class="mut" style="font-size:10.5px;margin-top:6px">${p.residents.toLocaleString()} residents · ${esc(p.roles_basis)}</div>`);
    const st = p.stances, rk = p.risk;
    const said = st ? Card("What residents say about traffic",
        `<div class="mut" style="font-size:11px;margin-bottom:6px">${esc(src)} · ${when}</div>`
        + `<div class="grid3">${Stat("warn", st.violation_common, "", "Say rules are often broken")}${Stat("check", st.violation_rare, "", "Say rules are followed")}${Stat("users", st.neutral + st.unclear, "", "Neutral or unclear")}</div>`
        + `<div class="mut" style="font-size:10.5px;margin-top:6px">${(p.source || {}).comments_read} comments read, ${(p.source || {}).about_traffic} about traffic, from ${(p.source || {}).videos} videos. Only counts are kept: no comment text and no names.</div>`)
      : Card("What residents say about traffic", `<div class="mut">${esc(src)}.</div>`);
    const risk = Card("Risk estimate from the profile", `<div class="grid3">${Stat("car", (rk.risks.car_crash_risk * 100).toFixed(1) + "%", "", "Cars breaking signals")}${Stat("user", (rk.risks.ped_hit_risk * 100).toFixed(1) + "%", "", "Not yielding or ignoring signals")}</div>`
      + `<div class="mut" style="font-size:10.5px;margin-top:6px">Estimate (assumed ranges ${rk.ranges.car_crash_risk.join("–")} and ${rk.ranges.ped_hit_risk.join("–")}). ${rk.nudge_applied ? `Set from ${rk.stance_comments} comments that take a side, using the lower end of a 95% interval.` : "Too few comments take a side, so the lowest value is used."} Shown only: the simulation does not use it yet.</div>`);
    const msgs = (p.messages || []).length ? Card("Sample messages", `<div class="mut" style="font-size:10.5px;margin-bottom:6px">AI-generated examples, not real posts.</div>`
      + p.messages.map(m => `<div class="unit" style="grid-template-columns:18px 1fr"><span>${ic("ai", 14)}</span><div style="font-size:12px">${esc(m.text)}</div></div>`).join("")) : "";
    const live = (L.data.liveMsgs || []).length ? Card("Live messages", `<div class="mut" style="font-size:10.5px;margin-bottom:6px">AI-generated just now from the profile's counts, not real posts.</div>`
      + L.data.liveMsgs.map(m => `<div class="unit" style="grid-template-columns:18px 1fr"><span>${ic("ai", 14)}</span><div style="font-size:12px">${esc(m.text)}</div></div>`).join("")) : "";
    return [roles, said, risk, msgs, live].filter(Boolean);
  }

  const count = (xs, f) => xs.reduce((m, x) => { const k = f(x) || "unknown"; m[k] = (m[k] || 0) + 1; return m; }, {});
  const bars = m => { const ks = Object.keys(m).sort((a, b) => m[b] - m[a]).slice(0, 7);
    return barChart(ks.map(k => m[k]), { h: 80 }) + `<div class="axis">${ks.map(k => `<span>${esc(k.replace(/_/g, " "))}</span>`).join("")}</div>`; };

  function viewCitizens() {
    const a = (L.data.agents || {}).agents;
    if (!a) {
      const msg = L.down.agents ? "The Twin is not answering: nothing to show." : "Waiting for the Twin.";
      return { left: Card("Citizens", `<div class="mut">${msg}</div>`), right: "", bottom: "", low: false };
    }
    const home = a.filter(x => x.at && x.at.category === "home").length;
    const left = [
      `<div class="grid3">${Stat("users", a.length, "", "Citizens on the map")}${Stat("car", a.filter(x => x.kind === "car").length, "", "Driving")}${Stat("pin", home, "", "At home")}</div>`,
      Card("What they are doing", bars(count(a, x => x.status))),
      Card("Where they are", bars(count(a, x => x.at && x.at.category))),
      `<div class="mut" style="font-size:11px;padding:0 4px">Each citizen on the map stands for many residents.</div>`,
      ...profileCards(),
    ];
    const list = a.slice(0, 60).map(x => `<div class="unit" style="grid-template-columns:18px 1fr"><span>${ic(x.kind === "car" ? "car" : "user", 14)}</span><div><div class="mono" style="font-size:11.5px">${esc(x.id)} <span class="mut">· ${esc(x.status || "")}</span></div><div class="mut" style="font-size:10.5px">${esc((x.at || {}).name || "on the way")}${x.destination ? " → " + esc(x.destination.name) : ""}</div></div></div>`).join("");
    const right = Card("Citizens", `<div style="max-height:62vh;overflow:auto">${list}</div>`, { right: `<span class="mut" style="font-weight:400;font-size:11px">${a.length} · from the Twin</span>` });
    return { left: left.join(""), right, bottom: "", low: false };
  }

  onStart(() => {
    window.viewCitizens = viewCitizens;
    window.czDraw = function () {};   // the sample citizens and their speech bubbles are not drawn in live mode
  });
})();
