"""A city package: a built city saved as plain JSON, so it loads again without the network.

One folder per city under the city directory (TWIN_CITY_DIR, outside the read-only Python package):

    <city dir>/<slug>/world.json     the WorldSpec: streets, signals, buildings, stations, drains, zones, geo origin
    <city dir>/<slug>/meta.json      what it was built from and when, and its attribution (small, read by GET /cities)

The format carries a version; a package from another version is refused rather than half read.
Only plain JSON values are kept: a street's attributes that are not (an OSM LineString, say) are dropped,
since every engine edge is straight and needs only the values the engine reads.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import networkx as nx

from twin.engine.buildings import Building
from twin.engine.stations import Station
from twin.world.spec import Drain, GeoOrigin, GroundArea, WorldSpec, ZoneArea

FORMAT_VERSION = 1
CITY_DIR_ENV = "TWIN_CITY_DIR"
WORLD_FILE = "world.json"
META_FILE = "meta.json"
_SLUG = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,119}$")


class PackageError(ValueError):
    """A city package that is missing, from another format version, or not a package at all."""


def city_dir() -> Path:
    """Where city packages live: TWIN_CITY_DIR, else a folder in the working directory."""
    return Path(os.environ.get(CITY_DIR_ENV) or "cities")


def check_slug(slug: str) -> str:
    """A slug names a folder: refuse anything that could reach outside the city directory."""
    if not _SLUG.match(slug) or ".." in slug:
        raise PackageError(f"not a city slug: {slug!r}")
    return slug


# ---- the graph --------------------------------------------------------------------------------

def _plain(value: Any) -> bool:
    if value is None or isinstance(value, (bool, int, float, str)):
        return True
    if isinstance(value, (list, tuple)):
        return all(_plain(v) for v in value)
    return False


def _attrs(data: dict) -> dict:
    return {k: (list(v) if isinstance(v, tuple) else v) for k, v in data.items() if _plain(v)}


def graph_to_dict(graph: nx.MultiDiGraph) -> dict:
    return {
        "graph": _attrs(graph.graph),
        "nodes": [{"id": n, **_attrs(d)} for n, d in graph.nodes(data=True)],
        "edges": [{"u": u, "v": v, "key": k, **_attrs(d)} for u, v, k, d in graph.edges(keys=True, data=True)],
    }


def graph_from_dict(data: dict) -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph(**data["graph"])
    for node in data["nodes"]:
        attrs = dict(node)
        graph.add_node(attrs.pop("id"), **attrs)
    for edge in data["edges"]:
        attrs = dict(edge)
        graph.add_edge(attrs.pop("u"), attrs.pop("v"), key=attrs.pop("key"), **attrs)
    return graph


# ---- the rest of the world --------------------------------------------------------------------

_BUILDING_DETAILS = ("kind", "name", "height_source", "roof_shape", "roof_colour", "facade_colour")


def _building(d: dict) -> Building:
    return Building(id=d["id"], x=d["x"], y=d["y"], width=d["width"], depth=d["depth"], height=d["height"],
                    street=tuple(d["street"]), front=tuple(d["front"]),
                    footprint=tuple(tuple(p) for p in d["footprint"]), **{k: d.get(k) for k in _BUILDING_DETAILS})


def _building_dict(b: Building) -> dict:
    # full precision: rounding moved fronts off their street corridors on a reload
    out = {"id": b.id, "x": b.x, "y": b.y, "width": b.width, "depth": b.depth, "height": b.height,
           "street": list(b.street), "front": list(b.front), "footprint": [list(p) for p in b.footprint]}
    out.update({k: getattr(b, k) for k in _BUILDING_DETAILS if getattr(b, k) is not None})
    return out


def world_to_dict(world: WorldSpec) -> dict:
    return {
        "format": FORMAT_VERSION,
        "name": world.name,
        "graph": graph_to_dict(world.graph),
        "signalised_nodes": None if world.signalised_nodes is None else sorted(world.signalised_nodes),
        "buildings": [_building_dict(b) for b in world.buildings],
        "stations": [{"id": s.id, "kind": s.kind, "label": s.label, "spot_ids": list(s.spot_ids)} for s in world.stations],
        "drains": [{"id": d.id, "street": list(d.street), "centre_s": d.centre_s, "half_length_m": d.half_length_m,
                    "dip_depth_m": d.dip_depth_m, "catchment_m2": d.catchment_m2, "pump_id": d.pump_id} for d in world.drains],
        "zones": [{"id": z.id, "name": z.name, "outline": [list(p) for p in z.outline], "exit": z.exit,
                   "adjacent": list(z.adjacent)} for z in world.zones],
        "geo": None if world.geo is None else {"lat": world.geo.lat, "lon": world.geo.lon, "crs": world.geo.crs},
        "ground": [{"kind": g.kind, "outline": [list(p) for p in g.outline], "name": g.name} for g in world.ground],
        "attribution": world.attribution,
        "meta": world.meta,
    }


def world_from_dict(data: dict) -> WorldSpec:
    if data.get("format") != FORMAT_VERSION:
        raise PackageError(f"city package format {data.get('format')!r}, this Twin reads {FORMAT_VERSION}")
    signals = data["signalised_nodes"]
    geo = data["geo"]
    return WorldSpec(
        name=data["name"],
        graph=graph_from_dict(data["graph"]),
        buildings=tuple(_building(b) for b in data["buildings"]),
        stations=tuple(Station(id=s["id"], kind=s["kind"], label=s["label"], spot_ids=tuple(s["spot_ids"]))
                       for s in data["stations"]),
        drains=tuple(Drain(id=d["id"], street=tuple(d["street"]), centre_s=d["centre_s"], half_length_m=d["half_length_m"],
                           dip_depth_m=d["dip_depth_m"], catchment_m2=d["catchment_m2"], pump_id=d["pump_id"])
                     for d in data["drains"]),
        signalised_nodes=None if signals is None else frozenset(signals),
        zones=tuple(ZoneArea(id=z["id"], name=z["name"], outline=tuple(tuple(p) for p in z["outline"]), exit=z["exit"],
                             adjacent=tuple(z["adjacent"])) for z in data["zones"]),
        ground=tuple(GroundArea(kind=g["kind"], outline=tuple(tuple(p) for p in g["outline"]), name=g.get("name"))
                     for g in data.get("ground", [])),
        geo=None if geo is None else GeoOrigin(lat=geo["lat"], lon=geo["lon"], crs=geo["crs"]),
        attribution=data["attribution"],
        meta=data["meta"],
    )


# ---- files ------------------------------------------------------------------------------------

def _write(path: Path, data: dict) -> None:
    """Write then rename, so a reader never sees half a file."""
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def save(world: WorldSpec, slug: str, root: Path | None = None) -> Path:
    """Save a world as the package `slug`; returns its folder. The meta file is written last: a folder
    without one is a build that did not finish, and `list_packages` skips it."""
    folder = (root or city_dir()) / check_slug(slug)
    folder.mkdir(parents=True, exist_ok=True)
    _write(folder / WORLD_FILE, world_to_dict(world))
    meta = {"format": FORMAT_VERSION, "slug": slug, "name": world.name, "attribution": world.attribution,
            "geo": None if world.geo is None else {"lat": world.geo.lat, "lon": world.geo.lon, "crs": world.geo.crs},
            "counts": {"nodes": world.graph.number_of_nodes(), "edges": world.graph.number_of_edges(),
                       "buildings": len(world.buildings), "stations": len(world.stations), "zones": len(world.zones),
                       "drains": len(world.drains)},
            **{k: v for k, v in world.meta.items() if _plain(v) or isinstance(v, dict)}}
    _write(folder / META_FILE, meta)
    return folder


def load(slug: str, root: Path | None = None) -> WorldSpec:
    path = (root or city_dir()) / check_slug(slug) / WORLD_FILE
    if not path.is_file():
        raise PackageError(f"no city package {slug!r}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise PackageError(f"city package {slug!r} is not valid JSON: {err}") from err
    return world_from_dict(data)


def list_packages(root: Path | None = None) -> list[dict]:
    """The meta of every finished package, by slug."""
    base = root or city_dir()
    if not base.is_dir():
        return []
    out = []
    for folder in sorted(base.iterdir()):
        meta = folder / META_FILE
        if folder.is_dir() and meta.is_file() and _SLUG.match(folder.name):
            try:
                out.append(json.loads(meta.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
    return out
