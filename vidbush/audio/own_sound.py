"""The real sound of archive footage, kept only when it is clean: no speech, no music, nothing doubtful.

Everything is measured on this computer from the clip's own samples, and every doubt drops the sound: a wrong yes
puts a stranger's voice or a tune under the narration, a wrong no costs nothing. The limits were set on the sound
library's beds, the bundled music and spoken test clips, alone and mixed under wind: speech or music down to about
6 dB under the sound around it is caught, and what is quieter than that is lost under the narration.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from ..judge.judge import ARCHIVAL_SOURCES, source_value
from ..render.cache import resolve_media
from ..render.segment import footage_plan, probe_cached
from ..shots.ideas import extract_years
from ..util import ToolError, run
from . import sound_plan as sp
from .library import Sound
from .loudness import SR, measure, rms_db, write_audio
from .picture_plan import PictureSound
from .picture_sound import View

MIN_OWN_S = 3.0  # a shorter shot has no room for the eases
SOUND_FILM = 1927  # older film was shot silent: any sound on it was added later
CHECK_SR = 16000
SPEECH_MAX = 0.25  # highest speech probability in any 32 ms; real speech reads 0.9 and more
TONE_MAX = 0.05  # share of moments with a held tone (a note, a vowel, a hum)
SPREAD_DB = (1.5, 12.0)  # under: the recording's own hiss; over: blows, words, handling
FLOOR_DB = -55.0


def _read(path: Path, start: float, length: float) -> np.ndarray:
    """The clip's own sound under a shot, 48 kHz stereo; empty when the file has none (a clip read as a section of a
    long film is stored without its sound)."""
    if not any(st.get("codec_type") == "audio" for st in probe_cached(path).get("streams", [])):
        return np.zeros((0, 2), dtype=np.float32)
    cp = run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(path), "-map", "0:a:0",
              "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], timeout=120)
    return np.frombuffer(cp.stdout, dtype=np.float32).reshape(-1, 2).copy()


def speech_probability(x: np.ndarray) -> float:
    """The highest speech probability in a 16 kHz mono signal, by the voice detector inside faster-whisper (its
    weights ship with the package). 1.0, that is speech, when it is not installed: without it nobody can tell."""
    try:
        from faster_whisper.vad import get_vad_model
        x = x / (np.abs(x).max() + 1e-9) * 0.7
        return float(np.max(get_vad_model()(x[: len(x) // 512 * 512].astype(np.float32))))
    except Exception:  # noqa: BLE001  not installed or not runnable: unsure, so the sound is dropped
        return 1.0


def tone_share(x: np.ndarray) -> float:
    """Share of moments with a tone held for about 0.1 s between 100 Hz and 4 kHz: a peak 10 dB over the spectrum
    around it in three frames running. Music is nearly all tone; wind, water and a distant crowd have none."""
    n, hop = 1024, 512
    k = (len(x) - n) // hop
    if k < 3:
        return 1.0
    frames = np.stack([x[i * hop: i * hop + n] for i in range(k)]) * np.hanning(n)
    db = 20 * np.log10(np.abs(np.fft.rfft(frames, axis=1))[:, 6:256] + 1e-9)
    wide = np.pad(db, ((0, 0), (10, 10)), mode="edge")
    around = np.median(np.lib.stride_tricks.sliding_window_view(wide, 21, axis=1), axis=2)
    side = np.pad(db, ((0, 0), (1, 1)), mode="edge")
    peak = (db - around > 10.0) & (db >= side[:, :-2]) & (db >= side[:, 2:])
    p = np.pad(peak, ((0, 0), (1, 1)))
    near = p[:, 1:-1] | p[:, :-2] | p[:, 2:]
    return float((peak[2:] & near[1:-1] & near[:-2]).any(axis=1).mean())


def why_not_clean(x: np.ndarray) -> str:
    """Why this sound (48 kHz stereo) may not be kept, or "" when every measure is sure."""
    mono = x.mean(axis=1)
    if len(mono) < MIN_OWN_S * SR * 0.95:
        return "the stored clip has no sound" if not len(mono) else "the clip's sound is too short"
    if rms_db(mono) < FLOOR_DB:
        return "nothing recorded"
    if float((np.abs(x) > 0.985).mean()) > 1e-4:
        return "the recording is overloaded"
    k = len(mono) // 2400
    levels = 10 * np.log10(np.mean(mono[: k * 2400].reshape(k, 2400).astype(np.float64) ** 2, axis=1) + 1e-12)
    spread = float(np.percentile(levels, 95) - np.percentile(levels, 10))
    if not SPREAD_DB[0] <= spread <= SPREAD_DB[1]:
        return f"{'only hiss' if spread < SPREAD_DB[0] else 'not steady'} ({spread:.1f} dB from quiet to loud)"
    low = _to_check_rate(mono)
    tone = tone_share(low)
    if tone > TONE_MAX:
        return f"tones in {100 * tone:.0f} percent of it: music, a voice or a hum"
    speech = speech_probability(low)
    return f"may hold speech (probability {speech:.2f})" if speech > SPEECH_MAX else ""


def _to_check_rate(mono: np.ndarray) -> np.ndarray:
    spec = np.fft.rfft(mono)
    n = len(mono) // (SR // CHECK_SR)
    return np.fft.irfft(spec[: n // 2 + 1], n) / (SR // CHECK_SR)


def plan_own(vs: list[View], settings: Any, folder: Path, quiets: list[sp.QuietSpan]
             ) -> tuple[list[PictureSound], list[dict[str, Any]]]:
    """Archive clips that keep their own sound, each written to folder/own_<shot>.wav, and the ones that lose it."""
    kept, dropped = [], []
    for v in vs:
        s, c = v.shot, v.shot.selected_candidate()
        if v.why_not or c is None or c.media != "video" or source_value(c) not in ARCHIVAL_SOURCES:
            continue
        x = np.zeros((0, 2), dtype=np.float32)
        made = [y for y in extract_years(f"{v.record} . {c.date}") if y >= 1400]
        why = (f"a moment of loss ('{v.loss}')" if v.loss else
               "its moment is quiet" if any(q.start < s.end and q.end > s.start for q in quiets) else
               f"silent film of {min(made)}: any sound was added later" if made and min(made) < SOUND_FILM else
               "on screen too short" if s.end - s.start < MIN_OWN_S else "")
        if not why:
            try:
                path = resolve_media(c.local_path, settings)
                if not path.is_file():
                    raise FileNotFoundError("the file is not there")
                plan = footage_plan(c, path, float(s.end - s.start), settings.render.fps)
                x = _read(path, plan.start, float(s.end - s.start))
                why = "the clip is slowed or held, its sound would not fit" if plan.slow > 1.0001 or plan.hold > 0.05 \
                    else why_not_clean(x)
            except (OSError, ToolError, ValueError) as e:
                why = f"the clip could not be read: {str(e)[:120]}"
        if why:
            dropped.append({"t": round(float(s.start), 3), "shot_id": s.id, "sound_id": f"own/{c.id}",
                            "depicts": "the clip's own sound", "why": why})
            continue
        wav = write_audio(Path(folder) / f"own_{s.id}.wav", x)
        kept.append(PictureSound("own", float(s.start), float(s.end), Sound(
            id=f"own/{c.id}", file=str(wav), category="own", name="The clip's own sound", depicts=c.title or v.direct,
            seconds=len(x) / SR, loudness_lufs=float(measure(wav)["lufs"]), source=source_value(c),
            review_status="the clip's own, unheard"), [s.id], "clean: no speech, no music, a steady level"))
    return kept, dropped
