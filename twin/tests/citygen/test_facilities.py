"""Emergency stations of a generated city: the real ones get the nearest free bay, a missing kind is placed."""
import math

import pytest

from places_graphs import irregular, raw_buildings, rotated, two_blocks, window_of
from twin.citygen import buildings as fitting
from twin.citygen import facilities
from twin.citygen.types import RawPlace
from twin.city.base import station_actuator_id
from twin.engine.parking import build_parking_spots, spot_world_xy
from twin.engine.stations import STATION_UNIT


def city(graph):
    return graph, fitting.fit(raw_buildings(graph), graph, window_of(graph))


@pytest.mark.parametrize("make", [two_blocks, rotated, irregular])
def test_a_city_without_stations_gets_one_of_each_kind_placed(make):
    graph, built = city(make())
    stations, placed = facilities.place(graph, built, [])
    assert [s.id for s in stations] == ["hospital-1", "police-station-1", "fire-station-1"]
    assert [s.label for s in stations] == ["Hospital 1", "Police station 1", "Fire station 1"]
    assert [p.category for p in placed] == list(STATION_UNIT)
    assert all(p.source == "placed" for p in placed)
    assert len({p.source_id for p in placed}) == 3                     # three different buildings
    bays = [s.spot_ids for s in stations]
    assert all(len(b) == 1 for b in bays) and len({b[0] for b in bays}) == 3
    spots = build_parking_spots(graph)
    assert all(b[0] in spots for b in bays)


def test_a_placed_station_stands_at_its_building_with_the_bay_in_front():
    graph, built = city(irregular())
    stations, placed = facilities.place(graph, built, [])
    spots = build_parking_spots(graph)
    by_id = {b.id: b for b in built}
    for station, place in zip(stations, placed):
        building = by_id[place.source_id]
        assert (place.x, place.y) == building.front
        spot = spots[station.spot_ids[0]]
        assert (min(spot.edge), max(spot.edge)) == building.street
        x, y, _ = spot_world_xy(graph, spot, 0.0)
        assert math.hypot(x - place.x, y - place.y) < 40.0


def test_the_placed_site_serves_the_most_floor_area():
    graph, built = city(irregular())
    _, (hospital, *_) = facilities.place(graph, built, [])
    site = next(b for b in built if b.id == hospital.source_id)

    def served(front):
        return sum(facilities.floor_area(b) for b in built if math.hypot(b.x - front[0], b.y - front[1]) <= facilities.COVER_RADIUS_M)

    parked = {(min(s.edge), max(s.edge)) for s in build_parking_spots(graph).values()}
    candidates = [b for b in built if b.street in parked]
    assert served(site.front) == pytest.approx(max(served(b.front) for b in candidates), rel=1e-6)


def test_real_stations_are_kept_merged_and_numbered():
    graph, built = city(irregular())
    places = [
        RawPlace(x=10.0, y=20.0, category="hospital", name="Charles Nicolle", source="osm", source_id="node/1"),
        RawPlace(x=60.0, y=40.0, category="hospital", source="overture", source_id="ov-1"),   # the same one, mapped twice
        RawPlace(x=210.0, y=60.0, category="hospital", source="overture", source_id="ov-2"),
        RawPlace(x=120.0, y=150.0, category="police_station", name="Police", source="osm", source_id="node/2"),
        RawPlace(x=90.0, y=60.0, category="shop", source="osm", source_id="node/3"),
        RawPlace(x=900.0, y=900.0, category="fire_station", source="osm", source_id="node/4"),   # outside the window
    ]
    stations, placed = facilities.place(graph, built, places, window_of(graph))
    assert [(s.id, s.label) for s in stations] == [
        ("hospital-1", "Charles Nicolle"), ("hospital-2", "Hospital 2"), ("police-station-1", "Police"),
        ("fire-station-1", "Fire station 1")]
    assert [p.category for p in placed] == ["fire_station"]
    assert len({s.spot_ids[0] for s in stations}) == len(stations)


def test_a_real_station_takes_the_free_bay_nearest_it():
    graph, built = city(two_blocks())
    spots = build_parking_spots(graph)
    hospital = RawPlace(x=-15.0, y=50.0, category="hospital", source="osm")
    fire = RawPlace(x=-15.0, y=50.0, category="fire_station", source="osm")   # same place: the next bay
    stations, _ = facilities.place(graph, built, [hospital, fire])

    def gap(spot_id):
        x, y, _ = spot_world_xy(graph, spots[spot_id], 0.0)
        return math.hypot(x + 15.0, y - 50.0)

    ranked = sorted(spots, key=lambda s: (gap(s), s))
    assert stations[0].spot_ids == (ranked[0],) and stations[2].spot_ids == (ranked[1],)


def test_station_ids_read_well_as_actuator_ids():
    assert facilities.station_id("police_station", 2) == "police-station-2"
    assert station_actuator_id(facilities.station_id("fire_station", 1)) == "dispatch-fire-station-1"


def test_placement_is_the_same_every_time():
    graph, built = city(rotated())
    assert facilities.place(graph, built, []) == facilities.place(graph, built, [])
