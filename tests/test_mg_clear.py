"""A panel keeps clear of people, heads and named things, not only of the strongest blob."""
from __future__ import annotations

import numpy as np

from vidbush.mg.layouts import detect
from vidbush.mg.layouts import placement as P

VIS = (0.0, 0.0, 1920.0, 1080.0)


def _picture(faces=(), things=()) -> P.Analysis:
    return P.Analysis(list(faces), [], np.zeros((270, 480), np.float32), None, things=list(things))


def test_both_ships_are_protected_not_only_the_strongest():
    two = _picture(things=[(0.05, 0.1, 0.4, 0.4), (0.6, 0.1, 0.95, 0.4)])
    for corner in ("upper_left", "upper_right"):
        got = P.choose([two], (500, 260), VIS, 1920, 1080, allowed=(corner,))
        assert got.position is None and "person or thing" in got.reason
    assert P.choose([two], (500, 260), VIS, 1920, 1080).position.startswith("lower")


def test_the_loose_round_may_brush_a_thing_but_never_a_head():
    body = (0.02, 0.1, 0.42, 0.55)
    size, at = (330, 260), ("upper_left",)
    assert P.choose([_picture(things=[body])], size, VIS, 1920, 1080, allowed=at).position is None
    assert P.choose([_picture(things=[body])], size, VIS, 1920, 1080, allowed=at, most=P.THING_LOOSE).position == "upper_left"
    head = _picture(faces=[(0.1, 0.1, 0.18, 0.25)], things=[body])
    assert P.choose([head], size, VIS, 1920, 1080, allowed=at, most=P.THING_LOOSE).position is None


def test_the_bundled_detectors_load_and_see_nothing_in_a_flat_picture():
    flat = np.full((540, 960, 3), 120, np.uint8)
    assert detect.faces(flat) == []  # None would mean the model file is missing
    assert detect.things(flat) == []
