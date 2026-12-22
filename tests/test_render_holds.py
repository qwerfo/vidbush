"""A small picture is shown in its designed frame at a readable size, and on screen at most 4 s."""
from __future__ import annotations

import subprocess

import numpy as np
from PIL import Image

from vidbush.config import load_settings
from vidbush.models import Candidate, Shot, ShotList, ShotType, SourceKind
from vidbush.render import segment
from vidbush.render.holds import SMALL_STILL_MAX_S, cap_small_stills


def _shot(i, start, end, cand, kind=ShotType.footage):
    return Shot(id=f"shot_{i:03d}", index=i, beat_id="b", start=start, end=end, duration=end - start, type=kind,
                intent="x", candidates=[cand], selected=cand.id)


def test_small_still_is_framed_at_a_readable_size_not_on_a_blurred_fill(tmp_path):
    settings = load_settings(use_dotenv=False)
    p = tmp_path / "small.png"
    Image.new("RGB", (400, 300), (230, 20, 20)).save(p)
    kb = {"zoom0": 1.0, "zoom1": 1.05, "x0": 0.5, "y0": 0.5, "x1": 0.5, "y1": 0.5}
    img = segment._prepare_still(p, None, kb, settings, tmp_path / "c", 803)
    assert img[5, 5, 0] < 120  # the house ground, not a blurred red copy of the picture
    red = (img[img.shape[0] // 2, :, 0] > 180) & (img[img.shape[0] // 2, :, 1] < 80)
    assert red.sum() >= 400 * 2  # enlarged past the old 1.5x cap so it reads at a glance


def test_small_still_over_four_seconds_gives_the_rest_to_its_footage_neighbours(tmp_path):
    settings = load_settings(use_dotenv=False)
    clip = tmp_path / "long.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=30",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    vid = lambda i: Candidate(id=f"v{i}", source=SourceKind.wikimedia, media="video", local_path=str(clip))  # noqa: E731
    small = Candidate(id="s", source=SourceKind.wikimedia, media="image", width=500, height=380)
    shots = [_shot(0, 0.0, 5.0, vid(0)), _shot(1, 5.0, 15.0, small), _shot(2, 15.0, 20.0, vid(2))]
    from vidbush.models import MotionSpec
    shots[2].overlay = MotionSpec(kind="lower_third", duration=3.0, payload={"text": "Nome"}, start_at=1.0)
    sl = ShotList(project_id="p", shots=shots, duration=20.0)
    cap_small_stills(sl, settings)
    a, s, b = sl.shots
    assert s.duration <= SMALL_STILL_MAX_S + 1e-6 and "small_still_capped" in s.flags
    assert a.end == s.start and s.end == b.start and a.start == 0.0 and b.end == 20.0  # no gap, same film length
    assert abs((b.start + b.overlay.start_at) - 16.0) < 1e-6  # the lower third stays on its words


def test_an_ai_still_neighbour_is_never_lengthened_past_its_ruling():
    from vidbush.plan.vocab import AI_HOLD_MAX_S
    from vidbush.render.holds import spare
    still = Candidate(id="a", source=SourceKind.ai_image, media="image", width=1920, height=1080)
    settings = load_settings(use_dotenv=False)
    assert spare(_shot(0, 0.0, 3.0, still, ShotType.ai_image), settings) == AI_HOLD_MAX_S - 3.0
    assert spare(_shot(0, 0.0, 4.0, still, ShotType.ai_image), settings) == 0.0
