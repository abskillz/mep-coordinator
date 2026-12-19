import pytest

from mepcoord import geometry as g


def close(a, b, tol=1e-6):
    return all(abs(x - y) < tol for x, y in zip(a, b))


L_PATH = [(0, 0), (10000, 0), (10000, 8000)]  # east, then left turn north


def test_chain_orders_shuffled_reversed_lines_from_first_pick():
    segs = [((0, 0), (10000, 0)), ((10000, 8000), (10000, 0))]
    assert g.chain_segments(segs, 0) == [(0, 0), (10000, 0), (10000, 8000)]
    # picking the north line first starts the path there
    assert g.chain_segments(list(reversed(segs)), 0) == [(10000, 8000), (10000, 0), (0, 0)]


def test_chain_joins_small_gaps():
    segs = [((0, 0), (5000, 0)), ((5004, 3), (9000, 0))]
    assert len(g.chain_segments(segs, 0, tol=10)) == 3


@pytest.mark.parametrize("segs,msg", [
    ([((0, 0), (1000, 0)), ((1000, 0), (2000, 0)), ((1000, 0), (1000, 1000))], "junction"),
    ([((0, 0), (1000, 0)), ((1500, 0), (2500, 0))], "not connected"),
    ([((0, 0), (100, 0)), ((100, 0), (100, 100)), ((100, 100), (0, 0))], "closed loop"),
])
def test_chain_errors(segs, msg):
    with pytest.raises(g.PathError) as e:
        g.chain_segments(segs, 0)
    assert msg in str(e.value)


def test_chain_first_line_must_be_at_an_end():
    segs = [((1000, 0), (2000, 0)), ((0, 0), (1000, 0)), ((2000, 0), (3000, 0))]
    with pytest.raises(g.PathError):
        g.chain_segments(segs, 0)


def test_simplify_merges_collinear_pieces():
    pts = [(0, 0), (4000, 0), (10000, 0), (10000, 8000)]
    assert g.simplify(pts) == [(0, 0), (10000, 0), (10000, 8000)]


def test_offset_straight_left_is_positive():
    assert g.offset_polyline([(0, 0), (1000, 0)], 300) == [(0, 300), (1000, 300)]


def test_offset_left_turn_inside_and_outside():
    inside = g.offset_polyline(L_PATH, 500)    # left side = inside of a left turn
    outside = g.offset_polyline(L_PATH, -500)
    assert close(inside[1], (9500, 500))
    assert close(outside[1], (10500, -500))
    assert close(inside[2], (9500, 8000))


def test_offset_right_turn():
    path = [(0, 0), (10000, 0), (10000, -8000)]
    assert close(g.offset_polyline(path, 500)[1], (10500, 500))


def test_offset_45_degree_corner_stays_parallel():
    path = [(0, 0), (1000, 0), (2000, 1000)]
    off = g.offset_polyline(path, 100)
    d0 = g.normalize(g.sub(off[1], off[0]))
    d1 = g.normalize(g.sub(off[2], off[1]))
    assert close(d0, (1, 0))
    assert close(d1, g.normalize((1, 1)))


def test_slope_profile_falls_along_length():
    assert g.slope_profile(L_PATH, 3000, 0.01) == [3000, 2900, 2820]
    assert g.slope_profile(L_PATH, 3000, 0) == [3000.0] * 3


def test_turn_angles():
    assert [round(a) for a in g.turn_angles(L_PATH)] == [90]
