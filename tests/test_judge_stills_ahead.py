"""Selection makes the AI stills it asks for side by side (director_loop._select_all): a rehearsal starts
them, the real serial pass takes them. Same picks and the same paid calls as one serial pass."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from test_judge_director import cand, ctx, fake_vision, registry, shot, shotlist  # noqa: F401  fixtures
from vidbush.judge import director_loop as dl
from vidbush.models import Candidate, SourceKind


def _late(*shots: Any) -> list:
    """Shots moved past the opening, where Adam's ruling allows no AI still."""
    for s in shots:
        s.start, s.end = s.start + 20.0, s.end + 20.0
    return list(shots)


def _floor_shots(n: int):
    """n shots whose only candidate is below the floor and whose beat has nothing to lend."""
    return shotlist(_late(*[shot(i, cands=[cand(f"shot_{i:03d}", 1, i + 1, score=40.0)]) for i in range(n)]))


def test_stills_selection_asks_for_are_made_side_by_side_and_once_each(ctx, monkeypatch):
    together = threading.Barrier(2, timeout=10)  # two stills in the making at the same moment, or it breaks
    made: list[str] = []

    def add_ai(s: Any, c: Any, prompt: Any = None) -> Candidate:
        together.wait()
        made.append(s.id)
        still = Candidate(id=f"{s.id}_ai_image_1", source=SourceKind.ai_image, media="image", score=80.0)
        s.candidates.append(still)
        return still

    monkeypatch.setattr(dl, "add_ai", add_ai)
    sl = _floor_shots(2)
    dl._select_all(sl, ctx, 70.0, {})
    assert sorted(made) == ["shot_000", "shot_001"]
    for s in sl.shots:
        assert s.selected == f"{s.id}_ai_image_1" and [c.id for c in s.candidates][-1] == s.selected
        assert not any(c.id.endswith("_ahead") for c in s.candidates), "the rehearsal's stand-in never ships"


def test_a_still_that_fails_in_the_making_falls_back_as_before(ctx, monkeypatch):
    def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("image seat down")

    monkeypatch.setattr(dl, "add_ai", boom)
    sl = _floor_shots(2)
    dl._select_all(sl, ctx, 70.0, {})
    for s in sl.shots:
        assert s.selected == f"{s.id}_local_1" and dl.BELOW_FLOOR_FLAG in s.flags


def _refused_borrow(ctx: Any, monkeypatch: Any):
    """A floor slot whose borrow needs a re-judge and is refused, so selection asks for a still."""
    needy = shot(0, cands=[cand("shot_000", 1, 4, score=20.0)], must_avoid=["people"])
    donor = shot(1, cands=[cand("shot_001", 1, 1, score=90.0), cand("shot_001", 2, 3, score=70.0)])
    base = fake_vision({})
    asked: list[str] = []

    def vision_json(*a: Any, **k: Any) -> dict[str, Any]:
        asked.append(Path(a[4][0]).name)
        out = base(*a, **k)
        return {**out, "score": 15.0} if Path(a[4][0]).name == "sample_image_03.jpg" else out

    monkeypatch.setattr(ctx.seats, "vision_json", vision_json)
    return shotlist(_late(needy, donor)), asked


def test_two_passes_pick_what_one_serial_pass_picks_with_no_judge_call_twice(ctx, monkeypatch, registry):
    serial, asked_serial = _refused_borrow(ctx, monkeypatch)
    dl._select_pass(serial, ctx, 70.0, {}, None)  # the loop as it was: one pass, stills made in place
    n_serial = len(asked_serial)
    ahead, asked = _refused_borrow(ctx, monkeypatch)
    dl._select_all(ahead, ctx, 70.0, {})
    assert asked.count("sample_image_03.jpg") == 1, "the refused borrow is judged once, in the rehearsal"
    assert len(asked) == n_serial
    for a, b in zip(serial.shots, ahead.shots):
        pa, pb = a.selected_candidate(), b.selected_candidate()
        assert (pa.source, pa.score, a.flags, a.type) == (pb.source, pb.score, b.flags, b.type)
        assert [(c.source, c.score) for c in a.candidates] == [(c.source, c.score) for c in b.candidates]
    assert ahead.shots[0].selected_candidate().source == SourceKind.ai_image
