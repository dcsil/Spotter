from worker.breach import Track, Zone
from worker.crowd import CrowdRule
from worker.sitemap import MapAlignment

LEFT_HALF = Zone("z", [[0, 0], [0.5, 0], [0.5, 1], [0, 1]])


def people(n, x=25):
    # Feet at (x/100, 0.5) of a 100x100 frame.
    return [Track(i, (x - 2, 10, x + 2, 50), 0.8) for i in range(n)]


def test_alerts_after_hold_and_resends_with_latest_count():
    rule = CrowdRule({"z": 2}, hold_s=3, resend_s=30)
    assert rule.update([LEFT_HALF], people(3), 100, 100, 0) == []
    assert rule.update([LEFT_HALF], people(3), 100, 100, 2.9) == []
    [alert] = rule.update([LEFT_HALF], people(3), 100, 100, 3)
    assert len(alert.people) == 3 and alert.capacity == 2
    assert rule.update([LEFT_HALF], people(4), 100, 100, 20) == []
    [again] = rule.update([LEFT_HALF], people(5), 100, 100, 33)
    assert len(again.people) == 5


def test_dropping_to_capacity_resets_the_hold():
    rule = CrowdRule({"z": 2}, hold_s=3)
    rule.update([LEFT_HALF], people(3), 100, 100, 0)
    rule.update([LEFT_HALF], people(2), 100, 100, 2)
    assert rule.update([LEFT_HALF], people(3), 100, 100, 4) == []
    assert len(rule.update([LEFT_HALF], people(3), 100, 100, 7)) == 1


def test_only_people_inside_count_and_zones_without_capacity_are_ignored():
    rule = CrowdRule({"z": 2}, hold_s=0)
    assert rule.update([LEFT_HALF], people(3, x=75), 100, 100, 0) == []
    assert CrowdRule({}, hold_s=0).update([LEFT_HALF], people(9), 100, 100, 0) == []


def test_centre_is_middle_of_the_feet():
    rule = CrowdRule({"z": 1}, hold_s=0)
    [alert] = rule.update([LEFT_HALF], [Track(1, (8, 0, 12, 40), 0.9), Track(2, (28, 0, 32, 60), 0.9)], 100, 100, 0)
    assert alert.centre(100, 100) == (0.2, 0.5)


def test_map_alignment_moves_frame_points_onto_the_map():
    frame = [[0, 0], [1, 0], [1, 1], [0, 1]]
    flipped_half = [[0.5, 0], [0, 0], [0, 0.5], [0.5, 0.5]]
    m = MapAlignment(frame, flipped_half)
    assert m.project((0.5, 0.5)) == [0.25, 0.25]
    assert m.project((0, 0)) == [0.5, 0.0]


def test_no_alignment_in_assignment_means_no_map_point():
    assert MapAlignment.from_assignment({"zones": []}) is None
    assert MapAlignment.from_assignment({"map": {"image": "/maps/x.svg", "frame_points": [], "map_points": []}}) is None


def test_zone_that_leaves_and_returns_waits_for_the_hold_again():
    rule = CrowdRule({"z": 2}, hold_s=3)
    rule.update([LEFT_HALF], people(3), 100, 100, 0)
    rule.update([], people(3), 100, 100, 1)
    assert rule.update([LEFT_HALF], people(3), 100, 100, 5) == []
