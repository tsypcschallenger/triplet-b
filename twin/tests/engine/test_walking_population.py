"""Who walks how: speeds from Weidmann's distribution, lanes with a keep-right bias."""
import random
import statistics

from twin.engine import walking_population as wp
from twin.world.scenario import build_simulation


def test_speeds_follow_weidmann_within_limits():
    rng = random.Random(1)
    speeds = [wp.draw_walking_speed(rng) for _ in range(5000)]
    assert all(wp.MIN_WALK_MS <= s <= wp.MAX_WALK_MS for s in speeds)
    assert abs(statistics.mean(speeds) - wp.WEIDMANN_MEAN_MS) < 0.02
    assert 0.2 < statistics.stdev(speeds) < 0.27  # the cut tails narrow it a little


def test_lanes_keep_right_within_the_walkway():
    rng = random.Random(2)
    lanes = [wp.draw_lane(rng) for _ in range(5000)]
    assert all(-wp.LANE_LIMIT <= lane <= wp.LANE_LIMIT for lane in lanes)
    assert 0.12 < statistics.mean(lanes) < 0.25           # a slight keep-right
    assert sum(lane < 0 for lane in lanes) > 1000          # still plenty on the left


def test_a_lane_goal_moves_the_node_to_the_right_of_the_walking_direction():
    # walking east from (0, 0) to (10, 0): right is south (-y)
    assert wp.lane_goal((10.0, 0.0), (0.0, 0.0), 0.5, 1.6) == (10.0, -0.8)
    assert wp.lane_goal((10.0, 0.0), (0.0, 0.0), -0.5, 1.6) == (10.0, 0.8)
    # walking north: right is east (+x)
    assert wp.lane_goal((0.0, 10.0), (0.0, 0.0), 0.5, 1.6) == (0.8, 10.0)
    assert wp.lane_goal((3.0, 4.0), (3.0, 4.0), 0.5, 1.6) == (3.0, 4.0)  # no direction: the node


def test_people_spread_over_the_sidewalk_without_touching():
    """With their own lanes they use the width instead of walking single file (tools/sidewalk_use.py)."""
    from tools.sidewalk_use import measure
    out = measure(seed=7, seconds=120.0, pedestrians=30)
    assert out["mean_abs_offset_m"] > 0.3   # single file was about 0.2
    assert out["wide_share"] > 0.2
    assert out["min_gap_m"] >= 0.6 - 1e-3   # bodies (0.3 m) never overlap


def test_every_city_pedestrian_has_their_own_speed():
    sim = build_simulation(cars=0, pedestrians=20, runners=0, seed=3)
    speeds = [p.force.desired_speed for p in sim.pedestrians.values()]
    assert len(set(round(s, 3) for s in speeds)) > 15
    assert all(wp.MIN_WALK_MS <= s <= wp.MAX_WALK_MS for s in speeds)


def test_runners_keep_their_running_speed():
    sim = build_simulation(cars=0, pedestrians=6, runners=2, seed=3)
    assert [sim.pedestrians[f"ped{i}"].force.desired_speed for i in range(2)] == [3.0, 3.0]


def test_the_same_seed_gives_the_same_walkers():
    a = build_simulation(cars=0, pedestrians=10, runners=0, seed=9)
    b = build_simulation(cars=0, pedestrians=10, runners=0, seed=9)
    assert [p.force.desired_speed for p in a.pedestrians.values()] == [p.force.desired_speed for p in b.pedestrians.values()]


def test_speeds_do_not_change_the_traffic_of_a_seed(monkeypatch):
    """The population has its own generator: with or without speed draws, the shared generator
    (cars, spawn spots, risks) gives the same city."""
    def layout(sim):
        return ([(c.id, round(c.x, 6), round(c.y, 6)) for c in sim.cars.values()],
                [(p.id, round(p.x, 6), round(p.y, 6)) for p in sim.pedestrians.values()])

    drawn = layout(build_simulation(cars=5, pedestrians=10, runners=0, seed=4))
    import twin.engine.sim as sim_module
    monkeypatch.setattr(sim_module, "draw_walking_speed", lambda rng: 1.4)
    assert layout(build_simulation(cars=5, pedestrians=10, runners=0, seed=4)) == drawn
