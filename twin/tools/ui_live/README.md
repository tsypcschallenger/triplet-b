# The HTML Twin UI, live

`serve.py` serves the HTML Twin UI (`twin/docs/ui-reference/`) wired to the running triplet: the Twin, the Guardian and the City Brain.

```
TWIN_URL=http://127.0.0.1:8011 TWIN_OPERATOR_KEY=<key> \
GUARDIAN_URL=http://127.0.0.1:8013 OPS_API_KEY=<key> \
BRAIN_URL=http://127.0.0.1:8012 BRAIN_SCENARIO_KEY=<key> \
  python serve.py --port 8090
```

The Guardian and the Brain are optional: without their URL their widgets say the layer is not answering.
Open http://127.0.0.1:8090/.
Add `#Monitoring/traffic/District/morning/real` to the address to open the real map of Tunis straight away.

## How it works

- The browser talks only to `serve.py`, which adds each layer's key on the server. No key reaches the browser.

| Prefix | Forwards to | GET | POST |
|---|---|---|---|
| `/twin/` | the Twin, with its operator key | any path | scenario runs, the live control, the city picker (`/cities/search`, `/cities/builds`, `/cities/<slug>/load`) |
| `/guardian/` | the Guardian's operator API, with `OPS_API_KEY` | `/api/sensors`, `/api/threat`, `/api/audit`, `/health` | `/api/sensors/<id>/actions` with `clear_quarantine` only (the operator release) |
| `/brain/` | the City Brain, with its bearer key | `/phase2/status` | none |

- The page's files, one job each:
  - `live.js`: the core. Fills the page's state from the Twin every two seconds, and runs the sources the other modules ask for.
  - `live-views.js`: Traffic, Sensors, Emergency, Environment, Guardian and the bottom chart.
  - `live-brain.js`: the Brain tab.
  - `live-citizens.js`: the Citizens tab, with the loaded city's profile (roles, what residents say, risk estimate, sample messages, and live messages when the Twin's worker is on).
  - `live-cities.js`: the globe's city list, seeds and loading a city into the Twin.
- Opened any other way (from disk, or a plain static server) none of them runs, and the page keeps its sample data.

## What is live, and what is not

Every widget is real, a labelled estimate, or removed: `twin/docs/ui-widget-sources.md` lists each one with the file that draws it, and `twin/tests/test_ui_widget_sources.py` checks the list against the code.

Not live, and said so on the page:

- The 3D cars and crowd, and the camera pictures: the page draws them.
- Incidents are placed by zone on the drawing, which is not the Twin's geometry.
- A real build of a new city (plan 6.2) and live message generation (plan 7.4): not built, so they show a labelled replay or the message pool.
- The Brain's round trip: the Twin cannot measure it.

The console's own actions (dispatch, pumps, barrier, quarantine) are off in live mode.
In the triplet, actions come from the City Brain through the Guardian.
The one operator control is releasing a contained sensor, on the Guardian tab.
