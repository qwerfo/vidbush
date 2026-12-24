"""The clean-up command: frees old segments and stills of finished films, and nothing an undo or an edit needs."""
from __future__ import annotations

import json
import os
import socket
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from test_render_helpers import make_clip, make_still
from vidbush import cli
from vidbush.config import load_style_profile
from vidbush.editor.ops import apply_ops
from vidbush.jobs import cleanup
from vidbush.jobs.pipeline import create_project
from vidbush.models import Candidate, EditOp, EditOpName, InputMode, Narration, Shot, ShotList, Word
from vidbush.render.assemble import plan_segments, render_jobs
from vidbush.util import NullLogger, read_json, read_model, write_json

OLD, NOW, SNAP, EDIT, OTHER = (f"{c * 20}.mp4" for c in "01234")


@pytest.fixture
def run_cli(settings, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)

    def _run(*argv: str) -> tuple[int, str]:
        code = cli.main(["cleanup", *argv])
        got = capsys.readouterr()
        return code, got.out + got.err
    return _run


def _finish(root: Path, status: str = "done") -> None:
    data = read_json(root / "project.json")
    data["status"] = status
    for rec in data["stages"].values():
        rec["status"] = "done"
    write_json(root / "project.json", data)
    (root / "final.mp4").write_bytes(b"film")


def _shotlist(*segments: str) -> dict:
    return {"project_id": "x", "duration": 1.0, "shots": [
        {"id": f"s{i}", "index": i, "beat_id": "b", "scene_id": "s", "start": 0, "end": 1, "duration": 1,
         "type": "footage", "intent": "", "render_segment_path": seg} for i, seg in enumerate(segments)]}


def _film(settings, pid: str, segments: tuple[str, ...] = (OLD, NOW)) -> Path:
    """A finished film that shows NOW; the other segments are files on disk of 100 bytes."""
    script = Path(settings.output_folder).parent / "s.md"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("# T\n\nHello.", encoding="utf-8")
    root = Path(create_project(settings, pid, InputMode.script, script_path=str(script)).paths.root)
    for name in segments:
        (root / "work" / "segments" / name).write_bytes(b"x" * 100)
    write_json(root / "work" / "shotlist.json", _shotlist(str(root / "work" / "segments" / NOW)))
    _finish(root)
    return root


def _tree(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(root.rglob("*"))}


def _names(root: Path) -> set[str]:
    return {p.name for p in (root / "work" / "segments").glob("*.mp4")}


def test_a_dry_run_changes_nothing_and_delete_frees_what_it_listed(settings, run_cli):
    root = _film(settings, "a", (OLD, NOW, SNAP, EDIT, OTHER))
    seg = root / "work" / "segments"
    write_json(root / "work" / "operator_edit_1.shotlist.json", _shotlist(f"D:/moved/a/work/segments/{SNAP}"))
    (root / "work" / "edits.jsonl").write_text(json.dumps({"status": "applied", "segments": [EDIT]}) + "\n")
    copy = _film(settings, "b", ())
    write_json(copy / "work" / "motion.shotlist.json", _shotlist(str(seg / OTHER)))  # made from project a
    for name in ("intro_00112233445566778899.mp4", "notes.txt"):  # not a shot's segment: never a candidate
        (seg / name).write_bytes(b"x")
    outside = Path(settings.output_folder).parent / "elsewhere" / OLD.replace("0", "9")
    outside.parent.mkdir()
    outside.write_bytes(b"x")
    write_json(copy / "work" / "judge.shotlist.json", _shotlist(str(outside)))  # a path outside every project
    before = _tree(Path(settings.output_folder))

    code, out = run_cli()
    assert code == 0 and _tree(Path(settings.output_folder)) == before
    assert "free  1 segments (0.0 MB), 0 prepared stills" in out and "pass --delete" in out
    for why in ("current shot list", "kept shot lists", "undo of an edit", "another project"):
        assert f"keep  1 files (0.0 MB): {why}" in out
    listed = cleanup.scan(settings, "a", cleanup.segment_refs(settings)).free
    assert listed == {seg / OLD: 100}

    code, out = run_cli("a", "--delete")
    after = _tree(Path(settings.output_folder))
    assert code == 0 and "deleted 1 files" in out and outside.exists()
    assert before.keys() - after.keys() == {str((seg / OLD).relative_to(settings.output_folder))}
    assert after.keys() <= before.keys()  # the lock file is gone too


@pytest.mark.parametrize("change, reason", [
    (lambda root: _finish(root, "running"), "status is running"),
    (lambda root: _finish(root, "failed"), "status is failed"),
    (lambda root: (root / "final.mp4").unlink(), "no final.mp4"),
    (lambda root: write_json(root / "project.json", {**read_json(root / "project.json"), "stages": {
        "assembly": {"name": "assembly", "status": "pending"}}}), "stages not done: assembly"),
    (lambda root: (root / ".lock").write_text(json.dumps({"pid": os.getppid(), "host": socket.gethostname()})),
     "is busy"),
    (lambda root: (root / "work" / "judge.shotlist.json").write_text("{"), "cannot be read"),
])
def test_a_film_that_is_not_finished_or_not_at_rest_is_skipped(settings, run_cli, change, reason):
    root = _film(settings, "a")
    change(root)
    if reason == "cannot be read":  # the stills need the parsed shot lists
        (root / "work" / "segments" / "_stills").mkdir()
        Image.new("RGB", (64, 36)).save(root / "work" / "segments" / "_stills" / f"{'a' * 20}.png")
    code, out = run_cli("--delete")
    assert code == 0 and "a: skipped, " in out and reason in out and _names(root) == {OLD, NOW}


def _link(link: Path, target: Path) -> None:
    if os.name == "nt":  # a junction needs no rights and is what the real projects use
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def test_a_linked_folder_is_never_followed(settings, run_cli):
    root, other = _film(settings, "a", ()), Path(settings.output_folder).parent / "other"
    (other / "_stills").mkdir(parents=True)
    (other / OLD).write_bytes(b"x")
    Image.new("RGB", (64, 36)).save(other / "_stills" / f"{'a' * 20}.png")
    _link(root / "work" / "segments" / "_stills", other / "_stills")
    code, out = run_cli("--delete")
    assert code == 0 and "0 prepared stills" in out and (other / "_stills" / f"{'a' * 20}.png").exists()
    os.rmdir(root / "work" / "segments" / "_stills") if os.name == "nt" else \
        (root / "work" / "segments" / "_stills").unlink()
    (root / "work" / "segments").rmdir()
    _link(root / "work" / "segments", other)
    code, out = run_cli("--delete")
    assert code == 0 and "is a link to another folder" in out and (other / OLD).exists()


def test_a_file_that_cannot_be_deleted_or_is_needed_by_now_is_reported(settings, run_cli, monkeypatch):
    root = _film(settings, "a", (OLD, NOW, SNAP, EDIT))
    listed = cleanup.scan(settings, "a", {})
    write_json(root / "work" / "judge.shotlist.json", _shotlist(SNAP))  # an operator put a kept list back meanwhile
    gone, problems = cleanup.delete(settings, listed)
    assert {p.name for p in gone} == {OLD, EDIT} and len(problems) == 1 and "in use now" in problems[0]
    (root / "work" / "segments" / OLD).write_bytes(b"x")
    real = Path.unlink

    def unlink(self, *a, **k):
        if self.name == OLD:
            raise PermissionError(13, "Access is denied")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", unlink)
    code, out = run_cli("--delete")
    assert code == 1 and "Access is denied" in out and "deleted 0 files" in out
    assert run_cli("nope")[0] == 2


def test_an_edit_undone_after_the_cleanup_renders_nothing(settings, run_cli):
    settings.render.width, settings.render.height = 320, 180
    root = _film(settings, "a", (OLD,))
    work, media = root / "work", root / "sources"
    stills = [make_still(media / f"{i}.jpg", (800, 450), hue=i * 60) for i in range(2)]
    clip = make_clip(media / "clip.mp4", 2.5)
    shots = [Shot(id="s1", index=0, beat_id="b", scene_id="s", start=0, end=2, duration=2, type="image", intent="x",
                  selected="p0", candidates=[Candidate(id=f"p{i}", source="wikimedia", local_path=str(p), media="image",
                                                       width=800, height=450) for i, p in enumerate(stills)]),
             Shot(id="s2", index=1, beat_id="b", scene_id="s", start=2, end=4, duration=2, type="footage", intent="x",
                  selected="c", candidates=[Candidate(id="c", source="local", local_path=str(clip), media="video")])]
    write_json(work / "shotlist.json", ShotList(project_id="a", duration=4.0, shots=shots))
    write_json(work / "narration.json", Narration(audio_path="", duration=3.0, words=[
        Word(text="x", start=0.1, end=2.9)]))
    profile = load_style_profile(settings, "documentary_default")

    def render() -> int:
        """What the assembly stage does with the segments; the number rendered."""
        sl = read_model(work / "shotlist.json", ShotList)
        jobs = plan_segments(sl, profile, [], settings, work / "segments", NullLogger())
        rendered = render_jobs(jobs, profile, [], settings, work / "segments", NullLogger())["rendered"]
        for j in jobs:
            j.shot.render_hash, j.shot.render_segment_path = j.render_hash, str(j.path)
        write_json(work / "shotlist.json", sl)
        _finish(root)
        return rendered

    def swap(to: str) -> None:
        res = apply_ops(settings, "a", [EditOp(op=EditOpName.swap_shot, args={"shot_id": "s1", "candidate_id": to})])
        assert res.applied and not res.errors

    old_still = work / "segments" / "_stills" / f"{'a' * 20}.png"
    assert render() == 2
    Image.new("RGB", (320, 180)).save(old_still)
    assert run_cli("--delete")[0] == 0
    assert not old_still.exists() and OLD not in _names(root)  # nothing refers to them
    assert len(list(old_still.parent.glob("*.png"))) == 1  # the still of the current picture stays
    swap("p1")
    assert render() == 1
    assert run_cli("--delete")[0] == 0
    swap("p0")
    assert render() == 0 and len(_names(root)) == 3
    assert run_cli("--delete")[0] == 0
    swap("p1")
    assert render() == 0  # and forward again


def test_a_folder_another_project_works_in_is_cleaned_only_when_that_one_is_at_rest(settings, run_cli):
    root, other = _film(settings, "a"), _film(settings, "b", ())
    (other / "work" / "segments").rmdir()
    _link(other / "work" / "segments", root / "work" / "segments")
    listed = cleanup.scan(settings, "a", cleanup.segment_refs(settings))
    assert {p.name for p in listed.free} == {OLD}
    _finish(other, "running")  # it rendered a segment its shot list does not name yet
    (root / "work" / "segments" / SNAP).write_bytes(b"x")
    assert cleanup.delete(settings, listed) == ({}, ["a: b works in its folder: status is running"])
    code, out = run_cli("--delete")
    assert code == 0 and "a: skipped, b works in its folder" in out and _names(root) == {OLD, NOW, SNAP}
    _finish(other)
    assert run_cli("a", "--delete")[0] == 0 and _names(root) == {NOW}


def test_what_other_projects_wrote_since_the_list_was_made_counts(settings):
    root, other = _film(settings, "a"), _film(settings, "b", ())
    listed = cleanup.scan(settings, "a", cleanup.segment_refs(settings))
    write_json(other / "work" / "judge.shotlist.json", _shotlist(OLD))
    gone, problems = cleanup.delete(settings, listed)
    assert not gone and "in use now" in problems[0] and _names(root) == {OLD, NOW}


def test_an_edit_that_does_not_name_its_segments_keeps_them_all(settings, run_cli):
    root = _film(settings, "a")
    log = root / "work" / "edits.jsonl"
    log.write_text(json.dumps({"op": "swap_shot", "status": "applied"}) + "\n", encoding="utf-8")
    code, out = run_cli("--delete")
    assert code == 0 and f"keep  1 files (0.0 MB): {cleanup.UNNAMED}" in out and _names(root) == {OLD, NOW}
    log.write_text(json.dumps({"op": "swap_shot", "status": "failed"}) + "\n", encoding="utf-8")
    assert run_cli("--delete")[0] == 0 and _names(root) == {NOW}
