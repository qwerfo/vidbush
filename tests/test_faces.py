"""The face search keeps real faces and drops texture; a clip's face must be seen again a moment later."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from vidbush.mg.layouts import placement
from vidbush.render import segment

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
    assert segment._same_face(a, (0.45, 0.42, 0.65, 0.62)) and not segment._same_face(a, (0.58, 0.4, 0.78, 0.6))
    assert not segment._same_face(a, (0.7, 0.7, 0.8, 0.8))


def test_a_face_seen_for_a_single_frame_of_a_clip_is_no_face(monkeypatch):
    box = (0.4, 0.1, 0.5, 0.25)
    seen = {5.0, 7.0, 7.1}
    monkeypatch.setattr(segment, "_frame_faces", lambda path, mtime, t, pre: (box,) if t in seen else ())
    assert segment._clip_faces("a.mp4", 1, (1.0, 5.0), "") == ()
    assert segment._clip_faces("a.mp4", 1, (5.0, 7.0), "") == (box,)  # crop and gate both read this


def test_a_face_on_one_keyframe_of_several_is_left_to_the_played_frames(monkeypatch, tmp_path):
    from vidbush.models import Candidate, SourceKind
    keys = [tmp_path / f"k{i}.jpg" for i in range(3)]
    for k in keys:
        k.write_bytes(b"x")
    still, moved, once = (0.4, 0.1, 0.5, 0.25), (0.42, 0.1, 0.52, 0.25), (0.7, 0.7, 0.8, 0.9)
    found = {str(keys[0]): (still,), str(keys[1]): (moved, once), str(keys[2]): ()}
    monkeypatch.setattr(placement, "faces_of", lambda path: found[str(path)])
    c = Candidate(id="c", source=SourceKind.pexels, media="video", keyframes=[str(k) for k in keys])
    assert segment.keyframe_faces(c) == (still, moved)
    c.keyframes = [str(keys[0])]
    assert segment.keyframe_faces(c) == (still,)
