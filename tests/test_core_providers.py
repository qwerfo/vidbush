"""Provider layer contract: retries, fallback per request, down marking, cost records, mock mode."""
from __future__ import annotations

from pathlib import Path

import pytest

from vidbush.models import VoiceConfig
from vidbush.providers import base
from vidbush.providers.base import (CallResult, CostTracker, ProviderClient, ProviderError, ProviderSpec,
                                    RefusalError, TransportError)
from vidbush.providers.llm import parse_json_loose
from vidbush.providers.seats import Seats


def _spec(name: str) -> ProviderSpec:
    return ProviderSpec(name=name, type="openai_compat", model="m", base_url="http://x", api_key="k")


@pytest.fixture(autouse=True)
def _clean_health():
    base.HEALTH._down.clear()
    yield
    base.HEALTH._down.clear()


def test_transport_retries_then_falls_back():
    tracker = CostTracker("p")
    client = ProviderClient(tracker, sleep=lambda s: None)
    calls = {"a": 0, "b": 0}

    def fn(spec):
        calls[spec.name] += 1
        if spec.name == "a":
            raise TransportError("boom")
        return CallResult(value="ok", provider=spec, mock=False, cost_usd=0.01)

    res = client.call("writer", "script", [_spec("a"), _spec("b")], fn)
    assert res.value == "ok" and res.provider.name == "b"
    assert calls["a"] == 3 and calls["b"] == 1
    assert base.HEALTH.is_down("a:m")
    assert tracker.report.total_usd == pytest.approx(0.01)
    assert len(tracker.report.entries) == 4


def test_refusal_falls_back_without_retry_and_does_not_mark_down():
    client = ProviderClient(CostTracker("p"), sleep=lambda s: None)
    calls = {"a": 0}

    def fn(spec):
        if spec.name == "a":
            calls["a"] += 1
            raise RefusalError("content policy")
        return CallResult(value=1, provider=spec, mock=False)

    assert client.call("image", "visuals", [_spec("a"), _spec("b")], fn).value == 1
    assert calls["a"] == 1
    assert not base.HEALTH.is_down("a:m")


def test_down_provider_is_skipped_until_probe_window(monkeypatch):
    base.HEALTH.mark_down("a:m")
    client = ProviderClient(CostTracker("p"), sleep=lambda s: None)
    used = []

    def fn(spec):
        used.append(spec.name)
        return CallResult(value=1, provider=spec, mock=False)

    client.call("writer", "s", [_spec("a"), _spec("b")], fn)
    assert used == ["b"]
    base.HEALTH._down["a:m"] -= base.PROBE_INTERVAL_S + 1
    used.clear()
    client.call("writer", "s", [_spec("a"), _spec("b")], fn)
    assert used == ["a"] and not base.HEALTH.is_down("a:m")


def test_all_fail_raises():
    client = ProviderClient(CostTracker("p"), sleep=lambda s: None)
    with pytest.raises(ProviderError):
        client.call("x", "s", [_spec("a")], lambda spec: (_ for _ in ()).throw(RefusalError("no")))


def test_parse_json_loose():
    assert parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_loose('Here you go: {"a": [1,2]} thanks') == {"a": [1, 2]}
    assert parse_json_loose("nope") is None


def test_seats_mock_mode(settings, tmp_path: Path):
    tracker = CostTracker("p", tmp_path / "cost.json")
    seats = Seats(settings, tracker, fixture_key="the_panama_canal")
    assert seats.status()["writer"]["real"] is False
    img, is_mock = seats.image("A steam shovel in the Culebra Cut, 1913", tmp_path / "a.png", "visuals")
    assert is_mock and img.exists()
    score = seats.vision_json("judge", "judge", "sys", "prompt", [str(img)], "judge", intent="steam shovel")
    assert 0 <= score["score"] <= 100 and score["_mock"] is True
    audio, words, mock, engine = seats.tts("Hello there, this is a test of narration.", VoiceConfig(), tmp_path / "n.wav", "narration")
    assert mock and audio.exists() and len(words) == 8
    assert words[0]["start"] < words[-1]["end"]
    assert tracker.report.mock_calls >= 3
    assert (tmp_path / "cost.json").exists()


def _image_env(settings):
    settings.offline = False
    settings.env.update({"IMAGE_BASE_URL": "http://a", "IMAGE_API_KEY": "k", "IMAGE_MODEL": "img-a",
                         "IMAGE_FALLBACK_BASE_URL": "http://b", "IMAGE_FALLBACK_API_KEY": "k",
                         "IMAGE_FALLBACK_MODEL": "img-b"})


def test_image_refusal_moves_only_that_request(settings, tmp_path, monkeypatch):
    _image_env(settings)
    seats = Seats(settings, CostTracker("p"))
    from vidbush.providers import image as image_mod
    order = []

    def fake(spec, prompt, out_path, cost, **kw):
        order.append(spec.name)
        if spec.name == "image_primary" and prompt == "bad":
            raise RefusalError("content policy")
        out_path.write_bytes(b"x")
        return CallResult(value=out_path, provider=spec, mock=False, cost_usd=0.02)

    monkeypatch.setattr(image_mod, "generate", fake)
    seats.client.sleep = lambda s: None
    for i, prompt in enumerate(["bad", "ok", "ok"]):
        seats.image(prompt, tmp_path / f"{i}.png", "visuals")
    assert order == ["image_primary", "image_fallback", "image_primary", "image_primary"]


def test_image_down_primary_is_probed_back(settings, tmp_path, monkeypatch):
    _image_env(settings)
    seats = Seats(settings, CostTracker("p"))
    from vidbush.providers import image as image_mod
    order = []
    state = {"down": True}

    def fake(spec, prompt, out_path, cost, **kw):
        order.append(spec.name)
        if spec.name == "image_primary" and state["down"]:
            raise TransportError("down")
        out_path.write_bytes(b"x")
        return CallResult(value=out_path, provider=spec, mock=False, cost_usd=0.02)

    monkeypatch.setattr(image_mod, "generate", fake)
    seats.client.sleep = lambda s: None
    seats.image("p", tmp_path / "1.png", "visuals")
    order.clear()
    seats.image("p", tmp_path / "2.png", "visuals")
    assert order == ["image_fallback"]
    state["down"] = False
    base.HEALTH._down["image_primary:img-a"] -= base.PROBE_INTERVAL_S + 1
    order.clear()
    seats.image("p", tmp_path / "3.png", "visuals")
    assert order == ["image_primary"]


def test_cost_report_warns_when_one_provider_charges_over_five_times_another():
    from vidbush.models import CostEntry
    from vidbush.providers.base import CostTracker

    class Log:
        def __init__(self):
            self.seen = []

        def warn(self, msg, **kw):
            self.seen.append((msg, kw))

    t = CostTracker("p")
    t.log = Log()
    e = dict(role="vision", model="gemini-x", unit_kind="tokens")
    t.add(CostEntry(provider="cheap", cost_usd=0.01, units=10000, **e))
    t.add(CostEntry(provider="dear", cost_usd=0.37, units=10000, **e))
    t.add(CostEntry(provider="sub", cost_usd=0.0, units=10000, **e))  # subscription: no price, no warning
    t.add(CostEntry(role="image", provider="a", model="img", unit_kind="images", cost_usd=0.01, units=1))
    t.add(CostEntry(role="image", provider="b", model="img", unit_kind="images", cost_usd=0.04, units=1))
    # an earlier run of the project, stored in the same report: not this run's warning
    t.add(CostEntry(ts=t.started - 3600, role="image", provider="c", model="img", unit_kind="images",
                    cost_usd=9.0, units=1))
    rep = t.finalize(1.0)
    assert len(rep.warnings) == 1 and "dear charged 37.0 times cheap per token for model gemini-x" in rep.warnings[0]
    assert t.log.seen[0][0] == "provider price gap"


def test_deadline_is_retried_once_then_marks_down():
    calls = []

    def fn(spec):
        calls.append(spec.name)
        raise base.DeadlineError("stream not finished within 600 s")

    with pytest.raises(ProviderError):
        ProviderClient(CostTracker("p"), sleep=lambda s: None).call("writer", "s", [_spec("a")], fn)
    assert calls == ["a", "a"] and base.HEALTH.is_held("a:m")


@pytest.mark.parametrize("exc,refused", [
    (RefusalError("no content in response"), True), (base.SeatUnavailable("http 401"), False),
    (TransportError("boom"), False), (base.RateLimitError("http 429"), False)])
def test_exhausted_error_says_whether_a_provider_refused_the_request(exc, refused):
    def fn(spec):
        raise exc

    with pytest.raises(ProviderError) as e:
        ProviderClient(CostTracker("p"), sleep=lambda s: None).call("judge", "judge", [_spec("a")], fn)
    assert e.value.refused is refused


def test_paid_reply_survives_an_unwritable_cost_report(tmp_path, monkeypatch):
    def locked(path, data):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(base, "write_json", locked)
    tracker = CostTracker("p", tmp_path / "cost_report.json")
    res = ProviderClient(tracker).call("writer", "s", [_spec("a")], lambda spec: CallResult(
        value="paid", provider=spec, mock=False, cost_usd=1.0))
    assert res.value == "paid" and tracker.total_usd == 1.0
    with pytest.raises(PermissionError):
        tracker.finalize(1.0)


@pytest.mark.parametrize("text", ["", '{"project_id": "p", "total_usd": 4.9, "entr'])
def test_damaged_cost_report_is_kept_and_stops_the_run(tmp_path, text):
    path = tmp_path / "cost_report.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(RuntimeError, match="corrupt-"):
        CostTracker("p", path)
    assert [p.read_text(encoding="utf-8") for p in tmp_path.glob("cost_report.corrupt-*.json")] == [text]
    assert CostTracker("p", path).total_usd == 0.0


def test_locked_cost_report_is_read_again(tmp_path, monkeypatch):
    path = tmp_path / "cost_report.json"
    path.write_text('{"project_id": "p", "total_usd": 4.9}', encoding="utf-8")
    real, tries = Path.read_text, []

    def read(self, *a, **k):
        tries.append(1)
        if len(tries) == 1:
            raise PermissionError(13, "in use")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(base.time, "sleep", lambda s: None)
    assert CostTracker("p", path).total_usd == 4.9
