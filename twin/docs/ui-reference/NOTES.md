# UI redesign prototype (design reference)

Open `index.html` through a local server (`python3 -m http.server 8765 --bind 127.0.0.1`), or straight from disk.
Needs `three.bundle.js`, `realmap.js` and `data/real_map.js` next to it.

Deep link: `#Tab/domain/Scale/theme/real`, for example `#Overview/traffic/City/night/real`.

## Real map layer
- Data: OpenStreetMap exports in `data/osm.json` (streets and buildings, from overpass-turbo) and optionally `data/osm_extra.json`
  (parks, water, trees, named places: run `data/q_extra.txt` in overpass-turbo and export raw data).
- Build: `prep_real_map.py` writes `data/real_map.js` (needs shapely): `python prep_real_map.py data/real_map.js data/osm.json data/osm_extra.json`.
- Current area: central Tunis, Avenue Habib Bourguiba (`data/osm_bourguiba.json`, fetched from the maps.mail.ru Overpass mirror, since overpass-api.de and kumi were down).
  Build: `MAP_BBOX=36.7975,10.1790,36.8035,10.1866 MAP_PLACE="Tunis, Avenue Habib Bourguiba" python prep_real_map.py data/real_map.js data/osm_bourguiba.json`.
  121 real buildings (34 with a height), 46 street names, 832 trees. Gaps are filled with generated buildings and labelled.
- The earlier Ariana, Centre Urbain Nord extract is kept in `data/real_map_ariana.js` (13 real buildings, too sparse).
- The demo simulation is mapped onto the real avenue (`RW()` in `realmap.js`) and snapped to real features (`Wp()`).
  Units drive on the real street graph. Ambient cars follow the same graph.

## Known limits
- No water or parks until `osm_extra.json` exists. Trees along streets are planted by rule.
- Building interiors exist only for the demo grid, so the Building scale is disabled on the real map.
- OSM credit is shown on the map (ODbL, (c) OpenStreetMap contributors).

## Landing globe (first view)
- Files: `globe.js`, `globe.css`, `data/land.js` (Natural Earth 110m land, public domain, decoded from world-atlas `land-110m.json`, which is also kept in `data/`).
- Opens first. Drag to rotate, scroll or +/- to zoom, click a pin or a list row for the city card, then "Open the ... twin" plays the build screen and enters the app.
- Deep links such as `#Overview/traffic/City/night/real`, or `?skip`, bypass it. The City Twin logo in the app header returns to the globe.
- The globe is lit by the real sun position (UTC clock). City facts (coordinates, time zone, rounded population) are real. The twin status is the prototype's: Tunis is the live twin, Null Island is the synthetic demo grid, the rest are marked "No twin yet".
- The build screen replays the pipeline with counts read from `REAL_MAP`; its timing is paced for the demo (about 7.6 s for Tunis, 5.2 s for the demo grid), and the app switches to the city while it plays.

## Walk mode (real map only)
- `walk.js`, started from the walking-figure button in the map controls (below 2D). Esc or "Leave" returns to the orbit view.
- A street-level camera (eye 1.7 m, field of view 68) strolls along the real street graph on the right-hand pavement, turns at junctions with a look-ahead, and bobs slightly. Three paces: Walk, Brisk, Run (key P).
- W A S D or arrows take over (collision with real building footprints); drag looks around; scroll changes the field of view; Space resumes the auto stroll.
- HUD: current street name, heading, metres walked, and a rotating mini map with the view cone. Street labels, the scale bar and the info card are hidden while walking.

## Camera feeds on the real map
- `feeds.js`: on the real map the camera thumbnails (Recent Highlights, and the selected camera's card) show the live 3D scene from a pole-mounted camera at street level, instead of the old drawn picture. They keep the "SIMULATED" badge.
- One feed is re-rendered every ~0.16 s, taking turns, with a slow patrol pan, a cool CCTV tint, scan lines, vignette and grain.
- Each camera is placed by search: candidate spots along the street (or a ring around the burning building) are scored by how much open street they see towards the target, and never sit inside a building.
- The demo grid keeps the drawn pictures.

## Build screen, phase 2: citizen profiles (simulated)
- `profiles.js`. After the map is built, the build screen shows "Generating citizen profiles". No animation beyond the stage list, ring and log.
- While posts are collected, one Reddit-style sample post at a time appears in the middle of the map (subreddit, title, text, votes), gets topic, language and mood tags, then goes away for the next.
- When collection ends, a numbers panel replaces it: profiles count, items read and kept, average confidence and evidence, areas covered, languages, mood, the 8 groups and top topics.
- Everything is invented sample data and labelled so (no real account, post or message is read, no handles).
- Test hook: `window.PROFILE_SPEED = 5` before opening a twin runs phase 2 faster.

## Top bar and left rail (aligned with the real product)
- Top bar: globe button (back to the globe), "Onymous Twin", then Night, city chip, simulation speed (pause, 1x, 2x, 4x, 8x) and the clock with temperature. The tabs, the "Simulated" chip, the bell and the account are gone. The OSM banner under the scale switch is gone.
- Speed multiplies the traffic simulation, citizens, the clock and the 1 Hz sensor tick.
- Left rail: Traffic, Sensors, Emergency, Environment, Guardian, Brain, Citizens. Building is removed (rail, scale switch, hospital double click); `viewBuilding` and the interior scene code are now unreachable.
- `brain.js`: Brain tab (decision stats, pipeline, recent decisions with reason and confidence, derived from the alerts).
- `citizens.js`: Citizens tab. 64 invented citizens in 8 groups walk between places on the map. Right side: one citizen message at a time, then the list of citizens (click one to follow their route and see their trail). Left side: counts, where citizens are, city mood, groups.
- Citizen avatars: 100 faces in `data/faces/` (f001 to f100, 160 px), downloaded from thispersondoesnotexist.com (AI-generated, not real people). Shown as rounded squares with a border in the group colour. There are now 100 citizens, one face each.

## Flood scenario (drain 1-2)
- Water: a soft-edged pool whose size and opacity follow the road depth of `wl-dip-1-2`. Its texture is redrawn about 10 times a second with moving highlights and rain ripples.
- Rain: falling streaks around the flood, shown when the rain gauge passes a few mm/h, denser as it rises. The gauge drifts up to about 18 mm/h.
- Overlay label "Flood 0.45 m, rising" (or "pump on"), with a pulsing ring.
- Escalation: at 0.4 m of road depth a critical alert "Flood is spreading" appears and the incident turns critical. Starting the pump lowers the level, the pool shrinks, and the alerts resolve below 2 cm.

## Fewer dots
- Status dots are now small icons: check, warning and lock marks (`stIc` in `index.html`) in cards, logs and the containment list; globe list and filter marks are check, grid and clock icons (CSS masks in `globe.css`); the rail alert mark is a small "!" badge; map chips have a colour stripe; the "building" pulse is a spinner. Citizen map points and sensors stay as dots because they are data points.
- The weather icon next to the clock follows the rain gauge: rain cloud above 2 mm/h, otherwise sun by day and cloud by night.

## Seeded scenarios (city card)
- The city card of a city with a twin has a Scenario picker: Free play, or one of the Test Book scenarios (T1 pedestrian hit, T2 car crash, T3 building fire, T4 flash flood) with an editable seed.
- The choice is stored in `window.SEEDED` when the app is prepared and shown as a chip next to the location in the header, and in the "twin ready" toast.
- It does not drive the prototype's mock simulation yet. The card shows the Twin command that replays it: `trigger.py tN --seed N`.
- The default seeds (101, 202, 303, 404) are the prototype's. The Twin has not pinned seeds of its own yet.
