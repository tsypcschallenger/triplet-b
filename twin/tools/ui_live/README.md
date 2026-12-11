# The HTML Twin UI, live

`serve.py` serves the HTML Twin UI (`twin/docs/ui-reference/`) wired to a running Twin.
Through the Twin, the page also shows the Guardian and the City Brain.

```
TWIN_URL=http://127.0.0.1:8011 TWIN_OPERATOR_KEY=<the Twin's operator key> python serve.py --port 8090
```

Open http://127.0.0.1:8090/.
Add `#Monitoring/traffic/District/morning/real` to the address to open the real map of Tunis straight away.

## How it works

- The page calls `/twin/<path>`, and `serve.py` forwards the call to the Twin with the operator key added on the server.
  The key never reaches the browser.
- Any GET is forwarded.
  POST is forwarded for two routes only: starting a Test Book scenario (`/scenarios/<id>/run`) and the live control (`/live/control`).
- `live.js` in the page fills the page's state from the Twin every two seconds.
  When the page is opened any other way (from disk, or a plain static server), `live.js` does nothing and the page keeps its sample data.

## What is live, and what is not

| Live | Not live |
|---|---|
| Sensors, their values and their Guardian verdicts | The 3D cars and crowd: the page draws them |
| Quarantine | Citizens and profiles: prepared offline |
| Congestion, its history, cars on the road and their speed | Incident activity, last 24 h: sample, and labelled so |
| Verdict counts | Positions: incidents are placed by zone, because the drawing is not the Twin's geometry |
| The links between the layers and the messages on them | The Brain's round trip: the Twin cannot measure it |
| Units, incidents, alerts and the action log | |
| The city clock, and the T1 to T4 buttons in the live bar | |

The console's own actions (dispatch, pumps, barrier, quarantine) are off in live mode.
In the triplet, actions come from the City Brain through the Guardian.
