"""The pedestrian is released early enough to be in the car's lane when the bonnet arrives, on any street width."""
from twin.world import scenarios


def test_the_two_block_crossing_keeps_its_tuned_lead():
    # the two-block crosswalk is 20 m wide; that timing was tuned by hand and wider streets keep it
    for width in (20.0, 25.0):
        assert scenarios.ped_release_lead_s(width) == scenarios.HIT_PED_LEAD_S


def test_a_narrower_crossing_releases_the_pedestrian_later():
    # a real city's 8.7 m crosswalk: releasing 6.4 s ahead has the pedestrian across before the car arrives
    assert 4.0 < scenarios.ped_release_lead_s(8.75) < 5.0
    assert scenarios.ped_release_lead_s(6.0) < scenarios.ped_release_lead_s(8.75) < scenarios.ped_release_lead_s(20.0)
