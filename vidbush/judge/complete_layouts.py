"""Layouts planned before the pictures were known (texts and anchors in place, picture=None) get their pictures.

enforce_rulings runs this when every shot has its pick, and again after its repairs, so a resume or a replay with stored
scores takes the same path. No provider is called: only pictures already judged for a shot of the scene are looked at.
Running it twice changes nothing.
- number_over_footage and date_title: the shot's own real pick lies under the words, unless it shows a large face;
- split_comparison, list_slideshow, name_card, document_focus: each picture passed the judge and its record or the
  judge's note names the thing; a portrait shows one large face of the person named; a document is a page with text.
What cannot be filled: number and date become a fact_tile, a name card the panel without portrait, a comparison a table
when both sides hold a figure or differ by a word, the rest leaves the shot's own picture alone. A note says so.
A panel name card never lies over a face its picture's record and the judge do not name as that person: it goes then.
"""
from __future__ import annotations

import re
from typing import Any, Iterator, Optional, Sequence

from ..models import Candidate, LayoutElement, LayoutKind, LayoutSpec, Shot, ShotList, ShotType
from ..plan import vocab as V
from ..plan.emit import drop_layout
from ..plan.live import PICTURE_ROLES
from ..shots import ideas as I
from . import ruling_fill as F
from .judge import is_real, narration_words

FACE_LARGE = 0.08  # a face this share of the frame's height is one the viewer looks at: no words over it
FACE_PORTRAIT = 0.15  # a portrait shows its person at least this large
ONE_PERSON = 0.6  # a second face this near the largest one's height: the picture does not say who is who
CARD_SHAPE = 0.8  # width / height of the name card's portrait
PAGE_LINES = 6  # a page has at least this many lines that can be read
VALUE_WORDS = 4  # a fact tile shows a figure with its unit or a term this long
LABEL_WORDS = 6
REPLACED = "layout_replaced"
RUN_IS_PANEL = "a graphic over several shots is always a panel"
_NOT_THE_PERSON = re.compile(r"\b(statue|bust|monument|memorial|grave|tomb|plaque|house|home of|birthplace|letter|signature|"
                             r"book|cover|stamp|coin|poster|street|school|airport)\b", re.I)


def complete_layouts(shotlist: ShotList, ctx: Any) -> dict[str, str]:
    """Fill or replace every layout that needs pictures; {shot id: what was done} for those replaced or dropped."""
    changed: dict[str, str] = {}
    runs: dict[str, tuple[Optional[LayoutSpec], str]] = {}  # a graphic that goes on over cuts is settled once for all its shots
    shots = shotlist.shots
    for s in shots:
        if s.layout is None or not (needs_pictures(s.layout) or s.layout.kind == LayoutKind.name_card):
            continue
        old, run = s.layout, s.layout.run
        if run and run in runs:
            new, why = runs[run]
        else:
            new, why = _settle(shots, s, ctx)
            if run:
                runs[run] = new, why
        if new is not None and new.kind == old.kind and new.presentation == old.presentation:
            s.layout = new
            continue
        name = old.kind.value
        if new is None:
            drop_layout(s, why)
            _give_picture(s)
            changed[s.id] = f"{name} not shown: {why}"
        else:
            s.layout = new
            if s.type == ShotType.motion_graphic:
                _give_picture(s, again=True)
            changed[s.id] = f"{name} shown as a {new.kind.value} panel: {why}"
        s.flags.append(f"{REPLACED}:{name}:{new.kind.value if new is not None else 'picture'}")
        s.judge_notes = " | ".join(x for x in (s.judge_notes, changed[s.id]) if x)
        ctx.log.info("layout replaced", shot=s.id, note=changed[s.id])
    # a full layout that became a panel shows its shot's picture again, which another layout may have taken
    return {**changed, **complete_layouts(shotlist, ctx)} if changed else changed


def _settle(shots: Sequence[Shot], s: Shot, ctx: Any) -> tuple[Optional[LayoutSpec], str]:
    """(what the layout of s, and of every shot it goes on over, becomes, why when that is not what was planned)."""
    from .classic_rulings import _one_graphic
    old, on = s.layout, [x for x in shots if x is s or _one_graphic(x, s)]
    if not needs_pictures(old):  # a panel name card
        new, why = old, ""
    elif old.run and old.kind != LayoutKind.document_focus:
        new, why = instead(old), RUN_IS_PANEL
    else:
        why = fill(shots, s, ctx)
        if not why:
            return (s.layout.model_copy(update={"presentation": "panel"}), RUN_IS_PANEL) if old.run else (s.layout, "")
        new = instead(old)
    # a panel lies over a picture: one shot without any, and the graphic goes from all of them
    if new is not old and new is not None and not all(x.selected_candidate() or _give_picture(x) for x in on):
        new = None
    if new is not None and new.kind == LayoutKind.name_card and any(_somebody_else(x, new) for x in on):
        return None, "the picture shows somebody else"
    return new, why


def _somebody_else(s: Shot, lay: LayoutSpec) -> bool:
    """A face stands in the shot's picture and nothing says that it is the person the card names."""
    from .classic_rulings import picture_evidence
    c, said = s.selected_candidate(), [e.text for e in lay.elements if e.role == "name" and e.text]
    if c is None or not said or all(I.name_in(n, picture_evidence(c)) for n in said):
        return False
    frames = _faces(c)
    return not frames or any(boxes for boxes, _, _ in frames)  # one that cannot be read may show anybody


def needs_pictures(lay: LayoutSpec) -> bool:
    if lay.kind == LayoutKind.name_card and lay.presentation == "panel":
        return False
    return lay.kind.value in V.OVER_PICTURE_KINDS or lay.kind in PICTURE_ROLES


def fill(shots: Sequence[Shot], s: Shot, ctx: Any) -> str:
    """Give the layout its pictures; why it cannot have them, else ''. Changes nothing when it fails."""
    from .clause_classic import set_background
    lay, pick = s.layout, s.selected_candidate()
    if lay.kind.value in V.OVER_PICTURE_KINDS:
        if pick is None or not is_real(pick):
            return "the shot has no real picture"
        if shows_large_face(pick):
            return "the words would cover a face"
        set_background(s)
        return ""
    if lay.presentation in (None, "full") and not lay.run and _words_late(s, narration_words(ctx)) and not _own_real(s):
        return "its words come late and the shot has no real picture to show until then"
    roles = PICTURE_ROLES[lay.kind]
    els = [e.model_copy() for e in lay.elements]
    if lay.kind in (LayoutKind.name_card, LayoutKind.document_focus) and not any(e.role in roles for e in els):
        els.insert(0, LayoutElement(role=roles[0], anchor=next((e.anchor for e in els if e.anchor), "")))
    need = [e for e in els if e.role in roles]
    if not need or (lay.kind == LayoutKind.split_comparison and {e.role for e in need} != {"left", "right"}):
        return "a side of it is missing"
    pool = list(_judged(shots, s, float(ctx.settings.judge.threshold)))
    used: set[str] = set()
    from .classic_rulings import _one_graphic
    apart = [t for t in shots if t is s or not _one_graphic(t, s)]  # the shots it goes on over show the same page
    from .director_loop import asset_key
    for e in need:
        others = [o.text for o in need if o is not e]
        fits = [(c, d) for c, d in pool if asset_key(c) not in used and _shows(c, d, e, s, others)
                and F.allowed(F.Film(), apart, s, c, s.start, s.end)]
        got = next((c for c, _ in fits if c.id == e.picture), fits[0][0] if fits else None)
        if got is None:
            return f"no judged picture shows {_wanted(s, e) or e.role}"
        e.picture = got.id
        used.add(asset_key(got))
    s.layout = lay.model_copy(update={"elements": els})
    return ""


def _judged(shots: Sequence[Shot], s: Shot, threshold: float) -> Iterator[tuple[Candidate, Shot]]:
    """(picture, the shot it was judged for): real ones that passed, the shot's own first, then the nearest of the scene."""
    from .director_loop import _ok
    here = next(k for k, t in enumerate(shots) if t is s)
    for _, d in sorted(((abs(k - here), t) for k, t in enumerate(shots) if t is s or t.scene_id == s.scene_id),
                       key=lambda x: x[0]):
        for c in sorted(d.candidates, key=lambda c: c.score or 0.0, reverse=True):
            if is_real(c) and c.local_path and _ok(c, d, threshold) and "anachronism" not in c.flags and not F.unreal(c):
                yield c, d


def _own_real(s: Shot) -> bool:
    return any(is_real(c) and c.local_path and not c.reject_reason and (c.score or 0.0) >= F.LOOSE_MIN for c in s.candidates)


def _words_late(s: Shot, words: Sequence[Any]) -> bool:
    from ..mg.layouts.stage import FULL_LATE_S
    from ..mg.layouts.timing import anchor_span
    spans = [x for e in s.layout.elements if e.anchor
             and (x := anchor_span(e.anchor, words, near=s.start, lo=s.start - 1.0, hi=s.end)) is not None]
    return bool(spans) and min(x[0] for x in spans) - s.start > FULL_LATE_S


# ---------------------------------------------------------------- does the picture show it

def _wanted(s: Shot, e: LayoutElement) -> str:
    """The name of the thing or person the element stands for."""
    if e.role == "portrait":
        return next((x.text for x in s.layout.elements if x.role == "name"), "")
    if e.role == "document":
        return next((x.text for x in s.layout.elements if x.role == "source" and x.text), "") or (
            s.real_thing.name if s.real_thing is not None else "")
    return e.text or e.anchor


def _name_words(text: str) -> set[str]:
    """The words that name the thing in 'Robusta beans: 2.7%', without figures; one stem for dog and dogs."""
    return {w.rstrip("s") for w in I.norm_tokens(text.split(": ")[0]) if w not in I.STOP and w.isalpha()}


def names(text: str, evidence: str) -> bool:
    want = _name_words(text)
    return bool(want) and want <= {w.rstrip("s") for w in I.norm_tokens(evidence)}


def _shows(c: Candidate, donor: Shot, e: LayoutElement, s: Shot, others: Sequence[str]) -> bool:
    want = _wanted(s, e)
    if e.role == "document":
        return c.media == "image" and (donor is s or names(want, F.shown_text(c))) and is_page(c, s.layout)
    if e.role == "portrait":
        return bool(want) and shows_person(c, want)
    seen = F.shown_text(c)
    return names(want, seen) and not any(names(o, seen) for o in others)  # one that names both does not tell them apart


def shows_person(c: Candidate, name: str) -> bool:
    """The picture's own record or the judge names the person, and one large face stands in it that the card can show."""
    from ..mg.layouts.placement import cover_window
    from .classic_rulings import picture_evidence
    if not I.name_in(name, picture_evidence(c)) or _NOT_THE_PERSON.search(c.title):
        return False
    for boxes, w, h in _faces(c)[:1]:
        sizes = sorted((b[3] - b[1] for b in boxes), reverse=True)
        return (bool(sizes) and sizes[0] >= FACE_PORTRAIT and (len(sizes) == 1 or sizes[1] < ONE_PERSON * sizes[0])
                and cover_window(boxes, w / h, CARD_SHAPE) is not None)
    return False


def _faces(c: Candidate) -> list[tuple[list[tuple[float, ...]], int, int]]:
    """(face boxes 0..1, width, height) of the still, or of each keyframe of the clip, the middle one first."""
    import cv2

    from ..mg.layouts import detect
    from ..mg.layouts.placement import face_boxes
    from .prefilter import load_frames
    mid = len(c.keyframes) // 2
    paths = [c.local_path] if c.media == "image" else c.keyframes[mid:] + c.keyframes[:mid]
    out = []
    for im in load_frames(paths, width=detect.FACE_W):
        found = detect.faces(im[..., ::-1])
        out.append((list(face_boxes(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)) if found is None else found), im.shape[1], im.shape[0]))
    return out


def shows_large_face(c: Candidate) -> bool:
    """A face takes FACE_LARGE of the frame's height once the picture covers the frame; also when nothing can be read,
    because then nobody can say that the words are clear of one."""
    frames = _faces(c)
    return not frames or any((b[3] - b[1]) * h / min(h, w * 9 / 16) >= FACE_LARGE for boxes, w, h in frames for b in boxes)


def is_page(c: Candidate, lay: LayoutSpec) -> bool:
    """Enough lines can be read on it, and one of the passages to mark is among them."""
    from ..mg.layouts.document import locate, ocr_lines
    try:
        lines = ocr_lines(c.local_path)
    except OSError:
        return False
    marks = [e.text for e in lay.elements if e.role in ("quote", "mark") and e.text.strip()]
    return len(lines) >= PAGE_LINES and (not marks or any(locate(lines, m) is not None for m in marks))


# ---------------------------------------------------------------- what stands in

def instead(lay: LayoutSpec) -> Optional[LayoutSpec]:
    """The panel that says the same without a picture of its own; None when the shot's picture alone is better."""
    if lay.kind.value in V.OVER_PICTURE_KINDS:
        value = next((e for e in lay.elements if e.role in ("number", "date") and e.text.strip()), None)
        if value is None or len(value.text.split()) > VALUE_WORDS:
            return None
        label = next((e for e in lay.elements if e.role == "label" and 0 < len(e.text.split()) <= LABEL_WORDS), None)
        els = [value.model_copy(update={"role": "value"}), *([label.model_copy()] if label is not None else [])]
        return _panel(lay, LayoutKind.fact_tile, els)
    if lay.kind == LayoutKind.name_card:
        els = [e.model_copy() for e in lay.elements if e.role != "portrait"]
        return _panel(lay, LayoutKind.name_card, els) if any(e.role == "name" and e.text for e in els) else None
    if lay.kind == LayoutKind.split_comparison:
        sides = [e for e in lay.elements if e.role in ("left", "right")]
        if len(sides) == 2 and _comparable(*(e.text for e in sides)):
            # an equals sign would say that the two are the same: a comparison is two rows
            rows = [e.model_copy(update={"role": "row", "text": " | ".join(e.text.split(": ", 1)), "picture": None}) for e in sides]
            return _panel(lay, LayoutKind.table, rows)
    return None


def _panel(lay: LayoutSpec, kind: LayoutKind, els: list[LayoutElement]) -> LayoutSpec:
    return lay.model_copy(update={"kind": kind, "elements": els, "presentation": "panel", "purpose": None})


def _comparable(a: str, b: str) -> bool:
    """Both sides hold a figure with what it counts, or they are the same words but for one."""
    figures = all(re.search(r"\d", I.spelled_to_digits(t)) and _name_words(t.replace(": ", " ")) for t in (a, b))
    x, y = _name_words(a), _name_words(b)
    return figures or (bool(x & y) and len(x - y) == len(y - x) == 1)


def _give_picture(s: Shot, again: bool = False) -> bool:
    """A shot whose graphic no longer is its picture shows its best judged real one. False when it has none."""
    from .director_loop import _shippable, sync_type
    if s.selected_candidate() is None:
        pool = [c for c in s.candidates if is_real(c) and c.local_path and _shippable(c, s)]
        if not pool:
            return False
        best = max(pool, key=lambda c: c.score or 0.0)
        s.selected, s.judge_score, again = best.id, best.score, True
    if again:
        s.type = ShotType.image
        sync_type(s)
    return True
