"""OpenStreetMap exports (untrusted JSON) -> data/real_map.js

Only numbers, whitelisted class names and sanitised short labels are written.
Run with the scratchpad venv (needs shapely):  gvenv/bin/python prep_real_map.py out.js osm.json [osm_extra.json]
"""
import json, math, random, re, sys
from collections import defaultdict
from shapely.geometry import LineString, Polygon, Point, MultiPolygon, MultiLineString, box
from shapely.ops import unary_union, linemerge
from shapely.prepared import prep

DST, *SRCS = sys.argv[1:]
import os
BBOX = tuple(float(v) for v in os.environ.get("MAP_BBOX", "36.8430,10.1862,36.8490,10.1938").split(","))   # south, west, north, east of the query
LAT0, LON0 = (BBOX[0] + BBOX[2]) / 2, (BBOX[1] + BBOX[3]) / 2
PLACE = os.environ.get("MAP_PLACE", "Ariana, Centre Urbain Nord")
KX, KZ = 111320 * math.cos(math.radians(LAT0)), 110574
S_, W_, N_, E_ = BBOX
X0, X1 = (W_ - LON0) * KX, (E_ - LON0) * KX
Z0, Z1 = (LAT0 - N_) * KZ, (LAT0 - S_) * KZ
CLIP = box(X0, Z0, X1, Z1)
LEVEL_M = 3.3
rnd = random.Random(42)


def xz(p): return ((p["lon"] - LON0) * KX, (LAT0 - p["lat"]) * KZ)   # x east, z south (north is up the screen)


# ---------- read (merge several exports, de-duplicate) ----------
els = {}
for src in SRCS:
    try:
        for e in json.load(open(src)).get("elements", []):
            els[(e.get("type"), e.get("id"))] = e
    except FileNotFoundError:
        pass
els = list(els.values())
CLEAN = re.compile(r"[\x00-\x1f\x7f<>&\"'`]")
SAFE = re.compile(r"^[a-z_]{1,24}$")
safe = lambda s, d="": s if isinstance(s, str) and SAFE.match(s) else d
def label(t):
    for k in ("name:fr", "name", "name:en", "name:ar"):
        v = t.get(k)
        if isinstance(v, str) and v.strip(): return CLEAN.sub("", v).strip()[:48]
    return ""
def label_ar(t):
    v = t.get("name:ar") or (t.get("name") if re.search(r"[؀-ۿ]", t.get("name", "")) else "")
    return CLEAN.sub("", v).strip()[:48] if isinstance(v, str) else ""
def num(v):
    try: return float(str(v).split()[0].replace(",", "."))
    except (ValueError, IndexError): return None

# ---------- roads ----------
WIDTH = {"motorway": 16, "trunk": 15, "primary": 15, "secondary": 13, "tertiary": 12, "residential": 8, "unclassified": 7, "living_street": 6, "service": 4.5, "pedestrian": 6, "footway": 2, "path": 1.8, "steps": 1.8, "cycleway": 2, "corridor": 3, "track": 4}
TIER = {"motorway": "major", "trunk": "major", "primary": "major", "secondary": "major", "tertiary": "major", "residential": "street", "unclassified": "street", "living_street": "street", "pedestrian": "street", "service": "service", "footway": "foot", "path": "foot", "steps": "foot", "cycleway": "foot", "corridor": "foot", "track": "service"}
roads = []
for e in els:
    t = e.get("tags", {})
    if e.get("type") != "way" or "highway" not in t or "geometry" not in e: continue
    cls = safe(t["highway"], "service")
    if cls not in WIDTH: cls = "service"
    ow = t.get("oneway") in ("yes", "true", "1")
    w = num(t.get("width")) or WIDTH[cls] * (.78 if ow and TIER[cls] == "major" else 1)
    bridge = t.get("bridge") in ("yes", "viaduct", "true") or t.get("layer") in ("1", "2")
    pts = [xz(p) for p in e["geometry"]]
    if len(pts) < 2: continue
    ls = LineString(pts).intersection(CLIP)
    parts = list(ls.geoms) if hasattr(ls, "geoms") else [ls]
    for part in parts:
        if part.geom_type != "LineString" or part.length < 1.5: continue
        roads.append(dict(id=e["id"], c=cls, tier=TIER[cls], w=round(min(w, 40), 1), ow=ow, br=bool(bridge and cls == "corridor"), n=label(t), na=label_ar(t), ls=part))

# ---------- road surfaces (one union per tier: no seams, no jagged joints) ----------
def rings(g, simp=.12):
    out = []
    for poly in (g.geoms if hasattr(g, "geoms") else [g]):
        if poly.geom_type != "Polygon" or poly.is_empty or poly.area < 1: continue
        poly = poly.simplify(simp)
        if poly.is_empty or poly.geom_type != "Polygon": continue
        out.append([[[round(x, 1), round(z, 1)] for x, z in list(poly.exterior.coords)[:-1]]] +
                   [[[round(x, 1), round(z, 1)] for x, z in list(h.coords)[:-1]] for h in poly.interiors if Polygon(h).area > 4])
    return out
def surface(tier):
    gs = [r["ls"].buffer(r["w"] / 2, cap_style="round", join_style="round", quad_segs=5) for r in roads if r["tier"] == tier and not r["br"]]
    return unary_union(gs).intersection(CLIP) if gs else Polygon()
major, street, service, foot = (surface(t) for t in ("major", "street", "service", "foot"))
street = street.difference(major.buffer(.05)); service = service.difference(unary_union([major, street]).buffer(.05))
asphalt_all = unary_union([major, street, service])
foot_only = foot.difference(asphalt_all.buffer(.1))
walk = unary_union([asphalt_all.buffer(2.6), foot_only.buffer(.6)]).intersection(CLIP).difference(asphalt_all)   # pavement beside the road
closed = major.buffer(3.2, join_style="round").buffer(-3.2, join_style="round")
median = closed.difference(major.buffer(.05)).intersection(CLIP)            # the planted strip between the two carriageways of the avenue
median = unary_union([g for g in (median.geoms if hasattr(median, "geoms") else [median]) if g.geom_type == "Polygon" and g.area > 40 and g.area < 6000])
decks = unary_union([r["ls"].buffer(max(1.6, r["w"] / 2), cap_style="flat") for r in roads if r["br"]] or [Polygon()])

# ---------- dashes along the centre of roads ----------
dashes = []
for r in roads:
    if r["tier"] not in ("major", "street") or r["br"]: continue
    if r["tier"] == "street" and r["w"] < 7: continue
    L = r["ls"].length; step, dl = (9, 3.6) if r["tier"] == "major" else (8, 2.6); s = step * .5
    while s + dl < L:
        a, b = r["ls"].interpolate(s), r["ls"].interpolate(s + dl)
        dashes += [round(a.x, 1), round(a.y, 1), round(b.x, 1), round(b.y, 1)]
        s += step

# ---------- junctions and crossings ----------
nodes = defaultdict(list)
for r in roads:
    cs = list(r["ls"].coords)
    for i, (x, z) in enumerate(cs):
        nodes[(round(x, 1), round(z, 1))].append((r, i, len(cs)))
crossings, junctions = [], []
for k, refs in nodes.items():
    arms = []
    for r, i, n in refs:
        cs = list(r["ls"].coords)
        for j in (i - 1, i + 1):
            if 0 <= j < n: arms.append((r, math.atan2(cs[j][1] - k[1], cs[j][0] - k[0])))
    if len(arms) < 3: continue
    junctions.append([k[0], k[1], len(arms)])
    big = [a for a in arms if a[0]["tier"] == "major"]
    if not big: continue
    for r, ang in arms:
        if r["tier"] != "street" or r["w"] < 6: continue
        d = max(b[0]["w"] for b in big) / 2 + 5
        cx, cz = k[0] + math.cos(ang) * d, k[1] + math.sin(ang) * d
        if CLIP.buffer(-4).contains(Point(cx, cz)): crossings.append([round(cx, 1), round(cz, 1), round(ang, 3), r["w"]])

# ---------- the main avenue: midline between the two carriageways (the simulation is mapped onto it) ----------
axis = None
maj = [r for r in roads if r["tier"] == "major" and r["ow"]]
if len(maj) >= 2:
    big = max(maj, key=lambda r: r["ls"].length); c0 = list(big["ls"].coords); d0 = (c0[-1][0] - c0[0][0], c0[-1][1] - c0[0][1])
    A, B = [], []
    for r in maj:
        c = list(r["ls"].coords); d = (c[-1][0] - c[0][0], c[-1][1] - c[0][1])
        (A if d[0] * d0[0] + d[1] * d0[1] > 0 else B).append(r["ls"])
    if A and B:
        la, lb = linemerge(MultiLineString(A)), linemerge(MultiLineString(B))
        la = la if la.geom_type == "LineString" else max(la.geoms, key=lambda g: g.length)
        lb = lb if lb.geom_type == "LineString" else max(lb.geoms, key=lambda g: g.length)
        if list(la.coords)[0][0] > list(la.coords)[-1][0]: la = LineString(list(la.coords)[::-1])
        mids, seps = [], []
        s = 0
        while s <= la.length:
            pa = la.interpolate(s); pb = lb.interpolate(lb.project(pa))
            mids.append(((pa.x + pb.x) / 2, (pa.y + pb.y) / 2)); seps.append(pa.distance(pb)); s += 6
        ax = LineString(mids).simplify(.4)
        # the longest side street that meets the avenue: the demo cross street (x=240) sits there
        best, bs = None, -1
        for r in roads:
            if r["tier"] != "street": continue
            cs = list(r["ls"].coords)
            for end in (cs[0], cs[-1]):
                p = Point(end)
                if ax.distance(p) < 14 and r["ls"].length > bs: best, bs = ax.project(p), r["ls"].length
        axis = dict(p=[[round(x, 1), round(z, 1)] for x, z in ax.coords], sep=round(sorted(seps)[len(seps) // 2], 1), s0=round(best if best is not None else ax.length / 2, 1), len=round(ax.length, 1))

# ---------- buildings ----------
def obb(poly):
    c = list(poly.minimum_rotated_rectangle.exterior.coords)
    a, b = math.dist(c[0], c[1]), math.dist(c[1], c[2]); return min(a, b), max(a, b)
AMEN = {"bank", "university", "police", "hospital", "school", "college", "place_of_worship", "theatre", "townhall", "library", "fire_station", "clinic", "kindergarten", "cinema"}
TYPEH = {"bank": 7, "university": 4, "police": 4, "office": 6, "hospital": 6, "school": 3, "commercial": 5, "retail": 3, "apartments": 7, "residential": 4, "industrial": 2, "hotel": 8}
blds, decks_b = [], []
for e in els:
    t = e.get("tags", {})
    if e.get("type") != "way" or "building" not in t or "geometry" not in e: continue
    pts = [xz(p) for p in e["geometry"]]
    if pts[0] == pts[-1]: pts = pts[:-1]
    if len(pts) < 3: continue
    poly = Polygon(pts)
    if not poly.is_valid: poly = poly.buffer(0)
    if poly.is_empty or poly.geom_type != "Polygon": continue
    if not CLIP.contains(poly.centroid): continue
    if t.get("bridge") == "yes" or (t.get("building:part") == "yes" and t.get("building:min_level")):   # a raised walkway, not a building
        decks_b.append(poly.intersection(CLIP)); continue
    kind = safe(t.get("building"), "yes"); amen = safe(t.get("amenity")) if safe(t.get("amenity")) in AMEN else ""
    hs, h = "est", None
    if num(t.get("height")): h, hs = num(t["height"]), "osm"
    elif num(t.get("building:levels")): h, hs = num(t["building:levels"]) * LEVEL_M, "levels"
    mn, mx = obb(poly)
    if h is None:
        lv = TYPEH.get(amen or kind) or (2 + rnd.random() * 6)
        h = lv * LEVEL_M * (.9 + rnd.random() * .25)
    h = max(4, min(h, 8 + 1.35 * mn + (0 if hs != "est" else 4), 120))      # a thin footprint cannot be a tall tower
    cut = poly.difference(asphalt_all.buffer(.6))
    if cut.area < poly.area - 8:                                   # overlaps a road: keep the largest part that is not on it
        parts = [g for g in (cut.geoms if hasattr(cut, "geoms") else [cut]) if g.geom_type == "Polygon" and g.area > 25]
        if not parts: continue
        poly = max(parts, key=lambda g: g.area)
    blds.append(dict(id=e["id"], poly=poly, k=kind, am=amen, h=round(h, 1), hs=hs, n=label(t), na=label_ar(t), real=1))

# ---------- parks, water and trees when the extra export is there ----------
def way_poly(e):
    pts = [xz(p) for p in e.get("geometry", [])]
    if len(pts) < 4 or pts[0] != pts[-1]: return None
    p = Polygon(pts); p = p if p.is_valid else p.buffer(0)
    return p if p.geom_type == "Polygon" and not p.is_empty else None
parks, water, trees_data, pois = [], [], [], []
for e in els:
    t = e.get("tags", {})
    if e.get("type") == "way":
        if (t.get("leisure") in ("park", "garden", "playground", "pitch", "recreation_ground") or t.get("landuse") in ("grass", "forest", "recreation_ground", "village_green", "meadow", "cemetery") or t.get("natural") in ("wood", "scrub", "grassland")):
            p = way_poly(e)
            if p: parks.append(p.intersection(CLIP))
        elif t.get("natural") == "water" or t.get("waterway") in ("riverbank", "dock") or t.get("landuse") == "reservoir":
            p = way_poly(e)
            if p: water.append(p.intersection(CLIP))
        elif t.get("waterway") in ("river", "stream", "canal", "drain", "ditch") and "geometry" in e:
            water.append(LineString([xz(p) for p in e["geometry"]]).buffer({"river": 8, "canal": 6}.get(t["waterway"], 2.2)).intersection(CLIP))
        elif t.get("natural") == "tree_row" and "geometry" in e:
            ls = LineString([xz(p) for p in e["geometry"]]); s = 0
            while s < ls.length: q = ls.interpolate(s); trees_data.append((q.x, q.y)); s += 7
    elif e.get("type") == "node":
        x, z = xz(e)
        if t.get("natural") == "tree" and X0 < x < X1 and Z0 < z < Z1: trees_data.append((x, z))
        elif label(t) and (t.get("amenity") or t.get("tourism") or t.get("historic") or t.get("shop")) and X0 < x < X1 and Z0 < z < Z1:
            pois.append(dict(x=round(x, 1), z=round(z, 1), n=label(t), na=label_ar(t), c=safe(t.get("amenity") or t.get("tourism") or t.get("historic") or t.get("shop"), "poi"), h=0))
parks_u = unary_union(parks) if parks else Polygon(); water_u = unary_union(water) if water else Polygon()

# ---------- generated fill: terraced fronts that follow the street edge (not random boxes) ----------
real_u = unary_union([b["poly"] for b in blds] + decks_b).buffer(1.2) if (blds or decks_b) else Polygon()
obst = unary_union([asphalt_all.buffer(2.7), foot_only.buffer(1.6), real_u, parks_u, water_u.buffer(3)]).intersection(CLIP.buffer(1))
obst_p = prep(obst)
grid = defaultdict(list)
def cell(x, z): return (int(x // 40), int(z // 40))
def free(poly):
    if not CLIP.buffer(-5).contains(poly) or obst_p.intersects(poly): return False
    c = poly.centroid; cx, cz = cell(c.x, c.y)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            for o in grid[(cx + i, cz + j)]:
                if o.distance(poly) < .5: return False
    return True
def noise(x, z): return .5 + .5 * math.sin(x * .0113 + 1.3) * math.sin(z * .0127 + .7)
def edge_k(x, z):
    d = min(x - X0, X1 - x, z - Z0, Z1 - z)
    return .38 + .62 * min(1, max(0, d / 110))
def put(cx, cz, ang, w, d, row):
    ca, sa = math.cos(ang), math.sin(ang)
    poly = Polygon([(cx + ca * u - sa * v, cz + sa * u + ca * v) for u, v in ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))])
    if not free(poly): return False
    near = 1 - min(1, math.hypot(cx, cz) / 460)
    lv = max(2, round((3 + noise(cx, cz) * 5 + near * 4 + rnd.random() * 2.2 - row * 1.2) * edge_k(cx, cz)))
    blds.append(dict(id=0, poly=poly, k="fill", am="", h=round(lv * LEVEL_M, 1), hs="gen", n="", na="", real=0)); grid[cell(cx, cz)].append(poly); return True
for r in sorted(roads, key=lambda r: -r["w"]):
    if r["tier"] not in ("major", "street") or r["w"] < 5: continue
    L = r["ls"].length
    for side in (-1, 1):
        s = rnd.random() * 8
        while s < L - 6:
            a, b2 = r["ls"].interpolate(s), r["ls"].interpolate(min(L, s + 4))
            ang = math.atan2(b2.y - a.y, b2.x - a.x)
            w, d = rnd.uniform(13, 27), rnd.uniform(14, 22)
            nx, nz = -math.sin(ang) * side, math.cos(ang) * side
            off = r["w"] / 2 + 3.6 + d / 2
            cx, cz = a.x + nx * off + math.cos(ang) * w / 2, a.y + nz * off + math.sin(ang) * w / 2
            if rnd.random() < .07: s += w + 8; continue                  # a gap: a courtyard or a plaza
            ok = put(cx, cz, ang, w, d, 0)
            if ok and rnd.random() < .7:
                put(cx + nx * (d / 2 + 14), cz + nz * (d / 2 + 14), ang, w * rnd.uniform(.8, 1.3), rnd.uniform(14, 24), 1)
            s += (w + rnd.uniform(.4, 1.6)) if ok else 7

from shapely.strtree import STRtree
fronts = [r for r in roads if r["tier"] in ("major", "street") and r["w"] >= 5]
tree_ = STRtree([r["ls"] for r in fronts]); lines = [r["ls"] for r in fronts]
near_roads = unary_union([r["ls"].buffer(95) for r in fronts]).intersection(CLIP)
gx = X0 + 14
while gx < X1 - 14:
    gz = Z0 + 14
    while gz < Z1 - 14:
        cx, cz = gx + rnd.uniform(-5, 5), gz + rnd.uniform(-5, 5); pt = Point(cx, cz)
        if near_roads.contains(pt) and not obst_p.contains(pt):
            li = tree_.nearest(pt); ln = lines[li]; s_ = ln.project(pt); a = ln.interpolate(max(0, s_ - 2)); b2 = ln.interpolate(min(ln.length, s_ + 2))
            put(cx, cz, math.atan2(b2.y - a.y, b2.x - a.x), rnd.uniform(14, 26), rnd.uniform(13, 22), 2)
        gz += 22
    gx += 22

# ---------- trees: along the major roads by rule (decorative), plus data ----------
trees = [[round(x, 1), round(z, 1)] for x, z in trees_data]
if not median.is_empty and axis:
    ax_ls = LineString(axis["p"]); s_ = 3
    while s_ < ax_ls.length:
        q = ax_ls.interpolate(s_)
        if median.buffer(.3).contains(q): trees.append([round(q.x, 1), round(q.y, 1)])
        s_ += 9
road_core = asphalt_all.buffer(.2)
blds_u = unary_union([b["poly"] for b in blds]).buffer(1.5)
for r in roads:
    if r["tier"] not in ("major", "street") or r["w"] < 6.5: continue
    L = r["ls"].length; step = 12 if r["tier"] == "major" else 19
    for side in (-1, 1):
        s = rnd.random() * step
        while s < L:
            a, b2 = r["ls"].interpolate(s), r["ls"].interpolate(min(L, s + 2)); ang = math.atan2(b2.y - a.y, b2.x - a.x)
            off = r["w"] / 2 + 1.7; x, z = a.x - math.sin(ang) * side * off, a.y + math.cos(ang) * side * off
            p = Point(x, z)
            if CLIP.buffer(-3).contains(p) and not road_core.contains(p) and not blds_u.contains(p) and (r["tier"] == "major" or rnd.random() < .45):
                trees.append([round(x + rnd.uniform(-.5, .5), 1), round(z + rnd.uniform(-.5, .5), 1)])
            s += step * rnd.uniform(.8, 1.2)
if not parks_u.is_empty:
    minx, minz, maxx, maxz = parks_u.bounds; n = 0; tries = 0
    while n < 500 and tries < 20000:
        tries += 1; p = Point(rnd.uniform(minx, maxx), rnd.uniform(minz, maxz))
        if parks_u.contains(p): trees.append([round(p.x, 1), round(p.y, 1)]); n += 1
trees = trees[:3200]

# ---------- labels, landmarks ----------
by_name = defaultdict(list)
for r in roads:
    if r["n"] and r["tier"] != "foot": by_name[r["n"]].append(r)
names = []
for n, rs in by_name.items():
    m = linemerge(MultiLineString([r["ls"] for r in rs])); parts = list(m.geoms) if hasattr(m, "geoms") else [m]
    best = max(parts, key=lambda g: g.length)
    if best.length < 55: continue
    ls = best.simplify(1.5); r0 = max(rs, key=lambda r: r["ls"].length)
    names.append(dict(n=n, na=r0["na"], c=r0["c"], t=r0["tier"], len=round(best.length), p=[[round(x, 1), round(z, 1)] for x, z in ls.coords]))
lands = []
for b in blds:
    if b["real"] and b["n"] and (b["am"] or b["poly"].area > 1500):
        c = b["poly"].centroid; lands.append(dict(x=round(c.x, 1), z=round(c.y, 1), n=b["n"], na=b["na"], c=b["am"] or b["k"], h=b["h"]))
lands += pois[:40]
lands = [l for l in lands if re.search(r'[A-Za-z]', l['n'] or '')]
lands.sort(key=lambda l: -(l.get('h') or 0))
lands = lands[:24]

# ---------- write ----------
def poly_out(b):
    p = b["poly"]
    if p.area < 20: return None
    return dict(id=b["id"], p=[[round(x, 1), round(z, 1)] for x, z in list(p.exterior.coords)[:-1]], k=b["k"], am=b["am"], h=b["h"], hs=b["hs"], n=b["n"], na=b["na"], real=b["real"], a=round(p.area))
out_b = [o for o in (poly_out(b) for b in blds) if o]
out = dict(
    bounds=[round(X0), round(Z0), round(X1), round(Z1)], origin=[LAT0, LON0], place=PLACE,
    areas=dict(major=rings(major), street=rings(street), service=rings(service), foot=rings(foot_only), walk=rings(walk), median=rings(median), park=rings(parks_u), water=rings(water_u), deck=rings(unary_union([decks] + decks_b))),
    dashes=dashes, crossings=crossings, junctions=junctions,
    roads=[dict(id=r["id"], c=r["c"], t=r["tier"], w=r["w"], ow=int(r["ow"]), n=r["n"], na=r["na"], p=[[round(x, 1), round(z, 1)] for x, z in r["ls"].coords]) for r in roads],
    axis=axis, buildings=out_b, trees=trees, names=names, landmarks=lands,
)
out["stats"] = dict(realBuildings=sum(b["real"] for b in out_b), filled=sum(1 - b["real"] for b in out_b), roads=len(roads), withHeight=sum(1 for b in out_b if b["real"] and b["hs"] in ("osm", "levels")), trees=len(trees), parks=len(parks), water=len(water), names=len(names), landmarks=len(lands))
js = "// generated by prep_real_map.py from OpenStreetMap exports (ODbL, (c) OpenStreetMap contributors)\nwindow.REAL_MAP = " + json.dumps(out, separators=(",", ":"), ensure_ascii=False) + ";\n"
open(DST, "w").write(js)
print(out["stats"], "axis", axis and {k: axis[k] for k in ("sep", "s0", "len")}, "bytes", len(js))
