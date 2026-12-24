"""document_focus: a real document presented so it carries the story, never a still page filling the screen.

How it appears depends on why it is shown (LayoutSpec.purpose, None reads as evidence):
  period    atmosphere: no marks and no claim about the text. Full frame the page lies tilted and framed over the
            shot's own picture (darkened and blurred, job.extra["behind"]) and moves slowly; in a panel the framed
            panel is the page itself.
  evidence  the page is seen whole for about a second, the view moves to the passage, and a highlight sweeps
            across its lines in time with the narration words (job.extra words).
  subject   the narration is about the document: the view goes to each named part (mark elements) as it is spoken
            and marks it, the rest dimmed less than for evidence.
A quoted passage (a quote element) is lifted out of the page: its lines grow, straightened, to a readable size in
front of the page, which stays visible behind, and the highlight sweeps over them there. A passage too tall for
its card scrolls with the reading. Earlier marks stay, quieter. Between moves the page drifts, nothing is still.

Reading the page: the prefilter's OCR engine (RapidOCR) on the full resolution still, one whole page pass
(headlines that cross tile seams) plus overlapping tiles (small type), lines kept as quads so marks follow the
page's skew. A passage is laid against each column letter by letter (find_phrase). Cached per path and mtime.

Mark form by the passage: a ring drawn on around a figure, a date or a signature; an underline for a short
phrase (up to 4 words) with clear space under it; a highlighter sweep for the rest, with a margin bar for a
longer passage. House colours: amber marks, ink chips, paper type.

Never the wrong lines: a passage that is not found on the page, or that is too small in the scan to be read at
MAX_UP times its own pixels, is not marked; with nothing left to mark the page is shown as period colour and the
notes say why. In a panel too small for a passage that a full frame would show, fits() is False and the stage goes
full frame. Without a real document still (missing, a clip, or generated, which make_job refuses) the layout is
incomplete (job.missing): it is dropped and the shot keeps its picture. The quotation is never typed on screen in
place of the page.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Sequence

import cv2
import numpy as np

from ...models import LayoutKind
from .. import easing as ez
from ..house import MIN_LABEL_PX
from ..textdraw import Sprite, blit, fill_poly, font, rect, text_width, wrap
from . import register
from .base import LayoutComp, _still, cover, darken, framed
from .timing import NEVER, anchor_span, tokens

TILE = 1024  # OCR tile side (full resolution pixels); the engine detects at 640, so text is read at 1.6x down
OVERLAP = 192
MAX_SIDE = 4096  # larger scans are reduced to this first
MIN_CONF = 0.55
JOIN_GAP = 0.45  # line heights between two pieces of one printed line: a word space, never a newspaper's column gap
MATCH_MIN = 0.78  # character similarity of the passage and the best page window
SHORT_MATCH_MIN = 0.9  # one or two words: stricter, a near miss is another word
COLUMN_COST = 8  # letters a quote may lose by running from the foot of one column to the head of the next
NEGATIONS = {"no", "not", "never", "none", "nor", "neither", "without", "cannot"}
MAX_UP = 2.0  # a scan is never shown larger than this times its own pixels (beyond it the type is mush)
MOVE_S = 1.3  # a move from one part of the page to the next
SEEN_S = 0.9  # the whole page is seen this long before the first move, when the words leave room
HOLD_S = 2.0  # and no longer than this: then the view is at the passage, waiting for its words
PAGE_LEAD_S = 2.1  # a document entering during a shot comes this long before its first passage is spoken
LEAN = 1.1  # how far the page comes nearer behind a lifted passage
DRIFT = 0.018  # slow push between moves, share of scale per second
KEEP = {"evidence": 0.45, "subject": 0.8}  # brightness kept on the page outside the current passage
QUIET = 0.45  # opacity of an earlier mark once the next one starts
SLACK = 1.05  # marked text a little over the floor, never just at it
CONTEXT = 2.0  # a passage at rest is at most this times the floor tall, so the page around it stays in view
NEAR = 1.3  # and one marked in its place at most this: nearer, the frame is mostly blank paper
CARD_W, CARD_H = 0.88, 0.6  # largest share of the view a lifted passage covers: the page stays visible around it
TILT = -2.6  # degrees a page shown for its look lies askew

Box = tuple[float, float, float, float]
Quad = tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]  # tl tr br bl
Line = tuple[Box, str, float, Quad]

_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_RE = re.compile(rf"\b{_MONTH}\s+\d{{1,2}}(st|nd|rd|th)?\b|\b\d{{1,2}}(st|nd|rd|th)?\s+(of\s+)?{_MONTH}|"
                     r"\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b", re.I)


# ---------------------------------------------------------------- OCR

def _quad_box(q: Quad) -> Box:
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    return min(xs), min(ys), max(xs), max(ys)


@lru_cache(maxsize=64)
def _ocr_cached(path: str, mtime: float) -> tuple[Line, ...]:
    from ...judge.prefilter import ocr_engine
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        img = cv2.cvtColor(_still(path), cv2.COLOR_RGB2BGR)
    h, w = img.shape[:2]
    f = min(1.0, MAX_SIDE / max(h, w))
    if f < 1.0:
        img = cv2.resize(img, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
    engine = ocr_engine()
    found: list[Line] = []
    step = TILE - OVERLAP
    # one pass over the whole page reads headlines that cross tile seams; tiles read the small type
    origins = [(0, 0, img)] if max(h, w) > TILE else []
    origins += [(x, y, img[y:y + TILE, x:x + TILE]) for y in range(0, max(1, h - OVERLAP), step)
                for x in range(0, max(1, w - OVERLAP), step)]
    for x, y, tile in origins:
        result, _ = engine(np.ascontiguousarray(tile))
        for pts, text, conf in result or []:
            if float(conf) < MIN_CONF or not str(text).strip():
                continue
            q = tuple((float(p[0] + x) / f, float(p[1] + y) / f) for p in pts[:4])
            found.append((_quad_box(q), str(text).strip(), float(conf), q))  # type: ignore[arg-type]
    return tuple(_dedupe(found))


def _dedupe(lines: list[Line]) -> list[Line]:
    """Lines read twice (whole page pass and tiles, tile overlaps): the longer reading, then the more confident."""
    out: list[Line] = []
    for ln in sorted(lines, key=lambda r: (-len(r[1]), -r[2])):
        b = ln[0]
        area = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
        if any(_inter(b, o[0]) > 0.5 * min(area, (o[0][2] - o[0][0]) * (o[0][3] - o[0][1])) for o in out):
            continue
        out.append(ln)
    return _join_rows(sorted(out, key=lambda r: (r[0][1], r[0][0])))


def _join_rows(lines: list[Line]) -> list[Line]:
    """Fragments of one printed line (split at a tile seam) joined: same row, touching or overlapping. Words
    are cut at the middle of the overlap, so a word read by both fragments is kept once."""
    lines = sorted(lines, key=lambda r: r[0][0])
    changed = True
    while changed:
        changed = False
        for i, (a, ta, ca, qa) in enumerate(lines):
            for j, (b, tb, cb, qb) in enumerate(lines):
                if i == j or b[0] < a[0]:
                    continue
                ha, hb = a[3] - a[1], b[3] - b[1]
                vo = min(a[3], b[3]) - max(a[1], b[1])
                if vo < 0.6 * min(ha, hb) or b[0] - a[2] > JOIN_GAP * min(ha, hb) or b[2] <= a[2]:
                    continue
                cut = (max(a[0], b[0]) + min(a[2], b[2])) / 2 if b[0] < a[2] else a[2]
                keep = [w for w, s, e in _spans(ta, a) if (s + e) / 2 < cut] + \
                       [w for w, s, e in _spans(tb, b) if (s + e) / 2 >= cut]
                q = (qa[0], qb[1], qb[2], qa[3])
                merged = ((a[0], min(a[1], b[1]), b[2], max(a[3], b[3])), " ".join(keep), min(ca, cb), q)
                lines = [ln for k, ln in enumerate(lines) if k not in (i, j)] + [merged]
                changed = True
                break
            if changed:
                break
    return sorted(lines, key=lambda r: (r[0][1], r[0][0]))


def _spans(text: str, box: Box) -> list[tuple[str, float, float]]:
    """(word, x start, x end) of each space separated word of a line."""
    w = box[2] - box[0]
    return [(raw, box[0] + a * w, box[0] + b * w) for raw, a, b in _shares(text)]


def _shares(text: str) -> list[tuple[str, float, float]]:
    """(word, start, end) of each word as shares of the line's width, by the widths of its letters: counting
    letters put the marks half a word off in a line of narrow ones."""
    f = font("Medium", 40)
    n = max(1.0, text_width(text, f))
    out, pos = [], 0
    for raw in text.split():
        k = text.find(raw, pos)
        pos = k + len(raw)
        out.append((raw, text_width(text[:k], f) / n if k else 0.0, min(1.0, text_width(text[:pos], f) / n)))
    return out


def _inter(a: Box, b: Box) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def ocr_lines(path: str) -> list[Line]:
    """(box, text, confidence, quad tl tr br bl) of every line read on the still, full resolution pixels,
    cached per path and mtime. [] when the OCR engine is unavailable."""
    try:
        return list(_ocr_cached(os.path.abspath(path), os.path.getmtime(path)))
    except ImportError:
        return []


# ---------------------------------------------------------------- phrase matching

def _next_line(lines: Sequence[Line], i: int) -> Optional[int]:
    """The line read after line i: just below it in the same column."""
    b = lines[i][0]
    h = b[3] - b[1]
    best, gap = None, 2.2 * h
    for j, ln in enumerate(lines):
        c = ln[0]
        if j == i or c[1] <= b[1] + 0.5 * h:
            continue
        ov = min(b[2], c[2]) - max(b[0], c[0])
        if ov < 0.3 * min(b[2] - b[0], c[2] - c[0]):
            continue
        d = c[1] - b[3]
        if -0.3 * h <= d < gap:
            best, gap = j, d
    return best


def _words(text: str) -> list[tuple[str, float, float]]:
    """(token, start share, end share) of each word of an OCR line."""
    out = []
    for raw, a, b in _shares(text):
        tks = tokens(raw)
        for m, tk in enumerate(tks):  # '64-20' is two tokens: each takes its share of the word
            out.append((tk, a + (b - a) * m / len(tks), a + (b - a) * (m + 1) / len(tks)))
    return out


def _sub_quad(q: Quad, a: float, b: float) -> Quad:
    """The part of a line quad between character shares a and b (follows the line's skew)."""
    (tl, tr, br, bl) = [np.asarray(p, np.float64) for p in q]
    top = lambda s: tuple(tl + s * (tr - tl))  # noqa: E731
    bot = lambda s: tuple(bl + s * (br - bl))  # noqa: E731
    return top(a), top(b), bot(b), bot(a)  # type: ignore[return-value]


def _line_quad(ln: Sequence[Any]) -> Quad:
    if len(ln) > 3:
        return ln[3]
    x0, y0, x1, y1 = ln[0]
    return (x0, y0), (x1, y0), (x1, y1), (x0, y1)


def _streams(lines: Sequence[Sequence[Any]]) -> list[list[int]]:
    """The lines in reading order, one list per column: each line and what lies just below it."""
    below = [_next_line(lines, i) for i in range(len(lines))]
    heads = set(range(len(lines))) - set(below)
    seen: set[int] = set()
    out = []
    for i in sorted(heads) + list(range(len(lines))):
        if i in seen:
            continue
        chain, extra = [], 0
        while i is not None and i not in chain and extra <= 12:  # two columns over one line: both go on into it
            extra += i in seen
            chain.append(i)
            i = below[i]
        seen.update(chain)
        out.append(chain)
    return out


def _align(q: str, s: str) -> tuple[int, list[int]]:
    """(edit distance, index in s of each letter of q or -1) of the piece of s nearest to q."""
    a, b = (np.frombuffer(x.encode("utf-32-le"), np.uint32) for x in (q, s))
    idx = np.arange(len(b) + 1, dtype=np.int32)
    D = np.zeros((len(a) + 1, len(b) + 1), np.int32)  # row 0 is free: the piece may start anywhere
    for i in range(1, len(a) + 1):
        D[i, 0] = i
        D[i, 1:] = np.minimum(D[i - 1, 1:] + 1, D[i - 1, :-1] + (b != a[i - 1]))
        D[i] = np.minimum.accumulate(D[i] - idx) + idx
    i, j = len(a), int(np.argmin(D[-1]))
    dist, at = int(D[-1, j]), [-1] * len(a)
    while i > 0:
        if j > 0 and D[i, j] == D[i - 1, j - 1] + (b[j - 1] != a[i - 1]):
            i, j = i - 1, j - 1
            at[i] = j
        elif D[i, j] == D[i - 1, j] + 1:
            i -= 1
        else:
            j -= 1
    return dist, at


_LOOKALIKE = str.maketrans("oli", "011")  # letters read for figures


def _says_the_same(q: Sequence[str], got: Sequence[str]) -> bool:
    """Every figure of the quote is on the page exactly, and neither side denies what the other says: a passage
    one digit or one "not" away reads almost the same and means something else."""
    flat = [w.translate(_LOOKALIKE) for w in got]
    if any(any(ch.isdigit() for ch in w) and w.translate(_LOOKALIKE) not in flat for w in q):
        return False
    return sorted(w for w in q if w in NEGATIONS) == sorted(w for w in got if w in NEGATIONS)


def find_phrase(lines: Sequence[Sequence[Any]], quote: str,
                min_ratio: float = MATCH_MIN) -> Optional[dict[str, Any]]:
    """Where the words are on the page, or None. {"ratio", "text", "words": [axis box per matched word],
    "quads": [quad per matched word], "line_of": [line number per word], "lines": [box per line used]}.
    The quote is laid against each column letter by letter, so misreadings, hyphens and any number of lines
    are no obstacle. One or two words need a closer match (SHORT_MATCH_MIN); figures and denials must agree."""
    q = tokens(quote)
    if not q or not lines:
        return None
    if len(q) <= 2:
        min_ratio = max(min_ratio, SHORT_MATCH_MIN)
    page: list[tuple[str, int, float, float]] = []  # (word, line, start share, end share)
    text, owner = " ", [-1]
    for chain in _streams(lines):
        for li in chain:
            for tk, a, b in _words(lines[li][1]):
                owner += [len(page)] * len(tk) + [-1]
                page.append((tk, li, a, b))
                text += tk + " "
        text += "\n" * COLUMN_COST
        owner += [-1] * COLUMN_COST
    qs = f" {' '.join(q)} "
    dist, at = _align(qs, text)
    ratio = 1 - dist / max(1, len(qs) - 2)
    if ratio < min_ratio:
        return None
    laid: dict[int, int] = {}  # page word -> letters of the quote laid on it
    same: dict[int, int] = {}
    for ch, j in zip(qs, at):
        if j >= 0 and owner[j] >= 0:
            laid[owner[j]] = laid.get(owner[j], 0) + 1
            same[owner[j]] = same.get(owner[j], 0) + (text[j] == ch)
    used = [k for k in sorted(laid) if laid[k] >= 0.5 * len(page[k][0])]
    while used and same[used[0]] < 0.5 * len(page[used[0]][0]):
        used.pop(0)
    while used and same[used[-1]] < 0.5 * len(page[used[-1]][0]):
        used.pop()
    if not used or not _says_the_same(q, [page[k][0] for k in range(used[0], used[-1] + 1) if k in laid]):
        return None
    win = [page[k] for k in used]
    quads = [_sub_quad(_line_quad(lines[li]), a, b) for _, li, a, b in win]
    rows = list(dict.fromkeys(li for _, li, _, _ in win))
    return {"ratio": ratio, "words": [_quad_box(qd) for qd in quads], "quads": quads,
            "line_of": [rows.index(li) for _, li, _, _ in win], "lines": [lines[li][0] for li in rows],
            "text": " ".join(w[0] for w in win)}


# ---------------------------------------------------------------- mark form and timing

def is_figure(text: str) -> bool:
    """A figure, a date or a signature: ringed, not underlined."""
    if "signature" in text.lower() or DATE_RE.search(text):
        return True
    chars = [ch for ch in text if ch.isalnum()]
    return bool(chars) and sum(ch.isdigit() for ch in chars) >= 0.5 * len(chars)


def mark_form(text: str, n_words: int, n_lines: int) -> str:
    """ring | underline | highlight | block, chosen by the passage."""
    if is_figure(text):
        return "ring"
    if n_words <= 4 and n_lines == 1:
        return "underline"
    return "highlight" if n_lines <= 2 else "block"


def word_times(job: Any, cue: Any) -> list[tuple[float, float]]:
    """(start, end) clip seconds of each narration word of the cue's anchor: from job.extra "words" (narration
    words, start/end seconds) and "clip_start", else the anchor span split evenly by its tokens."""
    el = job.spec.elements[cue.index]
    words, c0 = job.extra.get("words"), job.extra.get("clip_start")
    if words and c0 is not None and cue.found:
        span = anchor_span(el.anchor, words, near=c0 + cue.word)
        if span is not None and abs(span[0] - c0 - cue.word) < 0.05:
            got = [(float(_w(w, "start")) - c0, float(_w(w, "end")) - c0) for w in words
                   if span[0] - 1e-3 <= float(_w(w, "start")) <= span[1] + 1e-3]
            if got:
                return got
    n = max(1, len(tokens(el.anchor or el.text)))
    d = max(0.3, cue.word_end - cue.word) / n
    return [(cue.word + k * d, cue.word + (k + 1) * d) for k in range(n)]


def _w(w: Any, k: str) -> Any:
    return w[k] if isinstance(w, dict) else getattr(w, k)


def read_progress(t: float, times: Sequence[tuple[float, float]]) -> float:
    """0..1 share of the passage read at t: whole words done plus the share of the word being spoken."""
    if not times:
        return 0.0
    done = 0.0
    for a, b in times:
        if t >= b:
            done += 1
        elif t > a:
            done += (t - a) / max(1e-3, b - a)
            break
        else:
            break
    return done / len(times)


@dataclass
class Target:
    """One passage on the page the camera moves to and marks."""

    index: int  # element index
    text: str
    form: str
    hit: dict
    times: list[tuple[float, float]]
    box: Box  # page pixels (a signature: the name with the space above it)
    lh: float  # line height, page pixels
    s: float = 1.0  # camera scale at rest on it
    c: np.ndarray = field(default_factory=lambda: np.zeros(2))
    t0: float = 0.0  # move starts
    t1: float = 0.0  # camera at rest on it
    card: Any = None  # a quoted passage: lifted out of the page (Card)

    @property
    def start(self) -> float:
        return self.times[0][0]

    @property
    def end(self) -> float:
        return max(self.times[-1][1], self.start + (0.7 if self.form == "ring" else 0.3))


def _line_height(hit: dict) -> float:
    return float(np.median([b[3] - b[1] for b in hit["lines"]]))


def _hit_box(hit: dict) -> Box:
    q = np.array([p for qd in hit["quads"] for p in qd], np.float64)
    return float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())


def locate(lines: Sequence[Line], text: str) -> Optional[tuple[dict, Box, float]]:
    """(hit, box, line height) of a passage or a signature on the page. A signature is found by the name typed
    under it ('signature Albert Einstein'), and ringed with the space above the name.
    shortcut: assumes the hand signature sits just above the typed name, as in a typed letter; a page where it
    stands elsewhere is ringed at the name; upgrade with a stroke detector if signatures matter."""
    sig = "signature" in text.lower()
    words = re.sub(r"(?i)\bsignature\b|[:,]", " ", text).strip() if sig else text
    hit = find_phrase(lines, words) if words else None
    if hit is None:
        return None
    lh = _line_height(hit)
    x0, y0, x1, y1 = _hit_box(hit)
    if sig:
        y0 -= 2.4 * lh
        x1 += 0.45 * (x1 - x0)  # a hand runs on past the typed name
    return hit, (x0, y0, x1, y1), lh


def crowded_below(lines: Sequence[Line], box: Box, lh: float) -> bool:
    """Another line starts within half a line height under the box and overlaps it sideways."""
    for ln in lines:
        b = ln[0]
        if b[1] > box[1] + 0.5 * lh and b[1] - box[3] < 0.5 * lh and min(b[2], box[2]) - max(b[0], box[0]) > 0:
            return True
    return False


def line_reach(lines: Sequence[Line], hit: dict) -> float:
    """Half the height a line of the passage may take without touching the next one (OCR boxes overlap)."""
    lh = _line_height(hit)
    out = 0.62 * lh
    for b in hit["lines"]:
        for ln in lines:
            c, d = ln[0], abs((ln[0][1] + ln[0][3]) - (b[1] + b[3])) / 2
            if d > 0.4 * lh and min(b[2], c[2]) - max(b[0], c[0]) > 0:
                out = min(out, 0.53 * d)
    return out


def standalone(lines: Sequence[Line], hit: dict) -> bool:
    """The passage is all its line says (a label, a heading), not words inside running text."""
    n = len(hit["quads"])
    for b in hit["lines"]:
        ln = next((x for x in lines if x[0] == b), None)
        if ln is not None and len(tokens(ln[1])) > n + 1:
            return False
    return True


def headline(lines: Sequence[Line]) -> Optional[Box]:
    """The box of the largest type read on the page (masthead, headline, letterhead), None when nothing is read."""
    got = [ln for ln in lines if ln[2] >= 0.7 and len(ln[1]) >= 3]
    return max(got, key=lambda ln: ln[0][3] - ln[0][1])[0] if got else None


def _doc_path(spec: Any, extra: Optional[dict]) -> Optional[str]:
    """The document still's path before the job exists: extra["pictures"] (element index -> path or PictureRef)
    when the caller passes it, else the element's picture when it is a file."""
    for i, e in enumerate(spec.elements):
        if e.role != "document":
            continue
        got = ((extra or {}).get("pictures") or {}).get(i)
        got = getattr(got, "path", got)
        if got and Path(str(got)).is_file():
            return str(got)
        if e.picture and Path(e.picture).is_file():
            return e.picture
        return None
    return None


# ---------------------------------------------------------------- a quoted passage

class Card:
    """The lines of a quoted passage cut out of the page, straightened and enlarged on a framed card that rises
    from their place as the view arrives. The highlight sweeps on it; one too tall for the view scrolls."""

    def __init__(self, owner: "DocumentFocus", tg: Target, s: float) -> None:
        self.o, self.tg = owner, tg
        q = np.array(tg.hit["quads"][0], np.float64)
        ang = math.atan2(q[1][1] - q[0][1], q[1][0] - q[0][0])
        x0, y0, x1, y1 = tg.box
        # cut between the lines, so no sliver of the line above or below comes along, then a margin of clean paper
        half = line_reach(owner.lines, tg.hit)
        rows = [(b[1] + b[3]) / 2 for b in tg.hit["lines"]]
        if len(rows) > 1 or abs(ang) < 0.01:
            y0, y1 = min(rows) - half, max(rows) + half
        edge = 0.12 * tg.lh
        inner = int((x1 - x0 + 2 * edge) * s), int((y1 - y0) * s)
        mx, my = int(0.48 * tg.lh * s), int(0.3 * tg.lh * s)
        w, tall = inner[0] + 2 * mx, inner[1] + 2 * my
        self.w, self.lh, self.my = w, tg.lh * s, my
        self.n = self.rows = len(rows)  # a passage too tall for the view shows as many whole lines as it can
        self.step = inner[1] / self.rows
        if tall > owner.vh * CARD_H:
            self.n = min(self.rows, max(1, int((owner.vh * CARD_H - 2 * my) / self.step)))
        self.h = tall if self.n == self.rows else int(self.n * self.step) + 2 * my
        cos, sin = math.cos(-ang) * s, math.sin(-ang) * s
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        self.M = np.array([[cos, -sin, w / 2 - cos * cx + sin * cy], [sin, cos, tall / 2 - sin * cx - cos * cy]], np.float64)
        sc, lvl = 1.0, owner.img
        while sc / 2 >= s:  # a large scan is halved first, else its type breaks up
            sc, lvl = sc / 2, cv2.resize(lvl, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        cut = cv2.warpAffine(lvl, np.hstack([self.M[:, :2] / sc, self.M[:, 2:]]), (w, tall),
                             flags=cv2.INTER_CUBIC if s > sc else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        light = cut[my:tall - my, mx:w - mx].reshape(-1, 3)
        light = light[light.sum(axis=1) >= np.percentile(light.sum(axis=1), 60)]
        self.img = np.empty_like(cut)
        self.img[...] = np.median(light, axis=0).astype(np.uint8)
        soft = np.zeros((tall, w), np.uint8)
        soft[my:tall - my, mx:w - mx] = 255
        soft = cv2.cvtColor(cv2.GaussianBlur(soft, (0, 0), max(1.0, 0.04 * tg.lh * s)), cv2.COLOR_GRAY2RGB).astype(np.float32) / 255
        self.img = (self.img * (1 - soft) + cut * soft).astype(np.uint8)
        self.quads = [np.hstack([np.asarray(qd, np.float64), np.ones((4, 1))]) @ self.M.T for qd in tg.hit["quads"]]
        front = self.img[:self.h].copy()
        front[self.h - my:] = self.img[0, 0]
        self.frame = framed(front, w, self.h, owner.house, owner.OH / 1080)
        # beside the passage's own place on the page when there is room, so both are seen
        up = (y0 + y1) / 2 > owner.img.shape[0] / 2
        room = max(0.0, (owner.vh - self.h) / 2 - owner.px(24))
        self.at = (owner.vc[0], owner.vc[1] + (-1 if up else 1) * min(room, 0.14 * owner.vh))

    def draw(self, frame: np.ndarray, t: float, s: float, c: np.ndarray, op: float) -> None:
        o, tg = self.o, self.tg
        u = ez.ease_in_out_cubic(ez.progress(t, tg.t0 + 0.25 * (tg.t1 - tg.t0), tg.t1))
        if u <= 0.01 or op <= 0.01:
            return
        p = o._read(t, tg)
        # it scrolls a whole line at a time, as the reading passes the middle of the card
        down = ez.clamp01((p * self.rows - self.n / 2) / max(1, self.rows - self.n)) * (self.rows - self.n)
        off = int(round((int(down) + ez.ease_in_out_cubic(ez.clamp01((down % 1 - 0.6) / 0.4))) * self.step))
        x0, y0, x1, y1 = tg.box
        place = o._to_frame([[(x0 + x1) / 2, (y0 + y1) / 2]], s, c)[0]
        k = ez.lerp(tg.lh * s / self.lh, 1.0, u)  # from its size on the page to the card's
        x, y = ez.lerp(place[0], self.at[0], u), ez.lerp(place[1], self.at[1], u)
        w, h = max(2, int(self.w * k)), max(2, int(self.h * k))
        left, top = int(round(x - w / 2)), int(round(y - h / 2))
        op *= ez.clamp01(u * 4)
        spr = self.frame
        if k < 0.999:
            f = w / self.w
            arr = cv2.resize(spr.arr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            blit(frame, Sprite(arr, 0), x - arr.shape[1] / 2, y - arr.shape[0] / 2, op)
            return
        edge = (spr.arr.shape[1] - self.w) / 2, (spr.arr.shape[0] - self.h) / 2
        blit(frame, Sprite(spr.arr, 0), left - edge[0], top - edge[1], op)
        lo, hi = top + self.my, top + h - self.my
        if off:  # scrolled: the lines now being read
            m = max(4, w // 40)
            frame[lo:hi, left + m:left + w - m] = self.img[off + self.my:off + h - self.my, m:w - m]
        if p > 0:
            qs = []
            for q in o._read_quads(tg, p, self.quads):
                q = q + [left, top - off]
                if self.n == self.rows:
                    qs.append(q)
                elif q[:, 1].max() > lo + 2 and q[:, 1].min() < hi - 2:
                    q[:, 1] = np.clip(q[:, 1], lo, hi)
                    qs.append(q)
            o._sweep(frame, qs, self.lh, 0.75 * op)


# ---------------------------------------------------------------- layout

@register(LayoutKind.document_focus)
class DocumentFocus(LayoutComp):
    """A real document: recognised whole, explored, its passages marked as they are spoken."""

    panel_size = (0.36, 0.46)

    @classmethod
    def panel_share(cls, spec: Any, extra: Optional[dict] = None) -> tuple[float, float]:
        """(w, h) share of a 1920x1080 frame. Shown for its look the panel has the page's own shape, so the page
        fills it. With passages to mark it is sized so each reads at the type floor, at no more than MAX_UP times
        the scan's pixels; when that needs more than 0.56 x 0.6 of the frame the comp does not fit and the stage
        shows it full frame."""
        W, H = 1920, 1080
        path = _doc_path(spec, extra)
        if path is None:
            return cls.panel_size
        from PIL import Image
        with Image.open(path) as im:
            iw, ih = im.size
        src = next((e.text.strip() for e in spec.elements if e.role == "source"), "")
        f = font("Medium", MIN_LABEL_PX)

        def under(w: float) -> float:
            """Height of the source label's strip in a panel w wide."""
            return (len(wrap(src, f, max(1.0, w - 24), 0.0)) * 1.12 * f.size + 30) if src else 0.0

        def look() -> tuple[float, float]:
            h = min(0.56 * H, 0.46 * W * ih / iw)
            for _ in range(3):  # the label takes its height from the page
                w = max(0.2 * W, h * iw / ih)
                h = min(h, 0.62 * H - under(w))
            return round(w / W, 3), round((h + under(w)) / H, 3)

        if (spec.purpose or "evidence") == "period":
            return look()
        lines = ocr_lines(path)
        need_w = need_h = 0.0
        for e in spec.elements:
            if e.role not in ("quote", "mark") or not e.text.strip():
                continue
            got = locate(lines, e.text)
            if got is None:
                continue
            _, (x0, y0, x1, y1), lh = got
            s = MIN_LABEL_PX * SLACK / lh
            if s > MAX_UP:
                return look()  # too small in the scan to be read at any size
            tall = min(y1 - y0, 3.2 * lh) if e.role == "quote" else y1 - y0  # a lifted passage scrolls
            need_w = max(need_w, (x1 - x0 + 1.2 * lh) * s / CARD_W)
            need_h = max(need_h, (tall + 0.5 * lh) * s / CARD_H)
        if need_w <= 0:
            return look()
        w = max(need_w * 1.02, 0.30 * W)
        h = max(need_h * 1.02, 0.4 * H - under(w)) + under(w)
        return round(min(w / W, 0.56), 3), round(min(h / H, 0.6), 3)

    def make_ground(self) -> Optional[np.ndarray]:
        """The shot's own picture, dark and out of focus, behind a page that does not fill the frame; the page's own
        in a panel. Never empty black bars."""
        doc = self.job.first("document")
        ref = self.job.pictures.get(doc[0]) if doc else None
        path = None if self.panel else self.job.extra.get("behind")
        if path is None and (ref is None or ref.media != "image"):
            return super().make_ground()
        small = cover(_still(path or ref.path), max(8, self.W // 6), max(8, self.H // 6))
        return cv2.resize(darken(small, 0.32, max(1.0, self.W / 6 / 60)), (self.W, self.H), interpolation=cv2.INTER_CUBIC)

    def setup(self) -> None:
        job = self.job
        self.purpose = self.spec.purpose or "evidence"
        doc, self.src_el = job.first("document"), job.first("source")
        self.floor = MIN_LABEL_PX * self.OH / 1080.0
        self.fit_ok = True
        self.targets: list[Target] = []
        self.src, self.view = None, self.box
        ref = job.pictures.get(doc[0]) if doc else None
        if doc is None or ref is None or ref.media != "image":
            job.missing.append("document_focus: no real document still (missing, generated or a clip)")
            return
        self.img = _still(ref.path)
        self._place_source()
        self._setup_page(ref.path)
        if self.purpose == "evidence" and self.targets and self.src is None:
            job.notes.append("document_focus: evidence shown without a source label (none given)")

    # ------------------------------------------------------------ the page

    def _place_source(self) -> None:
        """The source label where it covers nothing: a strip under the page in a panel; full frame beside an upright
        page, else in a strip under it. What is left of the box is the view the page is shown in."""
        ih, iw = self.img.shape[:2]
        x0, y0, x1, y1 = (0.0, 0.0, float(self.W), float(self.H)) if self.panel else self.box
        self.view, self.foot = (x0, y0, x1, y1), self.H  # nothing of the page is painted below the foot
        if self.src_el is None or not self.src_el[1].text.strip() or self.src_el[2].appear >= NEVER / 10:
            return
        pad = self.fs(14, 12)

        def chip(w: float, most: int) -> Sprite:
            return self.label(self.src_el[1].text, 34, "paper", "Medium", caps=False, max_w=w - 2 * pad, most=most)
        # as wide as the page grows behind a lifted passage; a view that visits a mark fills the frame's width
        grown = 1e9 if self.job.first("mark") and self.purpose != "period" else max(1.2, LEAN * (1 + DRIFT * self.dur))
        side = (x1 - x0 - min(x1 - x0, iw * (y1 - y0) / ih * grown)) / 2 - self.px(20)
        if not self.panel and side >= 0.17 * self.W:
            spr = chip(side, 5)
            self.src = (spr, self.src_el[2], x0, y1 - spr.h - 2 * pad, pad)
            return
        spr = chip(x1 - x0, 5 if self.panel else 2)
        h = spr.h + 2 * pad
        self.view = (x0, y0, x1, y1 - h - (0 if self.panel else self.px(16)))
        self.src = (spr, self.src_el[2], x0, y1 - h, pad)
        self.foot = int(self.view[3] + (0 if self.panel else self.px(4)))

    def _setup_page(self, path: str) -> None:
        job = self.job
        ih, iw = self.img.shape[:2]
        x0, y0, x1, y1 = self.view
        self.vw, self.vh, self.vc = x1 - x0, y1 - y0, ((x0 + x1) / 2, (y0 + y1) / 2)
        self.s0 = min(self.vw / iw, self.vh / ih)  # whole page in the view
        fill = max(self.vw / iw, self.vh / ih)
        wanted = [(i, e, c) for i, e, c in job.els("quote") + job.els("mark") if e.text.strip()]
        wanted.sort(key=lambda r: (r[2].word, r[0]))
        if self.purpose == "period":
            if wanted:
                job.notes.append("document_focus: period (atmosphere): no marks, no claim about the text")
            wanted = []
        lines = self.lines = ocr_lines(path)
        small, too_small = [], []
        for i, e, c in wanted:
            if c.appear >= NEVER / 10:
                continue  # spoken outside this clip (make_job noted it)
            got = locate(lines, e.text)
            if got is None:
                job.notes.append(f"document_focus: '{e.text}' is not legible on the page: not marked")
                continue
            hit, box, lh = got
            lift = e.role == "quote"
            pw, ph = box[2] - box[0], box[3] - box[1]
            s_max = min(self.vw * CARD_W / (pw + 1.2 * lh), MAX_UP, 1e9 if lift else self.vh * 0.7 / ph)
            if lh * s_max < self.floor * 0.995:
                (small if self.panel and lh * min(0.75 * job.width / (pw + 1.2 * lh), MAX_UP) >= self.floor else
                 too_small).append(e.text)
                continue
            # large in the view, but never past CONTEXT times the floor: the page around it stays seen
            rest = min(self.vw * (CARD_W if lift else 0.7) / (pw + 1.2 * lh), self.vh * 0.4 / ph,
                       self.floor * (CONTEXT if lift else NEAR) / lh)
            s = float(np.clip(rest, self.floor * SLACK / lh, s_max))
            n_lines = len(hit["lines"])
            form = "highlight" if lift else mark_form(e.text, len(hit["quads"]), n_lines)
            if form == "underline" and (standalone(lines, hit) or crowded_below(lines, box, lh)):
                form = "highlight"  # a line would run through what lies just under it
            t = Target(i, e.text, form, hit, word_times(job, c), box, lh, max(s, self.s0))
            mid = np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])
            if lift:  # the page only leans toward the passage: it stays whole, or nearly, behind the card
                t.card, t.s = Card(self, t, s), self.s0 * (1.04 if self.panel else LEAN)
                mid = np.array([iw / 2, ih / 2]) * 0.4 + mid * 0.6
            t.c = self._clamp(mid, t.s)
            self.targets.append(t)
            job.notes.append(f"document_focus: '{e.text}' found on the page (match {hit['ratio']:.2f}), "
                             f"{'lifted out, ' if lift else ''}{form}")
        if small:
            job.notes.append("document_focus: the text is too small to read at this panel size: shown for its "
                             "look only, no marks")
            self.targets, self.fit_ok = [], False
        if too_small:
            job.notes.append(f"document_focus: too small to read even at {MAX_UP:g}x the scan: "
                             + ", ".join(f"'{x}'" for x in too_small) + " not marked")
        if wanted and not self.targets and not small:
            job.notes.append("document_focus: nothing on the page can be marked: shown as period colour")
        self.colour = not self.targets
        if self.colour and self.panel and fill <= 1.4 * self.s0:
            self.s0 = fill  # the panel is the page
        elif self.colour and not self.panel:
            self.s0 *= 0.98  # room for the tilt
        self._plan_camera()
        self._build_levels()
        self._build_masks()

    def _clamp(self, c: np.ndarray, s: float) -> np.ndarray:
        """A view centre that leaves no empty ground inside the box when the page is larger than it."""
        ih, iw = self.img.shape[:2]
        out = []
        for v, size, half in ((c[0], iw, self.vw / 2 / s), (c[1], ih, self.vh / 2 / s)):
            out.append(float(np.clip(v, half, size - half)) if size >= 2 * half else size / 2)
        return np.array(out)

    def _plan_camera(self) -> None:
        """Move windows: the page is seen whole first, then the view reaches each target as its first word is
        spoken; words that come sooner than that wait for no one, the highlight catches up (_read). A page shown
        for its look pushes slowly toward its largest type (masthead, letterhead)."""
        ih, iw = self.img.shape[:2]
        self.c0 = np.array([iw / 2, ih / 2])
        prev = 0.0
        for k, t in enumerate(self.targets):
            if k == 0:
                seen = max(0.4, min(SEEN_S, 0.45 * t.start))
                t.t0 = min(max(seen, t.start - 0.1 - MOVE_S), HOLD_S)
                t.t1 = min(max(t.start - 0.1, t.t0 + 0.55), t.t0 + MOVE_S)
            else:
                t.t1 = max(t.start - 0.1, prev + 0.35)
                t.t0 = min(max(prev + 0.25, t.t1 - MOVE_S), t.t1 - 0.3)
            prev = max(t.t1, t.start)
        if not self.targets:
            self.c0 = self._clamp(np.array([iw / 2, 0.0]), self.s0)  # a page cut to its panel shows its head, not its middle
            hb = headline(self.lines)
            to = np.array([(hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2]) if hb else np.array([iw / 2, ih * 0.42])
            self.push_c = self._clamp(self.c0 + (to - self.c0) * 0.6, self.s0 * 1.1)

    def _read(self, t: float, tg: Target) -> float:
        """0..1 of the passage read: with the narration words, once the view has arrived."""
        return read_progress(t, tg.times) * ez.ease_out_cubic(ez.progress(t, tg.t1 - 0.15, tg.t1 + 0.5))

    def camera(self, t: float) -> tuple[float, np.ndarray]:
        """(scale, page point at the box centre) at t."""
        if not self.targets:
            u = ez.ease_in_out_sine(ez.clamp01(t / max(self.dur, 1e-3)))
            return self.s0 * (1 + 0.1 * u), self.c0 + (self.push_c - self.c0) * u
        s, c, rest = self.s0, self.c0, 0.0
        for tg in self.targets:
            if t < tg.t0:
                break
            s_from = s * (1 + DRIFT * (tg.t0 - rest))
            u = ez.ease_in_out_cubic(ez.progress(t, tg.t0, tg.t1))
            s, c = s_from * (tg.s / s_from) ** u, c + (tg.c - c) * u
            if t < tg.t1:
                return s, c
            s, c, rest = tg.s, tg.c, tg.t1
        return s * (1 + DRIFT * (t - rest)), c

    def _build_levels(self) -> None:
        """The page at halving sizes, so every frame is one warp from a level at or just above the scale."""
        self.levels = [(1.0, self.img)]
        sc, img = 1.0, self.img
        while sc / 2 >= max(self.s0 * 0.9, 1e-3) and min(img.shape[:2]) > 64:
            img = cv2.resize(img, (max(1, img.shape[1] // 2), max(1, img.shape[0] // 2)), interpolation=cv2.INTER_AREA)
            sc /= 2
            self.levels.append((sc, img))
        self.levels.sort(key=lambda r: r[0])

    def _level(self, s: float) -> tuple[float, np.ndarray]:
        for sc, img in self.levels:
            if sc >= s * 0.98:
                return sc, img
        return self.levels[-1]

    def _build_masks(self) -> None:
        """Per target, where the page stays bright (low resolution, warped with the page each frame)."""
        ih, iw = self.img.shape[:2]
        self.mf = min(1.0, 640 / max(ih, iw))
        mh, mw = max(1, int(ih * self.mf)), max(1, int(iw * self.mf))
        self.masks = []
        for t in self.targets:
            m = np.zeros((mh, mw), np.float32)
            pad = 0.45 * t.lh * self.mf
            for qd in t.hit["quads"]:
                pts = np.array(qd, np.float64) * self.mf
                cv2.fillPoly(m, [np.round(pts).astype(np.int32)], 1.0)
            if t.form == "ring" or "signature" in t.text.lower():
                x0, y0, x1, y1 = (np.array(t.box) * self.mf).astype(int)
                cv2.rectangle(m, (x0, y0), (x1, y1), 1.0, -1)
            m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(1, int(pad * 2)),) * 2))
            self.masks.append(cv2.GaussianBlur(m, (0, 0), max(1.5, 1.4 * pad)))
        self.ones = np.ones((mh, mw), np.float32)

    def _mask(self, t: float) -> Optional[np.ndarray]:
        if not self.targets:
            return None
        m = None
        for k, tg in enumerate(self.targets):
            if t < tg.t0:
                break
            u = ez.ease_in_out_cubic(ez.progress(t, tg.t0 + 0.3 * (tg.t1 - tg.t0), tg.t1 + 0.2))
            prev = self.masks[k - 1] if k else self.ones
            m = self.masks[k] if u >= 1 else prev * (1 - u) + self.masks[k] * u
        return m

    def _page(self, frame: np.ndarray, t: float) -> tuple[float, np.ndarray]:
        s, c = self.camera(t)
        if self.colour and not self.panel:
            self._tilted(frame, t, s, c)
            return s, c
        bx, by = self.vc
        ih, iw = self.img.shape[:2]
        X0, Y0, X1, Y1 = bx - c[0] * s, by - c[1] * s, bx + (iw - c[0]) * s, by + (ih - c[1]) * s
        b = max(2, int(round(self.house.frame_px * self.OH / 1080)))
        o = self.px(10)
        sx0, sy0 = max(0, int(X0 - b + o)), max(0, int(Y0 - b + o))
        sx1, sy1 = min(self.W, int(X1 + b + o)), min(frame.shape[0], int(Y1 + b + o))
        if X0 > 0 or Y0 > 0 or X1 < self.W or Y1 < frame.shape[0]:  # hard drop shadow, then the paper border
            if sx1 > sx0 and sy1 > sy0:
                frame[sy0:sy1, sx0:sx1] >>= 1
            cv2.rectangle(frame, (int(X0 - b), int(Y0 - b)), (int(X1 + b), int(Y1 + b)), self.house.rgb("paper"), -1)
        rx0, ry0 = max(0, int(math.ceil(X0))), max(0, int(math.ceil(Y0)))
        rx1, ry1 = min(self.W, int(X1)), min(frame.shape[0], int(Y1))
        if rx1 <= rx0 or ry1 <= ry0:
            return s, c
        sc, lvl = self._level(s)
        k = s / sc
        # warp only the visible page rectangle (an offset matrix into the ROI)
        m = np.array([[k, 0, bx - c[0] * s - rx0], [0, k, by - c[1] * s - ry0]], np.float64)
        roi = cv2.warpAffine(lvl, m, (rx1 - rx0, ry1 - ry0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        mask = self._mask(t)
        if mask is not None:
            km = s / self.mf
            mm = np.array([[km, 0, bx - c[0] * s - rx0], [0, km, by - c[1] * s - ry0]], np.float64)
            w = cv2.warpAffine(mask, mm, (rx1 - rx0, ry1 - ry0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            keep = KEEP[self.purpose]
            f = cv2.convertScaleAbs(w, alpha=255 * (1 - keep), beta=255 * keep)  # uint8 brightness kept
            roi = cv2.multiply(roi, cv2.cvtColor(f, cv2.COLOR_GRAY2RGB), scale=1 / 255.0)
        frame[ry0:ry1, rx0:rx1] = roi
        return s, c

    def _tilted(self, frame: np.ndarray, t: float, s: float, c: np.ndarray) -> None:
        """The page lying askew over the picture, framed, turning a little as it comes nearer."""
        ih, iw = self.img.shape[:2]
        ang = math.radians(TILT + 0.9 * ez.ease_in_out_sine(ez.clamp01(t / max(self.dur, 1e-3))))
        cos, sin = math.cos(ang) * s, math.sin(ang) * s
        mid = self.c0 + (c - self.c0) * 0.35  # its middle stays near the frame's: a framed page is seen whole
        M = np.array([[cos, -sin, self.vc[0] - cos * mid[0] + sin * mid[1]],
                      [sin, cos, self.vc[1] - sin * mid[0] - cos * mid[1]]], np.float64)
        b = self.house.frame_px * self.OH / 1080 / s

        def corners(m: float) -> np.ndarray:
            return np.array([(-m, -m, 1), (iw + m, -m, 1), (iw + m, ih + m, 1), (-m, ih + m, 1)], np.float64) @ M.T
        far = corners(b + self.px(80) / s)  # nothing is painted beyond the shadow's reach
        x0, y0 = (max(0, int(v)) for v in far.min(0))
        x1, y1 = (min(m, int(v) + 1) for m, v in zip((self.W, self.H), far.max(0)))
        frame = frame[y0:y1, x0:x1]
        h, w = frame.shape[:2]
        M[:, 2] -= (x0, y0)
        k = 8  # a soft shadow, drawn small
        sh = np.zeros((h // k + 1, w // k + 1), np.uint8)
        cv2.fillPoly(sh, [np.round((corners(b) + self.px(12)) / k).astype(np.int32)], 165)
        sh = cv2.resize(cv2.GaussianBlur(sh, (0, 0), max(1.0, self.px(22) / k)), (w, h), interpolation=cv2.INTER_LINEAR)
        cv2.multiply(frame, cv2.cvtColor(255 - sh, cv2.COLOR_GRAY2RGB), dst=frame, scale=1 / 255.0)
        fill_poly(frame, [corners(b)], self.house.rgb("paper"))
        sc, lvl = self._level(s)
        cv2.warpAffine(lvl, np.hstack([M[:, :2] / sc, M[:, 2:]]), (w, h), dst=frame, flags=cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_TRANSPARENT)

    # ------------------------------------------------------------ marks

    def _to_frame(self, pts: Any, s: float, c: np.ndarray) -> np.ndarray:
        bx, by = self.vc
        p = np.asarray(pts, np.float64)
        return np.stack([bx + (p[..., 0] - c[0]) * s, by + (p[..., 1] - c[1]) * s], -1)

    def _marks(self, frame: np.ndarray, t: float, s: float, c: np.ndarray) -> None:
        for k, tg in enumerate(self.targets):
            nxt = self.targets[k + 1].start if k + 1 < len(self.targets) else NEVER
            if tg.card is not None:
                gone = ez.progress(t, self.targets[k + 1].t0, self.targets[k + 1].t0 + 0.5) if nxt < NEVER else 0.0
                tg.card.draw(frame, t, s, c, 1 - ez.ease_in_out_sine(gone))
                continue
            if t < tg.start:
                break  # later marks are later still: never before their own first word
            p = self._read(t, tg) if tg.form != "ring" else ez.ease_in_out_sine(ez.progress(t, tg.start, tg.end))
            if p <= 0:
                continue
            op = 1 - (1 - QUIET) * ez.progress(t, nxt, nxt + 0.4)
            lh = tg.lh * s
            getattr(self, f"_{tg.form}")(frame, tg, p, op, s, c, lh)

    def _word_spans(self, tg: Target, p: float, s: float, c: np.ndarray) -> list[np.ndarray]:
        return self._read_quads(tg, p, [self._to_frame(q, s, c) for q in tg.hit["quads"]])

    @staticmethod
    def _read_quads(tg: Target, p: float, qs: list[np.ndarray]) -> list[np.ndarray]:
        """Quads of the words read so far (the last one partly), each reaching the next word on its line."""
        lo = tg.hit["line_of"]
        n, out = len(qs), []
        for j, q in enumerate(qs):
            share = ez.clamp01(p * n - j)
            if share <= 0:
                break
            tl, tr, br, bl = q
            if share >= 1 and j + 1 < n and lo[j + 1] == lo[j]:
                tr, br = qs[j + 1][0], qs[j + 1][3]
            out.append(np.array([tl, tl + (tr - tl) * share, bl + (br - bl) * share, bl]))
        return out

    def _ink(self, frame: np.ndarray, polys: list[np.ndarray], alpha: float, mode: str = "fill",
             thick: int = 1, color: Optional[tuple] = None) -> None:
        """Draw anti-aliased polygons or polylines on a region of the frame at alpha (amber by default);
        mode "multiply" tints the paper like a highlighter while dark type stays dark."""
        if not polys:
            return
        allp = np.concatenate([np.asarray(q).reshape(-1, 2) for q in polys])
        pad = thick + 4
        x0, y0 = max(0, int(allp[:, 0].min()) - pad), max(0, int(allp[:, 1].min()) - pad)
        x1, y1 = min(self.W, int(allp[:, 0].max()) + pad + 1), min(frame.shape[0], int(allp[:, 1].max()) + pad + 1)
        if x1 <= x0 or y1 <= y0:
            return
        m = np.zeros((y1 - y0, x1 - x0), np.uint8)
        sh = 4  # sub-pixel bits
        for q in polys:
            pts = np.round((np.asarray(q).reshape(-1, 2) - [x0, y0]) * (1 << sh)).astype(np.int32)
            if mode == "line":
                cv2.polylines(m, [pts], False, 255, max(1, thick), cv2.LINE_AA, sh)
            else:
                cv2.fillPoly(m, [pts], 255, cv2.LINE_AA, sh)
        a = (m.astype(np.float32) / 255.0 * alpha)[..., None]
        roi = frame[y0:y1, x0:x1].astype(np.float32)
        col = np.array(color or self.house.rgb("accent"), np.float32)
        top = roi * (col / 255.0) if mode == "multiply" else col
        frame[y0:y1, x0:x1] = (roi * (1 - a) + top * a).astype(np.uint8)

    def _thick(self, lh: float, share: float, lo: float, hi: float) -> int:
        k = self.OH / 1080.0
        return int(round(float(np.clip(share * lh, lo * k, hi * k))))

    def _underline(self, frame, tg, p, op, s, c, lh) -> None:  # noqa: ANN001
        th = self._thick(lh, 0.09, 4, 10)
        lines = []
        for q in self._word_spans(tg, p, s, c):
            tl, tr, br, bl = q
            down = (bl - tl) / max(1e-3, np.linalg.norm(bl - tl))
            off = down * (0.12 * lh + th / 2)
            lines.append(np.array([bl + off, br + off]))
        self._ink(frame, lines, 0.55 * op, "line", th + 4, self.house.rgb("ink"))
        self._ink(frame, lines, op, "line", th)

    def _highlight(self, frame, tg, p, op, s, c, lh, alpha: float = 0.9) -> None:  # noqa: ANN001
        self._sweep(frame, self._word_spans(tg, p, s, c), lh, alpha * op)

    def _sweep(self, frame: np.ndarray, quads: list[np.ndarray], lh: float, alpha: float) -> None:
        polys = []
        for tl, tr, br, bl in quads:
            e = (bl - tl) / max(1e-3, np.linalg.norm(bl - tl)) * 0.07 * lh
            polys.append(np.array([tl - e, tr - e, br + e, bl + e]))
        self._ink(frame, polys, alpha, "multiply")

    def _block(self, frame, tg, p, op, s, c, lh) -> None:  # noqa: ANN001
        self._highlight(frame, tg, p, op, s, c, lh, alpha=0.5)
        x0, y0, x1, y1 = tg.box
        th = self._thick(lh, 0.14, 5, 12)
        a = self._to_frame([[x0 - 0.6 * tg.lh, y0], [x0 - 0.6 * tg.lh, y1]], s, c)
        bar = np.array([a[0], a[0] + (a[1] - a[0]) * p])
        self._ink(frame, [bar], op, "line", th)

    def _ring(self, frame, tg, p, op, s, c, lh) -> None:  # noqa: ANN001
        """A hand-drawn feeling ellipse drawn on around the figure: starts upper left, slight wobble, closes
        past its start."""
        x0, y0, x1, y1 = tg.box
        quad = tg.hit["quads"][0]
        ang = math.atan2(quad[1][1] - quad[0][1], quad[1][0] - quad[0][0])
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) / 2 + 0.5 * tg.lh, (y1 - y0) / 2 + 0.45 * tg.lh
        # round one line an oval; round several a fuller shape, whose shoulders clear the corners of the text
        full = 2.0 if y1 - y0 < 1.5 * tg.lh else 4.0
        grow = max(1.0, (((x1 - x0) / 2 / rx) ** full + ((y1 - y0) / 2 / ry) ** full) ** (1 / full)) if full > 2 else 1.0
        rx, ry = rx * grow, ry * grow
        if crowded_below(self.lines, tg.box, tg.lh):  # the room goes above: the ring never strikes the next line
            cy, rx = y1 + 0.17 * tg.lh - 1.08 * ry, rx + 0.3 * tg.lh
        n = 96
        th0 = math.radians(-160)
        sweep = 2 * math.pi * 1.1
        u = np.linspace(0, p, max(2, int(n * p)))
        a = th0 + sweep * u
        r = (1 + 0.035 * np.sin(2 * a + 1.3)) * (1 + 0.06 * u)
        ca, sa = (np.sign(v) * np.abs(v) ** (2 / full) for v in (np.cos(a), np.sin(a)))
        ex, ey = rx * r * ca, ry * r * sa
        px = cx + ex * math.cos(ang) - ey * math.sin(ang)
        py = cy + ex * math.sin(ang) + ey * math.cos(ang)
        pts = self._to_frame(np.stack([px, py], -1), s, c)
        th = self._thick(lh, 0.1, 5, 11)
        self._ink(frame, [pts], 0.5 * op, "line", th + 4, self.house.rgb("ink"))
        self._ink(frame, [pts], op, "line", th)

    # ------------------------------------------------------------ frame

    def fits(self) -> bool:
        """False when this panel is too small to read a passage that the full frame would show."""
        return self.fit_ok

    def draw(self, frame: np.ndarray, t: float) -> None:
        page = frame if self.colour else frame[:self.foot]
        s, c = self._page(page, t)
        self._marks(page, t, s, c)
        if self.src is not None:
            spr, cue, x, y, pad = self.src
            o = 1.0 if self.panel else self.settle(t, cue)
            w = self.W if self.panel else spr.w + 2 * pad
            blit(frame, rect(w, spr.h + 2 * pad, self.house.rgb("ink"), (1.0 if self.panel else 0.85) * o), x, y)
            blit(frame, spr, x + pad, y + pad, o)
