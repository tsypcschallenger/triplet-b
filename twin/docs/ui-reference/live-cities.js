/* Live cities: the globe and its scenario picker, wired to the Twin (plan phase 6, ui-widget-sources.md "Cities and
   scenarios").
   - A city is "live" only when the Twin has its city package (GET /cities, matched by coordinates); the demo grid is
     the Twin's two-block city. Every other city stays "no model yet".
   - The scenario picker shows the Twin's pinned seeds (GET /scenarios) instead of the prototype's.
   - Opening a city loads it into the running Twin (POST /cities/{slug}/load), then starts the picked scenario with
     its seed (POST /scenarios/{id}/run). The build screen itself stays a replay of the builder's steps, and says so.
   Runs only in live mode (live.js). Uses window.Globe (globe.js) and window.LIVE_CORE. */
(function () {
  "use strict";
  const C = window.LIVE_CORE;
  if (!C || !window.Globe) return;
  const { L, getAbs, postAbs, onStart } = C;
  const NEAR_DEG = 0.05;

  function packageFor(city, packages) {
    if (city.kind === "demo") return packages.find(p => p.slug === "two-blocks");
    return packages.find(p => p.geo && Math.abs(p.geo.lat - city.lat) < NEAR_DEG && Math.abs(p.geo.lon - city.lon) < NEAR_DEG);
  }

  async function syncCities() {
    try {
      const [cities, scen] = await Promise.all([getAbs("/twin/cities"), getAbs("/twin/scenarios")]);
      const packages = cities.cities || [];
      Globe.cities.forEach(c => {
        const p = packageFor(c, packages);
        c.twinSlug = p ? p.slug : null;
        if (c.kind !== "demo") c.kind = p ? "live" : "planned";
        if (p && p.population) c.pop = `${Math.round(p.population.residents).toLocaleString("en-US")} residents in the window`;
      });
      (scen.scenarios || []).forEach(t => { const s = Globe.scenarios.find(x => x.id === t.id); if (s) { s.seed = t.seed; s.sub = t.name; } });
      Globe.refresh();
      const chip = document.getElementById("gData");
      if (chip) chip.innerHTML = `<span class="dot"></span>Cities from the Twin`;
    } catch (e) { console.warn("live cities: the Twin's city list is not available", e); }
  }

  async function prepare(city, seeded) {
    if (!city.twinSlug) { toast(`The Twin has no model of ${city.name}: nothing was loaded.`); return; }
    const r = await postAbs(`/twin/cities/${encodeURIComponent(city.twinSlug)}/load`, {});
    if (!r.ok) { toast(`The Twin did not load ${city.name}: ${(r.j && r.j.detail) || "HTTP " + r.status}`); return; }
    toast(`${city.name} loaded into the Twin`);
    if (seeded) {
      const s = await postAbs(`/twin/scenarios/${encodeURIComponent(seeded.id)}/run`, { seed: seeded.seed, speed: 4 });
      toast(s.ok ? `${seeded.name} started with seed ${s.j.seed}` : `The Twin did not start ${seeded.name}: ${(s.j && s.j.detail) || "HTTP " + s.status}`);
    }
  }

  onStart(() => { Globe.onPrepare = prepare; syncCities(); });
})();
