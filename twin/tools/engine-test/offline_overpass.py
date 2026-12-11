"""A local stand-in for an Overpass server, fed from an OpenStreetMap extract on disk.

Why: the public Overpass servers can be down. The city builder asks one for the streets, buildings, places and land
use of its window; it can be pointed at any server with TWIN_OVERPASS_URL. This one answers from a file instead.

It understands the queries OSMnx sends (tag filters with =, !=, ~, !~ and "has the key", the (poly:"...") limit, and
the two kinds of answer: "out geom" for features, and "(...);>;out;" for a street network). It is NOT a full Overpass:
what the extract does not hold, it cannot return, and an extract has no margin around its edge.

Run it yourself (it starts nothing else):
    python3 offline_overpass.py                       # serves on 127.0.0.1:8770
then start the Twin with   TWIN_OVERPASS_URL=http://127.0.0.1:8770/api
EXTRACTS  comma separated Overpass JSON files (default: the mockup's extract of Avenue Habib Bourguiba)
PORT      default 8770
"""
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
DEFAULT = [HERE.parent.parent / "docs" / "ui-reference" / "data" / "osm_bourguiba.json", HERE.parent.parent / "docs" / "ui-reference" / "data" / "osm.json"]
STATEMENT = re.compile(r'\b(node|way|rel|relation|nwr|nw|nr|wr)((?:\[[^\]]+\])*)\s*(?:\(poly:"([^"]*)"\))?')
FILTER = re.compile(r'\[\s*(!?)"?([^"\]=!~]+?)"?\s*(?:(!~|~|!=|=)\s*"([^"]*)")?\s*\]')


class Extract:
    def __init__(self, files):
        self.nodes, self.ways = {}, {}
        for f in files:
            if not Path(f).is_file():
                continue
            for e in json.load(open(f)).get("elements", []):
                if e["type"] == "way":
                    self.ways.setdefault(e["id"], e)
                elif e["type"] == "node":
                    self.nodes[e["id"]] = {"id": e["id"], "lat": e["lat"], "lon": e["lon"], "tags": e.get("tags", {})}
        # nodes of ways: their coordinates come with the way's geometry
        for w in self.ways.values():
            geom = w.get("geometry") or []
            keep_nodes, keep_geom = [], []
            for nid, g in zip(w.get("nodes", []), geom):
                if g is None:
                    continue    # outside the extract: the way is cut here
                keep_nodes.append(nid); keep_geom.append(g)
                self.nodes.setdefault(nid, {"id": nid, "lat": g["lat"], "lon": g["lon"], "tags": {}})
            w["nodes"], w["geometry"] = keep_nodes, keep_geom


def tags_match(tags, filters):
    for neg, key, op, val in filters:
        key = key.strip(); have = tags.get(key)
        if op is None or op == "":
            ok = have is not None
            if neg:
                ok = not ok
        elif op == "=":
            ok = have == val
        elif op == "!=":
            ok = have != val
        elif op == "~":
            ok = have is not None and re.search(val, have) is not None
        else:   # !~ : also true when the element has no such tag
            ok = have is None or re.search(val, have) is None
        if not ok:
            return False
    return True


def in_poly(lat, lon, ring):
    inside = False
    n = len(ring)
    for i in range(n):
        (y1, x1), (y2, x2) = ring[i], ring[(i + 1) % n]
        if (x1 > lon) != (x2 > lon) and lat < (y2 - y1) * (lon - x1) / ((x2 - x1) or 1e-12) + y1:
            inside = not inside
    return inside


def answer(ex: Extract, query: str) -> dict:
    query = query.replace("'", '"')   # OSMnx writes some queries with single quotes
    geom_mode = re.search(r"\bout\b[^;]*\bgeom\b", query) is not None
    net_mode = ">;" in query.replace(" ", "")
    ways, nodes, seen = [], [], set()
    for kind, filt, poly in STATEMENT.findall(query):
        filters = FILTER.findall(filt)
        ring = None
        if poly:
            v = [float(x) for x in poly.split()]
            ring = list(zip(v[0::2], v[1::2]))
        if kind in ("way", "nwr", "nw", "wr"):
            for w in ex.ways.values():
                if ("w", w["id"]) in seen or not tags_match(w.get("tags", {}), filters):
                    continue
                if ring and not any(in_poly(g["lat"], g["lon"], ring) for g in w["geometry"]):
                    continue
                seen.add(("w", w["id"])); ways.append(w)
        if kind in ("node", "nwr", "nw", "nr") and not net_mode:
            for n in ex.nodes.values():
                if ("n", n["id"]) in seen or not n["tags"] or not tags_match(n["tags"], filters):
                    continue
                if ring and not in_poly(n["lat"], n["lon"], ring):
                    continue
                seen.add(("n", n["id"])); nodes.append(n)
    out = []
    if net_mode:   # (way...;>;); out;  the ways, then every node they use
        need = []
        for w in ways:
            out.append({"type": "way", "id": w["id"], "nodes": w["nodes"], "tags": w.get("tags", {})}); need += w["nodes"]
        for nid in dict.fromkeys(need):
            n = ex.nodes[nid]; e = {"type": "node", "id": nid, "lat": n["lat"], "lon": n["lon"]}
            if n["tags"]:
                e["tags"] = n["tags"]
            out.append(e)
    else:
        for w in ways:
            e = {"type": "way", "id": w["id"], "nodes": w["nodes"], "tags": w.get("tags", {})}
            if geom_mode:
                lats = [g["lat"] for g in w["geometry"]]; lons = [g["lon"] for g in w["geometry"]]
                e["bounds"] = {"minlat": min(lats), "minlon": min(lons), "maxlat": max(lats), "maxlon": max(lons)}; e["geometry"] = w["geometry"]
            out.append(e)
        for n in nodes:
            out.append({"type": "node", "id": n["id"], "lat": n["lat"], "lon": n["lon"], "tags": n["tags"]})
    return {"version": 0.6, "generator": "offline stand-in (extract on disk)", "osm3s": {"timestamp_osm_base": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "copyright": "The data included in this document is from www.openstreetmap.org. The data is made available under ODbL."}, "elements": out}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    extract: Extract = None
    verbose = True

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body: bytes, ctype):
        self.send_response(status); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0].endswith("/status"):
            t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            return self._send(200, f"Connected as: 127.0.0.1\nCurrent time: {t}\nAnnounced endpoint: none\nRate limit: 0\n2 slots available now.\nCurrently running queries (pid, space limit, time limit, start time):\n".encode(), "text/plain")
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); raw = self.rfile.read(n).decode("utf-8", "replace")
        q = parse_qs(raw).get("data", [raw])[0]
        if self.verbose:
            sys.stderr.write("query: " + re.sub(r"\(poly:\"[^\"]{40,}\"\)", "(poly:...)", q).replace("\n", " ")[:300] + "\n")
        try:
            res = answer(self.extract, q)
        except Exception as exc:   # a query shape this stand-in does not know
            sys.stderr.write(f"  cannot answer: {exc!r}\n")
            return self._send(400, f"offline stand-in cannot answer this query: {exc}".encode(), "text/plain")
        sys.stderr.write(f"  -> {sum(1 for e in res['elements'] if e['type']=='way')} ways, {sum(1 for e in res['elements'] if e['type']=='node')} nodes\n")
        self._send(200, json.dumps(res).encode(), "application/json")


class Server(ThreadingHTTPServer):
    daemon_threads = True


def make_server(port: int, files=None) -> Server:
    Handler.extract = Extract(files or DEFAULT)
    return Server(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    files = [Path(f) for f in os.environ["EXTRACTS"].split(",")] if os.environ.get("EXTRACTS") else DEFAULT
    port = int(os.environ.get("PORT", "8770"))
    srv = make_server(port, files)
    ex = Handler.extract
    print(f"Offline Overpass stand-in on http://127.0.0.1:{port}/api  ·  {len(ex.ways)} ways, {len(ex.nodes)} nodes from {', '.join(f.name for f in files)}")
    print("Start the Twin with:  TWIN_OVERPASS_URL=http://127.0.0.1:%d/api" % port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
