"""Director: script plus narration timing to a typed, timed ShotList.

Layer one gathers visual ideas per beat from the director seat (validated:
pydantic, map coordinates checked against the gazetteer, chart numbers
checked against fact cards; every call sees the script summary, the previous
two chunks' ideas, the anchors so far and the next beat, see seat.py) merged
with heuristic ideas so every beat has footage and still ideas. Layer two (placing.py) cuts the narration at
its clauses and gives each shot the idea whose words are spoken in it, inside the profile's pacing limits;
without word timings the pacing engine lays typed slots instead and each takes the best unused idea of the
beat at its midpoint. rules.py then
polishes the sequence and times every text overlay to the words it belongs to.
"""
from __future__ import annotations

import random
import re
from pathlib import Path
from typing import Any, Optional

from ..mg import builders as b
from ..mg.inset import INSET_KINDS
from ..models import (OVERLAY_TYPES, Brand, DirectorPlan, MotionKind, Narration, Project, Research, Scene,
                      ScenePurpose, Script, Shot, ShotList, ShotType, StyleProfile, VideoFormat, VisualIdea)
from ..util import NullLogger
from . import ideas as I
from .assembler import FAMILY, _Assembler, ai_prompt, overlap, prompt_subject, signature  # noqa: F401 re-exported
from .assembler import map_conflict, picture_anchor_misses, shown_graphics
from .graphics import attach, cuts_between, holds, plan_graphics, spoken_values, unproven_number
from .pacing import EPS, Anchor, plan_slots
from .placing import Claims, word_slots
from .propose import mend, propose
from .rules import CUE_EARLY_S, CUE_LATE_S, MG_HOLD_MAX_S
from .seat import (OVERLAY_KINDS, SYSTEM, check_chart, director_ideas,  # noqa: F401 re-exported
                   director_prompt, validate_idea, verify_map)


# ---------------------------------------------------------------- entry point

def build_shotlist(project: Project, script: Script, narration: Narration, research: Optional[Research],
                   profile: StyleProfile, brand: Brand, seats: Any,
                   rng: random.Random) -> tuple[ShotList, DirectorPlan]:
    """Ideas per beat (seat plus heuristics), pacing slots, rules; returns the ShotList and the merged plan."""
    from .rules import apply_rules, cards_on_cue, demote_repeating_cards, screen_guard, space_cards, time_overlays
    from ..plan.live import plans_clauses
    if plans_clauses(profile):  # clause-first planner (vidbush/plan); default stays here
        from ..plan.planner import plan_shotlist
        return plan_shotlist(project, script, narration, research, profile, brand, seats, rng)
    log = getattr(seats, "log", None) or NullLogger()
    total = round(narration.duration + 1.0, 3)
    spans = beat_spans(script, narration)
    topic = I.topic_of(script.title or project.title, research)
    bcs = I.beat_contexts(script.scenes, research, topic)
    work = Path(project.paths.work) if project.paths and project.paths.work else None
    llm = director_ideas(script, spans, research, profile, brand, seats, log,
                         work if work is not None and work.is_dir() else None)
    ideas = merge_ideas(llm, bcs, research, profile.palette)
    dropped = drop_unproven(ideas, narration, research)
    if dropped:
        log.info("on-screen numbers nobody says or sourced dropped", texts=dropped)
    top10 = profile.top10 or script.format == VideoFormat.top10
    anchors = structural_anchors(script, spans, profile, top10, total, topic)
    exempt = card_exempt_ranges(script, spans, profile, anchors)
    if narration.words and spans:
        cuts = scene_starts(script, spans)
        proposed = propose(script, research, seats, log, work if work is not None and work.is_dir() else None)
        proposed = mend(proposed, script, narration, research, ideas, spans, seats, log,
                        work if work is not None and work.is_dir() else None)
        not_shown: list[str] = []
        graphics = plan_graphics(script, narration, spans, ideas, [(a.start, a.start + a.duration) for a in anchors], cuts,
                                 proposed, research, not_shown)
        log.info("graphics proposed by the director seat", proposed=len(proposed.graphics), not_shown=not_shown)
        cuts = sorted({*cuts, *cuts_between(graphics, narration.words, cuts)})
        claims = Claims(script, narration, spans, ideas, len(ideas_of_seat(ideas, llm)), bcs)
        slots = word_slots(total, profile, rng, claims, cuts, anchors, holds(graphics, narration.words))
    else:  # no word timings: slots by pacing alone, ideas by beat
        claims, graphics = None, []
        slots = plan_slots(total, profile, rng, (), scene_starts(script, spans), anchors, exempt)
    ctx = _Assembler(script, spans, bcs, ideas, profile, rng, narration.words, claims)
    shots = ctx.assign(slots)
    shots = apply_rules(shots, ctx.ideas, ctx.idea_of, profile, ctx.rebind, ctx.overlay_for, ctx.choose,
                        frozenset(ctx.locked), overlay_pool=ctx.overlay_pool, footage_for=ctx.footage_for)
    if claims is None:  # with word timings the charts come from the words (graphics.py)
        ensure_chart(shots, ctx, spans, log)
    off_cue = cards_on_cue(shots, narration.words, spans, profile, ctx.ideas, ctx.rebind, ctx.footage_for,
                           ctx.overlay_for, frozenset(ctx.locked))
    if off_cue:
        log.info("full screen cards moved onto footage (not on their cue)", cards=off_cue)
    demoted = space_cards(shots, profile, exempt, ctx.ideas, ctx.rebind, ctx.footage_for, ctx.overlay_for,
                          frozenset(ctx.locked))
    if demoted:
        log.info("full screen cards moved onto footage (card spacing)", cards=demoted,
                 spacing_s=profile.pacing.card_spacing_s)
    repeats = demote_repeating_cards(shots, narration.words, ctx.ideas, ctx.rebind, ctx.footage_for, ctx.overlay_for,
                                     frozenset(ctx.locked))
    if repeats:
        log.info("cards that repeat nearby narration moved onto footage", cards=repeats)
    offers = [i for i in ctx.ideas if claims is None or i.motion is None or i.motion.kind not in CHART_KINDS]
    time_overlays(shots, narration.words, frozenset(ctx.locked), overlay_offers(offers, spans),
                  round(len(shots) * profile.animation_target()["overlay_shots"] / 100.0))
    guarded = screen_guard(shots, ctx.ideas, ctx.rebind, ctx.footage_for, frozenset(ctx.locked))
    if guarded:
        log.info("screen guard: repeated, crowded or unshown graphics and labels removed", shots=guarded)
    lost = attach(shots, graphics, frozenset(ctx.locked), narration.words)
    log.info("designed graphics placed", planned=len(graphics), shown=len(graphics) - len(lost), not_shown=lost,
             purposes={g.key: [g.purpose, g.stars] for g in graphics if g.stars})
    misses = picture_anchor_misses(shots, ctx.ideas, narration.words, spans)
    log.info("pictures placed on their words", picture_shots=sum(s.type != ShotType.motion_graphic for s in shots),
             anchor_misses=len(misses))
    sl = ShotList(project_id=project.id, duration=total, shots=shots)
    _finalize(sl, profile)
    log.info("shot list built", shots=len(sl.shots), ideas=len(ctx.ideas), llm_ideas=len(llm),
             duration=sl.duration, top10=top10)
    return sl, DirectorPlan(ideas=ctx.ideas)


def drop_unproven(ideas: list[VisualIdea], narration: Narration, research: Optional[Research]) -> list[str]:
    """Remove every overlay and card that shows a number the script never says and no fact card states."""
    said, out = spoken_values(narration.words), []
    for idea in ideas:
        for field in ("overlay", "motion"):
            why = unproven_number(getattr(idea, field), said, research) if narration.words else ""
            if why:
                out.append(why)
                setattr(idea, field, None)
    return out


def ideas_of_seat(ideas: list[VisualIdea], llm: list[VisualIdea]) -> list[VisualIdea]:
    """The seat's ideas that merge_ideas kept (they come first in the merged list)."""
    seat = {id(i) for i in llm}
    return [i for i in ideas if id(i) in seat]


def overlay_offers(ideas: list[VisualIdea], spans: dict[str, tuple[float, float]]) -> list[tuple[tuple[float, float], Any]]:
    """Every honest overlay an idea carries, plus its map or chart as an inset, with its beat's time range,
    best idea first (time_overlays places each one on the plain shot that holds its words)."""
    out = []
    for idea in sorted(ideas, key=lambda i: -i.priority):
        span = spans.get(idea.beat_id)
        if span is None:
            continue
        if idea.overlay is not None:
            out.append((span, idea.overlay))
        if idea.motion is not None and idea.motion.kind in INSET_KINDS:
            out.append((span, idea.motion.model_copy(update={"background": "transparent"})))
    return out


CHART_KINDS = (MotionKind.bar_chart, MotionKind.line_chart)
INSET_HOST = {ShotType.footage: ShotType.footage_overlay, ShotType.footage_overlay: ShotType.footage_overlay,
              ShotType.image: ShotType.image_overlay, ShotType.image_overlay: ShotType.image_overlay}


def ensure_chart(shots: list[Shot], ctx: _Assembler, spans: dict[str, tuple[float, float]], log: Any) -> None:
    """Guarantee one data chart (full screen or inset) when any beat has chartable numbers, shown while that
    beat is narrated.

    Rebinds a free motion shot over the chart's beat, else turns a long enough free shot over it into one, when
    the chart is cued at that shot's start and passes map_conflict there; else puts the chart as a transparent
    inset on the free footage or still shot that overlaps the beat most (replacing its overlay) where its numbers
    or labels are spoken with time to read it (ideas.overlay_start, the test time_overlays applies later, so the
    guarantee survives it) and it passes map_conflict.
    """
    if any(sp is not None and sp.kind in CHART_KINDS for s in shots for sp in (s.motion, s.overlay)):
        return
    charts = [i for i in ctx.ideas if i.family == "motion" and i.motion and i.motion.kind in CHART_KINDS]
    mg_min = ctx.profile.pacing.motion_graphic.min
    best: Optional[tuple[tuple[int, float], Shot, VisualIdea]] = None
    for idea in charts:
        span = spans.get(idea.beat_id, (0.0, 0.0))
        cues = I.spoken_times(idea.motion, [w for w in ctx.words if span[0] - EPS <= w.start <= span[1] + EPS])
        for k, sh in enumerate(shots):
            shared = overlap(span, (sh.start, sh.end))
            if sh.id in ctx.locked or shared < min(2.0, 0.3 * sh.duration):
                continue
            is_mg = sh.type == ShotType.motion_graphic
            if not is_mg and (sh.duration < mg_min or sh.duration > MG_HOLD_MAX_S or _mg_neighbours(shots, k) >= 1):
                continue
            # the tests cards_on_cue and screen_guard apply later, so they never undo the guaranteed chart
            if (not any(sh.start - CUE_EARLY_S <= c <= sh.start + CUE_LATE_S for c in cues)
                    or map_conflict(idea.motion, sh.start, shown_graphics(shots, (sh.id,)))):
                continue
            rank = (1 if is_mg else 0, shared)
            if best is None or rank > best[0]:
                best = (rank, sh, idea)
    if best is None:
        hosts = [(overlap(spans.get(i.beat_id, (0.0, 0.0)), (sh.start, sh.end)), sh, i) for i in charts for sh in shots
                 if sh.id not in ctx.locked and sh.type in INSET_HOST
                 and I.overlay_start(i.motion, ctx.words, sh.start, sh.end) is not None
                 and not map_conflict(i.motion, sh.start, shown_graphics(shots, (sh.id,)))]
        hosts = [x for x in hosts if x[0] >= min(2.0, 0.3 * x[1].duration)]
        if hosts:
            _, shot, idea = max(hosts, key=lambda x: x[0])
            shot.type = INSET_HOST[shot.type]
            shot.overlay = idea.motion.model_copy(update={"background": "transparent"})
            log.info("chart guaranteed as an inset", shot=shot.id, beat=idea.beat_id)
        return
    _, shot, idea = best
    if shot.type != ShotType.motion_graphic:
        shot.type = ShotType.motion_graphic
    ctx.rebind(shot, idea)
    log.info("chart guaranteed", shot=shot.id, beat=idea.beat_id)


def _mg_neighbours(shots: list[Shot], k: int) -> int:
    return sum(1 for j in (k - 1, k + 1) if 0 <= j < len(shots) and shots[j].type == ShotType.motion_graphic)


def card_exempt_ranges(script: Script, spans: dict[str, tuple[float, float]], profile: StyleProfile,
                       anchors: list[Anchor]) -> list[tuple[float, float]]:
    """Where the card spacing cap does not apply: the recap (the recap anchor, and any scene titled Recap),
    since a closing summary is made of cards, and the hook of a top 10 video (its countdown opens on cards).
    A documentary hook keeps the cap: a run of cards there reads as a slideshow before the story starts."""
    top10 = profile.top10 or script.format == VideoFormat.top10
    out = [(0.0, profile.pacing.hook_seconds)] if top10 else []
    out += [(a.start, a.start + a.duration) for a in anchors if a.tag == "recap"]
    for sc in script.scenes:
        if re.search(r"\brecap\b", sc.title, re.I) and sc.beats and sc.beats[0].id in spans:
            out.append((spans[sc.beats[0].id][0], spans[sc.beats[-1].id][1]))
    return out


# ---------------------------------------------------------------- timing helpers

def beat_spans(script: Script, narration: Narration) -> dict[str, tuple[float, float]]:
    """beat_id -> (start, end): narration spans, else word beat ids, else proportional to word count."""
    beats = script.beats()
    spans = {k: (float(v[0]), float(v[1])) for k, v in narration.beat_spans.items() if len(v) >= 2}
    if beats and all(bt.id in spans for bt in beats):
        return spans
    by_words: dict[str, list[float]] = {}
    for w in narration.words:
        if w.beat_id:
            s = by_words.setdefault(w.beat_id, [w.start, w.end])
            s[0], s[1] = min(s[0], w.start), max(s[1], w.end)
    if beats and all(bt.id in by_words for bt in beats):
        return {k: (v[0], v[1]) for k, v in by_words.items()}
    counts = [max(1, len(bt.text.split())) for bt in beats]
    total_words = sum(counts) or 1
    out, t = {}, 0.0
    for bt, c in zip(beats, counts):
        d = narration.duration * c / total_words
        out[bt.id] = (t, t + d)
        t += d
    return out


def scene_starts(script: Script, spans: dict[str, tuple[float, float]]) -> list[float]:
    """Start time of every scene after the first."""
    out = []
    for sc in script.scenes[1:]:
        if sc.beats and sc.beats[0].id in spans:
            out.append(spans[sc.beats[0].id][0])
    return out


# ---------------------------------------------------------------- layer one: ideas

CTA_MOTION_BLOCK = {MotionKind.map, MotionKind.number_card, MotionKind.lower_third, MotionKind.bar_chart,
                    MotionKind.line_chart}


def merge_ideas(llm: list[VisualIdea], bcs: list[I.BeatContext], research: Optional[Research],
                palette: str) -> list[VisualIdea]:
    """Model ideas first; heuristic ideas fill every missing family and stay as lower priority reserves.

    On call-to-action beats model overlays are dropped, and so are model maps, charts and number cards.
    """
    cta = {bc.beat.id for bc in bcs if I.CTA_RE.search(bc.beat.text)}
    out: list[VisualIdea] = []
    for idea in llm:
        if idea.beat_id in cta:
            if idea.motion is not None and idea.motion.kind in CTA_MOTION_BLOCK:
                continue
            idea.overlay = None
        out.append(idea)
    have = {(i.beat_id, i.family) for i in out}
    for bc in bcs:
        for idea in I.ideas_for_beat(bc, research, palette):
            if (bc.beat.id, idea.family) in have:
                idea.priority = round(idea.priority * 0.5, 3)
            out.append(idea)
    return out


# ---------------------------------------------------------------- structural anchors

def item_title(title: str) -> str:
    """'Number 3: The Hoover Dam' -> 'The Hoover Dam'."""
    t = re.sub(r"^\s*(#\s*\d+|no\.?\s*\d+|number\s+\w+|\d+)\s*[:.)\-]\s*", "", title, flags=re.I).strip()
    return t or title.strip()


def structural_anchors(script: Script, spans: dict[str, tuple[float, float]], profile: StyleProfile,
                       top10: bool, total: float, topic: str) -> list[Anchor]:
    """Top 10: number card and item lower third per item, recap grid on the Recap scene (else the outro).
    Documentary: main title at the setup, unless its text repeats the opening line (the captions already said
    it, and a minute later it lands on other words)."""
    pal = profile.palette
    out: list[Anchor] = []
    starts = {sc.id: spans[sc.beats[0].id][0] for sc in script.scenes if sc.beats and sc.beats[0].id in spans}
    ends = {sc.id: spans[sc.beats[-1].id][1] for sc in script.scenes if sc.beats and sc.beats[-1].id in spans}
    if top10:
        items = [sc for sc in script.scenes if sc.purpose == ScenePurpose.item or sc.item_number is not None]
        numbers = [sc.item_number if sc.item_number is not None else len(items) - k for k, sc in enumerate(items)]
        for sc, n in zip(items, numbers):
            if sc.id in starts:
                out += _item_anchors(sc, n, starts[sc.id], ends[sc.id] - starts[sc.id], profile)
        out += _recap_anchor(script, starts, ends, items, numbers, profile, total)
        return out
    setup = next((sc for sc in script.scenes if sc.purpose == ScenePurpose.setup and sc.id in starts), None)
    main, _, sub = (script.title or topic).partition(":")
    opening = script.beats()[0].text if script.beats() else ""
    # a title is checked against one known line, so a short title-cased title spoken there whole repeats it too
    # (no short-name exemption); a one-word title never does
    toks = I.norm_tokens(main)
    dup = len(toks) >= 2 and (f" {' '.join(toks)} " in f" {' '.join(I.norm_tokens(opening))} "
                              or I.repeats_narration(main.strip(), opening))
    if setup is not None and starts[setup.id] >= 5.0 and not dup:
        out.append(Anchor(start=starts[setup.id], duration=profile.pacing.card_hold_max, type=ShotType.motion_graphic,
                          tag="title_card",
                          motion=b.title_card_spec(main.strip() or topic, sub.strip(), palette=pal)))
    return out


def _item_anchors(sc: Scene, n: int, s0: float, length: float, profile: StyleProfile) -> list[Anchor]:
    """Number card pinned to the item start (shortened for short items) and the item lower third when it fits."""
    mg, fo_pace = profile.pacing.motion_graphic, profile.pacing.footage_overlay
    title = item_title(sc.title)
    nc = min(mg.max, max(mg.min, mg.mean * 0.8))
    nc = max(mg.min * 0.6, min(nc, length - 1.0))
    nc = min(nc, profile.pacing.card_hold_max)
    out = [Anchor(start=s0, duration=nc, type=ShotType.motion_graphic, tag="number_card", pinned=True,
                  motion=b.number_card_spec(f"#{n}", label=title, palette=profile.palette))]
    fo = min(fo_pace.mean, length - nc - 1.0)
    if fo >= fo_pace.min:
        out.append(Anchor(start=s0 + nc, duration=fo, type=ShotType.footage_overlay, tag="item_lower_third",
                          overlay=b.lower_third_spec(title, f"Number {n}", palette=profile.palette)))
    return out


def recap_scene(script: Script, items: list[Scene], starts: dict[str, float]) -> Optional[Scene]:
    """The scene the recap grid plays over: a scene titled Recap after the items, else the outro."""
    last = max((script.scenes.index(sc) for sc in items), default=-1)
    later = [sc for sc in script.scenes[last + 1:] if sc.id in starts]
    titled = [sc for sc in later if re.search(r"\brecap\b", sc.title, re.I)]
    titled.sort(key=lambda sc: sc.purpose != ScenePurpose.resolution)
    if titled:
        return titled[0]
    return next((sc for sc in later if sc.purpose == ScenePurpose.outro), None) or next(
        (sc for sc in script.scenes if sc.purpose == ScenePurpose.outro and sc.id in starts), None)


def _recap_anchor(script: Script, starts: dict[str, float], ends: dict[str, float], items: list[Scene],
                  numbers: list[int], profile: StyleProfile, total: float) -> list[Anchor]:
    """Recap grid with item numbers, clamped to its scene's narration and kept inside the timeline."""
    if not items:
        return []
    mg = profile.pacing.motion_graphic
    dur = min(mg.max, max(mg.min, 3.0 + 0.8 * len(items)))
    scene = recap_scene(script, items, starts)
    if scene is not None:
        dur = max(mg.min, min(dur, ends[scene.id] - starts[scene.id]))
        start = starts[scene.id]
    else:
        start = total - dur - 1.0
    start = max(0.0, min(start, total - dur - 0.5))
    spec = b.recap_grid_spec([item_title(sc.title) for sc in items], title="The Full Countdown",
                             palette=profile.palette, numbers=numbers)
    return [Anchor(start=start, duration=dur, type=ShotType.motion_graphic, tag="recap", motion=spec)]


# ---------------------------------------------------------------- finalize

def _finalize(sl: ShotList, profile: StyleProfile) -> None:
    """Ids, indices and times; every spec retimed to its shot and painted with the profile palette."""
    for i, s in enumerate(sl.shots):
        s.id = f"shot_{i + 1:03d}"
        s.duration = round(s.duration, 3)
    drift = round(sl.duration - sum(s.duration for s in sl.shots), 3)
    if sl.shots and drift:
        sl.shots[-1].duration = round(sl.shots[-1].duration + drift, 3)
    total = sl.duration
    sl.reindex()
    sl.duration = total
    if sl.shots:
        sl.shots[-1].end = total
    for s in sl.shots:
        if s.type == ShotType.motion_graphic and s.motion is not None:
            spec = b.with_palette(b.retime_spec(s.motion, s.duration), profile.palette)
            s.motion = spec if spec.background != "transparent" else spec.model_copy(update={"background": "solid"})
        else:
            s.motion = None
        if s.type in OVERLAY_TYPES and s.overlay is not None:
            spec = b.with_palette(b.retime_spec(s.overlay, s.duration), profile.palette)
            s.overlay = spec.model_copy(update={"background": "transparent"})
        elif s.type not in OVERLAY_TYPES:
            s.overlay = None
