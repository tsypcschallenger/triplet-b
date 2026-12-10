"""Buildings: the footprints standing on the building line behind the sidewalks.

The engine only needs a building's place and size: where it can be reached from the street
(`front`), what it touches (`adjacent_ids`, where a fire spreads) and which street it faces.
A map names its buildings (twin/world/buildings.py generates boxes for the two-block map,
twin/citygen gives a real city's outlines); a Simulation without a list has none, and then
nothing can burn.

A building is a polygon (`footprint`, counter-clockwise or not, without the closing point).
A box given only by centre, width and depth gets its four corners as footprint; for any
footprint, `x, y` is its centroid and `width, depth` the size of its axis-aligned bounding box.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from shapely import STRtree
from shapely.geometry import Polygon

TOUCH_GAP_M = 3.0   # buildings closer than this (wall to wall) are next to each other

Point = tuple[float, float]


# the kinds a viewer styles (what open data calls "apartments", "house", "terrace" is residential, and so on)
BUILDING_KINDS = ("residential", "commercial", "industrial", "civic", "education", "religious", "medical", "emergency",
                  "hospitality", "transport", "other")
# how far to trust a height: measured in the data, worked out from its floors, or guessed from its kind and size
HEIGHT_SOURCES = ("data", "floors", "guess")


@dataclass(frozen=True)
class Building:
    id: str
    x: float                      # footprint centroid, metres
    y: float
    width: float                  # bounding box along x
    depth: float                  # bounding box along y
    height: float
    street: tuple[int, int]       # the street it faces, as node ids (smaller first)
    front: tuple[float, float]    # on its street face, inside the street corridor: where people see it from
    footprint: tuple[Point, ...] = field(default=())   # outline; empty means the box x, y, width, depth
    # what a real building is, when the map data says (a generated city; the two-block map leaves these empty)
    kind: str | None = None            # one of BUILDING_KINDS
    name: str | None = None
    height_source: str | None = None   # HEIGHT_SOURCES: how much to trust `height`
    roof_shape: str | None = None      # e.g. flat, gabled, hipped, dome (the viewers draw what they know)
    roof_colour: str | None = None     # "#rrggbb"
    facade_colour: str | None = None

    def __post_init__(self) -> None:
        if not self.footprint:
            hw, hd = self.width / 2, self.depth / 2
            corners = ((self.x - hw, self.y - hd), (self.x + hw, self.y - hd),
                       (self.x + hw, self.y + hd), (self.x - hw, self.y + hd))
            object.__setattr__(self, "footprint", corners)

    @classmethod
    def of_outline(cls, id: str, outline: list[Point], height: float, street: tuple[int, int],
                   front: tuple[float, float], **details: str | None) -> "Building":
        """A building from its outline: centroid and bounding box are worked out from it. `details`: kind, name,
        height_source, roof_shape, roof_colour, facade_colour."""
        poly = Polygon(outline)
        min_x, min_y, max_x, max_y = poly.bounds
        return cls(id=id, x=poly.centroid.x, y=poly.centroid.y, width=max_x - min_x, depth=max_y - min_y,
                   height=height, street=street, front=front, footprint=tuple((float(x), float(y)) for x, y in outline), **details)

    @property
    def polygon(self) -> Polygon:
        return Polygon(self.footprint)

    def gap_to(self, other: "Building") -> float:
        """Distance between the two footprints (0 when they overlap), wall to wall."""
        return self.polygon.distance(other.polygon)

    def as_dict(self) -> dict:
        out = self._geometry_dict()
        # only what is known: the two-block map's payload stays as it was
        for key in ("kind", "name", "height_source", "roof_shape", "roof_colour", "facade_colour"):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        return out

    def _geometry_dict(self) -> dict:
        return {"id": self.id, "x": round(self.x, 2), "y": round(self.y, 2), "width": round(self.width, 2),
                "depth": round(self.depth, 2), "height": round(self.height, 2), "street": list(self.street),
                "front": [round(self.front[0], 2), round(self.front[1], 2)],
                "footprint": [[round(x, 2), round(y, 2)] for x, y in self.footprint]}


def adjacency(buildings: list[Building], touch_gap_m: float = TOUCH_GAP_M) -> dict[str, tuple[str, ...]]:
    """Building id -> the ids of the buildings next to it (within `touch_gap_m` wall to wall).

    Uses a spatial index, so a real city's thousands of buildings are not all compared with each other."""
    polygons = [b.polygon for b in buildings]
    tree = STRtree(polygons)
    out: dict[str, tuple[str, ...]] = {}
    for i, (a, poly) in enumerate(zip(buildings, polygons)):
        near = tree.query(poly, predicate="dwithin", distance=touch_gap_m)
        out[a.id] = tuple(buildings[j].id for j in sorted(near) if j != i)
    return out
