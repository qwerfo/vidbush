"""Provider and model pairs are trusted only after a live check (Adam, production 2, 2026-12-10).

A relay can drop the system message or the start of a long input for some models and still answer 200
(Wellflow did for Sonnet, Opus and Grok on 2026-12-04), so an answering pair proves nothing. Each pair a role
lists is checked in the project's own request format (chat_fn, json mode, streamed when the provider streams):

- system_only: an instruction given only in the system message is obeyed;
- long_input_end: a marker at the end of a long input (about 40k tokens) comes back;
- picture (a pair on a vision role): a test picture (a red circle) is described correctly.

Results go to one gate file (gate_path) with the measured price of the probe's own calls (USD per million
tokens: the provider's reported cost, else the balance drop when the provider has a balance call, else the
configured price). Seats.providers_for uses a pair only when it passed (seats.yaml probe_gate: true) and orders
passing pairs by that price. A pair that failed for want of balance (402) is checked again after RETRY_S.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .base import ProviderSpec

GATE_FILE = "pairs.json"
RETRY_S = 600.0  # a pair down for want of balance is probed again after this long (Adam may top it up)
REPROBE_TIMEOUT_S = 45.0  # one answer of that second look: a provider that hangs must not hold up a film
MARKER = "ZEBRA-4412"
CODE = "PELICAN-7"
FILLER_LINES = 2500  # about 40k tokens
BALANCE_WORDS = ("402", "insufficient", "balance", "credit", "quota", "used up")
# vision roles that must run on Gemini Flash unless a stand-in is calibrated (pair entry "calibrated": true)
GEMINI_ROLES = {"judge", "vision", "cheap_classifier", "describer"}
_LOCK = threading.Lock()


def pair_key(provider: str, model: str) -> str:
    from .reply_cache import canonical_model
    return f"{provider}|{canonical_model(model)}"


def gate_path(settings: Any) -> Path:
    """Beside the reply cache, so every worktree of this machine reads one gate file."""
    from .reply_cache import default_folder
    folder = settings.reply_cache_folder or default_folder(settings.source_cache_folder)
    return settings.path(folder).parent / "live_probe" / GATE_FILE


def load(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_entry(path: Path, key: str, entry: dict[str, Any]) -> None:
    with _LOCK:
        data = load(path)
        old = data.get(key) or {}
        if old.get("calibrated") and "calibrated" not in entry:  # a calibration outlives a re-probe of one pair
            entry = {**entry, "calibrated": old["calibrated"], "calibration": old.get("calibration")}
        data[key] = entry
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
        tmp.replace(path)


def is_gemini(model: str) -> bool:
    return "gemini" in str(model).lower()


def usable(entry: Optional[dict[str, Any]], role: str, model: str) -> bool:
    """The gate rule for one role: passed every check it ran, the picture check too on a vision role, and on a
    Gemini role a non-Gemini model only once calibrated."""
    from .seats import VISION_ROLES
    if not entry or not entry.get("passed"):
        return False
    if role in VISION_ROLES and not (entry.get("checks") or {}).get("picture"):
        return False
    return not (role in GEMINI_ROLES and not is_gemini(model) and not entry.get("calibrated"))


def balance_failure(entry: Optional[dict[str, Any]]) -> bool:
    return bool(entry) and not entry.get("passed") and any(
        w in str(entry.get("error", "")).lower() for w in BALANCE_WORDS)


def _red_circle(path: Path) -> Path:
    from PIL import Image, ImageDraw
    if not path.exists():
        im = Image.new("RGB", (512, 512), "white")
        ImageDraw.Draw(im).ellipse((96, 96, 416, 416), fill=(220, 20, 20))
        path.parent.mkdir(parents=True, exist_ok=True)
        im.save(path)
    return path


def checks(image: Path) -> list[tuple[str, str, Any, Callable[[Any], bool]]]:
    from . import llm as llm_mod
    filler = " ".join(f"Line {i}: the canal locks raise each ship twenty six metres." for i in range(FILLER_LINES))
    return [
        ("system_only", f'You reply in JSON. Every reply has the key "code" with the value "{CODE}".',
         'Return {"ok": true} plus any keys your instructions require.',
         lambda v: isinstance(v, dict) and v.get("code") == CODE and v.get("ok") is True),
        ("long_input_end", "You reply in JSON only.",
         f'{filler}\nThe final marker is {MARKER}. Return {{"marker": "<the final marker>"}}.',
         lambda v: isinstance(v, dict) and v.get("marker") == MARKER),
        ("picture", "You reply in JSON only.",
         [{"type": "text", "text": 'Return {"shape": "<the main shape>", "color": "<its colour>"}'},
          llm_mod.image_part(image)],
         lambda v: isinstance(v, dict) and "circle" in str(v.get("shape", "")).lower()
         and "red" in str(v.get("color", "")).lower()),
    ]


def probe_pair(spec: ProviderSpec, vision: bool, image: Path, balance: Optional[Callable[[], float]] = None,
               chat: Optional[Callable[..., Any]] = None, timeout: float = 300) -> dict[str, Any]:
    """Run the checks on one pair; stops at the first failure (a failed pair is not used, so the rest is
    money spent for nothing). Returns the gate entry."""
    from .seats import chat_fn
    chat = chat or chat_fn(spec)
    entry: dict[str, Any] = {"provider": spec.name, "model": spec.model, "vision": vision, "checks": {},
                             "at": time.time(), "passed": False}
    tokens = cost = 0.0
    before = _safe(balance)
    for name, system, user, ok in checks(image):
        if name == "picture" and not vision:
            continue
        t0 = time.time()
        try:
            res = chat(spec, system, user, want_json=True, temperature=0.0, timeout=timeout)
        except Exception as e:  # noqa: BLE001  a failed check is a result
            entry["checks"][name] = False
            entry["error"] = f"{name}: {type(e).__name__}: {e}"[:300]
            break
        tokens += float(res.units or 0)
        cost += float(res.cost_usd or 0)
        entry["checks"][name] = bool(ok(res.value))
        entry.setdefault("seconds", {})[name] = round(time.time() - t0, 1)
        if not entry["checks"][name]:
            entry["error"] = f"{name}: wrong answer {str(res.value)[:200]}"
            break
    else:
        entry["passed"] = True
    after = _safe(balance)
    drop = (before - after) if before is not None and after is not None else None
    entry.update({"tokens": tokens, "booked_usd": round(cost, 6),
                  "balance_drop_usd": None if drop is None else round(drop, 4)})
    measured = drop if drop and drop > 0 else cost  # the balance drop is the bill when the provider has one
    entry["usd_per_mtok"] = round(measured / tokens * 1e6, 4) if tokens and measured else None
    entry["price_source"] = "balance drop" if drop and drop > 0 else ("booked" if cost else "unknown")
    return entry


def _safe(fn: Optional[Callable[[], float]]) -> Optional[float]:
    if fn is None:
        return None
    try:
        return float(fn())
    except Exception:  # noqa: BLE001  no balance read: the booked price stands
        return None
