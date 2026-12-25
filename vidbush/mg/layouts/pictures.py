"""Layouts built from real pictures and short text.

number_over_footage is the reference implementation of the pattern every kind follows: setup() builds
sprites once, draw() places them from the cues (nothing shows before its cue), and pictures come from
job.pictures (real candidates only; a generated picture is refused).
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Optional

import cv2
import numpy as np

from ...models import LayoutKind
from .. import easing as ez
from ..house import MIN_BODY_PX, MIN_HEAD_PX, MIN_HERO_PX, MIN_LABEL_PX
from ..textdraw import ELLIPSIS, Sprite, blit, fit_text, font, rect, scaled, text_sprite, text_width
from . import register
from .base import Footage, LayoutComp, LayoutJob, darken, framed, ink_ground
from .data import PHONE_PX, DataComp, PhoneComp, _ease_in, _fill, _live, _min2, min_width, smear

NUMBER_RE = re.compile(r"^\s*(?P<pre>[$£€]?)(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<suf>%|[a-zA-Z]{0,2}\b)?\s*(?P<unit>.*)$")
ROLL_S = 0.25  # within the 0.3 s lead rule  # the digits roll only in the last moments before the spoken number, blurred: never readable


def split_number(text: str) -> tuple[str, str]:
    """'29 people' -> ('29', 'people'); '$77 million' -> ('$77', 'million'); '82%' -> ('82%', '')."""
    m = NUMBER_RE.match(text or "")
    if not m:
        return text.strip(), ""
    head = f"{m.group('pre')}{m.group('num')}{m.group('suf') or ''}"
    return head, m.group("unit").strip()


class PictureGround(LayoutComp):
    """A layout over a darkened, moving real picture (the 'background' element) instead of the ink ground."""

    keep = None  # brightness kept on the picture; None uses the house shade
    blur = 2.0

    def make_ground(self):  # noqa: ANN201
        return None

    def setup_ground(self) -> None:
        bg = self.job.first("background")
        self.foot: Optional[Footage] = None
        if bg is not None and bg[0] in self.job.pictures and not self.job.pictures[bg[0]].generated:
            self.foot = Footage(self.job.pictures[bg[0]], self.W, self.H, self.fps)
        elif bg is not None:
            self.job.notes.append("background picture missing or generated: house ground used")

    def canvas(self, i: int) -> np.ndarray:
        if self.foot is None:
            from .base import ink_ground
            return ink_ground(self.W, self.H, self.house).copy()
        return darken(self.foot.frame(i), self.keep if self.keep is not None else self.house.shade, self.blur * self.k)

    def close(self) -> None:
        if getattr(self, "foot", None) is not None:
            self.foot.close()


@register(LayoutKind.number_over_footage)
class NumberOverFootage(PictureGround):
    """A large number with its unit over darkened moving footage, landing on the spoken number."""

    def setup(self) -> None:
        self.setup_ground()
        num = self.job.first("number")
        self.num_cue = num[2] if num else None
        head, unit = split_number(num[1].text if num else "")
        self.head = head
        hero = self.fs(320, MIN_HERO_PX)
        f = font("Black", hero)
        while f.getlength(head) > self.bw * 0.9 and f.size > self.fs(MIN_HERO_PX, MIN_HERO_PX):
            f = font("Black", int(f.size * 0.92))
        self.nf = f
        self.num = text_sprite(head, f, self.house.rgb("paper"), -0.02 * f.size, shadow=0.5)
        self.unit = self.label(unit, 72, "accent", max_w=self.bw * 0.8, floor=MIN_BODY_PX, tracking_em=0.22,
                               shadow=0.5, align="center") if unit else None
        lab = self.job.first("label")
        self.lab = (self.label(lab[1].text, 44, "paper", "Medium", caps=False, max_w=self.bw * 0.7, lines=2,
                               floor=MIN_BODY_PX, shadow=0.5, align="center"), lab[2]) if lab and lab[1].text else None
        self.digits = re.sub(r"[^\d]", "", head)

    def _rolling(self, t: float) -> Optional[Sprite]:
        """During the roll, a vertically blurred, faded copy with changing digits (unreadable by design)."""
        c = self.num_cue
        if c is None or not self.digits or not (c.word - ROLL_S <= t < c.word):
            return None
        return smear(self.head, self.nf, self.house.rgb("paper"), -0.02 * self.nf.size, int(t * 1000))

    def draw(self, frame: np.ndarray, t: float) -> None:
        cx = self.W / 2
        total = self.num.h + (self.unit.h + self.px(18) if self.unit else 0)
        y = self.box[1] + (self.bh - total) / 2 - (self.lab[0].h / 2 if self.lab else 0)
        c = self.num_cue
        if c is not None and t >= c.word - ROLL_S:
            rolling = self._rolling(t)
            if rolling is not None:
                blit(frame, rolling, cx - rolling.w / 2, y - self.px(30) * (1 - ez.progress(t, c.word - ROLL_S, c.word)),
                     0.4)
            else:  # landed: the true value only, settling in
                p = ez.ease_out_cubic(ez.progress(t, c.word, c.word + 0.35))
                s = 0.92 + 0.08 * p
                from ..textdraw import scaled
                sp = scaled(self.num, s)
                blit(frame, sp, cx - sp.w / 2, y + self.num.h * (1 - s) / 2, ez.clamp01(p * 1.5))
        if self.unit is not None and c is not None:
            o = self.settle(t, c.__class__(c.index, c.word + 0.1, c.word, c.word_end, True))
            uy = y + self.num.h + self.px(18)
            rw = (self.unit.w + self.px(40)) * o
            if rw > 1:
                blit(frame, rect(rw, max(3, self.px(5)), self.house.rgb("accent")), cx - rw / 2, uy - self.px(6))
            blit(frame, self.unit, cx - self.unit.w / 2, uy + self.px(14) + self.px(16) * (1 - o), o)
        if self.lab is not None:
            spr, lc = self.lab
            o = self.settle(t, lc)
            blit(frame, spr, cx - spr.w / 2, self.box[3] - spr.h - self.px(10) + self.px(14) * (1 - o), o)


# ---------------------------------------------------------------- shared helpers for the picture kinds

SLIDE_S = 0.6  # a picture sliding or stepping to its new place


def still_of(job: LayoutJob, i: int, w: float, h: float, crop_only: bool = False) -> Optional[np.ndarray]:
    """One still of element i's real picture, covering w x h with every face whole (a clip gives a frame just
    after its in point); None when the element has no usable picture, or with crop_only when no crop of this
    shape keeps every face whole."""
    ref = job.pictures.get(i)
    if ref is None or ref.generated:
        return None
    if ref.media == "video":
        ref = replace(ref, in_point=ref.in_point + 0.5)  # past any fade in at the cut point
    foot = Footage(ref, max(8, int(w)), max(8, int(h)), job.fps)
    try:
        img = foot.frame(0).copy()
        return None if foot.unreadable or (crop_only and foot.contained) else img
    finally:
        foot.close()


def wipe(spr: Sprite, frac: float) -> Optional[Sprite]:
    """The sprite revealed left to right up to frac of its content width (None when nothing shows)."""
    if frac <= 0.0:
        return None
    if frac >= 1.0:
        return spr
    return Sprite(spr.arr[:, :spr.pad + max(1, int(spr.w * frac))], spr.pad)


def tinted(img: np.ndarray, color: tuple[int, int, int], amount: float) -> np.ndarray:
    return (img.astype(np.float32) * (1 - amount) + np.array(color, np.float32) * amount).clip(0, 255).astype(np.uint8)


class PictureComp(LayoutComp):
    """A layout of framed real pictures, frames built once per element. A picture it cannot show makes the
    layout incomplete (job.missing): it is dropped whole, never drawn with an empty card or a text card."""

    def framed_pic(self, i: int, w: float, h: float) -> Optional[Sprite]:
        img = still_of(self.job, i, w, h)
        if img is None:
            self.job.missing.append(f"element {i} ({self.spec.elements[i].role}): no real picture")
            return None
        return framed(img, w, h, self.house, self.k)

    def balanced(self, text: str, base: float, color: str, max_w: float, floor: float, tracking_em: float,
                 weight: str = "SemiBold", caps: bool = True) -> Sprite:
        """A label of two lines (three rather than cut a word); when it must wrap, the narrowest width that
        keeps the same size and line count, so the lines are balanced (no orphan word on the last line)."""
        t = text.upper() if caps else text
        size, fl, tr = self.fs(base, floor), self.fs(floor, floor), tracking_em if caps else 0.0
        for n in (2, 3):
            f, ln = fit_text(t, weight, size, max_w, n, fl, tr)
            if ELLIPSIS not in ln[-1]:
                break
        if len(ln) == n and ELLIPSIS not in ln[-1]:
            lo, hi = max_w / 2, max_w
            for _ in range(12):
                mid = (lo + hi) / 2
                f2, ln2 = fit_text(t, weight, size, mid, n, fl, tr)
                if f2.size == f.size and len(ln2) == n and ELLIPSIS not in ln2[-1]:
                    hi = mid
                else:
                    lo = mid
            max_w = hi + 1
        return self.label(text, base, color, weight, caps, max_w, n, floor, tracking_em)


# ---------------------------------------------------------------- split comparison

@register(LayoutKind.split_comparison)
class SplitComparison(PictureComp):
    """Two framed real pictures side by side, each with a caption; each half fills only on its own word and
    an amber rule sits under the side being spoken."""

    def make_ground(self):  # noqa: ANN201
        g = ink_ground(self.W, self.H, self.house).copy()
        mid = self.W // 2
        g[:, :mid] = tinted(g[:, :mid], self.house.rgb("ink"), 0.35)
        light = tuple(min(255, int(c * 1.18) + 4) for c in self.house.rgb("ink2"))
        g[:, mid:] = tinted(g[:, mid:], light, 0.4)
        return g

    def setup(self) -> None:
        self.sides = []
        half = self.bw / 2
        pw = min(0.40 * self.W, half * 0.96)  # each picture about 40% of the frame width
        caps = []
        for role in ("left", "right"):
            got = self.job.first(role)
            if got is None:
                self.job.missing.append(f"split_comparison: no {role} side")
                continue
            i, el, cue = got
            cap = self.label(el.text, 52, max_w=pw, lines=2, floor=MIN_BODY_PX, align="center") if el.text else None
            caps.append((i, el, cue, cap))
        ch = max((c[3].h for c in caps if c[3] is not None), default=0)
        self.gap = self.px(26)
        self.rule_h = max(3, self.px(5))
        ph = min(pw / 1.5, self.bh - ch - 2 * self.gap - self.rule_h)
        pw = ph * 1.5
        top = self.box[1] + (self.bh - ph - ch - 2 * self.gap - self.rule_h) / 2
        for i, el, cue, cap in caps:
            side = 0 if el.role == "left" else 1
            cx = self.box[0] + half * (side + 0.5)
            pic = self.framed_pic(i, pw, ph)
            if pic is None:
                continue
            self.sides.append(dict(side=side, cue=cue, pic=pic, cap=cap, cx=cx, top=top, ph=ph))

    def draw(self, frame: np.ndarray, t: float) -> None:
        for s in self.sides:
            c = s["cue"]
            if t < c.appear:
                continue
            p = self.settle(t, c, 0.55)
            out = 1 if s["side"] == 1 else -1
            dx = out * self.px(14) * ez.ease_in_out_sine(ez.progress(t, c.appear, self.dur))  # slow outward drift
            pic = s["pic"]
            blit(frame, pic, s["cx"] - pic.w / 2 + dx, s["top"] + self.px(36) * (1 - p), p)
            cap = s["cap"]
            y = s["top"] + s["ph"] + self.gap
            if cap is not None:
                w = wipe(cap, ez.ease_out_cubic(ez.progress(t, c.appear + 0.12, c.appear + 0.62)))
                if w is not None:
                    blit(frame, w, s["cx"] - cap.w / 2 + dx, y + self.rule_h + self.gap)
            # the amber rule grows under the side being spoken and gives way when the other side is spoken
            later = [o["cue"].appear for o in self.sides if o["cue"].appear > c.appear and t >= o["cue"].appear]
            g = ez.ease_out_cubic(ez.progress(t, max(c.appear, c.word - 0.1), c.word + 0.35))
            if later:
                g *= 1 - ez.ease_in_out_cubic(ez.progress(t, later[0], later[0] + 0.35))
            rw = (cap.w if cap is not None else pic.w * 0.5) * g
            if rw > 2:
                blit(frame, rect(rw, self.rule_h, self.house.rgb("accent")), s["cx"] - rw / 2 + dx, y)


# ---------------------------------------------------------------- name card

@register(LayoutKind.name_card)
class NameCard(PhoneComp, PictureComp):
    """A real portrait with the person's name and role beside it. Full frame, a name stands only beside a picture
    that really shows that person: with no real portrait, or one whose face no crop of the card's shape keeps
    whole, the card is incomplete (job.missing) and dropped. As a panel it is a lower third over the shot's own
    picture: one or more names, each with the role that follows it."""

    share_start = (0.2, 0.1)
    WIDE = 900 / 1920  # of the frame's width: how far a card grows before a name wraps

    @classmethod
    def panel_share(cls, spec: Any, extra: Optional[dict] = None) -> tuple[float, float]:
        """Every name on one line when that takes no more than WIDE, else wrapped_share()."""
        for px in PHONE_PX:
            ex = {**(extra or {}), "_px": px, "_max": (cls.WIDE, cls.share_max[1]), "_one_line": True}
            w, h = DataComp.panel_share.__func__(cls, spec, ex)
            if cls(cls.sizing_job(spec, ex), int(1920 * w) // 2 * 2, int(1080 * h) // 2 * 2, True).fits():
                return w, h
        return cls.wrapped_share(spec, extra)

    @classmethod
    def wrapped_share(cls, spec: Any, extra: Optional[dict] = None) -> tuple[float, float]:
        """The narrower card, long names over two or three lines, for a picture without room for the wide one."""
        return super().panel_share(spec, extra)

    def build(self) -> None:
        self.people: list[dict] = []
        for i, e in enumerate(self.spec.elements):
            c = self.job.cues[i]
            if e.role == "name" and e.text.strip() and _live(c):
                self.people.append({"name": e.text.strip(), "cue": c, "role": None})
            elif e.role == "role" and e.text.strip() and _live(c) and self.people:
                p = self.people[-1]
                p["role"], p["rc"] = e.text.strip(), replace(c, appear=max(c.appear, p["cue"].appear + 0.3))
        if not self.people:
            self.job.missing.append("name_card: no name")
            return
        self.bar, gap = max(4, self.fs(10, 7)), self.fs(40, 26)
        side = self.bar + gap
        lim = 0.3 * self.job.width
        fn, fr = font("Bold", self.fs(self.vp, self.vp)), font("Medium", self.fs(self.lp, self.lp))
        y, g, between = 0.0, self.fs(34, 22), self.fs(64, 36)
        for p in self.people:
            whole = bool(self.job.extra.get("_one_line")) or text_width(p["name"], fn) <= self.bw - side
            for text, f in ((p["name"], fn), (p["role"], fr)):
                if text:
                    one = text_width(text, f)
                    self.need_w(side + 4 + (one if one <= lim or (whole and f is fn) else next((w for w in (_min2(text, f), min_width(text, f, 3)) if w <= 1.2 * lim),
                                                                      min_width(text, f, 3))))
            p["np"] = self.piece(p["name"], 76, self.vp, "Bold", max_w=self.bw - side, lines=1 if whole else 3)
            p["rp"] = self.piece(p["role"], 52, self.lp, "Medium", "light", self.bw - side, 3) if p["role"] else None
            p["y"] = y
            y += p["np"].h
            if p["rp"] is not None:
                p["ry"] = y + g
                y += g + p["rp"].h
            p["end"] = y
            y += between
        y -= between
        desc = self.fs(14, 10)
        self.x0, self.y0 = self.box[0] + side, self.box[1] + self.title_h
        self.steps = [(p["cue"].appear, self.y0 + p["end"] + desc) for p in self.people]
        self.need[1] = self.title_h + y + desc
        self.used_h = self.title_h + y + desc

    def _draw_panel(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        down = 0.0
        for p in self.people:
            c = p["cue"]
            if t < c.appear:
                continue
            down += (p["end"] - down) * _ease_in(t, c.appear, 0.5)
            w = wipe(p["np"].spr, ez.ease_out_cubic(ez.progress(t, c.appear + 0.1, c.appear + 0.65)))
            if w is not None:
                blit(frame, w, self.x0 + ox, self.y0 + p["y"] - p["np"].top + oy)
            if p["rp"] is not None:
                o = _ease_in(t, p["rc"].appear)
                p["rp"].put(frame, self.x0 + ox, self.y0 + p["ry"] + oy + self.fs(10, 6) * (1 - o), o)
        if t >= self.t0:
            _fill(frame, self.box[0] + ox, self.y0 + oy, self.box[0] + self.bar + ox, self.y0 + down + oy, self.c_accent)

    def setup(self) -> None:
        if self.panel:
            return super().setup()
        if len(self.job.els("name")) > 1:
            self.job.missing.append("name_card: one portrait can not carry two names; more than one name is a panel")
            return
        name, role, por = self.job.first("name"), self.job.first("role"), self.job.first("portrait")
        ph = self.bh * 0.78  # the portrait fills most of the box height
        pw = ph * 0.8
        self.gap = self.px(64)
        tw = min(0.45 * self.W, self.bw - pw - self.gap)
        if tw < 0.3 * self.W:  # a narrow frame: the portrait gives way to the text column
            tw = 0.3 * self.W
            pw = self.bw - tw - self.gap
            ph = pw / 0.8
        if por is None or por[0] not in self.job.pictures:
            self.job.missing.append("name_card: no real portrait")
            return
        img = still_of(self.job, por[0], pw, ph, crop_only=True)
        if img is None:
            self.job.missing.append("name_card: the portrait cannot be cropped to the card with every face whole")
            return
        self.pic = (framed(img, pw, ph, self.house, self.k), por[2])
        self.name = (self.balanced(name[1].text, 120, "paper", tw, MIN_HEAD_PX, 0.0, "Bold", caps=False),
                     name[2]) if name and name[1].text else None
        self.role = (self.balanced(role[1].text, 40, "muted", tw, MIN_BODY_PX, 0.14), role[2]) \
            if role and role[1].text else None
        if self.role is not None and self.name is not None:  # the role never comes before the name
            c = self.role[1]
            self.role = (self.role[0], replace(c, appear=max(c.appear, self.name[1].appear + 0.3)))
        textw = max([s[0].w for s in (self.name, self.role) if s is not None] or [0])
        self.rule_h = max(3, self.px(6))
        self.th = (self.name[0].h + self.px(52) if self.name else 0) + (self.role[0].h if self.role else 0)
        self.x0 = self.box[0] + (self.bw - (pw + self.gap + textw)) / 2
        self.tx = self.x0 + pw + self.gap
        self.pw, self.ph = pw, ph
        self.cy = self.box[1] + self.bh / 2

    def draw(self, frame: np.ndarray, t: float) -> None:
        if self.panel:
            return self._draw_panel(frame, t)
        if t >= self.pic[1].appear:
            spr, c = self.pic
            p = self.settle(t, c, 0.6)
            dy = -self.px(12) * ez.ease_in_out_sine(ez.progress(t, c.appear, self.dur))
            blit(frame, spr, self.x0 - self.px(40) * (1 - p), self.cy - self.ph / 2 + dy, p)
        y = self.cy - self.th / 2
        if self.name is not None:
            spr, c = self.name
            if t >= c.appear:
                w = wipe(spr, ez.ease_out_cubic(ez.progress(t, c.appear, c.appear + 0.55)))
                drift_x = self.px(10) * ez.progress(t, c.appear, self.dur)
                if w is not None:
                    blit(frame, w, self.tx + drift_x, y)
                rw = min(spr.w, self.px(220)) * ez.ease_out_cubic(ez.progress(t, c.word, c.word + 0.5))
                if rw > 2:
                    blit(frame, rect(rw, self.rule_h, self.house.rgb("accent")), self.tx + drift_x,
                         y + spr.h + self.px(20))
            y += spr.h + self.px(52)
        if self.role is not None:
            spr, c = self.role
            if t >= c.appear:
                p = self.settle(t, c)
                x = self.tx + self.px(10) * ez.progress(t, c.appear, self.dur)
                blit(frame, spr, x, y + self.px(14) * (1 - p), p)


# ---------------------------------------------------------------- list slideshow

@register(LayoutKind.list_slideshow)
class ListSlideshow(PictureComp):
    """One framed real picture per spoken item. Each arrives on its word, sliding in from the right as the
    hero; the earlier ones step back to a column on the left, newest on top (at most KEEP kept)."""

    KEEP = 3

    def make_ground(self):  # noqa: ANN201
        g = ink_ground(self.W, self.H, self.house).copy()
        step, d, o = max(6, self.px(30)), max(1, self.px(3)), max(3, self.px(30)) // 2
        paper = np.array(self.house.rgb("paper"), np.float32)
        for oy in range(d):  # a faint dot grid: our own ground, not graph paper
            for ox in range(d):
                v = g[o + oy::step, o + ox::step].astype(np.float32)
                g[o + oy::step, o + ox::step] = (v * 0.9 + paper * 0.1).astype(np.uint8)
        return g

    def setup(self) -> None:
        items = self.job.els("item")
        n = len(items)
        m = min(self.KEEP, max(0, n - 1))
        self.m = m
        col = self.bw * 0.27 if m else 0.0
        gap = self.px(56) if m else 0.0
        caps = [self.label(el.text, 52, max_w=self.bw - col - gap, floor=MIN_BODY_PX, align="center") if el.text else None
                for _, el, _ in items]
        ch = max((c.h for c in caps if c is not None), default=0)
        self.cgap = self.px(22)
        avail = self.bh - ch - self.cgap
        hw = min(0.53 * self.W, self.bw - col - gap, avail * 1.78)  # the hero about half the frame width
        hh = min(hw / 1.5, avail)
        a = hw / hh
        x0 = self.box[0] + (self.bw - col - gap - hw) / 2  # column and hero centred as one group
        self.hero = (x0 + col + gap, self.box[1] + (self.bh - hh - ch - self.cgap) / 2)
        self.hw, self.hh = hw, hh
        smalls = [self.label(el.text, MIN_LABEL_PX, max_w=col, floor=MIN_LABEL_PX, align="center",
                             most=2) if el.text and m else None
                  for _, el, _ in items]
        sch = max((c.h for c in smalls if c is not None), default=0)
        self.sgap = self.px(10)
        if m:
            vgap = self.px(20)
            slot = (self.bh - (m - 1) * vgap) / m
            th = min(slot - sch - self.sgap, col / a)
            self.s = th / hh
            self.slots = [(x0 + (col - th * a) / 2,
                           self.box[1] + r * (slot + vgap) + (slot - th - sch - self.sgap) / 2) for r in range(m)]
        else:
            self.s, self.slots = 1.0, []
        self.items = []
        for (i, el, cue), cap, small in zip(items, caps, smalls):
            pic = self.framed_pic(i, hw, hh)
            if pic is None:
                continue
            self.items.append(dict(cue=cue, pic=pic, cap=cap, small=small))

    def _target(self, k: int, t: float) -> dict[int, tuple[float, ...]]:
        """Resting pose of every arrived item once k items have arrived:
        (x, y, scale, opacity, hero caption, small caption)."""
        poses = {}
        for j in range(k):
            if j == k - 1:
                c = self.items[j]["cue"]
                dx = -self.px(18) * ez.ease_in_out_sine(ez.progress(t, c.appear, self.dur))
                poses[j] = (self.hero[0] + dx, self.hero[1], 1.0, 1.0, 1.0, 0.0)
            else:
                r = k - 2 - j
                x, y = self.slots[min(r, self.m - 1)]
                gone = r >= self.m
                poses[j] = (x, y + (self.px(40) if gone else 0), self.s, 0.0 if gone else 1.0, 0.0, 1.0)
        return poses

    def _poses(self, k: int, t: float) -> dict[int, tuple[float, ...]]:
        """Poses at time t with k items arrived: the last arrival's move eases from wherever things stood
        when it began, so arrivals closer together than SLIDE_S never jump."""
        if k == 0:
            return {}
        start = self.items[k - 1]["cue"].appear
        before = self._poses(k - 1, start)
        before[k - 1] = (self.W + self.px(60), self.hero[1], 1.0, 1.0, 0.0, 0.0)
        u = ez.ease_in_out_cubic(ez.progress(t, start, start + SLIDE_S))
        after = self._target(k, t)
        return {j: tuple(ez.lerp(a, b, u) for a, b in zip(before[j], after[j])) for j in after}

    def draw(self, frame: np.ndarray, t: float) -> None:
        k = sum(1 for it in self.items if t >= it["cue"].appear)
        poses = self._poses(k, t)
        for j in sorted(poses):  # newest drawn last, on top
            x, y, s, op, hc, sc = poses[j]
            if op <= 0.003:
                continue
            it = self.items[j]
            if abs(s - self.s) < 0.002:  # at rest in the column: the small frame is made once
                if "pic_s" not in it:
                    it["pic_s"] = scaled(it["pic"], self.s)
                spr = it["pic_s"]
            else:
                spr = scaled(it["pic"], s)
            blit(frame, spr, x, y, op)
            cap = it["cap"]
            if cap is not None and hc > 0.5:
                blit(frame, cap, x + self.hw * s / 2 - cap.w / 2, y + self.hh * s + self.cgap, ((hc - 0.5) * 2) ** 2)
            small = it["small"]
            if small is not None and sc > 0.92:  # only once the picture has (nearly) settled in its slot
                blit(frame, small, x + self.hw * s / 2 - small.w / 2, y + self.hh * s + self.sgap,
                     op * (sc - 0.92) / 0.08)


# ---------------------------------------------------------------- date title

DATE_RE = re.compile(r"^(?P<head>.*?)[\s,]*(?P<year>\d{4}s?)\s*$")


@register(LayoutKind.date_title)
class DateTitle(PictureGround):
    """A date over darkened related footage: the month large in Inter Bold, an amber rule drawing out from the
    centre, the year in tracked SemiBold beneath, an optional label under it; all on the date's word."""

    def setup(self) -> None:
        self.setup_ground()
        d = self.job.first("date")
        self.cue_d = d[2] if d else None
        text = d[1].text.strip() if d else ""
        m = DATE_RE.match(text)
        head, year = (m.group("head").strip(), m.group("year")) if m and m.group("head").strip() else (text, "")
        self.head = self.label(head, 210, "paper", "Bold", caps=False, max_w=self.bw * 0.9, floor=MIN_HEAD_PX,
                               shadow=0.45) if head else None
        self.year = self.label(year, 76, "paper", max_w=self.bw * 0.9, floor=MIN_BODY_PX, tracking_em=0.45,
                               shadow=0.45) if year else None
        lab = self.job.first("label")
        self.lab = None
        if lab and lab[1].text:
            c = lab[2]
            if self.cue_d is not None:  # the label follows the date, never leads it
                c = replace(c, appear=max(c.appear, self.cue_d.appear + 0.5))
            self.lab = (self.label(lab[1].text, 46, "paper", max_w=self.bw * 0.8, lines=2, floor=MIN_LABEL_PX,
                                   tracking_em=0.12, shadow=0.5, align="center"), c)
        self.rule_h = max(3, self.px(5))
        self.rgap = self.px(30)
        parts = [s.h for s in (self.head, self.year) if s is not None]
        self.total = sum(parts) + (2 * self.rgap + self.rule_h if len(parts) == 2 else 0) + \
            (self.lab[0].h + self.px(40) if self.lab else 0)
        self.rule_w = max([s.w for s in (self.head, self.year) if s is not None] or [0]) * 0.55

    def draw(self, frame: np.ndarray, t: float) -> None:
        c = self.cue_d
        if c is None or t < c.appear:
            return
        cx = self.box[0] + self.bw / 2
        y = self.box[1] + (self.bh - self.total) / 2
        if self.head is not None:
            p = self.settle(t, c, 0.6)
            s = 1.0 + 0.04 * ez.progress(t, c.appear, self.dur)  # the month grows a touch over its hold
            spr = scaled(self.head, s)
            blit(frame, spr, cx - spr.w / 2, y - (spr.h - self.head.h) / 2 + self.px(30) * (1 - p), p)
            y += self.head.h + self.rgap
        if self.head is not None and self.year is not None:
            rw = self.rule_w * ez.ease_out_cubic(ez.progress(t, max(c.appear, c.word - 0.05), c.word + 0.5))
            if rw > 2:
                blit(frame, rect(rw, self.rule_h, self.house.rgb("accent")), cx - rw / 2, y)
            y += self.rule_h + self.rgap
        if self.year is not None:
            p = ez.ease_out_cubic(ez.progress(t, c.appear + 0.2, c.appear + 0.7))
            blit(frame, self.year, cx - self.year.w / 2, y - self.px(20) * (1 - p), p)
            y += self.year.h + self.px(40)
        if self.lab is not None and t >= self.lab[1].appear:
            spr, lc = self.lab
            p = self.settle(t, lc)
            blit(frame, spr, cx - spr.w / 2, y + self.px(12) * (1 - p), p)


# ---------------------------------------------------------------- equals card

@register(LayoutKind.equals_card)
class EqualsCard(PhoneComp):
    """Two quantities joined by an equals sign on the ink ground: the left on its words, the equals sign
    drawing on just before the right, the right (in the comparison teal) on its own words. A panel, or a right side
    of several parts (a sum), is set as an equation: in one row when that is not too wide, else line under line."""

    share_start = (0.22, 0.16)
    ACROSS_MAX = 0.38  # of the frame's width; a wider equation is set line under line

    def build(self) -> None:
        left = self.job.first("left")
        rights = [x for x in self.job.els("right") if x[1].text.strip() and _live(x[2])]
        if left is None or not left[1].text.strip() or not rights:
            self.parts = []
            if left is None or not self.job.els("right"):
                self.job.missing.append("equals_card: an equation needs a left and a right side")
            if left is None:
                return
        many = len(rights) > 1
        floor = self.vp
        bases = (120, 96) if many else (130, 130)  # left term, right terms
        f = font("Black", self.fs(floor, floor))
        self.sw, self.sg = self.fs(70, 38), self.fs(44, 24)  # a sign and the gap beside it
        lead = self.sw + self.sg
        lim = 0.22 * self.job.width

        def want(text: str) -> float:
            one = text_width(text, f, 0.01 * f.size) + 4
            return one if one <= lim else max(_min2(text, f, 0.01 * f.size) + 4, one / 1.9)
        lw, rw = want(left[1].text.strip()), max([want(e.text.strip()) for _i, e, _c in rights] or [0.0])
        across = lw + self.sg + lead + rw
        room = self.ACROSS_MAX * self.job.width if self.panel else self.bw
        self.across = across <= min(room, self.bw + 0.5 if not self.job.extra.get("_no_zoom") else room)
        if self.across:
            self.need_w(across)
            free = self.bw - self.sg - lead
            lmax, rmax = free * lw / (lw + rw), free * rw / (lw + rw)
        else:
            self.need_w(max(lw, lead + rw))
            lmax, rmax = self.bw, self.bw - lead
        piece = lambda text, base, color, w: self.piece(text, base, floor, "Black", color, w, 2, tracking_em=0.01)  # noqa: E731
        lp = piece(left[1].text.strip(), bases[0], "paper", lmax)
        rps = [piece(e.text.strip(), bases[1], "accent2", rmax) for _i, e, _c in rights]
        g, desc = self.fs(56, 34), self.fs(16, 11)
        right_h = sum(p.h for p in rps) + g * max(0, len(rps) - 1)
        top = self.box[1] + self.title_h
        if self.across:
            h = max(lp.h, right_h)
            x = self.box[0] + lp.w + self.sg
            self.parts = [(None, 0.0, lp, self.box[0], top + (h - lp.h) / 2, left[2])]
            y = top + (h - right_h) / 2
            self.used_w = max(lp.w + self.sg + lead + max([p.w for p in rps] or [0]), self.title_spr.w if self.title_spr else 0)
        else:
            h, x = lp.h + (g + right_h if rps else 0), self.box[0]
            self.parts = [(None, 0.0, lp, x, top, left[2])]
            y = top + lp.h + g
            self.steps = [(left[2].appear, top + lp.h + desc)]
            self.used_w = max([lp.w, self.title_spr.w if self.title_spr else 0] + [lead + p.w for p in rps])
        for k, (p, (_i, _e, c)) in enumerate(zip(rps, rights)):
            self.parts.append(("+" if k else "=", x, p, x + lead, y, c))
            if not self.across:
                self.steps.append((c.appear, y + p.h + desc))
            y += p.h + g
        self.used_h = self.title_h + h + desc
        self.need[1] = self.title_h + h + desc

    def _draw_equation(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        bar = max(4, self.fs(13, 7))
        for sign, sx, p, x, y, c in self.parts:
            if t < c.appear:
                continue
            o = _ease_in(t, c.appear + (0.15 if sign else 0.0))
            p.put(frame, x + ox + (self.fs(16, 10) * (1 - o) if sign else 0), y + oy, o)
            if sign is None:
                continue
            u = ez.ease_out_cubic(ez.progress(t, c.appear, c.appear + 0.35))  # the sign leads its part
            cy = y + p.h / 2 + oy
            if sign == "=":
                for d in (-1, 1):
                    yy = cy + d * bar * 1.35 - bar / 2
                    _fill(frame, sx + ox, yy, sx + self.sw * u + ox, yy + bar, self.c_accent)
            else:
                m, s = sx + self.sw / 2 + ox, self.sw * 0.4 * u
                _fill(frame, m - s, cy - bar / 2, m + s, cy + bar / 2, self.c_accent)
                _fill(frame, m - bar / 2, cy - s, m + bar / 2, cy + s, self.c_accent)

    def setup(self) -> None:
        self.equation = self.panel or len(self.job.els("right")) > 1
        if self.equation:
            return super().setup()
        left, right = self.job.first("left"), self.job.first("right")
        self.eqw, self.gx = self.px(96), self.px(60)
        self.mw = (self.bw - self.eqw - 2 * self.gx) / 2
        texts = [e[1].text.upper() for e in (left, right) if e and e[1].text]
        big, floor = self.fs(168, MIN_HEAD_PX), self.fs(MIN_HEAD_PX, MIN_HEAD_PX)
        # one size for both sides (the smaller fit), so the two quantities read as equals
        size = min([fit_text(tx, "Black", big, self.mw, 2, floor, 0.02)[0].size for tx in texts] or [big])
        self.sides = []
        for n, (e, col) in enumerate(((left, "paper"), (right, "accent2"))):
            if e and e[1].text:
                spr = self.label(e[1].text, size / self.k, col, "Black", max_w=self.mw, lines=2, floor=MIN_HEAD_PX,
                                 tracking_em=0.02, align="center")
                self.sides.append((n, spr, e[2]))
        self.cy = self.box[1] + self.bh / 2
        self.bar_h = max(4, self.px(16))
        self.eq_t = None
        if left is not None and right is not None:
            t0 = max(left[2].appear + 0.3, right[2].appear - 0.35)
            self.eq_t = (t0, t0 + 0.35)

    def draw(self, frame: np.ndarray, t: float) -> None:
        if self.equation:
            return self._draw_equation(frame, t)
        cx = self.box[0] + self.bw / 2
        for n, spr, c in self.sides:
            if t < c.appear:
                continue
            p = self.settle(t, c, 0.55)
            sign = -1 if n == 0 else 1
            inward = -sign * self.px(16) * ez.ease_in_out_sine(ez.progress(t, c.appear, self.dur))
            x = cx + sign * (self.eqw / 2 + self.gx + self.mw / 2) - spr.w / 2 + inward
            dx, dy = (0.0, self.px(30) * (1 - p)) if n == 0 else (self.px(60) * (1 - p), 0.0)
            blit(frame, spr, x + dx, self.cy - spr.h / 2 + dy, p)
        if self.eq_t is not None and t >= self.eq_t[0]:
            amber = self.house.rgb("accent")
            for b, yoff in enumerate((-1, 1)):
                u = ez.ease_out_cubic(ez.progress(t, self.eq_t[0] + 0.08 * b, self.eq_t[1] + 0.08 * b))
                if self.eqw * u > 1:
                    blit(frame, rect(self.eqw * u, self.bar_h, amber), cx - self.eqw / 2,
                         self.cy + yoff * self.px(20) - self.bar_h / 2)


# ---------------------------------------------------------------- size grid

@register(LayoutKind.size_grid)
class SizeGrid(PhoneComp):
    """One tile beside the many of the same size it takes to match: the ratio is seen, not only read. Of a
    fraction (2.5 times) the last tile is drawn in part."""

    share_start = (0.26, 0.22)
    TILES_S = 0.8  # all tiles are in this long after their words

    def count(self, many: Optional[tuple]) -> tuple[int, float]:
        """(tiles, how much of the last one is filled) of the first number in the text."""
        m = re.search(r"\d[\d,]*(?:\.\d+)?", many[1].text) if many else None
        v = float(m.group().replace(",", "")) if m else 0.0
        if v <= 0:
            self.job.missing.append("size_grid: the many has no number")
            return 1, 1.0
        n = int(np.ceil(v - 1e-9))
        return n, v - (n - 1)

    def build(self) -> None:
        one, many = (x if x is not None and _live(x[2]) else None for x in (self.job.first("one"), self.job.first("many")))
        n, self.last = self.count(many) if many else (1, 1.0)
        cols = n if n <= 4 else int(np.ceil(np.sqrt(n * 1.4)))
        rows = int(np.ceil(n / cols))
        least = 56 if n <= 30 else 36 if n <= 80 else 14  # a tile, its gap in proportion
        opening = self.W >= 0.6 * self.job.width  # the large size of a panel that docks
        side0 = self.fs(least, least) if opening else int(round(least * self.OH / 1080))
        gap, mid, lg = max(2, round(side0 * 10 / 56)), self.fs(80, 48), self.fs(40, 26)
        big = 96 if self.vp > PHONE_PX[1][1] else self.vp  # the figure under the tiles
        f, fb = font("SemiBold", self.fs(self.lp, self.lp)), font("Black", self.fs(big, big))
        num, unit = split_number(many[1].text) if many else ("", "")
        texts, ng = (one[1].text.strip() if one else "", unit), self.fs(24, 14)
        words = [max((text_width(w, f) for w in x.split()), default=0.0) for x in texts]
        line = text_width(texts[0], f)  # a short label never breaks in two
        words[0] = max(words[0], line if line <= 0.14 * self.job.width else _min2(texts[0], f))
        words[1] += text_width(num, fb) + ng
        need = [max(w, k * side0 + (k - 1) * gap) for w, k in zip(words, (1, cols))]
        self.need_w(need[0] + mid + max(need[1], text_width(num, fb) + ng + _min2(unit, f)) + 6)
        room = self.bw - mid
        lw = max(words[0] + 4, side0)
        self.num = self.piece(num, 96, big, "Black", "accent2", room - lw) if num else None
        self.nw = self.num.w + ng if num else 0
        labs = [self.piece(x, 52, self.lp, "SemiBold", col, w, 2) if x else None
                for x, col, w in ((texts[0], "paper", lw), (unit, "accent2", max(1.0, room - lw - self.nw)))]
        cap = self.num.h if num else 0  # the unit stands on the figure's baseline
        self.drop = [max(0, cap - (p.f.getbbox("H")[3] - p.f.getbbox("H")[1])) if p else 0 for p in labs]
        lab_h = max([p.h + d for p, d in zip(labs, self.drop) if p] + [cap]) + lg + self.fs(16, 11)
        side = min((room - lw - gap * (cols - 1)) / cols, lw, 3 * side0 if opening else side0)
        if not (self.panel and self.job.extra.get("_no_zoom")):
            side = min(side, (self.bh - self.title_h - lab_h - gap * (rows - 1)) / rows)
        self.need[1] = self.title_h + rows * side0 + (rows - 1) * gap + lab_h
        if side < side0 - 0.5:
            self.shrunk = True
        self.ok = self.ok and side >= 10
        top = self.box[1] + self.title_h
        base = top + rows * side + (rows - 1) * gap
        first = max(side, labs[0].w if labs[0] else 0)
        x1 = self.box[0] + first + mid
        self.side = side
        self.parts = []
        for x, col, lab, at in ((one, "paper", labs[0], [(self.box[0], base - side)]),
                                (many, "accent2", labs[1], [(x1 + (k % cols) * (side + gap), base - side - (k // cols) * (side + gap))
                                                            for k in range(n)])):
            if x is not None:
                self.parts.append((x[2], self.house.rgb(col), at, lab, at[0][0], base + lg))
        self.used_w = first + mid + max(cols * side + (cols - 1) * gap, self.nw + (labs[1].w if labs[1] else 0))
        self.used_h = base - self.box[1] + lab_h

    def _draw_panel(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        for p, (c, col, at, lab, lx, ly) in enumerate(self.parts):
            if t < c.appear:
                continue
            self._tiles(frame, t, c, col, at, self.last if p else 1.0, ox, oy)
            o = _ease_in(t, c.appear)
            y = ly + oy + self.fs(10, 6) * (1 - o)
            if p and self.num is not None:
                self.num.put(frame, lx + ox, y, o)
            if lab is not None:
                lab.put(frame, lx + ox + (self.nw if p else 0), y + self.drop[p], o)

    def _tiles(self, frame: np.ndarray, t: float, c: Any, col: tuple, at: list, last: float, ox: float = 0.0,
               oy: float = 0.0) -> None:
        for k, (x, y) in enumerate(at):
            start = c.appear + (self.TILES_S - 0.3) * k / max(1, len(at))
            p = ez.ease_out_cubic(ez.progress(t, start, start + 0.3))
            if p <= 0:
                continue
            x, y = x + ox, y + oy
            if k == len(at) - 1 and last < 0.999:  # the outline shows the whole tile the part is a part of
                s, lw = self.side, max(2, self.fs(4, 3))
                for r in ((x, y, x + s, y + lw), (x, y + s - lw, x + s, y + s), (x, y, x + lw, y + s), (x + s - lw, y, x + s, y + s)):
                    _fill(frame, *r, col, p)
                _fill(frame, x, y, x + s * last * p, y + s, col)
                continue
            w = self.side * (0.7 + 0.3 * p)
            blit(frame, rect(w, w, col), x + (self.side - w) / 2, y + (self.side - w) / 2, p)

    def setup(self) -> None:
        if self.panel:
            return super().setup()
        one, many = self.job.first("one"), self.job.first("many")
        n, self.last = self.count(many) if many else (1, 1.0)
        cols = n if self.last < 1 and n <= 4 else int(np.ceil(np.sqrt(n)))
        rows = int(np.ceil(n / cols))
        gap, lab_h = self.px(14), self.px(130)
        mid = self.px(130)  # between the one and the many
        wide: list[float] = []
        for _ in range(2):  # again with the labels' own height: a long one takes a third line
            side = min((self.bh - lab_h - gap * (rows - 1)) / rows, (self.bw - mid - gap * (cols - 1)) / (cols + 1),
                       self.px(210))
            many_w, many_h = cols * side + (cols - 1) * gap, rows * side + (rows - 1) * gap
            x0 = self.box[0] + (self.bw - side - mid - many_w) / 2
            top = self.box[1] + (self.bh - many_h - lab_h) / 2
            base = top + many_h
            self.side = side
            self.parts = []
            wide = wide or [max(w, side + mid * 0.8) for w in (side, many_w)]  # smaller tiles never cut a label's words
            for e, col, x, w, at in ((one, "paper", x0, side, [(x0, base - side)]),
                                     (many, "accent2", x0 + side + mid, many_w,
                                      [(x0 + side + mid + (k % cols) * (side + gap), base - side - (k // cols) * (side + gap))
                                       for k in range(n)])):
                if e is None:
                    continue
                lab = self.label(e[1].text, 56, col, "Bold", max_w=wide[e is many], lines=2, floor=MIN_BODY_PX,
                                 align="center")
                self.parts.append((e[2], self.house.rgb(col), at, lab, x + w / 2, base + self.px(26)))
            lab_h = max([lab_h] + [self.px(26) + p[3].h for p in self.parts])

    def draw(self, frame: np.ndarray, t: float) -> None:
        if self.panel:
            return self._draw_panel(frame, t)
        for i, (c, col, at, lab, cx, ly) in enumerate(self.parts):
            if t < c.appear:
                continue
            self._tiles(frame, t, c, col, at, self.last if i else 1.0)
            blit(frame, lab, cx - lab.w / 2, ly, self.settle(t, c))
