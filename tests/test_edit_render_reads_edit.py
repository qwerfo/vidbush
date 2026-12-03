"""The render that follows an editor op reads the edited shot list, not the stage snapshot from before it."""
from pathlib import Path

from test_editor_helpers import PID, build_edit_project
from test_v2_replay import _script_project, _shot_stages
from vidbush.editor.ops import apply_and_render
from vidbush.jobs.pipeline import load_project, run_project
from vidbush.models import EditOp, EditOpName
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
