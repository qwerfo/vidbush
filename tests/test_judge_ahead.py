"""First scores and planned stills made while sourcing still runs (judge/ahead.py)."""
from __future__ import annotations

import time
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


def test_a_forced_judge_scores_again_what_sourcing_had_scored(make_ctx: Any, monkeypatch: Any) -> None:
    ctx = make_ctx()
    ctx.save("shotlist", shotlist([shot(0, cands=[cand("shot_000", 1, 1, score=80.0)])]))
    ctx.stage, ctx.extra["forced"] = "sourcing", set()
    monkeypatch.setattr(ahead, "source_ahead", lambda sl, c, force=False: sl)
    stages.stage_sourcing(ctx)
    seen: list[Any] = []

    def judged(sl: Any, c: Any) -> Any:
        seen.append([x.score for s in sl.shots for x in s.candidates])
        return sl
    monkeypatch.setattr(dl, "judge_and_select", judged)
    ctx.stage = "judge"
    stages.stage_judge(ctx)
    ctx.extra["forced"] = {"judge"}
    stages.stage_judge(ctx)
    assert seen == [[80.0], [None]]


def test_a_later_run_does_not_trust_the_scores_an_earlier_one_made_ahead(make_ctx: Any, monkeypatch: Any) -> None:
    """The judge was stopped, its prompt or model changed, and the film resumed without a force."""
    ctx = make_ctx()
    ctx.extra["resumable"] = True
    ctx.save("shotlist", shotlist([shot(0, cands=[cand("shot_000", 1, 1, score=80.0)])]))
    ctx.stage = "sourcing"
    monkeypatch.setattr(ahead, "source_ahead", lambda sl, c, force=False: sl)
    stages.stage_sourcing(ctx)
    seen: list[Any] = []
    monkeypatch.setattr(dl, "judge_and_select", lambda sl, c: seen.append(sl.shots[0].candidates[0].score) or sl)
    ctx.stage = "judge"
    for same_run in (True, False):
        ctx.extra.pop("judged_ahead", None)
        if same_run:
            ctx.extra["judged_ahead"] = object()
        stages.stage_judge(ctx)
    assert seen == [80.0, None]


@pytest.mark.parametrize("wall", [False, True])
def test_a_still_made_ahead_keeps_its_flags_and_one_that_met_a_wall_is_found_again(sourced: Any, wall: bool,
                                                                                   monkeypatch: Any) -> None:
    def seed(s: Any, c: Any) -> None:
        c.seats.reply_cache.take("editor", "brief")  # the first reply of this process
        s.flags.append("real_person_photo_wanted")
        s.candidates.append(cand(s.id, 9, 1, source="ai_image"))
        if wall:
            raise dl.JudgeOutage("all providers failed for judge: down")
    monkeypatch.setattr(dl, "seed_still", seed)
    planned = shot(0, ShotType.ai_image)
    sl, ctx, _ = sourced(lambda c: (80.0, "fits", None), planned)
    s = sl.shots[0]
    assert (s.flags, len(s.candidates)) == (([], 0) if wall else (["real_person_photo_wanted"], 1))
    # the judge stage asks for the same reply again, so the picture on disk is recognised as the one it wants
    assert ctx.seats.reply_cache.take("editor", "brief")[0] == (0 if wall else 1)


def test_a_beat_is_seen_as_one_shot_after_another_sees_it(make_ctx: Any, monkeypatch: Any) -> None:
    """The first shot's best picture is also in the third shot; once the first has its still that picture can be lent."""
    monkeypatch.setattr("vidbush.plan.vocab.AI_OPENING_S", 0.0)

    def still(s: Any, c: Any, **k: Any) -> Any:
        time.sleep(0.3)
        made.append(s.id)
        s.candidates.append(cand(s.id, 9, 9, score=85.0, source="ai_image"))
        return s.candidates[-1]
    monkeypatch.setattr(dl, "add_ai", still)
    monkeypatch.setattr(dl, "_requery", lambda s, c: "requery")
    results = []
    for at_once in (1, 16):
        monkeypatch.setattr(ahead, "RESOLVE_SHOTS", at_once)
        made: list[str] = []
        shots = [shot(0, cands=[cand("shot_000", 1, 1, score=40.0, url="https://x.test/x")]),
                 shot(1, cands=[cand("shot_001", 1, 2, score=30.0, url="https://x.test/z")]),
                 shot(2, cands=[cand("shot_002", 1, 3, score=80.0, url="https://x.test/y"),
                                cand("shot_002", 2, 1, score=60.0, url="https://x.test/x")])]
        for s in shots:
            s.beat_id, s.attempts = "b", 1  # the first search was judged
        results.append((ahead.resolve_all(shots[:2], shots, make_ctx(project_id=f"p{at_once}"), 55.0), sorted(made)))
    assert results[0] == results[1]
    assert results[0][1] == ["shot_000"]
