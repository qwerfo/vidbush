"""StageContext: everything a stage needs, built once per project run."""
from __future__ import annotations

import random
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, TypeVar

from pydantic import BaseModel

from ..config import Settings, load_brand, load_style_profile
from ..models import Brand, Project, StyleProfile
from ..providers.base import CostTracker
from ..providers.seats import Seats
from ..util import JsonLogger, read_json, write_json
from .paths import read_rebased, stored_root

T = TypeVar("T", bound=BaseModel)

SETTINGS_OVERRIDE = "settings_override.json"  # work/: this film's own settings, written once when it is created
FILM_SECTIONS = ("sources", "judge", "render", "cost")  # the sections of config/vidbush.yaml a film may set

# file names inside output/<id>/work, one per stage output
WORK_FILES = {
    "research": "research.json",
    "outline": "outline.json",
    "script": "script.json",
    "narration": "narration.json",
    "plan": "director_plan.json",
    "shotlist": "shotlist.json",  # working copy, also copied to output root
    "captions": "captions.json",
    "mix": "mix.json",
}

# Stages that write the shot list, in order. Each writes its own snapshot work/<stage>.shotlist.json beside
# the working copy and never another stage's; a stage reads the snapshot of the stage before it, so a rerun
# (resume, --force) starts from that stage's output, not from what later stages made of it.
SHOTLIST_STAGES = ("shotlist", "sourcing", "judge", "visuals", "motion", "assembly")
# {"last": stage, "sha": sha of the working copy it wrote, "edited": that copy holds an edit the older snapshots
# lack, "stages": {...}}
SNAPSHOT_INDEX = "snapshots.json"


def snapshot_path(work: Path, stage: str) -> Path:
    """work/<stage>.shotlist.json."""
    return Path(work) / f"{stage}.shotlist.json"


def input_stage(stage: str) -> Optional[str]:
    """The shot list stage whose snapshot `stage` reads (None for the first, or a stage outside the chain)."""
    if stage not in SHOTLIST_STAGES or stage == SHOTLIST_STAGES[0]:
        return None
    return SHOTLIST_STAGES[SHOTLIST_STAGES.index(stage) - 1]


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


@dataclass
class StageContext:
    settings: Settings
    project: Project
    brand: Brand
    profile: StyleProfile
    seats: Seats
    log: JsonLogger
    tracker: CostTracker
    stage: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    old_roots: list[str] = field(default_factory=list)  # earlier project roots, for rebasing moved paths

    # ------------------------------------------------------------ paths

    @property
    def root(self) -> Path:
        return Path(self.project.paths.root)

    @property
    def work(self) -> Path:
        return Path(self.project.paths.work)

    def work_path(self, key: str) -> Path:
        return self.work / WORK_FILES.get(key, key)

    def out_path(self, name: str) -> Path:
        return self.root / name

    # ------------------------------------------------------------ io

    def load(self, key: str, model: type[T]) -> T:
        """Read a work file; absolute paths from an earlier project root are rebased onto this one.

        The shot list inside the shot list chain comes from the snapshot of the stage before this one
        (shotlist_source), so a rerun never starts from a later stage's output."""
        path = self.shotlist_source() if key == "shotlist" else self.work_path(key)
        return read_rebased(path, model, self.project.id, self.root, self.old_roots)

    def shotlist_source(self) -> Path:
        """Which shot list file this stage reads.

        - The input stage's snapshot, when it exists.
        - The working copy when it holds an edit made after a stage wrote it (an edit op or an operator; still
          true once a later stage saved that edit) and this stage was not explicitly forced: the edit wins over the older
          snapshot.
        - The working copy for projects made before snapshots existed, and for stages outside the chain."""
        work_copy = self.work_path("shotlist")
        prev = input_stage(self.stage)
        if prev is None:
            return work_copy
        snap = snapshot_path(self.work, prev)
        if not snap.exists():
            return work_copy
        if self.edited_outside_stages():
            if self.stage not in self.extra.get("forced", ()) or self.extra.get("edit_render"):
                return work_copy  # an editor's render forces stages because of this very edit: it is the input
            self._keep_edit(work_copy, snap)
        return snap

    def _keep_edit(self, work_copy: Path, snap: Path) -> None:
        """A forced stage starts from its input snapshot; keep the edited working copy beside it first."""
        import json
        import shutil
        import time
        if self.extra.get("edit_kept"):
            return
        keep = self.work / f"operator_edit_{int(time.time())}.shotlist.json"
        shutil.copy2(work_copy, keep)
        self.extra["edit_kept"] = str(keep)
        # the edit is set aside from now on: a resume after a stop inside this stage reads the snapshot too, and an
        # operator who puts the kept file back makes a new edit
        tmp = work_copy.with_suffix(".json.tmp")
        shutil.copy2(snap, tmp)
        tmp.replace(work_copy)
        idx = self.work / SNAPSHOT_INDEX
        try:
            data = json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else {}
        except (OSError, ValueError):
            data = {}
        data["sha"], data["edited"] = _sha(work_copy), False
        write_json(idx, data)
        self.log.warn("forced stage starts from its input snapshot; the edited shot list was kept",
                      stage=self.stage, kept=keep.name)

    def edited_outside_stages(self) -> bool:
        """True when work/shotlist.json differs from what the last shot list stage wrote, or that stage itself
        read an edited copy, so the snapshots before it do not hold the edit."""
        import json
        idx = self.work / SNAPSHOT_INDEX
        work_copy = self.work_path("shotlist")
        if not idx.exists() or not work_copy.exists():
            return False
        try:
            data = json.loads(idx.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True  # an unreadable index: do not risk ignoring an edit
        last = data.get("sha", "")
        return bool(data.get("edited")) or (bool(last) and _sha(work_copy) != last)

    def snapshot_used(self) -> bool:
        """True when this stage's shot list came from a stage snapshot (not the working copy)."""
        return self.shotlist_source() != self.work_path("shotlist")

    def maybe_load(self, key: str, model: type[T]) -> Optional[T]:
        p = self.work_path(key)
        return self.load(key, model) if p.exists() else None

    def save(self, key: str, obj: BaseModel) -> Path:
        if key == "shotlist" and self.stage in SHOTLIST_STAGES:
            # snapshot and index first, working copy last: a crash in between never makes a stage's own
            # output look like an operator edit
            snap = write_json(snapshot_path(self.work, self.stage), obj)
            self._index(snap)
        return write_json(self.work_path(key), obj)

    def _index(self, snap: Path) -> None:
        """Record this stage's snapshot hash in snapshots.json (the working copy gets the same bytes)."""
        import json
        import time
        idx = self.work / SNAPSHOT_INDEX
        edited = self.stage != SHOTLIST_STAGES[0] and not self.extra.get("edit_kept") and self.edited_outside_stages()
        try:
            data = json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else {}
        except (OSError, ValueError):
            data = {}
        sha = _sha(snap)
        data.setdefault("stages", {})[self.stage] = {"sha": sha, "at": time.time(), "file": snap.name}
        data["last"], data["sha"], data["edited"] = self.stage, sha, edited
        write_json(idx, data)

    def save_project(self) -> None:
        write_json(self.root / "project.json", self.project)

    def rng(self, salt: str = "") -> random.Random:
        """Deterministic per project and per salt."""
        return random.Random(f"{self.project.seed}:{salt}")


def build_context(settings: Settings, project: Project, echo: bool = True) -> StageContext:
    """Load brand, style profile, logger, cost tracker and seats for a project. ctx.settings is a copy with the
    film's own settings merged in when it has any, so they never reach another film."""
    settings = film_settings(settings, Path(project.paths.work))
    brand = load_brand(settings, project.brand_id)
    profile = load_style_profile(settings, project.style_profile_id or brand.style_profile_id)
    profile = apply_profile_override(profile, Path(project.paths.work) / "profile_override.json")
    log = JsonLogger(project.id, settings.path(settings.data_folder) / "logs", echo=echo)
    tracker = CostTracker(project.id, Path(project.paths.root) / "cost_report.json")
    seats = Seats(settings, tracker, log, fixture_key=fixture_key_for(project))
    old = stored_root(Path(project.paths.root) / "project.json")
    return StageContext(settings=settings, project=project, brand=brand, profile=profile, seats=seats,
                        log=log, tracker=tracker, old_roots=[old] if old and old != project.paths.root else [])


def film_settings(settings: Settings, work: Path) -> Settings:
    """settings with work/settings_override.json merged into a deep copy; settings itself when there is none."""
    path = Path(work) / SETTINGS_OVERRIDE
    return merge_settings(settings, read_json(path), path) if path.exists() else settings


def read_settings_file(settings: Settings, path: Path) -> dict[str, Any]:
    """A film's settings from a JSON or YAML file laid out as config/vidbush.yaml, checked before anything is made."""
    import yaml
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as e:
        raise ValueError(f"{path}: cannot be read: {e}") from e
    merge_settings(settings, data, path)
    return data


def merge_settings(settings: Settings, delta: Any, path: Path) -> Settings:
    """A deep copy of settings with delta merged in. A name no setting has is an error, never ignored."""
    if not isinstance(delta, dict) or not all(isinstance(v, dict) for v in delta.values()):
        raise ValueError(f"{path}: expected settings under {', '.join(FILM_SECTIONS)}")
    if other := sorted(str(k) for k in delta if k not in FILM_SECTIONS):
        raise ValueError(f"{path}: {', '.join(other)} cannot be set for one film (only {', '.join(FILM_SECTIONS)})")
    out = settings.model_copy(deep=True)
    for name, values in delta.items():
        section = getattr(out, name)
        _check_names(type(section), values, name, path)
        data = section.model_dump()
        _deep_merge(data, values)
        try:
            setattr(out, name, type(section)(**data))
        except ValueError as e:
            raise ValueError(f"{path}: {name}: {e}") from e
    return out


def _check_names(model: type[BaseModel], values: dict[str, Any], where: str, path: Path) -> None:
    for k, v in values.items():
        if k not in model.model_fields:
            raise ValueError(f"{path}: there is no setting {where}.{k}")
        kind = model.model_fields[k].annotation
        if isinstance(v, dict) and isinstance(kind, type) and issubclass(kind, BaseModel):
            _check_names(kind, v, f"{where}.{k}", path)


def apply_profile_override(profile: StyleProfile, path: Path) -> StyleProfile:
    """Merge a per-project override (written by edit ops such as set_caption_style)."""
    if not path.exists():
        return profile
    import json
    data = profile.model_dump(mode="json")
    _deep_merge(data, json.loads(path.read_text(encoding="utf-8")))
    return StyleProfile(**data)


def _deep_merge(base: dict, delta: dict) -> None:
    for k, v in delta.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def fixture_key_for(project: Project) -> str:
    """Mock LLM fixture folder for this project: fixtures/llm/<key>/."""
    from ..util import slug
    if project.brief is not None:
        return slug(project.brief.topic)
    if project.script_path:
        return Path(project.script_path).stem
    if project.voiceover_path:
        return Path(project.voiceover_path).stem
    return ""
