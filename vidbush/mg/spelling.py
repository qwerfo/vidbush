"""Drawn text in its written spelling. A script holds {Leel|Lille}: the voice reads the first, a viewer must see
the second (Script.shown). Anchors stay as spoken, because they are matched to the narration's words."""
from __future__ import annotations

from typing import Any, Mapping

from ..script.parser import SPELLING, _as_shown

_NOT_TEXT = {"via", "art_base", "art_clip", "anchor"}  # payload strings that are never drawn


def shown_of(ctx: Any) -> dict[str, str]:
    """The film's spoken to written spellings ({} when the script has none)."""
    from ..models import Script
    return dict(getattr(ctx.maybe_load("script", Script), "shown", None) or {})


def written(text: str, shown: Mapping[str, str]) -> str:
    return _as_shown(SPELLING.sub(r"\2", text), dict(shown)) if text else text


def written_layout(spec: Any, shown: Mapping[str, str]) -> Any:
    """A copy of a LayoutSpec whose drawn texts are in the written spelling."""
    return spec.model_copy(update={
        "title": written(spec.title, shown),
        "elements": [e.model_copy(update={"text": written(e.text, shown)}) for e in spec.elements]})


def written_motion(spec: Any, shown: Mapping[str, str]) -> Any:
    """A copy of a MotionSpec whose payload texts are in the written spelling."""
    def fix(v: Any) -> Any:
        if isinstance(v, str):
            return written(v, shown)
        if isinstance(v, list):
            return [fix(x) for x in v]
        return {k: x if k in _NOT_TEXT else fix(x) for k, x in v.items()} if isinstance(v, dict) else v
    return spec.model_copy(update={"payload": fix(spec.payload), "source_note": written(spec.source_note, shown)})
