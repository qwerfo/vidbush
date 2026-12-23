"""Production routine: queue discovery and filing, the review gate, report lines, channel.txt brand."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from vidbush import cli
from vidbush.jobs import batch, pipeline, produce
from vidbush.jobs.pipeline import project_dir
from vidbush.util import write_json

from test_jobs_batch import _stages

AUDIT = {"real_share": 55.0, "ai_share": 2.0, "designed_share": 43.0, "on_words": 70.0, "noticeable": 12.5,
         "overlay_noticeable": 8.0}


@pytest.fixture
def stub(monkeypatch):
    """run_project with stub stages; extra[pid] = {"audit": dict|None, "sound_ok": bool|None, "fail": bool}."""
    extra: dict = {}
    real = pipeline.run_project

    def fake(settings, project_id, **kw):
        e = extra.get(project_id, {})
        proj = real(settings, project_id, stages=_stages([], {"narration": 0.5},
                                                         {project_id} if e.get("fail") else None), **kw)
        root = project_dir(settings, project_id)
        if proj.status == "done":
            write_json(root / "shotlist.json", {"duration": 120.0, "shots": [{}] * 30})
            (root / "final.mp4").write_bytes(b"")
            (root / "description.md").write_text("credit")
            (root / "thumbnails").mkdir(exist_ok=True)
            (root / "thumbnails" / "thumb_1.jpg").write_bytes(b"")
        if e.get("audit", AUDIT) is not None:
            write_json(root / "audit" / "audit_summary.json", e.get("audit", AUDIT))
        if e.get("sound_ok") is not None:
            write_json(root / "work" / "sound_check.json", {"ok": e["sound_ok"]})
        return proj
    monkeypatch.setattr(pipeline, "run_project", fake)
    return extra


def _queue(tmp_path: Path, names: list[str]) -> Path:
    q = tmp_path / "inputs" / "queue"
    q.mkdir(parents=True)
    for n in names:
        (q / n).write_text("# Title\n\nSome narration words.")
    return q


def test_queue_discovery_moves_and_review_gate(settings, tmp_path, stub):
    q = _queue(tmp_path, ["a_ok.md", "b_noisy.txt", "c_sound.md", "d_noaudit.md", "e_fail.md"])
    (q / "voice.mp3").write_bytes(b"ID3")  # not a script: left alone
    stub.update({"b_noisy": {"audit": {**AUDIT, "noticeable": 31.0}}, "c_sound": {"sound_ok": False},
                 "d_noaudit": {"audit": None}, "e_fail": {"fail": True}})
    (Path(settings.output_folder) / "a_ok").mkdir(parents=True)  # an earlier project of that name survives
    state = produce.start(settings, q, cost_cap=4.0)
    assert state.cost_cap_usd == 4.0 and state.brand == "default"
    by_name = {Path(i.input).name: i for i in state.items}
    assert by_name["voice.mp3"].status == "skipped" and by_name["a_ok.md"].project_id == "a_ok_2"
    state = produce.run(settings, state.id, echo=False)
    status = {i.project_id: i.status for i in state.items}
    assert status == {"a_ok_2": "done", "b_noisy": "needs_review", "c_sound": "needs_review",
                      "d_noaudit": "needs_review", "e_fail": "failed", "voice": "skipped"}
    assert sorted(p.name for p in (q / "done").iterdir()) == ["a_ok.md"]
    assert sorted(p.name for p in (q / "needs_review").iterdir()) == ["b_noisy.txt", "c_sound.md", "d_noaudit.md",
                                                                     "e_fail.md"]
    assert sorted(p.name for p in q.iterdir() if p.is_file()) == ["voice.mp3"]
    lines = produce.report_path(state).read_text().splitlines()
    rows = {r.split(" | ")[0][2:]: r for r in lines if r.startswith("| ") and "---" not in r and "verdict" not in r}
    assert " | passed | - | 55 | 2 | 43 | 70 | 12.5 | 8 | 15 | $0.50 | 0h00m | 2:00 | " in rows["a_ok_2"]
    assert "31% of frames noticeable (limit 30%)" in rows["b_noisy"]
    assert "sound gate failed" in rows["c_sound"] and "no tile audit" in rows["d_noaudit"]
    assert "| needs_review | failed: RuntimeError: boom in shotlist; no tile audit |" in rows["e_fail"]
    root = project_dir(settings, "a_ok_2")
    assert rows["a_ok_2"].endswith(f"| {root / 'final.mp4'} | {root / 'thumbnails' / 'thumb_1.jpg'} | "
                                   f"{root / 'description.md'} |")


def test_review_exactly_at_limit_passes_and_missing_audit_never_passes(settings, tmp_path):
    item = batch.BatchItem(index=0, input="x.md", project_id="p", status="done")
    root = project_dir(settings, "p")
    assert produce.review(settings, item) == ["no tile audit"]
    write_json(root / "audit" / "audit_summary.json", {**AUDIT, "noticeable": 30.0})
    assert produce.review(settings, item) == []
    write_json(root / "work" / "sound_check.json", {"ok": False})
    assert produce.review(settings, item)[0].startswith("sound gate failed")


def test_report_line_without_outputs(settings):
    item = batch.BatchItem(index=0, input="x.md", project_id="p", status="capped", note="cost cap reached")
    line = produce.report_line(item, "needs_review", ["capped: cost cap reached", "no tile audit"],
                               produce.video_facts(settings, item))
    assert line == ("| p | needs_review | capped: cost cap reached; no tile audit | - | - | - | - | - | - | - | - | "
                    "- | - | - | - | - |")
    assert line.count(" | ") == len(produce.COLUMNS) - 1


@pytest.fixture
def brands_dir(settings, tmp_path):
    cfg = tmp_path / "config"
    shutil.copytree(Path(settings.config_folder) / "brands", cfg / "brands")
    settings.config_folder = str(cfg)
    return cfg / "brands"


def test_channel_txt_creates_and_updates_brand(settings, tmp_path, brands_dir):
    f = tmp_path / "channel.txt"
    assert produce.ensure_brand(settings, f) == "default"
    f.write_text("# my channel\nChannel: Cold War Files\nvoice: JBFqnCBsd6RMkjVDRZzb\n")
    assert produce.ensure_brand(settings, f) == "cold_war_files"
    data = yaml.safe_load((brands_dir / "cold_war_files.yaml").read_text())
    assert data["id"] == "cold_war_files" and data["name"] == "Cold War Files"
    assert data["niche_notes"].startswith("TODO")
    assert data["voice"]["voice_id"] == "JBFqnCBsd6RMkjVDRZzb"
    assert data["voice"]["voice_ids"] == {p: "JBFqnCBsd6RMkjVDRZzb" for p in ("elevate_tts", "algrow_tts",
                                                                             "elevenlabs")}
    assert data["illustration_style"] == yaml.safe_load((brands_dir / "default.yaml").read_text())[
        "illustration_style"]
    data["niche_notes"] = "Adam wrote this"
    (brands_dir / "cold_war_files.yaml").write_text(yaml.safe_dump(data))
    f.write_text("channel: Cold War Files\nvoice: nPczCjzI2devNBz1zQrb\n")
    produce.ensure_brand(settings, f)
    data = yaml.safe_load((brands_dir / "cold_war_files.yaml").read_text())
    assert data["niche_notes"] == "Adam wrote this" and data["voice"]["voice_id"] == "nPczCjzI2devNBz1zQrb"
    from vidbush.config import load_brand
    assert load_brand(settings, "cold_war_files").voice.voice_ids["algrow_tts"] == "nPczCjzI2devNBz1zQrb"


@pytest.mark.parametrize("text", ["channel: X\n", "channel: X\nvoice: George\n"])
def test_channel_txt_rejects_missing_or_bad_voice(tmp_path, text):
    f = tmp_path / "channel.txt"
    f.write_text(text)
    with pytest.raises(ValueError):
        produce.read_channel(f)


def test_cli_produce_uses_channel_brand(settings, tmp_path, stub, brands_dir, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    q = _queue(tmp_path, ["one.md"])
    (q.parent / "channel.txt").write_text("channel: Test Chan\nvoice: JBFqnCBsd6RMkjVDRZzb\n")
    code = cli.main(["produce", "--queue", str(q)])
    err = capsys.readouterr().err
    assert code == 0 and "brand test_chan" in err and "report: " in err
    assert (q / "done" / "one.md").exists()
    assert cli.main(["produce", "--queue", str(tmp_path / "nope")]) == 2


def test_balances_never_print_keys(settings, monkeypatch):
    from vidbush import balances
    from vidbush.providers.base import ProviderError
    settings.env.update({"WELLFLOW_API_KEY": "sk-secret-1", "CLOSEROUTER_API_KEY": "sk-secret-2",
                         "ELEVATE_API_KEY": "", "ALGROW_API_KEY": "sk-secret-4"})

    def get(url, params=None, headers=None, timeout=0):
        if "wellflow" in url:
            return {"balance_cents": 1234}
        raise ProviderError(f"http 401 bad key {headers['Authorization']}")

    def post(url, payload, headers=None, timeout=0):
        raise ProviderError('http 402: {"error": "insufficient_balance"}')
    monkeypatch.setattr(balances, "get_json", get)
    monkeypatch.setattr(balances, "post_json", post)
    out = balances.balances(settings)
    assert out["wellflow"] == {"ok": True, "balance": "12.34 USD"}
    assert out["closerouter"]["ok"] is False and out["closerouter"]["balance"].startswith("EMPTY")
    assert out["elevate"]["ok"] is None
    assert out["algrow"]["ok"] is False and "sk-secret" not in str(out)


def _report_ids(state) -> list[str]:
    return [ln.split(" | ")[0][2:] for ln in produce.report_path(state).read_text().splitlines()[6:]]


def test_a_video_whose_filing_failed_is_filed_on_resume(settings, tmp_path, stub, monkeypatch):
    q = _queue(tmp_path, ["a.md", "b.md"])
    bid = produce.start(settings, q).id
    real = produce.report_line

    def locked(item, *a):
        if item.project_id == "a":
            raise PermissionError("report is locked")
        return real(item, *a)
    monkeypatch.setattr(produce, "report_line", locked)
    state = produce.run(settings, bid, echo=False)
    assert [i.status for i in state.items] == ["done", "done"] and _report_ids(state) == ["b"]
    monkeypatch.setattr(produce, "report_line", real)
    for _ in range(2):  # the second resume files nothing twice
        state = produce.run(settings, bid, echo=False, resume=True)
        assert _report_ids(state) == ["b", "a"]
    assert sorted(p.name for p in (q / "done").iterdir()) == ["a.md", "b.md"]


def test_batches_from_before_the_filed_flag_get_no_second_row(settings, tmp_path, stub):
    q = _queue(tmp_path, ["a.md"])
    bid = produce.start(settings, q).id
    produce.run(settings, bid, echo=False)
    batch._set_item(settings, bid, 0, filed=None)
    assert _report_ids(produce.run(settings, bid, echo=False, resume=True)) == ["a"]


def test_cli_retry_failed_refiles_the_script(settings, tmp_path, stub, monkeypatch):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    q = _queue(tmp_path, ["a.md"])
    stub["a"] = {"fail": True}
    bid = produce.start(settings, q).id
    produce.run(settings, bid, echo=False)
    assert cli.main(["produce", "--resume", bid, "--retry-failed", "--quiet"]) == 1  # fails again: stays put
    assert [p.name for p in (q / "needs_review").iterdir()] == ["a.md"]
    stub.clear()
    assert cli.main(["produce", "--resume", bid, "--retry-failed", "--quiet"]) == 0
    assert [p.name for p in (q / "done").iterdir()] == ["a.md"] and not list((q / "needs_review").iterdir())


def test_batch_resume_keeps_the_review_gate(settings, tmp_path, stub, monkeypatch):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    q = _queue(tmp_path, ["noisy.md"])
    stub["noisy"] = {"audit": {**AUDIT, "noticeable": 80.0}}
    bid = produce.start(settings, q).id
    cli.main(["batch-resume", bid, "--quiet"])
    state = batch.load_batch(settings, bid)
    assert state.items[0].status == "needs_review" and (q / "needs_review" / "noisy.md").exists()
    assert _report_ids(state) == ["noisy"]


def test_review_needs_verdicts_for_most_frames(settings):
    item = batch.BatchItem(index=0, input="x.md", project_id="p", status="done")
    path = project_dir(settings, "p") / "audit" / "audit_summary.json"
    write_json(path, {**AUDIT, "tiles": 1, "failed_tiles": 99})
    assert produce.review(settings, item) == ["tile audit judged only 1 of 100 frames"]
    write_json(path, {**AUDIT, "tiles": 90, "failed_tiles": 10})
    assert produce.review(settings, item) == []
