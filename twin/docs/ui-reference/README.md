# UI reference prototype

A standalone HTML and JS prototype of the new Twin UI.
It is the design reference for the React port in `../../src/viewer`, not code to ship.

Its simulation and most of its data are mocked.
Which widgets have a real source is in `../ui-widget-sources.md`.

## Open it

```
python3 -m http.server 8765 --bind 127.0.0.1
```

Then open `http://127.0.0.1:8765/`.
`NOTES.md` describes the features, deep links and the real-map data.

## Left out on purpose

- `data/youtube.js`: public YouTube comments, which the platform's policy does not let us keep or redistribute.
  The loading screen and profile analysis work without it.
- `data/faces/`: portrait images whose licence we cannot show.
  Citizen avatars show a placeholder until real or licensed ones are added.

The browser console shows 404 errors for those two paths. That is expected.

## Map data

Streets and buildings come from OpenStreetMap contributors (ODbL).
Keep the attribution when reusing them.
