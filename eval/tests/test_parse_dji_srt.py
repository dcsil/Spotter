import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from parse_dji_srt import parse_srt, row_for_frame  # noqa: E402

SRT = """1
00:00:00,000 --> 00:00:00,033
<font size="28">FrameCnt: 1, DiffTime: 33ms
2026-11-03 19:39:28.087
[iso: 530] [shutter: 1/30.0] [fnum: 1.7] [ev: 0] [color_md: default] [focal_len: 24.00] [latitude: 43.599432] [longitude: -79.712058] [rel_alt: 77.000 abs_alt: 211.299] [ct: 4770] </font>

2
00:01:18,411 --> 00:01:18,444
<font size="28">FrameCnt: 2, DiffTime: 33ms
2026-11-03 19:40:46.498
[iso: 510] [focal_len: 24.00] [latitude: 43.599466] [longitude: -79.712024] [rel_alt: 74.900 abs_alt: 209.199] </font>
"""


def test_parses_one_row_per_cue():
    rows = parse_srt(SRT)
    assert [r["frame_cnt"] for r in rows] == [1, 2]
    assert rows[0] == {
        "frame_cnt": 1,
        "t_s": 0.0,
        "lat": 43.599432,
        "lon": -79.712058,
        "rel_alt": 77.0,
        "focal_len": 24.0,
    }
    assert rows[1]["t_s"] == 78.411


def test_row_for_frame():
    rows = parse_srt(SRT)
    assert row_for_frame(rows, 2)["rel_alt"] == 74.9
    assert row_for_frame(rows, 99) is None
