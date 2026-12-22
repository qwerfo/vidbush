"""A small picture is on screen at most SMALL_STILL_MAX_S.

A still with too few pixels to cover the frame (segment.small_still) is shown in its designed frame at a
readable size with a slow push; held longer it reads as a dead stretch. The rest of its shot goes to the
neighbouring shots that can carry it: footage whose file is long enough, or a full size still that stays
under HOLD_MAX_S. Nothing is chosen: no picture enters the film that was not already on screen next to it.
A shot with a graphic over it, or with no neighbour that can carry the excess, keeps its length and is
listed in the notes (the gate and the review see it). Runs at the end of the motion stage, before the mix,
so the sound plan follows the moved cuts; overlay and layout start times of a shot that starts earlier are
moved by the same amount, so every graphic stays on its words.
"""
from __future__ import annotations

from typing import Any, Optional

from ..models import PHOTO_AI_SOURCES, Shot, ShotList, ShotType, SourceKind
from ..plan.vocab import AI_HOLD_MAX_S
from .cache import resolve_media

SMALL_STILL_MAX_S = 4.0
STILL_HOLD_MAX_S = 9.0  # a full size still neighbour never holds longer than this (plan.vocab.HOLD_MAX_S)
EPS = 0.05


def is_small_still(shot: Shot, W: int, H: int) -> bool:
    from .segment import small_still
    c = shot.selected_candidate()
    return bool(c and c.media == "image" and c.width and c.height and small_still(c.width, c.height, W, H))


def _graphic(shot: Shot) -> bool:
    return shot.overlay is not None or shot.layout is not None or shot.type == ShotType.motion_graphic


def spare(shot: Optional[Shot], settings: Any) -> float:
    """Seconds a neighbour can be lengthened by without a held frame, a slowdown or a long static hold."""
    if shot is None or shot.type == ShotType.motion_graphic:
        return 0.0
    c = shot.selected_candidate()
    if c is None or c.source == SourceKind.motion:
        return 0.0
    r = settings.render
    if c.media == "image":
        limit = AI_HOLD_MAX_S if c.source in PHOTO_AI_SOURCES else STILL_HOLD_MAX_S  # an AI still never outstays its ruling
        return 0.0 if is_small_still(shot, r.width, r.height) else max(0.0, limit - shot.duration)
    path = resolve_media(c.local_path, settings)
    if not path.is_file():
        return 0.0
    from .segment import probe_cached
    try:
        total = float(probe_cached(path).get("format", {}).get("duration") or 0.0)
    except Exception:  # noqa: BLE001  unreadable clip: it carries nothing more
        return 0.0
    return max(0.0, total - shot.duration - 0.1)


def _shift_start(shot: Shot, by: float) -> None:
    """Move a shot's start earlier by `by` seconds, keeping its graphics on their absolute times."""
    shot.start = round(shot.start - by, 4)
    shot.duration = round(shot.end - shot.start, 4)
    if shot.overlay is not None:
        shot.overlay.start_at = round(shot.overlay.start_at + by, 4)
    if shot.layout is not None:
        shot.layout_at = round(shot.layout_at + by, 4)


def cap_small_stills(shotlist: ShotList, settings: Any, log: Any = None) -> list[dict[str, Any]]:
    """Shorten every small still over SMALL_STILL_MAX_S by lengthening its neighbours; return the notes."""
    r = settings.render
    shots = shotlist.shots
    notes: list[dict[str, Any]] = []
    for i, s in enumerate(shots):
        if not is_small_still(s, r.width, r.height) or s.duration <= SMALL_STILL_MAX_S + EPS:
            continue
        excess = s.duration - SMALL_STILL_MAX_S
        if _graphic(s):
            notes.append({"shot": s.id, "kept_s": round(s.duration, 2), "why": "a graphic sits on it"})
            continue
        prev = shots[i - 1] if i > 0 else None
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        to_prev = min(excess, spare(prev, settings))
        to_next = min(excess - to_prev, spare(nxt, settings))
        if to_prev > EPS and prev is not None:
            prev.end = round(prev.end + to_prev, 4)
            prev.duration = round(prev.end - prev.start, 4)
            s.start = round(s.start + to_prev, 4)
        if to_next > EPS and nxt is not None:
            _shift_start(nxt, to_next)
            s.end = nxt.start
        s.duration = round(s.end - s.start, 4)
        left = s.duration > SMALL_STILL_MAX_S + EPS
        if s.duration < SMALL_STILL_MAX_S + excess - EPS:
            s.flags = [f for f in s.flags if f != "small_still_capped"] + ["small_still_capped"]
        notes.append({"shot": s.id, "now_s": round(s.duration, 2), "to_previous_s": round(max(to_prev, 0), 2),
                      "to_next_s": round(max(to_next, 0), 2),
                      "why": "no neighbour can carry the rest" if left else "capped"})
    if log is not None and notes:
        log.info("small stills capped", notes=notes)
    return notes
