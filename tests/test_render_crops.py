"""Crops keep every face whole in the visible picture: between the letterbox bars, for stills and for clips."""
from __future__ import annotations

from vidbush.mg.layouts import placement
from vidbush.render.stillmotion import cover_box

W, H, VIS = 1920, 1080, 803  # 2.39:1 letterbox at 1920x1080
BAND = VIS / H
FACE = (0.42, 0.14, 0.58, 0.34)  # a head high in a 4:3 picture

def _visible(win, face, band=BAND):
    """True when face (x0, y0, x1, y1) is inside the visible band of window (x, y, w, h)."""
    x, y, w, h = win
    m = h * (1 - band) / 2
    e = 1e-4  # the filter writes 5 decimals
    return x - e <= face[0] and face[2] <= x + w + e and y + m - e <= face[1] and face[3] <= y + h - m + e

def test_still_cover_crop_keeps_the_face_between_the_bars(monkeypatch):
    monkeypatch.setattr(placement, "faces_of", lambda path: (FACE,))
    win = cover_box("any.jpg", None, 1600, 1200, W / H, BAND)
    assert win is not None and _visible(win, FACE)
    # the frame-only rule placed the window so the face was whole in the frame but cut by the top bar
    old = cover_box("any.jpg", None, 1600, 1200, W / H)
    assert old is not None and not _visible(old, FACE)

def test_no_cover_crop_can_show_a_face_hidden_by_the_bar(monkeypatch):
    monkeypatch.setattr(placement, "faces_of", lambda path: ((0.4, 0.0, 0.6, 0.12),))
    assert cover_box("any.jpg", None, 1600, 1200, W / H, BAND) is None  # the still is shown whole instead

