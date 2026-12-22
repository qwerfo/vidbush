"""planner: clause_classic: the clause planner's shots, filled by the classic judge (docs/HYBRID.md).

The clause planner (vidbush/plan) decides the cuts and what each clause wants to show; sourcing fills one pool
per scene. This module turns that shot list into the one director_loop.judge_and_select expects, a brief and a
shortlist per shot, so the classic judge, its fallbacks and the shared rulings (classic_rulings) run unchanged
and every clause ends with a picture. Layouts drawn by code keep the times the plan gave them.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..models import Candidate, LayoutElement, Shot, ShotList, ShotType, Word
from ..plan import edit as E
from ..plan import live as L
from ..plan import vocab as V
from ..plan.emit import drop_layout
from ..shots.ideas import BASE_AVOID, era_avoid
from .judge import is_real, local_reject, narration_words, spoken_in
from .prefilter import apply_prefilter

SHORTLIST = 6  # candidates judged per clause, one vision call each
MAX_OFFERS = 3  # an asset offered to this many clauses of a scene goes behind the others: it can be shown once
NAME_WEIGHT, QUERY_WEIGHT = 3.0, 0.5  # against 1 for a wanted word in the title
SHORT_S = 2.5  # a clause shorter than this joins a neighbour that wants the same picture
SAME_WANT = 0.5  # share of the shorter brief's content words the other brief holds
BACKING = 3  # pictures judged for a full-frame layout, shown only when the layout cannot be drawn
_YEAR = re.compile(r"\b(1[5-9]\d\d|20\d\d)")


def judge_clauses(shotlist: ShotList, ctx: Any) -> ShotList:
    """The judge stage for planner: clause_classic."""
    from .director_loop import _prefilter_and_score, judge_and_select
    for note in merge_short(shotlist) + L.drop_incomplete_layouts(shotlist):  # nobody picks pictures for a layout
        ctx.log.info("clause plan for the classic judge", note=note)
    for s in shotlist.shots:
        write_brief(s)
    shortlist_all(shotlist, ctx)
    shotlist = judge_and_select(shotlist, ctx)
    full = [s for s in shotlist.shots if s.type == ShotType.motion_graphic]
    _prefilter_and_score([(s, c) for s in full for c in s.candidates if c.score is None], ctx)
    for s in shotlist.shots:
        set_background(s)
    return shotlist


# ---------------------------------------------------------------- shots

def _setting(s: Shot) -> list[str]:
    """[place, period, season] the plan gave the clause (plan/emit.py writes the flag)."""
    tag = next((f for f in s.flags if f.startswith("setting:")), "setting:")
    return (tag[len("setting:"):].split("|") + ["", "", ""])[:3]


def same_want(a: Shot, b: Shot) -> bool:
    """Both clauses ask for the same picture: one place and period, and briefs that share most of their words,
    or half as many when both name the same real thing."""
    if _setting(a)[:2] != _setting(b)[:2]:
        return False
    x, y = set(E.content_words(a.intent)), set(E.content_words(b.intent))
    share = len(x & y) / max(1, min(len(x), len(y)))
    same_thing = a.real_thing is not None and b.real_thing is not None and a.real_thing.name == b.real_thing.name
    return share >= (SAME_WANT / 2 if same_thing else SAME_WANT)


def merge_short(sl: ShotList) -> list[str]:
    """A clause under SHORT_S joins the neighbour of its scene that wants the same picture: no flicker, and the
    judge is asked once. A shot with a layout keeps its own cut."""
    out: list[Shot] = []
    notes = []
    for s in sl.shots:
        prev = out[-1] if out else None
        if (prev is not None and prev.scene_id == s.scene_id and prev.layout is None and s.layout is None
                and min(prev.duration, s.duration) < SHORT_S and s.end - prev.start <= V.HOLD_FILL_MAX_S
                and same_want(prev, s)):
            L._merge(prev, s)
            prev.candidates += s.candidates
            prev.queries = list(dict.fromkeys(prev.queries + s.queries))
            notes.append(f"{s.id} joins {prev.id}: they want the same picture")
        else:
            out.append(s)
    for i, s in enumerate(out):
        s.index = i
    sl.shots = out
    return notes


def write_brief(s: Shot) -> None:
    """The judge reads the intent and must_avoid, so the clause's setting goes there; the words spoken over the
    shot reach it by time. must_show already holds the real thing's name."""
    place, period, season = _setting(s)
    where = ", ".join(x for x in (place, period, "" if season == "any" else season) if x)
    if where and where not in s.intent:
        s.intent = f"{s.intent.rstrip('. ')} ({where})"
    year = _YEAR.search(period)
    s.must_avoid = list(dict.fromkeys(s.must_avoid + BASE_AVOID + era_avoid(int(year.group(1)) if year else None)))
    s.ai_prompt = s.ai_prompt or s.intent


# ---------------------------------------------------------------- candidates

def names_wanted(s: Shot, spoken: str) -> set[str]:
    """Words that tell the clause's real thing apart, and the names spoken in it (a first word is not one)."""
    names = {w for t in E._TOKEN.findall(spoken)[1:] if t[0].isupper() for w in E.content_words(t)} - E.KIND_WORDS
    return names | set(E.distinguishing(s.real_thing.name if s.real_thing else ""))


def shortlist_all(sl: ShotList, ctx: Any) -> None:
    """Every shot gets its best SHORTLIST candidates of the whole scene's pool by the wanted words they share, a
    name in the title counting most, the query that found them least (a source answers any query with something).
    Local rejects (resolution, captions, logos) never take a place."""
    words = narration_words(ctx)
    scenes: dict[str, list[Shot]] = {}
    for s in sl.shots:
        scenes.setdefault(s.scene_id, []).append(s)
    with ThreadPoolExecutor(max_workers=L.SCENE_WORKERS) as pool:
        list(pool.map(lambda shots: _shortlist_scene(shots, words, ctx), scenes.values()))


def _shortlist_scene(shots: list[Shot], words: list[Word], ctx: Any) -> None:
    found = {E.asset_key(c): c for s in reversed(shots) for c in reversed(s.candidates)}  # the first find wins
    usable = [c for c in found.values() if not local_reject(c)]  # reads sizes only: before the slow text check
    titles = {E.asset_key(c): set(E.content_words(c.title)) for c in usable}
    held = Counter(w for t in titles.values() for w in t)
    offers: Counter[str] = Counter()

    def rare(found_words: set[str]) -> float:
        """A word most titles hold (the film's region) tells no asset apart; one few hold does."""
        return sum(math.log((1 + len(usable)) / (1 + held[w])) for w in found_words)

    for s in shots:
        spoken = spoken_in(words, s.start, s.end, margin=0.0)
        names = names_wanted(s, spoken)
        want = names | set(E.content_words(f"{s.intent} {spoken}"))

        def rank(c: Candidate) -> tuple[bool, float]:
            key = E.asset_key(c)
            title, query = titles[key], set(E.content_words(c.query))
            score = NAME_WEIGHT * rare(names & title) + rare(want & title) + QUERY_WEIGHT * rare(want & query - title)
            return offers[key] < MAX_OFFERS, score

        ranked = sorted(usable, key=rank, reverse=True)
        limit = BACKING if s.type == ShotType.motion_graphic else SHORTLIST
        kept: list[Candidate] = []
        at = 0
        while len(kept) < limit and at < len(ranked):
            batch = ranked[at:at + limit - len(kept)]
            apply_prefilter(batch, ctx.settings, ctx.log)
            kept += [c for c in batch if not c.reject_reason]
            at += len(batch)
        # as classic: a rejected candidate over none at all
        s.candidates = [c.model_copy(deep=True) for c in kept or ranked[:limit] or s.candidates[:limit]]
        offers.update(E.asset_key(c) for c in kept)


def set_background(s: Shot) -> None:
    """A number or date over footage is drawn over the picture the judge chose. The renderer refuses a generated
    ground, so over an AI still the text is dropped and the still plays plain."""
    pick = s.selected_candidate()
    if s.layout is None or s.layout.kind.value not in V.OVER_PICTURE_KINDS or pick is None:
        return
    if not is_real(pick):
        drop_layout(s, "its picture is generated")
        return
    others = [e for e in s.layout.elements if e.role != "background"]
    first = next((e.anchor for e in others if e.anchor), "")
    s.layout.elements = [LayoutElement(role="background", anchor=first, picture=pick.id), *others]
