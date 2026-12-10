"""Adam's picture rulings enforced on the classic planner's shot list, after selection and before render.

The clause planner enforces the same rulings in plan/live.py (enforce_repeats, check_ai_rulings); this is the
classic path's final check, with the same constants (plan/vocab.py):
- an AI still is never in the first AI_OPENING_S seconds, never about a named real person (its brief lists
  people), never a document or other readable text subject, never a third in a row, never over AI_HOLD_MAX_S;
- one asset serves at most REPEAT_RUN_MAX consecutive shots and is never shown again within REPEAT_GAP_S.
A shot that breaks one takes, in order: its own real candidate that meets the floor, a real candidate of its
beat, the previous real picture held over it, the next real picture started early over it, both neighbours
meeting inside it; an AI still that is only too long keeps its last AI_HOLD_MAX_S while a neighbour holds the
rest; last, ruling B's loosely related real picture: the shot's own real candidate whose only fault is
wrong_subject (no captions, logo, low resolution or anachronism), scored at least LOOSE_MIN. With none of these
the pick is kept, flagged ruling_kept:<rule> and logged as a warning: a shot is never left blank. The repeat
ruling is hard (Adam, 2026-12-10): before a repeat is kept, another judged take of the shot that breaks no
ruling serves, else a new AI still where an AI still is allowed.
Ruling A on on-screen text (text_ruling) runs first, so a dropped overlay never blocks a picture repair, and again
last, for the pictures the repairs chose: a text overlay that types out a clause, repeats the words spoken over
the shot (narration typed over the picture), or names a person or place the selected picture's own evidence does
not name, is dropped and flagged text_dropped:<why>.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from ..models import Candidate, MotionKind, Shot, ShotList, ShotType
from ..shots import ideas as I
from ..shots.rules import PLAIN
from ..plan import vocab as V
from ..plan.live import _merge, can_cover, split_between
from ..visuals.ai_images import needs_readable_text
from .judge import AI_PHOTO, is_real, picture_kind

KEPT_FLAG = "ruling_kept"
# below this the judge saw no relation at all (Dunkirk 2026-12-04: a cartoon Viking 0, a NASA wind tunnel 8; the
# right period beach artwork 35); such a picture is worse than the AI still it would replace
LOOSE_MIN = 30.0
ECHO_MIN = 2 / 3  # share of a text's content words spoken around the shot that makes it narration typed out
ECHO_PAD_S = 3.0  # seconds of narration either side of the shot that count as spoken over it


def _pick(s: Shot) -> Optional[Candidate]:
    return s.selected_candidate() if s.type != ShotType.motion_graphic else None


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


def repeat_break(shots: list[Shot], i: int, key: Optional[str] = None) -> str:
    """'repeat_run' when the asset (key, else shots[i]'s pick) would serve more than REPEAT_RUN_MAX shots in a
    row, 'repeat_within_60s' when it was shown before that run less than REPEAT_GAP_S earlier, else ''."""
    k = key if key is not None else _key(shots[i])
    if k is None:
        return ""
    run, j = 1, i - 1
    while j >= 0 and _key(shots[j]) == k:
        run, j = run + 1, j - 1
    if run > V.REPEAT_RUN_MAX:
        return "repeat_run"
    if any(_key(t) == k and shots[i].start - t.end < V.REPEAT_GAP_S for t in shots[:j + 1]):
        return "repeat_within_60s"
    return ""


def _holder(t: Optional[Shot], s: Shot) -> Optional[Candidate]:
    """t's real picture when it may hold over s: same scene, a plain picture shot, a real file."""
    if t is None or t.scene_id != s.scene_id or t.type == ShotType.motion_graphic or t.layout is not None:
        return None
    c = t.selected_candidate()
    return c if c is not None and is_real(c) and c.local_path and not c.reject_reason else None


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
    """nxt starts at cut: a video plays earlier frames where it has them, else the same window longer."""
    if nc.media == "video":
        nc.in_point = round(max(0.0, nc.in_point - (nxt.start - cut)), 3)
    nxt.start = cut
    _retime(nxt)
    if nc.media == "video":
        nc.out_point = round(nc.in_point + nxt.duration, 3)


def _earlier(nc: Candidate, by: float) -> float:
    return min(by, nc.in_point or 0.0) if nc.media == "video" else by


def _select(s: Shot, c: Candidate, how: str) -> None:
    from .director_loop import sync_type
    s.selected, s.judge_score = c.id, c.score
    s.flags.append(how)
    sync_type(s)


def _own(shots: list[Shot], i: int) -> Optional[Candidate]:
    """The shot's best real candidate that meets the floor and breaks no repeat ruling here."""
    from .director_loop import _shippable, asset_key
    s = shots[i]
    pool = [c for c in s.candidates if c.id != s.selected and _shippable(c, s) and is_real(c)
            and not repeat_break(shots, i, asset_key(c))]
    return max(pool, key=lambda c: c.score or 0.0, default=None)


def _borrowed(shots: list[Shot], i: int) -> Optional[Candidate]:
    """A real candidate of another shot of the beat, judged for a brief that covered this shot's must_avoid
    (no new judge call), not breaking the repeat ruling here; copied into the shot."""
    from .director_loop import (BORROWED_FLAG, _avoids_covered, _beat_pool, _beat_siblings, add_candidates,
                                asset_key)
    s = shots[i]
    pool = sorted(_beat_pool(s, _beat_siblings(shots, s)), key=lambda oc: oc[1].score or 0.0, reverse=True)
    for donor, best in pool:
        if not _avoids_covered(s, donor) or repeat_break(shots, i, asset_key(best)):
            continue
        added = add_candidates(s, [best.model_copy(deep=True, update={
            "id": f"{s.id}_ruling_{len(s.candidates)}", "flags": sorted(set(best.flags) | {BORROWED_FLAG})})])
        if added:
            return added[0]
    return None


def _loose(shots: list[Shot], i: int) -> Optional[Candidate]:
    """Ruling B's last choice: the shot's best real file that only misses the specific subject (reject_reason
    empty or wrong_subject alone) scored LOOSE_MIN or more, no anachronism, no branding, not breaking the repeat
    ruling here."""
    from .director_loop import asset_key, candidate_branding
    s = shots[i]
    pool = [c for c in s.candidates if c.id != s.selected and is_real(c) and c.local_path
            and (c.score or 0.0) >= LOOSE_MIN and (c.reject_reason or "wrong_subject").strip() == "wrong_subject"
            and "anachronism" not in c.flags
            and not candidate_branding(c, s) and not repeat_break(shots, i, asset_key(c))]
    return max(pool, key=lambda c: c.score or 0.0, default=None)


def fix(shots: list[Shot], i: int, rules: list[str], ctx: Any) -> str:
    """Repair shots[i] for rules by the fallbacks in the module docstring. Returns what was done; shots[i] is
    removed from the list when a neighbour now covers it."""
    s = shots[i]
    tag = ",".join(rules)
    c = _own(shots, i) or _borrowed(shots, i)
    if c is not None:
        _select(s, c, f"ruling:{tag}:real")
        return f"{s.id}: {tag}; shows {c.id}"
    prev = shots[i - 1] if i > 0 else None
    nxt = shots[i + 1] if i + 1 < len(shots) else None
    pc, nc = _holder(prev, s), _holder(nxt, s)
    plain = s.overlay is None
    if plain and pc is not None and can_cover(pc, prev.start, s.end):
        _merge(prev, s)
        del shots[i]
        return f"{s.id}: {tag}; {prev.id} holds over it"
    if plain and nc is not None and can_cover(nc, s.start, nxt.end, earlier=_earlier(nc, nxt.start - s.start)):
        _start_at(nxt, nc, s.start)
        nxt.flags.append(f"started_early_over:{s.id}")
        del shots[i]
        return f"{s.id}: {tag}; {nxt.id} starts early over it"
    if plain and split_between(s, prev, pc, nxt, nc):
        del shots[i]
        return f"{s.id}: {tag}; {prev.id} and {nxt.id} meet inside it"
    if rules == ["ai_over_4s"]:  # only too long: the still keeps AI_HOLD_MAX_S, its text overlay with it
        cut = round(s.end - V.AI_HOLD_MAX_S, 3)
        if pc is not None and _overlay_fits(s, cut, s.end) and can_cover(pc, prev.start, cut):
            _end_at(prev, pc, cut)
            if s.overlay is not None:
                s.overlay.start_at = round(s.overlay.start_at - (cut - s.start), 3)
            s.start = cut
            _retime(s)
            s.flags.append("ruling:ai_over_4s:trimmed")
            return f"{s.id}: {tag}; {prev.id} holds to {cut}"
        cut = round(s.start + V.AI_HOLD_MAX_S, 3)
        if nc is not None and _overlay_fits(s, s.start, cut) and can_cover(
                nc, cut, nxt.end, earlier=_earlier(nc, nxt.start - cut)):
            _start_at(nxt, nc, cut)
            s.end = cut
            _retime(s)
            s.flags.append("ruling:ai_over_4s:trimmed")
            return f"{s.id}: {tag}; {nxt.id} starts at {cut}"
    c = _loose(shots, i)
    if c is not None:
        _select(s, c, f"ruling:{tag}:loose_real")
        return f"{s.id}: {tag}; loosely related real {c.id}"
    if any(r.startswith("repeat") for r in rules):  # hard: another take, else a new AI still where one may stand
        done = _other_take(shots, i, tag) or _new_still(shots, i, tag, ctx)
        if done:
            return done
    s.flags.append(f"{KEPT_FLAG}:{tag}")
    ctx.log.warn("ruling broken, no real picture or neighbour can cover the shot, pick kept", shot=s.id, rules=rules)
    return f"{s.id}: {tag}; nothing else can cover it, kept"


def _overlay_fits(s: Shot, start: float, end: float) -> bool:
    """A shot cut down to [start, end] keeps its text overlay whole: it appears inside the kept span and stays
    there at least LAYOUT_MIN_S (no overlay: always)."""
    if s.overlay is None:
        return True
    at = s.start + s.overlay.start_at
    return at >= start - 1e-6 and end - at >= V.LAYOUT_MIN_S - 1e-6


def _try_take(shots: list[Shot], i: int, c: Candidate, how: str) -> bool:
    """Select c for shots[i] when it breaks no ruling there; else leave the pick as it was."""
    s = shots[i]
    was = (s.selected, s.judge_score, list(s.flags), s.type)
    _select(s, c, how)
    if not ai_breaks(shots, i) and not repeat_break(shots, i):
        return True
    s.selected, s.judge_score, s.flags, s.type = was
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


def _new_still(shots: list[Shot], i: int, tag: str, ctx: Any) -> str:
    """A new AI still for the shot (judged and checked by add_ai) where the AI rulings allow one."""
    from .director_loop import add_ai, in_opening
    s = shots[i]
    if in_opening(s) or needs_readable_text(s):
        return ""
    try:
        c = add_ai(s, ctx)
    except Exception as e:  # noqa: BLE001  no still: the pick is kept and flagged
        ctx.log.warn("AI still for a repeat ruling failed", shot=s.id, error=str(e)[:200])
        return ""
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


def enforce_rulings(sl: ShotList, ctx: Any) -> list[str]:
    """Ruling A on text, the AI still rulings, the repeat ruling, then ruling A again for the pictures the
    repairs chose, on the selected classic shot list; notes per repair."""
    from .judge import narration_words
    words = narration_words(ctx)
    notes: list[str] = text_ruling(sl, words)
    for check in (ai_breaks, lambda shots, i: [r] if (r := repeat_break(shots, i)) else []):
        i = 0
        while i < len(sl.shots):
            rules = check(sl.shots, i)
            if not rules:
                i += 1
                continue
            n = len(sl.shots)
            notes.append(fix(sl.shots, i, rules, ctx))
            if len(sl.shots) == n:
                i += 1
    for k, s in enumerate(sl.shots):
        s.index = k
    notes += text_ruling(sl, words)
    for n in notes:
        ctx.log.info("ruling enforced", note=n)
    return notes
