"""Scheduling of the judge stage: the same picks, spend and notes as one shot after another, with less waiting.

source_ahead(shotlist, ctx, force)  sourcing, with each shot scored as soon as its candidates are ready
resolve_all(failing, shots, ...)    second searches side by side, each seeing its beat as a serial walk would

Nothing here decides anything about a picture: thresholds, rules and selection stay in director_loop, judge and
classic_rulings.
"""
from __future__ import annotations

import copy
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Iterator, Sequence

from ..models import Candidate, Shot, ShotList
from ..providers.base import CheapSeatDown, CostCapReached

# shots in their second search at once. A shot waits on one thing at a time, so what bounds the work is each
# resource's own limit: searches and downloads (source.registry gates), seats and image providers (providers.base)
RESOLVE_SHOTS = 16
SCORE_SHOTS = 2  # shots scored at once while others download: the local prefilter shares the processor with ffmpeg


class JudgeAhead:
    """First scores and planned AI stills made while sourcing still runs.

    A verdict lands on its candidate, so the judge stage finds nothing left to ask. What a seat refused or answered
    unusably is remembered in asked, so it is not asked, and not paid, twice. When no provider answers or a cost cap
    is reached the work ahead stops without a word: the judge stage meets the same wall and reports it."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = copy.copy(ctx)
        self.ctx.stage = "judge"  # spend is booked on the stage it belongs to
        self.asked: set[str] = set()  # candidate ids scored or refused, shot ids whose planned still was tried
        self.refused: list[str] = []
        self._stop = threading.Event()
        self._jobs: list[Any] = []
        self._score, self._stills = ThreadPoolExecutor(SCORE_SHOTS), ThreadPoolExecutor(4)

    def _run(self, pool: ThreadPoolExecutor, fn: Callable[..., None], *args: Any) -> None:
        def job() -> None:
            if self._stop.is_set():
                return
            try:
                fn(*args)
            except (Exception, CostCapReached, CheapSeatDown) as e:  # noqa: BLE001  the judge stage meets it again
                self._stop.set()
                self.ctx.log.info("judging ahead stopped, the judge stage goes on from here", error=str(e)[:200])
        self._jobs.append(pool.submit(job))

    def seed(self, shots: Sequence[Shot]) -> None:
        from .director_loop import AI_TYPES, _ai_tried
        for s in shots:
            if s.type in AI_TYPES and not _ai_tried(s):
                self._run(self._stills, self._still, s)

    def _still(self, shot: Shot) -> None:
        from .director_loop import seed_still
        twin = shot.model_copy(deep=True)
        had = len(twin.candidates)
        seed_still(twin, self.ctx)
        self.asked |= {shot.id, *(c.id for c in twin.candidates[had:])}
        shot.candidates.extend(twin.candidates[had:])

    def sourced(self, shot: Shot, cands: list[Candidate]) -> None:
        self._run(self._score, self._first_scores, shot, cands)

    def _first_scores(self, shot: Shot, cands: list[Candidate]) -> None:
        from .director_loop import _prefilter_and_score
        from .judge import UNUSABLE_REASON
        pairs = [(c, c.model_copy(deep=True)) for c in cands if c.score is None]
        try:
            self.refused += _prefilter_and_score([(shot, twin) for _, twin in pairs], self.ctx, waits=()) or []
        finally:  # an outage part way: what was answered is kept, the rest is asked by the judge stage
            for c, twin in pairs:
                if twin.score is not None or twin.judge_reason == UNUSABLE_REASON:
                    c.flags, c.score, c.judge_reason, c.reject_reason = (twin.flags, twin.score, twin.judge_reason,
                                                                         twin.reject_reason)
                    self.asked.add(c.id)

    def finish(self) -> None:
        for f in self._jobs:
            f.result()

    def close(self) -> None:
        self._stop.set()
        for pool in (self._score, self._stills):
            pool.shutdown(wait=True, cancel_futures=True)


def wanted(ctx: Any) -> bool:
    """The classic judge stage follows in this very run and is not told to start over (it would ask everything again)."""
    from ..plan.live import is_clause, is_clause_classic
    return bool(ctx.extra.get("judge_follows")) and "judge" not in ctx.extra.get("forced", ()) and not (
        is_clause(ctx.profile) or is_clause_classic(ctx.profile))


def source_ahead(shotlist: ShotList, ctx: Any, force: bool = False) -> ShotList:
    """registry.source_all, with the judge stage's first scores made meanwhile when that stage follows."""
    from ..source.registry import source_all
    if not wanted(ctx):
        return source_all(shotlist, ctx, force=force)
    work = JudgeAhead(ctx)
    try:
        work.seed(shotlist.shots)
        shotlist = source_all(shotlist, ctx, force=force, on_shot=work.sourced)
        work.finish()
    finally:  # also when sourcing fails: verdicts and stills made so far are in the reply cache and on disk
        work.close()
    ctx.extra["judged_ahead"] = work
    return shotlist


# ---------------------------------------------------------------- second searches

class _Beat(Sequence[Shot]):
    """The other shots of a beat as a serial walk shows them to shot: an earlier failing one after its second search
    (waited for), a later failing one as it was before any second search."""

    def __init__(self, siblings: list[Shot], earlier: dict[str, threading.Event], before: dict[str, Shot]) -> None:
        self._siblings, self._earlier, self._before = siblings, earlier, before

    def __iter__(self) -> Iterator[Shot]:
        for s in self._siblings:
            if s.id in self._earlier:
                self._earlier[s.id].wait()
            yield self._before.get(s.id, s)

    def __len__(self) -> int:
        return len(self._siblings)

    def __getitem__(self, i: Any) -> Any:
        return list(self)[i]


def resolve_all(failing: list[Shot], shots: list[Shot], ctx: Any, threshold: float) -> dict[str, list[str]]:
    """director_loop._resolve for every failing shot, RESOLVE_SHOTS at once; notes per shot id.

    A shot asks its beat whether another shot holds a real picture it could borrow. Only a second search adds real
    pictures, so waiting for the earlier shots' searches gives every shot the answer of a walk one by one. The pool
    starts shots in order, so the one waited for is always running or done."""
    from .director_loop import _beat_siblings, _resolve
    searched = {s.id: threading.Event() for s in failing}
    order = {s.id: i for i, s in enumerate(failing)}
    before = {s.id: s.model_copy(deep=True) for s in failing}

    def one(shot: Shot) -> list[str]:
        siblings = _beat_siblings(shots, shot)
        failed = [o.id for o in siblings if o.id in order]
        beat = _Beat(siblings, {i: searched[i] for i in failed if order[i] < order[shot.id]},
                     {i: before[i] for i in failed if order[i] > order[shot.id]})
        try:
            return _resolve(shot, ctx, threshold, beat, searched[shot.id].set)
        finally:
            searched[shot.id].set()

    with ThreadPoolExecutor(RESOLVE_SHOTS) as pool:
        return dict(zip(order, pool.map(one, failing)))
