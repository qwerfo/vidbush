"""Production 2 provider rules: a pair serves a role only after the live probe; passing pairs cheapest first;
a Gemini role takes another model only once calibrated; Wellflow stops under its balance floor; a sentence
declining to choose is the answer "none"; Elevate images wait under the hourly credit limit."""
from __future__ import annotations

import os
import time
from typing import Any

import pytest

from test_seat_policy import Log, live  # noqa: F401  fixture
from vidbush.providers import llm, pair_probe
from vidbush.providers import seats as seats_mod
from vidbush.providers.base import CallResult, CostTracker, SeatUnavailable


def _entry(passed: bool = True, picture: bool = True, price: Any = 1.0, **kw: Any) -> dict[str, Any]:
    checks = {"system_only": passed, "long_input_end": passed, **({"picture": picture} if picture is not None else {})}
    return {"passed": passed, "checks": checks, "usd_per_mtok": price, "at": time.time(), **kw}


@pytest.fixture
def gated(live, monkeypatch, tmp_path):  # noqa: F811
    settings, _ = live
    settings.seats = {**settings.seats, "probe_gate": True}
    path = tmp_path / "live_probe" / "pairs.json"
    monkeypatch.setattr(pair_probe, "gate_path", lambda s: path)

    def write(pairs: dict[str, dict[str, Any]]) -> seats_mod.Seats:
        for key, e in pairs.items():
            pair_probe.save_entry(path, key, e)
        return seats_mod.Seats(settings, CostTracker("p"), Log())
    return write


def test_a_pair_never_probed_or_failed_serves_no_role(gated) -> None:
    s = gated({"openlux|claude-sonnet-5-5": _entry(passed=False, error="system_only: wrong answer")})
    assert s.providers_for("director") == []
    assert [p.name for p in s.providers_for("director", gated=False)] == ["closerouter", "openlux", "anthropic_direct"]


def test_passing_pairs_are_tried_cheapest_measured_first(gated) -> None:
    s = gated({"openlux|claude-sonnet-5-5": _entry(price=2.5), "anthropic_direct|claude-sonnet-5-5": _entry(price=2.0),
               "closerouter|claude-sonnet-5-5": _entry(price=None)})
    assert [p.name for p in s.providers_for("director")] == ["anthropic_direct", "openlux", "closerouter"]


def test_a_vision_role_needs_the_picture_check(gated) -> None:
    s = gated({"anthropic_direct|claude-sonnet-5-5": _entry(picture=None)})
    assert [p.name for p in s.providers_for("director")] == ["anthropic_direct"]
    assert s.providers_for("auditor") == []


def test_a_gemini_role_takes_another_model_only_once_calibrated(gated, monkeypatch) -> None:
    roles = dict(gated({}).settings.seats["roles"])
    roles["judge"] = [{"provider": "anthropic_direct", "model": "claude-sonnet-5-5"},
                      {"provider": "wellflow", "model": "gemini-3.8-flash"}]
    s = gated({"anthropic_direct|claude-sonnet-5-5": _entry(price=0.1), "wellflow|gemini-3-8-flash": _entry(price=0.3)})
    s.settings.seats = {**s.settings.seats, "roles": roles}
    assert [p.model for p in s.providers_for("judge")] == ["gemini-3.8-flash"]
    s = gated({"anthropic_direct|claude-sonnet-5-5": _entry(price=0.1, calibrated=True)})
    s.settings.seats = {**s.settings.seats, "roles": roles}
    assert [p.model for p in s.providers_for("judge")] == ["claude-sonnet-5-5", "gemini-3.8-flash"]


def test_a_pair_down_for_balance_is_probed_again_after_the_retry_time(gated, monkeypatch) -> None:
    old = _entry(passed=False, error="system_only: SeatUnavailable: http 402 insufficient_balance")
    old["at"] = time.time() - pair_probe.RETRY_S - 1
    s = gated({"closerouter|gemini-3-8-flash": old})
    probed: list[str] = []

    def probe(spec: Any, vision: bool, image: Any, balance: Any = None, timeout: float = 300) -> dict[str, Any]:
        assert timeout <= 60  # a provider that hangs must not hold up a film
        probed.append(spec.name)
        return {**_entry(price=0.2), "provider": spec.name, "model": spec.model, "booked_usd": 0.004}
    monkeypatch.setattr(pair_probe, "probe_pair", probe)
    assert [p.name for p in s.providers_for("judge")] == ["closerouter"]
    assert probed == ["closerouter"] and s.tracker.total_usd == pytest.approx(0.004)
    assert [p.name for p in s.providers_for("judge")] == ["closerouter"] and probed == ["closerouter"]  # saved


def test_a_probe_saved_within_one_tick_of_the_file_clock_is_still_seen(gated, monkeypatch) -> None:
    save = pair_probe.save_entry

    def same_tick(path: Any, key: str, entry: dict[str, Any]) -> None:
        save(path, key, entry)
        os.utime(path, (1_000_000_000, 1_000_000_000))
    monkeypatch.setattr(pair_probe, "save_entry", same_tick)
    old = _entry(passed=False, error="system_only: SeatUnavailable: http 402 insufficient_balance")
    s = gated({"closerouter|gemini-3-8-flash": {**old, "at": time.time() - pair_probe.RETRY_S - 1}})
    probed: list[str] = []
    monkeypatch.setattr(pair_probe, "probe_pair", lambda spec, *a, **k: probed.append(spec.name) or _entry(price=0.2))
    for _ in range(2):
        assert [p.name for p in s.providers_for("judge")] == ["closerouter"]
    assert probed == ["closerouter"]


def test_a_pair_that_gives_no_answer_when_looked_at_again_is_still_tried_later(gated, monkeypatch) -> None:
    old = _entry(passed=False, error="system_only: SeatUnavailable: http 402 insufficient_balance")
    s = gated({"closerouter|gemini-3-8-flash": {**old, "at": time.time() - pair_probe.RETRY_S - 1}})
    monkeypatch.setattr(pair_probe, "probe_pair", lambda *a, **k: _entry(passed=False, error="system_only: DeadlineError"))
    assert s.providers_for("judge") == []
    entry = s.gate()["closerouter|gemini-3-8-flash"]
    assert "DeadlineError" in entry["error"] and pair_probe.balance_failure(entry)


def test_wellflow_is_not_used_under_its_balance_floor(gated, monkeypatch) -> None:
    s = gated({"wellflow|gemini-3-8-flash": _entry(price=0.2)})
    spec = s.providers_for("judge")[0]
    assert spec.options["stop_below_usd"] == 0.30
    from vidbush import balances
    monkeypatch.setitem(balances.USD_BALANCE, "wellflow", lambda settings: 0.31)
    s.check_balance_floor(spec)
    s._balances.clear()
    monkeypatch.setitem(balances.USD_BALANCE, "wellflow", lambda settings: 0.29)
    with pytest.raises(SeatUnavailable):
        s.check_balance_floor(spec)


def test_probe_pair_stops_at_the_first_failed_check_and_prices_from_the_balance_drop(tmp_path) -> None:
    spec = seats_mod.ProviderSpec("wellflow", "openai_compat", "gemini-3.8-flash", "u", "k", {})
    answers = iter([{"ok": True, "code": pair_probe.CODE}, {"marker": pair_probe.MARKER},
                    {"shape": "circle", "color": "red"}])
    bal = iter([1.50, 1.48])

    def chat(spec: Any, system: str, user: Any, **kw: Any) -> CallResult:
        return CallResult(value=next(answers), provider=spec, mock=False, cost_usd=0.001, units=10_000.0)
    e = pair_probe.probe_pair(spec, True, pair_probe._red_circle(tmp_path / "c.png"), lambda: next(bal), chat)
    assert e["passed"] and e["usd_per_mtok"] == pytest.approx(0.02 / 30_000 * 1e6, abs=1e-3) and e["price_source"] == "balance drop"
    wrong = iter([{"ok": True}])
    e = pair_probe.probe_pair(spec, True, tmp_path / "c.png", None,
                              lambda *a, **k: CallResult(value=next(wrong), provider=spec, mock=False))
    assert not e["passed"] and list(e["checks"]) == ["system_only"]  # no money spent on the rest


def test_a_sentence_declining_to_choose_is_the_answer_none() -> None:
    spec = seats_mod.ProviderSpec("wellflow", "openai_compat", "m", "u", "k", {})
    res = llm._build(spec, "I can't reliably say which frames show the small boat. Rather than guess at numbers, "
                           "I will leave it.", True, 10, 0.001)
    assert res.value["none"] is True and "small boat" in res.value["declined"]
    from vidbush.source import segment
    assert segment.pick(res.value, 12) is None
    with pytest.raises(llm.RefusalError):  # a refusal on policy grounds is still a refusal
        llm._build(spec, "I can't help with that request because of the content policy.", True, 10, 0.0)


def test_elevate_images_wait_under_the_hourly_credit_limit(gated, monkeypatch) -> None:
    s = gated({})
    spec = s.providers_for("image")[0]
    assert spec.options["max_credits_per_hour"] == 290
    reads = iter([(288.0, time.time() + 30), (100.0, time.time() + 3600)])
    slept: list[float] = []
    monkeypatch.setattr("vidbush.balances.elevate_image_hour", lambda settings: next(reads))
    monkeypatch.setattr(seats_mod.time, "sleep", lambda s_: slept.append(s_))
    s._image_hour_wait(spec)
    assert len(slept) == 1 and 10 <= slept[0] <= 120


def test_a_role_with_no_passing_pair_fails_and_never_mocks(gated) -> None:
    s = gated({"wellflow|gemini-3-8-flash": _entry(passed=False, error="picture: wrong answer")})
    assert not s.settings.allow_mock_fallback
    with pytest.raises(seats_mod.ProviderError, match="no configured pair has passed"):
        s.vision_json("judge", "judge", "sys", "prompt", [], "judge")
    assert not s.mock_roles


def test_a_gate_file_read_mid_replace_keeps_the_last_good_read(gated, monkeypatch) -> None:
    s = gated({"wellflow|gemini-3-8-flash": _entry(price=0.2)})
    assert [p.name for p in s.providers_for("judge")] == ["wellflow"]
    path = pair_probe.gate_path(s.settings)
    path.write_text("{", encoding="utf-8")  # half written
    assert [p.name for p in s.providers_for("judge")] == ["wellflow"]
