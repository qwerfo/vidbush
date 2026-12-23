"""One shot's finished candidates on disk until its stage is saved, so a stopped stage resumes with the shots it had.

Downloads, searches and model replies have caches of their own; what a resume did again for every shot was reading
the files, finding their scenes and cutting the frames for the judge, about two minutes a shot."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from .. import prompt_set
from ..models import Candidate, Shot
from ..util import stable_hash, write_json
from .local import library_files

FIELDS = {"id", "type", "beat_id", "scene_id", "start", "end", "duration", "intent", "must_show", "must_avoid",
          "queries", "real_thing"}


def path_for(shot: Shot, ctx: Any, queries: Sequence[str] = ()) -> Optional[Path]:
    """Where this request's answer is kept; None outside a pipeline run (an operator's re-source is always new)."""
    if not getattr(ctx, "extra", {}).get("resumable"):
        return None
    asked = [shot.model_dump(mode="json", include=FIELDS), sorted(c.url for c in shot.candidates), list(queries),
             ctx.settings.sources.model_dump(mode="json"), prompt_set.active(),
             ctx.brand.model_dump(mode="json", include={"blocklist", "licence_policy", "language"}),
             library_files(ctx.settings.path(ctx.settings.sources.local_library))[0]]
    return Path(ctx.work) / "sourced" / f"{shot.id}_{stable_hash(json.dumps(asked, sort_keys=True, default=str))}.json"


def load(path: Optional[Path]) -> tuple[list[Candidate], set[str]]:
    """(the kept candidates, the assets planned for the shot), empty when there are none or a file of theirs is gone."""
    if path is None or not path.is_file():
        return [], set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        got, planned = [Candidate(**c) for c in data["candidates"]], set(data["planned"])
    except (OSError, ValueError, TypeError, KeyError):
        return [], set()
    whole = all(Path(p).is_file() for c in got for p in [c.local_path, *c.keyframes])
    return (got, planned) if whole else ([], set())


def save(path: Optional[Path], cands: list[Candidate], planned: Iterable[str] = ()) -> None:
    """Keep an answer; nothing found, or only fillers, is worth another try."""
    if path is not None and any("off_topic" not in c.flags for c in cands):
        write_json(path, {"candidates": [c.model_dump(mode="json") for c in cands], "planned": sorted(planned)})


def clear(ctx: Any) -> None:
    if ctx.extra.get("resumable"):
        shutil.rmtree(Path(ctx.work) / "sourced", ignore_errors=True)
