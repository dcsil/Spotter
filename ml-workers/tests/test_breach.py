from worker.breach import BreachRule, Track, Zone, point_in_polygon

LEFT_HALF = Zone("z", [[0, 0], [0.5, 0], [0.5, 1], [0, 1]])


def inside(track_id=1):
    # Feet at (0.25, 0.5) of a 100x100 frame.
    return Track(track_id, (20, 10, 30, 50), 0.9)


def outside(track_id=1):
    return Track(track_id, (70, 10, 80, 50), 0.9)


def test_point_in_polygon():
    square = [[0, 0], [1, 0], [1, 1], [0, 1]]
    assert point_in_polygon((0.5, 0.5), square)
    assert not point_in_polygon((1.5, 0.5), square)
    triangle = [[0, 0], [1, 0], [0, 1]]
    assert not point_in_polygon((0.9, 0.9), triangle)


def test_feet_not_head_decide_membership():
    # Head inside the zone, feet outside.
    rule = BreachRule([Zone("z", [[0, 0], [1, 0], [1, 0.5], [0, 0.5]])], required_frames=1, hold_s=0)
    assert rule.update([Track(1, (10, 10, 20, 90), 0.9)], 100, 100, 0) == []


def test_feet_on_bottom_edge_are_inside_zone_reaching_edge():
    bottom_half = Zone("z", [[0, 0.5], [1, 0.5], [1, 1], [0, 1]])
    rule = BreachRule([bottom_half], required_frames=1, hold_s=0)
    # Box clipped to the frame: y2 == height.
    assert len(rule.update([Track(1, (40, 60, 60, 100), 0.9)], 100, 100, 0)) == 1


def test_needs_several_frames():
    rule = BreachRule([LEFT_HALF], required_frames=3, hold_s=0)
    assert rule.update([inside()], 100, 100, 0) == []
    assert rule.update([inside()], 100, 100, 0.1) == []
    [breach] = rule.update([inside()], 100, 100, 0.2)
    assert breach.zone == LEFT_HALF and breach.track.id == 1


def test_needs_the_hold_time():
    rule = BreachRule([LEFT_HALF], hold_s=0.4)
    for now in (0, 0.1, 0.2, 0.3):
        assert rule.update([inside()], 100, 100, now) == []
    assert len(rule.update([inside()], 100, 100, 0.4)) == 1


def test_clipping_the_edge_does_not_alert():
    rule = BreachRule([LEFT_HALF], hold_s=0.4)
    for now in (0, 0.1, 0.2):
        rule.update([inside()], 100, 100, now)
    for now in (0.3, 0.4, 0.5, 0.6):
        assert rule.update([outside()], 100, 100, now) == []


def test_a_dropped_frame_keeps_the_hold():
    rule = BreachRule([LEFT_HALF], hold_s=0.4, gap_s=0.2)
    for now in (0, 0.1, 0.2):
        rule.update([inside()], 100, 100, now)
    rule.update([], 100, 100, 0.3)
    assert len(rule.update([inside()], 100, 100, 0.4)) == 1


def test_leaving_restarts_the_hold():
    rule = BreachRule([LEFT_HALF], hold_s=0.4, gap_s=0.2)
    for now in (0, 0.1, 0.2):
        rule.update([inside()], 100, 100, now)
    rule.update([outside()], 100, 100, 0.5)
    assert rule.update([inside()], 100, 100, 0.6) == []


def test_one_alert_per_track_until_cooldown():
    rule = BreachRule([LEFT_HALF], required_frames=1, hold_s=0, cooldown_s=60)
    assert len(rule.update([inside()], 100, 100, 0)) == 1
    assert rule.update([inside()], 100, 100, 10) == []
    assert len(rule.update([inside()], 100, 100, 61)) == 1


def test_tracks_are_independent():
    rule = BreachRule([LEFT_HALF], required_frames=1, hold_s=0)
    assert {b.track.id for b in rule.update([inside(1), inside(2), outside(3)], 100, 100, 0)} == {1, 2}


def test_cooldown_is_inside_the_api_fold_window():
    # The API folds repeats of a track within 60 s; re-alerting sooner keeps a loiterer to one incident.
    assert BreachRule([LEFT_HALF]).cooldown_s < 60
