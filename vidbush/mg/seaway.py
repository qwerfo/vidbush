"""A sea route that stays at sea: the shortest way over a raster of the bundled land shapes.

A great circle from Aden to Amsterdam runs over Arabia and Europe and reads as a flight. This finds the way round.
Straits narrower than a raster cell are opened by hand (STRAITS). The canals are open only when the map's own words
name one or give a year after its opening; when the way depends on a canal and nothing says, no line is drawn: a ship
of 1620 did not pass Suez, and one of today does not round the Cape.
"""
from __future__ import annotations

import heapq
import math
import re
from functools import lru_cache
from typing import Optional

import cv2
import numpy as np

LatLon = tuple[float, float]

LAND = "ne_50m_admin_0_countries.geojson"
CELLS = 130_000  # raster size: the search stays well under a second
PORT_KM = 130.0  # a port lies this far up its river or bay at most (Hamburg, Seville, Philadelphia)
COAST_COST = (1.6, 1.2)  # cells touching the coast, and the next ones, cost this much more: the line keeps off the land
CANAL_GAIN = 0.8  # a canal that shortens the way to less than this makes it another voyage; else the way without it is drawn
# lon, lat lines of water narrower than a cell
STRAITS = (
    [(-6.6, 35.95), (-5.6, 35.95), (-4.6, 36.0)],  # Gibraltar
    [(25.6, 39.9), (26.2, 40.05), (26.7, 40.4), (27.6, 40.7), (28.9, 40.95), (29.05, 41.15), (29.2, 41.4)],  # Dardanelles, Bosporus
    [(10.6, 57.9), (11.2, 57.2), (11.0, 56.2), (10.9, 55.5), (11.0, 54.9), (11.4, 54.5), (12.4, 54.6)],  # Great Belt
    [(12.0, 56.5), (12.65, 56.05), (12.75, 55.6), (12.7, 55.2)],  # the Sound
    [(-1.5, 50.2), (0.3, 50.45), (1.0, 50.7), (1.5, 51.0), (2.2, 51.6), (3.2, 52.6)],  # the Channel and Dover
    [(15.5, 37.7), (15.65, 38.2), (15.6, 38.6)],  # Messina
    [(42.6, 13.6), (43.35, 12.6), (44.0, 12.1)],  # Bab el-Mandeb
    [(55.6, 26.2), (56.5, 26.55), (57.0, 25.9)],  # Hormuz
    [(100.2, 4.0), (101.3, 2.7), (102.6, 1.9), (103.5, 1.15), (104.3, 1.25), (105.0, 1.8)],  # Malacca, Singapore
    [(105.2, -5.5), (105.8, -5.95), (106.4, -5.6)],  # Sunda
    [(-169.5, 65.0), (-168.8, 65.8), (-168.5, 66.6)],  # Bering
    [(-122.4, 47.6), (-122.6, 48.15), (-123.3, 48.25), (-124.0, 48.3), (-125.0, 48.55)],  # Puget Sound
    [(-166.0, 54.2), (-164.95, 54.35), (-164.6, 54.9)],  # Unimak Pass
)
CANALS = {
    "suez": (1869, [(32.35, 31.6), (32.33, 30.6), (32.55, 29.9), (32.7, 29.3), (33.2, 28.5), (33.9, 27.6), (34.4, 27.0)]),
    "panama": (1914, [(-79.95, 9.7), (-79.9, 9.3), (-79.55, 8.95), (-79.4, 8.5)]),
}
_YEAR = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def open_canals(text: str) -> tuple[frozenset[str], bool]:
    """(canals open to this voyage, whether the words settle it): a canal named, or years given."""
    named = frozenset(c for c in CANALS if re.search(rf"\b{c}\b", text, re.I))
    if named:
        return named, True
    if re.search(r"\bcape (?:of good hope|horn|route)\b|\b(?:round|around) the cape\b", text, re.I):
        return frozenset(), True
    years = [int(y) for y in _YEAR.findall(text)]
    if not years:
        return frozenset(CANALS), False
    return frozenset(c for c, (y, _) in CANALS.items() if min(years) >= y), True


class _Sea:
    """Raster of land over a box (south, west, north, east); cells even in km at the middle latitude."""

    def __init__(self, box: tuple[float, float, float, float], canals: frozenset[str]) -> None:
        from .mapdraw import load_layer
        self.s, self.w, n, e = box
        self.kx = max(0.35, math.cos(math.radians((self.s + n) / 2)))
        self.d = math.sqrt((n - self.s) * (e - self.w) * self.kx / CELLS)  # degrees of latitude per cell
        self.h, self.wd = int((n - self.s) / self.d) + 2, int((e - self.w) * self.kx / self.d) + 2
        # drawn twice as fine, then a cell mostly land is land: thin peninsulas neither vanish nor swallow bays
        big = np.zeros((self.h * 2, self.wd * 2), np.uint8)
        for _props, rings in load_layer(LAND):
            polys = []
            for r in rings:
                for shift in (-360.0, 0.0, 360.0):
                    lon = r[:, 0] + shift
                    if lon.max() < self.w or lon.min() > e or r[:, 1].max() < self.s or r[:, 1].min() > n:
                        continue
                    polys.append(np.round(np.column_stack([(lon - self.w) * self.kx / self.d * 2,
                                                           (r[:, 1] - self.s) / self.d * 2]) * 16).astype(np.int32))
            if polys:
                cv2.fillPoly(big, polys, 255, cv2.LINE_8, 4)
        land = (cv2.resize(big, (self.wd, self.h), interpolation=cv2.INTER_AREA) > 100).astype(np.uint8)
        self.opened = np.zeros_like(land)
        for line in (*STRAITS, *(CANALS[c][1] for c in canals)):
            for shift in (-360.0, 0.0, 360.0):
                q = [self.cell((la, lo + shift)) for lo, la in line]
                if any(0 <= y < self.h and 0 <= x < self.wd for y, x in q):
                    cv2.polylines(self.opened, [np.array([(x, y) for y, x in q], np.int32)], False, 1, 1, cv2.LINE_4)
        land[self.opened > 0] = 0
        self.land = land
        _, self.part = cv2.connectedComponents(1 - land, connectivity=4)
        near = cv2.dilate(land, np.ones((3, 3), np.uint8))
        far = cv2.dilate(land, np.ones((5, 5), np.uint8))
        self.cost = np.where(near > 0, COAST_COST[0], np.where(far > 0, COAST_COST[1], 1.0)).astype(np.float32)
        self.cost[self.opened > 0] = 1.0

    def cell(self, p: LatLon) -> tuple[int, int]:
        return int(round((p[0] - self.s) / self.d)), int(round((p[1] - self.w) * self.kx / self.d))

    def point(self, y: float, x: float) -> list[float]:
        return [self.s + y * self.d, self.w + x * self.d / self.kx]

    def _ports(self, p: LatLon) -> list[tuple[float, tuple[int, int]]]:
        """(cells away, cell) of the nearest water of every separate sea near p."""
        r = max(1, int(math.ceil(PORT_KM / 111.0 / self.d)))
        y, x = self.cell(p)
        y0, x0 = max(0, y - r), max(0, x - r)
        ys, xs = np.nonzero(self.land[y0:y + r + 1, x0:x + r + 1] == 0)
        if not len(ys):
            return []
        ys, xs = ys + y0, xs + x0
        dist = np.hypot(ys - y, (xs - x) * math.cos(math.radians(p[0])) / self.kx)
        parts, out = self.part[ys, xs], []
        for k in np.unique(parts):
            m = np.nonzero(parts == k)[0]
            i = m[int(np.argmin(dist[m]))]
            if dist[i] <= r:
                out.append((float(dist[i]), (int(ys[i]), int(xs[i]))))
        return out

    def path(self, a: LatLon, b: LatLon) -> Optional[list[tuple[int, int]]]:
        """Cheapest cells from a to b over one sea, or None."""
        ends = [(da + db, ca, cb) for da, ca in self._ports(a) for db, cb in self._ports(b)
                if self.part[ca] == self.part[cb]]
        if not ends:
            return None
        _, start, goal = min(ends)
        step_x = [math.cos(math.radians(self.s + y * self.d)) / self.kx for y in range(self.h)]
        low = min(step_x)
        free, cost = (self.land == 0).tolist(), self.cost.tolist()

        def left(y: int, x: int) -> float:  # never more than the true rest, so the way found is the shortest
            return math.hypot(y - goal[0], (x - goal[1]) * low)
        best, came, done = {start: 0.0}, {}, set()
        heap = [(left(*start), start)]
        while heap:
            _, u = heapq.heappop(heap)
            if u == goal:
                out = [u]
                while u in came:
                    u = came[u]
                    out.append(u)
                return out[::-1]
            if u in done:
                continue
            done.add(u)
            y, x = u
            sx, g = step_x[y], best[u]
            for dy in (-1, 0, 1):
                yy = y + dy
                if not 0 <= yy < self.h:
                    continue
                for dx in (-1, 0, 1):
                    xx = x + dx
                    if not 0 <= xx < self.wd or not free[yy][xx] or (dy and dx and not (free[y][xx] and free[yy][x])):
                        continue
                    ng = g + math.hypot(dy, dx * sx) * cost[yy][xx]
                    v = (yy, xx)
                    if ng < best.get(v, math.inf):
                        best[v], came[v] = ng, u
                        heapq.heappush(heap, (ng + left(yy, xx), v))
        return None

    def clear(self, p: tuple[float, float], q: tuple[float, float]) -> bool:
        """The straight line between two cells crosses no land and does not touch the coast."""
        n = max(2, int(math.hypot(q[0] - p[0], q[1] - p[1]) * 2))
        ys = np.clip(np.round(np.linspace(p[0], q[0], n)).astype(int), 0, self.h - 1)
        xs = np.clip(np.round(np.linspace(p[1], q[1], n)).astype(int), 0, self.wd - 1)
        return bool(self.cost[ys, xs].max() < COAST_COST[0] and not self.land[ys, xs].any())

    def straightened(self, cells: list[tuple[int, int]]) -> np.ndarray:
        """The staircase pulled tight: long pieces first, every piece open sea allows becomes a straight run."""
        pts = np.array(cells, np.float64)
        for _ in range(3):
            span = float(len(pts) - 1)
            while span >= 3:
                n = int(span)
                for i in range(0, len(pts) - n, max(1, n // 5)):
                    if self.clear(pts[i], pts[i + n]):
                        pts[i:i + n + 1] = np.linspace(pts[i], pts[i + n], n + 1)
                span *= 0.75
        return pts

    def drawn(self, cells: list[tuple[int, int]]) -> list[list[float]]:
        """The staircase of cells as a smooth line that is still at sea."""
        pts = self.straightened(cells)
        for sigma in (6.0, 3.0, 1.5):
            n = int(sigma * 3)
            k = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
            pad = np.vstack([2 * pts[0] - pts[1:n + 1][::-1], pts, 2 * pts[-1] - pts[-n - 1:-1][::-1]]) if len(pts) > n + 1 else None
            if pad is None:
                continue
            s = np.column_stack([np.convolve(pad[:, i], k / k.sum(), "valid") for i in (0, 1)])
            at = np.clip(np.round(s).astype(int), 0, (self.h - 1, self.wd - 1))
            ashore = self.land[at[:, 0], at[:, 1]] > 0
            # where the smooth line would cut a cape the staircase stays, blended in over its neighbours
            keep = np.convolve(ashore.astype(float), np.ones(2 * n + 1), "same") > 0
            w = np.convolve((~keep).astype(float), np.ones(n) / n, "same")[:, None] if keep.any() else 1.0
            pts = pts * (1 - w) + s * w
        # straight runs need no points between their ends: a light line is never thinned, so it keeps its stops
        pts = cv2.approxPolyDP(pts.astype(np.float32)[:, None], 0.1, False)[:, 0]
        return [self.point(float(y), float(x)) for y, x in pts]


def _km(points: list[list[float]]) -> float:
    from .routes import path_miles
    return path_miles(points)


def crosses_land(points: list[list[float]], a: LatLon, b: LatLon) -> bool:
    """Whether a line runs over land, its first and last PORT_KM aside."""
    lat, lon = [p[0] for p in points], [p[1] for p in points]
    sea = _Sea(_box(min(lat), min(lon), max(lat), max(lon), 0.1), frozenset(CANALS))
    return ashore(points, a, b, sea) > 0


def ashore(points: list[list[float]], a: LatLon, b: LatLon, sea: _Sea) -> float:
    """Share of a line that lies on land, its first and last PORT_KM aside."""
    from .routes import miles
    on = n = 0
    for p, q in zip(points, points[1:]):
        steps = max(2, int(2 * math.hypot(q[0] - p[0], (q[1] - p[1]) * sea.kx) / sea.d))
        for t in np.linspace(0, 1, steps):
            m = (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
            if min(miles(m, a), miles(m, b)) * 1.609 > PORT_KM:
                n, on = n + 1, on + int(sea.land[sea.cell(m)])
    return on / max(1, n)


def _box(s: float, w: float, n: float, e: float, pad: float) -> tuple[float, float, float, float]:
    dy, dx = max(3.0, (n - s) * pad), max(3.0, (e - w) * pad)
    side = max(n - s + 2 * dy, 0.5 * (e - w + 2 * dx)) - (n - s + 2 * dy)  # never a thin strip: a way round needs room
    return max(-78.0, s - dy - side / 2), w - dx, min(84.0, n + dy + side / 2), e + dx


@lru_cache(maxsize=64)
def _way(a: LatLon, b: LatLon, canals: frozenset[str]) -> Optional[tuple[tuple[float, float], ...]]:
    for pad in (0.5, None):  # near the two ports first, then the whole world
        if pad is None:
            mid = (a[1] + b[1]) / 2
            box = (-60.0, mid - 180.0, 78.0, mid + 180.0)
        else:
            box = _box(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), pad)
        sea = _Sea(box, canals)
        cells = sea.path(a, b)
        if cells is None:
            continue
        # a way along the edge of the box may have a shorter one outside it
        edge = any(y in (0, sea.h - 1) or x in (0, sea.wd - 1) for y, x in cells)
        if edge and pad is not None:
            continue
        return tuple((round(float(y), 4), round(float(x), 4)) for y, x in [list(a), *sea.drawn(cells), list(b)])
    return None


def sea_path(a: LatLon, b: LatLon, text: str = "") -> Optional[list[list[float]]]:
    """[lat, lon] points of the way by sea, or None: no water joins the two, or it depends on a canal the words do
    not settle. A great circle that stays at sea is kept as it is."""
    from .routes import great_circle
    if abs(a[1] - b[1]) > 180:  # across the date line: longitudes run on past 180
        b = (b[0], b[1] + (360 if b[1] < a[1] else -360))
    arc = great_circle(a, b)
    lon = np.degrees(np.unwrap(np.radians([p[1] for p in arc])))
    arc = [[p[0], round(float(x), 4)] for p, x in zip(arc, lon + (a[1] - lon[0]))]
    if not crosses_land(arc, a, b):
        return arc
    canals, settled = open_canals(text)
    way = _way(a, b, canals)
    if not settled and way is not None:
        without = _way(a, b, frozenset())
        if without is None or _km(list(map(list, way))) < CANAL_GAIN * _km(list(map(list, without))):
            return None
        way = without
    return [list(p) for p in way] if way else None
