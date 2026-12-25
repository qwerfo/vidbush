"""Free the disk space of finished films: old render segments and prepared stills that nothing refers to.

Every render leaves work/segments/<render_hash>.mp4 per shot and work/segments/_stills/<key>.png per picture, and
a changed shot leaves its old files behind, so an undo is instant. A file is freed only when it lies in those two
folders under such a name and nothing refers to it. What refers to a segment, by its name (a hash of everything
drawn in it):

- the current shot list and every kept one: stage snapshots, set-aside operator edits, hand made copies;
- work/edits.jsonl, where each edit records the segments the film showed before it, so every edit can be undone;
- the shot lists of the other projects, because a copied project shows the segments of the one it came from.

A prepared still is only a cache: no file names it. It is kept when its key (render/segment.still_key) belongs to
the picture of a shot on a kept shot list.

Only a finished film is touched: done or needs_review, every stage done, final.mp4 on disk, no live lock. Links
and junctions are never followed: some projects share folders with another one. The project that owns a shared folder
is cleaned only when every project linked to it is finished and at rest too.

An edit from before the log named the segments it replaced could show any file, so such a film keeps its segments.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from ..config import Settings, load_brand, load_style_profile
from ..models import Project, ShotList, StageStatus
from . import lock
from .context import apply_profile_override, film_settings
from .paths import read_rebased, stored_root

SEGMENT = re.compile(r"[0-9a-f]{20}\.mp4")
STILL = re.compile(r"[0-9a-f]{20}\.png")
UNNAMED = "an edit from before the log named its segments"
REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT: a symlink or a junction (Path.is_symlink misses junctions)


@dataclass
class Scan:
    """What a clean-up of one project frees and keeps, or why the project is skipped."""

    project: str
    skipped: str = ""
    free: dict[Path, int] = field(default_factory=dict)  # file -> bytes
    kept: dict[str, list[int]] = field(default_factory=dict)  # why -> bytes of each file


def output_dir(settings: Settings) -> Path:
    return settings.path(settings.output_folder)


def project_ids(settings: Settings) -> list[str]:
    root = output_dir(settings)
    return sorted(p.parent.name for p in root.glob("*/project.json")) if root.is_dir() else []


def segment_refs(settings: Settings) -> dict[str, dict[str, set[str]]]:
    """Per project the segment names its files refer to, by kind of file. A file that cannot be read raises:
    without it nothing can be called unused."""
    return {pid: _refs(output_dir(settings) / pid) for pid in project_ids(settings)}


def _shotlists(root: Path) -> list[Path]:
    """The current shot list first, then every kept one (the copy in the project root included)."""
    current = root / "work" / "shotlist.json"
    found = sorted({*(root / "work").glob("*shotlist*.json"), *root.glob("*shotlist*.json")} - {current})
    return ([current] if current.exists() else []) + found


def _refs(root: Path) -> dict[str, set[str]]:
    def names(paths: Iterable[Path]) -> set[str]:
        return {n for p in paths for n in SEGMENT.findall(p.read_text(encoding="utf-8"))}
    current, edits = root / "work" / "shotlist.json", root / "work" / "edits.jsonl"
    lists = _shotlists(root)
    return {"current shot list": names(p for p in lists if p == current),
            "kept shot lists": names(p for p in lists if p != current),
            "undo of an edit": names([edits] if edits.exists() else [])}


def _edits_unnamed(root: Path) -> bool:
    """True when an applied edit does not say which segments the film showed before it."""
    log = root / "work" / "edits.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    edits = [json.loads(line) for line in lines if line.strip()]
    return any(e.get("status") == "applied" and "segments" not in e for e in edits)


def _linked_here(settings: Settings, project_id: str) -> list[str]:
    """The other projects that work in this one's folders through a link."""
    own = (output_dir(settings) / project_id).resolve()
    out = []
    for pid in project_ids(settings):
        work = output_dir(settings) / pid / "work"
        used = [p.resolve() for p in (work.parent, work, work / "segments", work / "segments" / "_stills")]
        if pid != project_id and any(own == p or own in p.parents for p in used):
            out.append(pid)
    return out


def scan(settings: Settings, project_id: str, refs: dict[str, dict[str, set[str]]]) -> Scan:
    """What can be freed in this project now. Reads only; refs (segment_refs) covers the other projects."""
    root = output_dir(settings) / project_id
    out = Scan(project_id)
    try:
        project = read_rebased(root / "project.json", Project, project_id, root, _old_roots(root))
        out.skipped = _not_finished(root, project) or _is_linked(root)
        films = {project_id: project}
        for pid in [] if out.skipped else _linked_here(settings, project_id):
            other = output_dir(settings) / pid
            films[pid] = read_rebased(other / "project.json", Project, pid, other, _old_roots(other))
            busy = _not_finished(other, films[pid])
            out.skipped = out.skipped or (f"{pid} works in its folder: {busy}" if busy else "")
        if out.skipped:
            return out
        why = _refs(root)
        why["another project"] = {n for pid, r in refs.items() if pid != project_id for ns in r.values() for n in ns}
        seg_dir = root / "work" / "segments"
        rest = UNNAMED if any(_edits_unnamed(output_dir(settings) / pid) for pid in films) else ""
        for path, size in _files(seg_dir, SEGMENT):
            _sort(out, path, size, next((k for k, names in why.items() if path.name in names), rest))
        stills = _files(seg_dir / "_stills", STILL)
        wanted = {n for pid, film in films.items()
                  for n in _wanted_stills(settings, film, output_dir(settings) / pid, [p for p, _ in stills])} \
            if stills else set()
        for path, size in stills:
            _sort(out, path, size, "stills of kept shots" if path.name in wanted else "")
    except (OSError, ValueError) as e:  # a shot list that cannot be read may refer to any file
        return Scan(project_id, skipped=f"cannot be read: {type(e).__name__}: {str(e)[:200]}")
    return out


def _sort(out: Scan, path: Path, size: int, why: str) -> None:
    if why:
        out.kept.setdefault(why, []).append(size)
    else:
        out.free[path] = size


def _old_roots(root: Path) -> list[str]:
    old = stored_root(root / "project.json")
    return [old] if old else []


def _not_finished(root: Path, project: Project) -> str:
    """Why this project is not a finished film at rest ("" when it is one)."""
    try:
        lock.check_free(root, project.id)
    except lock.ProjectBusy as e:
        return str(e)
    if project.status not in ("done", "needs_review"):
        return f"status is {project.status}"
    if not (root / "final.mp4").is_file():
        return "no final.mp4"
    pending = [n for n, r in project.stages.items() if r.status not in (StageStatus.done, StageStatus.skipped)]
    if pending:
        return f"stages not done: {', '.join(pending)}"
    return ""


def _is_linked(root: Path) -> str:
    linked = [p for p in (root, root / "work", root / "work" / "segments") if _is_link(p)]
    return f"{linked[0]} is a link to another folder" if linked else ""


def _is_link(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & REPARSE_POINT)


def _files(folder: Path, name: re.Pattern[str]) -> list[tuple[Path, int]]:
    """Plain files of this folder with such a name, and their sizes (nothing behind a link)."""
    if not folder.is_dir() or _is_link(folder):
        return []
    return [(p, p.stat().st_size) for p in sorted(folder.iterdir())
            if name.fullmatch(p.name) and not _is_link(p) and p.is_file()]


def _wanted_stills(settings: Settings, project: Project, root: Path, stills: list[Path]) -> set[str]:
    """Names of the prepared stills that rendering a kept shot list would use.

    The key holds the prepared size, which follows the shot's zoom. Working the zoom out again means a face search
    per picture, so the sizes are read from the stills themselves."""
    from PIL import Image

    from ..render.cache import content_fingerprint, resolve_media
    from ..render.segment import still_key, visible_height
    r = film_settings(settings, root / "work").render
    brand = load_brand(settings, project.brand_id)
    profile = apply_profile_override(load_style_profile(settings, project.style_profile_id or brand.style_profile_id),
                                     root / "work" / "profile_override.json")
    vis_h = visible_height(profile, r.width, r.height)
    sizes = set()
    for p in stills:
        with Image.open(p) as im:
            sizes.add(im.size)
    frames = set()
    for w, h in sizes:  # the visible height at every zoom that rounds up to this size
        low, high = max((w - 1) / r.width, (h - 1) / r.height), min(w / r.width, h / r.height)
        frames |= {(w, h, v) for v in range(math.floor(vis_h * low), math.ceil(vis_h * high) + 2)}
    pictures = {}
    for path in _shotlists(root):
        for shot in read_rebased(path, ShotList, project.id, root, _old_roots(root)).shots:
            c = shot.selected_candidate()
            if c is not None and c.media == "image" and c.local_path:
                pictures[c.local_path, tuple(c.crop or ())] = c.crop
    return {f"{still_key(fp, crop, *frame)}.png" for (path, _), crop in pictures.items()
            for fp in [content_fingerprint(resolve_media(path, settings))] for frame in frames}


def delete(settings: Settings, listed: Scan) -> tuple[dict[Path, int], list[str]]:
    """Delete the listed files under the project lock: (files deleted with their bytes, problems).

    Every project is read again once the lock is held; a file that is needed by now stays."""
    root = output_dir(settings) / listed.project
    gone: dict[Path, int] = {}
    problems: list[str] = []
    try:
        with contextlib.ExitStack() as held:
            for pid in [listed.project, *_linked_here(settings, listed.project)]:
                held.enter_context(lock.project_lock(output_dir(settings) / pid, pid, owner=f"cleanup {listed.project}"))
            now = scan(settings, listed.project, segment_refs(settings))
            if now.skipped:
                return gone, [f"{listed.project}: {now.skipped}"]
            for path in listed.free:
                if path not in now.free:
                    problems.append(f"{path}: kept, it is in use now")
                    continue
                try:
                    path.unlink()
                    gone[path] = now.free[path]
                except OSError as e:
                    problems.append(f"{path}: {e.strerror or e}")
    except (lock.ProjectBusy, OSError, ValueError) as e:
        problems.append(str(e))
    return gone, problems


def describe(s: Scan) -> str:
    """The lines of one project in the list."""
    if s.skipped:
        return f"{s.project}: skipped, {s.skipped}"
    stills = [n for p, n in s.free.items() if STILL.fullmatch(p.name)]
    segments = [n for p, n in s.free.items() if SEGMENT.fullmatch(p.name)]
    lines = [f"{s.project}: {size(s.free.values())} to free",
             f"  free  {len(segments)} segments ({size(segments)}), {len(stills)} prepared stills ({size(stills)})"]
    lines += [f"  keep  {len(ns)} files ({size(ns)}): {why}" for why, ns in s.kept.items()]
    return "\n".join(lines)


def size(sizes: Optional[Iterable[int]]) -> str:
    return f"{sum(sizes or ()) / 1e6:,.1f} MB"
