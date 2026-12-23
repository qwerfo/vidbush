"""First scores and planned stills made while sourcing still runs (judge/ahead.py)."""
from __future__ import annotations

from typing import Any

import pytest

from test_judge_director import cand, shot, shotlist
from vidbush.jobs import pipeline, stages
from vidbush.judge import ahead, judge
from vidbush.judge import director_loop as dl
from vidbush.models import Candidate, ShotType, SourceKind
from vidbush.providers.base import CostCapReached, ProviderError
from vidbush.source import registry


@pytest.fixture
def sourced(make_ctx: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """run(vision, *shots) sources the shots with ready candidates; returns (shotlist, ctx, judge calls)."""
    ctx = make_ctx()
    ctx.stage = "sourcing"
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(dl, "apply_prefilter", lambda cands, settings, log=None: [])
    monkeypatch.setattr(judge, "local_reject", lambda c: None)

    def source_all(sl: Any, c: Any, force: bool = False, on_shot: Any = None) -> Any:
        for s in sl.shots:
            if on_shot is not None and s.candidates:
                on_shot(s, s.candidates)
        return sl
    monkeypatch.setattr(registry, "source_all", source_all)

    def run(score: Any, *shots: Any, follows: bool = True) -> Any:
        def one(s: Any, c: Any, x: Any, *a: Any, **k: Any) -> Any:
            calls.append((c.id, x.stage))
            return score(c)
        monkeypatch.setattr(judge, "score_candidate", one)
        ctx.extra["judge_follows"] = follows
        return ahead.source_ahead(shotlist(list(shots)), ctx), ctx, calls
    return run


def fresh(i: int, *ns: int) -> Any:
    return shot(i, cands=[cand(f"shot_{i:03d}", n, n, score=None) for n in ns])


def test_verdicts_land_on_the_candidates_and_are_booked_on_the_judge(sourced: Any) -> None:
    sl, ctx, calls = sourced(lambda c: (80.0, "fits", None), fresh(0, 1, 2), fresh(1, 3))
    assert [c.score for s in sl.shots for c in s.candidates] == [80.0] * 3
    assert sorted(calls) == sorted((c.id, "judge") for s in sl.shots for c in s.candidates)
    assert ctx.stage == "sourcing"
    dl.judge_and_select(sl, ctx)
    assert len(calls) == 3  # the judge stage asked nothing again


def test_a_refused_picture_is_not_asked_twice_and_a_seat_that_refuses_all_still_stops_the_stage(sourced: Any) -> None:
    def refuse(c: Any) -> Any:
        e = ProviderError("all providers failed for judge: http 400")
        e.refused = True
        raise e
    sl, ctx, calls = sourced(refuse, fresh(0, 1), fresh(1, 2))
    with pytest.raises(ProviderError, match="refused all 2"):
        dl.judge_and_select(sl, ctx)
    assert len(calls) == 2


@pytest.mark.parametrize("wall", [ProviderError("all providers failed for judge: down"), CostCapReached(5.0, 5.0)])
def test_a_wall_met_ahead_stays_quiet_and_leaves_the_rest_to_the_judge_stage(sourced: Any, wall: Any) -> None:
    def score(c: Any) -> Any:
        if c.id.endswith("_2"):
            raise wall
        return 80.0, "fits", None
    sl, ctx, _ = sourced(score, fresh(0, 1, 2))
    first, second = sl.shots[0].candidates
    assert second.score is None and second.judge_reason == ""
    assert second.id not in ctx.extra["judged_ahead"].asked


def test_a_run_that_ends_at_sourcing_judges_nothing(sourced: Any, make_ctx: Any, monkeypatch: Any) -> None:
    _, _, calls = sourced(lambda c: (80.0, "fits", None), fresh(0, 1), follows=False)
    assert calls == []
    ctx, seen = make_ctx(project_id="t2"), {}

    def note(name: str) -> Any:
        def fn(c: Any) -> list[str]:
            seen[name] = c.extra["judge_follows"]
            return []
        return fn
    for until, want in (("sourcing", False), ("judge", True), (None, True)):
        pipeline.run_project(ctx.settings, "t2", {n: note(n) for n in stages.STAGE_FUNCS}, until=until, echo=False,
                             force=["sourcing"])
        assert seen["sourcing"] is want


def test_a_planned_still_is_made_ahead_once_and_a_refused_one_not_again(sourced: Any, monkeypatch: Any) -> None:
    made: list[str] = []

    def add_ai(s: Any, c: Any, **k: Any) -> Any:
        made.append(s.id)
        if s.id == "shot_006":
            raise RuntimeError("prompt refused")
        s.candidates.append(Candidate(id=f"{s.id}_ai_image_1", source=SourceKind.ai_image, media="image", score=85.0,
                                      judge_reason="fits"))
        return s.candidates[-1]
    monkeypatch.setattr(dl, "add_ai", add_ai)
    planned = [shot(i, ShotType.ai_image) for i in (5, 6)]
    sl, ctx, _ = sourced(lambda c: (80.0, "fits", None), fresh(0, 1), *planned)
    assert sorted(made) == ["shot_005", "shot_006"] and sl.shots[1].candidates[0].score == 85.0
    dl._seed_ai([s for s in sl.shots if s.id not in ctx.extra["judged_ahead"].asked], ctx)
    assert len(made) == 2
