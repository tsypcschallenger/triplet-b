"""What a building is: the kind and colour mappings, and the facts a fitted building carries."""
import dataclasses

import pytest
from shapely.geometry import Polygon

from twin.citygen import buildings as fitting
from twin.citygen import kinds
from twin.citygen.types import RawBuilding
from twin.engine.buildings import BUILDING_KINDS, HEIGHT_SOURCES

OUTLINE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
POLY = Polygon(OUTLINE)


@pytest.mark.parametrize("word,kind", [
    ("house", "residential"), ("apartments", "residential"), ("Residential", "residential"), ("dormitory", "residential"),
    ("terrace", "residential"), ("retail", "commercial"), ("office", "commercial"), ("kiosk", "commercial"),
    ("supermarket", "commercial"), ("warehouse", "industrial"), ("factory", "industrial"), ("school", "education"),
    ("kindergarten", "education"), ("MOSQUE", "religious"), ("cathedral", "religious"), ("hospital", "medical"),
    ("clinic", "medical"), ("fire_station", "emergency"), ("police", "emergency"), ("government", "civic"),
    ("library", "civic"), ("post_office", "civic"), ("hotel", "hospitality"), ("parking", "transport"),
    ("garages", "transport"), ("train_station", "transport"), ("transportation", "transport"),
    ("yes", "other"), ("roof", "other"), ("", "other"), (None, "other"), ("zzz", "other"),
])
def test_kind_mapping(word, kind):
    assert kinds.kind_of(word) == kind
    assert kind in BUILDING_KINDS


def test_the_class_wins_when_it_is_known_else_the_subtype():
    assert kinds.specific_kind("apartments", "residential") == "apartments"
    assert kinds.specific_kind("roof", "outbuilding") == "roof"
    assert kinds.specific_kind("roof", "civic") == "civic"
    assert kinds.specific_kind(None, "religious") == "religious"
    assert kinds.specific_kind("roof", None) == "roof"
    assert kinds.specific_kind(None, None) is None


@pytest.mark.parametrize("raw,colour", [
    ("#FFAA00", "#ffaa00"), ("ffaa00", "#ffaa00"), ("#fa0", "#ffaa00"), ("Red", "#ff0000"), ("grey", "#808080"),
    ("reddish", None), ("#12345", None), ("", None), (None, None), (5, None),
])
def test_colour_normalisation(raw, colour):
    assert kinds.normalise_colour(raw) == colour


def test_height_source_for_each_case():
    assert fitting.height_and_source(RawBuilding(OUTLINE, "overture", height_m=17.5, floors=9), POLY) == (17.5, "data")
    h, s = fitting.height_and_source(RawBuilding(OUTLINE, "overture", floors=5), POLY)
    assert (h, s) == (pytest.approx(16.0), "floors")
    h, s = fitting.height_and_source(RawBuilding(OUTLINE, "osm", source_id="way/1"), POLY)
    assert s == "guess" and s in HEIGHT_SOURCES


def test_the_guess_is_stable_and_bounded_by_footprint():
    tiny = Polygon([(0, 0), (6, 0), (6, 6), (0, 6)])
    huge = Polygon([(0, 0), (60, 0), (60, 50), (0, 50)])
    for i in range(60):
        rb = RawBuilding(OUTLINE, "osm", source_id=f"way/{i}")
        assert fitting.height_and_source(rb, tiny)[0] <= 2 * fitting.FLOOR_M
        assert fitting.height_and_source(rb, huge)[0] >= 4 * fitting.FLOOR_M
        assert fitting.height_and_source(rb, huge) == fitting.height_and_source(rb, huge)
        house = fitting.height_and_source(RawBuilding(OUTLINE, "osm", kind="house", source_id=f"way/{i}"), huge)[0]
        assert house <= 2 * fitting.FLOOR_M


def test_a_fitted_building_carries_what_the_data_said():
    from places_graphs import raw_buildings, two_blocks, window_of
    graph = two_blocks()
    base = raw_buildings(graph)[0]
    detailed = dataclasses.replace(base, height_m=12.0, kind="mosque", name="Jemaa", roof_shape="dome",
                                   roof_color="#aabbcc", facade_color="#ffffff")
    (b,) = fitting.fit([detailed], graph, window_of(graph))
    assert (b.kind, b.name, b.height_source, b.height) == ("religious", "Jemaa", "data", 12.0)
    assert (b.roof_shape, b.roof_colour, b.facade_colour) == ("dome", "#aabbcc", "#ffffff")
    plain = dataclasses.replace(base, height_m=None, floors=None, kind=None, name=None)
    (c,) = fitting.fit([plain], graph, window_of(graph))
    assert (c.kind, c.name, c.height_source, c.roof_shape) == ("other", None, "guess", None)


def test_fit_is_the_same_on_every_run():
    from places_graphs import raw_buildings, two_blocks, window_of
    graph = two_blocks()
    raw = raw_buildings(graph)
    assert fitting.fit(raw, graph, window_of(graph)) == fitting.fit(list(reversed(raw)), graph, window_of(graph))
