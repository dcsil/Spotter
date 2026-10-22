import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from score import Alert, Label, detection_latency_s, percentile, score, summarize  # noqa: E402

LABEL = Label("a.mp4", "b1", 10.0, 12.0, "z1")


def alert(t, clip="a.mp4", zone="z1", sent=True):
    return Alert(clip, zone, t, 0.1, sent)


def test_window_edges_include_tolerance():
    assert score([LABEL], [alert(8.0)], 60).recall == 1
    assert score([LABEL], [alert(14.0)], 60).recall == 1
    assert score([LABEL], [alert(7.99)], 60).recall == 0
    assert score([LABEL], [alert(14.01)], 60).recall == 0


def test_zone_or_clip_mismatch_is_not_a_match():
    r = score([LABEL], [alert(11, zone="z2"), alert(11, clip="b.mp4")], 60)
    assert r.missed == [LABEL]
    assert len(r.false_alerts) == 2


def test_several_alerts_on_one_label_are_all_true():
    r = score([LABEL], [alert(10), alert(11), alert(12)], 60)
    assert r.recall == 1
    assert r.false_alerts == []


def test_false_alerts_per_10_minutes():
    r = score([LABEL], [alert(11), alert(50), alert(55)], 300)
    assert len(r.false_alerts) == 2
    assert r.false_per_10min == 4


def test_unsent_counted():
    assert score([LABEL], [alert(11, sent=False)], 60).unsent == 1


def test_latency_and_summary():
    assert detection_latency_s("2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00.500000+00:00") == 0.5
    assert percentile([1, 2, 3, 4], 95) == 4
    assert summarize([]) is None
    assert summarize([1, 3, 2])["median"] == 2
