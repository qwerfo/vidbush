"""The render that follows an editor op reads the edited shot list, not the stage snapshot from before it."""
from pathlib import Path

from test_editor_helpers import PID, build_edit_project
from test_v2_replay import _script_project, _shot_stages
import pytest

from vidbush.editor.ops import apply_and_render
from vidbush.jobs.pipeline import load_project, mark_pending, run_project
from vidbush.models import EditOp, EditOpName, ShotList
from vidbush.providers.base import CostCapReached
from vidbush.util import read_json, write_json


def test_the_render_of_an_edit_reads_the_edited_shot_list(settings, tmp_path):
    _script_project(settings, tmp_path)
    seen: dict = {}
    run_project(settings, "p1", stages=_shot_stages(seen), echo=False)
    work = Path(load_project(settings, "p1").paths.work)
    data = read_json(work / "shotlist.json")
    data["shots"][0]["judge_notes"] = "editor swap"
    write_json(work / "shotlist.json", data)  # what editor.ops.apply_ops does before it forces the render
    run_project(settings, "p1", stages=_shot_stages(seen), force=["visuals"], echo=False, edit_render=True)
    assert seen["visuals"][1] == "editor swap" and seen["motion"][1] == "editor swap"
    assert read_json(work / "shotlist.json")["shots"][0]["judge_notes"] == "editor swap"
    assert not list(work.glob("operator_edit_*.shotlist.json"))


def test_apply_and_render_runs_as_the_render_of_an_edit(settings, monkeypatch):
    build_edit_project(settings)
    seen: dict = {}
    monkeypatch.setattr("vidbush.jobs.pipeline.run_project", lambda s, pid, **k: seen.update(k))
    apply_and_render(settings, PID, [EditOp(op=EditOpName("change_music"), args={"track": "undertow.ogg"})],
                     echo=False)
    assert seen["edit_render"] is True and seen["force"]


def _edited_and_rendered(settings, tmp_path, seen: dict) -> Path:
    """A finished project whose shot list was edited and then rendered (assembly saved the edited copy)."""
    _script_project(settings, tmp_path)
    run_project(settings, "p1", stages=_shot_stages(seen), echo=False)
    work = Path(load_project(settings, "p1").paths.work)
    data = read_json(work / "shotlist.json")
    data["shots"][0]["judge_notes"] = "editor swap"
    write_json(work / "shotlist.json", data)
    run_project(settings, "p1", stages=_shot_stages(seen), force=["assembly"], echo=False, edit_render=True)
    seen.clear()
    return work


def test_a_later_edit_or_resume_keeps_an_earlier_shot_edit(settings, tmp_path):
    seen: dict = {}
    work = _edited_and_rendered(settings, tmp_path, seen)
    run_project(settings, "p1", stages=_shot_stages(seen), force=["mix"], echo=False, edit_render=True)  # music
    assert seen["assembly"][1] == "editor swap"
    mark_pending(settings, "p1", ["assembly"])  # an edit render that failed, finished by a plain resume
    run_project(settings, "p1", stages=_shot_stages(seen), echo=False)
    assert seen["assembly"][1] == "editor swap"
    assert read_json(work / "shotlist.json")["shots"][0]["judge_notes"] == "editor swap"


def test_force_after_a_rendered_edit_keeps_a_copy_of_it(settings, tmp_path):
    seen: dict = {}
    work = _edited_and_rendered(settings, tmp_path, seen)
    run_project(settings, "p1", stages=_shot_stages(seen), force=["motion"], echo=False)
    assert seen["motion"][1] == "judged" and seen["assembly"][1] == "judged"
    kept = list(work.glob("operator_edit_*.shotlist.json"))
    assert len(kept) == 1 and read_json(kept[0])["shots"][0]["judge_notes"] == "editor swap"


@pytest.mark.parametrize("restored, want", [(False, "judged"), (True, "editor swap")])
def test_a_force_stopped_by_the_cap_reads_the_snapshot_or_the_restored_edit(settings, tmp_path, restored, want):
    seen: dict = {}
    work = _edited_and_rendered(settings, tmp_path, seen)
    stages = _shot_stages(seen)

    def capped(ctx):
        ctx.load("shotlist", ShotList)
        raise CostCapReached(5.0, 5.0)
    run_project(settings, "p1", stages={**stages, "motion": capped}, force=["motion"], echo=False)
    if restored:  # the operator puts the kept edit back
        (work / "shotlist.json").write_bytes(next(work.glob("operator_edit_*.shotlist.json")).read_bytes())
    run_project(settings, "p1", stages=stages, echo=False)
    assert seen["motion"][1] == want and seen["assembly"][1] == want
