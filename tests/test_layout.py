import os

import pytest

from mepcoord import layout, section

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "samples", "typical_section.csv")
L_PATH = [(0, 0), (10000, 0), (10000, 8000)]  # east 10 m, left turn, north 8 m
WIDTH = 2400


def by_id(runs):
    return dict((r.service.id, r) for r in runs)


def test_sample_routes_round_the_corner_keeping_order():
    runs, issues = layout.build_runs(L_PATH, WIDTH, section.load_csv(SAMPLE))
    assert not [i for i in issues if i.level == "error"]
    r = by_id(runs)
    assert len(runs) == 9 and all(len(x.points) == 3 for x in runs)

    # SA centreline is 550 from the left wall -> 650 left of centre
    assert r["SA"].points[0] == pytest.approx((0, 650, 3750))
    assert r["SA"].points[1] == pytest.approx((9350, 650, 3750))
    # left wall is the inside of a left turn: SA (near it) turns before LV (far side)
    assert r["SA"].points[1][0] < r["LV"].points[1][0]
    # every service is still inside the corridor on the north leg
    for run in runs:
        assert 10000 - WIDTH / 2 < run.points[2][0] < 10000 + WIDTH / 2


def test_drainage_falls():
    runs, _ = layout.build_runs(L_PATH, WIDTH, section.load_csv(SAMPLE))
    z = [p[2] for p in by_id(runs)["DRN"].points]
    assert z[0] == 3000
    assert z[-1] < z[1] < z[0]


def test_short_leg_too_tight_for_inside_service_is_error():
    path = [(0, 0), (500, 0), (500, 8000)]  # 0.5 m stub before the corner
    runs, issues = layout.build_runs(path, WIDTH, section.load_csv(SAMPLE))
    assert runs == []
    assert any(i.level == "error" and "too short" in i.message for i in issues)


def test_short_leg_warns_before_it_fails():
    path = [(0, 0), (1500, 0), (1500, 8000)]
    _, issues = layout.build_runs(path, WIDTH, section.load_csv(SAMPLE))
    assert any(i.level == "warning" and i.message.startswith("SA:") for i in issues)
