"""Ground fitting and the Overture mapping, without the network."""
import pytest

from twin.citygen import ground
from twin.citygen.fetch import ground as fetch
from twin.citygen.types import RawGround
from twin.world.spec import GROUND_KINDS

WINDOW = ((-100.0, -100.0), (100.0, -100.0), (100.0, 100.0), (-100.0, 100.0))


def square(x, y, size, kind="park", name=None):
    return RawGround(outline=((x, y), (x + size, y), (x + size, y + size), (x, y + size)), kind=kind, name=name)


@pytest.mark.parametrize("subtype,cls,kind", [
    ("park", "village_green", "park"), ("managed", "grass", "grass"), ("education", "school", "institutional"),
    ("residential", "residential", "residential"), ("developed", "commercial", "commercial"),
    ("developed", "retail", "commercial"), ("pedestrian", "plaza", "other"), ("horticulture", "flowerbed", "park"),
    ("agriculture", None, "farmland"), ("resource_extraction", None, "industrial"), ("aboriginal", None, None),
    ("something_new", None, "other"), (None, None, None),
])
def test_land_use_mapping(subtype, cls, kind):
    assert fetch.kind_of_land_use(subtype, cls) == kind


def test_land_cover_land_and_water_mapping():
    assert [fetch.kind_of_land_cover(s) for s in ("forest", "crop", "grass", "barren", "urban", "snow", "x")] == \
        ["wood", "farmland", "grass", "sand", None, None, None]
    assert fetch.kind_of_land("shrub", "scrub") == "grass" and fetch.kind_of_land("land", "land") is None
    assert fetch.kind_of_land("physical", "mountain_range") is None
    assert fetch.kind_of_water("river", "river") == "water" and fetch.kind_of_water("physical", "bay") == "water"
    assert fetch.kind_of_water("pool", None) is None


def test_every_mapped_kind_is_a_ground_kind():
    mapped = {*fetch.LAND_USE_CLASS.values(), *fetch.LAND_USE_SUBTYPE.values(), *fetch.LAND_COVER_SUBTYPE.values(),
              *fetch.LAND_SUBTYPE.values()} - {None}
    assert mapped <= set(GROUND_KINDS)


def test_a_water_line_becomes_a_strip():
    from shapely.geometry import LineString
    (strip,) = fetch.polygons_of(LineString([(0, 0), (100, 0)]), 4.0)
    assert strip.area == pytest.approx(400.0)
    assert fetch.polygons_of(None) == []


def test_pieces_are_clipped_to_the_window_and_a_margin():
    (area,) = ground.fit([square(50, -50, 500)], WINDOW)
    xs = [x for x, _ in area.outline]
    assert max(xs) == pytest.approx(100 + ground.CLIP_MARGIN_M, abs=0.2) and min(xs) == pytest.approx(50, abs=0.2)


def test_pieces_outside_tiny_or_degenerate_are_dropped():
    raw = [square(500, 500, 100), square(0, 0, 5), RawGround(outline=((0, 0), (1, 1)), kind="park")]
    assert ground.fit(raw, WINDOW) == ()


def test_an_invalid_bow_tie_is_repaired_not_lost():
    bow = RawGround(outline=((0, 0), (40, 40), (40, 0), (0, 40)), kind="grass")
    areas = ground.fit([bow], WINDOW)
    assert areas and all(a.kind == "grass" for a in areas)


def test_duplicates_are_dropped_and_the_same_outline_of_two_kinds_is_kept():
    a = square(0, 0, 30)
    assert len(ground.fit([a, a], WINDOW)) == 1
    assert len(ground.fit([a, square(0, 0, 30, kind="water")], WINDOW)) == 2


def test_background_kinds_come_first_and_water_last():
    raw = [square(0, 0, 30, "water"), square(0, 0, 30, "park"), square(0, 0, 30, "residential"),
           square(0, 0, 30, "wood"), square(0, 0, 30, "farmland"), square(0, 0, 30, "industrial")]
    kinds = [a.kind for a in ground.fit(raw, WINDOW)]
    assert kinds == ["residential", "industrial", "farmland", "wood", "park", "water"]


def test_the_order_does_not_depend_on_the_input_order():
    raw = [square(i * 40 - 90, 0, 30 + i, k) for i, k in enumerate(["park", "park", "grass", "water", "park"])]
    assert ground.fit(raw, WINDOW) == ground.fit(list(reversed(raw)), WINDOW)


def test_holes_are_dropped_and_the_lake_in_the_park_shows_by_order():
    # a park outline with a lake drawn separately: the park is whole, the water is later in the order
    areas = ground.fit([square(-50, -50, 100, "water"), square(-80, -80, 160, "park")], WINDOW)
    assert [a.kind for a in areas] == ["park", "water"]
    assert all(len(a.outline) == 4 for a in areas)


def test_the_point_count_is_capped_by_simplifying_harder():
    import math
    ring = tuple((90 * math.cos(t) + 3 * math.cos(97 * t), 90 * math.sin(t) + 3 * math.sin(97 * t))
                 for t in (i * 2 * math.pi / 40000 for i in range(40000)))
    areas = ground.fit([RawGround(outline=ring, kind="park")], WINDOW)
    assert areas and sum(len(a.outline) for a in areas) <= ground.MAX_POINTS


def test_the_name_is_kept():
    (a,) = ground.fit([square(0, 0, 30, name="Parc")], WINDOW)
    assert a.name == "Parc"
