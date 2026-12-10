"""Every OpenLux request takes the cheapest route (Adam, 2026-11-20): the model name sent upstream ends in
":floor". Set once on the provider in config/seats.yaml (options.model_suffix), added by the client. An OpenLux
entry without a booked price is refused before sending (options.require_price), so no call is booked as free."""
from __future__ import annotations

from typing import Any

import pytest

from test_seat_policy import Log, live  # noqa: F401  live is a fixture
from vidbush.providers import llm as llm_mod
from vidbush.providers import seats as seats_mod
from vidbush.providers.base import CostTracker, ProviderSpec, SeatUnavailable


def _spec(model: str, **options: Any) -> ProviderSpec:
    return ProviderSpec(name="openlux", type="openai_compat", model=model, base_url="https://api.openlux.ai/v1",
                        api_key="k", options=options)


def test_request_model_adds_the_suffix_once() -> None:
    assert llm_mod.request_model(_spec("grok-4.7", model_suffix=":floor")) == "grok-4.7:floor"
    assert llm_mod.request_model(_spec("grok-4.7:floor", model_suffix=":floor")) == "grok-4.7:floor"
    assert llm_mod.request_model(_spec("grok-4.7")) == "grok-4.7"


@pytest.mark.parametrize("stream", [True, False])
def test_no_openlux_request_goes_out_without_floor(live, monkeypatch, stream) -> None:  # noqa: F811
    settings, _ = live
    sent: list[dict[str, Any]] = []

    def fake_post(url, body, headers=None, timeout=0, **kw):
        sent.append(body)
        return {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}
    monkeypatch.setattr(llm_mod, "post_stream", fake_post)
    monkeypatch.setattr(llm_mod, "post_json", fake_post)
    s = seats_mod.Seats(settings, CostTracker("p"), Log())
    found = priced = 0
    for role in seats_mod.LLM_ROLES | seats_mod.VISION_ROLES:
        for spec in s.providers_for(role):
            if "openlux" not in spec.base_url:
                continue
            found += 1
            spec.options["stream"] = stream
            sent.clear()
            assert spec.options.get("require_price") is True
            if not spec.options.get("price_per_mtok"):  # unpriced (gemini today): refused before sending
                with pytest.raises(SeatUnavailable):
                    seats_mod.chat_fn(spec)(spec, "sys", "user", want_json=True, temperature=0.0, timeout=5)
                assert not sent
                continue
            priced += 1
            res = seats_mod.chat_fn(spec)(spec, "sys", "user", want_json=True, temperature=0.0, timeout=5)
            assert sent and all(b["model"].endswith(":floor") for b in sent), (role, sent)
            assert not spec.model.endswith(":floor")  # prices and quirks key on the bare id
            assert res.cost_usd > 0  # never booked as free
    assert found >= 6 and priced >= 3  # director, researcher, editor priced; judge, vision, cheap_classifier
