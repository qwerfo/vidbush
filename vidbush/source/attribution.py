"""Credits for the description: one line per unique sourced asset that is on screen.

attribution_lines(shotlist) lists shown candidates (selected, or pictures inside a layout) except motion
graphics and AI images, formatted "<title> by <author>, <licence>, <url>".
attribution_block(shotlist) wraps them in a markdown section with summary
lines for AI generated images and motion graphics.
"""
from __future__ import annotations

from ..models import DESIGNED_SOURCES, GENERATED_SOURCES as GENERATED, PHOTO_AI_SOURCES, Candidate, Shot, ShotList, SourceKind


def format_line(c: Candidate) -> str:
    """'<title> by <author>, <licence>, <url>' with empty parts dropped."""
    head = c.title or "Untitled"
    if c.author:
        head = f"{head} by {c.author}"
    parts = [head]
    if c.licence and c.licence != "unknown":
        parts.append(c.licence)
    if c.url.startswith(("http://", "https://")):
        parts.append(c.url)
    return ", ".join(parts)


def _selected(shotlist: ShotList) -> list[Candidate]:
    out = []
    for shot in shotlist.shots:
        c = shot.selected_candidate()
        if c is not None:
            out.append(c)
    return out


def shown_candidates(shotlist: ShotList) -> list[tuple[Shot, Candidate]]:
    """(shot, candidate) for every asset on screen: each shot's selected candidate, then the pictures its
    layout shows (a rendered full frame layout is itself the selection, so its picture is not)."""
    pool: dict[str, Candidate] = {}  # film wide, as the layout renderer looks pictures up: by id, else by path
    for s in shotlist.shots:
        for c in s.candidates:
            pool[c.id] = c
            if c.local_path:
                pool.setdefault(c.local_path, c)
    out: list[tuple[Shot, Candidate]] = []
    for shot in shotlist.shots:
        found = [shot.selected_candidate()]
        if shot.layout is not None and "graphic_dropped" not in shot.flags:
            found += [pool.get(e.picture) for e in shot.layout.elements if e.picture]
        out += [(shot, c) for c in {c.id: c for c in found if c is not None}.values()]
    return out


def attribution_lines(shotlist: ShotList) -> list[str]:
    """Unique credit lines in order of first appearance."""
    seen: set[str] = set()
    lines: list[str] = []
    for _, c in shown_candidates(shotlist):
        if c.source in GENERATED:
            continue
        key = c.url if c.url.startswith("http") else (c.local_path or c.title)
        line = format_line(c)
        if key in seen or line in lines:
            continue
        seen.add(key)
        lines.append(line)
    return lines


def attribution_block(shotlist: ShotList) -> str:
    """Markdown 'Footage and image credits' section."""
    lines = attribution_lines(shotlist)
    selected = _selected(shotlist)
    ai = sum(1 for c in selected if c.source in PHOTO_AI_SOURCES | DESIGNED_SOURCES)  # designed art is AI made too
    motion = sum(1 for c in selected if c.source == SourceKind.motion)
    out = ["## Footage and image credits", ""]
    out += [f"- {ln}" for ln in lines] or ["- No third party footage or images."]
    out += ["", f"AI generated images: {ai} shots"]
    out.append(f"Motion graphics: generated ({motion} shots)" if motion else "Motion graphics: generated")
    return "\n".join(out) + "\n"
