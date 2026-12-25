"""Data layouts: chart (bars or a line), table and timeline, full frame or as a panel over the picture.

Each follows the pictures.py pattern: setup() measures and builds sprites once, draw() places them from
the cues, nothing shows before the first cue. Type goes through fs() at the house floors (cells and labels
42 px, titles 56 px full frame and 42 px in a panel), so a panel is as readable as the full layout.
setup() also records `need`, the content size (w, h) it needs at those floors, and `ok` (no text had to
be cut), which panel_share() uses to choose a panel size that fits its own content.

Values are never false at a readable moment: a bar's value rolls unreadably while the bar grows and shows only
once it has reached its true length, a point's value only once the line has reached it. The largest bar, or the turning point of a
line, is amber from the moment it is spoken; the rest are paper fading to muted. Bars always start at zero
(a negative one grows to the left of it), a dated line spaces its points by their years, and every value is
written beside its own mark: there is no legend to look up.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Optional, Sequence

import cv2
import numpy as np

from ...models import LayoutKind, LayoutSpec
from .. import easing as ez
from ..house import MIN_BODY_PX, MIN_HEAD_PX, MIN_LABEL_PX, SETTLE_S
from ..textdraw import ELLIPSIS, Sprite, blit, disc, fit_text, font, polyline, text_block, text_sprite, text_width, wrap
from . import register
from .base import LayoutComp, LayoutJob
from .panel import NEVER
from .timing import Cue

PANEL_ROOM = 0.84  # share of the tallest panel its content may take (the rest is margin and SLACK)
SLACK = 1.08  # panels get this much room over their measured need, so content breathes
FEW = {1: 1.5, 2: 1.3}  # a panel with this many lines of content sets them this much larger than the floors
FEW_MAX_W = 0.5  # unless the panel would become wider than this share of the frame
GROW_S, GROW_APART_S = 0.35, 0.8  # a panel grows for its next row this fast; rows closer than this come as one
PHONE_PX = ((52, 76), (44, 64))  # (label, main figure) type in a panel: what is wanted, then the least
PHONE_W = 0.40, 0.46  # a panel goes down to the least type before it gets wider than the first share of the frame
ROWS = ("bar", "point", "row", "event")  # the roles that are lines of content
HIDDEN = NEVER / 2  # a cue at or after this is never shown (stage 2 while a panel): left out of the layout
_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")
_NUMERIC_CELL = re.compile(r"^[~<>]?\s*[$£€]?\s*-?\d")


# ---------------------------------------------------------------- parsing and helpers

def tidy_value(val: str) -> str:
    """'239000men' -> '239,000 men': separators in a number of four or more digits (a year, 1000 to 2099 with no
    unit or currency, keeps its form), and a space before a unit written as a word."""
    val = re.sub(r"(?<![\d.,])(?!(?<![$£€])(?:1\d|20)\d\d(?!\d|\s*[^\W\d_]))\d{4,}(?![\d,])",
                 lambda m: f"{int(m.group()):,}", val)
    return re.sub(r"(?<=\d)(?=[^\W\d_]{3,})", " ", val)


_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12, "k": 1e3, "mn": 1e6, "bn": 1e9, "tn": 1e12}
_SCALED = re.compile(r"\s?(thousand|million|billion|trillion|k|mn|bn|tn)\b", re.I)


def _scale(val: str, end: int) -> tuple[float, int]:
    """(factor, where it ends) of the size word after a number: '1.2 million', '$3bn', '$5M' (a bare m is metres)."""
    m = _SCALED.match(val, end)
    if m:
        return _SCALE[m.group(1).lower()], m.end()
    if re.match(r"[MBT]\b", val[end:]) or (re.search(r"[$£€]", val[:end]) and re.match(r"m\b", val[end:])):
        return {"M": 1e6, "B": 1e9, "T": 1e12}[val[end].upper()], end + 1
    return 1.0, end


def compact_value(shown: str) -> str:
    """'3,400,000 people' -> '3.4M people', for a value that does not fit in full; under 10,000 unchanged."""
    m = _NUM.search(shown)
    if not m:
        return shown
    f, end = _scale(shown, m.end())
    v = float(m.group().replace(",", "")) * f
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= max(div, 1e4):
            q = abs(v) / div
            num = f"{q:.{0 if q >= 100 else 1 if q >= 10 else 2}f}"
            num = num.rstrip("0").rstrip(".") if "." in num else num
            return f"{shown[:m.start()]}{'-' if v < 0 else ''}{num}{suf}{shown[end:]}"
    return shown


def without_unit(shown: str) -> str:
    """'158,000 men' -> '158,000' (a unit written as a word; signs like % and $ stay)."""
    m = _NUM.search(shown)
    return shown if m is None else re.sub(r"\s+[^\W\d_]{2,}.*$", "", shown) if _scale(shown, m.end())[0] == 1.0 else shown


def spread(want: Sequence[float], gaps: Sequence[float], lo: float, hi: float) -> list[float]:
    """Positions from lo to hi as near to `want` as neighbours at least gaps[i] apart allow (even steps when
    they do not all fit)."""
    xs, n = list(want), len(want)
    for i in range(1, n):
        xs[i] = max(xs[i], xs[i - 1] + gaps[i - 1])
    if n > 1 and xs[-1] > hi:
        xs[-1] = hi
        for i in range(n - 2, -1, -1):
            xs[i] = min(xs[i], xs[i + 1] - gaps[i])
        if xs[0] < lo - 0.5:
            xs = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    return xs


def by_year(years: Sequence[Optional[int]], lo: float, hi: float) -> list[float]:
    """Positions from lo to hi in proportion to rising years, else in even steps."""
    n = len(years)
    if n < 2:
        return [(lo + hi) / 2] * n
    if None not in years and all(a <= b for a, b in zip(years, years[1:])) and years[-1] > years[0]:
        return [lo + (y - years[0]) / (years[-1] - years[0]) * (hi - lo) for y in years]
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def parse_value(text: str) -> tuple[str, str, Optional[float]]:
    """'No road: 82%' -> ('No road', '82%', 82.0); '1.2 million' is 1200000. No colon: the whole text is the label."""
    label, sep, val = (text or "").rpartition(":")
    if not sep:
        label, val = text or "", ""
    val = tidy_value(val.strip())
    m = _NUM.search(val)
    return label.strip(), val.strip(), float(m.group().replace(",", "")) * _scale(val, m.end())[0] if m else None


def parse_event(text: str) -> tuple[str, str, Optional[int]]:
    """'1925: Diphtheria in Nome' -> ('1925', 'Diphtheria in Nome', 1925)."""
    date, sep, label = (text or "").partition(":")
    if not sep:
        date, label = "", text or ""
    m = _YEAR.search(date)
    return date.strip(), label.strip(), int(m.group(1)) if m else None


def chart_emphasis(values: Sequence[float], line: bool) -> int:
    """Index to emphasise: the largest bar; the peak of a line that goes up and down; on one that only rises or
    only falls the point where its slope changes most (its highest when it is straight). -1 when empty."""
    if not values:
        return -1
    peak = int(np.argmax(values))
    steps = [b - a for a, b in zip(values, values[1:])]
    if not line or len(values) < 3 or (min(steps) < 0 < max(steps)):
        return peak
    d = [abs((values[i + 1] - values[i]) - (values[i] - values[i - 1])) for i in range(1, len(values) - 1)]
    k = int(np.argmax(d))
    return k + 1 if d[k] > 1e-9 else peak


def timeline_history(previous_specs: Sequence[LayoutSpec], spec: LayoutSpec) -> list[str]:
    """Event texts of earlier timeline specs with the same id, in order, without repeats or the spec's own."""
    if not spec.id:
        return []
    mine = {e.text for e in spec.elements if e.role == "event"}
    out: list[str] = []
    for s in previous_specs:
        if s is spec or s.kind != LayoutKind.timeline or s.id != spec.id:
            continue
        for e in s.elements:
            if e.role == "event" and e.text and e.text not in out and e.text not in mine:
                out.append(e.text)
    return out


def _cells(text: str) -> list[str]:
    return [c.strip() for c in (text or "").split("|")]


def _min2(text: str, f: Any, tr: float = 0.0) -> float:
    """Narrowest width at which text wraps to at most two lines."""
    ws = text.split()
    if len(ws) < 2:
        return text_width(text, f, tr)
    return min(max(text_width(" ".join(ws[:k]), f, tr), text_width(" ".join(ws[k:]), f, tr))
               for k in range(1, len(ws)))


def min_width(text: str, f: Any, lines: int) -> float:
    """Narrowest width at which text wraps to at most `lines` lines."""
    ws = text.split()
    lo, hi = max((text_width(w, f) for w in ws), default=0.0), text_width(text, f)
    for _ in range(12):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if len(wrap(text, f, mid)) <= lines else (mid, hi)
    return hi + 1


def _fill(frame: np.ndarray, x0: float, y0: float, x1: float, y1: float, col: Sequence[int], a: float = 1.0) -> None:
    """Axis aligned rectangle, opaque or blended."""
    H, W = frame.shape[:2]
    X0, Y0 = max(0, int(round(x0))), max(0, int(round(y0)))
    X1, Y1 = min(W, int(round(x1))), min(H, int(round(y1)))
    if X1 <= X0 or Y1 <= Y0 or a <= 0.003:
        return
    roi = frame[Y0:Y1, X0:X1]
    c = np.array(col[:roi.shape[2]], np.float32)
    if a >= 0.997:
        roi[...] = c.astype(np.uint8)
    else:  # one table lookup per channel: the colour is the same everywhere
        roi[...] = cv2.LUT(roi, (np.arange(256, dtype=np.float32)[:, None] * (1 - a) + c * a).astype(np.uint8)[None])


def _mix(a: Sequence[int], b: Sequence[int], u: float) -> tuple[int, int, int]:
    return tuple(int(round(x + (y - x) * u)) for x, y in zip(a, b))  # type: ignore[return-value]


def _live(c: Cue) -> bool:
    return c.appear < HIDDEN


def _ease_in(t: float, start: float, length: float = SETTLE_S) -> float:
    return ez.ease_out_cubic(ez.progress(t, start, start + length))


def smear(text: str, f: Any, col: Sequence[int], tr: float, seed: int) -> Sprite:
    """The text with other digits, blurred well past reading: a figure still rolling never shows a wrong value."""
    rng = np.random.default_rng(seed)
    fake = "".join(str(rng.integers(0, 10)) if ch.isdigit() else ch for ch in text)
    spr = text_sprite(fake, f, col, tr)
    return Sprite(cv2.GaussianBlur(spr.arr, (1, max(3, int(f.size * 0.9)) | 1), 0), spr.pad)


ROLL_S, ROLL_STEPS, ROLL_FPS = 0.7, 6, 15


@lru_cache(maxsize=48)
def _rolls(text: str, f: Any, col: tuple[int, ...], tr: float) -> list[Sprite]:
    return [smear(text, f, col, tr, k) for k in range(ROLL_STEPS)]


def draw_roll(frame: np.ndarray, text: str, f: Any, col: Sequence[int], x: float, y: float, t: float, start: float,
              end: float, tr: float = 0.0) -> None:
    """The figure counting up between start and end; the true value is drawn by the caller from `end` on."""
    start = max(start, end - ROLL_S)
    if start <= t < end and any(ch.isdigit() for ch in text):
        blit(frame, _rolls(text, f, tuple(col), tr)[int(t * ROLL_FPS) % ROLL_STEPS], x, y,
             0.2 + 0.25 * ez.progress(t, start, end))


@dataclass
class Piece:
    """Text placed by its capitals, not its line box, so gaps round large type are what they look like."""

    spr: Sprite
    top: int  # empty rows above the capitals of the first line
    h: int  # from there to the last baseline
    f: Any
    text: str
    tr: float = 0.0

    @property
    def w(self) -> int:
        return self.spr.w

    def put(self, frame: np.ndarray, x: float, y: float, o: float = 1.0) -> None:
        blit(frame, self.spr, x, y - self.top, o)


# ---------------------------------------------------------------- shared base

class DataComp(LayoutComp):
    """Title with an amber rule, a slow internal drift, floor-aware text and the panel size search."""

    share_start = (0.32, 0.30)
    share_max = (0.62, 0.62)  # a panel larger than this is a full layout; 0.62 high still fits the letterbox

    @staticmethod
    def sizing_job(spec: LayoutSpec, extra: Optional[dict[str, Any]] = None) -> LayoutJob:
        """A job with everything on screen that a panel of this size shows, for measuring only."""
        hide = spec.presentation == "panel_then_expand"
        cues = [Cue(i, *[NEVER if hide and e.stage == 2 else 0.0] * 3, True, e.stage) for i, e in enumerate(spec.elements)]
        return LayoutJob(spec=spec, cues=cues, duration=1.0, width=1920, height=1080, extra={**(extra or {}), "_no_zoom": True})

    @classmethod
    def panel_share(cls, spec: LayoutSpec, extra: Optional[dict[str, Any]] = None) -> tuple[float, float]:
        """(width, height) share of a 1920x1080 frame this content needs as a panel, type at the floors.

        Found by laying the content out at growing sizes until its measured need fits (width first, then
        height). panel_then_expand sizes the panel for its stage 1 content only. extra carries the job's
        kind inputs (timeline "history")."""
        W, H = 1920, 1080
        job = cls.sizing_job(spec, extra)
        (w, h), (mw, mh) = cls.share_start, job.extra.get("_max", cls.share_max)
        if sum(e.role in ROWS for e in spec.elements) <= 2:  # little to say: no room beyond what it takes
            w, h = 0.24 if spec.title.strip() else 0.16, 0.12

        def make(a: float, b: float) -> "DataComp":
            return cls(job, int(W * a) // 2 * 2, int(H * b) // 2 * 2, True)

        c = make(w, mh)
        for _ in range(8):
            if (c.ok and not c.tight and c.need[0] * SLACK <= c.bw + 0.5) or w >= mw:
                break
            w = min(mw, w + max(0.0 if c.ok and not c.tight else 0.03, (c.need[0] * SLACK - c.bw) / W + 0.004))
            c = make(w, mh)
        if c.grow > 1.0 and w > FEW_MAX_W and not job.extra.get("_plain"):  # larger type would take half the picture
            return cls.panel_share(spec, {**(extra or {}), "_plain": True})
        c = make(w, h)
        for _ in range(8):
            if (c.ok and not c.tight and c.need[1] * SLACK <= c.bh + 0.5) or h >= mh:
                break
            h = min(mh, h + max(0.0 if c.ok and not c.tight else 0.03, (c.need[1] * SLACK - c.bh) / H + 0.004))
            c = make(w, h)
        return round(w, 3), round(h, 3)

    grow = 1.0  # FEW, for this content
    steps: list[tuple[float, float]] = []  # (when a row appears, where it ends): a panel is as tall as its rows so far
    z = 1.0  # zoom over the design sizes; setup() picks the largest that fits the box
    tight = False  # readable, but a larger panel would be better
    title_px = MIN_BODY_PX  # least type of a panel's title
    strict = False  # its need is measured at the zoom: no zoom at which it passes the box
    full_zoom = 1.0  # how far a full frame with little content may grow past the design sizes

    def fs(self, base: float, floor: float = MIN_LABEL_PX) -> int:
        """Design px times the zoom, never under the floor of the output frame."""
        if self.panel:
            floor *= self.grow
        return int(round(max(base * self.k * self.z, floor * self.OH / 1080.0)))

    def fits(self) -> bool:
        """All text at or above its floor, nothing cut, content inside the box."""
        return self.ok and self.need[0] <= self.bw + 0.5 and self.need[1] <= self.bh + 0.5

    def setup(self) -> None:
        """Few lines are set larger (FEW); in a box too small for that, at the floors."""
        few = sum(self.spec.elements[c.index].role in ROWS and _live(c) for c in self.job.cues) \
            + len(self.job.extra.get("history") or [])
        self.grow = 1.0 if self.job.extra.get("_plain") else FEW.get(few, 1.0)
        self._fill()
        if self.panel and self.grow > 1.0 and not self.fits() and not self.job.extra.get("_no_zoom"):
            self.grow = 1.0
            self._fill()

    def _fill(self) -> None:
        """Lay out at the largest zoom that fits: design sizes (cells 64, title 72 at a full 1080 frame, times
        full_zoom) are the cap, the floors the minimum. panel_share() sizes at zoom 1 (the floors in a small panel)."""
        zmax = 1.0 if self.job.extra.get("_no_zoom") else max(1.0, (self.OH / 1080.0) / max(self.k, 1e-6))
        if self.W >= 0.7 * self.job.width:  # full frame, or the opening size of a panel that docks
            zmax *= self.full_zoom
        z, close = zmax, 0.0
        while True:
            self.z = z
            self._layout()
            if self.ok and not self.shrunk and self.used_h <= self.bh + 0.5:
                if not self.tight:
                    break
                close = close or z  # fits, with a value on its line: smaller type may clear it
            if z <= 1.0:
                if self.tight and close:
                    self.z = close
                    self._layout()
                break
            z = max(1.0, z * 0.93)
        self.dx = max(0.0, (self.bw - self.used_w) / 2)
        self.dy = 0.0 if self.fills else max(0.0, (self.bh - self.used_h) / 2)

    def open_to(self, t: float) -> float:
        """How much of the panel's height its content takes at t: it opens with its first row and grows for the next,
        rather than standing half empty until the words come."""
        if len(self.steps) < 2:
            return self.H
        rows = sorted(self.steps)
        below = self.H - max(b for _, b in rows)
        at, y = rows[0]
        h: Optional[float] = None
        for a, b in rows[1:] + [(NEVER, 0.0)]:
            if a - at < GROW_APART_S:
                y = max(y, b)
                continue
            h = y if h is None else ez.lerp(h, max(h, y), ez.ease_in_out_cubic(ez.progress(t, at - GROW_S, at)))
            at, y = a, max(y, b)
        return min(float(self.H), h + below)

    def _layout(self) -> None:
        self.ok = True
        self.steps = []
        self.shrunk = self.fills = False
        self.need = [0.0, 0.0]
        self.t0 = min((c.appear for c in self.job.cues if _live(c)), default=NEVER)
        self.c_accent, self.c_paper, self.c_muted = (self.house.rgb(k) for k in ("accent", "paper", "muted"))
        self.title_spr: Optional[Sprite] = None
        self.title_h = 0.0
        self.pre_build()
        if self.spec.title.strip():
            floor = self.title_px if self.panel else MIN_HEAD_PX
            t = self.spec.title.strip()
            self.title_spr = self.txt(t, 72, floor, "SemiBold", True, self.bw, 2, tracking_em=0.08)
            fl = self.fs(floor, floor)
            self.need_w(_min2(t.upper(), font("SemiBold", fl), 0.08 * fl))
            self.rule_h, self.rule_gap = max(3, self.fs(5, 4)), self.fs(14, 10)
            self.title_h = self.title_spr.h + self.rule_gap + self.rule_h + self.fs(40, 26)
        self.used_w, self.used_h = self.bw, self.bh  # builders set the size their content really takes
        self.build()
        if self.strict and (self.need[0] > self.bw + 0.5 or self.need[1] > self.bh + 0.5):
            self.shrunk = True

    def pre_build(self) -> None:
        pass

    def build(self) -> None:
        raise NotImplementedError

    def need_w(self, v: float) -> None:
        self.need[0] = max(self.need[0], float(v))

    def txt(self, text: str, base: float, floor: float, weight: str = "Medium", caps: bool = False,
            max_w: Optional[float] = None, lines: int = 1, color: str = "paper", tracking_em: float = 0.0,
            align: str = "left") -> Sprite:
        """Text fitted to max_w: shrink to the floor, wrap to `lines`; a cut (ellipsis) marks the layout not ok."""
        f, ln, tr = self.fitted(text, base, floor, weight, caps, max_w, lines, tracking_em)
        col = self.house.rgb(color)
        return text_sprite(ln[0], f, col, tr) if len(ln) == 1 else text_block(ln, f, col, align, 1.12, tr)

    def piece(self, text: str, base: float, floor: float, weight: str = "Medium", color: str = "paper",
              max_w: Optional[float] = None, lines: int = 1, caps: bool = False, tracking_em: float = 0.0,
              align: str = "left") -> Piece:
        f, ln, tr = self.fitted(text, base, floor, weight, caps, max_w, lines, tracking_em)
        # "soft" is paper at 70 percent: second to the main line and still read on a phone, which grey is not
        # "light" is a light grey midway between muted and paper
        a, b, u = {"soft": ("ink", "paper", 0.7), "light": ("muted", "paper", 0.5)}.get(color, (color, color, 0.0))
        col = _mix(self.house.rgb(a), self.house.rgb(b), u)
        spr = text_sprite(ln[0], f, col, tr) if len(ln) == 1 else text_block(ln, f, col, align, 1.12, tr)
        _x0, y0, _x1, y1 = f.getbbox("H")
        return Piece(spr, int(y0), int(y1 - y0) + int(f.size * 1.12) * (len(ln) - 1), f, " ".join(ln), tr)

    def fitted(self, text: str, base: float, floor: float, weight: str, caps: bool, max_w: Optional[float], lines: int,
               tracking_em: float) -> tuple[Any, list[str], float]:
        """(font, lines, tracking) of txt() and piece()."""
        t = text.upper() if caps else text
        floor = max(floor, MIN_LABEL_PX)
        want = self.fs(base, floor)
        f, ln = fit_text(t, weight, want, max_w or self.bw, lines, self.fs(floor, floor), tracking_em)
        if f.size < want:
            self.shrunk = True
        if re.sub(r"[\s-]", "", "".join(ln)) != re.sub(r"[\s-]", "", t):  # cut or abbreviated
            self.ok = False
        tr = tracking_em * f.size
        if len(ln) == 2 and ELLIPSIS not in "".join(ln):  # balance the two lines: no orphan word on the second
            lo, hi = max(text_width(w, f, tr) for w in t.split()), float(max_w or self.bw)
            for _ in range(14):
                mid = (lo + hi) / 2
                if len(wrap(t, f, mid, tr)) <= 2:
                    hi = mid
                else:
                    lo = mid
            ln = wrap(t, f, hi + 0.5, tr)
        return f, ln, tr

    def title_at(self) -> float:
        return self.t0

    def off(self, t: float) -> tuple[float, float]:
        """The slow drift of the whole content over the clip (centred, well inside the margins)."""
        p = ez.ease_in_out_sine(ez.clamp01(t / max(self.dur, 1e-3))) - 0.5
        return self.dx + 0.014 * self.bw * p, self.dy + 0.008 * self.bh * p

    def draw_title(self, frame: np.ndarray, t: float, ox: float, oy: float) -> None:
        if self.title_spr is None:
            return
        ta = self.title_at()
        o = 1.0 if ta <= 0 and t <= 0 else _ease_in(t, ta)
        if t < ta or o <= 0:
            return
        x, y = self.box[0] + ox, self.box[1] + oy
        blit(frame, self.title_spr, x, y + self.fs(14, 8) * (1 - o), o)
        rw = min(self.title_spr.w, max(self.fs(140, 60), 0.12 * self.bw)) * o
        ry = y + self.title_spr.h + self.rule_gap
        _fill(frame, x, ry, x + rw, ry + self.rule_h, self.c_accent)


class PhoneComp(DataComp):
    """A DataComp whose panel is read on a phone: PHONE_PX type, tried from the wanted size down before it widens."""

    strict = True
    title_px = PHONE_PX[1][0]
    lp, vp = PHONE_PX[0]  # label and main figure type of the size being laid out

    @classmethod
    def panel_share(cls, spec: LayoutSpec, extra: Optional[dict[str, Any]] = None) -> tuple[float, float]:
        share = cls.share_max
        for px, wide in ((PHONE_PX[0], PHONE_W[0]), (PHONE_PX[1], PHONE_W[0]), (PHONE_PX[1], PHONE_W[1])):
            ex = {**(extra or {}), "_px": px, "_max": (wide, cls.share_max[1])}
            share = super().panel_share(spec, ex)
            if cls(cls.sizing_job(spec, ex), int(1920 * share[0]) // 2 * 2, int(1080 * share[1]) // 2 * 2, True).fits():
                break
        return share

    def setup(self) -> None:
        asked = self.job.extra.get("_px")
        for self.lp, self.vp in ((asked,) if asked else PHONE_PX):
            self._fill()
            if self.fits() if self.panel else self.ok:
                break


# ---------------------------------------------------------------- chart

@register(LayoutKind.chart)
class Chart(DataComp):
    """Bars from a zero baseline growing on their words, or a line drawn point by point."""

    share_start = (0.28, 0.30)

    def build(self) -> None:
        bars = [x for x in self.job.els("bar") if _live(x[2])]
        pts = [x for x in self.job.els("point") if _live(x[2])]
        self.line = not bars and bool(pts)
        self.items: list[dict[str, Any]] = []
        for _i, e, c in (bars or pts):
            lab, shown, num = parse_value(e.text)
            if num is None:  # a bar of no length would be a false statement
                self.job.missing.append(f"chart value '{e.text[:40]}' has no number")
            self.items.append({"lab": lab, "shown": shown, "v": num if num is not None else 0.0, "cue": c})
        self.emph = chart_emphasis([it["v"] if self.line else abs(it["v"]) for it in self.items], self.line)
        if self.items:
            (self._build_line if self.line else self._build_bars)()

    def _value_sprites(self, base: float, floor: float) -> float:
        f = font("Bold", self.fs(base, floor))
        for k, it in enumerate(self.items):
            col = self.bar_rgb(k)
            it["vs"], it["vf"] = text_sprite(it["shown"], f, col) if it["shown"] else None, f
        return max((it["vs"].w for it in self.items if it["vs"] is not None), default=0)

    def bar_rgb(self, k: int, u: float = 0.0) -> tuple[int, ...]:
        """Colour of bar k and its value: one amber bar, the others paper, muted by u once the amber one stands."""
        return self.c_accent if k == self.emph else _mix(self.c_paper, self.c_muted, u)

    # bars
    label_px = value_px = MIN_BODY_PX
    bar_px = 18  # least thickness of a stacked bar

    def _build_stacked(self, top: Optional[float] = None) -> None:
        """Label left and value right above a bar of the full width: a panel no wider than its longest label
        and value need, and one zero line that negative bars grow left from. `top` is the value of
        the full width (the largest when None)."""
        n = len(self.items)
        lpx, vpx = self.label_px, self.value_px
        fl, fv = font("Medium", self.fs(lpx, lpx)), font("Bold", self.fs(max(44, vpx), vpx))
        vw = self._value_sprites(max(60, vpx), vpx)
        gx, self.lgap = self.fs(28, 20), self.fs(10, 7)
        for it in self.items:
            it["ls"] = self.txt(it["lab"], 54, lpx, "Medium", max_w=max(1.0, self.bw - vw - gx), lines=2)
        vn = max(text_width(it["shown"], fv) for it in self.items)
        nat = max(text_width(it["lab"], fl) for it in self.items) + gx + vn
        self.need_w(nat if nat <= 0.36 * self.job.width else
                    max(0.36 * self.job.width, max(_min2(it["lab"], fl) for it in self.items) + gx + vn))
        head = [max(it["ls"].h, it["vs"].h if it["vs"] is not None else 0) for it in self.items]
        thin, mingap = self.fs(30, self.bar_px), self.fs(30, 13)
        avail = self.bh - self.title_h - sum(head) - n * self.lgap
        self.bt = max(thin, min(self.fs(72, 30), int(avail / n * 0.45)))
        gap = min(self.fs(80, 28), max(mingap, (avail - n * self.bt) / n)) if n > 1 else 0.0
        self.need[1] = self.title_h + sum(head) + n * (self.lgap + thin) + mingap * (n - 1)
        lo, hi = min(0.0, min(it["v"] for it in self.items)), top or max(0.0, max(it["v"] for it in self.items))
        self.vmax = max(hi - lo, 1e-9)
        self.L = self.bw
        self.x0 = self.box[0] + self.L * -lo / self.vmax
        y = self.box[1] + self.title_h
        for it, hh in zip(self.items, head):
            it["lx"], it["ly"] = self.box[0], y + hh - it["ls"].h
            it["vx"], it["by"] = self.box[2], y + hh + self.lgap
            if it["vs"] is not None:
                it["vy"] = y + hh - it["vs"].h
            self.steps.append((it["cue"].appear, it["by"] + self.bt))
            y += hh + self.lgap + self.bt + gap
        self.used_h = y - gap - self.box[1] if n > 1 else y - self.box[1]
        self.base_w = max(2, self.fs(4, 3)) if lo < 0 else 0  # without negatives the bars start flush with their labels
        self.axis = (self.items[0]["by"] - self.fs(8, 5), self.items[-1]["by"] + self.bt + self.fs(8, 5))

    def _build_bars(self) -> None:
        """In a panel of up to five, or with negative values: stacked. Else up to three bars have their label
        above, and four or more have a column of labels left of them."""
        n = len(self.items)
        self.stacked = (self.panel and n <= 5) or any(it["v"] < 0 for it in self.items)
        if self.stacked:
            return self._build_stacked()
        inline = n >= 4
        fl = font("Medium", self.fs(MIN_BODY_PX, MIN_BODY_PX))
        ind = self.fs(14, 10)
        lab_max = 0.45 * self.bw if inline else self.bw - ind
        for it in self.items:
            it["ls"] = self.txt(it["lab"], 54, MIN_BODY_PX, "Medium", max_w=lab_max, lines=2)
        vw = self._value_sprites(96, 48)
        self.lgap, self.vgap = self.fs(12, 8), self.fs(20, 14)
        top = self.box[1] + self.title_h
        avail = self.box[3] - top
        self.bt = max(self.fs(84, 30), min(self.fs(150, 30), int(avail / n / 3)))  # about a third of the row step
        self.base_w = max(2, self.fs(4, 3))
        labw = max(it["ls"].w for it in self.items)
        lab_need = max(_min2(it["lab"], fl) for it in self.items)
        if inline:
            rows = [max(it["ls"].h, self.bt) for it in self.items]
            self.x0 = self.box[0] + labw + self.vgap + self.base_w
            nat = max(text_width(it["lab"], fl) for it in self.items)  # one line labels: the panel widens
            self.need_w(max(nat / 0.45, nat + self.vgap + vw * 3.2 + self.vgap + self.base_w))
        else:
            rows = [it["ls"].h + self.lgap + self.bt for it in self.items]
            self.x0 = self.box[0] + self.base_w
            self.need_w(lab_need + ind + self.base_w)
            self.need_w(max(vw * 3.2 + self.vgap, labw + ind) + self.base_w)
        mingap, maxgap = self.fs(30, 20 if inline else 24), self.fs(110, 30)
        gap = min(maxgap, max(mingap, (avail - sum(rows)) / n)) if n > 1 else 0.0
        block = sum(rows) + gap * (n - 1)
        y = top
        for it, rh in zip(self.items, rows):
            if inline:
                it["lx"], it["ly"], it["by"] = self.box[0], y + (rh - it["ls"].h) / 2, y + (rh - self.bt) / 2
            else:
                it["lx"], it["ly"], it["by"] = self.x0 + ind, y, y + it["ls"].h + self.lgap
            y += rh + gap
        self.L = self.box[2] - self.x0 - vw - self.vgap - 2
        if self.L < 2.2 * vw:
            self.shrunk = True
        self.vmax = max(max(it["v"] for it in self.items), 1e-9)
        thin = self.bt - self.fs(84, 30)  # the need counts the thinnest bar, so a panel does not chase its own height
        self.need[1] = self.title_h + sum(rows) - n * thin + mingap * (n - 1)
        self.used_h = self.title_h + block
        self.axis = (self.items[0]["by"] - self.fs(10, 6), self.items[-1]["by"] + self.bt + self.fs(10, 6))

    def _draw_bars(self, frame: np.ndarray, t: float, ox: float, oy: float) -> None:
        a0, a1 = self.axis
        ga = _ease_in(t, self.t0, 0.4)
        if self.stacked:  # the full width behind each bar, so a short one reads as a share of the longest
            for it in self.items:
                if t >= it["cue"].appear:
                    _fill(frame, self.box[0] + ox, it["by"] + oy, self.box[2] + ox, it["by"] + self.bt + oy, self.c_paper,
                          0.09 * _ease_in(t, it["cue"].appear))
        if self.base_w:
            m = self.fs(5, 3)  # stacked: the zero line only beside each bar, never through the labels between them
            for y0, y1 in ([(it["by"] - m, it["by"] + self.bt + m) for it in self.items] if self.stacked else
                           [(a0, a0 + (a1 - a0) * ga)]):
                _fill(frame, self.x0 - self.base_w + ox, y0 + oy, self.x0 + ox, y1 + oy, self.c_paper, 0.9 * (ga if self.stacked else 1))
        ce = self.items[self.emph]["cue"]
        u = ez.progress(t, ce.appear, ce.appear + 0.4)
        for k, it in enumerate(self.items):
            c = it["cue"]
            if t < c.appear:
                continue
            o = _ease_in(t, c.appear)
            blit(frame, it["ls"], it["lx"] + ox, it["ly"] + oy + self.fs(12, 8) * (1 - o), o)
            end = max(c.word + 0.35, c.appear + 0.5)
            # any value but zero shows a visible stub, so a tiny bar never reads as a missing one
            full = max(self.L * abs(it["v"]) / self.vmax, self.bt * (0.25 if self.stacked else 0.6) if it["v"] else 0.0)
            ln = full * ez.ease_out_cubic(ez.progress(t, c.appear, end))
            col = self.bar_rgb(k, u)
            if it["v"] < 0:
                _fill(frame, self.x0 - self.base_w - ln + ox, it["by"] + oy, self.x0 - self.base_w + ox, it["by"] + self.bt + oy, col)
            else:
                _fill(frame, self.x0 + ox, it["by"] + oy, self.x0 + ln + ox, it["by"] + self.bt + oy, col)
            if it["vs"] is None:
                continue
            x, y = ((it["vx"] - it["vs"].w, it["vy"]) if self.stacked else
                    (self.x0 + full + self.vgap, it["by"] + (self.bt - it["vs"].h) / 2))
            draw_roll(frame, it["shown"], it["vf"], self.bar_rgb(k), x + ox, y + oy,
                      t, c.appear + 0.1, end)
            va = ez.progress(t, end, end + 0.15)  # the true value, only once the bar has its true length
            if va > 0:
                blit(frame, it["vs"], x + ox, y + oy, va)

    # line
    def _build_line(self) -> None:
        n = len(self.items)
        gx = self.fs(24, 16)
        fl, fv = font("Medium", self.fs(MIN_LABEL_PX, MIN_LABEL_PX)), font("Bold", self.fs(MIN_BODY_PX, MIN_BODY_PX))
        for it in self.items:
            it["ls"] = self.txt(it["lab"], 44, MIN_LABEL_PX, "Medium", max_w=self.bw / n - gx, lines=2, align="center")
            it["said"] = it["shown"]
        lab_min = max(_min2(it["lab"], fl) for it in self.items)
        short = max(text_width(without_unit(compact_value(it["shown"])), fv) for it in self.items)
        self.need_w(max(n * (lab_min + gx), n * 0.7 * (short + gx)))  # neighbouring values can sit above and below
        xl_h = max(it["ls"].h for it in self.items)
        self.lw, self.r, g = max(3, self.fs(6, 4)), self.fs(11, 8), self.fs(18, 12)
        v_h = fv.size * 1.2 * max(1.0, self.fs(64, MIN_BODY_PX) / fv.size)
        self.top = self.box[1] + self.title_h + v_h + g + self.r
        self.bottom = self.box[3] - xl_h - g
        self.need[1] = self.title_h + v_h + 2 * g + self.fs(200, 140) + xl_h
        self.used_h, self.fills = self.need[1], True  # the plot stretches to the box: zoom checked, never centred
        vals = [it["v"] for it in self.items]
        lo, hi = min(0.0, min(vals)), max(vals)
        hi = hi if hi > lo else lo + 1.0
        years = [int(m.group(1)) if (m := _YEAR.search(it["lab"])) else None for it in self.items]
        best = None
        # the values in full, else short (3.4M), else the unit on the emphasised one only
        for write in (lambda s, k: s, lambda s, k: compact_value(s),
                      lambda s, k: compact_value(s) if k == self.emph else without_unit(compact_value(s))):
            for k, it in enumerate(self.items):
                it["shown"] = write(it["said"], k)
            self._value_sprites(64, MIN_BODY_PX)
            half = [max(it["ls"].w, it["vs"].w if it["vs"] is not None else 0) / 2 for it in (self.items[0], self.items[-1])]
            x0, x1 = self.box[0] + half[0], self.box[2] - half[1]
            gaps = [(a["ls"].w + b["ls"].w) / 2 + gx for a, b in zip(self.items, self.items[1:])]
            for it, x in zip(self.items, spread(by_year(years, x0, x1), gaps, x0, x1)):
                it["x"] = x
                it["y"] = self.bottom - (it["v"] - lo) / (hi - lo) * (self.bottom - self.top)
            cost, at = self._place_values()
            if best is None or cost < best[0]:
                best = (cost, at, [(it["shown"], it["vs"], it["x"]) for it in self.items])
            if cost < 10:
                break
        self.tight = best[0] >= 10  # a value on the line: a larger panel is tried
        for it, xy, (it["shown"], it["vs"], it["x"]) in zip(self.items, best[1], best[2]):
            it["vat"] = xy
            if xy is None:  # no place clear of the other values: left out rather than printed over them
                self.ok = False
                note = f"value of {it['lab']} left off the line: no room beside its neighbours"
                if not self.panel and note not in self.job.notes:
                    self.job.notes.append(note)

    def _place_values(self) -> tuple[float, list[Optional[tuple[float, float]]]]:
        """Top left of each value beside its point: above it, else below or to a side, clear of the other values,
        the points and the line. (cost, positions): 100 for each value with no clear place, 10 for one on the line."""
        P = np.array([(it["x"], it["y"]) for it in self.items], np.float64)
        track = np.concatenate([np.linspace(a, b, 48) for a, b in zip(P, P[1:])]) if len(P) > 1 else P
        gap, pad = self.r * 2.2, self.fs(8, 6)
        taken: list[tuple[float, float, float, float]] = []
        out: list[Optional[tuple[float, float]]] = [None] * len(P)
        total = 0.0
        for k in sorted(range(len(P)), key=lambda k: k != self.emph):  # the emphasised value chooses first
            spr = self.items[k]["vs"]
            if spr is None:
                continue
            (x, y), w, h = P[k], spr.w, spr.h
            valley = 0 < k < len(P) - 1 and P[k - 1][1] < y > P[k + 1][1]
            spots = [(x - w / 2, y - gap - h), (x - w / 2, y + gap), (x - 0.85 * w, y - gap - h),
                     (x - 0.15 * w, y - gap - h), (x - 0.15 * w, y + gap), (x - 0.85 * w, y + gap), (x - w - gap, y - h - pad), (x + gap, y - h - pad),
                     (x - w - gap, y + pad), (x + gap, y + pad)]
            best = None
            for j, (a, b) in enumerate(spots):
                a = min(max(a, self.box[0]), self.box[2] - w)
                box = (a - pad, b - pad / 2, a + w + pad, b + h + pad / 2)
                inside = lambda q: (q[:, 0] > box[0]) & (q[:, 0] < box[2]) & (q[:, 1] > box[1]) & (q[:, 1] < box[3])  # noqa: E731
                if b < self.box[1] + self.title_h - pad or b + h > self.bottom - 2 or inside(P).any() or any(
                        box[0] < q[2] and box[2] > q[0] and box[1] < q[3] and box[3] > q[1] for q in taken):
                    continue
                hit = int(inside(track).sum())
                c = (10 + hit if hit else 0) + (0.5 if j == 1 and valley else j)
                if best is None or c < best[0]:
                    best = (c, (a, b), box)
            if best is None:
                total += 100
                continue
            total += best[0] if best[0] >= 10 else 0
            out[k] = best[1]
            taken.append(best[2])
        return total, out

    def _reach(self) -> list[tuple[float, float]]:
        """(start, end) of the line's travel to each point; point 0 pops on its own cue."""
        out, prev = [], 0.0
        for k, it in enumerate(self.items):
            c = it["cue"]
            if k == 0:
                s, e = c.appear, max(c.word, c.appear + 0.2)
            else:
                s = max(c.appear, prev)
                e = max(c.word + 0.25, s + 0.3)
            out.append((s, e))
            prev = e
        return out

    def _draw_line(self, frame: np.ndarray, t: float, ox: float, oy: float) -> None:
        ga = _ease_in(t, self.t0, 0.5)
        _fill(frame, self.box[0] + ox, self.bottom + oy, self.box[0] + self.bw * ga + ox,
              self.bottom + max(2, self.fs(3, 2)) + oy, self.c_paper, 0.8)
        P = np.array([(it["x"] + ox, it["y"] + oy) for it in self.items], np.float64)
        reach = self._reach()
        path = []
        for k, (s, e) in enumerate(reach):
            if t < s:
                break
            if k == 0:
                path.append(P[0])
                continue
            q = ez.ease_in_out_sine(ez.progress(t, s, e))
            path.append(P[k - 1] + (P[k] - P[k - 1]) * q)
            if q < 1:
                break
        if len(path) > 1:
            polyline(frame, np.array(path), self.c_paper, self.lw)
        for k, it in enumerate(self.items):
            c, (s, e) = it["cue"], reach[k]
            if t < c.appear:
                continue
            o = _ease_in(t, c.appear)
            blit(frame, it["ls"], it["x"] - it["ls"].w / 2 + ox, self.bottom + self.fs(18, 12) + oy + self.fs(10, 6) * (1 - o), o)
            if t < e - (0.2 if k == 0 else 0.05):
                continue
            pop = ez.ease_out_cubic(ez.progress(t, e - (0.2 if k == 0 else 0.05), e + 0.3))
            emph = k == self.emph
            if emph:
                disc(frame, P[k][0], P[k][1], self.r * 2.1 * pop, self.c_accent, max(2, self.fs(3, 2)))
            disc(frame, P[k][0], P[k][1], self.r * (1.4 if emph else 1.0) * pop, self.c_accent if emph else self.c_paper)
            va = ez.progress(t, e, e + 0.15)
            if va > 0 and it["vs"] is not None and it["vat"] is not None:
                blit(frame, it["vs"], it["vat"][0] + ox, it["vat"][1] + oy, va)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if not self.items or t < self.t0:
            return
        (self._draw_line if self.line else self._draw_bars)(frame, t, ox, oy)


# ---------------------------------------------------------------- table

@register(LayoutKind.table)
class Table(DataComp):
    """Rows appear as they are named; the row being spoken carries an amber left rule and band."""

    share_start = (0.30, 0.30)
    full_zoom = 1.6

    def build(self) -> None:
        hd = [x for x in self.job.els("header") if _live(x[2])]
        self.header = (_cells(hd[0][1].text), hd[0][2]) if hd else None
        self.rows = [(_cells(e.text), c) for _i, e, c in self.job.els("row") if _live(c)]
        allrows = [r for r, _ in self.rows] + ([self.header[0]] if self.header else [])
        if not allrows:
            self.cols = 0
            return
        nc = self.cols = max(len(r) for r in allrows)
        for r in allrows:
            r.extend([""] * (nc - len(r)))
        body = [r for r, _ in self.rows]
        self.right = [bool(any(r[c] for r in body)) and all(_NUMERIC_CELL.match(r[c]) for r in body if r[c])
                      for c in range(nc)]
        self.rule, self.padx, self.pady = max(3, self.fs(6, 5)), self.fs(22, 16), self.fs(14, 10)
        gapc = self.fs(44, 30)
        lead = self.rule + self.padx
        fixed = lead + self.padx + gapc * (nc - 1)
        avail = self.bw - fixed
        trh = 0.06
        hdr = self.header[0] if self.header else [""] * nc

        def natural(sz: int) -> list[float]:
            fb, fh = font("Medium", sz), font("SemiBold", sz)
            return [max([text_width(r[c], fb) for r in body] + [text_width(hdr[c].upper(), fh, trh * sz)])
                    for c in range(nc)]

        floor_sz = self.fs(MIN_BODY_PX, MIN_BODY_PX)
        size = self.fs(64, MIN_BODY_PX)
        nat = natural(size)
        while sum(nat) > avail and size > floor_sz:
            size = max(floor_sz, int(size * 0.94))
            nat = natural(size)
            self.shrunk = True
        fb, fh = font("Medium", size), font("SemiBold", size)
        m2 = [max([_min2(r[c], fb) for r in body] + [_min2(hdr[c].upper(), fh, trh * size)]) for c in range(nc)]
        widths = list(nat)
        deficit = sum(widths) - avail
        for c in sorted(range(nc), key=lambda c: -widths[c]):  # wrap the widest columns to two lines first
            if deficit <= 0:
                break
            cut = min(deficit, widths[c] - m2[c])
            widths[c] -= cut
            deficit -= cut
            self.shrunk = self.shrunk or cut > 0
        nat_floor = natural(floor_sz)
        one = fixed + sum(nat_floor)  # one line per cell at the floor: the panel size to aim for
        if one > 0.4 * self.job.width:  # a wide table takes two lines in its widest cells before the panel grows further
            f0, h0 = font("Medium", floor_sz), font("SemiBold", floor_sz)
            two = fixed + sum(max([_min2(r[c], f0) for r in body] + [_min2(hdr[c].upper(), h0, trh * floor_sz)]) for c in range(nc))
            lines = len(body) + (1 if self.header else 0)
            if self.title_h + lines * (2.3 * floor_sz + 2 * self.pady) <= PANEL_ROOM * self.share_max[1] * self.job.height:
                one = max(0.4 * self.job.width, two)
        self.need_w(one)
        if deficit > 0:
            self.ok = False
        extra = avail - sum(widths)
        if nc > 1 and extra > 0:
            gapc += min(extra / (nc - 1), gapc * 0.5)
        self.widths, self.gapc = widths, gapc
        self.table_w = lead + sum(widths) + gapc * (nc - 1) + self.padx
        xs, x = [], self.box[0] + lead
        for w in widths:
            xs.append(x)
            x += w + gapc
        self.xs = xs

        def cell(text: str, c: int, weight: str, f: Any, color: Sequence[int], tr: float) -> Optional[Sprite]:
            if not text:
                return None
            ln = wrap(text, f, widths[c] + 0.5, tr)
            if len(ln) > 2 or any(text_width(s, f, tr) > widths[c] + 1 for s in ln):
                _f, ln = fit_text(text, weight, f.size, widths[c], 2, f.size, tr / f.size)
                self.ok = False
            al = "right" if self.right[c] else "left"
            return text_sprite(ln[0], f, color, tr) if len(ln) == 1 else text_block(ln, f, color, al, 1.12, tr)

        self.hcells = [cell(hdr[c].upper(), c, "SemiBold", fh, self.c_muted, trh * size) for c in range(nc)] if self.header else []
        self.bcells = [[cell(r[c], c, "Medium", fb, self.c_paper, 0.0) for c in range(nc)] for r in body]
        self.hh = (max((s.h for s in self.hcells if s), default=0) + 2 * self.pady) if self.header else 0.0
        self.rh = [max((s.h for s in row if s), default=fb.size) + 2 * self.pady for row in self.bcells]
        top = self.box[1] + self.title_h
        block = self.hh + sum(self.rh)
        self.need[1] = self.title_h + block
        self.y0 = top
        ends = np.cumsum([top + self.hh, *self.rh])[1:]
        self.steps = [(c.appear, float(b)) for (_r, c), b in zip(self.rows, ends)]
        self.used_h = self.title_h + block
        self.used_w = max(self.table_w, self.title_spr.w if self.title_spr is not None else 0)
        self.line_h = max(2, self.fs(2, 2))

    def _cell_x(self, c: int, spr: Sprite) -> float:
        return self.xs[c] + (self.widths[c] - spr.w if self.right[c] else 0)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if not self.cols or t < self.t0:
            return
        bx = self.box[0] + ox
        y = self.y0 + oy
        rise = self.fs(14, 8)
        if self.header:
            c = self.header[1]
            if t >= c.appear:
                o = _ease_in(t, c.appear)
                for k, s in enumerate(self.hcells):
                    if s is not None:
                        blit(frame, s, self._cell_x(k, s) + ox, y + self.pady + rise * (1 - o), o)
                _fill(frame, bx, y + self.hh - self.line_h, bx + self.table_w * o, y + self.hh, self.c_paper, 0.55 * o)
            y += self.hh
        for r, ((_cells_, c), row, rh) in enumerate(zip(self.rows, self.bcells, self.rh)):
            if t >= c.appear:
                o = _ease_in(t, c.appear)
                nxt = self.rows[r + 1][1].appear if r + 1 < len(self.rows) else NEVER
                e = ez.progress(t, c.appear, c.appear + 0.25) * (1 - ez.progress(t, nxt, nxt + 0.25))
                _fill(frame, bx, y, bx + self.table_w, y + rh, self.c_accent, 0.13 * e)
                _fill(frame, bx, y, bx + self.rule, y + rh, self.c_accent, e)
                for k, s in enumerate(row):
                    if s is not None:
                        blit(frame, s, self._cell_x(k, s) + ox, y + self.pady + rise * (1 - o), o)
                _fill(frame, bx, y + rh - self.line_h, bx + self.table_w * o, y + rh, self.c_muted, 0.35 * o)
            y += rh


# ---------------------------------------------------------------- timeline

@register(LayoutKind.timeline)
class Timeline(DataComp):
    """A line that gains each event as it is spoken: it extends, a dot pops, date and label settle in.
    job.extra["history"] holds earlier event texts of the same timeline id, shown from the first frame.
    In a panel with long labels or many events it runs downward, dates left and labels right of the line: the
    same words across the page would need a panel too wide to leave any picture."""

    share_start = (0.28, 0.26)
    full_zoom = 1.35
    DOWN_FROM = 0.42  # a panel that would need more than this share of the frame's width runs downward

    def pre_build(self) -> None:
        new = [(e.text, c) for _i, e, c in self.job.els("event") if _live(c)]
        own = {s for s, _ in new}
        hist: list[str] = []
        for s in self.job.extra.get("history") or []:
            if isinstance(s, str) and s and s not in own and s not in hist:
                hist.append(s)
        self.hist = hist

    def title_at(self) -> float:
        return 0.0 if self.hist else self.t0

    def build(self) -> None:
        new = [(e.text, c) for _i, e, c in self.job.els("event") if _live(c)]
        evs = [{"text": s, "cue": None} for s in self.hist] + [{"text": s, "cue": c} for s, c in new]
        self.evs = evs
        if not evs:
            return
        for k, ev in enumerate(evs):
            ev["date"], ev["lab"], ev["year"] = parse_event(ev["text"])
            ev["k"] = k
        dated = all(ev["year"] is not None for ev in evs)
        order = sorted(evs, key=lambda ev: (ev["year"], ev["k"])) if dated else list(evs)
        n = len(evs)
        m = math.ceil(n / 2) if n > 1 else 1
        gap = self.fs(40, 28)
        wl = min(0.42 * self.bw, (self.bw - gap * (m - 1)) / m)
        fd = font("SemiBold", self.fs(MIN_BODY_PX, MIN_BODY_PX))
        fl = font("Medium", self.fs(MIN_BODY_PX, MIN_BODY_PX))
        wmin = max(max(text_width(ev["date"].upper(), fd, 0.06 * fd.size), _min2(ev["lab"], fl)) for ev in evs)
        wnat = max(max(text_width(ev["date"].upper(), fd, 0.06 * fd.size), text_width(ev["lab"], fl)) for ev in evs)
        wone = wnat if wnat < 0.42 * 1180 else wmin  # short labels stay on one line: the panel widens for them
        across = max(wone / 0.42, m * wone + gap * (m - 1))
        self.stem, self.r, self.th = self.fs(22, 16), self.fs(11, 8), max(2, self.fs(4, 3))
        self.tail = self.fs(60, 30)
        self.new = [ev for ev in evs if ev["cue"] is not None]
        self.down = self.panel and across > self.DOWN_FROM * self.job.width
        if self.down:
            self._build_down(order, fd, fl)
        else:
            self.need_w(across)
            self._build_across(evs, order, dated, wl, gap)
        self.last = order[-1]
        self.hist_ext = max((self.a1 if ev is self.last else ev["x"] + self.tail for ev in evs if ev["cue"] is None),
                            default=None)

    def _build_down(self, order: list[dict[str, Any]], fd: Any, fl: Any) -> None:
        """One row per event: date, dot on the line, label (two lines at most). ev["x"] is the place on the line."""
        W, gx = self.job.width, self.fs(20, 14)
        dated = max(text_width(ev["date"].upper(), fd, 0.06 * fd.size) for ev in order)
        fixed = dated + 2 * gx + 2 * self.r
        one = fixed + max(text_width(ev["lab"], fl) for ev in order)
        mingap = self.fs(14, 8)
        two = self.title_h + len(order) * (2.3 * fl.size + mingap)  # tall with every label on two lines
        self.need_w(one if one <= 0.34 * W or two > PANEL_ROOM * self.share_max[1] * self.job.height else
                    max(0.34 * W, fixed + max(_min2(ev["lab"], fl) for ev in order)))
        for ev in order:
            hist = ev["cue"] is None
            ev["d_acc"] = ev["d_pap"] = None
            if ev["date"]:
                ev["d_acc"], ev["d_pap"] = (self.txt(ev["date"], 60, MIN_BODY_PX, "SemiBold", True, 0.5 * self.bw, 1, col, 0.06)
                                            for col in ("accent", "muted" if hist else "paper"))
        self.dw = max((ev["d_pap"].w for ev in order if ev["d_pap"] is not None), default=0)
        self.axis_x = self.box[0] + (self.dw + gx if self.dw else 0) + self.r
        self.lab_x = self.axis_x + self.r + gx
        for ev in order:
            ev["ls"] = self.txt(ev["lab"], 54, MIN_BODY_PX, "Medium", False, max(1.0, self.box[2] - self.lab_x), 2,
                                "muted" if ev["cue"] is None else "paper") if ev["lab"] else None
            ev["one"] = ev["ls"].h / (2 if ev["ls"].h > 1.6 * fl.size * self.fs(54, MIN_BODY_PX) / fl.size else 1) if ev["ls"] else 0
            ev["bh"] = max(ev["d_pap"].h if ev["d_pap"] is not None else 0, ev["ls"].h if ev["ls"] is not None else 0)
        n, rows = len(order), sum(ev["bh"] for ev in order)
        gap = min(self.fs(60, 30), max(mingap, (self.bh - self.title_h - rows) / max(1, n - 1)))
        self.need[1] = self.title_h + rows + mingap * (n - 1)
        self.used_h = self.title_h + rows + gap * (n - 1)
        y = self.a0 = self.box[1] + self.title_h
        for ev in order:
            self.steps.append((0.0 if ev["cue"] is None else ev["cue"].appear, y + ev["bh"]))
            ev["x"] = y + max(ev["one"], ev["d_pap"].h if ev["d_pap"] is not None else 0) / 2
            y += ev["bh"] + gap
        self.a1 = y - gap

    def _build_across(self, evs: list[dict[str, Any]], order: list[dict[str, Any]], dated: bool, wl: float, gap: float) -> None:
        n = len(evs)
        for ev in evs:
            hist = ev["cue"] is None
            if ev["date"]:
                ev["d_acc"] = self.txt(ev["date"], 60, MIN_BODY_PX, "SemiBold", True, wl, 1, "accent", 0.06)
                ev["d_pap"] = self.txt(ev["date"], 60, MIN_BODY_PX, "SemiBold", True, wl, 1,
                                       "muted" if hist else "paper", 0.06)
            else:
                ev["d_acc"] = ev["d_pap"] = None
            ev["ls"] = self.txt(ev["lab"], 54, MIN_BODY_PX, "Medium", False, wl, 2, "muted" if hist else "paper",
                                align="center") if ev["lab"] else None
            dh = ev["d_pap"].h if ev["d_pap"] is not None else 0
            ev["dl"] = self.fs(6, 4) if dh and ev["ls"] is not None else 0
            ev["bh"] = dh + ev["dl"] + (ev["ls"].h if ev["ls"] is not None else 0)
        for rank, ev in enumerate(order):
            ev["above"] = rank % 2 == 0
        above = max((ev["bh"] for ev in evs if ev["above"]), default=0)
        below = max((ev["bh"] for ev in evs if not ev["above"]), default=0)
        content = above + self.stem + 2 * self.r + (self.stem + below if below else 0)
        top = self.box[1] + self.title_h
        self.need[1] = self.title_h + content
        self.axis_y = top + above + self.stem + self.r
        self.used_h = self.title_h + content
        wide = [max(ev["d_pap"].w if ev["d_pap"] is not None else 0, ev["ls"].w if ev["ls"] is not None else 0) for ev in order]
        lo, hi = self.box[0] + wide[0] / 2, self.box[2] - wide[-1] / 2  # the end labels touch the margins
        # alternate sides: a neighbour on the same side is two steps away
        gaps = [(max(wide) + gap) / 2] * (n - 1)
        for ev, x in zip(order, spread(by_year([ev["year"] if dated else None for ev in order], lo, hi), gaps, lo, hi)):
            ev["x"] = x
        self.a0, self.a1 = self.box[0], self.box[2]

    def _extent(self, t: float) -> Optional[float]:
        e = self.hist_ext
        last = 0.0
        for ev in self.new:
            c = ev["cue"]
            if t < c.appear:
                break
            start = e if e is not None else self.a0
            tgt = max(start, self.a1 if ev is self.last else ev["x"] + self.tail)
            e = ez.lerp(start, tgt, ez.ease_out_cubic(ez.progress(t, c.appear, c.word + 0.1)))
            last = c.word + 0.1
        if e is None:
            return None
        return min(self.a1, e + self.fs(8, 4) * max(0.0, t - last))  # keeps creeping on toward the future

    def _event_down(self, frame: np.ndarray, ev: dict[str, Any], o: float, pop: float, hot: float, ox: float, oy: float) -> None:
        x, y = self.axis_x + ox, ev["x"] + oy
        if pop > 0:
            disc(frame, x, y, self.r * (1 + 0.3 * hot) * pop,
                 _mix(self.c_muted if ev["cue"] is None else self.c_paper, self.c_accent, hot))
        if ev["d_pap"] is not None:
            d = ev["d_pap"]
            blit(frame, ev["d_acc"], self.box[0] + self.dw - d.w + ox, y - d.h / 2, o * hot)
            blit(frame, d, self.box[0] + self.dw - d.w + ox, y - d.h / 2, o * (1 - hot))
        if ev["ls"] is not None:
            blit(frame, ev["ls"], self.lab_x + self.fs(12, 8) * (1 - o) + ox, y - ev["one"] / 2, o)

    def _event(self, frame: np.ndarray, ev: dict[str, Any], o: float, pop: float, hot: float, ox: float, oy: float) -> None:
        if self.down:
            return self._event_down(frame, ev, o, pop, hot, ox, oy)
        x, ay = ev["x"] + ox, self.axis_y + oy
        sgn = -1 if ev["above"] else 1
        s0 = ay + sgn * self.r
        s1 = s0 + sgn * self.stem * o
        _fill(frame, x - 1, min(s0, s1), x + 1, max(s0, s1), self.c_paper, 0.6 * o)
        if pop > 0:
            col = _mix(self.c_muted if ev["cue"] is None else self.c_paper, self.c_accent, hot)
            disc(frame, x, ay, self.r * (1 + 0.3 * hot) * pop, col)
        y = ay - self.r - self.stem - ev["bh"] if ev["above"] else ay + self.r + self.stem
        y += self.fs(12, 8) * (1 - o) * sgn
        if ev["d_pap"] is not None:
            d = ev["d_pap"]
            dx = self._clamp_x(x - d.w / 2, d.w)
            blit(frame, ev["d_acc"], dx, y, o * hot)
            blit(frame, d, dx, y, o * (1 - hot))
            y += d.h + ev["dl"]
        if ev["ls"] is not None:
            s = ev["ls"]
            blit(frame, s, self._clamp_x(x - s.w / 2, s.w), y, o)

    def _clamp_x(self, x: float, w: float) -> float:
        return min(max(x, self.box[0]), self.box[2] - w)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if not self.evs:
            return
        ext = self._extent(t)
        if ext is None:
            return
        if self.down:
            _fill(frame, self.axis_x - self.th / 2 + ox, self.a0 + oy, self.axis_x + self.th / 2 + ox, ext + oy, self.c_paper, 0.85)
        else:
            _fill(frame, self.a0 + ox, self.axis_y - self.th / 2 + oy, ext + ox, self.axis_y + self.th / 2 + oy,
                  self.c_paper, 0.85)
        for ev in self.evs:
            if ev["cue"] is None:
                self._event(frame, ev, 1.0, 1.0, 0.0, ox, oy)
        for j, ev in enumerate(self.new):
            c = ev["cue"]
            if t < c.appear:
                continue
            s = max(c.appear, c.word - 0.1)
            pop = ez.ease_out_cubic(ez.progress(t, s, c.word + 0.25))
            o = _ease_in(t, max(c.appear, c.word - 0.05))
            nxt = self.new[j + 1]["cue"].appear if j + 1 < len(self.new) else NEVER
            hot = ez.progress(t, s, s + 0.2) * (1 - ez.progress(t, nxt, nxt + 0.3))
            self._event(frame, ev, o, pop, hot, ox, oy)


__all__ = ["Chart", "Table", "Timeline", "chart_emphasis", "parse_value", "parse_event", "timeline_history"]
