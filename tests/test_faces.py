"""The face search keeps real faces and drops texture; a clip's cut face must be seen again a moment later."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from vidbush.mg.layouts import placement
from vidbush.render import gate

FACES = Path(__file__).parent / "fixtures" / "faces"  # crops of public domain archive photographs


@pytest.mark.parametrize("name, face", [("face_1", True), ("face_2", True), ("face_3", True), ("face_4", True),
                                        ("not_1", False), ("not_2", False)])
def test_a_second_look_keeps_faces_and_drops_texture(name, face):
    grey = cv2.imread(str(FACES / f"{name}.jpg"), cv2.IMREAD_GRAYSCALE)
    assert placement._faces(grey, 1 / 25)  # the search alone takes all of these for faces
    assert bool(placement.face_boxes(grey)) is face


def test_a_crop_too_flat_to_judge_stays_a_face():
    assert placement.is_face(np.full((300, 300), 90, np.uint8), (100, 100, 80, 80))


def test_boxes_are_the_same_face_when_they_share_a_third_of_the_smaller():
    a = (0.4, 0.4, 0.6, 0.6)
    assert gate._same_face(a, (0.45, 0.42, 0.65, 0.62)) and not gate._same_face(a, (0.58, 0.4, 0.78, 0.6))
    assert not gate._same_face(a, (0.7, 0.7, 0.8, 0.8))


def test_a_cut_face_seen_for_a_single_frame_does_not_fail_the_gate(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from vidbush.config import load_settings
    from vidbush.models import Candidate, Shot, SourceKind, StyleProfile
    from vidbush.render import segment
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"x")
    cand = Candidate(id="c", source=SourceKind.pexels, media="video", local_path=str(clip))
    s = Shot(id="s", beat_id="b", start=0, end=10, duration=10, type="footage", intent="x", candidates=[cand],
             selected="c")
    monkeypatch.setattr(segment, "footage_plan", lambda *a: SimpleNamespace(aspect=1.5, start=0.0, read=10.0))
    monkeypatch.setattr(segment, "video_window", lambda *a: (0.0, 0.3, 1.0, 0.7))
    monkeypatch.setattr(segment, "probe_cached", lambda p: {})
    box = (0.4, 0.1, 0.5, 0.25)  # above the window
    seen = {5.0}
    monkeypatch.setattr(segment, "_clip_faces", lambda p, m, at, pre: tuple(box for t in at if t in seen))
    args = (s, StyleProfile(id="p", name="p"), load_settings(use_dotenv=False))
    assert gate.clip_face_cuts(*args) == []
    seen.add(5.1)
    assert gate.clip_face_cuts(*args)
