"""Ruling E: a graphic is shown whole or not at all, and a label box is never on screen without its words."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from PIL import Image

from vidbush.mg.layouts import stage
from vidbush.mg.layouts.jobs import make_job
from vidbush.mg.layouts.stage import GRAPHIC_DROPPED, incomplete, legacy_panel, render_shot_layouts
from vidbush.models import (Candidate, LayoutElement, LayoutSpec, MotionKind, MotionSpec, Narration, Shot, ShotList,
                            Word)
from vidbush.render.mg_python import PanelOverlay, build_comp

SENT = "the mole carried most men and the beaches carried the rest home"


def _words(start: float) -> list[Word]:
    return [Word(text=t, start=start + i * 0.3, end=start + i * 0.3 + 0.25) for i, t in enumerate(SENT.split())]


def _ctx(tmp_path, nar: Narration) -> SimpleNamespace:
    warned: list[str] = []
    ctx = SimpleNamespace(
        maybe_load=lambda key, model: nar, brand=None, work=tmp_path,
        profile=SimpleNamespace(letterbox=SimpleNamespace(enabled=False, ratio=2.39),
                                captions=SimpleNamespace(enabled=False)),
        settings=SimpleNamespace(render=SimpleNamespace(width=320, height=180, fps=10)),
        log=SimpleNamespace(warn=lambda m, **k: warned.append(m), info=lambda m, **k: None))
    ctx.warned = warned
    return ctx


def _still(path) -> str:
    Image.new("RGB", (480, 270), (90, 110, 130)).save(path)
    return str(path)


def _chart_shot(tmp_path) -> Shot:
    pic = Candidate(id="s_pic", source="wikimedia", local_path=_still(tmp_path / "p.png"))
    ov = MotionSpec(kind=MotionKind.bar_chart, duration=6.0, background="transparent",
                    payload={"title": "Where the men embarked", "labels": ["Mole", "Beaches"],
                             "series": [{"name": "men", "values": [239000, 99000]}], "units": " men"})
    return Shot(id="s", beat_id="b", start=0, end=6, duration=6.0, type="footage_overlay", intent="x",
                overlay=ov, candidates=[pic], selected="s_pic")


def test_chart_with_no_clear_panel_place_is_shown_full_frame_not_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(stage, "_plan_panel", lambda *a: (None, "no clear position (upper_left covers a face)"))
    shot = _chart_shot(tmp_path)
    ctx = _ctx(tmp_path, Narration(audio_path="", duration=10, words=_words(0.0)))
    render_shot_layouts(ShotList(project_id="p", duration=6, shots=[shot]), ctx)
    assert shot.selected == "s_layout_1" and shot.overlay is None  # the whole chart fills the shot
    assert any("shown full frame instead" in n for n in shot.layout_notes)
    assert GRAPHIC_DROPPED not in shot.flags and not ctx.warned


def test_map_label_not_spoken_in_the_shot_shows_with_the_panel_instead_of_dropping_it():
    ov = MotionSpec(kind=MotionKind.map, duration=4.6, background="transparent", payload={
        "center": [51.0, 1.8], "zoom": 7.0, "markers": [{"lat": 51.03, "lon": 2.38, "label": "Dunkirk"}]})
    shot = Shot(id="s", beat_id="b", start=20.0, end=24.6, duration=4.6, type="footage_overlay", intent="x",
                overlay=ov)
    words = [Word(text="Dunkirk", start=11.0, end=11.4)] + _words(20.5)  # named nine seconds before the shot
    spec = legacy_panel(shot, words)
    assert spec is not None and spec.elements[0].anchor == ""
    assert incomplete(make_job(spec, words, shot.start, shot.duration, {}), shot.duration) == ""
    said = legacy_panel(shot, words + [Word(text="Dunkirk", start=21.0, end=21.4)])
    assert said is not None and said.elements[0].anchor == "Dunkirk"  # named inside: it enters on its word


def test_a_dropped_graphic_is_warned_and_flagged_for_qa(tmp_path):
    spec = LayoutSpec(kind="split_comparison", elements=[
        LayoutElement(role="left", text="Mole", anchor="mole", picture="gone_a"),
        LayoutElement(role="right", text="Beaches", anchor="beaches", picture="gone_b")])
    own = Candidate(id="s_pic", source="wikimedia", local_path=_still(tmp_path / "own.png"))
    shot = Shot(id="s", beat_id="b", start=0, end=6, duration=6.0, type="image", intent="x", layout=spec,
                candidates=[own], selected="s_pic")
    ctx = _ctx(tmp_path, Narration(audio_path="", duration=10, words=_words(0.0)))
    render_shot_layouts(ShotList(project_id="p", duration=6, shots=[shot]), ctx)
    assert shot.selected == "s_pic" and GRAPHIC_DROPPED in shot.flags
    assert "planned graphic not shown" in ctx.warned
    from vidbush.judge.qa import _shot_flags
    assert GRAPHIC_DROPPED in _shot_flags(shot, None, 5.0)


def test_label_box_and_bar_open_and_close_together():
    for e in np.linspace(0, 1, 41):
        wipe, bar = PanelOverlay.opening(e, 0.0)
        assert (wipe > 0.002) == (bar > 0.002) or e == 0
        wipe, bar = PanelOverlay.opening(1.0, e)
        assert (wipe > 0.002) == (bar > 0.002)
    assert PanelOverlay.opening(1.0, 1.0) == (0.0, 0.0)  # gone at the clip's end, never after


def test_label_box_never_shows_without_its_words():
    for kind, pay in [(MotionKind.lower_third, {"title": "Vice-Admiral Bertram Ramsay", "subtitle": "Flag Officer"}),
                      (MotionKind.callout, {"title": "Shallow water, no deep berths"})]:
        spec = MotionSpec(kind=kind, duration=3.0, fps=10, width=640, height=360, background="transparent",
                          payload=pay)
        comp = build_comp(spec, True)
        panel = np.array(comp.pal.rgb("panel"))
        for i in [*range(10), *range(20, 30)]:  # entry and exit (the middle holds still)
            f = comp.render(i).astype(float)  # premultiplied: straighten before reading colours
            opaque = f[..., 3] > 200
            rgb = f[..., :3] * 255 / np.maximum(f[..., 3:], 1)
            box = ((np.abs(rgb - panel).sum(-1) < 40) & opaque).sum()
            words = ((rgb.sum(-1) < 300) & opaque).sum()  # dark type on the light box
            assert box < 200 or words > 20, (kind, i, box, words)


def test_text_overlay_under_3_s_before_the_cut_is_not_shown(tmp_path):
    from vidbush.mg.renderer import _plan
    ov = MotionSpec(kind=MotionKind.lower_third, duration=4.0, start_at=1.5, payload={"title": "Bertram Ramsay"})
    shot = Shot(id="s", beat_id="b", start=0, end=4, duration=4.0, type="footage_overlay", intent="x", overlay=ov)
    ctx = SimpleNamespace(maybe_load=lambda *a: None, log=SimpleNamespace(warn=lambda m, **k: None), settings=None)
    assert _plan(ShotList(project_id="p", duration=4, shots=[shot]), ctx, tmp_path) == []
    assert GRAPHIC_DROPPED in shot.flags and shot.overlay_path == ""
