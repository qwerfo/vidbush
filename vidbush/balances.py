"""`python -m vidbush balances`: what is left on each paid provider before a batch. Keys are never printed.

Wellflow GET /v1/balance (balance_cents), Elevate GET /v2/media/usage, Algrow GET /api/credits, and for
CloseRouter, which has no balance call, one chat request of one token: 402 insufficient_balance means empty.
"""
from __future__ import annotations

from typing import Any, Callable

from .config import Settings
from .providers.http import get_json, post_json

TIMEOUT_S = 60.0


def _wellflow(base: str, key: str) -> str:
    data = get_json(f"{base}/balance", headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT_S)
    return f"{data['balance_cents'] / 100:.2f} USD"


def _closerouter(base: str, key: str) -> str:
    post_json(f"{base}/chat/completions", {"model": "google/gemini-3.8-flash", "max_tokens": 1,
                                           "messages": [{"role": "user", "content": "ok"}]},
              {"Authorization": f"Bearer {key}"}, timeout=TIMEOUT_S)
    return "has credit (a one token call went through)"


def _elevate(base: str, key: str) -> str:
    data = get_json(f"{base}/v2/media/usage", headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT_S)
    return str(data.get("data", data) if isinstance(data, dict) else data)[:300]


def _algrow(base: str, key: str) -> str:
    data = get_json(f"{base}/api/credits", headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT_S)
    return f"{((data or {}).get('credits') or {}).get('remaining', data)} credits left"


# name: (key env, base url env, default base url, check)
PROVIDERS: dict[str, tuple[str, str, str, Callable[[str, str], str]]] = {
    "wellflow": ("WELLFLOW_API_KEY", "WELLFLOW_BASE_URL", "https://api.wellflow.dev/v1", _wellflow),
    "closerouter": ("CLOSEROUTER_API_KEY", "CLOSEROUTER_BASE_URL", "https://api.closerouter.dev/v1", _closerouter),
    "elevate": ("ELEVATE_API_KEY", "ELEVATE_BASE_URL", "https://public-api.elevate.uno", _elevate),
    "algrow": ("ALGROW_API_KEY", "ALGROW_BASE_URL", "https://api.algrow.online", _algrow),
}


def _base_key(settings: Settings, name: str) -> tuple[str, str]:
    key_env, base_env, default, _ = PROVIDERS[name]
    return (settings.key(base_env) or default).rstrip("/"), settings.key(key_env)


def wellflow_usd(settings: Settings) -> float:
    """Wellflow's balance in USD (raises when it cannot be read)."""
    base, key = _base_key(settings, "wellflow")
    return float(get_json(f"{base}/balance", headers={"Authorization": f"Bearer {key}"},
                          timeout=TIMEOUT_S)["balance_cents"]) / 100


def elevate_image_hour(settings: Settings) -> tuple[float, float]:
    """(image credits used this hour on the Elevate key, epoch seconds when the hour resets)."""
    from datetime import datetime
    base, key = _base_key(settings, "elevate")
    data = get_json(f"{base}/v2/media/usage", headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT_S)
    hourly = (((data or {}).get("data", data) or {}).get("image") or {}).get("hourly") or {}
    try:
        at = datetime.fromisoformat(str(hourly.get("resets_at") or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        at = 0.0
    return float(hourly.get("credits_used") or 0), at


# provider name in seats.yaml -> USD balance reader, for options.stop_below_usd
USD_BALANCE: dict[str, Callable[[Settings], float]] = {"wellflow": wellflow_usd}


def balances(settings: Settings) -> dict[str, dict[str, Any]]:
    """{provider: {ok, balance}}; ok None = no key set. Error text is cut and never holds the key."""
    out: dict[str, dict[str, Any]] = {}
    for name, (key_env, base_env, default, check) in PROVIDERS.items():
        key = settings.key(key_env)
        if not key:
            out[name] = {"ok": None, "balance": f"no key: {key_env} is empty in .env.local"}
            continue
        try:
            out[name] = {"ok": True, "balance": check((settings.key(base_env) or default).rstrip("/"), key)}
        except Exception as e:  # noqa: BLE001 - one provider down never hides the others
            text = f"{type(e).__name__}: {e}".replace(key, "***")[:300]
            empty = "402" in text or "insufficient_balance" in text
            out[name] = {"ok": False, "balance": ("EMPTY: " if empty else "") + text}
    return out
