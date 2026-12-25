"""The picture gate before assembly: the run fails, with timestamps, when the picture breaks a rule.

Four rules, checked on the rendered segments and the shot list, never on a model's opinion:
- no picture: a shot without a usable picture (it renders a slate), or a stretch of black of at least
  BLACK_MIN_S anywhere outside a deliberate fade (the fades through black the transitions ask for);
- a graphic shown under GRAPHIC_MIN_S: a full frame graphic, a panel, an inset or a text overlay whose time
  on screen is shorter (a graphic is shown complete for long enough to read, or not at all);
- an overlay clip that is gone from disk: the segment was rendered without its graphic;
- a face cut by a crop: a face found in the picture (still: the file; clip: five frames of the played part)
  that is not whole inside the visible band (between the letterbox bars) of the window the renderer shows,
  at both ends of a still's move.
It detects; it does not choose replacement pictures. The report goes to work/render_gate.json.

    python -m vidbush.render.gate <project dir> [--stored]    (--stored: the film as it was rendered)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence

from ..models import Shot, ShotList, ShotType, SourceKind
from ..util import ToolError, ffprobe, run

GRAPHIC_MIN_S = 3.0
BLACK_MIN_S = 0.5
BLACK_PIX_TH = 0.08  # a pixel darker than this share of full scale counts as black
FADE_SLACK_S = 0.1
EPS = 1e-3


class GateError(ToolError):
    """The picture gate failed; the message lists every problem with its timestamp."""


@dataclass
class Seg:
    shot: Shot
    t0: float  # film time of the segment's first frame
    path: Path
    fade_in: float
    fade_out: float


def _stamp(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:05.2f}"


# ---------------------------------------------------------------- no picture

def no_picture(shotlist: ShotList, settings: Any) -> list[dict[str, Any]]:
    from .cache import resolve_media
    out = []
    for s in shotlist.shots:
        c = s.selected_candidate()
        p = resolve_media(c.local_path, settings) if c else None
        if c is None or p is None or not p.is_file():
            out.append({"rule": "no_picture", "shot": s.id, "at": round(s.start, 2), "to": round(s.end, 2),
                        "why": "no usable picture: the shot renders a slate"})
    return out


_BLACK = re.compile(r"black_start:([\d.]+) black_end:([\d.]+)")


def black_spans(path: Path) -> list[tuple[float, float]]:
    """Black intervals (seconds into the file) of at least BLACK_MIN_S; ToolError when it cannot be decoded."""
    cmd = ["ffmpeg", "-v", "info", "-nostdin", "-i", str(path), "-vf",
           f"blackdetect=d={BLACK_MIN_S}:pix_th={BLACK_PIX_TH}", "-an", "-f", "null", "-"]
    err = run(cmd, timeout=600).stderr.decode(errors="replace")
    return [(float(a), float(b)) for a, b in _BLACK.findall(err)]


def black_stretches(segs: Sequence[Seg]) -> list[dict[str, Any]]:
    out = []
    for g in segs:
        dur = g.shot.duration
        try:
            if not g.path.is_file():
                raise ToolError("the file is missing")
            spans = black_spans(g.path)
        except ToolError as e:
            out.append({"rule": "no_picture", "shot": g.shot.id, "at": round(g.t0, 2), "to": round(g.t0 + dur, 2),
                        "why": f"segment could not be checked: {str(e)[-200:]}"})
            continue
        for a, b in spans:
            # a deliberate fade through black darkens the head or the tail of a segment, never more
            if b <= g.fade_in + FADE_SLACK_S or a >= dur - g.fade_out - FADE_SLACK_S:
                continue
            out.append({"rule": "no_picture", "shot": g.shot.id, "at": round(g.t0 + a, 2), "to": round(g.t0 + b, 2),
                        "why": f"black for {b - a:.1f} s outside a fade"})
    return out


# ---------------------------------------------------------------- graphics

def _clip_len(path: str, settings: Any) -> Optional[float]:
    from .cache import resolve_media
    p = resolve_media(path, settings) if path else None
    if p is None or not p.is_file():
        return None
    try:
        return float(ffprobe(str(p)).get("format", {}).get("duration") or 0.0) or None
    except Exception:  # noqa: BLE001  unreadable clip: judged by the shot alone
        return None


def graphic_spans(shotlist: ShotList, settings: Any) -> list[tuple[Shot, str, float, float]]:
    """(shot, what, film start, film end) of every graphic on screen."""
    out = []
    for s in shotlist.shots:
        c = s.selected_candidate()
        # a graphic shot that shows a picture instead (its graphic was dropped) is no graphic
        if c.source == SourceKind.motion if c is not None else s.type == ShotType.motion_graphic:
            what = s.layout.kind if s.layout is not None else (s.motion.kind if s.motion is not None else "graphic")
            out.append((s, f"full frame {what}", s.start, s.end))
            continue
        if not s.overlay_path:
            continue
        lead = s.layout_at if s.layout is not None else (s.overlay.start_at if s.overlay is not None else 0.0)
        n = _clip_len(s.overlay_path, settings)
        end = min(s.end, s.start + lead + n) if n else s.end
        what = s.layout.kind if s.layout is not None else (s.overlay.kind if s.overlay is not None else "overlay")
        out.append((s, str(getattr(what, "value", what)), s.start + lead, end))
    return out


def missing_overlays(shotlist: ShotList, settings: Any) -> list[dict[str, Any]]:
    from .cache import resolve_media
    return [{"rule": "overlay_missing", "shot": s.id, "at": round(s.start, 2), "to": round(s.end, 2),
             "why": f"overlay clip not found, its graphic is not in the film: {s.overlay_path}"}
            for s in shotlist.shots if s.overlay_path and not resolve_media(s.overlay_path, settings).is_file()]


def short_graphics(shotlist: ShotList, settings: Any) -> list[dict[str, Any]]:
    out = []
    spans = graphic_spans(shotlist, settings)
    i = 0
    while i < len(spans):
        s, what, a, b = spans[i]
        # a full frame graphic that runs on into the next shot is one graphic on screen
        # and so is a panel that goes on over the cuts of its run
        run = s.layout.run if s.layout is not None else ""
        while (i + 1 < len(spans) and spans[i + 1][1] == what and abs(spans[i + 1][2] - b) < EPS
               and (what.startswith("full frame") or run and spans[i + 1][0].layout.run == run)):
            i += 1
            b = spans[i][3]
        if b - a < GRAPHIC_MIN_S - EPS:
            out.append({"rule": "graphic_too_short", "shot": s.id, "at": round(a, 2), "to": round(b, 2),
                        "why": f"{what} on screen {b - a:.1f} s, under {GRAPHIC_MIN_S:.0f} s"})
        i += 1
    return out


# ---------------------------------------------------------------- faces

def _inside(face: Sequence[float], win: Sequence[float], band: float) -> bool:
    x, y, w, h = win
    m = h * (1 - band) / 2
    e = 2e-3
    return (x - e <= face[0] and face[2] <= x + w + e and y + m - e <= face[1] and face[3] <= y + h - m + e)


def _kb_window(kb: dict[str, float], zk: str, xk: str, yk: str) -> tuple[float, float, float, float]:
    side = 1.0 / max(1.0, kb[zk])
    return kb[xk] - side / 2, kb[yk] - side / 2, side, side


def still_face_cuts(shot: Shot, profile: Any, settings: Any) -> list[str]:
    """Why a still's crop cuts a face (empty when every face stays whole)."""
    from ..mg.layouts.placement import faces_in_crop, faces_of
    from .cache import kenburns_for, resolve_media
    from .segment import small_still, visible_height
    from .stillmotion import cover_box, is_narrow
    c = shot.selected_candidate()
    r = settings.render
    p = resolve_media(c.local_path, settings)
    from PIL import Image
    with Image.open(p) as im:
        iw, ih = im.size
    crop = c.crop if c.crop and len(c.crop) == 4 and c.crop[2] > 0.01 and c.crop[3] > 0.01 else None
    cw, ch = (iw * crop[2], ih * crop[3]) if crop else (iw, ih)
    band = visible_height(profile, r.width, r.height) / r.height
    faces = faces_in_crop(faces_of(str(p)), crop)
    if not faces or small_still(iw, ih, r.width, r.height):
        return []  # a small still is shown whole in its frame
    win = cover_box(str(p), crop, int(cw), int(ch), r.width / r.height, band)
    if win is None:
        return []  # shown whole on its fill
    inner = faces_in_crop(faces, win)  # faces in the cover crop's space; a face outside the window is cut
    out = [f"face at {f[0]:.2f},{f[1]:.2f} outside the cover crop" for f in faces
           if not _inside(f, win, band)]
    kb = kenburns_for(shot, profile)
    for zk, xk, yk, end in (("zoom0", "x0", "y0", "start"), ("zoom1", "x1", "y1", "end")):
        w = _kb_window(kb, zk, xk, yk)
        out += [f"face cut at the {end} of the move" for f in inner if not _inside(f, w, band)]
    return out


def clip_face_cuts(shot: Shot, profile: Any, settings: Any) -> list[str]:
    from .cache import resolve_media
    from .segment import FACE_SAMPLES, PORTRAIT_ASPECT, _clip_faces, footage_plan, probe_cached, video_window, visible_height
    from . import ffmpeg_cmds as fc
    c = shot.selected_candidate()
    r = settings.render
    p = resolve_media(c.local_path, settings)
    plan = footage_plan(c, p, shot.duration, r.fps)
    if plan.aspect < PORTRAIT_ASPECT:
        return []  # shown whole on its fill
    band = visible_height(profile, r.width, r.height) / r.height
    win = video_window(c, p, plan, r.width / r.height, band)
    if win is None:
        return []
    vs = next((s for s in probe_cached(p).get("streams", []) if s.get("codec_type") == "video"), {})
    sar = vs.get("sample_aspect_ratio", "1:1")
    ana = "scale=trunc(iw*sar/2)*2:ih,setsar=1" if sar not in ("1:1", "0:1", "N/A", "") else ""
    times = tuple(round(plan.start + plan.read * k, 3) for k in FACE_SAMPLES)
    faces = _clip_faces(str(p), p.stat().st_mtime_ns, times, fc.chain(ana, fc.crop_fraction(c.crop)))
    return [f"face at {f[0]:.2f},{f[1]:.2f} cut by the crop" for f in faces if not _inside(f, win, band)]


def face_cuts(shotlist: ShotList, profile: Any, settings: Any) -> list[dict[str, Any]]:
    from .cache import resolve_media
    out = []
    for s in shotlist.shots:
        c = s.selected_candidate()
        if c is None or c.source == SourceKind.motion:
            continue
        if not resolve_media(c.local_path, settings).is_file():
            continue
        try:
            why = still_face_cuts(s, profile, settings) if c.media == "image" else clip_face_cuts(s, profile, settings)
        except Exception:  # noqa: BLE001  unreadable picture: no_picture or the render reports it
            why = []
        if why:
            out.append({"rule": "face_cut", "shot": s.id, "at": round(s.start, 2), "to": round(s.end, 2),
                        "why": "; ".join(sorted(set(why)))})
    return out


# ---------------------------------------------------------------- the gate

def check(shotlist: ShotList, profile: Any, settings: Any, segs: Sequence[Seg]) -> dict[str, Any]:
    problems = (no_picture(shotlist, settings) + black_stretches(segs) + short_graphics(shotlist, settings)
                + missing_overlays(shotlist, settings) + face_cuts(shotlist, profile, settings))
    problems.sort(key=lambda p: p["at"])
    counts: dict[str, int] = {}
    for p in problems:
        counts[p["rule"]] = counts.get(p["rule"], 0) + 1
    return {"ok": not problems, "counts": counts, "problems": problems}


def message(report: dict[str, Any]) -> str:
    lines = [f"{_stamp(p['at'])}-{_stamp(p['to'])} {p['rule']} {p['shot']}: {p['why']}" for p in report["problems"]]
    return "picture gate failed:\n" + "\n".join(lines)


def segs_from_jobs(jobs: Sequence[Any], profile: Any, fps: int) -> list[Seg]:
    from .segment import _fade_lengths
    out = []
    for j in jobs:
        fi, fo = _fade_lengths(j.shot, profile, j.fade_out)
        out.append(Seg(j.shot, j.frames[0] / fps, Path(j.path), fi, fo))
    return out


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    import json

    from ..config import load_settings
    from ..models import StyleProfile
    from ..util import write_json
    from .assemble import load_lines, plan_segments
    from .segment import _fade_lengths
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--stored", action="store_true", help="check the segments the film was rendered from")
    ap.add_argument("--shotlist", default="")
    ap.add_argument("--segments", default="", help="folder of segments rendered by this code")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    root = Path(a.project)
    settings = load_settings(use_dotenv=False)
    sl = ShotList.model_validate_json(Path(a.shotlist or root / "work" / "shotlist.json").read_text(encoding="utf-8"))
    profile = StyleProfile.model_validate(json.loads((root / "work" / "profile_snapshot.json")
                                                     .read_text(encoding="utf-8"))["profile"])
    fps = settings.render.fps
    if a.stored:
        segs = []
        for i, s in enumerate(sl.shots):
            nxt = sl.shots[i + 1] if i + 1 < len(sl.shots) else None
            fi, fo = _fade_lengths(s, profile, nxt is not None and nxt.transition_in == "fade")
            segs.append(Seg(s, s.start, Path(s.render_segment_path or ""), fi, fo))
    else:
        seg_dir = Path(a.segments) if a.segments else root / "work" / "segments"
        jobs = plan_segments(sl, profile, load_lines(root / "work" / "captions.json"), settings, seg_dir,
                             _Quiet())
        segs = segs_from_jobs(jobs, profile, fps)
    report = check(sl, profile, settings, segs)
    if a.out:
        write_json(Path(a.out), report)
    print(json.dumps(report["counts"]), "ok" if report["ok"] else "FAILED")
    if not report["ok"]:
        print(message(report))
    return 0 if report["ok"] else 1


class _Quiet:
    def __getattr__(self, name: str) -> Any:
        return lambda *a, **k: None


if __name__ == "__main__":
    raise SystemExit(main())
