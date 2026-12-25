"""Does each shot show what is being said? A free report on a stored plan (no provider is called).

python -m vidbush.shots.report <project folder> [--replan] [--sheet 60] [--json out.json]

For every shot: the words spoken during it, the planned subject, the sentence that subject came from, and
whether they match. --replan first plans the stored director ideas again with the current code (replan), so a
planner change is measured without paying for new ideas. --sheet prints N shots for marking by eye.

Classes, as shares of screen time:
- right: the subject's own words, or most of its sentence, are spoken during the shot;
- neighbour: the subject belongs to words spoken before or after the shot;
- template: a stand-in with no real subject ("Archival footage of people, 1950s").
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

from ..models import (Brand, DirectorPlan, LayoutSpec, Narration, Project, Script, Shot, ShotList, ShotType, StyleProfile,
                      VisualIdea, Word)
from ..util import NullLogger
from . import ideas as I
from .placing import is_template

RIGHT, NEIGHBOUR, TEMPLATE = "right", "neighbour", "template"
EARLY_S = 0.6  # a subject whose first word starts this soon after the cut away still counts as shown on its words
OWN_SHARE = 0.5  # share of the shot spoken in the subject's own sentence that makes the subject right


def sentences(words: list[Word]) -> list[tuple[float, float, str]]:
    """(start, end, text) of every spoken sentence; a beat change ends one too."""
    out, cur = [], []
    for w, nxt in zip(words, [*words[1:], None]):
        cur.append(w)
        if nxt is None or re.search(r"[.!?][\"')\]]*$", w.text) or nxt.beat_id != w.beat_id:
            out.append((cur[0].start, cur[-1].end, " ".join(x.text for x in cur)))
            cur = []
    return out


def spoken(words: list[Word], start: float, end: float) -> str:
    return " ".join(w.text for w in words if start - 0.05 <= w.start < end - 0.05)


def idea_of_shot(shot: Shot, ideas: list[VisualIdea]) -> Optional[VisualIdea]:
    """The idea a shot was planned from (by intent, its own beat first)."""
    mine = [i for i in ideas if i.intent == shot.intent]
    return min(mine, key=lambda i: i.beat_id != shot.beat_id, default=None)


def rows(sl: ShotList, ideas: list[VisualIdea], words: list[Word], spans: dict[str, tuple[float, float]]) -> list[dict]:
    """One row per shot, see the module text."""
    sents = sentences(words)
    out = []
    for s in sl.shots:
        idea = idea_of_shot(s, ideas)
        t = I.idea_anchor_time(idea, words, spans.get(idea.beat_id, (0.0, 0.0))) if idea is not None else None
        home = next((x for x in sents if t is not None and x[0] - 1e-6 <= t <= x[1] + 1e-6), None)
        shared = max(0.0, min(s.end, home[1]) - max(s.start, home[0])) if home else 0.0
        if is_template(s.intent):
            kind = TEMPLATE
        elif t is not None and (s.start - EARLY_S <= t < s.end or shared >= OWN_SHARE * s.duration):
            kind = RIGHT
        else:
            kind = NEIGHBOUR
        graphic = s.layout.kind.value if s.layout is not None else s.motion.kind.value if s.motion is not None else ""
        out.append({"shot": s.id, "start": round(s.start, 2), "seconds": round(s.duration, 2), "type": s.type.value,
                    "words": spoken(words, s.start, s.end), "subject": s.intent, "graphic": graphic,
                    "from_sentence": home[2] if home else "", "class": kind})
    return out


def shares(table: list[dict], key: str = "class") -> dict[str, float]:
    """Percent of screen time per class."""
    total = sum(r["seconds"] for r in table) or 1.0
    out: dict[str, float] = {}
    for r in table:
        out[r[key]] = out.get(r[key], 0.0) + 100.0 * r["seconds"] / total
    return {k: round(v, 1) for k, v in sorted(out.items())}


def pace(sl: ShotList, until: Optional[float] = None) -> float:
    """Shots per minute (of the first `until` seconds)."""
    end = until or sl.duration
    return round(sum(s.start < end - 1e-6 for s in sl.shots) / end * 60.0, 2) if end else 0.0


def graphic_time(s: Shot, words: list[Word]) -> tuple[str, float]:
    """(what, seconds on screen) of the graphic a shot carries: a layout by its kind, an old map or chart inset, a
    full screen card, or 'text' for a callout, name or title over the picture."""
    from ..mg.inset import INSET_KINDS
    if s.layout is not None:
        from ..mg.layouts.stage import COMPLETE_MIN_S, OUT_S, PANEL_MIN_S, PANEL_READ_S, SETTLE_S
        from ..mg.layouts.timing import anchor_span
        reach = 24.0 if s.layout.run else 0.0  # one that goes on over the cuts is timed by all its words
        spans = [x for e in s.layout.elements if e.anchor and (x := anchor_span(
            e.anchor, words, near=s.start, lo=s.start - 1.0 - reach, hi=s.end + reach)) is not None]
        if s.layout.presentation in (None, "full") or not spans:
            return s.layout.kind.value, s.duration
        first = min(x[0] for x in spans)
        end = max(max(max(x[0] + SETTLE_S + COMPLETE_MIN_S, x[1] + PANEL_READ_S) for x in spans) + OUT_S, first + PANEL_MIN_S,
                  first + 5.4 if s.layout.presentation != "panel" else 0.0)
        return s.layout.kind.value, max(0.0, min(s.end, end) - max(s.start, first - 0.3))
    if s.type == ShotType.motion_graphic:
        return f"card {s.motion.kind.value}" if s.motion is not None else "card", s.duration
    if s.overlay is not None:
        kind = "inset " + s.overlay.kind.value if s.overlay.kind in INSET_KINDS else "text"
        return kind, max(0.0, s.duration - s.overlay.start_at)
    return "", 0.0


def designed(sl: ShotList, words: list[Word]) -> dict[str, float]:
    """Percent of the film with a designed graphic on screen ('designed'), text over a picture apart ('text'),
    and the part of each kind."""
    out: dict[str, float] = {"designed": 0.0}
    for s in sl.shots:
        what, secs = graphic_time(s, words)
        if what:
            share = 100.0 * secs / sl.duration
            out[what] = out.get(what, 0.0) + share
            out["designed"] += share if what != "text" else 0.0
    return {k: round(v, 1) for k, v in out.items()}


def shown(sl: ShotList, words: list[Word]) -> list[tuple[float, float, str, LayoutSpec | None]]:
    """(on, off, kind, layout) of every designed graphic, one that goes on over cuts once; text over a picture apart."""
    out: list[tuple[float, float, str, LayoutSpec | None]] = []
    run = ""
    for s in sl.shots:
        what, secs = graphic_time(s, words)
        if not what or what == "text" or secs <= 0:
            continue
        at = s.start if s.layout is None or s.layout.presentation in (None, "full") else s.start + (s.layout_at or 0.0)
        if s.layout is None and s.overlay is not None:
            at = s.start + s.overlay.start_at
        if s.layout is not None and s.layout.run and s.layout.run == run:
            out[-1] = (out[-1][0], at + secs, what, s.layout)
        else:
            out.append((at, at + secs, what, s.layout))
        run = s.layout.run if s.layout is not None else ""
    return out


def rhythm(sl: ShotList, words: list[Word]) -> dict:
    """How many graphics, how often, and the longest stretch with nothing designed on screen."""
    got = shown(sl, words)
    edges = zip([0.0, *[g[1] for g in got]], [*[g[0] for g in got], sl.duration])
    gap, at = max((b - a, a) for a, b in edges)
    return {"graphics": len(got), "per_minute": round(60.0 * len(got) / sl.duration, 2) if sl.duration else 0.0,
            "longest_gap_s": round(gap, 1), "from_s": round(at, 1)}


# ---------------------------------------------------------------- stored projects

def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load(folder: Path) -> SimpleNamespace:
    """What a finished project stores: script, narration, profile, brand, ideas and shot list."""
    work = folder / "work"
    snap = _json(work / "profile_snapshot.json")
    return SimpleNamespace(folder=folder, project=Project.model_validate(_json(folder / "project.json")),
                           script=Script.model_validate(_json(work / "script.json")),
                           narration=Narration.model_validate(_json(work / "narration.json")),
                           profile=StyleProfile.model_validate(snap["profile"]), brand=Brand.model_validate(snap["brand"]),
                           ideas=DirectorPlan.model_validate(_json(work / "director_plan.json")).ideas,
                           shotlist=ShotList.model_validate(_json(work / "shotlist.json")))


def seat_ideas(ideas: list[VisualIdea], script: Script) -> list[VisualIdea]:
    """The director seat's own ideas in a stored plan: merge_ideas puts them first, in beat order, and starts
    over from the first beat with the code-built ones."""
    order = {b.id: k for k, b in enumerate(script.beats())}
    last, out = -1, []
    for i in ideas:
        k = order.get(i.beat_id, last)
        if k < last:
            break
        last = k
        out.append(i.model_copy(deep=True))
    return out


def replan(film: SimpleNamespace) -> tuple[ShotList, list[VisualIdea]]:
    """The stored ideas and graphic proposals through today's planner: same seed, no provider, nothing written.
    film.not_shown becomes the proposals that are not shown, with the reasons."""
    from . import director as D
    from .propose import Proposed, stored
    film.not_shown = []

    class Log(NullLogger):
        def info(self, msg: str, **fields: Any) -> None:
            film.not_shown += [str(x) for x in fields.get("not_shown") or []]
            film.purposes = fields.get("purposes") or getattr(film, "purposes", {})

    kept = seat_ideas(film.ideas, film.script)
    project = film.project.model_copy(deep=True)
    project.paths.work = ""
    real, asked = D.director_ideas, D.propose
    D.director_ideas = lambda *a, **k: kept
    raw = stored(Path(film.folder) / "work") if getattr(film, "folder", None) else None
    D.propose = lambda *a, **k: raw or Proposed()
    try:
        sl, plan = D.build_shotlist(project, film.script, film.narration, None, film.profile, film.brand,
                                    SimpleNamespace(log=Log()),
                                    random.Random(f"{project.seed}:shotlist"))
    finally:
        D.director_ideas, D.propose = real, asked
    return sl, plan.ideas


def measure(film: SimpleNamespace, again: bool) -> tuple[ShotList, list[dict]]:
    from .director import beat_spans
    sl, ideas = replan(film) if again else (film.shotlist, film.ideas)
    return sl, rows(sl, ideas, film.narration.words, beat_spans(film.script, film.narration))


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="vidbush.shots.report", description="Does each shot show what is being said?")
    ap.add_argument("project", type=Path)
    ap.add_argument("--replan", action="store_true", help="plan the stored ideas again with the current code first")
    ap.add_argument("--sheet", type=int, default=0, help="print only N shots, spread over the film, without classes")
    ap.add_argument("--json", type=Path, help="write every row here")
    a = ap.parse_args(argv)
    film = load(a.project)
    sl, table = measure(film, a.replan)
    if a.json:
        a.json.write_text(json.dumps(table, indent=1, ensure_ascii=False), encoding="utf-8")
    picked = table
    if a.sheet and a.sheet < len(table):
        keep = set(random.Random(1).sample(range(len(table)), a.sheet))
        picked = [r for k, r in enumerate(table) if k in keep]
    for r in picked:
        print(f"{r['shot']}  {r['start']:.1f}s  {r['seconds']:.1f}s  {r['type']}" + ("" if a.sheet else f"  {r['class'].upper()}"))
        print(f"  words:   {r['words']}\n  subject: {r['subject']}")
        if not a.sheet:
            print(f"  from:    {r['from_sentence']}")
    cards = sum(s.duration for s in sl.shots if s.type == ShotType.motion_graphic)
    print(f"\nscreen time {shares(table)}  first 60 s {shares([r for r in table if r['start'] < 60])}  "
          f"cuts per minute {pace(sl)} (first 60 s {pace(sl, 60.0)})  full screen cards {cards:.0f} s")
    print(f"graphics, percent of the film: {designed(sl, film.narration.words)}")
    print(f"rhythm: {rhythm(sl, film.narration.words)}")
    for why in getattr(film, "not_shown", []):
        print(f"  not shown: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
