"""Adam's picture rulings enforced on the classic planner's shot list, after selection and before render.

The clause planner enforces the same rulings in plan/live.py (enforce_repeats, check_ai_rulings); this is the
classic path's final check, with the same constants (plan/vocab.py):
- an AI still is never in the first AI_OPENING_S seconds, never about a named real person (its brief lists
  people), never a document or other readable text subject, never a third in a row, never over AI_HOLD_MAX_S;
- one asset serves at most REPEAT_RUN_MAX consecutive shots and is never shown again within REPEAT_GAP_S;
- the shots of one graphic that goes on over cuts (LayoutSpec.run) show different pictures and are never cut or merged;
- one asset is on screen in at most ASSET_SHOWN_MAX shots, the second time with other seconds or another framing.
The same order holds for a shot that breaks nothing but has no fitting real picture (fill_order, run first): its AI
still or loosely related picture gives way to a layout or a hold, and stays only when neither serves.
A shot that breaks a ruling takes, in Adam's fill order (ruling_fill.py holds the new steps):
1. a fitting real picture: its own real candidate that meets the floor, else a real candidate of its beat;
2. a layout, only when its words hold a counted number, a date or two places;
3. a neighbour's real picture held over it, at most HOLD_FILL_MAX_S on screen: the previous one, the next one started
   early, or both meeting inside it;
4. an AI still where the rulings allow one: a still that is only too long keeps AI_HOLD_MAX_S, and a neighbour or
   another real picture takes the rest;
5. a loosely related real picture: its own whose only fault is wrong_subject, scored at least LOOSE_MIN (no captions,
   logo, low resolution or anachronism), else one of the film's own that shares its subject or its setting and period.
A picture the judge scored as junk is never used. When none of these serves, a still that is only too long shares its
time with another AI take of the shot (_two_stills), and any other break takes a real picture that only shows the
film's setting in the right period and season. With none of these the pick is kept, flagged ruling_kept:<rule> and logged as a warning: a shot is never left blank. The repeat
ruling is hard (Adam, 2026-12-10): before a repeat is kept, another judged take of the shot that breaks no
ruling serves, else a new AI still where an AI still is allowed.
A still that is only too long takes a picture the film has not shown yet first, then a second take of itself, and only
then a repeat. When nothing serves inside the limits, a third showing gives way first (it comes before a new AI still:
the strict rule gave a film with few real pictures 6 points more AI time), then the same view again, and only then the
ruling the shot broke. A third AI still in a row that nothing can replace is broken up at one of the two before it. The
repair of a shot asks for one new AI still at most, however many steps it takes. What gave way stands in the shot's
notes and flags (gave_way:<rule>).
Ruling A on on-screen text (text_ruling) runs first, so a dropped overlay never blocks a picture repair, and again
last, for the pictures the repairs chose: a text overlay that types out a clause, repeats the words spoken over
the shot (narration typed over the picture), or names a person or place the selected picture's own evidence does
not name, is dropped and flagged text_dropped:<why>.
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional

from ..models import Candidate, MotionKind, Shot, ShotList, ShotType, SourceKind
from ..shots import ideas as I
from ..shots.rules import PLAIN
from ..plan import vocab as V
from ..plan.live import _merge
from ..visuals.ai_images import needs_readable_text
from . import ruling_fill as F
from .judge import AI_PHOTO, JudgeOutage, is_real, picture_kind

KEPT_FLAG = "ruling_kept"
GAVE_WAY = "gave_way"
# (shots an asset may be on screen in, the same view allowed), in the order the limits give way when nothing else fits
REPEATS = ((V.ASSET_SHOWN_MAX, False), (V.ASSET_SHOWN_MAX + 1, False), (math.inf, False), (math.inf, True))
# below this the judge saw no relation at all (Dunkirk 2026-12-04: a cartoon Viking 0, a NASA wind tunnel 8; the
# right period beach artwork 35); such a picture is worse than the AI still it would replace
LOOSE_MIN = F.LOOSE_MIN
ECHO_MIN = 2 / 3  # share of a text's content words spoken around the shot that makes it narration typed out
OVERLAY_LEAD_S = 0.8  # a graphic may appear this much before its words
ECHO_PAD_S = 3.0  # seconds of narration either side of the shot that count as spoken over it


def _pick(s: Shot) -> Optional[Candidate]:
    """The shot's picture as the viewer sees it: None under a full layout, unless it is the layout's darkened ground."""
    if s.type == ShotType.motion_graphic or (
            s.layout is not None and s.layout.kind.value not in V.OVER_PICTURE_KINDS and F.full_layout(s)):
        return None
    return s.selected_candidate()


def _key(s: Shot) -> Optional[str]:
    from .director_loop import asset_key
    c = _pick(s)
    return asset_key(c) if c is not None else None


def is_ai(c: Optional[Candidate]) -> bool:
    return c is not None and picture_kind(c) == AI_PHOTO


def ai_run(shots: list[Shot], i: int) -> int:
    """AI stills in a row ending at shots[i]."""
    n = 0
    while i >= 0 and is_ai(_pick(shots[i])):
        n, i = n + 1, i - 1
    return n


def _still_makes_run(shots: list[Shot], i: int) -> bool:
    """An AI still at shots[i] would stand in a run over AI_RUN_MAX, counting the AI stills on both sides."""
    n, j = ai_run(shots, i - 1) + 1, i + 1
    while j < len(shots) and is_ai(_pick(shots[j])):
        n, j = n + 1, j + 1
    return n > V.AI_RUN_MAX


def ai_breaks(shots: list[Shot], i: int) -> list[str]:
    """The AI rulings shots[i] breaks ([] when its pick is not an AI still)."""
    s, c = shots[i], _pick(shots[i])
    if not is_ai(c):
        return []
    out = []
    if s.start < V.AI_OPENING_S - 1e-6:
        out.append("ai_opening")
    if (c.brief or {}).get("people"):
        out.append("ai_named_person")
    if needs_readable_text(s):
        out.append("ai_document")
    if ai_run(shots, i) > V.AI_RUN_MAX:
        out.append("ai_run_over_two")
    if s.duration > V.AI_HOLD_MAX_S + 1e-6:
        out.append("ai_over_4s")
    return out


def repeat_break(shots: list[Shot], i: int, key: Optional[str] = None, most: float = V.ASSET_SHOWN_MAX) -> str:
    """'repeat_run' when the asset (key, else shots[i]'s pick) would serve more than REPEAT_RUN_MAX shots in a
    row, 'repeat_within_60s' when it was shown before that run less than REPEAT_GAP_S earlier, 'repeat_too_often' when
    most shots before it show it, else ''. A picture inside a layout is a showing too."""
    k = key if key is not None else _key(shots[i])
    if k is None:
        return ""
    shown = [t for t, _, _ in F.on_screen(shots, skip=(shots[i],)).get(k, ()) if t.start < shots[i].start]
    on = {t.id for t in shown}
    run, j = 1, i - 1
    while j >= 0 and shots[j].id in on:
        run, j = run + 1, j - 1
    if run > V.REPEAT_RUN_MAX:
        return "repeat_run"
    if any(_one_graphic(shots[i], t) for t in shown):
        return "repeat_in_graphic"
    if any(shots[i].start - t.end < V.REPEAT_GAP_S for t in shown[:len(shown) - (run - 1)]):
        return "repeat_within_60s"
    return "repeat_too_often" if len(shown) >= most else ""


def _one_graphic(a: Shot, b: Shot) -> bool:
    """One panel goes on over both shots: a cut under it must bring a new picture."""
    return a.layout is not None and b.layout is not None and bool(a.layout.run) and a.layout.run == b.layout.run


def view_break(shots: list[Shot], i: int) -> str:
    """'repeat_same_view' when shots[i] shows the seconds or the framing of an earlier showing and has no other to show;
    where it has one, it takes it."""
    return "" if F.apply_view(shots, shots[i], earlier=True) else "repeat_same_view"


def repeat_rules(shots: list[Shot], i: int) -> list[str]:
    """What shots[i] breaks as a repeat. A picture the operator put there may return as often as he likes."""
    rule = repeat_break(shots, i)
    if (c := _pick(shots[i])) is not None and c.source == SourceKind.upload:
        return [rule] if rule and rule != "repeat_too_often" else []
    rule = rule or view_break(shots, i)
    return [rule] if rule else []


def _holder(t: Optional[Shot], s: Shot, least: float = 0.0) -> Optional[Candidate]:
    """t's real picture when it may hold over s: same scene, a plain picture shot, a real file, scored least or more."""
    if t is None or t.scene_id != s.scene_id or t.type == ShotType.motion_graphic or t.layout is not None:
        return None
    c = t.selected_candidate()
    return c if c is not None and is_real(c) and c.local_path and not c.reject_reason and (c.score or 0.0) >= least else None


def _retime(*shots: Shot) -> None:
    for t in shots:
        t.duration = round(t.end - t.start, 3)
        for spec in (t.motion, t.overlay):
            if spec is not None:
                spec.duration = t.duration


def _end_at(prev: Shot, pc: Candidate, cut: float) -> None:
    prev.end = cut
    _retime(prev)
    if pc.media == "video":
        pc.out_point = round(pc.in_point + prev.duration, 3)


def _start_at(nxt: Shot, nc: Candidate, cut: float) -> None:
    """nxt starts at cut: a video plays earlier frames where it has them, else the same window longer; its overlay
    stays on its words."""
    if nxt.overlay is not None:
        nxt.overlay.start_at = round(nxt.overlay.start_at + nxt.start - cut, 3)
    if nc.media == "video":
        nc.in_point = round(max(0.0, nc.in_point - (nxt.start - cut)), 3)
    nxt.start = cut
    _retime(nxt)
    if nc.media == "video":
        nc.out_point = round(nc.in_point + nxt.duration, 3)


def _earlier(nc: Candidate, by: float) -> float:
    return min(by, nc.in_point or 0.0) if nc.media == "video" else by


def _free(film: F.Film, shots: list[Shot], i: int, c: Candidate) -> bool:
    """The picture may be shown at shots[i]: no repeat ruling breaks here or, through it, at a later shot."""
    from .director_loop import asset_key
    key = asset_key(c)
    if repeat_break(shots, i, key, film.most):
        return False
    shown = F.on_screen(shots, skip=(shots[i],)).get(key, [])
    if len(shown) >= film.most or not (film.same_view or F.view(shown, shots[i], c, shots[i].duration) is not None):
        return False
    if any(_one_graphic(shots[i], t) for t, _, _ in shown):
        return False
    later = [t for t, _, _ in shown if t.start > shots[i].start and t.start - shots[i].end < V.REPEAT_GAP_S]
    return not later or (later == [shots[i + 1]] and (i == 0 or _key(shots[i - 1]) != key))


def _meet(prev: Optional[Shot], pc: Optional[Candidate], s: Shot, nxt: Optional[Shot], nc: Optional[Candidate]) -> bool:
    """Both neighbours cover s, meeting inside it, each inside the hold limit."""
    if pc is None or nc is None:
        return False
    for frac in (0.5, 0.35, 0.65, 0.2, 0.8):
        cut = round(s.start + frac * s.duration, 3)
        if F.holds(pc, prev.start, cut) and F.holds(nc, cut, nxt.end, earlier=_earlier(nc, nxt.start - cut)):
            _end_at(prev, pc, cut)
            _start_at(nxt, nc, cut)
            prev.flags.append(f"held_into:{s.id}")
            nxt.flags.append(f"started_early_over:{s.id}")
            return True
    return False


def _select(s: Shot, c: Candidate, how: str, shots: list[Shot]) -> None:
    from .director_loop import sync_type
    s.selected, s.judge_score = c.id, c.score
    s.flags.append(how)
    sync_type(s)
    F.apply_view(shots, s)


def _own(shots: list[Shot], i: int, film: F.Film) -> Optional[Candidate]:
    """The shot's best real candidate that meets the floor and breaks no repeat ruling here."""
    from .director_loop import _shippable
    s = shots[i]
    pool = [c for c in s.candidates if c.id != s.selected and _shippable(c, s) and is_real(c)
            and _free(film, shots, i, c)]
    return max(pool, key=lambda c: c.score or 0.0, default=None)


def _borrowed(shots: list[Shot], i: int, film: F.Film) -> Optional[Candidate]:
    """A real candidate of another shot of the beat, judged for a brief that covered this shot's must_avoid
    (no new judge call), not breaking the repeat ruling here; copied into the shot."""
    from .director_loop import (BORROWED_FLAG, _avoids_covered, _beat_pool, _beat_siblings, add_candidates)
    s = shots[i]
    pool = sorted(_beat_pool(s, _beat_siblings(shots, s)), key=lambda oc: oc[1].score or 0.0, reverse=True)
    for donor, best in pool:
        if not _avoids_covered(s, donor) or not _free(film, shots, i, best):
            continue
        added = add_candidates(s, [best.model_copy(deep=True, update={
            "id": f"{s.id}_ruling_{len(s.candidates)}", "flags": sorted(set(best.flags) | {BORROWED_FLAG})})])
        if added:
            return added[0]
    return None


def _loose(shots: list[Shot], i: int, film: F.Film) -> Optional[Candidate]:
    """Ruling B's last choice: the shot's best real file that only misses the specific subject (reject_reason
    empty or wrong_subject alone) scored LOOSE_MIN or more, no anachronism, no branding, not breaking the repeat
    ruling here."""
    from .director_loop import candidate_branding
    s = shots[i]
    pool = [c for c in s.candidates if c.id != s.selected and is_real(c) and c.local_path
            and (c.score or 0.0) >= LOOSE_MIN and (c.reject_reason or "wrong_subject").strip() == "wrong_subject"
            and "anachronism" not in c.flags and not F.unreal(c)
            and not candidate_branding(c, s) and _free(film, shots, i, c)]
    return max(pool, key=lambda c: c.score or 0.0, default=None)


def _held(shots: list[Shot], i: int, tag: str, least: float = 0.0) -> str:
    """A neighbour's real picture (scored least or more) covers shots[i], at most HOLD_FILL_MAX_S on screen: the
    previous one, the next one started early, or both meeting inside it. shots[i] is then removed; "" when none can."""
    s = shots[i]
    if s.overlay is not None or s.layout is not None:
        return ""
    prev, nxt = shots[i - 1] if i > 0 else None, shots[i + 1] if i + 1 < len(shots) else None
    pc, nc = _holder(prev, s, least), _holder(nxt, s, least)
    if pc is not None and F.holds(pc, prev.start, s.end):
        _merge(prev, s)
        how = f"{prev.id} holds over it"
    elif nc is not None and F.holds(nc, s.start, nxt.end, earlier=_earlier(nc, nxt.start - s.start)):
        _start_at(nxt, nc, s.start)
        nxt.flags.append(f"started_early_over:{s.id}")
        how = f"{nxt.id} starts early over it"
    elif _meet(prev, pc, s, nxt, nc):
        how = f"{prev.id} and {nxt.id} meet inside it"
    else:
        return ""
    del shots[i]
    return f"{s.id}: {tag}; {how}"


def fill_order(shots: list[Shot], i: int, film: F.Film) -> str:
    """Adam's fill order for a shot with no fitting real picture (its pick is an AI still, or a real picture under
    REAL_BAR): a complete layout, else a fitting neighbour held over it. A real picture the judge scored as junk
    (JUNK_MAX or less), or an AI still under FILM_MIN (it shows the wrong people or place), gives way to one of the
    film that fits or shows its setting. "" keeps the pick."""
    from .director_loop import REAL_BAR
    c = _pick(shots[i])
    if c is None or shots[i].layout is not None or not (is_ai(c) or (is_real(c) and (c.score or 0.0) < REAL_BAR)) \
            or c.source == SourceKind.upload:
        return ""
    grid = F.size_grid(film, shots, shots[i])
    if grid is not None and _room(shots, i, grid[1] + V.LAYOUT_MIN_S):
        return _lay_out(shots, i, grid[0], None, "fill_order")
    made = F.layout(film, shots, shots[i])
    done = _lay_out(shots, i, *made, "fill_order") if made is not None else _held(shots, i, "fill_order", REAL_BAR)
    if done or c.score is None or (c.score >= F.FILM_MIN if is_ai(c) else c.score > F.JUNK_MAX):
        return done
    s = shots[i]
    try:
        for film.most, film.same_view in REPEATS:  # any repeat before a picture of something else
            got = F.cover(film, shots, s) or F.cover(film, shots, s, setting=True)
            if got:
                return _from_film(shots, i, got, "fill_order")
    finally:
        film.most, film.same_view = REPEATS[0]
    return ""


def _from_film(shots: list[Shot], i: int, got: list[Shot], tag: str) -> str:
    """shots[i] takes the picture, or the two in a row, that F.cover found; "" when it found none."""
    if not got:
        return ""
    s = shots[i]
    s.candidates.append(got[0].candidates[0])
    s.end = got[0].end
    _retime(s)
    _select(s, got[0].candidates[0], f"ruling:{tag}:film_real", shots)
    if len(got) == 2:
        shots.insert(i + 1, got[1])
        F.apply_view(shots, got[1])
    return f"{s.id}: {tag}; {', '.join(p.selected for p in got)} from the film"


def fix(shots: list[Shot], i: int, rules: list[str], ctx: Any, film: F.Film) -> str:
    """Repair shots[i] for rules by the fallbacks in the module docstring. Returns what was done; shots[i] is
    removed from the list when a neighbour now covers it, and split in two when a real picture takes part of it."""
    s, tag = shots[i], ",".join(rules)
    # (showings allowed, same view allowed, a new AI still allowed for a repeat)
    limits = [(*x, False) for x in REPEATS[:-1]] + [(math.inf, False, True), (math.inf, True, True)]
    film.may_make = True
    if rules == ["ai_over_4s"]:
        limits.insert(0, (1, False, False))  # a picture not shown yet, or a second take of the still, before any repeat
    try:
        for film.most, film.same_view, stills in limits:
            if rules == ["repeat_too_often"] and not repeat_break(shots, i, most=film.most) and not view_break(shots, i):
                break  # its own picture with another view fits these words better than another one shown as often
            done = _repair(shots, i, rules, ctx, film, stills) or _break_run(shots, i, rules, ctx, film)
            if done:
                return done
    finally:
        film.most, film.same_view = REPEATS[0]
    F.apply_view(shots, s, earlier=True)  # a kept repeat shows something else where it can
    s.flags.append(f"{KEPT_FLAG}:{tag}")
    ctx.log.warn("ruling broken, no real picture or neighbour can cover the shot, pick kept", shot=s.id, rules=rules)
    return f"{s.id}: {tag}; nothing else can cover it, kept"


def _break_run(shots: list[Shot], i: int, rules: list[str], ctx: Any, film: F.Film) -> str:
    """A third AI still in a row that nothing can replace here: one of the two before it gives way instead, because a
    picture shown within a minute of this shot can be free a few seconds earlier. "" when neither can."""
    if "ai_run_over_two" not in rules:
        return ""
    s = shots[i]
    for j in range(i - 1, i - 1 - V.AI_RUN_MAX, -1):
        done = _repair(shots, j, ["ai_run_over_two"], ctx, film, False)
        if done:
            k = next(k for k, t in enumerate(shots) if t is s)
            rest = ai_breaks(shots, k)
            return f"{done} | {fix(shots, k, rest, ctx, film)}" if rest else done
    return ""


def _repair(shots: list[Shot], i: int, rules: list[str], ctx: Any, film: F.Film, stills: bool) -> str:
    """One pass of the fallbacks inside the repeat limits the film allows now; "" when none serves. stills: a repeat may
    become an AI still."""
    s = shots[i]
    tag = ",".join(rules)
    c = _own(shots, i, film) or _borrowed(shots, i, film)
    if c is not None:
        _select(s, c, f"ruling:{tag}:real", shots)
        return f"{s.id}: {tag}; shows {c.id}"
    ai = not any(r.startswith("repeat") for r in rules)
    made = F.layout(film, shots, s) if ai else None
    if made is not None:
        return _lay_out(shots, i, *made, tag)
    prev = shots[i - 1] if i > 0 else None
    nxt = shots[i + 1] if i + 1 < len(shots) else None
    pc, nc = _holder(prev, s), _holder(nxt, s)
    held = _held(shots, i, tag)
    if held:
        return held
    if rules == ["ai_over_4s"]:  # only too long: the still keeps AI_HOLD_MAX_S, its text overlay with it
        cut = round(s.end - V.AI_HOLD_MAX_S, 3)
        if pc is not None and _overlay_fits(s, cut, s.end, film.words) and F.holds(pc, prev.start, cut):
            _end_at(prev, pc, cut)
            if s.overlay is not None:
                s.overlay.start_at = round(s.overlay.start_at - (cut - s.start), 3)
            s.start = cut
            _retime(s)
            s.flags.append("ruling:ai_over_4s:trimmed")
            return f"{s.id}: {tag}; {prev.id} holds to {cut}"
        cut = round(s.start + V.AI_HOLD_MAX_S, 3)
        if nc is not None and _overlay_fits(s, s.start, cut, film.words) and F.holds(
                nc, cut, nxt.end, earlier=_earlier(nc, nxt.start - cut)):
            _start_at(nxt, nc, cut)
            s.end = cut
            _retime(s)
            s.flags.append("ruling:ai_over_4s:trimmed")
            return f"{s.id}: {tag}; {nxt.id} starts at {cut}"
    long = "ai_over_4s" in rules and set(rules) <= {"ai_over_4s", "ai_run_over_two"}
    done = _split_real(shots, i, rules, film) if long else ""
    if done:
        return done
    c = _loose(shots, i, film)
    got = F.cover(film, shots, s) if c is not None and (c.score or 0.0) < F.FILM_MIN else []
    if c is not None and not got:  # its own weak picture gives way to a usable one of the film
        _select(s, c, f"ruling:{tag}:loose_real", shots)
        return f"{s.id}: {tag}; loosely related real {c.id}"
    if stills and not ai and not got:  # hard: another take, else a new AI still where one may stand
        done = _other_take(shots, i, tag) or _new_still(shots, i, tag, film, ctx)
        if done:
            return done
    got = got or F.cover(film, shots, s)
    if not got:
        done = _two_stills(shots, i, tag, film, ctx) if rules == ["ai_over_4s"] else ""
        done = done or (_split_real(shots, i, rules, film, setting=True) if long else "")
        if done:
            return done
        got = F.cover(film, shots, s, setting=True)
    return _from_film(shots, i, got, tag)


def _split_real(shots: list[Shot], i: int, rules: list[str], film: F.Film, setting: bool = False) -> str:
    """A too long still keeps AI_HOLD_MAX_S at most and a real picture takes the rest; "" when none serves."""
    got = F.split(film, shots, i, ahead="ai_run_over_two" in rules, setting=setting)
    if got is None:
        return ""
    s, (real, first) = shots[i], got
    _split_off(shots, i, real, first, ",".join(rules))
    return f"{s.id}: {','.join(rules)}; {real.selected} takes {real.start} to {real.end}"


def _two_stills(shots: list[Shot], i: int, tag: str, film: F.Film, ctx: Any) -> str:
    """A still over AI_HOLD_MAX_S shares its time with another take of the shot (judged earlier, else made now), each
    inside the limit and no AI still beside them; "" when that cannot be."""
    from .director_loop import _shippable
    s = shots[i]
    if (s.overlay is not None or s.layout is not None or s.duration > 2 * V.AI_HOLD_MAX_S - 1e-6
            or any(is_ai(_pick(t)) for t in shots[max(0, i - 1):i] + shots[i + 1:i + 2])):
        return ""
    takes = [c for c in s.candidates if is_ai(c) and c.id != s.selected and c.local_path and _shippable(c, s)]
    c = max(takes, key=lambda c: c.score or 0.0) if takes else _make_still(s, ctx, film)
    if c is None or not _shippable(c, s):
        return ""
    cut = F.cut_near(film, s.end - V.AI_HOLD_MAX_S, s.start + V.AI_HOLD_MAX_S, (s.start + s.end) / 2)
    second = F.part(s, cut, s.end, c)
    second.flags.append(f"ruling:{tag}:second_still")
    from .director_loop import sync_type
    sync_type(second)
    s.end = cut
    _retime(s)
    s.flags.append(f"ruling:{tag}:split")
    shots.insert(i + 1, second)
    return f"{s.id}: {tag}; {c.id} takes {cut} to {second.end}"


def _room(shots: list[Shot], i: int, until: float) -> bool:
    """shots[i] is on screen until then: when it ends sooner, the next plain picture of its scene starts later."""
    s = shots[i]
    cut = round(until, 3)
    if cut <= s.end:
        return s.duration <= V.HOLD_FILL_MAX_S
    nxt = shots[i + 1] if i + 1 < len(shots) else None
    nc = _holder(nxt, s)
    if nc is None or nxt.overlay is not None or nxt.end - cut < F.PIECE_MIN_S or cut - s.start > V.HOLD_FILL_MAX_S:
        return False
    s.end = cut
    _retime(s)
    _start_at(nxt, nc, cut)
    return True


def _lay_out(shots: list[Shot], i: int, spec: Any, c: Optional[Candidate], tag: str) -> str:
    """shots[i] becomes a designed layout over the real picture c, or a map that is its own picture."""
    s = shots[i]
    if c is not None:
        s.candidates.append(c)
        s.layout = spec
        _select(s, c, f"ruling:{tag}:layout", shots)
    else:
        s.layout, s.type, s.selected, s.judge_score = spec, ShotType.motion_graphic, None, None
        s.flags.append(f"ruling:{tag}:layout")
    return f"{s.id}: {tag}; {spec.kind.value} {' / '.join(e.text for e in spec.elements if e.text)}"


def _split_off(shots: list[Shot], i: int, real: Shot, first: bool, tag: str) -> None:
    """The real part takes one end of shots[i]; the still keeps the other with its overlay on its words."""
    s = shots[i]
    real.flags.append(f"ruling:{tag}:split_real")
    s.flags.append(f"ruling:{tag}:split")
    if first:
        if s.overlay is not None:
            s.overlay.start_at = round(s.overlay.start_at - (real.end - s.start), 3)
        real.transition_in, s.transition_in = s.transition_in, "cut"
        s.start = real.end
    else:
        s.end = real.start
    _retime(s)
    from .director_loop import sync_type
    sync_type(real)
    shots.insert(i if first else i + 1, real)
    F.apply_view(shots, real)


def _overlay_fits(s: Shot, start: float, end: float, words: Any = ()) -> bool:
    """A shot cut down to [start, end] keeps its graphic whole: it appears inside the kept span and stays there at
    least LAYOUT_MIN_S (no graphic: always). The shots of a graphic that goes on over cuts are never cut."""
    if s.overlay is None and s.layout is None:
        return True
    if s.layout is not None:
        from ..mg.layouts.timing import anchor_span
        said = [x[0] for e in s.layout.elements if e.anchor
                and (x := anchor_span(e.anchor, words, near=s.start, lo=s.start - 1.0, hi=s.end)) is not None]
        if s.layout.run or (said and not (min(said) >= start - 1e-6 and end - max(said) >= V.LAYOUT_MIN_S - 1e-6)):
            return False
        if said and s.overlay is None:
            return True
    at = s.start + (s.overlay.start_at if s.overlay is not None else s.layout_at)
    return at >= start - 1e-6 and end - at >= V.LAYOUT_MIN_S - 1e-6


def _try_take(shots: list[Shot], i: int, c: Candidate, how: str) -> bool:
    """Select c for shots[i] when it breaks no ruling there nor, through a run of AI stills, at a later shot; else
    leave the pick as it was."""
    if is_ai(c) and _still_makes_run(shots, i):
        return False
    s = shots[i]
    was = (s.selected, s.judge_score, list(s.flags), s.type, s.framing)
    _select(s, c, how, shots)
    if not ai_breaks(shots, i) and not repeat_rules(shots, i):
        return True
    s.selected, s.judge_score, s.flags, s.type, s.framing = was
    return False


def _other_take(shots: list[Shot], i: int, tag: str) -> str:
    """Another judged candidate of the shot (an AI take made earlier included) that meets the floor and breaks
    no ruling here."""
    from .director_loop import _shippable
    s = shots[i]
    for c in sorted((c for c in s.candidates if c.id != s.selected and c.local_path and _shippable(c, s)),
                    key=lambda c: c.score or 0.0, reverse=True):
        if _try_take(shots, i, c, f"ruling:{tag}:other_take"):
            return f"{s.id}: {tag}; another take {c.id}"
    return ""


def _make_still(s: Shot, ctx: Any, film: F.Film) -> Optional[Candidate]:
    """One paid AI still for the shot being repaired, however many steps of the limits ask for it."""
    from .director_loop import add_ai
    if not film.may_make:
        return None
    film.may_make = False
    try:
        return add_ai(s, ctx)
    except JudgeOutage:
        raise
    except Exception as e:  # noqa: BLE001  no still: the next fill is tried, else the pick is kept and flagged
        ctx.log.warn("AI still for a ruling failed", shot=s.id, error=str(e)[:200])
        return None


def _new_still(shots: list[Shot], i: int, tag: str, film: F.Film, ctx: Any) -> str:
    """A new AI still for the shot (judged and checked by add_ai) where the AI rulings allow one."""
    from .director_loop import in_opening
    s = shots[i]
    if in_opening(s) or needs_readable_text(s) or _still_makes_run(shots, i):
        return ""
    c = _make_still(s, ctx, film)
    if c is not None and _try_take(shots, i, c, f"ruling:{tag}:new_still"):
        return f"{s.id}: {tag}; new AI still {c.id}"
    return ""


TEXT_FLAG = "text_dropped"
_NEGATED = re.compile(r"\b(?:no|not|none|nor|neither|never|without|lacks?|lacking|missing)\b.*?(?:[.;,]|$)", re.I)


def picture_evidence(c: Optional[Candidate]) -> str:
    """What the picture itself is known to show: an image's own title and description, and what the judge saw
    in it, minus what the judge says it does not show ('none shows Ramsay'). A video's title and description
    describe the whole video, not the clip, and an AI still shows no real person or place: neither counts."""
    if c is None or not is_real(c):
        return ""
    own = [c.title, c.description] if c.media == "image" else []
    return " ".join(own + [_NEGATED.sub(" ", c.judge_reason)])


def echoes(text: str, words: Any, start: float, end: float) -> bool:
    """The text repeats the narration spoken over the shot: at least ECHO_MIN of its content words (two or
    more, compared on their first five letters) are spoken within ECHO_PAD_S of the shot."""
    toks = [w[:5] for w in I.norm_tokens(text) if w not in I.STOP]
    if len(toks) < 2:
        return False
    said = {w[:5] for x in words if x.end >= start - ECHO_PAD_S and x.start <= end + ECHO_PAD_S
            for w in I.norm_tokens(x.text)}
    return sum(t in said for t in toks) >= ECHO_MIN * len(toks)


def text_break(s: Shot, words: Any = ()) -> str:
    """Why a shot's text overlay breaks ruling A, else '': a clause (narration typed out), a label of three or
    more words that repeats the words spoken over the shot, or a name the selected picture's own evidence does
    not name. Numbers, dates, names and short labels pass; a lower third's subtitle is a role, so only its title
    must be named."""
    spec = s.overlay
    if spec is None or spec.kind not in I.TEXT_OVERLAY_KINDS:
        return ""
    texts = I.overlay_texts(spec)
    title = texts[:1]
    checked = title if spec.kind == MotionKind.lower_third else texts
    if any(I.screen_text_kind(t) == "clause" for t in checked):
        return "clause"
    if any(I.screen_text_kind(t) == "label" and len(t.split()) >= 3 and echoes(t, words, s.start, s.end)
           for t in checked):
        return "narration_typed"
    if s.type == ShotType.motion_graphic:  # a designed card is its own picture: no photo to name
        return ""
    evidence = picture_evidence(_pick(s))
    if any(I.screen_text_kind(t) == "name" and not I.name_in(t, evidence) for t in title):
        return "name_not_shown"
    # a callout or a lower third labels what is on screen: over a picture that shows none of it, it is a false
    # statement ('Largest US national park' over a geyser of another park)
    # (an AI still has no evidence of its own, and a bare figure needs none)
    if evidence and spec.kind in (MotionKind.callout, MotionKind.lower_third) and title:
        want = {w[:5] for w in I.norm_tokens(title[0]) if w not in I.STOP | F._MONTHS and len(w) > 2 and w.isalpha()}
        counted = I.screen_text_kind(title[0]) == "number" and len(want) < 2  # "11,800 lakes" is a figure
        if want and not counted and not want & {w[:5] for w in I.norm_tokens(evidence)}:
            return "label_not_shown"
    return ""


def text_ruling(sl: ShotList, words: Any = ()) -> list[str]:
    """Ruling A on the selected shot list: a text overlay that breaks it (text_break) is dropped and the shot
    plays its picture plain. Maps, charts and layouts are not text overlays and are left as they are."""
    notes = []
    for s in sl.shots:
        why = text_break(s, words)
        if why:
            notes.append(f"{s.id}: text {I.overlay_title(s.overlay)!r} dropped, {why}")
            s.overlay, s.overlay_path, s.type = None, "", PLAIN.get(s.type, s.type)
            s.flags.append(f"{TEXT_FLAG}:{why}")
    return notes


def whole_overlays(sl: ShotList) -> list[str]:
    """A graphic over a picture is shown whole for LAYOUT_MIN_S or not at all: one that would leave earlier appears
    up to OVERLAY_LEAD_S before its words, and is dropped when that is not enough."""
    notes = []
    for s in sl.shots:
        if s.overlay is None or s.type == ShotType.motion_graphic:
            continue
        lack = round(V.LAYOUT_MIN_S - (s.duration - s.overlay.start_at), 3)
        if lack <= 0:
            continue
        if lack <= min(OVERLAY_LEAD_S, s.overlay.start_at):
            s.overlay.start_at = round(s.overlay.start_at - lack, 3)
            s.flags.append("overlay_earlier")
            notes.append(f"{s.id}: overlay appears {lack} s earlier, so it is read whole")
            continue
        s.overlay, s.overlay_path, s.type = None, "", PLAIN.get(s.type, s.type)
        s.flags.append(f"{TEXT_FLAG}:under_{V.LAYOUT_MIN_S:g}s")
        notes.append(f"{s.id}: overlay dropped, no room to show it for {V.LAYOUT_MIN_S:g} s")
    return notes


def say_what_gave_way(shots: list[Shot], i: int) -> None:
    """The limits shots[i] still breaks when everything is settled, in its notes and flags."""
    s = shots[i]
    s.flags = [f for f in s.flags if not f.startswith(GAVE_WAY)]
    broken = ai_breaks(shots, i) + repeat_rules(shots, i)
    if broken:
        s.flags += [f"{GAVE_WAY}:{r}" for r in broken]
        s.judge_notes = " | ".join(x for x in (s.judge_notes, f"nothing else fits: {', '.join(broken)} gave way") if x)


def _repairs(shots: list[Shot], ctx: Any, film: F.Film, only: Optional[set[str]] = None) -> list[str]:
    """fix() for every shot (or those in only) that breaks an AI ruling, then for every one that breaks a repeat ruling."""
    notes = []
    for check in (ai_breaks, repeat_rules):
        i = cuts = 0
        while i < len(shots):
            rules, n = check(shots, i) if only is None or shots[i].id in only else [], len(shots)
            if rules:
                notes.append(fix(shots, i, rules, ctx, film))
            cuts += len(shots) > n
            # a shot cut in two is looked at again, but not for ever: a hold can join what the last repair cut
            if not rules or len(shots) == n or cuts > 2:
                i, cuts = i + 1, 0
    return notes


def enforce_rulings(sl: ShotList, ctx: Any) -> list[str]:
    """Ruling A on text, the AI still rulings, the repeat ruling, then ruling A again for the pictures the
    repairs chose, on the selected classic shot list; notes per repair."""
    from .complete_layouts import complete_layouts
    from .judge import narration_words
    words = narration_words(ctx)
    complete_layouts(sl, ctx)  # first: a full layout hides its shot's picture, one shown as a panel does not
    notes: list[str] = text_ruling(sl, words) + whole_overlays(sl)
    film = F.film_of(sl.shots, words)
    i = 0
    while i < len(sl.shots):  # before the checks: a hold can bring two showings of one asset within a minute
        n, note = len(sl.shots), fill_order(sl.shots, i, film)
        notes += [note] if note else []
        i += len(sl.shots) == n
    notes += _repairs(sl.shots, ctx, film)
    changed = complete_layouts(sl, ctx)  # the repairs changed pictures under a number or a date
    if changed:
        notes += _repairs(sl.shots, ctx, film, set(changed))
    for k, s in enumerate(sl.shots):
        s.index = k
        say_what_gave_way(sl.shots, k)
    notes += text_ruling(sl, words) + whole_overlays(sl)
    for n in notes:
        ctx.log.info("ruling enforced", note=n)
    return notes
