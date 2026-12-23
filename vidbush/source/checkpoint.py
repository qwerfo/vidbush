"""One shot's finished candidates on disk until its stage is saved, so a stopped stage resumes with the shots it had.

Downloads, searches and model replies have caches of their own; what a resume did again for every shot was reading
the files, finding their scenes and cutting the frames for the judge, about two minutes a shot."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Optional, Sequence

from .. import prompt_set
from ..models import Candidate, Shot
from ..util import stable_hash, write_json

FIELDS = {"id", "type", "beat_id", "scene_id", "start", "end", "duration", "intent", "must_show", "must_avoid",
          "queries", "real_thing"}


def path_for(shot: Shot, ctx: Any, queries: Sequence[str] = ()) -> Optional[Path]:
    """Where this request's answer is kept; None outside a pipeline run (an operator's re-source is always new)."""
    if not getattr(ctx, "extra", {}).get("resumable"):
        return None
    asked = [shot.model_dump(mode="json", include=FIELDS), sorted(c.url for c in shot.candidates), list(queries),
             ctx.settings.sources.model_dump(mode="json"), prompt_set.active()]
    return Path(ctx.work) / "sourced" / f"{shot.id}_{stable_hash(json.dumps(asked, sort_keys=True, default=str))}.json"


def load(path: Optional[Path]) -> list[Candidate]:
    """The kept candidates, [] when there are none or a file of theirs is gone."""
    if path is None or not path.is_file():
        return []
    try:
        got = [Candidate(**c) for c in json.loads(path.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []
    return got if all(Path(p).is_file() for c in got for p in [c.local_path, *c.keyframes]) else []


def save(path: Optional[Path], cands: list[Candidate]) -> None:
    """Keep an answer; nothing found, or only fillers, is worth another try."""
    if path is not None and any("off_topic" not in c.flags for c in cands):
        write_json(path, [c.model_dump(mode="json") for c in cands])


def clear(ctx: Any) -> None:
    shutil.rmtree(Path(ctx.work) / "sourced", ignore_errors=True)
