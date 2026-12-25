"""A film's own settings (work/settings_override.json): kept for every resume, never seen by another film."""
from __future__ import annotations

import json

import pytest

from vidbush import cli
from vidbush.jobs.pipeline import create_project, load_project, project_dir, run_project
from vidbush.models import STAGES, InputMode
from vidbush.source import throttle


@pytest.fixture
def script(tmp_path):
    p = tmp_path / "s.md"
    p.write_text("# T\n\nHello world.", encoding="utf-8")
    return p


def _run(settings, pid: str, force=()) -> list:
    seen: list = []

    def stage(ctx):
        seen.append(ctx.settings)
        return []
    run_project(settings, pid, stages={n: stage for n in STAGES}, force=force, echo=False)
    return seen


def test_one_films_settings_survive_a_resume_and_never_reach_the_next_film(settings, script):
    before = settings.model_dump()
    own = {"sources": {"max_candidates": 2}, "judge": {"prefilter": {"face": False}}}
    create_project(settings, "cheap", InputMode.script, script_path=str(script), own_settings=own)
    create_project(settings, "plain", InputMode.script, script_path=str(script))
    for force in ((), ("judge",)):  # the first run and a resume
        cheap, plain = _run(settings, "cheap", force)[0], _run(settings, "plain", force)[0]
        assert cheap.sources.max_candidates == 2 and cheap.judge.prefilter.face is False
        assert cheap.judge.prefilter.logo is True  # the rest of the section stays
        assert plain is settings
    assert settings.model_dump() == before
    assert load_project(settings, "cheap").runs[-1].settings["settings_override"] == own
    assert load_project(settings, "plain").runs[-1].settings["settings_override"] == {}


@pytest.mark.parametrize("text,said", [
    ("seats: {roles: {}}", "seats cannot be set for one film"), ("sources: {max_candidate: 8}", "sources.max_candidate"),
    ("judge: {prefilter: {faces: true}}", "judge.prefilter.faces"), ("render: {crf: soft}", "render"),
    ("", "expected settings"), ("sources: {", "cannot be read")])
def test_a_wrong_settings_file_stops_the_run_before_the_old_film_is_deleted(settings, script, tmp_path, monkeypatch,
                                                                            capsys, text, said):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    create_project(settings, "film", InputMode.script, script_path=str(script))
    mark = project_dir(settings, "film") / "final.mp4"
    mark.write_bytes(b"x")
    f = tmp_path / "own.yaml"
    f.write_text(text, encoding="utf-8")
    assert cli.main(["run", str(script), "--id", "film", "--fresh", "--settings", str(f)]) == 2
    assert said in capsys.readouterr().err and mark.exists()


def test_run_and_remake_write_the_file(settings, script, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr("vidbush.jobs.pipeline.run_project", lambda s, pid, **k: load_project(s, pid))
    f = tmp_path / "own.json"
    f.write_text('{"render": {"crf": 23}}', encoding="utf-8")
    cli.main(["run", str(script), "--id", "film", "--settings", str(f)])
    path = project_dir(settings, "film") / "work" / "settings_override.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {"render": {"crf": 23}}
    given: list = []
    monkeypatch.setattr("vidbush.jobs.remake.create",
                        lambda s, old, new, refuse, own: given.append(own) or load_project(s, old))
    assert cli.main(["remake", "film", "film2", "--settings", str(f)]) == 0
    assert cli.main(["remake", "film", "film2"]) == 0
    assert given == [{"render": {"crf": 23}}, None] and "film had its own settings" in capsys.readouterr().out


def test_search_limits_of_one_film_are_taken_back_for_the_next(settings):
    own = settings.model_copy(deep=True)
    own.sources.query_budget, own.sources.rate_limits = {"pexels": 5}, {"example.org": [2, 3]}
    normal = dict(throttle.STATE.budget)
    throttle.configure(own.sources)
    assert throttle.STATE.budget["pexels"] == 5 and "example.org" in throttle.STATE.rates
    throttle.configure(settings.sources)
    assert throttle.STATE.budget == normal and "example.org" not in throttle.STATE.rates
