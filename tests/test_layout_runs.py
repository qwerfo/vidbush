"""One panel goes on over the cuts of its run: drawn once, each shot shows its own part, nothing jumps."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from test_layouts_whole import _ctx, _still
from vidbush.audio.sound_plan import plan_effects
from vidbush.mg.layouts import stage
from vidbush.models import Candidate, LayoutElement, LayoutSpec, Narration, Shot, ShotList, Word
from vidbush.render.gate import graphic_spans, short_graphics

SAID = "the first town has ninety people and the second town has four hundred of them living there all winter".split()


def _film(tmp_path, pictures=(True, True, True)):
    words = [Word(text=t, start=0.5 + i * 0.4, end=0.8 + i * 0.4) for i, t in enumerate(SAID)]
    spec = LayoutSpec(kind="table", run="r1", presentation="panel", elements=[
        LayoutElement(role="row", text="First town", value="90", anchor="first town"),
        LayoutElement(role="row", text="Second town", value="400", anchor="second town")])
    shots = []
    for i, (a, b) in enumerate([(0.0, 3.0), (3.0, 5.0), (5.0, 9.0)]):
        own = [Candidate(id=f"p{i}", source="wikimedia", local_path=_still(tmp_path / f"{i}.png"))] if pictures[i] else []
        shots.append(Shot(id=f"s{i}", beat_id="b", start=a, end=b, duration=b - a, type="image", intent="x",
                          layout=spec.model_copy(deep=True), candidates=own, selected=f"p{i}" if own else None))
    nar = Narration(audio_path="", duration=10, words=words)
    ctx = _ctx(tmp_path, nar)
    ctx.settings.path = Path
    return ShotList(project_id="p", duration=9, shots=shots), nar, ctx


def _frames(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 4)


def test_a_run_is_one_panel_in_the_same_place_over_every_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(stage, "underlying_frames", lambda *a, **k: [])
    sl, nar, ctx = _film(tmp_path)
    stage.render_shot_layouts(sl, ctx)
    a, b, c = sl.shots
    assert a.overlay_path and b.overlay_path and c.overlay_path, json.dumps([s.layout_notes for s in sl.shots])
    assert a.layout_at > 0 and b.layout_at == c.layout_at == 0  # it enters once
    fa, fb, fc = (_frames(s.overlay_path) for s in sl.shots)
    assert len(fa) == round((3.0 - a.layout_at) * 10) + 2 and len(fb) == 22  # a part ends two unseen frames past its cut
    for before, after in ((fa[-3], fb[0]), (fb[-3], fc[0])):
        assert before[..., 3].max() > 250 and after[..., 3].max() > 250  # no fade at a cut
        assert np.abs(before[..., 3].astype(int) - after[..., 3]).mean() < 4  # and no jump
    assert short_graphics(sl, ctx.settings) == [] and len(graphic_spans(sl, ctx.settings)) == 3
    assert len({e.t for e in plan_effects(sl, nar, [])[0]}) <= 1


def test_a_run_with_one_bare_shot_is_not_shown_in_any(tmp_path, monkeypatch):
    monkeypatch.setattr(stage, "underlying_frames", lambda *a, **k: [])
    sl, _, ctx = _film(tmp_path, (True, False, True))
    stage.render_shot_layouts(sl, ctx)
    assert not any(s.overlay_path for s in sl.shots)
    assert all("graphic_dropped" in s.flags for s in sl.shots)


def test_a_kind_takes_the_place_it_belongs_in_only_when_that_is_nearly_as_calm():
    from vidbush.mg.layouts.placement import Analysis, choose
    calm = np.full((270, 480), 0.05, np.float32)
    calm[150:, :240] = 0.10  # low left a little busier
    a = dict(size=(500, 250), visible=(0, 0, 1920, 1080), W=1920, H=1080, likes=("lower_left",))
    assert choose([Analysis(detail=calm)], **a).position == "lower_left"
    calm[150:, :240] = 0.9
    assert choose([Analysis(detail=calm)], **a).position != "lower_left"


def test_every_shot_beneath_a_run_is_read(tmp_path, monkeypatch):
    sl, _, ctx = _film(tmp_path)
    read = []
    monkeypatch.setattr(stage, "underlying_frames", lambda shot, *a, **k: read.append(shot.id) or [])
    stage._frames_beneath(sl.shots, [0.5, 5.4], ctx)  # it stands 0.4 s on the last one
    assert read == ["s0", "s1", "s2"]
