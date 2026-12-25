"""Two places compared by their outlines at one true scale (shape_compare): over is laid on base on its own word.

Both outlines come from the bundled map data on an equal area projection centred on each place, so the sizes seen
are the sizes meant. A name without a shape there makes the layout incomplete: it is not shown.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

import cv2
import numpy as np

from ...models import LayoutKind
from .. import easing as ez
from ..geo import outline_km
from ..textdraw import blit, mask_poly, polyline, translucent
from . import register
from .data import PhoneComp, _ease_in, _fill

ISLAND = 0.01  # a ring under this share of its shape's area is filled only: its own outline would bury it
NEAR = 0.3  # a smaller shape may move this share of the larger one's size to lie wholly inside it
FLIGHT_S = 0.9  # the second outline travels onto the first


def _areas(rings: Any) -> list[float]:
    return [abs(float(np.dot(r[:, 0], np.roll(r[:, 1], 1)) - np.dot(r[:, 1], np.roll(r[:, 0], 1)))) / 2 for r in rings]


@lru_cache(maxsize=32)
def rest_place(base: str, over: str) -> tuple[float, float]:
    """Kilometres from the middle of base at which over lies wholly inside it, the nearest such place to the middle;
    (0, 0) when over is not the smaller one or fits nowhere near."""
    a, b = outline_km(base), outline_km(over)
    if a is None or b is None or sum(_areas(b)) >= sum(_areas(a)):
        return 0.0, 0.0
    boxes = [np.concatenate(r) for r in (a, b)]
    size = np.ptp(boxes[0], 0)
    if (np.ptp(boxes[1], 0) >= size).any():
        return 0.0, 0.0
    cell = float(size.max()) / 200
    masks = []
    for rings, box in zip((a, b), boxes):
        lo = (box.min(0) + box.max(0)) / 2
        half = np.ceil(np.ptp(box, 0) / cell / 2).astype(int) + 1
        m = np.zeros((2 * half[1] + 1, 2 * half[0] + 1), np.uint8)
        cv2.fillPoly(m, [np.round((r - lo) / cell + half).astype(np.int32) for r in rings], 1)
        masks.append(m)
    ys, xs = np.nonzero(cv2.erode(masks[0], masks[1], borderType=cv2.BORDER_CONSTANT, borderValue=0))
    if not len(xs):
        return 0.0, 0.0
    off = np.stack([xs - masks[0].shape[1] // 2, ys - masks[0].shape[0] // 2], 1) * cell
    best = off[int(np.argmin((off ** 2).sum(1)))]
    return (float(best[0]), float(best[1])) if np.hypot(*best) <= NEAR * size.max() else (0.0, 0.0)


@register(LayoutKind.shape_compare)
class ShapeCompare(PhoneComp):
    share_start = (0.34, 0.34)

    def build(self) -> None:
        base, over, line = (self.job.first(r) for r in ("base", "over", "label"))
        self.shapes = []
        for role, el in (("base", base), ("over", over)):
            rings = outline_km(el[1].text) if el is not None else None
            if rings is None:
                self.job.missing.append(f"shape_compare: no outline for the {role} '{el[1].text[:40] if el else ''}'")
                return
            box = np.concatenate(rings)
            mid = (box.min(0) + box.max(0)) / 2
            self.shapes.append(([r - mid for r in rings], (box.max(0) - box.min(0)), el[2]))
        self.rest_km = np.array(rest_place(base[1].text, over[1].text))
        size = np.maximum(self.shapes[0][1], self.shapes[1][1])
        dot, gap = self.fs(30, 22), self.fs(16, 12)
        self.names = [self.txt(el[1].text.strip(), 60, self.lp, "SemiBold", max_w=self.bw - dot - gap, color=c)
                      for el, c in ((base, "paper"), (over, "accent"))]
        self.dot, self.gap, self.apart = dot, gap, self.fs(64, 40)
        wide = [n.w + dot + gap for n in self.names]
        self.beside = sum(wide) + self.apart <= self.bw
        self.line = (self.txt(line[1].text.strip(), 60, self.lp, "Medium", max_w=self.bw, lines=2), line[2]) if line else None
        rows = self.names[0].h if self.beside else self.names[0].h + self.names[1].h
        self.text_h = self.fs(28, 18) + rows + (self.line[0].h if self.line else 0)
        least = 0.27 * self.job.width  # a shape narrower than this is a blot on a phone
        self.need_w(max(least, *wide))
        abreast = sum(wide) + self.apart
        if abreast <= 0.4 * self.job.width:  # both names on one line: the height goes to the shapes
            self.need_w(abreast)
        self.need[1] = self.title_h + self.text_h + min(least * size[1] / size[0], 0.36 * self.job.height)
        self.used_h, self.fills = self.need[1], True  # the shapes take whatever room is left
        room = max(1.0, self.bh - self.title_h - self.text_h)
        self.scale = min(0.97 * self.bw / size[0], 0.97 * room / size[1])
        self.mid = (self.bw / 2, self.title_h + room / 2)
        self.top_text = self.title_h + room + self.fs(28, 18)

    def draw(self, frame: np.ndarray, t: float) -> None:
        ox, oy = self.off(t)
        self.draw_title(frame, t, ox, oy)
        if len(self.shapes) < 2 or t < self.t0:
            return
        x0, y0 = self.box[0] + ox, self.box[1] + oy
        cx, cy = x0 + self.mid[0], y0 + self.mid[1]
        for k, (rings, _size, cue) in enumerate(self.shapes):
            o = _ease_in(t, cue.appear, 0.6)
            if o <= 0:
                continue
            fly = 1 - ez.ease_in_out_cubic(ez.progress(t, cue.appear, cue.appear + FLIGHT_S)) if k else 0.0
            at = np.array([cx + 0.22 * self.bw * fly, cy - 0.10 * self.bh * fly])
            if k:
                at = at + self.rest_km * self.scale
            pts = [r * self.scale * (0.94 + 0.06 * o) + at for r in rings]
            col = self.c_accent if k else self.c_paper
            opacity = (0.55 if k else 0.30) * o
            ends = np.concatenate(pts)
            lo, hi = np.maximum(ends.min(0) - 4, 0), np.minimum(ends.max(0) + 4, (frame.shape[1], frame.shape[0]))
            box = (int(lo[0]), int(lo[1]), int(np.ceil(hi[0])), int(np.ceil(hi[1])))  # the outline's own part of the frame
            translucent(frame, col, opacity, lambda m, loc, pts=pts: mask_poly(m, [loc(p) for p in pts]), box)
            w = max(2, self.fs(4, 3))
            areas = _areas(rings)
            for p, area in zip(pts, areas):
                if area >= ISLAND * sum(areas):
                    n = max(2, int(len(p) * min(1.0, o * 1.05)))
                    polyline(frame, p[:n], col, w, closed=n == len(p))
        y, x = y0 + self.top_text, x0
        for k, spr in enumerate(self.names):
            o = _ease_in(t, self.shapes[k][2].appear)
            if o > 0:
                _fill(frame, x, y + (spr.h - self.dot) / 2, x + self.dot, y + (spr.h + self.dot) / 2,
                      self.c_accent if k else self.c_paper, o)
                blit(frame, spr, x + self.dot + self.gap, y, o)
            if self.beside and k == 0:
                x += self.dot + self.gap + spr.w + self.apart
            else:
                x, y = x0, y + spr.h
        if self.line:
            o = _ease_in(t, self.line[1].appear)
            blit(frame, self.line[0], x0, y + self.fs(12, 8) * (1 - o), o)
