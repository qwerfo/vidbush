"""The tile audit at the end of a run is paid work: it counts in the project's cost and stops at its cap, and the
finished video's frame check is not paid a second time for it."""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from vidbush.audit import auditor, cli
from vidbush.jobs import stages
from vidbush.judge import qa
from vidbush.models import CostEntry, ShotList
from vidbush.util import NullLogger, read_json, write_json


def _ctx(total: float, cap):
    return SimpleNamespace(seats=SimpleNamespace(cost_cap=cap), tracker=SimpleNamespace(total_usd=total),
                           log=NullLogger(), settings=None, root="unused")


def test_no_audit_once_the_cap_is_reached(monkeypatch):
    asked: list = []
    monkeypatch.setattr("vidbush.audit.cli.cmd_audit", lambda *a, **k: asked.append(1) or 1)
    assert stages.audit_at_end(_ctx(4.0, 4.0)) == [] and asked == []


def test_the_audit_still_runs_under_the_cap_and_with_no_cap(monkeypatch):
    asked: list = []
    monkeypatch.setattr("vidbush.audit.cli.cmd_audit", lambda *a, **k: asked.append(1) or 1)
    stages.audit_at_end(_ctx(1.0, 4.0))
    stages.audit_at_end(_ctx(9.0, None))
    assert len(asked) == 2


GOOD = {"kind": "real_footage", "match": "on_words", "noticeable": False, "shows": "a harbour"}


@pytest.fixture
def film(make_ctx, monkeypatch):
    """A finished film whose auditor seat costs 0.10 USD a tile, five tiles long."""
    ctx = make_ctx()
    (ctx.root / "final.mp4").write_bytes(b"v")
    write_json(ctx.work / "narration.json", {"words": [{"text": "Alaska", "start": 0.0, "end": 9.0}]})
    write_json(ctx.root / "qa_report.json", qa.make_report(ShotList(project_id="t1", duration=1.0, shots=[]), ctx, 70.0,
                                                           {}, 1.0, 1.0, []))
    ctx.tracker.add(CostEntry(role="vision", provider="a", model="m", stage="packaging", cost_usd=1.0))

    one = threading.Lock()

    def tile(system, user, image):
        with one:  # on a busy machine all five workers can pass the check before the first has paid
            ctx.seats.check_cap("auditor", "audit")
            ctx.tracker.add(CostEntry(role="auditor", provider="a", model="m", stage="audit", cost_usd=0.1))
        return dict(GOOD)
    monkeypatch.setattr(auditor, "seats_vision", lambda seats: tile)
    monkeypatch.setattr(auditor, "extract_frame", lambda v, t, out, width=640: out.write_bytes(b"j") and out)
    monkeypatch.setattr("vidbush.util.media_duration", lambda v: 10.0)
    monkeypatch.setattr(qa, "build_qa", lambda *a: pytest.fail("the frame check is paid again"))
    return ctx


def test_audit_spend_is_the_projects_and_the_report_gets_the_numbers_without_a_second_frame_check(film):
    outs = stages.audit_at_end(film)
    assert outs == [str(film.root / "audit" / "audit.md")] and Path(outs[0]).exists()
    assert film.tracker.total_usd == pytest.approx(1.5)
    assert not (film.root / "audit" / cli.COST_FILE).exists()
    assert json.loads((film.root / "audit" / "audit_summary.json").read_text())["cost_usd"] == pytest.approx(0.5)
    assert read_json(film.root / "qa_report.json")["audit"]["real_share"] == 100.0
    assert "| Real footage, stills, documents | 100 |" in (film.root / "qa_report.md").read_text(encoding="utf-8")


def test_a_cap_reached_inside_the_audit_ends_it_and_not_the_film(film):
    film.seats.cost_cap = 1.15
    assert stages.audit_at_end(film) == []  # no exception: packaging of a finished film goes on
    assert 1.15 <= film.tracker.total_usd < 1.5
    assert read_json(film.root / "qa_report.json")["audit"] == {}


def test_numbers_of_an_earlier_render_never_open_the_report_of_a_new_one(film):
    stages.audit_at_end(film)
    assert qa.load_audit(film.root)["real_share"] == 100.0
    (film.root / "final.mp4").write_bytes(b"a new render")
    assert qa.load_audit(film.root) == {}
    film.seats.cost_cap = film.tracker.total_usd + 0.05  # the new audit starts and meets the cap
    assert stages.audit_at_end(film) == [] and qa.load_audit(film.root) == {}
