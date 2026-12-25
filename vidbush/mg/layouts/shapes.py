"""Two places compared by their outlines at one true scale (shape_compare): over is laid on base on its own word.

Both outlines come from the bundled map data on an equal area projection centred on each place, so the sizes seen
are the sizes meant. A name without a shape there makes the layout incomplete: it is not shown.
"""
from __future__ import annotations

import numpy as np

from ...models import LayoutKind
from .. import easing as ez
from ..geo import outline_km
from ..textdraw import blit, mask_poly, polyline, translucent
from . import register
from .data import DataComp, _ease_in, _fill

NAME_PX = 44  # names and the takeaway line, read on a phone
FLIGHT_S = 0.9  # the second outline travels onto the first


@register(LayoutKind.shape_compare)
class ShapeCompare(DataComp):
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
        size = np.maximum(self.shapes[0][1], self.shapes[1][1])
        dot, gap = self.fs(30, 22), self.fs(16, 12)
        self.names = [self.txt(el[1].text.strip(), 60, NAME_PX, "SemiBold", max_w=self.bw - dot - gap, color=c)
                      for el, c in ((base, "paper"), (over, "accent"))]
        self.dot, self.gap, self.apart = dot, gap, self.fs(64, 40)
        wide = [n.w + dot + gap for n in self.names]
        self.beside = sum(wide) + self.apart <= self.bw
        self.line = (self.txt(line[1].text.strip(), 60, NAME_PX, "Medium", max_w=self.bw, lines=2), line[2]) if line else None
        rows = self.names[0].h if self.beside else self.names[0].h + self.names[1].h
        self.text_h = self.fs(28, 18) + rows + (self.line[0].h if self.line else 0)
        least = 0.27 * self.job.width  # a shape narrower than this is a blot on a phone
        self.need_w(max(least, *wide))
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
            pts = [r * self.scale * (0.94 + 0.06 * o) + at for r in rings]
            col = self.c_accent if k else self.c_paper
            opacity = (0.55 if k else 0.30) * o
            box = (0, 0, frame.shape[1], frame.shape[0])
            translucent(frame, col, opacity, lambda m, loc, pts=pts: mask_poly(m, [loc(p) for p in pts]), box)
            w = max(2, self.fs(4, 3))
            for p in pts:
                n = max(2, int(len(p) * min(1.0, o * 1.05)))
                small = float(np.ptp(p, 0).max()) < 14 * w  # an island is not buried under its own line
                polyline(frame, p[:n], col, max(1, w // 3) if small else w, closed=n == len(p))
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
