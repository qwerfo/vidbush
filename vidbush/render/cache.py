"""Segment cache key (see the cache rule in docs/ARCHITECTURE.md).

segment_hash(shot, profile, caption_lines_in_window, settings) hashes every
input that changes a segment's pixels, so editing one shot changes only that
shot's hash. The segment lives at work/segments/<hash>.mp4 and is reused
when that file exists. Bump RENDER_VERSION when rendering code changes output.

Media files are keyed by content_fingerprint (size plus a hash of the first
and last MiB, no name and no mtime), so restored, copied or re-downloaded
files with the same bytes keep their segments, and a file rewritten in place
gets a new key.
"""
from __future__ import annotations

import hashlib
import random
import threading
from pathlib import Path
from typing import Any, Iterable, Optional

from ..config import Settings
from ..models import Shot, SourceKind, StyleProfile
from ..util import stable_hash

RENDER_VERSION = "seg-15"  # seg-15: frame count checked, clip length from the video stream, key free of film position; seg-14: false faces no longer narrow stills and clips; seg-13: clip faces searched on the gate's five frames; seg-12: render/fix crops (faces whole between the bars, video too) and framed small stills, merged with prod seg-10
KB_KEYS = ("zoom0", "zoom1", "x0", "y0", "x1", "y1")
FP_BLOCK = 1 << 20  # bytes hashed at each end of a file
_FP_MEMO: dict[tuple[str, int, int], str] = {}
_FP_LOCK = threading.Lock()


def content_fingerprint(path: str | Path) -> str:
    """Content key of a file: size plus sha256 of its first and last FP_BLOCK bytes ("missing" if absent).

    Memoized in process by (path, size, mtime_ns), so repeated calls cost one stat.
    """
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return "missing"
    if not p.is_file():
        return "missing"
    memo_key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    with _FP_LOCK:
        hit = _FP_MEMO.get(memo_key)
    if hit is not None:
        return hit
    h = hashlib.sha256(str(st.st_size).encode())
    with open(p, "rb") as f:
        h.update(f.read(FP_BLOCK))
        if st.st_size > 2 * FP_BLOCK:
            f.seek(st.st_size - FP_BLOCK)
            h.update(f.read(FP_BLOCK))
        elif st.st_size > FP_BLOCK:
            h.update(f.read())
    fp = f"{st.st_size}:{h.hexdigest()[:24]}"
    with _FP_LOCK:
        _FP_MEMO[memo_key] = fp
    return fp


def resolve_media(path: str, settings: Settings) -> Path:
    """Absolute path for a media reference (relative paths are against the repo root)."""
    return settings.path(path) if path else Path("")


def frame_range(shot: Shot, fps: int) -> tuple[int, int]:
    """Frames [start, end) from cumulative rounding of the shot's start and end times."""
    return int(round(shot.start * fps)), int(round(shot.end * fps))


def caption_dict(line: Any) -> dict[str, Any]:
    """{text, start, end} from a CaptionLine object or a plain dict."""
    if isinstance(line, dict):
        return {"text": str(line.get("text", "")), "start": float(line.get("start", 0.0)),
                "end": float(line.get("end", 0.0))}
    return {"text": str(line.text), "start": float(line.start), "end": float(line.end)}


def lines_in_window(lines: Iterable[Any], t0: float, t1: float) -> list[Any]:
    """Lines overlapping [t0, t1] (same rule as captions.write_ass_window)."""
    out = []
    for ln in lines:
        d = caption_dict(ln)
        if d["end"] <= t0 + 1e-3 or d["start"] >= t1 - 1e-3:
            continue
        out.append(ln)
    return out


def _fallback_kenburns(shot: Shot, intensity: float) -> dict[str, float]:
    """Deterministic bounded pan and zoom used when visuals.kenburns is unavailable."""
    rng = random.Random(stable_hash("kenburns", shot.id))
    hi = 1.0 + max(0.0, min(0.5, intensity)) * rng.uniform(0.6, 1.0)
    z0, z1 = (1.0, hi) if rng.random() < 0.6 else (hi, 1.0)
    p: dict[str, float] = {"zoom0": z0, "zoom1": z1}
    for c, z in (("x0", z0), ("y0", z0), ("x1", z1), ("y1", z1)):
        bound = 0.5 - 0.5 / z
        p[c] = 0.5 + rng.uniform(-0.85, 0.85) * bound
    for k, v in (shot.kenburns or {}).items():
        if k in KB_KEYS and v is not None:
            p[k] = float(v)
    p["zoom0"], p["zoom1"] = max(1.0, p["zoom0"]), max(1.0, p["zoom1"])
    for c, zk in (("x0", "zoom0"), ("y0", "zoom0"), ("x1", "zoom1"), ("y1", "zoom1")):
        bound = 0.5 - 0.5 / p[zk]
        p[c] = min(0.5 + bound, max(0.5 - bound, p[c]))
    return {k: round(p[k], 5) for k in KB_KEYS}


def still_motion(shot: Shot, profile: StyleProfile, W: int = 1920, H: int = 1080) -> tuple[Optional[dict], str]:
    """(Ken Burns params, reason) of a still's destination move (render/stillmotion.py), or (None, why)."""
    from . import stillmotion as sm
    from .segment import small_still, visible_height
    c = shot.selected_candidate()
    if c is None or c.media != "image" or shot.kenburns:
        return None, "explicit move" if shot.kenburns else "not a still"
    iw, ih = c.width, c.height
    vis = visible_height(profile, W, H)
    band = vis / H  # faces stay whole between the letterbox bars, not only in the full frame
    if not iw or not ih:
        return sm.plan(shot, c, W, H, profile.motion.ken_burns_intensity, band=band)
    crop = c.crop if c.crop and len(c.crop) == 4 else None
    cw, ch = (iw * crop[2], ih * crop[3]) if crop else (iw, ih)
    # the same rule as segment._prepare_still: a still that can cover the frame, faces whole, fills it
    covers = not small_still(int(iw), int(ih), W, H) and sm.cover_box(c.local_path, crop, int(cw), int(ch), W / H,
                                                                       band) is not None
    # a small still is framed whatever its shape (segment._prepare_still), a narrow one when it cannot cover
    framed = not covers and (small_still(int(iw), int(ih), W, H) or sm.is_narrow(int(cw), int(ch), W, vis))
    if not covers and not framed:
        return {"zoom0": 1.0, "zoom1": 1.06, "x0": 0.5, "y0": 0.5, "x1": 0.5, "y1": 0.5},             "whole picture on a soft fill: slow push on the frame"
    return sm.plan(shot, c, W, H, profile.motion.ken_burns_intensity, framed=framed, band=band)


def kenburns_for(shot: Shot, profile: StyleProfile) -> dict[str, float]:
    """Ken Burns parameters for a still shot: a destination move from the picture (stillmotion), else
    visuals.kenburns, else the local fallback."""
    intensity = profile.motion.ken_burns_intensity
    try:
        kb, _why = still_motion(shot, profile)
    except Exception:  # noqa: BLE001  analysis failure keeps the default move
        kb = None
    if kb is not None:
        kb = {k: float(kb[k]) for k in KB_KEYS}
        kb["zoom0"], kb["zoom1"] = max(1.0, kb["zoom0"]), max(1.0, kb["zoom1"])
        for c, zk in (("x0", "zoom0"), ("y0", "zoom0"), ("x1", "zoom1"), ("y1", "zoom1")):
            bound = 0.5 - 0.5 / kb[zk]  # the crop never leaves the picture
            kb[c] = min(0.5 + bound, max(0.5 - bound, kb[c]))
        return {k: round(v, 5) for k, v in kb.items()}
    try:
        from ..visuals.kenburns import kenburns_params
    except ImportError:
        return _fallback_kenburns(shot, intensity)
    return {k: float(v) for k, v in kenburns_params(shot, intensity).items() if k in KB_KEYS}


def is_still(shot: Shot) -> bool:
    c = shot.selected_candidate()
    return c is not None and c.media == "image"


def _candidate_part(shot: Shot, settings: Settings) -> Optional[dict[str, Any]]:
    c = shot.selected_candidate()
    if c is None:
        return None
    src = c.source.value if isinstance(c.source, SourceKind) else str(c.source)
    return {"source": src, "media": c.media, "fp": content_fingerprint(resolve_media(c.local_path, settings)),
            "in": round(c.in_point, 3), "out": round(c.out_point, 3), "crop": c.crop}


def segment_hash(shot: Shot, profile: StyleProfile, caption_lines_in_window: list[Any], settings: Settings,
                 frames: Optional[tuple[int, int]] = None, fade_out: bool = False) -> str:
    """Stable render hash of everything that affects this shot's segment pixels."""
    r = settings.render
    frames = frames or frame_range(shot, r.fps)
    t0 = frames[0] / r.fps
    overlay = None
    if shot.overlay_path:
        overlay = {"spec": shot.overlay.model_dump(mode="json") if shot.overlay else None,
                   "layout": shot.layout.model_dump(mode="json") if shot.layout else None, "at": shot.layout_at,
                   "fp": content_fingerprint(resolve_media(shot.overlay_path, settings))}
    lut = profile.colour.lut_path
    parts = {
        "v": RENDER_VERSION,
        "candidate": _candidate_part(shot, settings),
        "type": shot.type.value,
        "duration": round(shot.duration, 3),
        "frames": frames[1] - frames[0],  # not the range: a segment moved along the film keeps its pixels
        "overlay": overlay,
        "kenburns": kenburns_for(shot, profile) if is_still(shot) else None,
        "captions": [{"text": d["text"], "start": round(d["start"] - t0, 3), "end": round(d["end"] - t0, 3)}
                     for d in map(caption_dict, caption_lines_in_window)] if profile.captions.enabled else [],
        "caption_style": profile.captions.model_dump(mode="json"),
        "letterbox": profile.letterbox.model_dump(mode="json"),
        "colour": {"lut": lut, "fp": content_fingerprint(resolve_media(lut, settings)) if lut else None,
                   "grade": shot.grade},
        "transition": {"in": shot.transition_in, "out": fade_out, "index0": shot.index == 0,
                       "d": profile.transitions.crossfade_duration},
        "render": {"w": r.width, "h": r.height, "fps": r.fps, "crf": r.crf, "preset": r.preset},
    }
    return stable_hash(parts)


def segment_file(out_dir: Path, render_hash: str) -> Path:
    return Path(out_dir) / f"{render_hash}.mp4"
