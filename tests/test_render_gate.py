"""The picture gate fails a film with no picture, a graphic under 3 s or a face cut by a crop, with timestamps."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from PIL import Image

from vidbush.config import load_settings
from vidbush.models import Candidate, MotionSpec, Shot, ShotList, ShotType, SourceKind, StyleProfile
from vidbush.mg.layouts import placement
from vidbush.render import gate


def _shot(i, start, end, cand=None, kind=ShotType.image):
    return Shot(id=f"shot_{i:03d}", index=i, beat_id="b", start=start, end=end, duration=end - start, type=kind,
                intent="x", candidates=[cand] if cand else [], selected=cand.id if cand else None)


@pytest.fixture()
def still(tmp_path) -> Path:
    p = tmp_path / "wide.png"
    Image.new("RGB", (2400, 1350), (90, 120, 150)).save(p)
    return p


def test_gate_lists_no_picture_short_graphic_and_cut_face(tmp_path, still, monkeypatch):
    settings = load_settings(use_dotenv=False)
    profile = StyleProfile(id="p", name="p")
    ov = tmp_path / "ov.mov"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black@0.0:s=320x180:r=30:d=1.5",
                    "-c:v", "qtrle", str(ov)], check=True)
    pic = lambda i: Candidate(id=f"c{i}", source=SourceKind.wikimedia, media="image", local_path=str(still),  # noqa: E731
                              width=2400, height=1350)
    shots = [_shot(0, 0.0, 5.0, pic(0)), _shot(1, 5.0, 9.0), _shot(2, 9.0, 14.0, pic(2), ShotType.image_overlay)]
    shots[2].overlay = MotionSpec(kind="lower_third", duration=5.0, payload={"text": "Nome"}, start_at=1.0)
    shots[2].overlay_path = str(ov)
    # a move that ends tight on the lower right, far from the face high on the left
    shots[0].kenburns = {"zoom0": 1.0, "zoom1": 2.5, "x0": 0.5, "y0": 0.5, "x1": 0.75, "y1": 0.7}
    monkeypatch.setattr(placement, "faces_of", lambda path: ((0.2, 0.3, 0.3, 0.45),))
    sl = ShotList(project_id="p", shots=shots, duration=14.0)
    report = gate.check(sl, profile, settings, [])
    rules = {(p["rule"], p["shot"]) for p in report["problems"]}
    assert not report["ok"]
    assert ("no_picture", "shot_001") in rules
    assert ("graphic_too_short", "shot_002") in rules  # a 1.5 s lower third
    assert ("face_cut", "shot_000") in rules
    assert "0:10.00-0:11.50 graphic_too_short shot_002" in gate.message(report)


def test_black_outside_a_fade_fails_and_a_fade_does_not(tmp_path):
    seg = tmp_path / "seg.mp4"
    # 1 s of black, then 2 s of picture, then 1 s of black
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=1",
                    "-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=2", "-f", "lavfi", "-i",
                    "color=c=black:s=320x180:r=30:d=1", "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1",
                    "-pix_fmt", "yuv420p", str(seg)], check=True)
    shot = _shot(0, 10.0, 14.0)
    bad = gate.black_stretches([gate.Seg(shot, 10.0, seg, 0.0, 0.0)])
    assert [(p["at"], round(p["to"], 1)) for p in bad] == [(10.0, 11.0), (13.0, 14.0)]  # to the last frame
    assert gate.black_stretches([gate.Seg(shot, 10.0, seg, 1.0, 1.0)]) == []  # deliberate fades


def test_the_renderer_searches_a_clip_for_faces_on_the_frames_the_gate_checks(tmp_path, monkeypatch):
    """A face the gate can find is one the crop already knew about."""
    from types import SimpleNamespace

    from vidbush.render import segment
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"x")
    asked: list[tuple[float, ...]] = []
    monkeypatch.setattr(segment, "_clip_faces", lambda path, mtime, times, pre: asked.append(times) or ())
    monkeypatch.setattr(segment, "probe_cached", lambda p: {"streams": []})
    plan = SimpleNamespace(start=2.0, read=4.0, aspect=16 / 9)
    monkeypatch.setattr(segment, "footage_plan", lambda *a: plan)
    cand = Candidate(id="v", source=SourceKind.local, media="video", local_path=str(clip), width=1920, height=1080)
    shot = _shot(0, 0.0, 4.0, cand, ShotType.footage)
    gate.clip_face_cuts(shot, StyleProfile(id="t", name="t"), load_settings(use_dotenv=False))
    assert len(asked) == 2 and asked[0] == asked[1]


def test_a_segment_that_cannot_be_checked_is_a_problem(tmp_path):
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"x" * 1000)
    shot = _shot(0, 10.0, 14.0)
    for path in (junk, tmp_path / "gone.mp4"):
        got = gate.black_stretches([gate.Seg(shot, 10.0, path, 0.0, 0.0)])
        assert [(p["rule"], p["at"], p["to"]) for p in got] == [("no_picture", 10.0, 14.0)]
        assert "could not be checked" in got[0]["why"]


def test_a_missing_overlay_clip_fails_the_gate(tmp_path, still):
    pic = Candidate(id="c", source=SourceKind.wikimedia, media="image", local_path=str(still), width=2400, height=1350)
    shot = _shot(0, 0.0, 5.0, pic, ShotType.image_overlay)
    shot.overlay_path = str(tmp_path / "gone.mov")
    sl = ShotList(project_id="p", shots=[shot], duration=5.0)
    report = gate.check(sl, StyleProfile(id="p", name="p"), load_settings(use_dotenv=False), [])
    assert report["counts"] == {"overlay_missing": 1}
