"""Panels over a picture: the panel is as large as what it says so far, and a lone
row that has no clear place is dropped rather than shown on an empty frame."""
from __future__ import annotations

import numpy as np
import pytest

from vidbush.mg.layouts import comp_class, stage
from vidbush.mg.layouts.base import FrameProfile, LayoutJob
from vidbush.mg.layouts.data import GROW_S
from vidbush.mg.layouts.panel import PanelComp, PanelPlan
from vidbush.mg.layouts.timing import Cue
from vidbush.models import Candidate, LayoutElement, LayoutSpec, Narration, Shot, ShotList

from test_layouts_whole import _ctx, _still, _words


def _chart(rows, appear, w=1920, h=1080) -> LayoutJob:
    els = [LayoutElement(role="bar", text=t, anchor="a") for t in rows]
    return LayoutJob(spec=LayoutSpec(kind="chart", elements=els), duration=9.0, width=w, height=h,
                     cues=[Cue(i, a, a + 0.1, a + 0.5, True) for i, a in enumerate(appear)], frame=FrameProfile(letterbox=False))


def test_a_panel_grows_with_its_rows_and_never_shrinks():
    job = _chart(["Alaska: 663", "Texas: 268"], [0.1, 4.0], 960, 540)
    cls = comp_class(job.spec.kind)
    pc = PanelComp(job, lambda j, w, h, p: cls(j, w, h, p), PanelPlan("panel", (60, 60, 380, 220), (0, 0, 1, 1)))
    feet = [pc.foot(t) for t in np.arange(0.0, 9.0, 0.1)]
    assert pc.foot(2.0) < 0.75 * pc.foot(5.0) and pc.foot(5.0) == pytest.approx(1.0, abs=0.01)
    assert all(b >= a - 1e-6 for a, b in zip(feet, feet[1:]))
    assert pc.foot(4.0) == pytest.approx(1.0, abs=0.01) and pc.foot(4.0 - GROW_S - 0.05) == pytest.approx(pc.foot(2.0))


def test_a_lone_row_has_a_small_box_and_large_type():
    one, many = _chart(["Rescued: 338,000 men"], [0.1]), _chart([f"Rescued {i}: 338,000 men" for i in "ABCD"], [0.1] * 4)
    cls = comp_class(one.spec.kind)
    (w1, h1), (w4, h4) = cls.panel_share(one.spec), cls.panel_share(many.spec)
    assert h1 < 0.5 * h4 and w1 <= 0.46

    def label(job, w, h):
        c = cls(job, int(1920 * w), int(1080 * h), True)
        return c.fs(1)
    assert label(one, w1, h1) >= 1.4 * label(many, w4, h4)


def test_a_lone_row_without_a_clear_place_leaves_the_picture(tmp_path, monkeypatch):
    monkeypatch.setattr(stage, "_plan_panel", lambda *a: (None, "no clear place"))
    def run(texts):
        own = Candidate(id="s_pic", source="wikimedia", local_path=_still(tmp_path / "own.png"))
        spec = LayoutSpec(kind="chart", presentation="panel", elements=[
            LayoutElement(role="bar", text=t, anchor=a) for t, a in texts])
        shot = Shot(id="s", beat_id="b", start=0, end=7, duration=7.0, type="image", intent="x", layout=spec,
                    candidates=[own], selected="s_pic")
        stage.render_shot_layouts(ShotList(project_id="p", duration=7, shots=[shot]),
                                  _ctx(tmp_path, Narration(audio_path="", duration=10, words=_words(0.2))))
        return shot
    lone = run([("Alaska: 663", "Alaska")])
    assert lone.selected == "s_pic" and not lone.overlay_path
    pair = run([("Alaska: 663", "Alaska"), ("Texas: 268", "Fort Worth")])
    assert any("shown full frame instead" in n for n in pair.layout_notes)


def test_a_still_panel_costs_no_space_while_it_stands(tmp_path):
    from vidbush.render.mg_python import FrameSink
    frame = np.zeros((90, 160, 4), np.uint8)
    frame[10:60, 10:110] = np.random.default_rng(1).integers(0, 255, (50, 100, 4), np.uint8)
    frame[10:60, 10:110, 3] = 255
    sizes = []
    for n in (5, 90):
        out = tmp_path / f"{n}.mov"
        with FrameSink(out, 160, 90, 30, True, "veryfast") as sink:
            for _ in range(n):
                sink.write(frame)
        sizes.append(out.stat().st_size)
    assert sizes[1] < 1.5 * sizes[0]
