"""Re-render chosen shots of a stored project into a scratch folder and save before and after frames.

The stored project is never written: segments go to <out>/segments, frames to <out>/<project>_<shot>_<tag>.jpg.
The before frame comes from the stored segment (Shot.render_segment_path) when it exists, else from final.mp4.

    python scripts/render_proof.py <project dir> <out dir> shot_012 shot_040 [--at 0.5] [--tag after]
    python scripts/render_proof.py <project dir> <out dir> --time 123.4      (the shot under that film time)

--at is the share of the shot (0..1) or, above 1, seconds into it. --shotlist reads another shot list file
(a restaged copy). --before only grabs the stored frames.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vidbush.config import load_settings  # noqa: E402
from vidbush.models import ShotList, StyleProfile  # noqa: E402
from vidbush.render.assemble import load_lines  # noqa: E402
from vidbush.render.cache import frame_range  # noqa: E402
from vidbush.render.segment import render_segment  # noqa: E402
from vidbush.util import NullLogger  # noqa: E402


def grab(video: Path, t: float, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
                    "-q:v", "3", str(out)], check=True)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("out")
    ap.add_argument("shots", nargs="*")
    ap.add_argument("--time", type=float, action="append", default=[])
    ap.add_argument("--at", type=float, default=0.5)
    ap.add_argument("--tag", default="after")
    ap.add_argument("--shotlist", default="")
    ap.add_argument("--before", action="store_true")
    a = ap.parse_args(argv)
    root, out = Path(a.project), Path(a.out)
    settings = load_settings(Path(__file__).resolve().parents[1], use_dotenv=False)
    fps = settings.render.fps
    sl = ShotList.model_validate_json(Path(a.shotlist or root / "work" / "shotlist.json").read_text(encoding="utf-8"))
    snap = json.loads((root / "work" / "profile_snapshot.json").read_text(encoding="utf-8"))
    profile = StyleProfile.model_validate(snap["profile"])
    lines = load_lines(root / "work" / "captions.json")
    want = set(a.shots) | {s.id for s in sl.shots for t in a.time if s.start <= t < s.end}
    for i, shot in enumerate(sl.shots):
        if shot.id not in want:
            continue
        fr = frame_range(shot, fps)
        rel = a.at * shot.duration if a.at <= 1 else a.at
        name = f"{root.name}_{shot.id}"
        stored = Path(shot.render_segment_path or "")
        if stored.is_file():
            grab(stored, rel, out / f"{name}_before.jpg")
        elif (root / "final.mp4").is_file():
            grab(root / "final.mp4", shot.start + rel, out / f"{name}_before.jpg")
        if a.before:
            continue
        nxt = sl.shots[i + 1] if i + 1 < len(sl.shots) else None
        seg = render_segment(shot, profile, lines, settings, out / "segments", fr,
                             nxt is not None and nxt.transition_in == "fade", NullLogger())
        grab(seg, rel, out / f"{name}_{a.tag}.jpg")
        print(shot.id, seg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
