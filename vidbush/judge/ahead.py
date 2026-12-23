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
from typing import Any, Callable, Iterator, Optional, Sequence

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
        self.lost_still = False  # a wall came between a still and its verdict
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
        had, flags = len(twin.candidates), len(twin.flags)
        try:
            seed_still(twin, self.ctx)
        except BaseException:
            self.lost_still = True
            raise
        self.asked |= {shot.id, *(c.id for c in twin.candidates[had:])}
        shot.candidates.extend(twin.candidates[had:])
        shot.flags.extend(twin.flags[flags:])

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
    if work.lost_still:  # the judge stage starts that still over: the same replies lead it to the picture on disk
        ctx.seats.reply_cache.replay()
    ctx.extra["judged_ahead"] = work
    return shotlist


# ---------------------------------------------------------------- second searches

class _Step:
    """One failing shot of the walk: how it was before, after its second search, and when each part is over."""

    def __init__(self, shot: Shot, place: int) -> None:
        self.shot, self.place, self.before = shot, place, shot.model_copy(deep=True)
        self.after: Optional[Shot] = None  # None: it made no second search
        self.searched, self.done = threading.Event(), threading.Event()

    def search_over(self) -> None:
        self.after = self.shot.model_copy(deep=True)
        self.searched.set()

    def over(self) -> None:
        self.done.set()
        self.searched.set()


class _Beat(Sequence[Shot]):
    """The other shots of a beat as a serial walk shows them to the shot at place: a later failing one as it was
    before, an earlier one with everything it found.

    An earlier shot is waited for until its second search is over, not until its AI still is made: only real pictures
    are borrowed. The still counts in one case, and is waited for then: a shot's best candidate is not lent, and a
    still can take that place from a real picture another shot of the beat holds as well."""

    def __init__(self, siblings: list[Shot], steps: dict[str, _Step], place: int) -> None:
        self._siblings, self._steps, self._place = siblings, steps, place

    def __iter__(self) -> Iterator[Shot]:
        from .director_loop import REAL_BAR, _ok, _ranked, asset_key, is_real
        seen = []
        for s in self._siblings:
            step = self._steps.get(s.id)
            if step is not None and step.place > self._place:
                s = step.before
            elif step is not None:
                step.searched.wait()
                s = step.after or s
            seen.append(s)
        lent = [{asset_key(c) for c in s.candidates if is_real(c) and _ok(c, s, REAL_BAR)} for s in seen]
        for i, s in enumerate(self._siblings):
            step = self._steps.get(s.id)
            best = {asset_key(c) for c in _ranked(seen[i])[:1]}
            if step is not None and seen[i] is step.after and any(best & keys for j, keys in enumerate(lent) if j != i):
                step.done.wait()
                seen[i] = s
        return iter(seen)

    def __len__(self) -> int:
        return len(self._siblings)

    def __getitem__(self, i: Any) -> Any:
        return list(self)[i]


def resolve_all(failing: list[Shot], shots: list[Shot], ctx: Any, threshold: float) -> dict[str, list[str]]:
    """director_loop._resolve for every failing shot, RESOLVE_SHOTS at once; notes per shot id.

    A shot asks its beat whether another shot holds a real picture it could borrow, and gets the answer of a walk one
    by one (_Beat). The pool starts shots in order, so the one waited for is always running or done."""
    from .director_loop import _beat_siblings, _resolve
    steps = {s.id: _Step(s, i) for i, s in enumerate(failing)}

    def one(shot: Shot) -> list[str]:
        step = steps[shot.id]
        try:
            return _resolve(shot, ctx, threshold, _Beat(_beat_siblings(shots, shot), steps, step.place), step.search_over)
        finally:
            step.over()

    with ThreadPoolExecutor(RESOLVE_SHOTS) as pool:
        return dict(zip(steps, pool.map(one, failing)))
