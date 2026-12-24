"""Faces and things in a picture, found offline by two small bundled models (assets/models).

The cascades know a face seen from the front. In real films a panel covered men in caps, a sleeping soldier and
the second of two ships, because nothing saw them.
"""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in 0..1 of the picture

MODELS = Path(__file__).resolve().parents[3] / "assets" / "models"
FACE_W = 960  # width a picture is searched for faces at
FACE_SCORE, THING_SCORE = 0.6, 0.35
SIDE = 416  # the square YOLOX-nano was trained at
PERSON = 0
THINGS = set(range(0, 9)) | set(range(14, 24))  # COCO: people, vehicles and ships, animals; not cups and chairs
_LOCAL = threading.local()  # cv2 networks are not shared between threads


def _model(name: str) -> Any:
    """The network of this thread; None when its file is missing or can not be read (the caller has a fallback)."""
    if not hasattr(_LOCAL, name):
        try:
            net = (cv2.FaceDetectorYN.create(str(MODELS / "face_yunet_2023mar.onnx"), "", (FACE_W, 540), FACE_SCORE, 0.3, 500)
                   if name == "face" else cv2.dnn.readNetFromONNX(str(MODELS / "yolox_nano.onnx")))
        except Exception:  # noqa: BLE001
            net = None
        setattr(_LOCAL, name, net)
    return getattr(_LOCAL, name)


def faces(rgb: np.ndarray) -> Optional[list[Box]]:
    """Every face; None when the model is not there."""
    net = _model("face")
    if net is None:
        return None
    h, w = rgb.shape[:2]
    H = max(1, round(h * FACE_W / w))
    net.setInputSize((FACE_W, H))
    _, found = net.detect(cv2.cvtColor(cv2.resize(rgb, (FACE_W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR))
    return [] if found is None else [(float(x) / FACE_W, float(y) / H, float(x + a) / FACE_W, float(y + b) / H)
                                     for x, y, a, b in found[:, :4]]


@lru_cache(maxsize=1)
def _grid() -> np.ndarray:
    """(column, row, stride) of each of the network's outputs."""
    out = []
    for st in (8, 16, 32):
        yy, xx = np.mgrid[0:SIDE // st, 0:SIDE // st]
        out.append(np.stack([xx.ravel(), yy.ravel(), np.full(xx.size, st)], 1))
    return np.concatenate(out).astype(np.float32)


def things(rgb: np.ndarray) -> list[tuple[bool, Box]]:
    """(is a person, box) of each person, vehicle, ship and animal, largest first; empty when the model is not
    there. A wide picture is also read in two square halves, which finds the ship behind the men in front."""
    h, w = rgb.shape[:2]
    found = _look(rgb)
    if w > 1.3 * h:
        for x0 in (0, w - h):
            found += [(p, ((a * h + x0) / w, b, (c * h + x0) / w, d)) for p, (a, b, c, d) in _look(rgb[:, x0:x0 + h])]
    out: list[tuple[bool, Box]] = []
    for person, b in sorted(found, key=lambda f: -_area(f[1])):
        if not any(q == person and _area((max(b[0], k[0]), max(b[1], k[1]), min(b[2], k[2]), min(b[3], k[3])))
                   > 0.6 * _area(b) for q, k in out):  # the same one again, or the part of it a half shows
            out.append((person, b))
    return out


def _area(b: Box) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _look(rgb: np.ndarray) -> list[tuple[bool, Box]]:
    """What the network finds in one view."""
    net = _model("thing")
    if net is None:
        return []
    h, w = rgb.shape[:2]
    r = SIDE / max(h, w)
    canvas = np.full((SIDE, SIDE, 3), 114, np.uint8)
    small = cv2.resize(rgb, (max(1, round(w * r)), max(1, round(h * r))), interpolation=cv2.INTER_AREA)
    canvas[:small.shape[0], :small.shape[1]] = small[..., ::-1]
    net.setInput(canvas.astype(np.float32).transpose(2, 0, 1)[None])
    p, g = net.forward()[0], _grid()
    mid, size = (p[:, :2] + g[:, :2]) * g[:, 2:], np.exp(p[:, 2:4]) * g[:, 2:]
    score = p[:, 4:5] * p[:, 5:]
    kind, best = score.argmax(1), score.max(1)
    ok = (best >= THING_SCORE) & np.isin(kind, list(THINGS))
    if not ok.any():
        return []
    boxes = np.concatenate([mid - size / 2, size], 1)[ok] / r
    kind, best = kind[ok], best[ok]
    return [(bool(kind[i] == PERSON), (max(0.0, float(boxes[i][0]) / w), max(0.0, float(boxes[i][1]) / h),
                                       min(1.0, float(boxes[i][0] + boxes[i][2]) / w),
                                       min(1.0, float(boxes[i][1] + boxes[i][3]) / h)))
            for i in cv2.dnn.NMSBoxesBatched(boxes.tolist(), best.tolist(), kind.tolist(), THING_SCORE, 0.5)]


def head(person: Box) -> Box:
    """Where a person's head is when no face was found there (seen from behind, or turned down)."""
    x0, y0, x1, y1 = person
    w, h = x1 - x0, y1 - y0
    return x0 + 0.2 * w, y0, x1 - 0.2 * w, y0 + min(0.28 * h, 1.2 * w)
