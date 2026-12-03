"""Scheduling only: selection-time AI stills made ahead of the walk, judge calls at the seat's limit. Picks unchanged."""
from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

from test_judge_dedupe import _Ctx, shot, still, vid
from vidbush.judge import ai_prefetch
from vidbush.judge import director_loop as dl
from vidbush.judge import judge
from vidbush.models import Candidate, Shot, ShotList, SourceKind
from vidbush.providers.base import ProviderSpec


class _InfoLog:
    def __init__(self) -> None:
        self.infos: list[tuple[str, dict]] = []
        self.warnings: list[str] = []

    def info(self, msg: str, **f: Any) -> None:
        self.infos.append((msg, f))

    def warn(self, msg: str, **f: Any) -> None:
        self.warnings.append(msg)


def _ai(s: Shot, ctx: Any) -> Candidate:
    """add_ai's effect: one judged take appended (and a flag set by generation), the take returned."""
    s.candidates.append(still(f"{s.id}_ai", 72).model_copy(update={"source": SourceKind.ai_image}))
    s.flags.append("real_person_photo_wanted")
    return s.candidates[-1]


def _same_segment_shots() -> ShotList:
    """Four shots of one scene holding only the same video segment: the walk asks shots 1 to 3 for a still."""
    # after the 15 s opening, where no AI still is allowed
    return ShotList(project_id="t", duration=40.0,
                    shots=[shot(i, "s1", [vid(f"v{i}", 95, 10.0)], start=20.0 + 5 * i) for i in range(4)])


def _walk(sl: ShotList, ctx: Any) -> None:
    with ai_prefetch.prefetching(sl, ctx, 60.0, {}):
        dl._select_all(sl, ctx, 60.0, {})


def _state(sl: ShotList) -> list[tuple]:
    return [(s.selected, s.flags, [c.id for c in s.candidates], s.judge_notes) for s in sl.shots]


def test_dry_walk_predicts_the_shots_that_ask_for_a_still_and_calls_nothing(monkeypatch):
    called: list[str] = []
    monkeypatch.setattr(dl, "add_ai", lambda s, ctx: called.append(s.id))
    sl = _same_segment_shots()
    before = sl.model_dump()
    assert ai_prefetch.predict(sl, _Ctx(), 60.0, {}) == ["shot_001", "shot_002", "shot_003"]
    assert called == [] and sl.model_dump() == before  # no generation, the real shot list untouched


def test_stills_are_made_at_once_and_the_picks_match_the_serial_walk(monkeypatch):
    monkeypatch.setattr(dl, "add_ai", _ai)
    monkeypatch.setattr(ai_prefetch, "predict", lambda *a: [])  # the walk as before: one still after another
    serial = _same_segment_shots()
    _walk(serial, _Ctx())
    monkeypatch.undo()

    gate = threading.Barrier(3, timeout=10)  # passes only when three stills are in flight together

    def parallel_ai(s: Shot, ctx: Any) -> Candidate:
        gate.wait()
        return _ai(s, ctx)

    monkeypatch.setattr(dl, "add_ai", parallel_ai)
    ahead = _same_segment_shots()
    _walk(ahead, _Ctx())
    assert _state(ahead) == _state(serial)
    assert [s.selected for s in ahead.shots] == ["v0", "shot_001_ai", "shot_002_ai", "shot_003_ai"]


def test_a_still_made_ahead_that_the_walk_never_asks_for_is_not_attached(monkeypatch):
    monkeypatch.setattr(dl, "add_ai", _ai)
    real_predict = ai_prefetch.predict
    monkeypatch.setattr(ai_prefetch, "predict", lambda *a: ["shot_000"] + real_predict(*a))
    sl, ctx = _same_segment_shots(), _Ctx()
    ctx.log = _InfoLog()
    _walk(sl, ctx)
    assert [c.id for c in sl.shots[0].candidates] == ["v0"] and sl.shots[0].flags == []
    assert ("AI still made ahead was not asked for, dropped", {"shots": ["shot_000"]}) in ctx.log.infos


def test_a_shot_the_dry_walk_missed_generates_in_the_walk_and_a_failure_raises_where_add_ai_would(monkeypatch):
    def failing(s: Shot, ctx: Any) -> Candidate:
        s.flags.append("real_person_photo_wanted")  # set before the image call, kept when it fails
        raise RuntimeError("image seat down")

    monkeypatch.setattr(dl, "add_ai", failing)
    # shot 1 is neighbour banned by shot 0; the dry walk assumes its still passes, so shot 2 (next scene) looks clear
    sl = ShotList(project_id="t", duration=35.0, shots=[shot(0, "s1", [vid("v0", 95, 10.0)], start=20.0),
                                                        shot(1, "s2", [vid("v1", 95, 10.0)], start=25.0),
                                                        shot(2, "s3", [vid("v2", 95, 10.0)], start=30.0)])
    ctx = _Ctx()
    assert ai_prefetch.predict(sl, ctx, 60.0, {})[0] == "shot_001"
    monkeypatch.setattr(ai_prefetch, "predict", lambda *a: ["shot_001"])  # shot 2 missed by the dry walk
    _walk(sl, ctx)  # the still fails: shot 1 keeps its repeat, which bans shot 2's segment, so shot 2 asks too
    assert [s.selected for s in sl.shots] == ["v0", "v1", "v2"]
    assert ctx.log.warnings.count("AI still for a repeated segment failed") == 2
    assert sl.shots[1].flags[0] == "real_person_photo_wanted"  # the copy's flag reached the shot, as inline


def _spec(limit: int, configured: bool = True) -> ProviderSpec:
    return ProviderSpec(name=f"p{limit}", type="mock" if configured else "openai_compat",
                        options={"max_concurrency": limit})


def test_seat_workers_follow_the_largest_configured_provider_limit():
    seats = SimpleNamespace(providers_for=lambda role: [_spec(8), _spec(6), _spec(20, configured=False)])
    assert judge.seat_workers(SimpleNamespace(seats=seats), "judge") == 8
    assert judge.seat_workers(SimpleNamespace(seats=SimpleNamespace(providers_for=lambda r: [])), "judge") == 6
    assert judge.seat_workers(SimpleNamespace(), "image", 3) == 3  # a test double without seats


def test_score_many_runs_as_many_judge_calls_at_once_as_the_seat_allows(monkeypatch):
    n = 8
    gate = threading.Barrier(n, timeout=10)  # passes only when all eight calls are in flight together

    def score(shot_: Shot, cand: Candidate, ctx: Any, narration: str = "", spoken: str = "") -> Any:
        gate.wait()
        return 70.0, "fine", None

    monkeypatch.setattr(judge, "score_candidate", score)
    monkeypatch.setattr(judge, "narration_by_beat", lambda ctx: {})
    monkeypatch.setattr(judge, "narration_words", lambda ctx: [])
    ctx = SimpleNamespace(seats=SimpleNamespace(providers_for=lambda role: [_spec(n)]), log=_InfoLog())
    pairs = [(shot(i, "s1", []), vid(f"c{i}", 0, 0.0).model_copy(update={"score": None})) for i in range(n)]
    judge.score_many(pairs, ctx)
    assert [c.score for _, c in pairs] == [70.0] * n

