/* Live Citizens tab: the Twin's own citizens (GET /live/agents), what they are doing and where.
   The prototype's citizens, faces and messages are invented sample data; in live mode they are not shown.
   Roles and citizen messages wait for plan phase 7 (profiles per city, a message pool): until then they show nothing,
   as the plan asks. Runs only in live mode (live.js). Uses globals of index.html and window.LIVE_CORE. */
(function () {
  "use strict";
  const C = window.LIVE_CORE;
  if (!C) return;
  const { L, onStart } = C;   // the "agents" source is registered by live-views.js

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
      `<div class="mut" style="font-size:11px;padding:0 4px">Each citizen on the map stands for many residents. Roles and messages come with the city profiles (plan phase 7).</div>`,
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
