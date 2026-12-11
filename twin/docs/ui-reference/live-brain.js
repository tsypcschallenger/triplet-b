/* Live Brain tab: what the City Brain (CIVIS) decided and why, from the running triplet (ui-widget-sources.md, Brain).
   Sources: the Brain's own status (GET /phase2/status through this page's server, which adds its key), the Twin's
   archive of the Brain's decision events (GET /brain/decisions), the calls the Twin received (its timeline, in the
   action log), and what the Brain may call (GET /actuators).
   "Waiting for the operator" is not shown: this Brain has no operator approval mode (plan 5.5).
   Runs only in live mode (live.js). Uses globals of index.html and window.LIVE_CORE. */
(function () {
  "use strict";
  const C = window.LIVE_CORE;
  if (!C) return;
  const { L, use, onStart } = C;

  use("brain", "/brain/phase2/status", 1, null, ["brain"]);
  use("decisions", "/twin/brain/decisions?limit=60", 2, null, ["brain"]);
  use("actuators", "/twin/actuators", 15, null, ["brain"]);

  const silent = layer => `<div class="mut" style="font-size:11.5px;padding:6px 0">The ${layer} is not answering: nothing to show.</div>`;
  const STATUS_TEXT = { candidate_only: "chosen", deferred: "held back", blocked: "blocked" };
  const time = iso => iso ? new Date(iso).toLocaleTimeString("en-GB") : "";
  const ACTIONS = new Set(["dispatch_unit", "recall_unit", "set_pump_state", "set_barrier_state", "broadcast_alert"]);

  function statusCard() {
    const b = L.data.brain;
    if (!b) return Card("City Brain", L.down.brain ? silent("City Brain") : `<div class="mut">Waiting for the City Brain.</div>`);
    const row = (k, v, ok) => `<div class="kv2">${k}<b class="${ok === undefined ? "" : ok ? "grn" : "red"}">${esc(v)}</b></div>`;
    return Card("City Brain", row("Run", b.run_id || "none") + row("Twin", b.twin, b.twin === "reachable") + row("Guardian", b.guardian, b.guardian === "reachable")
      + row("Executes its own calls", b.actuation_enabled ? "yes" : "no", !!b.actuation_enabled)
      + (b.blockers && b.blockers.length ? `<div class="mut" style="font-size:11px;margin-top:6px;line-height:1.5">The Brain reports ${b.blockers.map(esc).join(", ")}. Its chosen responses reach the Guardian's audit through the integration relay (twin/tools/integration/civis_relay.py).</div>` : ""));
  }
  function responses() {
    return ((L.data.brain || {}).incidents || []).flatMap(d => (d.responses || []).map(r => ({ ...r, incident: d.incident_id })));
  }
  function byStatusCard() {
    const rs = responses();
    if (!rs.length) return Card("Responses by status", `<div class="mut" style="font-size:11.5px">No open incident in the Brain's current run.</div>`);
    const keys = [...new Set(rs.map(r => r.status))];
    return Card("Responses by status", barChart(keys.map(k => rs.filter(r => r.status === k).length), { h: 80 })
      + `<div class="axis">${keys.map(k => `<span>${esc(STATUS_TEXT[k] || k)}</span>`).join("")}</div>`);
  }
  function resultsCard() {
    const calls = S.logs.filter(l => l.who === "City Brain" && ACTIONS.has(l.act));
    const ok = calls.filter(l => l.ok).length;
    return Card("Results of the Brain's calls", `<div class="grid2">${Stat("check", ok, "", "Carried out")}${Stat("warn", calls.length - ok, "", "Refused")}</div><div class="mut" style="font-size:11px;margin-top:6px">As the Twin received them, since this page opened.</div>`);
  }
  function decisionsCard() {
    const ds = ((L.data.decisions || {}).decisions || []).filter(d => d.kind === "response_plan_updated").slice(-12).reverse();
    if (!ds.length) return Card("Recent decisions", L.down.decisions ? silent("Twin") : `<div class="mut" style="font-size:11.5px">No decision recorded yet.</div>`);
    return Card("Recent decisions", `<div class="br-list">${ds.map(d => { const x = d.data || {};
      const alts = (x.alternatives || []).map(a => `<div class="br-w"><b>${esc(a.action)}</b> ${esc((a.params || {}).unit_type || (a.params || {}).state || "")} · <span class="${a.status === "candidate_only" ? "grn" : "mut"}">${esc(STATUS_TEXT[a.status] || a.status)}</span>${(a.reason_codes || []).length ? ` <span class="mut">(${a.reason_codes.map(esc).join(", ")})</span>` : ""}</div>`).join("");
      return `<div class="br-d"><div class="br-h"><b>${esc((x.objectives || []).join(", ") || "assessment")}</b><span class="mut">${time(d.ts)}</span></div><div class="br-a mut">${esc((x.findings || []).join(", "))}${x.lifecycle ? " · " + esc(x.lifecycle) : ""}</div>${alts}</div>`; }).join("")}</div>`,
      { right: `<span class="mut" style="font-weight:400;font-size:11px">from the Twin's archive</span>` });
  }
  function callsCard() {
    const calls = S.logs.filter(l => l.who === "City Brain" && ACTIONS.has(l.act)).slice(0, 8);
    return Card("Calls the Twin received, latest", calls.length ? `<table class="tbl"><thead><tr><th>Action</th><th>Result</th><th>Time</th></tr></thead><tbody>${calls.map(l => `<tr><td class="mono">${esc(l.act)}</td><td class="${l.ok ? "grn" : "red"}">${l.ok ? "carried out" : "refused"}</td><td class="mut">${l.t.toLocaleTimeString("en-GB")}</td></tr><tr><td colspan="3" class="mut" style="font-size:10.5px">${esc(l.txt)}</td></tr>`).join("")}</tbody></table>`
      : `<div class="mut" style="font-size:11.5px">No call since this page opened.</div>`);
  }
  function mayCallCard() {
    const acts = (L.data.actuators || {}).actuators;
    if (!acts) return Card("What the Brain may call", L.down.actuators ? silent("Twin") : `<div class="mut">Waiting for the Twin.</div>`);
    return Card("What the Brain may call", acts.map(a => `<div style="padding:5px 0"><span class="mono" style="font-size:11.5px">${esc(a.action)}</span><div class="mut" style="font-size:10.5px">${esc((a.description || "").split(". ")[0])}</div></div>`).join(""));
  }
  function viewBrain() {
    const inc = ((L.data.brain || {}).incidents || []).length, chosen = responses().filter(r => r.status === "candidate_only").length;
    const left = [`<div class="grid2">${Stat("warn", L.data.brain ? inc : "n/a", "", "Incidents the Brain tracks")}${Stat("net", L.data.brain ? chosen : "n/a", "", "Responses chosen")}</div>`,
      statusCard(), resultsCard(), byStatusCard()];
    return { left: left.join(""), right: decisionsCard() + callsCard() + mayCallCard(), bottom: Timeline() };
  }

  onStart(() => { window.viewBrain = viewBrain; });
})();
