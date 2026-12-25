"""Fact graphics: one figure or term (fact_tile), parts of a whole (share), steps or cause and effect (step_chain).

All three are DataComps (data.py): type at the house floors, a panel sized to its own content, nothing before its
words. Every number written is the text given; an area may be drawn from it, a remainder's size is never written.
"""
from __future__ import annotations

import re
from typing import Any, Optional

import numpy as np

from ...models import LayoutKind
from ...util import stable_hash
from .. import easing as ez
from ..house import MIN_LABEL_PX
from ..textdraw import blit, disc, fill_poly, font, polyline, text_sprite, text_width, wrap
from . import register
from .data import FIGURE_PX, LABEL_PX, Chart, DataComp, Piece, _ease_in, _fill, _live, _min2, _mix, draw_roll, parse_value
from .pictures import wipe
from .panel import NEVER
from .timing import Cue

# ---------------------------------------------------------------- fact tile

_QUAL = (r"about|around|nearly|almost|over|under|up to|at least|at most|more than|less than|fewer than|roughly|"
         r"approximately|some|only|just|close to|well|near|an estimated|as many as|as much as|as little as|as few as")
_FIGURE = re.compile(
    rf"^(?P<qual>(?:(?:{_QUAL})\s+)*)"
    r"(?P<head>[~<>]?\s?[-+]?[$£€¥]?\d[\d,]*(?:\.\d+)?\S*(?:\s+\d+/\d+)?"
    r"(?:\s+(?:in|of|out of|to|by|x)\s+(?:every\s+)?[$£€¥]?\d\S*)?(?:\s+(?:thousand|million|billion|trillion)\b)?)"
    r"\s*(?P<unit>.*)$", re.I)
_MONTH = re.compile(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b", re.I)
_YEAR_ONLY = re.compile(r"^(?:1\d|20)\d\ds?$")


def split_figure(text: str) -> Optional[tuple[str, str, str]]:
    """'about 1.3 million gallons' -> ('about', '1.3 million', 'gallons'); None for a term, a name or a date."""
    m = _FIGURE.match(text.strip())
    if m is None or _MONTH.search(text) or (_YEAR_ONLY.match(m["head"]) and not m["unit"]):
        return None
    return m["qual"].strip(), m["head"].strip(), m["unit"].strip()


def landing(c: Cue) -> float:
    """When a spoken figure is complete: inside its last word."""
    return max(c.word, c.word_end - 0.2)


@register(LayoutKind.fact_tile)
class FactTile(DataComp):
    """One figure or one term as a designed object, in one of three compositions chosen by its own words: over an
    amber rule, beside an amber bar, or (a short figure) left of its label."""

    share_start = (0.2, 0.16)
    strict = True

    def setup(self) -> None:
        for hero in (1.0, 0.85, 0.7):  # a tile too small for the full figure gets a smaller one, never a cut one
            self.hero = hero
            self._fill()
            if not self.panel or self.job.extra.get("_no_zoom") or self.fits():
                break

    def build(self) -> None:
        got = {r: self.job.first(r) for r in ("value", "label", "source")}
        val, lab, src = (g if g is not None and g[1].text.strip() and _live(g[2]) else None for g in got.values())
        self.val = None
        if val is None:
            self.job.missing.append("fact_tile: no value")
            return
        text, self.cue_v = val[1].text.strip(), val[2]
        fig = split_figure(text)
        self.fig = fig is not None
        qual, head, unit = fig or ("", text, "")
        weight = "Black" if self.fig else "Bold"
        f100 = font(weight, 100)
        two = not self.fig and text_width(head, f100) * 0.84 > 560
        em = (_min2(head, f100) if two else text_width(head, f100)) / 100
        lo, hi = (92, 190) if self.fig else (64, 116)
        floor = max(FIGURE_PX, int(max(lo, min(hi, 520 / em)) * self.hero))
        pick = int(stable_hash(text, lab[1].text if lab else ""), 16)
        self.form = pick % 3
        if self.form == 2 and not (self.fig and (unit or lab) and em * min(floor, 168) <= 430):
            self.form = pick // 3 % 2
        if self.form == 2:
            floor = int(min(floor, 168))
        bar, gap = max(4, self.fs(10, 7)), self.fs(44, 28)
        side = bar + gap if self.form == 1 else 0.0
        room = self.bw - side
        self.val = self.piece(head, max(230, min(400, 1150 / em)), floor, weight, max_w=room, lines=2 if two else 1,
                              tracking_em=-0.02 if self.fig else -0.01)
        hero_need = max(em * self.fs(floor, floor) * 0.98, 1)
        col_x = 0.0
        if self.form == 2:
            col_x = self.val.w + 2 * gap + self.line_w
            room = max(1.0, self.bw - col_x)
        lim = max(hero_need, 0.2 * self.job.width) if self.form != 2 else 0.2 * self.job.width
        needs = []

        def line(t: str, base: float, fl: float, w: str, color: str, lines: int = 2) -> Optional[Piece]:
            if not t:
                return None
            f = font(w, self.fs(fl, fl))
            one = text_width(t, f)
            needs.append((one if one <= lim else max(_min2(t, f), min(lim, one / 1.7))) + 4)
            return self.piece(t, base, fl, w, color, room, lines)
        self.qual = line(qual, 64, LABEL_PX, "Medium", "muted", 1)
        self.unit = line(unit, 92, 52, "SemiBold", "accent")
        self.lab = (line(lab[1].text.strip(), 64, LABEL_PX, "Medium", "paper"), lab[2]) if lab else None
        self.src = (line(src[1].text.strip(), 44, MIN_LABEL_PX, "Regular", "muted"), src[2]) if src else None
        s, m = self.fs(30, 20), self.fs(46, 30)  # gaps inside the value, and between it and what explains it
        self.rule_h2 = max(4, self.fs(9, 6))
        rows: list[tuple[Any, float]] = []  # (piece or "rule", gap above)
        if self.qual:
            rows.append((self.qual, 0))
        if self.form != 2:
            rows.append((self.val, s if rows else 0))
        if self.unit:
            rows.append((self.unit, s if rows else 0))
        cut = len(rows)
        if self.form == 0:
            rows.append(("rule", m))
        for p in (self.lab, self.src):
            if p:
                rows.append((p[0], m if len(rows) == cut or p is self.lab else s))
        y, self.at = 0.0, []
        for p, g in rows:
            y += g
            self.at.append((p, y))
            y += self.rule_h2 if p == "rule" else p.h
        desc = self.fs(12, 9)  # room for the last line's descenders
        block = max(y, self.val.h if self.form == 2 else 0)
        beside = max(needs, default=0.0)
        self.need_w(hero_need + 2 * gap + self.line_w + beside if self.form == 2 else side + max(hero_need, beside))
        self.need[1] = self.title_h + block + desc
        self.used_h = self.title_h + block + desc
        wide = max(p.w for p, _ in self.at if p != "rule") if any(p != "rule" for p, _ in self.at) else 0
        self.used_w = max(col_x + wide if self.form == 2 else side + wide, self.title_spr.w if self.title_spr else 0)
        self.x0, self.y0 = self.box[0] + side, self.box[1] + self.title_h
        self.bar_w, self.gap, self.block, self.col_x, self.cut = bar, gap, block, col_x, y
        if self.form != 2:  # opens for the figure, grows for what explains it when that is spoken later
            for piece, yy in self.at:
                c = next((q[1] for q in (self.lab, self.src) if q and q[0] is piece), self.cue_v)
                self.steps.append((c.appear, self.y0 + yy + (self.rule_h2 if piece == "rule" else piece.h) + desc))

    @property
    def line_w(self) -> int:
        return max(2, self.fs(4, 3))

    def _value(self, frame: np.ndarray, x: float, y: float, t: float) -> None:
        c, v = self.cue_v, self.val
        col = self.house.rgb("paper")
        if not self.fig:  # a term writes on
            w = wipe(v.spr, ez.ease_in_out_sine(ez.progress(t, c.appear + 0.1, max(c.appear + 0.6, landing(c) + 0.1))))
            if w is not None:
                blit(frame, w, x, y - v.top)
            return
        end = landing(c)
        draw_roll(frame, v.text, v.f, col, x, y - v.top, t, c.appear + 0.1, end, v.tr)
        v.put(frame, x, y, ez.progress(t, end, end + 0.1) if end > 0 else 1.0)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if self.val is None or t < self.t0:
            return
        c = self.cue_v
        x, y = self.x0 + ox, self.y0 + oy
        if self.form == 2:
            self._value(frame, x, y + (self.block - self.val.h) / 2, t)
            lx = x + self.val.w + self.gap
            g = self.block / 2 * _ease_in(t, c.appear, 0.6)
            _fill(frame, lx, y + self.block / 2 - g, lx + self.line_w, y + self.block / 2 + g, self.c_accent)
            x, y = x + self.col_x, y + (self.block - self.cut) / 2
        elif self.form == 1:
            down = 0.0
            for a, b in self.steps:
                down = max(down, 0.0) + max(0.0, b - self.y0 - down) * _ease_in(t, a, 0.5)
            bx = self.box[0] + ox
            _fill(frame, bx, y, bx + self.bar_w, y + min(down, self.block), self.c_accent)
        for p, yy in self.at:
            if p == "rule":
                w = min(self.fs(220, 130), self.val.w) * _ease_in(t, c.appear + 0.1, 0.6)
                _fill(frame, x, y + yy, x + w, y + yy + self.rule_h2, self.c_accent)
            elif p is self.val:
                self._value(frame, x, y + yy, t)
            else:
                at = (c.appear if p is self.qual else landing(c) + 0.05 if p is self.unit else
                      next(q[1].appear for q in (self.lab, self.src) if q and q[0] is p))
                o = _ease_in(t, at)
                p.put(frame, x, y + yy + self.fs(12, 8) * (1 - o), o)


# ---------------------------------------------------------------- share of a whole

_N_OF_M = re.compile(r"(\d[\d,]*)\s*(?:of|in|out of|/)\s*(?:every\s+)?(\d[\d,]*)")
_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent)")
_SAYS_IT = re.compile(r"\d|half|third|quarter|fifth", re.I)
UNITS_MAX = 12


def parse_share(text: str) -> tuple[str, str, Optional[float], Optional[int]]:
    """'Clear: 7 of 10' -> ('Clear', '7 of 10', 0.7, 10); '82%' has no whole of its own (None); '?' no size."""
    label, val, _num = parse_value(text)
    if m := _N_OF_M.search(val):
        n, whole = (int(v.replace(",", "")) for v in m.groups())
        return label, val, n / whole if whole else None, whole
    m = _PCT.search(val)
    return label, val, float(m.group(1)) / 100 if m else None, None


@register(LayoutKind.share)
class Share(Chart):
    """Parts of one whole: N of M as units, a percent as a 10 by 10 grid (large) or a segmented bar (panel). Shares
    that together pass the whole are of different things: each gets its own bar on one scale."""

    share_start = (0.27, 0.2)
    strict = True
    label_px, value_px = LABEL_PX, FIGURE_PX

    def build(self) -> None:
        self.items, self.line = [], False
        for _i, e, c in self.job.els("group"):
            if not _live(c):
                continue
            lab, shown, part, whole = parse_share(e.text)
            asked = shown.strip() == "?"
            if (part is None and not asked) or (part or 0) > 1:
                self.job.missing.append(f"share '{e.text[:40]}' is not a part of a whole")
            self.items.append({"lab": lab, "shown": shown, "v": part or 0.0, "whole": whole, "asked": asked, "cue": c})
        if not self.items:
            self.job.missing.append("share: no group")
            return
        rest, mark = (g if g is not None and _live(g[2]) else None for g in (self.job.first("rest"), self.job.first("mark")))
        self.rest = self.mark = None
        self.sep = sum(it["v"] for it in self.items) > 1.0001
        wholes = {it["whole"] for it in self.items if not it["asked"]}
        self.n = next(iter(wholes)) if len(wholes) == 1 and (next(iter(wholes)) or 99) <= UNITS_MAX else 0
        large = self.W >= 0.6 * self.job.width and self.H >= 0.5 * self.job.height and not self.job.extra.get("_no_zoom")
        self.grid = large and not self.n and not self.sep
        self.emph = max(range(len(self.items)), key=lambda k: self.items[k]["v"])
        if mark is not None:
            lab, shown, part, _w = parse_share(mark[1].text)
            if part is None:
                self.job.missing.append(f"share mark '{mark[1].text[:40]}' has no place on the scale")
            text = lab if lab and _SAYS_IT.search(lab) else f"{lab} {shown}".strip()
            self.mark = {"v": part or 0.0, "cue": mark[2], "text": text}
        if rest is not None and self.sep:
            self.job.missing.append("share: a rest needs parts of one whole")
        if self.sep:
            return self._build_bars_apart()
        for k, it in enumerate(self.items):
            it["col"] = ("accent", "accent2", "paper")[k % 3]
        self.c_rest = _mix(self.house.rgb("ink"), self.c_muted, 0.62)
        (self._build_grid if self.grid else self._build_strip)(rest)

    # two or more wholes: the chart's bars, all measured against 100 percent
    def _build_bars_apart(self) -> None:
        self.stacked = True
        self._build_stacked(top=1.0)
        for it in self.items:  # label and figure on one baseline
            it["ly"] -= it["vf"].getmetrics()[1] - font("Medium", int(it["vf"].size * LABEL_PX / FIGURE_PX)).getmetrics()[1]
        if self.mark:
            p = self.mark["p"] = self.piece(self.mark["text"], 50, LABEL_PX, color="muted", max_w=self.bw, lines=1)
            self.under = self.fs(30, 22)
            self.need_w(text_width(self.mark["text"], font("Medium", self.fs(LABEL_PX, LABEL_PX))) + 4)
            self.need[1] += self.under + p.h + self.fs(12, 9)
            self.used_h += self.under + p.h + self.fs(12, 9)

    def _rows(self, width: float, stacked: bool, k: float = 1.0) -> float:
        """The figure of every group in its own colour with its label right of it (or under it); returns the height."""
        n = len(self.items)
        vf = 104 if n == 1 else FIGURE_PX
        gx, y, needs, qg = self.fs(34, 22), 0.0, [], self.fs(24, 14)
        for it in self.items:
            qual, head, unit = split_figure(it["shown"]) or ("", it["shown"], "")
            it["q"] = self.piece(qual, 60, LABEL_PX, color=it["col"], max_w=width) if qual else None
            it["qw"] = it["q"].w + qg if qual else 0
            it["p"] = self.piece(f"{head} {unit}".strip(), k * {1: 230, 2: 150, 3: 120}.get(n, 100), vf, "Black", it["col"],
                                 max(1.0, width - it["qw"]), 1, tracking_em=-0.01)
            it["fw"] = it["qw"] + it["p"].w
        self.figw = max(it["fw"] for it in self.items)
        vw = 0 if stacked else self.figw + gx
        fl = font("Medium", self.fs(LABEL_PX, LABEL_PX))
        for it in self.items:
            it["y"] = y
            it["l"] = self.piece(it["lab"], 60 * k, LABEL_PX, max_w=max(1.0, width - vw), lines=2) if it["lab"] else None
            one = text_width(it["lab"], fl)
            needs.append(one if one <= 0.17 * self.job.width else max(_min2(it["lab"], fl), one / 1.8))
            lh = it["l"].h if it["l"] else 0
            it["rh"] = it["p"].h + self.fs(24 * k, 16) + lh if stacked else max(it["p"].h, lh)
            y += it["rh"] + (self.fs(70 * k * k, 26) if stacked else self.fs(38, 26))
        self.need_w(self.figw + gx + max(needs) + 4)
        self.vw, self.under_v = vw, stacked
        return y - (self.fs(70 * k * k, 26) if stacked else self.fs(38, 26))

    def _build_strip(self, rest: Any) -> None:
        top = self.box[1] + self.title_h
        h = self._rows(self.bw, False)
        self.need_w(max(0.25 * self.job.width, self.n * self.fs(44, 34) if self.n else 0))
        self.rx = self.box[0]
        self.ry = top
        self.x0, self.L = self.box[0], self.bw
        self.cells = self.n or 1
        self.cgap = self.fs(12, 8) if self.n else 0.0
        self.cw = (self.bw - self.cgap * (self.cells - 1)) / self.cells
        self.ch = min(self.cw, self.fs(170, 96)) if self.n else float(self.fs(130, 58))
        self.cy = top + h + self.fs(56, 32)
        y = self.cy + self.ch
        g = self.fs(30, 22)
        if self.mark:
            p = self.mark["p"] = self.piece(self.mark["text"], 50, LABEL_PX, max_w=self.bw, lines=1)
            self.need_w(p.w)
            self.mark["y"] = y + g
            y += g + p.h
        if rest is not None:
            p = self.piece(rest[1].text, 56, LABEL_PX, color="muted", max_w=self.bw, lines=2, align="right")
            self.need_w(_min2(rest[1].text, font("Medium", self.fs(LABEL_PX, LABEL_PX))) + 4)
            ry = y + g
            if self.mark:  # on one line when the two do not meet
                mx = self._mark_x(self.mark["p"])
                if mx + self.mark["p"].w + self.fs(40, 28) < self.box[2] - p.w:
                    ry = self.mark["y"]
            self.rest = {"p": p, "cue": rest[2], "x": self.box[2] - p.w, "y": ry}
            y = max(y, ry + p.h)
        self.need[1] = self.used_h = y - self.box[1] + self.fs(12, 9)

    def _mark_x(self, p: Piece) -> float:
        return min(max(self.x0 + self.mark["v"] * self.L - p.w / 2, self.box[0]), self.box[2] - p.w)

    def _build_grid(self, rest: Any) -> None:
        self.n = 0
        side = min(self.bh - self.title_h, 0.46 * self.bw)
        lw = 0.0
        if self.mark:
            p = self.mark["p"] = self.piece(self.mark["text"], 52, LABEL_PX, max_w=0.2 * self.bw, lines=2, align="right")
            lw = p.w + self.fs(70, 40)
        gx = self.fs(110, 50)
        self.cells = 100
        self.cgap = side * 0.014
        self.cw = self.ch = (side - 9 * self.cgap) / 10
        colw = self.bw - side - gx - lw
        for k in (1.0, 0.85, 0.72):  # the column beside the grid is never taller than the grid
            h = self._rows(min(colw, 0.36 * self.bw), True, k)
            if rest is not None:
                p = self.piece(rest[1].text, 60 * k, LABEL_PX, color="muted", max_w=min(colw, 0.36 * self.bw), lines=2)
                self.rest = {"p": p, "cue": rest[2], "y": h + self.fs(90 * k * k, 30)}
                h = self.rest["y"] + p.h
            if h <= side:
                break
        wide = max([self.figw] + [it["l"].w for it in self.items if it["l"]]
                   + ([self.rest["p"].w] if self.rest else []))
        self.used_w, self.used_h = lw + side + gx + wide, self.title_h + side
        self.x0, self.cy, self.side = self.box[0] + lw, self.box[1] + self.title_h, side
        self.rx, self.ry = self.x0 + side + gx, self.cy + max(0.0, (side - h) / 2)
        if h > side:
            self.ok = False
        if self.rest:
            self.rest["x"], self.rest["y"] = self.rx, self.ry + self.rest["y"]

    def _cell(self, k: int) -> tuple[float, float]:
        if self.cells == 100:  # from the ground up, as a level that rises
            return self.x0 + (k % 10) * (self.cw + self.cgap), self.cy + (9 - k // 10) * (self.ch + self.cgap)
        return self.x0 + k * (self.cw + self.cgap), self.cy

    def _span(self, frame: np.ndarray, a: float, b: float, col: Any, op: float, ox: float, oy: float) -> None:
        """Fill the whole from share a to share b."""
        a, b = a * self.cells, b * self.cells
        k = int(a + 1e-9)
        while k < min(self.cells, b - 1e-9):
            x, y = self._cell(k)
            u0, u1 = max(0.0, a - k), min(1.0, b - k)
            _fill(frame, x + self.cw * u0 + ox, y + oy, x + self.cw * u1 + ox, y + self.ch + oy, col, op)
            k += 1

    def _draw_whole(self, frame: np.ndarray, t: float, ox: float, oy: float) -> None:
        g = _ease_in(t, self.t0, 0.5)
        asked = [it for it in self.items if it["asked"]]
        if asked:  # a question: the parts stand empty, only their outline
            lw = max(2, self.fs(4, 3))
            for k in range(self.cells):
                x, y = self._cell(k)
                x, y = x + ox, y + oy
                for r in ((x, y, x + self.cw, y + lw), (x, y + self.ch - lw, x + self.cw, y + self.ch),
                          (x, y, x + lw, y + self.ch), (x + self.cw - lw, y, x + self.cw, y + self.ch)):
                    _fill(frame, *r, self.c_paper, 0.62 * g)
        else:
            self._span(frame, 0.0, 1.0, self.c_paper, 0.13 * g, ox, oy)
        a = 0.0
        ends = []
        seam = max(2, self.fs(5, 3)) / max(1.0, self.L if self.cells == 1 else 1e9)
        for it in self.items:
            c = it["cue"]
            end = max(landing(c) + 0.1, c.appear + 0.5)
            ends.append(end)
            p = ez.ease_in_out_sine(ez.progress(t, c.appear, end))
            if p > 0 and it["v"]:
                self._span(frame, a + (seam if a else 0), a + it["v"] * p, self.house.rgb(it["col"]), 1.0, ox, oy)
            a += it["v"]
        if self.rest and t >= self.rest["cue"].appear and a < 1:
            o = _ease_in(t, self.rest["cue"].appear)
            self._span(frame, a + (seam if a else 0), 1.0, self.c_rest, o, ox, oy)
            self.rest["p"].put(frame, self.rest["x"] + ox, self.rest["y"] + oy + self.fs(10, 6) * (1 - o), o)
        for it, end in zip(self.items, ends):
            c = it["cue"]
            if t < c.appear:
                continue
            o, y = _ease_in(t, c.appear), self.ry + it["y"] + oy
            p, lab = it["p"], it["l"]
            py = y if self.under_v else y + (it["rh"] - p.h) / 2
            fx = self.rx + ox + (0 if self.under_v else self.figw - it["fw"])  # figures end on one line
            if it["q"] is not None:
                it["q"].put(frame, fx, py + p.h - it["q"].h, o)
            fx += it["qw"]
            draw_roll(frame, p.text, p.f, self.house.rgb(it["col"]), fx, py - p.top, t, c.appear + 0.1, end, p.tr)
            p.put(frame, fx, py, o if it["asked"] else ez.progress(t, end, end + 0.12))
            if lab is not None:
                ly = y + it["rh"] - lab.h if self.under_v else y + (it["rh"] - lab.h) / 2
                lab.put(frame, self.rx + self.vw + ox, ly + self.fs(10, 6) * (1 - o), o)

    def _draw_mark(self, frame: np.ndarray, t: float, ox: float, oy: float) -> None:
        m = self.mark
        if m is None or t < m["cue"].appear:
            return
        o, w, p = _ease_in(t, m["cue"].appear), max(2, self.fs(5, 3)), m["p"]
        if self.grid:
            full, part = divmod(round(m["v"] * 100, 6), 10)
            step, over = self.cw + self.cgap, self.fs(34, 20)
            y = self.cy + self.side - full * step + self.cgap / 2
            y0 = y + (0 if full else self.cgap / 2)
            pts = [(self.x0 - over, y0), (self.x0 + self.side, y0)]
            if part:
                x = self.x0 + part * step - self.cgap / 2
                pts = [(self.x0 - over, y - step), (x, y - step), (x, y0), (self.x0 + self.side, y0)]
            q = np.array(pts, np.float64) + (ox, oy)
            polyline(frame, q, self.house.rgb("ink"), w * 3)
            polyline(frame, q, self.c_paper, w)
            p.put(frame, self.x0 - over - self.fs(20, 12) - p.w + ox, pts[0][1] - p.h / 2 + oy, o)
            return
        x = self.x0 + m["v"] * self.L + ox
        ext = self.fs(10, 6) if self.sep else self.fs(16, 11)  # across each bar only, never through the labels between them
        spans = [(it["by"], it["by"] + self.bt) for it in self.items] if self.sep else [(self.cy, self.cy + self.ch)]
        for y0, y1 in spans:
            a, b = y0 - ext + oy, y1 + ext + oy
            _fill(frame, x - w * 1.5, a, x + w * 1.5, a + (b - a) * o, self.house.rgb("ink"))
            _fill(frame, x - w / 2, a, x + w / 2, a + (b - a) * o, self.c_paper)
        p.put(frame, self._mark_x(p) + ox, (spans[-1][1] + self.under if self.sep else m["y"]) + oy, o)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if not self.items or t < self.t0:
            return
        (self._draw_bars if self.sep else self._draw_whole)(frame, t, ox, oy)
        self._draw_mark(frame, t, ox, oy)


# ---------------------------------------------------------------- step chain

def min_width(text: str, f: Any, lines: int) -> float:
    """Narrowest width at which text wraps to at most `lines` lines."""
    ws = text.split()
    lo, hi = max((text_width(w, f) for w in ws), default=0.0), text_width(text, f)
    for _ in range(12):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if len(wrap(text, f, mid)) <= lines else (mid, hi)
    return hi + 1


@register(LayoutKind.step_chain)
class StepChain(DataComp):
    """Three to five nodes joined by arrows: across the page, or downward in a tall panel or when the labels are too
    long to stand side by side. The node being spoken is lit; the ones before it stay readable."""

    share_start = (0.3, 0.2)
    strict = True
    ACROSS_MAX = 0.46  # of the frame's width: a strip that needs more would leave no place for the picture

    def build(self) -> None:
        self.nodes: list[dict[str, Any]] = []
        for _i, e, c in ((i, e, self.job.cues[i]) for i, e in enumerate(self.spec.elements)):
            if not _live(c) or not e.text.strip():
                continue
            if e.role in ("step", "cause"):
                self.nodes.append({"text": e.text.strip(), "cue": c, "no": e.role == "step", "tags": []})
            elif e.role == "tag" and self.nodes:
                self.nodes[-1]["tags"].append((e.text.strip(), c))
            elif e.role == "tag":
                self.job.missing.append(f"step_chain: tag '{e.text[:40]}' comes before any node")
        n = len(self.nodes)
        if not n:
            self.job.missing.append("step_chain: no node")
            return
        self.r = self.fs(34, 28)
        self.pad, self.arrow = self.fs(26, 18), self.fs(84, 46)
        self.numbered = any(nd["no"] for nd in self.nodes)
        fl, ft = font("Medium", self.fs(LABEL_PX, LABEL_PX)), font("Bold", self.fs(LABEL_PX, LABEL_PX))
        tag_w = [max((min_width(x, ft, 2) for x, _ in nd["tags"]), default=0.0) for nd in self.nodes]
        card = max(max(min_width(nd["text"], fl, 3), tw) for nd, tw in zip(self.nodes, tag_w)) + 2 * self.pad + 4
        across = n * card + (n - 1) * self.arrow
        room = self.ACROSS_MAX * self.job.width if self.panel and self.job.extra.get("_no_zoom") else self.bw
        self.down = across > room + 0.5 or bool(self.job.extra.get("_down"))
        if self.down:
            self._build_down(fl, ft)
        else:
            self.need_w(across)
            self._build_across(n)

    def _texts(self, width: float, lines: int) -> None:
        for nd in self.nodes:
            nd["p"] = self.piece(nd["text"], 58, LABEL_PX, "Medium", max_w=width, lines=lines)
            nd["t"] = [(self.piece(x, 58, LABEL_PX, "Bold", "accent", width, 2), c) for x, c in nd["tags"]]

    def _build_across(self, n: int) -> None:
        cw = min((self.bw - (n - 1) * self.arrow) / n, self.fs(470, 420))
        self._texts(cw - 2 * self.pad, 3)
        g = self.fs(30, 22)
        head = 2 * self.r + g if self.numbered else self.fs(8, 6)
        th = max(nd["p"].h for nd in self.nodes)
        tags = max(sum(p.h + g for p, _ in nd["t"]) for nd in self.nodes)
        ch = self.pad + head + th + tags + self.pad + self.fs(8, 6)
        self.used_w, self.used_h = n * cw + (n - 1) * self.arrow, self.title_h + ch
        self.need[1] = self.used_h
        y = self.box[1] + self.title_h
        for k, nd in enumerate(self.nodes):
            x = self.box[0] + k * (cw + self.arrow)
            nd["card"] = (x, y, x + cw, y + ch)
            nd["badge"] = (x + self.pad + self.r, y + self.pad + self.r)
            nd["tx"], nd["ty"] = x + self.pad, y + self.pad + head
            yy = nd["ty"] + th + g
            nd["at"] = []
            for p, _c in nd["t"]:
                nd["at"].append((nd["tx"], yy))
                yy += p.h + g

    def _build_down(self, fl: Any, ft: Any) -> None:
        lead = self.pad + (2 * self.r + self.pad if self.numbered else 0)
        many = len(self.nodes) >= 4  # flat rows, or the list is as tall as the picture
        lim = (0.38 if many else 0.24) * self.job.width
        side = self.fs(44, 30)
        one = [text_width(nd["text"], fl) for nd in self.nodes]
        tag1 = [max((text_width(x, ft) for x, _ in nd["tags"]), default=0.0) for nd in self.nodes]
        beside = all(len(nd["tags"]) <= 1 for nd in self.nodes) and all(a + side + b <= lim for a, b in zip(one, tag1) if b)
        need = 0.0
        for nd, a, b in zip(self.nodes, one, tag1):
            for x, f, w in [(nd["text"], fl, a + side + b if beside and b else a)] + [
                    (x, ft, text_width(x, ft)) for x, _ in nd["tags"] if not beside]:
                need = max(need, w if w <= lim else max(min_width(x, f, 2), lim))
        self.need_w(lead + need + self.pad + 6)
        self._texts(self.bw - lead - self.pad, 2)
        g, gap = self.fs(24, 16), self.fs(48 if many else 56, 24 if many else 34)
        edge = self.fs(18, 10) if many else self.fs(22, 15)
        y0 = y = self.box[1] + self.title_h
        wide = max(nd["p"].w + (side + nd["t"][0][0].w if beside and nd["t"] else 0) for nd in self.nodes)
        wide = max([wide] + [p.w for nd in self.nodes for p, _ in nd["t"]])
        cw = self.bw if self.panel else min(self.bw, lead + wide + self.pad)
        for nd in self.nodes:
            under = [] if beside else nd["t"]
            inner = nd["p"].h + sum(p.h + g for p, _ in under)
            ch = max(inner, 2 * self.r if self.numbered else 0) + 2 * edge
            x = self.box[0]
            nd["card"] = (x, y, x + cw, y + ch)
            nd["badge"] = (x + self.pad + self.r, y + ch / 2)
            nd["tx"], nd["ty"] = x + lead, y + (ch - inner) / 2
            yy = nd["ty"] + nd["p"].h + g
            nd["at"] = [(x + cw - self.pad - p.w, y + (ch - p.h) / 2) for p, _ in nd["t"]] if beside else []
            for p, _c in under:
                nd["at"].append((nd["tx"], yy))
                yy += p.h + g
            self.steps.append((nd["cue"].appear, y + ch))
            y += ch + gap
        self.gap = gap
        self.used_w = cw
        self.used_h = self.need[1] = self.title_h + y - gap - y0

    def _arrow(self, frame: np.ndarray, k: int, u: float, col: Any, ox: float, oy: float) -> None:
        a, b = self.nodes[k - 1]["card"], self.nodes[k]["card"]
        m, w, h = self.fs(12, 7), max(3, self.fs(6, 4)), self.fs(20, 13)
        if self.down:
            x = (self.nodes[k]["badge"][0] if self.numbered else a[0] + self.pad + h) + ox
            p, q, d = np.array((x, a[3] + m / 2 + oy)), np.array((x, b[1] - m / 2 + oy)), np.array((0.0, 1.0))
        else:
            y = (a[1] + a[3]) / 2 + oy
            p, q, d = np.array((a[2] + m + ox, y)), np.array((b[0] - m + ox, y)), np.array((1.0, 0.0))
        tip = p + (q - p) * u
        side = np.array((d[1], d[0])) * h * 0.62
        back = tip - d * min(h, float(np.linalg.norm(tip - p)))
        if np.linalg.norm(back - p) > 1:
            polyline(frame, np.array([p, back]), col, w)
        fill_poly(frame, [np.array([tip, back + side, back - side])], col)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if not self.nodes or t < self.t0:
            return
        for k, nd in enumerate(self.nodes):
            x0, y0, x1, y1 = (v + d for v, d in zip(nd["card"], (ox, oy, ox, oy)))
            if not self.down:  # the empty places of a strip, so it is never a panel with a hole
                _fill(frame, x0, y0, x1, y1, self.c_paper, 0.035 * _ease_in(t, self.t0))
            c = nd["cue"]
            if t < c.appear:
                continue
            nxt = self.nodes[k + 1]["cue"].appear if k + 1 < len(self.nodes) else NEVER
            wait = 0.2 if k else 0.0  # the arrow leads, its node follows
            hot = ez.progress(t, c.appear + wait, c.appear + wait + 0.25) * (1 - ez.progress(t, nxt, nxt + 0.3))
            o = _ease_in(t, c.appear + wait)
            if k:
                self._arrow(frame, k, ez.ease_out_cubic(ez.progress(t, c.appear, c.appear + 0.3)),
                            _mix(self.c_muted, self.c_accent, max(hot, 1 - o)), ox, oy)
            if o <= 0:
                continue
            _fill(frame, x0, y0, x1, y1, self.c_paper, 0.05 * o)
            _fill(frame, x0, y0, x1, y1, self.c_accent, 0.13 * hot)
            e = max(3, self.fs(7, 5))
            rule = (x0, y0, x0 + e, y1) if self.down else (x0, y0, x0 + (x1 - x0) * o, y0 + e)
            _fill(frame, *rule, _mix(self.c_muted, self.c_accent, hot), o * (0.45 + 0.55 * hot))
            dim = o * (0.72 + 0.28 * hot)
            if nd["no"]:
                self._badge(frame, k, nd, hot, o, ox, oy)
            rise = self.fs(12, 8) * (1 - o)
            nd["p"].put(frame, nd["tx"] + ox, nd["ty"] + oy + rise, dim)
            for (p, tc), (tx, ty) in zip(nd["t"], nd["at"]):
                q = _ease_in(t, max(tc.appear, c.appear + wait))
                p.put(frame, tx + ox, ty + oy + self.fs(10, 6) * (1 - q), q * (0.72 + 0.28 * hot))

    def _badge(self, frame: np.ndarray, k: int, nd: dict[str, Any], hot: float, o: float, ox: float, oy: float) -> None:
        x, y = nd["badge"][0] + ox, nd["badge"][1] + oy
        r = self.r * (0.8 + 0.2 * o)
        ring = _mix(self.house.rgb("ink2"), self.c_muted, 0.75 * o)
        disc(frame, x, y, r, _mix(ring, self.c_accent, hot))
        if hot < 1:
            disc(frame, x, y, max(0.0, (r - max(2, self.fs(4, 3))) * (1 - hot)), self.house.rgb("ink2"))
        if "num" not in nd:
            f = font("Bold", self.fs(44, MIN_LABEL_PX))
            box = f.getbbox(str(k + 1))
            nd["num"] = [(text_sprite(str(k + 1), f, self.house.rgb(c)), box) for c in ("paper", "ink")]
        for (spr, b), a in zip(nd["num"], (1 - hot, hot)):
            blit(frame, spr, x - (b[0] + b[2]) / 2, y - (b[1] + b[3]) / 2, o * a)


__all__ = ["FactTile", "Share", "StepChain", "split_figure", "parse_share"]
