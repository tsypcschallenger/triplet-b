"""What a building is, worked out from the places standing in it and the land use under it."""
from twin.citygen.enrich import infer_kinds
from twin.citygen.types import RawPlace
from twin.engine.buildings import Building
from twin.world.spec import GroundArea


def _box(id: str, x: float, y: float, size: float = 10.0, **details) -> Building:
    h = size / 2
    return Building.of_outline(id, [(x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h)], 9.0, (1, 2), (x, y - h), **details)


def _kinds(buildings):
    return {b.id: b.kind for b in buildings}


def test_a_place_inside_a_building_gives_its_kind_and_name():
    out = infer_kinds([_box("a", 0, 0), _box("b", 40, 0)],
                      [RawPlace(x=1, y=1, category="worship", name="Mosquee Zitouna"), RawPlace(x=41, y=0, category="shop")])
    assert _kinds(out) == {"a": "religious", "b": "commercial"}
    assert out[0].name == "Mosquee Zitouna" and out[1].name is None


def test_a_point_a_few_metres_off_snaps_to_the_nearest_building_but_does_not_name_it():
    out = infer_kinds([_box("a", 0, 0)], [RawPlace(x=8, y=0, category="school", name="Lycee")])
    assert out[0].kind == "education" and out[0].name is None
    assert infer_kinds([_box("a", 0, 0)], [RawPlace(x=30, y=0, category="school")])[0].kind is None


def test_the_most_telling_kind_wins_when_a_building_holds_several_places():
    out = infer_kinds([_box("a", 0, 0)], [RawPlace(x=0, y=0, category="shop"), RawPlace(x=1, y=1, category="hospital")])
    assert out[0].kind == "medical"


def test_land_use_gives_a_plain_kind_and_the_topmost_area_counts():
    wide = ((-50, -50), (50, -50), (50, 50), (-50, 50))
    ground = (GroundArea("residential", wide), GroundArea("commercial", ((-20, -20), (20, -20), (20, 20), (-20, 20))))
    out = infer_kinds([_box("in", 0, 0), _box("out", 35, 0), _box("far", 200, 0)], [], ground)
    assert _kinds(out) == {"in": "commercial", "out": "residential", "far": None}


def test_a_kind_the_data_gave_is_kept_and_other_is_replaced():
    out = infer_kinds([_box("a", 0, 0, kind="residential"), _box("b", 40, 0, kind="other")],
                      [RawPlace(x=0, y=0, category="hospital"), RawPlace(x=40, y=0, category="hospital")])
    assert _kinds(out) == {"a": "residential", "b": "medical"}


def test_nothing_to_go_on_changes_nothing_and_an_empty_city_is_fine():
    boxes = [_box("a", 0, 0)]
    assert infer_kinds(boxes, [RawPlace(x=0, y=0, category="park")]) == boxes
    assert infer_kinds([], []) == []
