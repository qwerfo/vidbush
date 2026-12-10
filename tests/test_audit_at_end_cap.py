"""The tile audit at the end of a run is paid work: it does not start once the project's cost cap is reached."""
from types import SimpleNamespace

from vidbush.jobs import stages
from vidbush.util import NullLogger


def _ctx(total: float, cap):
    return SimpleNamespace(seats=SimpleNamespace(cost_cap=cap), tracker=SimpleNamespace(total_usd=total),
                           log=NullLogger(), settings=None, root="unused")


def test_no_audit_once_the_cap_is_reached(monkeypatch):
    asked: list = []
    monkeypatch.setattr("vidbush.audit.cli.cmd_audit", lambda *a, **k: asked.append(1) or 1)
    assert stages.audit_at_end(None, _ctx(4.0, 4.0)) == [] and asked == []


def test_the_audit_still_runs_under_the_cap_and_with_no_cap(monkeypatch):
    asked: list = []
    monkeypatch.setattr("vidbush.audit.cli.cmd_audit", lambda *a, **k: asked.append(1) or 1)
    stages.audit_at_end(None, _ctx(1.0, 4.0))
    stages.audit_at_end(None, _ctx(9.0, None))
    assert len(asked) == 2
