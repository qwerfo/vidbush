"""A film made again: same script and voice, stored ideas, the earlier film's pictures with the verdicts that still hold."""
from __future__ import annotations

import pytest

from vidbush.jobs.pipeline import create_project, load_project, project_dir
from vidbush.jobs.remake import IDEAS, create, seed_pictures
from vidbush.models import (Beat, Candidate, DirectorPlan, InputMode, Narration, Scene, Script, Shot, ShotList, ShotType,
                            SourceKind, StageStatus, VisualIdea, Word)
from vidbush.shots.seat import director_ideas
from vidbush.util import NullLogger, read_json, stable_hash, write_json
from test_shots_helpers import brand, profile


def _shot(sid: str, start: float, end: float, intent: str, cands: list[Candidate] = ()) -> Shot:
    return Shot(id=sid, beat_id="b001", scene_id="s01", start=start, end=end, duration=end - start,
                type=ShotType.footage, intent=intent, candidates=list(cands))


@pytest.fixture
def old(settings, tmp_path):
    script = tmp_path / "s.md"
    script.write_text("# T\n\nA mill by the river.", encoding="utf-8")
    proj = create_project(settings, "first", InputMode.script, script_path=str(script), seed=7)
    root = project_dir(settings, "first")
    work = root / "work"
    (work / "narration").mkdir()
    (work / "narration" / "narration.wav").write_bytes(b"voice")
    sc = Script(title="T", scenes=[Scene(id="s01", title="Mill", purpose="setup", beats=[Beat(id="b001", text="A mill by the river.")])])
    write_json(work / "script.json", sc)
    write_json(work / "narration.json", Narration(audio_path=str(work / "narration" / "narration.wav"), duration=8.0,
                                                  words=[Word(text="A", start=0.0, end=0.2, beat_id="b001")]))
    write_json(work / "director_plan.json", DirectorPlan(ideas=[
        VisualIdea(beat_id="b001", family="footage", intent="A water mill turning", must_show=["mill"])]))

    def cand(n: str, source: SourceKind, score: float | None, reject: str | None = None) -> Candidate:
        p = root / "sources" / f"{n}.jpg"
        p.write_bytes(b"x")
        return Candidate(id=f"shot_001_{n}", source=source, url=f"https://x/{n}", local_path=str(p), score=score,
                         reject_reason=reject)

    sl = ShotList(project_id="first", duration=8.0, shots=[
        _shot("shot_001", 0.0, 4.0, "A water mill turning", [
            cand("good", SourceKind.pexels, 80.0), cand("bad", SourceKind.pexels, 0.0, "watermark"),
            cand("made", SourceKind.ai_image, 75.0)]),
        _shot("shot_002", 4.0, 8.0, "The river in flood", [cand("river", SourceKind.pexels, 90.0)])])
    write_json(root / "shotlist.json", sl)
    for s in ("intake", "script", "narration", "shotlist"):
        proj.stages[s].status = StageStatus.done
    for s in ("research", "outline"):
        proj.stages[s].status = StageStatus.skipped
    proj.stages["narration"].outputs = [str(work / "narration.json")]
    proj.stages["intake"].outputs = [str(root / "project.json"), str(work / "profile_snapshot.json")]
    write_json(work / "profile_snapshot.json", {"profile": {}})
    write_json(root / "project.json", proj)
    return root


def test_new_film_has_the_voice_and_leaves_the_earlier_one_alone(settings, old):
    before = {p: p.stat().st_mtime_ns for p in old.rglob("*") if p.is_file()}
    new = create(settings, "first", "second", own_settings={"sources": {"max_candidates": 3}})
    root = project_dir(settings, "second")
    assert read_json(root / "work" / "settings_override.json") == {"sources": {"max_candidates": 3}}
    nar = Narration.model_validate(read_json(root / "work" / "narration.json"))
    assert nar.audio_path == str(root / "work" / "narration" / "narration.wav")
    assert load_project(settings, "second").seed == 7 and new.stages["narration"].status == StageStatus.done
    assert new.stages["narration"].outputs == [str(root / "work" / "narration.json")]
    assert new.stages["shotlist"].status == StageStatus.pending
    assert before == {p: p.stat().st_mtime_ns for p in old.rglob("*") if p.is_file()}
    with pytest.raises(ValueError, match="exists already"):
        create(settings, "first", "second")


def test_a_made_again_film_never_speaks_its_narration_again(settings, old, monkeypatch):
    """The first resume starts at the shot plan: every output of the stages before it is there."""
    from vidbush.jobs.pipeline import run_project
    from vidbush.jobs.stages import STAGE_FUNCS
    create(settings, "first", "second")
    ran: list[str] = []
    run_project(settings, "second", stages={n: lambda ctx, n=n: ran.append(n) or [] for n in STAGE_FUNCS}, until="shotlist", echo=False)
    assert ran == ["shotlist"]


def test_stored_ideas_are_used_and_the_seat_is_not_asked(settings, old):
    create(settings, "first", "second")
    work = project_dir(settings, "second") / "work"
    assert (work / IDEAS).exists()

    class Seat:
        def llm_json(self, *a, **k):
            raise AssertionError("asked")
    sc = Script.model_validate(read_json(work / "script.json"))
    got = director_ideas(sc, {}, None, None, None, Seat(), NullLogger(), work)
    assert [i.intent for i in got] == ["A water mill turning"]
    sc.scenes[0].beats[0].text = "A bridge over the river."  # another script: its ideas are asked for
    assert director_ideas(sc, {}, None, profile(), brand(), Seat(), NullLogger(), work) == []


def test_paid_graphic_proposals_come_along_and_still_belong_to_the_script(settings, old):
    sc = Script.model_validate(read_json(old / "work" / "script.json"))
    write_json(old / "work" / "graphic_proposals.json", {"script_hash": stable_hash(sc), "answers": {"b001": {"graphics": []}}})
    create(settings, "first", "second")
    work = project_dir(settings, "second") / "work"
    new = Script.model_validate(read_json(work / "script.json"))
    assert read_json(work / "graphic_proposals.json")["script_hash"] == stable_hash(new)


def test_verdicts_follow_the_subject_and_other_pictures_are_judged_again(settings, old):
    create(settings, "first", "second", refuse=["https://x/river"])
    work = project_dir(settings, "second") / "work"
    sl = ShotList(project_id="second", duration=8.0, shots=[
        _shot("shot_001", 0.0, 3.0, "A water mill turning"), _shot("shot_002", 3.0, 4.0, "Hands on a sack of flour"),
        _shot("shot_003", 4.0, 8.0, "The river in flood")])
    a, b, c = seed_pictures(sl, work, NullLogger()).shots
    assert {(x.url[-4:], x.score) for x in a.candidates} == {("good", 80.0), ("/bad", 0.0), ("made", 75.0)}
    assert [(x.url, x.score, x.judge_reason) for x in b.candidates] == [("https://x/good", None, "")]
    assert c.candidates == []  # its only picture is refused by the operator
    assert len({x.id for s in (a, b) for x in s.candidates}) == 4


def test_a_film_planned_again_keeps_what_it_found_itself(settings, old):
    create(settings, "first", "second")
    root = project_dir(settings, "second")
    (root / "sources").mkdir(exist_ok=True)
    (root / "sources" / "own.jpg").write_bytes(b"x")
    own = Candidate(id="c", source=SourceKind.pexels, url="https://x/own", local_path=str(root / "sources" / "own.jpg"), score=88.0)
    write_json(root / "work" / "shotlist.json", ShotList(project_id="second", duration=8.0, shots=[
        _shot("shot_009", 0.0, 4.0, "A water mill turning", [own])]))
    new = seed_pictures(ShotList(project_id="second", duration=8.0, shots=[
        _shot("shot_001", 0.0, 4.0, "A water mill turning")]), root / "work", NullLogger())
    got = {c.url: c.score for c in new.shots[0].candidates}
    assert got["https://x/own"] == 88.0 and got["https://x/good"] == 80.0


def test_a_filler_from_another_shot_does_not_come_along_with_its_verdict(settings, old):
    sl = ShotList.model_validate(read_json(old / "shotlist.json"))
    sl.shots[0].candidates[0].flags = ["from_film"]
    write_json(old / "shotlist.json", sl)
    create(settings, "first", "second")
    new = seed_pictures(ShotList(project_id="second", duration=8.0, shots=[
        _shot("shot_001", 0.0, 4.0, "A water mill turning")]), project_dir(settings, "second") / "work", NullLogger())
    assert "https://x/good" not in {c.url for c in new.shots[0].candidates}


def test_an_ordinary_film_is_untouched(tmp_path):
    sl = ShotList(project_id="p", duration=3.0, shots=[_shot("shot_001", 0.0, 3.0, "x")])
    assert seed_pictures(sl, tmp_path, NullLogger()).shots[0].candidates == []


def test_a_verdict_brought_along_survives_a_resume_and_not_a_forced_judge(settings, old):
    from vidbush.jobs.stages import clear_verdicts
    create(settings, "first", "second")
    shot = _shot("shot_001", 0.0, 4.0, "A water mill turning")
    sl = ShotList(project_id="second", duration=8.0, shots=[shot])
    seed_pictures(sl, project_dir(settings, "second") / "work", NullLogger())
    clear_verdicts(sl, forced=False)
    assert {c.score for c in shot.candidates} == {80.0, 0.0, 75.0}  # the made picture is not paid for again
    clear_verdicts(sl)
    assert {c.score for c in shot.candidates} == {None} and len(shot.candidates) == 2


def test_a_film_that_never_got_a_plan_is_refused_and_leaves_no_folder(settings, old):
    (old / "work" / "director_plan.json").unlink()
    with pytest.raises(ValueError, match="never got as far"):
        create(settings, "first", "second")
    assert not project_dir(settings, "second").exists()
