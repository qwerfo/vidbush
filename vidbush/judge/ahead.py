"""Scheduling of the judge stage: the same picks, spend and notes as one shot after another, with less waiting.

resolve_all(failing, shots, ...)    second searches side by side, each seeing its beat as a serial walk would

Nothing here decides anything about a picture: thresholds, rules and selection stay in director_loop, judge and
classic_rulings.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterator, Sequence

from ..models import Shot

# shots in their second search at once. A shot waits on one thing at a time, so what bounds the work is each
# resource's own limit: searches and downloads (source.registry gates), seats and image providers (providers.base)
RESOLVE_SHOTS = 16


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
