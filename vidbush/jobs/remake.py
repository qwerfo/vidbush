"""A film made again from the same script and voice: new shot plan, the earlier film's pictures and verdicts.

create() starts the new project with the earlier one's script, narration and director ideas, so nothing is spoken or
asked again. seed_pictures() then gives each newly planned shot the pictures the earlier film found for the same
subject. Sourcing leaves a shot alone that has pictures and the judge asks only about those without a score, so only
shots with nothing fitting cost anything. The earlier project is only read; its picture files are used where they are.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ..config import Settings
from ..models import GENERATED_SOURCES, Candidate, DirectorPlan, Project, Script, Shot, ShotList, SourceKind, StageStatus
from ..util import read_json, stable_hash, write_json
from .context import SETTINGS_OVERRIDE
from .paths import rebase_path

FILE = "remake.json"  # work/remake.json: {"from": earlier project folder, "refuse": asset urls not wanted again}
IDEAS = "stored_ideas.json"  # read by shots.seat.director_ideas instead of asking the seat
SPOKEN = ("intake", "research", "outline", "script", "narration")
COPIED = ("script.json", "script_summary.json", "source_notes.json", "narration.json", "research.json",
          "outline.json", "profile_override.json", "graphic_proposals.json")
CARRIED = "verdict_of_earlier_film"  # candidate flag: scored for this very subject there
SAME_WORDS = 0.6  # share of a new shot the earlier shot must cover before its pictures are looked at for it


def create(settings: Settings, old_id: str, new_id: str, refuse: list[str] | None = None,
           own_settings: dict[str, Any] | None = None) -> Project:
    """output/<new_id>/ with everything up to the narration done. own_settings hold for the new film only; those of
    the earlier film are not taken over."""
    from ..shots.report import seat_ideas
    from .context import build_context
    from .pipeline import STAGES, load_project, make_paths, project_dir
    from .stages import _write_snapshot
    old = load_project(settings, old_id)
    src, root = project_dir(settings, old_id), project_dir(settings, new_id)
    if root.exists():
        raise ValueError(f"{new_id} exists already; choose another name")
    late = [s for s in SPOKEN if old.stages[s].status not in (StageStatus.done, StageStatus.skipped)]
    if late:
        raise ValueError(f"{old_id} has no finished {late[0]}")
    for need in (src / "work" / "director_plan.json", _shots_of(src)):
        if not need.exists():
            raise ValueError(f"{old_id} never got as far as {need.name}: there is nothing to take over")
    paths = make_paths(root)
    work, old_work = Path(paths.work), src / "work"
    shutil.copytree(src / "inputs", root / "inputs")
    shutil.copytree(old_work / "narration", work / "narration")

    def moved(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: moved(x) for k, x in v.items()}
        if isinstance(v, list):
            return [moved(x) for x in v]
        return rebase_path(v, old_id, str(root), [str(src)]) if isinstance(v, str) else v

    for name in COPIED:
        if (old_work / name).exists():
            write_json(work / name, moved(read_json(old_work / name)))
    plan = DirectorPlan.model_validate(read_json(old_work / "director_plan.json"))
    script = Script.model_validate(read_json(work / "script.json"))
    kept = DirectorPlan(ideas=seat_ideas(plan.ideas, script)).model_dump(mode="json")
    write_json(work / IDEAS, {**kept, "script_hash": stable_hash(script)})
    write_json(work / FILE, {"from": str(src), "refuse": refuse or []})
    if own_settings:
        write_json(work / SETTINGS_OVERRIDE, own_settings)
    data = moved(old.model_dump(mode="json"))
    fresh = Project.model_validate({**data, "id": new_id, "paths": paths.model_dump(), "status": "created",
                                    "current_stage": None, "status_note": "", "runs": []})
    for s in STAGES:
        if s not in SPOKEN:
            fresh.stages[s] = type(fresh.stages[s])(name=s)
    write_json(root / "project.json", fresh)
    # today's settings, as the intake stage records them; an output that is missing would run that stage again, and
    # everything after it: the whole narration would be spoken and paid for once more
    _write_snapshot(build_context(settings, fresh, echo=False))
    gone = [o for s in SPOKEN for o in fresh.stages[s].outputs if not Path(o).exists()]
    if gone:
        raise ValueError(f"{new_id} lacks {gone[0]}: do not resume it, its narration would be spoken again")
    return fresh


def seed_pictures(shotlist: ShotList, work: Path, log: Any) -> ShotList:
    """The earlier film's pictures on the new shots. A picture keeps its verdict on a shot with the same subject
    (it was judged against that subject); one found for other words spoken at the same moment is judged again."""
    if not (Path(work) / FILE).exists():
        return shotlist
    note = read_json(Path(work) / FILE)
    refuse = set(note.get("refuse") or [])
    films = [Path(work) / "shotlist.json", _shots_of(Path(note["from"]))]  # its own last plan first, when planned again
    found = [s for f in films if f.exists() for s in ShotList.model_validate(read_json(f)).shots]
    kept = judged = 0
    for s in shotlist.shots:
        seen: set[tuple[str, float]] = {(c.url or c.local_path, round(c.in_point, 1)) for c in s.candidates}
        for o in sorted(found, key=lambda o: (o.intent != s.intent, abs(o.start - s.start))):
            same = o.intent == s.intent and o.beat_id == s.beat_id
            if not same and min(o.end, s.end) - max(o.start, s.start) < SAME_WORDS * s.duration:
                continue
            for c in o.candidates:
                key = (c.url or c.local_path, round(c.in_point, 1))
                if not _wanted(c, same) or c.url in refuse or key in seen:
                    continue
                seen.add(key)
                s.candidates.append(_for_shot(c, s, same))
                kept, judged = kept + 1, judged + (same and c.score is not None)
    log.info("pictures of the earlier film offered to the new shots", pictures=kept, with_verdict=judged,
             shots_without=sum(not s.candidates for s in shotlist.shots))
    return shotlist


def _shots_of(film: Path) -> Path:
    """The finished film's shot list, else the last one of a film that stopped before its assembly."""
    done = film / "shotlist.json"
    return done if done.exists() else film / "work" / "shotlist.json"


def _wanted(c: Candidate, same: bool) -> bool:
    """A made picture belongs to the subject it was made for; one refused for a defect stays refused, so it is only
    worth carrying to the shot it was refused on (it is not fetched and judged again there)."""
    if "from_film" in c.flags:  # a filler taken from another shot: its verdict is about that shot's subject
        return False
    if c.source == SourceKind.motion or not Path(c.local_path).is_file() or not all(Path(k).is_file() for k in c.keyframes):
        return False
    return same or (c.source not in GENERATED_SOURCES and c.reject_reason is None)


def _for_shot(c: Candidate, s: Shot, same: bool) -> Candidate:
    fresh = {"flags": [*dict.fromkeys([*c.flags, CARRIED])]} if same and c.score is not None else {} if same else {
        "score": None, "judge_reason": "", "reject_reason": None}
    return c.model_copy(deep=True, update={"id": f"{s.id}_{c.source.value}_r{len(s.candidates)}", **fresh})
