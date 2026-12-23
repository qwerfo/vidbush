"""Sound library: pick order, catalogue round trip, offline behaviour and loop seams. No network."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from vidbush.audio import elevenlabs_sfx
from vidbush.audio.library import (APPROVED, REFUSED, UNREVIEWED, Sound, ensure, load_catalogue, loop_tile, pick,
                                   review_rank, save_catalogue)


def _sound(root: Path, sid: str, status: str, make_file: bool = True) -> Sound:
    rel = f"beds/road/{sid}.wav"
    if make_file:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"x")
    return Sound(id=sid, file=rel, category="bed", place="road", review_status=status)


def test_review_rank() -> None:
    assert review_rank(APPROVED) == 0
    assert review_rank("kept in the library by Adam, fault heard") == 0
    assert review_rank(UNREVIEWED) == 1
    assert review_rank(REFUSED) == 2


def test_pick_order(tmp_path: Path) -> None:
    sounds = [_sound(tmp_path, "u1", UNREVIEWED), _sound(tmp_path, "r1", REFUSED),
              _sound(tmp_path, "gone", APPROVED, make_file=False), _sound(tmp_path, "a1", APPROVED),
              _sound(tmp_path, "u2", UNREVIEWED)]
    save_catalogue(tmp_path, sounds)
    assert pick(tmp_path, "bed", "road").id == "a1"
    assert pick(tmp_path, "bed", "road", exclude=["a1"]).id == "u1"
    assert pick(tmp_path, "bed", "road", exclude=["a1", "u1"]).id == "u2"
    assert pick(tmp_path, "bed", "road", exclude=["a1", "u1", "u2"]) is None  # refused and missing never offered
    assert pick(tmp_path, "bed", "coast") is None


def test_catalogue_round_trip(tmp_path: Path) -> None:
    s = Sound(id="line_draw-1", file="effects/paper/line_draw_1.wav", category="effect", effect="line_draw",
              family="paper", name="Pencil", seconds=1.2, loudness_lufs=-30.5, review_words="fine")
    save_catalogue(tmp_path, [s])
    assert load_catalogue(tmp_path) == [s]
    assert load_catalogue(tmp_path / "nothing") == []


def test_ensure_offline_returns_none(settings, tmp_path: Path) -> None:
    settings.sound_library = str(tmp_path / "lib")
    assert ensure(settings, "bed", "coast") is None
    assert ensure(settings, "effect", "line_draw") is None
    assert load_catalogue(tmp_path / "lib") == []
    with pytest.raises(ValueError):
        ensure(settings, "bed", "moon")


def test_client_refuses_offline_and_without_key(settings) -> None:
    with pytest.raises(elevenlabs_sfx.SoundGenerationError, match="offline"):
        elevenlabs_sfx.generate("A soft tap", 1.0, settings=settings)
    settings.offline = False
    settings.env = {}
    with pytest.raises(elevenlabs_sfx.SoundGenerationError, match="ELEVENLABS_API_KEY"):
        elevenlabs_sfx.generate("A soft tap", 1.0, settings=settings)


def test_loop_tile_has_no_seam_step() -> None:
    sr = 48000
    t = np.arange(3 * sr) / sr
    x = (0.5 * np.sin(2 * np.pi * 3.3 * t)).astype(np.float32)  # 3.3 Hz: the raw wrap jumps
    assert abs(x[-1] - x[0]) > 0.1
    y = loop_tile(x, copies=2)[:, 0]
    body = len(y) // 2
    typical = float(np.abs(np.diff(y)).max())
    assert abs(y[body] - y[body - 1]) <= typical * 1.5  # join between copies
    assert abs(y[0] - y[-1]) <= typical * 1.5  # wrap from end to start
    assert len(y) == 2 * (len(x) - int(0.2 * sr))


def test_nothing_is_bought_for_a_library_that_cannot_be_written(settings, tmp_path: Path, monkeypatch) -> None:
    from vidbush.audio import mixer
    from vidbush.util import NullLogger
    bought = []
    monkeypatch.setattr(elevenlabs_sfx, "generate", lambda *a: bought.append(a) or (b"mp3", 300.0))
    (tmp_path / "file").write_bytes(b"x")
    settings.sound_library = str(tmp_path / "file" / "lib")  # a folder that cannot be made, like a drive that is gone
    assert ensure(settings, "effect", "line_draw") is None
    assert mixer.usable_bed(settings, "coast", NullLogger()) is None
    assert bought == []


def test_a_bought_sound_that_cannot_be_saved_is_not_bought_again(settings, monkeypatch) -> None:
    from vidbush.audio import library
    bought = []
    monkeypatch.setattr(library, "UNSAVED", set())
    monkeypatch.setattr(elevenlabs_sfx, "generate", lambda *a: bought.append(a) or (b"mp3", 300.0))
    monkeypatch.setattr(library, "decode", lambda audio, channels: np.ones((48000, channels), dtype=np.float32))

    def full(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(library, "store", full)
    assert ensure(settings, "effect", "line_draw") is None
    monkeypatch.setattr(library, "_PAID", {})
    assert ensure(settings, "bed", "coast") is None
    assert len(bought) == 1


def test_a_generated_sound_is_booked(settings, monkeypatch) -> None:
    from types import SimpleNamespace
    from vidbush.audio import library
    monkeypatch.setattr(library, "UNSAVED", set())
    monkeypatch.setattr(library, "_PAID", {})
    monkeypatch.setattr(elevenlabs_sfx, "generate", lambda *a: (b"not audio", 300.0))  # paid, then unusable
    assert ensure(settings, "effect", "line_draw") is None
    booked = []
    from threading import Thread
    other = Thread(target=library.flush_costs, args=(SimpleNamespace(tracker=SimpleNamespace(add=booked.append)),))
    other.start()
    other.join()
    assert booked == []  # another project's mix does not book it
    library.flush_costs(SimpleNamespace(tracker=SimpleNamespace(add=booked.append)))
    assert [round(e.cost_usd, 4) for e in booked] == [0.0546] and not library._PAID


def test_an_unreadable_bed_is_skipped(settings) -> None:
    from vidbush.audio import mixer
    from vidbush.util import NullLogger
    root = Path(settings.sound_library)
    bad = _sound(root, "bad", APPROVED).model_copy(update={"loudness_lufs": -30.0, "seconds": 30.0})
    save_catalogue(root, [bad])
    assert mixer.usable_bed(settings, "road", NullLogger()) is None
