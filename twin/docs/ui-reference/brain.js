/* Brain tab: what the City Brain decided and why (simulated). Uses globals of index.html. */
(function () {
  "use strict";
  const hash = s => { let h = 7; for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return h; };
  function decide(a) {
    const conf = 70 + hash(a.id) % 27;
    if (a.sev === "critical") return { act: "Escalate to the operator and prepare a dispatch", why: "Guardian trusted the source, severity is critical", conf, st: "Waiting for the operator", col: "#ff5a63" };
    if (a.sev === "warning") return { act: "Keep watching and re-check in 5 minutes", why: "Several sensors agree, impact is still limited", conf, st: "Monitoring", col: "#ffb84d" };
    return { act: "Close the incident, conditions are back to normal", why: "Readings stayed in range for 10 minutes", conf, st: "Closed", col: "#4ade80" };
  }
  const CALLS = { accident: ["dispatch_unit", "an ambulance from the hospital station"], fire: ["dispatch_unit", "a fire truck from the fire station"], flood: ["set_pump_state", "pump on at the blocked drain"], traffic: ["set_barrier_state", "close the eastbound lane"] };
  // the call the Brain would send for this alert, with the Guardian verdict it must cite
  function callLines(a, d) {
    const c = CALLS[a.kind];
    if (!c || d.st !== "Waiting for the operator") return `<div class="br-w">${a.kind === "guardian" ? "Waits for the Guardian before acting" : "No action sent"}</div>`;
    return `<div class="br-w"><b>${c[0]}</b> · ${c[1]}</div><div class="br-w">trust_ref verdict-${String(40 + hash(a.id + "t") % 900).padStart(6, "0")} · prepared, not sent until the operator confirms</div>`;
  }
  window.viewBrain = function () {
    const list = S.alerts.slice().sort((a, b) => b.at - a.at).slice(0, 12), open = S.incidents.length;
    const stage = (n, ms, col) => `<div class="br-st"><i style="background:${col}"></i><span>${n}</span><b>${ms} ms</b></div>`;
    const left = [
      `<div class="grid2">${Stat("net", list.length, "", "Recent decisions")}${Stat("warn", open, "", "Waiting for the operator")}</div>`,
      Card("Results of the Brain's calls (sample)", (k => [["Carried out", k.calls - k.replayed - k.rejected, "#4ade80"], ["Repeated, ran once", k.replayed, "#6c7cff"], ["Refused", k.rejected, "#ff5a63"]].map(([n, v, c]) => `<div class="cz-bar" style="grid-template-columns:118px 1fr 30px"><span>${n}</span><u><s style="width:${v / k.calls * 100}%;background:${c}"></s></u><em>${v}</em></div>`).join("") + `<div class="mut" style="font-size:11px;margin-top:8px;line-height:1.5">Reasons for refusal: unknown_incident 1, no_unit_available 1, wrong_station_for_unit_type 0, station_quarantined 0.</div>`)(S.link)),
      Card("Decisions by status", barChart(["Waiting for the operator", "Monitoring", "Closed"].map(k => list.filter(a => decide(a).st === k).length), { h: 80 }) + `<div class="axis"><span>Waiting</span><span>Monitoring</span><span>Closed</span></div>`),
    ];
    const right = Card("Recent decisions", `<div class="br-list">${list.map(a => { const d = decide(a); return `<div class="br-d"><div class="br-h"><b>${esc(a.title)}</b><span style="color:${d.col}">${d.st}</span></div><div class="br-a">${d.act}</div><div class="br-w">${d.why}</div>${callLines(a, d)}<div class="br-f"><span>${a.loc}</span><span>${pad(a.at.getHours())}:${pad(a.at.getMinutes())}</span></div></div>`; }).join("")}</div>`);
    const extra = Card("Calls the Twin received, latest", `<table class="tbl"><thead><tr><th>Action</th><th>Target</th><th>Result</th></tr></thead><tbody>${S.units.filter(u => u.state !== "idle").map(u => `<tr><td class="mono">${u.state === "returning" ? "recall_unit" : "dispatch_unit"}</td><td>${u.id}<div class="mut mono" style="font-size:10.5px">${u.inc || ""}</div></td><td>${u.state === "en_route" ? "dispatched, ETA " + Math.ceil(u.eta) + " s" : u.state === "on_scene" ? "on scene" : "returning"}</td></tr>`).join("") || `<tr><td colspan="3" class="mut">No unit is out.</td></tr>`}</tbody></table>`) +
      Card("What the Brain may call", `${["dispatch_unit", "recall_unit", "broadcast_alert", "set_pump_state", "set_barrier_state"].map(n => `<div class="row between" style="padding:5px 0"><span class="mono" style="font-size:11.5px">${n}</span>${Pill("allowed", "g")}</div>`).join("")}${["set_valve_state", "set_grid_state", "set_signal"].map(n => `<div class="row between" style="padding:5px 0"><span class="mono" style="font-size:11.5px">${n}</span>${Pill("not supported", "a")}</div>`).join("")}<div class="mut" style="font-size:11px;margin-top:8px;line-height:1.5">Every call must name a Guardian verdict (trust_ref) and be signed. A call older than 30 s is refused. A repeated call (same nonce) runs once. A quarantined station refuses a dispatch.</div>`);
    return { left: left.join(""), right: right + extra, bottom: Timeline() };
  };
})();
