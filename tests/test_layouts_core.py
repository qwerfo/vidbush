"""V2 layouts core: anchor timing, placement from the picture, panel timing, still motion, matched look."""
from __future__ import annotations

import numpy as np
import pytest

from vidbush.mg.house import MAX_LEAD_S, MIN_LABEL_PX, type_px
from vidbush.mg.layouts import placement as P
from vidbush.mg.layouts.base import FrameProfile, LayoutJob
from vidbush.mg.layouts.panel import NEVER, change_time
from vidbush.mg.layouts.timing import Cue, anchor_span, cue_times, tokens
from vidbush.models import LayoutElement, LayoutKind, LayoutSpec

WORDS = [{"text": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate(
    "If Manhattan were as empty as Alaska, the island would hold about twenty-nine people. Alaska again".split())]


def test_tokens_split_hyphens_and_punctuation():
    assert tokens("Twenty-nine people.") == ["twenty", "nine", "people"]


def test_anchor_found_and_nearest_occurrence_wins():
    assert anchor_span("twenty-nine people", WORDS) == (6.0, 6.9)
    assert anchor_span("Alaska", WORDS, near=7.0)[0] == 7.0
    assert anchor_span("Alaska", WORDS, near=1.0)[0] == 3.0
    assert anchor_span("not said", WORDS) is None


def test_cue_never_earlier_than_lead_before_word_and_relative_to_clip():
    els = [LayoutElement(role="number", text="29 people", anchor="twenty-nine people"),
           LayoutElement(role="label", text="x", anchor="nowhere")]
    cues = cue_times(els, WORDS, 5.0, 9.0)
    assert cues[0].found and cues[0].word == pytest.approx(1.0)
    assert cues[0].word - cues[0].appear <= MAX_LEAD_S + 1e-9
    assert not cues[1].found and cues[1].appear == cues[0].appear  # unspoken: with the first element


def test_type_floor_scales_with_frame():
    assert type_px(10, MIN_LABEL_PX, 1080) == MIN_LABEL_PX
    assert type_px(10, MIN_LABEL_PX, 2160) == 2 * MIN_LABEL_PX


def _analysis(face=None, text=None) -> P.Analysis:
    detail = np.full((270, 480), 0.2, np.float32)
    sal = np.zeros((270, 480), np.float32)
    sal[120:150, 220:260] = 1.0  # subject in the centre
    return P.Analysis([face] if face else [], [text] if text else [], detail, sal)


def test_panel_avoids_faces_and_text_and_varies_from_previous():
    vis = FrameProfile(letterbox=False, captions=False).visible(1920, 1080)
    size = (700, 400)
    face_ul = (0.05, 0.05, 0.25, 0.3)
    pl = P.choose([_analysis(face=face_ul)], size, vis, 1920, 1080)
    assert pl.position != "upper_left" and "covers a face" in pl.reason
    text_ur = (0.7, 0.05, 0.95, 0.2)
    pl2 = P.choose([_analysis(text=text_ur)], size, vis, 1920, 1080, previous=pl.position)
    assert pl2.position not in ("upper_right", pl.position)


def test_no_clear_position_returns_none():
    vis = (0.0, 0.0, 1920.0, 1080.0)
    a = _analysis()
    a.faces = [(0.0, 0.0, 1.0, 1.0)]  # a face filling the frame
    assert P.choose([a], (700, 400), vis, 1920, 1080).position is None


def _job(stages: list[int], words: list[float], dur: float = 10.0) -> LayoutJob:
    els = [LayoutElement(role="row", text=f"r{i}", stage=s) for i, s in enumerate(stages)]
    cues = [Cue(i, w - 0.25, w, w + 0.6, True, s) for i, (w, s) in enumerate(zip(words, stages))]
    return LayoutJob(spec=LayoutSpec(kind="table", elements=els), cues=cues, duration=dur)


def test_dock_after_stage1_read_and_expand_before_stage2():
    j = _job([1, 1, 2], [0.5, 2.0, 6.0])
    dock = change_time(j, "full_then_dock")
    assert dock >= 2.6 and dock <= 10.0 - 0.8 - 2.0
    exp = change_time(j, "panel_then_expand")
    assert exp + 0.8 <= 6.0 - 0.25 + 1e-9
    assert change_time(_job([1], [1.0]), "panel_then_expand") == NEVER


def test_panel_window_ends_with_content_not_at_cut():
    from vidbush.mg.layouts.stage import COMPLETE_MIN_S, OUT_S, SETTLE_S, _panel_window
    j = _job([1, 1], [1.0, 2.0], dur=12.0)
    start, end = _panel_window(j, "panel", 12.0)
    assert start == pytest.approx(0.75) and end == pytest.approx(j.cues[1].appear + SETTLE_S + COMPLETE_MIN_S + OUT_S)


def test_matched_look_moves_toward_target_and_leaves_bw_colour_alone():
    from vidbush.render.look import correction
    dark_blue = (0.25, 0.20, 0.25, 0.40, 0.2)
    target = (0.45, 0.45, 0.44, 0.42, 0.18)
    f = correction(dark_blue, target, 0.6)
    assert "gamma=" in f and "colorchannelmixer" in f
    gam = float(f.split("gamma=")[1].split(",")[0])
    assert gam > 1.0  # brightens a dark source
    bw = correction((0.3, 0.3, 0.3, 0.3, 0.01), target, 0.6)
    assert "colorchannelmixer" not in bw and "saturation" not in bw


def test_still_motion_short_holds_sequence_and_narrow(tmp_path):
    from PIL import Image

    from vidbush.models import Candidate, Shot, StillSequence
    from vidbush.render import stillmotion as sm
    im = Image.new("RGB", (3000, 2000), (60, 70, 80))
    im.paste((240, 240, 240), (2200, 300, 2500, 600))  # one bright detail, upper right
    p = tmp_path / "s.png"
    im.save(p)
    c = Candidate(id="c", source="wikimedia", local_path=str(p), width=3000, height=2000)
    shot = Shot(id="s", beat_id="b", start=0, end=2, duration=2.0, type="image", intent="x")
    kb, why = sm.plan(shot, c, 1920, 1080, 0.12)
    assert "holds" in why and kb["zoom1"] - kb["zoom0"] < 0.03
    shot = shot.model_copy(update={"duration": 6.0, "still_sequence": StillSequence(id="q", step="detail")})
    kb, why = sm.plan(shot, c, 1920, 1080, 0.12)
    assert "detail" in why and kb["x0"] > 0.6 and kb["zoom1"] <= sm.zoom_cap(3000, 2000, 1920, 1080) + 1e-9
    shot = shot.model_copy(update={"still_sequence": None})
    kb, why = sm.plan(shot, c, 1920, 1080, 0.12)
    assert "detail" in why and (kb["x0"] > 0.6 or kb["x1"] > 0.6)
    assert sm.is_narrow(600, 900, 1920, 804) and not sm.is_narrow(1600, 1000, 1920, 804)


def test_rerun_restores_the_shots_own_picture_and_clears_stale_overlay():
    from vidbush.mg.layouts.stage import _reset
    from vidbush.models import Candidate, Shot
    real = Candidate(id="s_pexels_0", source="pexels", local_path="x.jpg")
    lay = Candidate(id="s_layout_1", source="motion", local_path="l.mp4", judge_reason="replaces s_pexels_0")
    shot = Shot(id="s", beat_id="b", start=0, end=4, duration=4, type="image", intent="x", candidates=[real, lay],
                selected="s_layout_1", overlay_path="old.mov", layout_at=1.2, layout_notes=["old"])
    _reset(shot)
    assert shot.selected == "s_pexels_0" and [c.id for c in shot.candidates] == ["s_pexels_0"]
    assert shot.overlay_path == "" and shot.layout_at == 0.0 and shot.layout_notes == []


def test_element_spoken_outside_the_clip_is_not_shown_and_noted():
    late = cue_times([LayoutElement(role="label", text="x", anchor="Alaska again")], WORDS, 0.0, 2.0)
    assert late[0].outside and late[0].appear > 1e8


def test_no_narration_changes_nothing():
    from types import SimpleNamespace

    from vidbush.mg.layouts.stage import render_shot_layouts
    from vidbush.models import Shot, ShotList
    spec = LayoutSpec(kind="chart", elements=[LayoutElement(role="bar", text="a: 1", anchor="a")])
    shot = Shot(id="s", beat_id="b", start=0, end=4, duration=4, type="image", intent="x", layout=spec)
    sl = ShotList(project_id="p", duration=4, shots=[shot])
    warned = []
    ctx = SimpleNamespace(maybe_load=lambda *a: None, log=SimpleNamespace(warn=lambda m, **k: warned.append(m)))
    assert render_shot_layouts(sl, ctx) == {} and shot.layout is spec and warned


def test_analysis_keeps_saliency_and_protect_apart():
    a = P.analyse(np.full((270, 480, 3), 90, np.uint8), ocr=False)
    assert a.protect == [] and a.saliency is not None and a.saliency.shape == (270, 480)


def test_a_late_element_comes_forward_so_the_layout_is_whole_for_three_seconds():
    from types import SimpleNamespace

    from vidbush.mg.house import SETTLE_S
    from vidbush.mg.layouts.stage import COMPLETE_MIN_S, complete_early
    from vidbush.mg.layouts.timing import Cue
    spec = SimpleNamespace(kind=LayoutKind.chart)
    job = SimpleNamespace(duration=6.0, spec=spec, cues=[Cue(0, 0.2, 0.2, 0.6, True), Cue(1, 4.0, 4.0, 4.5, True)])
    complete_early(job)
    assert job.cues[0].appear == 0.2 and job.cues[1].appear == 6.0 - COMPLETE_MIN_S - SETTLE_S
    # several late ones keep their order, one after the other, and count up when they appear, not later
    job = SimpleNamespace(duration=6.0, spec=spec, cues=[Cue(i, w, w, w + 0.4, True) for i, w in enumerate((0.2, 4.6, 3.0, 5.4))])
    complete_early(job)
    a = [c.appear for c in job.cues]
    assert a[0] == 0.2 and a[0] < a[2] < a[1] < a[3] == pytest.approx(6.0 - COMPLETE_MIN_S - SETTLE_S)
    assert all(c.word == pytest.approx(c.appear) for c in job.cues)


def test_a_plain_panel_shows_every_element_in_a_whole_frame():
    from vidbush.mg.layouts import comp_class
    from vidbush.mg.layouts.panel import PanelComp, PanelPlan, large_rect
    els = [LayoutElement(role="bar", text="Coal: 40", anchor="a"), LayoutElement(role="bar", text="Oil: 80", anchor="b", stage=2)]
    job = LayoutJob(spec=LayoutSpec(kind="chart", elements=els), duration=6.0, width=960, height=540,
                    cues=[Cue(i, 0.1, 0.2, 0.5, True, s) for i, s in enumerate((1, 2))], frame=FrameProfile(letterbox=False))
    cls = comp_class(job.spec.kind)
    pc = PanelComp(job, lambda j, w, h, p: cls(j, w, h, p), PanelPlan("panel", (100, 100, 400, 240), (0, 0, 1, 1)))
    assert all(c.appear < NEVER for c in pc.small.job.cues)
    f = pc.render(90)
    mid = f[100 + 120, 100, :3].astype(int), f[100 + 239, 300, :3].astype(int)  # the paper line on a side and the foot
    assert min(int(m.min()) for m in mid) > 150
    # expanding fills the whole frame when there are no bars: no strip of picture under the captions
    assert large_rect(job, True) == (0, 0, 960, 540)


def test_a_panel_never_touches_burned_in_text_and_prefers_the_place_beside_the_subject():
    flat = np.zeros((270, 480), np.float32)
    text = P.Analysis([], [(0.05, 0.08, 0.45, 0.16)], flat, None)
    vis = (0.0, 0.0, 1920.0, 1080.0)
    got = P.choose([text], (1100, 400), vis, 1920, 1080, allowed=("upper_right",))  # over its last letter only
    assert got.position is None and "covers text" in got.reason
    # a panel that would otherwise be lost may cover writing in the picture, but still no face
    sel = dict(allowed=("upper_right",), last=True)
    assert P.choose([text], (1100, 400), vis, 1920, 1080, **sel).position == "upper_right"
    face = P.Analysis([(0.7, 0.1, 0.8, 0.3)], [], flat, None)
    assert P.choose([text, face], (1100, 400), vis, 1920, 1080, **sel).position is None
    framed = P.Analysis([], [], flat, None, protect=[(0.3, 0.1, 0.7, 0.9)])  # a small old photo on a dark ground
    assert P.choose([framed], (640, 200), vis, 1920, 1080, allowed=("lower_left",)).position is None
    assert P.choose([framed], (640, 200), vis, 1920, 1080, allowed=("lower_left",), last=True).position == "lower_left"
    # a subject whose edge reaches into the left third: the calmer left side loses to the clear right side
    sal, detail = flat.copy(), flat.copy()
    sal[60:210, 120:290] = 1.0
    detail[:, 300:] = 0.3
    got = P.choose([P.Analysis([], [], detail, sal)], (620, 600), vis, 1920, 1080, allowed=("left_centre", "right_centre"))
    assert got.position == "right_centre"


def test_a_size_that_is_only_tried_paints_no_background(monkeypatch):
    """Placing a panel tries several sizes; only a drawn frame pays for the ground."""
    from vidbush.mg.layouts import base
    made = []
    monkeypatch.setattr(base.LayoutComp, "make_ground", lambda self: made.append(1) or np.zeros((self.H, self.W, 3), np.uint8))

    class Bare(base.LayoutComp):
        def draw(self, frame, t):
            pass
    from types import SimpleNamespace as NS
    job = NS(spec=None, house=None, fps=30, duration=1.0, height=1080, frame=FrameProfile())
    c = Bare(job, 640, 360, True)
    assert not made
    c.render(0), c.render(1)
    assert made == [1]
