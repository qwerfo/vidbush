"""Two outlines at one true scale: the areas compare as the places do, and a name without a shape shows nothing."""
from __future__ import annotations

import numpy as np
import pytest

from vidbush.mg.geo import outline_km
from vidbush.mg.layouts import comp_class
from vidbush.mg.layouts.base import LayoutJob
from vidbush.mg.layouts.timing import Cue
from vidbush.models import LayoutElement, LayoutKind, LayoutSpec


def _area(name):
    total = 0.0
    for p in outline_km(name):
        x, y = p[:, 0], p[:, 1]
        total += abs(float(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))) / 2
    return total


@pytest.mark.parametrize("name, km2", [("Texas", 695_000), ("Alaska", 1_600_000), ("France", 549_000), ("Portugal", 90_000), ("Norway", 385_000),
                                       ("the lower 48", 7_800_000)])
def test_outlines_have_their_true_area(name, km2):  # one crosses the date line, one has a far off territory
    assert _area(name) == pytest.approx(km2, rel=0.12)


def _job(over):
    spec = LayoutSpec(kind="shape_compare", presentation="panel", elements=[
        LayoutElement(role="base", text="Spain", anchor="Spain"), LayoutElement(role="over", text=over, anchor=over)])
    cues = [Cue(0, 0.0, 0.2, 0.6, True), Cue(1, 2.0, 2.2, 2.6, True)]
    return LayoutJob(spec=spec, cues=cues, duration=6.0, width=1920, height=1080, fps=30)


def test_the_second_outline_comes_on_its_word_and_an_unknown_name_is_incomplete():
    job = _job("Portugal")
    cls = comp_class(LayoutKind.shape_compare)
    w, h = cls.panel_share(job.spec)
    comp = cls(job, int(1920 * w), int(1080 * h), True)
    assert not job.missing and comp.fits()
    early, late = comp.render(50).astype(int), comp.render(150).astype(int)
    amber = lambda f: int(((f[..., 0] - f[..., 2]) > 70).sum())  # noqa: E731
    assert amber(early) < 0.2 * amber(late)
    job = _job("Atlantis")
    cls(job, 800, 500, True)
    assert "no outline" in job.missing[0]


@pytest.mark.parametrize("name", ["England", "Georgia", "United States", "the USA"])
def test_a_name_whose_shape_would_be_another_place_has_no_outline(name):
    assert outline_km(name) is None


def test_a_smaller_place_rests_wholly_inside_the_larger_one():
    import cv2

    from vidbush.mg.layouts.shapes import rest_place
    assert rest_place("Portugal", "Spain") == (0.0, 0.0)  # the larger one laid on the smaller stays in the middle
    dx, dy = rest_place("France", "Portugal")
    ring = {}
    for name in ("France", "Portugal"):
        box = np.concatenate(outline_km(name))
        ring[name] = [r - (box.min(0) + box.max(0)) / 2 for r in outline_km(name)]
    main = max(ring["France"], key=len).astype(np.float32)
    big = max(ring["Portugal"], key=len) + (dx, dy)
    out = [cv2.pointPolygonTest(main, (float(x), float(y)), True) for x, y in big]
    assert min(out) > -15  # kilometres, the raster's grain
