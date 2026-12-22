"""A shot whose graphic was dropped before render is filled in the rulings' order, never empty."""
from __future__ import annotations

from test_classic_rulings import _Ctx, ai, real, shot
from vidbush.mg.renderer import fill_dropped, picture_instead
from vidbush.models import ShotList, ShotType
from vidbush.render.gate import graphic_spans


def test_a_shot_whose_map_was_dropped_is_filled_never_with_junk_never_empty():
    a = shot(0, 0.0, 3.0, [real("shot_000", 1, 1)])
    b = shot(1, 3.0, 3.0, [real("shot_001", 2, 2, score=8.0)], typ=ShotType.motion_graphic)
    b.selected = None
    assert picture_instead(b) is None  # the judge scored it as junk
    sl = ShotList(project_id="t", duration=6.0, shots=[a, b])
    ctx = _Ctx()
    ctx.maybe_load = lambda *k: None
    fill_dropped(sl, ctx)
    assert b.selected == "shot_001_held" and b.selected_candidate().local_path == a.selected_candidate().local_path
    assert graphic_spans(sl, None) == []  # a picture in its place is no graphic


def test_a_dropped_graphic_takes_the_shots_own_real_picture_first_and_its_ai_still_after_a_hold():
    a = shot(0, 20.0, 6.0, [real("shot_000", 1, 1)])
    own = shot(1, 26.0, 3.0, [real("shot_001", 2, 2, score=60.0)], typ=ShotType.motion_graphic)
    still = shot(2, 29.0, 3.0, [ai("shot_002", 1, 3)], typ=ShotType.motion_graphic)
    own.selected = still.selected = None
    own.candidates.append(ai("shot_001", 3, 4))
    sl = ShotList(project_id="t", duration=32.0, shots=[a, own, still])
    ctx = _Ctx()
    ctx.maybe_load = lambda *k: None
    fill_dropped(sl, ctx)
    assert own.selected == "shot_001_local_2" and still.selected == "shot_002_held"
