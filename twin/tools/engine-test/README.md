# Engine test page

A page with only the map and the real engine driving cars and people, with live checks: alignment of the two maps, cars off the street, overlaps and jumps.
Use it to look at the engine without the rest of the UI.

```
cd twin/tools/engine-test
TWIN_OPERATOR_KEY=<the Twin's key, if it has one> python3 serve.py
```

Then open `http://127.0.0.1:8766/`.
It proxies the Twin (`TWIN_URL`, default `http://127.0.0.1:8001`) and adds the key itself, so the page never holds it.

## Building a city while the map servers are down

`offline_overpass.py` answers the city builder's OpenStreetMap requests from the extracts in `../../docs/ui-reference/data/`.
It covers only that one area (central Tunis).

```
python3 offline_overpass.py
TWIN_OVERPASS_URL=http://127.0.0.1:8770/api uv run uvicorn twin.main:app --port 8001
```

A real build, when the public servers answer, uses current data and a margin around the area.
