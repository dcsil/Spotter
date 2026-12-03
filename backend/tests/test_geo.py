import pytest

from app.events.geo import GeoPoint, InvalidPolygon, area_m2, validate_ring

# About 111 m by 111 m near Toronto.
LAT, LON = 43.65, -79.38
STEP = 0.001


def ring(*offsets: tuple[float, float]) -> list[GeoPoint]:
    return [GeoPoint(latitude=LAT + y * STEP, longitude=LON + x * STEP) for x, y in offsets]


SQUARE = ring((0, 0), (1, 0), (1, 1), (0, 1))


def test_square_is_valid_and_has_the_right_area():
    assert validate_ring(SQUARE) == SQUARE
    assert area_m2(SQUARE) == pytest.approx(111.2 * 111.2 * 0.7237, rel=0.02)


def test_repeated_closing_corner_is_dropped():
    assert validate_ring([*SQUARE, SQUARE[0]]) == SQUARE


def test_triangle_is_valid():
    validate_ring(ring((0, 0), (1, 0), (0, 1)))


def test_concave_shape_is_valid():
    validate_ring(ring((0, 0), (2, 0), (2, 2), (1, 1), (0, 2)))


@pytest.mark.parametrize(
    ("corners", "message"),
    [
        (((0, 0), (1, 0)), "at least 3"),
        (((0, 0), (1, 0), (1, 0), (0, 1)), "same corner"),
        (((0, 0), (1, 1), (2, 2)), "at least 1 square metre"),
        (((0, 0), (0.005, 0), (0, 0.005)), "at least 1 square metre"),
        (((0, 0), (1, 1), (1, 0), (0, 1)), "cross"),  # bow tie
        (((0, 0), (2, 0), (2, 2), (1, -1), (0, 2)), "cross"),
    ],
)
def test_bad_rings_are_rejected(corners, message):
    with pytest.raises(InvalidPolygon, match=message):
        validate_ring(ring(*corners))


def test_a_corner_touching_another_edge_is_rejected():
    with pytest.raises(InvalidPolygon, match="cross"):
        validate_ring(ring((0, 0), (2, 0), (2, 2), (1, 0), (0, 2)))


@pytest.mark.parametrize("bad", [{"latitude": 91, "longitude": 0}, {"latitude": 0, "longitude": 181}])
def test_out_of_range_coordinates_are_rejected(bad):
    with pytest.raises(ValueError):
        GeoPoint(**bad)
