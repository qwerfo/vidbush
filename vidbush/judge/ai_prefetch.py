"""Selection-time AI stills generated ahead of the selection walk: scheduling only, the picks are unchanged.

director_loop._select_all walks the shots in timeline order, and a shot whose usable candidates all repeat a used
segment (or fail the floor with nothing to borrow) gets a generated still right there (_try_ai), one shot after
another. Run 3 of Alaska spent about 7,500 s of its 10,257 s judge stage on seven such shots, up to three takes
each, while the image seat takes three at once. The walk must stay serial (each pick bans segments for the next),
but a shot's still depends only on that shot: its brief, prompt, judge and checks read the shot's own fields and
never the other shots or the candidates the walk adds to it (borrowed copies).

So, before the walk, a dry walk on a deep copy of the shot list (no provider called: a still asked for is assumed
to be generated and to pass, a borrowed copy that needs a judge is assumed to pass) lists the shots that will ask
for a still. add_ai runs on a deep copy of each of those shots, as many at once as the image seat takes, while the
real walk runs. When the real walk asks for a shot's still (take), it waits for that shot's copy and appends the
takes and any flag the generation set, exactly as add_ai on the shot would have, and add_ai's failure is raised
there as it would have been. A shot the dry walk missed generates inline as before; a still made ahead that the
walk never asks for is never attached (logged). Mispredictions cost generation, never a different pick.
"""
from __future__ import annotations

import contextlib
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import ContextVar
from typing import Any, Iterator, Optional

from ..models import Candidate, Shot, ShotList, ShotType, SourceKind
from ..providers.base import ProviderError
from ..util import NullLogger
from .judge import seat_workers

IMAGE_WORKERS = 3  # stills made at once when the image seat names no max_concurrency (Elevate: 3 at once)
DRY_SCORE = 100.0  # the dry walk assumes a still or a re-judged borrow passes


class _DrySeats:
    """Seats for the dry walk: a judge call passes, any other call fails like a bad answer (never an outage)."""

    def vision_json(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"score": DRY_SCORE, "reason": "dry walk", "rejects": []}

    def llm_json(self, *args: Any, **kwargs: Any) -> Any:
        raise ProviderError("dry walk: no provider is called")


class _DryCtx:
    """The real context with dry seats and a silent log; take() records the shots that ask for a still."""

    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx
        self.seats = _DrySeats()
        self.log = NullLogger()
        self.wanted: list[str] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._ctx, name)


def _dry_still(shot: Shot) -> Candidate:
    return Candidate(id=f"{shot.id}_ai_image_dry", source=SourceKind.ai_image, local_path="", media="image",
                     score=DRY_SCORE)


def predict(shotlist: ShotList, ctx: Any, threshold: float, notes: dict[str, list[str]]) -> list[str]:
    """Ids of the shots the selection walk will ask a still for, in walk order (dry walk on a copy)."""
    from .director_loop import _select_all
    dry, copy = _DryCtx(ctx), shotlist.model_copy(deep=True)
    for s in copy.shots:  # _ensure_usable would generate for an empty shot; the dry walk only stands one in
        if s.type != ShotType.motion_graphic and not s.candidates:
            s.candidates.append(_dry_still(s))
    try:
        _select_all(copy, dry, threshold, {k: list(v) for k, v in notes.items()})
    except Exception as e:  # noqa: BLE001  no prediction: every still is generated in the walk, as before
        ctx.log.warn("dry selection walk failed, AI stills generate in the walk", error=str(e)[:300])
        return []
    return list(dict.fromkeys(dry.wanted))


class _Ahead:
    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self.futures: dict[str, Future] = {}


_CURRENT: ContextVar[Optional[_Ahead]] = ContextVar("ai_prefetch", default=None)


def _generate(copy: Shot, ctx: Any) -> tuple[Shot, int, Optional[Candidate], Optional[BaseException]]:
    from . import director_loop
    before = len(copy.candidates)
    try:
        return copy, before, director_loop.add_ai(copy, ctx), None
    except Exception as e:  # noqa: BLE001  raised in take(), where add_ai would have raised it
        return copy, before, None, e


@contextlib.contextmanager
def prefetching(shotlist: ShotList, ctx: Any, threshold: float, notes: dict[str, list[str]]) -> Iterator[None]:
    """Start the stills the walk will ask for (predict) on copies of their shots; take() hands them over."""
    wanted = predict(shotlist, ctx, threshold, notes)
    if not wanted:
        yield
        return
    shots = {s.id: s for s in shotlist.shots}
    ahead = _Ahead(ctx)
    pool = ThreadPoolExecutor(max_workers=seat_workers(ctx, "image", IMAGE_WORKERS))
    for sid in wanted:  # walk order: the first shot the walk reaches is first in line
        ahead.futures[sid] = pool.submit(_generate, shots[sid].model_copy(deep=True), ctx)
    ctx.log.info("AI stills generated ahead of the selection walk", shots=wanted)
    token = _CURRENT.set(ahead)
    try:
        yield
    finally:
        _CURRENT.reset(token)
        unused = [sid for sid, f in ahead.futures.items() if not f.cancel()]
        pool.shutdown(wait=True)
        if unused:
            ctx.log.info("AI still made ahead was not asked for, dropped", shots=unused)


def take(shot: Shot, ctx: Any) -> Optional[Candidate]:
    """What add_ai(shot, ctx) returns, with the same effect on shot: the result made ahead when there is one."""
    from . import director_loop
    if isinstance(ctx, _DryCtx):
        ctx.wanted.append(shot.id)
        cand = _dry_still(shot)
        shot.candidates.append(cand)
        return cand
    ahead = _CURRENT.get()
    fut = ahead.futures.pop(shot.id, None) if ahead is not None and ahead.ctx is ctx else None
    if fut is None:
        return director_loop.add_ai(shot, ctx)
    copy, before, best, err = fut.result()
    shot.candidates.extend(copy.candidates[before:])
    shot.flags.extend(f for f in copy.flags if f not in shot.flags)
    if err is not None:
        raise err
    return best
