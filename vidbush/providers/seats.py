"""Seat resolver: code asks for a role, config maps roles to ordered providers.

Fallback moves only the failed request: the configured order is kept, and a
primary is skipped only while HEALTH has it marked down (its 10 minute probe
returns to it). Mock policy: a role with no configured real provider (or
offline mode) uses mock. A role with a configured real provider whose real
providers all fail a request raises ProviderError, so the stage fails and
resume can retry, unless settings.allow_mock_fallback is true. Every mock use
is recorded in mock_roles and the cost report; roles that were configured as
real but still used mock are also in fallback_roles.

Cheapest rule (CHEAPEST_ROLES: describer, cheap_classifier, auditor): each call
runs on the cheapest working provider of its seat, priced per call (unit_prices);
a provider more than PRICE_GAP times the seat's cheapest is never used for them,
and when every provider within that gap is down the call raises CheapSeatDown.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Optional

from ..config import Settings
from ..models import VoiceConfig
from ..util import JsonLogger, NullLogger
from . import image as image_mod
from . import llm as llm_mod
from . import llm_anthropic
from . import mock
from . import model_resolve
from . import pair_probe
from . import search as search_mod
from . import tts as tts_mod
from . import tts_algrow
from . import tts_elevate
from . import reply_cache as reply_cache_mod
from . import video_elevate
from .base import (HEALTH, PRICE_GAP, CallResult, CheapSeatDown, CostCapReached, CostTracker, ProviderClient,
                   ProviderError, ProviderSpec, SeatUnavailable, is_placeholder_model)

ROLES = ["researcher", "writer", "director", "judge", "editor", "cheap_classifier", "image", "video",
         "tts", "vision", "search", "auditor", "describer", "picker"]
LLM_ROLES = {"researcher", "writer", "director", "editor"}
VISION_ROLES = {"judge", "vision", "cheap_classifier", "auditor", "describer", "picker"}
# volume roles that run on the cheapest working provider of their seat; a provider dearer per call than
# PRICE_GAP times the seat's cheapest is never used for them (CheapSeatDown when the cheap ones are down)
CHEAPEST_ROLES = {"describer", "cheap_classifier", "auditor"}
HISTORY_MIN_CALLS = 3  # real paid calls of one role, provider and model before their mean replaces usd_per_call
IMAGE_DETAILS = {"high", "low", "auto"}  # OpenAI style image_url.detail values
_BAD_DETAILS_LOGGED: set[str] = set()
# per role default LLM timeout in seconds; long form writing needs minutes, others keep the old default
DEFAULT_LLM_TIMEOUT_S = 600.0  # live run 1: slow relays ran past 180 s on every text role
ROLE_TIMEOUT_S = {"writer": 600.0}

# TTS provider types to the module whose synthesize() serves them, one line per type so a new adapter
# registers with one added line (looked up at call time, like LLM_TYPES; a bare function also works).
# synthesize takes (spec, text, voice_id, model, out_path, settings, cost_per_1k, language=,
# previous_text=, next_text=) and returns CallResult value=(path, words or None[, model_id]).
TTS_TYPES: dict[str, Any] = {
    "elevenlabs": tts_mod,
    "algrow_tts": tts_algrow,
    "elevate_tts": tts_elevate,
}
# Video provider types with their own module (generate_video, same signature as video.py); others use video.py
VIDEO_TYPES: dict[str, Any] = {"elevate_video": video_elevate}
# LLM and vision provider types to the module whose chat() serves them (same contract as llm.chat);
# looked up at call time so tests and hot fixes can replace a module's chat
LLM_TYPES: dict[str, Any] = {
    "openai_compat": llm_mod,
    "anthropic": llm_anthropic,
}
# roles whose providers must name a registered type; an entry with an unknown type is skipped with one
# warning per process (a config may name a type another branch is still adding, and must not fail)
_TYPE_REGISTRIES: dict[str, dict[str, Any]] = {"tts": TTS_TYPES,
                                                **{r: LLM_TYPES for r in LLM_ROLES | VISION_ROLES}}
_UNKNOWN_LOGGED: set[tuple[str, str]] = set()


def chat_fn(spec: ProviderSpec) -> Any:
    """The chat function for a provider type (openai_compat when the type has no entry)."""
    return getattr(LLM_TYPES.get(spec.type, llm_mod), "chat")


class Seats:
    """Per-project facade over all providers."""

    def __init__(self, settings: Settings, tracker: CostTracker, logger: Optional[JsonLogger] = None,
                 fixture_key: str = "", force_mock: bool = False) -> None:
        self.settings = settings
        self.tracker = tracker
        self.log = logger or NullLogger()
        self.fixture_key = fixture_key
        self.force_mock = force_mock or settings.offline
        self.client = ProviderClient(tracker, self.log)
        self.fixtures_dir = Path(settings.repo_root) / "fixtures"
        self._lock = threading.Lock()
        self.mock_roles: set[str] = set()
        self.fallback_roles: set[str] = set()
        self.heuristic_notes: list[dict[str, str]] = []
        self._tts_models: set[tuple[str, str]] = set()  # (provider, model) already logged by tts()
        folder = settings.reply_cache_folder or reply_cache_mod.default_folder(settings.source_cache_folder)
        self.reply_cache = reply_cache_mod.ReplyCache(settings.path(folder),
                                                      enabled=settings.reply_cache and not self.force_mock)
        self.cost_cap: Optional[float] = None  # USD for the whole project; checked before every live paid call
        self._gate_cache: tuple[float, dict[str, Any]] = (-1.0, {})  # (gate file mtime, its pairs)
        self._probing: set[str] = set()  # pairs being probed again in this process
        self._balances: dict[str, tuple[float, Optional[float]]] = {}  # provider -> (read at, USD)

    # ------------------------------------------------------------ resolution

    def providers_for(self, role: str, gated: bool = True) -> list[ProviderSpec]:
        """Ordered real providers for a role (configured or not). Mock is appended by callers. With
        seats.yaml probe_gate on, an LLM or vision role keeps only the pairs that passed the live probe, cheapest
        measured first (gated=False lists every pair, for the probe itself)."""
        if self.force_mock:
            return []
        roles = self.settings.seats.get("roles", {})
        provs = self.settings.seats.get("providers", {})
        out: list[ProviderSpec] = []
        registry = _TYPE_REGISTRIES.get(role)
        for entry in roles.get(role, []) or []:
            pname = entry.get("provider", "")
            pdef = provs.get(pname, {})
            ptype = pdef.get("type", "openai_compat")
            if registry is not None and ptype not in registry and ptype != "mock":
                self._warn_unknown_type(role, pname, ptype)
                continue
            model = entry.get("model", "")
            match = entry.get("model_match")
            if entry.get("model_env"):
                pin = self.settings.key(entry["model_env"])
                if pin and isinstance(match, dict) and not model_resolve.pin_matches(pin, match):
                    # a pin naming another model than the entry's own match is a stale leftover: never sent
                    self._log_once("pin_stale", "model_env pin does not match model_match, ignored",
                                   f"{entry['model_env']}={pin}")
                    pin = ""
                model = pin or model
            if is_placeholder_model(model):
                model = ""
            spec = ProviderSpec(
                name=pname, type=ptype, model=model,
                base_url=self.settings.key(pdef.get("base_url_env", "")) or pdef.get("base_url", ""),
                api_key=self.settings.key(pdef.get("key_env", "")),
                options={**pdef.get("options", {}), **entry.get("options", {})},
            )
            if not spec.model and isinstance(match, dict) and spec.api_key and (
                    spec.base_url or spec.type == "anthropic"):
                spec.model = model_resolve.resolve(spec, match, self.log)
            out.append(spec)
        if gated:
            out = self._gated(role, out)
        return self._preferred_first(out)

    # ------------------------------------------------------------ probe gate (pair_probe.py)

    def gate_on(self) -> bool:
        return bool(self.settings.seats.get("probe_gate")) and not self.force_mock

    def gate(self) -> dict[str, Any]:
        """The gate file's pairs, read again whenever the file changes."""
        path = pair_probe.gate_path(self.settings)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return {}
        if self._gate_cache[0] != mtime:
            data = pair_probe.load(path)
            if not data:  # read while another process replaced it (Windows): keep the last good read, retry later
                return self._gate_cache[1]
            self._gate_cache = (mtime, data)
        return self._gate_cache[1]

    def _gated(self, role: str, specs: list[ProviderSpec]) -> list[ProviderSpec]:
        """Pairs that passed the probe for this role, cheapest measured first (config order breaks ties and
        ranks unpriced pairs last). A pair that failed for want of balance is probed again after RETRY_S."""
        if role not in LLM_ROLES | VISION_ROLES or not self.gate_on():
            return specs
        gate, keep = self.gate(), []
        for s in specs:
            if not s.configured:
                continue
            entry = gate.get(pair_probe.pair_key(s.name, s.model))
            if pair_probe.balance_failure(entry) and time.time() - float(entry.get("at", 0)) > pair_probe.RETRY_S:
                entry = self._reprobe(s) or entry
            if pair_probe.usable(entry, role, s.model):
                keep.append((entry.get("usd_per_mtok"), s))
            else:
                self._log_once("gate_skip", "pair not used for this role: it has not passed the live probe "
                               "(python -m vidbush.live_probe pairs)", f"{role}:{s.name}:{s.model}")
        keep.sort(key=lambda x: (x[0] is None, x[0] or 0.0))  # stable: config order among equals
        return [s for _, s in keep]

    def _reprobe(self, spec: ProviderSpec) -> Optional[dict[str, Any]]:
        """Probe one pair again in this process (one thread at a time per pair); its cost is booked."""
        key = pair_probe.pair_key(spec.name, spec.model)
        with self._lock:
            if key in self._probing:
                return None
            self._probing.add(key)
        try:
            vision = any(pair_probe.pair_key(p.name, p.model) == key
                         for r in VISION_ROLES for p in self.providers_for(r, gated=False))
            path = pair_probe.gate_path(self.settings)
            entry = pair_probe.probe_pair(spec, vision, path.parent / "red_circle.png", self._balance_reader(spec),
                                          timeout=pair_probe.REPROBE_TIMEOUT_S)
            if not entry.get("passed") and not pair_probe.balance_failure(entry):  # no answer now: still to be tried later
                entry["error"] = f"{entry.get('error', '')}; before: {(self.gate().get(key) or {}).get('error', '')}"[:600]
            pair_probe.save_entry(path, key, entry)
            # two writes within one tick of the file clock leave the same mtime, so read again whatever it says
            self._gate_cache = (-1.0, self._gate_cache[1])
            self.client._record("probe", "probe", spec, ok=bool(entry.get("passed")), latency=0.0,
                                note="live probe of a pair", cost=float(entry.get("booked_usd") or 0))
            self.log.info("pair probed again", pair=key, passed=entry.get("passed"), error=entry.get("error", ""))
            return entry
        finally:
            with self._lock:
                self._probing.discard(key)

    def _balance_reader(self, spec: ProviderSpec) -> Optional[Any]:
        from .. import balances
        reader = balances.USD_BALANCE.get(spec.name)
        return (lambda: reader(self.settings)) if reader else None

    def check_balance_floor(self, spec: ProviderSpec) -> None:
        """options.stop_below_usd: the provider is not used once its balance is under the floor (read at most
        once a minute; an unreadable balance does not stop it)."""
        floor = spec.options.get("stop_below_usd")
        reader = self._balance_reader(spec) if floor is not None else None
        if reader is None:
            return
        now = time.time()
        with self._lock:
            at, usd = self._balances.get(spec.name, (0.0, None))
        if now - at > 60:
            try:
                usd = float(reader())
            except Exception:  # noqa: BLE001  unread balance: the provider's own 402 still stops it
                usd = None
            with self._lock:
                self._balances[spec.name] = (now, usd)
        if usd is not None and usd < float(floor):
            raise SeatUnavailable(f"{spec.name} balance {usd:.2f} USD is under its {float(floor):.2f} USD floor")

    def _preferred_first(self, specs: list[ProviderSpec]) -> list[ProviderSpec]:
        """Move providers named in VIDBUSH_PREFER_PROVIDER (comma list) to the front, keeping their order.

        Which provider is primary for a while is an operator switch in .env, not a config edit, so a
        temporary primary (promo credits, an outage) needs no change to seats.yaml. VIDBUSH_PREFER_UNTIL
        (an ISO date or date and time, UTC) ends the preference by itself, with one log line.
        """
        names = [n.strip() for n in self.settings.key("VIDBUSH_PREFER_PROVIDER").split(",") if n.strip()]
        if not names or not self._preference_active():
            return specs
        rank = {n: i for i, n in enumerate(names)}
        front = sorted((s for s in specs if s.name in rank), key=lambda s: rank[s.name])
        return front + [s for s in specs if s.name not in rank]

    def _preference_active(self) -> bool:
        until = self.settings.key("VIDBUSH_PREFER_UNTIL").strip()
        if not until:
            return True
        from datetime import datetime, timezone
        try:
            end = datetime.fromisoformat(until.replace("Z", "+00:00"))
        except ValueError:
            self._log_once("prefer_bad", "VIDBUSH_PREFER_UNTIL is not an ISO date, preference ignored", until)
            return False
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) < end:
            return True
        self._log_once("prefer_expired", "VIDBUSH_PREFER_UNTIL has passed, configured provider order used", until)
        return False

    def _log_once(self, key: str, msg: str, value: str) -> None:
        with self._lock:
            first = (key, value) not in _UNKNOWN_LOGGED
            _UNKNOWN_LOGGED.add((key, value))
        if first:
            self.log.warn(msg, value=value)

    def _warn_unknown_type(self, role: str, provider: str, ptype: str) -> None:
        with self._lock:
            first = (provider, ptype) not in _UNKNOWN_LOGGED
            _UNKNOWN_LOGGED.add((provider, ptype))
        if first:
            self.log.warn("provider type not registered, entry skipped", role=role, provider=provider, type=ptype)

    def is_real(self, role: str) -> bool:
        return any(p.configured for p in self.providers_for(role))

    def status(self) -> dict[str, Any]:
        """Per role: configured real providers, HEALTH down time, and whether mock would be used."""
        down = HEALTH.snapshot()
        out = {}
        for role in ROLES:
            provs = self.providers_for(role)
            out[role] = {
                "real": any(p.configured for p in provs),
                "providers": [{"name": p.name, "model": p.model, "type": p.type, "configured": p.configured,
                               "down_since": down.get(f"{p.name}:{p.model}")} for p in provs],
            }
        return out

    def mock_policy(self) -> dict[str, Any]:
        """How this Seats decides to use mock, for reports and the Settings page."""
        return {"offline": self.force_mock, "allow_mock_fallback": self.settings.allow_mock_fallback,
                "rule": "mock only for roles with no configured provider, offline mode, or allow_mock_fallback"}

    def check_cap(self, role: str, stage: str) -> None:
        """Raise CostCapReached when the project's spend reached cost_cap (checked before a live paid call,
        so the cap holds inside a stage, not only between stages). Cost is recorded when a call returns, so
        with N calls in flight the overshoot is at most N - 1 calls past the cap."""
        if self.cost_cap is None:
            return
        total = self.tracker.total_usd
        if total >= self.cost_cap:
            raise CostCapReached(total, self.cost_cap, role, stage)

    def _call(self, role: str, stage: str, fn: Any, mock_fn: Any, note: str = "",
              cache_req: Optional[tuple[str, Any, dict[str, Any]]] = None, fresh: bool = False) -> CallResult:
        """Run fn on the role's configured real providers; mock only as the module docstring allows.

        cache_req (system, user, options) makes the call cacheable: a stored reply for the same role, model
        and request is returned at no cost (reply_cache.py); fresh=True asks for a new reply."""
        def live(spec: ProviderSpec) -> CallResult:
            self.check_cap(role, stage)
            self.check_balance_floor(spec)
            return fn(spec)

        ns: dict[str, int] = {}

        def ckey(model: str) -> str:
            system, user, options = cache_req
            return reply_cache_mod.request_key(role, model, system, user, options)

        def cached(spec: ProviderSpec) -> CallResult:
            # shortcut: the key ignores provider options such as max_tokens; clear the reply cache (or run
            # --no-reply-cache) after changing an output cap
            key = ckey(reply_cache_mod.canonical_model(spec.model))
            res = live(spec)  # a failed occurrence leaves a gap; replay asks live for it again
            if not res.mock and res.value is not None and key in ns:
                self.reply_cache.put(role, spec.model, key, ns[key], res.value, overwrite=fresh, provider=spec.name)
            return res

        provs = [p for p in self.providers_for(role) if p.configured]
        if not provs and self.gate_on() and role in LLM_ROLES | VISION_ROLES and not self.settings.allow_mock_fallback                 and any(p.configured for p in self.providers_for(role, gated=False)):
            # the gate refused every configured pair: an outage of trusted pairs, never a mock verdict
            raise ProviderError(f"all providers failed for {role}: no configured pair has passed the live probe")
        if provs and cache_req is not None:
            # one lookup per request over every provider of the role, before any provider is tried or the cap
            # checked: a stored reply is served whichever provider is first, up or down tonight
            keys = [ckey(reply_cache_mod.canonical_model(p.model)) for p in provs]
            keys += [ckey(p.model) for p in provs]  # replies stored before canonical keys
            got, hit = self.reply_cache.take_any(role, keys, fresh=fresh)
            ns.update(got)
            if hit is not None:
                self.client._record(role, stage, provs[0], ok=True, latency=0.0, note=note, unit_kind="reply_cache")
                return CallResult(value=hit, provider=provs[0], mock=False, unit_kind="reply_cache")
        dear: list[ProviderSpec] = []
        if provs and role in CHEAPEST_ROLES:
            provs, dear = self.cheapest(role, provs)
            if not provs:
                raise CheapSeatDown(role, stage, [], [p.name for p in dear])
        if provs:
            try:
                return self.client.call(role, stage, provs, cached if cache_req is not None else live, note)
            except ProviderError as e:
                if role in CHEAPEST_ROLES and all(
                        HEALTH.is_held(f"{p.name}:{p.model}") for p in provs):
                    raise CheapSeatDown(role, stage, [p.name for p in provs], [p.name for p in dear]) from e
                if not self.settings.allow_mock_fallback:
                    self.log.warn("role failed on every real provider", role=role, stage=stage, error=str(e)[:400])
                    raise
                self.log.warn("role fell back to mock", role=role, stage=stage, error=str(e)[:400])
                with self._lock:
                    self.fallback_roles.add(role)
        with self._lock:
            self.mock_roles.add(role)
        res = mock_fn()
        self.client._record(role, stage, mock.MOCK_SPEC, ok=True, latency=0.0, note=note or "mock", mock=True,
                            units=res.units, unit_kind=res.unit_kind)
        return res

    def unit_prices(self, role: str, provs: list[ProviderSpec]) -> list[Optional[float]]:
        """USD per call of role on each provider: the mean of this tracker's real paid calls for the same role,
        provider and model once there are HISTORY_MIN_CALLS of them, else options.usd_per_call, else None."""
        paid: dict[tuple[str, str], list[float]] = {}
        for e in list(self.tracker.report.entries):
            if e.role == role and e.ok and not e.mock and e.unit_kind != "reply_cache" and e.cost_usd > 0:
                paid.setdefault((e.provider, e.model), []).append(e.cost_usd)
        out: list[Optional[float]] = []
        for p in provs:
            seen = paid.get((p.name, p.model), [])
            opt = p.options.get("usd_per_call")
            out.append(sum(seen) / len(seen) if len(seen) >= HISTORY_MIN_CALLS
                       else float(opt) if isinstance(opt, (int, float)) and not isinstance(opt, bool) else None)
        return out

    def cheapest(self, role: str, provs: list[ProviderSpec]) -> tuple[list[ProviderSpec], list[ProviderSpec]]:
        """(providers within PRICE_GAP times the cheapest priced one, cheapest first with ties in config order;
        the rest). An entry with no price is never used for the role, logged once; a seat with a single provider uses it
        (one provider is its own cheapest)."""
        priced = []
        for i, (p, price) in enumerate(zip(provs, self.unit_prices(role, provs))):
            if price is None:
                self._log_once("no_unit_price", "provider has no usd_per_call for a cheapest-provider role, skipped",
                               f"{role}:{p.name}:{p.model}")
            else:
                priced.append((price, i, p))
        if not priced and len(provs) == 1:  # one provider is its own cheapest
            return list(provs), []
        floor = min((x[0] for x in priced), default=0.0)
        cheap = [p for price, _, p in sorted(priced, key=lambda x: x[:2]) if price <= PRICE_GAP * floor]
        dear = [p for p in provs if p not in cheap]
        for p in dear:
            self._log_once("dear_skipped", f"provider more than {PRICE_GAP:g} times the seat's cheapest per call, "
                           "skipped for this role", f"{role}:{p.name}:{p.model}")
        return cheap, dear

    def note_fallback(self, role: str, stage: str, scene_id: str, reason: str) -> None:
        """Record that heuristics made a scene's part of the work although `role` has a configured real
        provider. Mock mode is already reported as mock, so a role without a real provider is ignored.
        The stage writes these to work/fallbacks.json; QA lists them and the project ends needs_review."""
        if not self.is_real(role):
            return
        with self._lock:
            self.heuristic_notes.append({"role": role, "stage": stage, "scene_id": scene_id, "reason": reason})
        self.log.warn("heuristic fallback with a real provider configured", role=role, stage=stage,
                      scene=scene_id, reason=reason[:200])

    def take_fallbacks(self, stage: str) -> list[dict[str, str]]:
        """Remove and return the notes recorded for one stage."""
        with self._lock:
            mine = [n for n in self.heuristic_notes if n["stage"] == stage]
            self.heuristic_notes = [n for n in self.heuristic_notes if n["stage"] != stage]
        return mine

    def used_mock_with_real_seats(self) -> bool:
        """True when some seat was real but some role used mock: the project should end needs_review."""
        return bool(self.mock_roles) and any(self.is_real(r) for r in ROLES)

    # ------------------------------------------------------------ llm

    def _llm_estimate(self, res: CallResult) -> CallResult:
        """Fill cost_usd from tokens when the provider did not return a cost."""
        if not res.mock and res.cost_usd == 0 and res.units:
            res.cost_usd = res.units / 1000 * self.settings.cost.llm_per_1k_tokens_usd
        return res

    def _vision_estimate(self, res: CallResult, details: list[str]) -> CallResult:
        """Vision cost when missing: the larger of the per image and the token estimates.

        Per image prices follow the detail mix: low uses vision_per_image_usd, high and auto
        use vision_per_image_high_usd (auto is priced as high, a conservative estimate).
        """
        if not res.mock and res.cost_usd == 0:
            c = self.settings.cost
            per_img = sum(c.vision_per_image_usd if d == "low" else c.vision_per_image_high_usd for d in details)
            tokens = res.units / 1000 * self.settings.cost.llm_per_1k_tokens_usd
            res.cost_usd = max(per_img, tokens)
        return res

    def llm_timeout(self, role: str, spec: ProviderSpec, timeout: Optional[float] = None) -> float:
        """Request timeout: options.timeout_s when set, else the larger of the caller's and the role default."""
        opt = spec.options.get("timeout_s")
        try:
            if opt is not None and not isinstance(opt, bool) and float(opt) > 0:
                return float(opt)
        except (TypeError, ValueError):
            pass
        if opt is not None:
            self.log.warn("ignoring invalid timeout_s", provider=spec.name, value=str(opt)[:40])
        return max(float(timeout or 0), ROLE_TIMEOUT_S.get(role, DEFAULT_LLM_TIMEOUT_S))

    def llm_json(self, role: str, task: str, system: str, user: str, stage: str,
                 temperature: float = 0.6, timeout: Optional[float] = None, fresh: bool = False) -> Optional[Any]:
        """JSON from an LLM role, or a canned fixture in mock mode, or None (caller uses heuristic).
        fresh=True skips a stored reply (a retry after a reply the caller could not use)."""
        res = self._call(role, stage,
                         lambda spec: self._llm_estimate(
                             chat_fn(spec)(spec, system, user, want_json=True, temperature=temperature,
                                           timeout=self.llm_timeout(role, spec, timeout))),
                         lambda: mock.mock_llm(self.fixtures_dir, self.fixture_key, task), note=task,
                         cache_req=(system, user, {"json": True, "temperature": temperature}), fresh=fresh)
        return res.value

    def refuse_json(self, role: str, system: str, user: str, reply: Any, temperature: float = 0.6) -> None:
        """Drop an llm_json reply the caller cannot use from the reply cache, so the next run asks live for it."""
        for spec in self.providers_for(role, gated=False):
            for model in (reply_cache_mod.canonical_model(spec.model), spec.model):
                key = reply_cache_mod.request_key(role, model, system, user, {"json": True, "temperature": temperature})
                self.reply_cache.forget(role, key, reply)

    def llm_text(self, role: str, task: str, system: str, user: str, stage: str,
                 timeout: Optional[float] = None, fresh: bool = False) -> Optional[str]:
        """Plain text from an LLM role (same timeout rule as llm_json)."""
        res = self._call(role, stage,
                         lambda spec: self._llm_estimate(chat_fn(spec)(
                             spec, system, user, want_json=False, timeout=self.llm_timeout(role, spec, timeout))),
                         lambda: mock.mock_llm(self.fixtures_dir, self.fixture_key, task), note=task,
                         cache_req=(system, user, {"json": False}), fresh=fresh)
        v = res.value
        if isinstance(v, dict):
            return v.get("text")
        return v

    # ------------------------------------------------------------ vision

    def vision_json(self, role: str, task: str, system: str, prompt: str, images: list[str], stage: str,
                    intent: str = "", details: Optional[list[str]] = None, fresh: bool = False) -> dict[str, Any]:
        """Score images with a vision role. Mock returns deterministic image statistics.

        details gives one image detail per image (high, low or auto); missing entries and the
        default are low. It is sent as the OpenAI style image_url.detail; providers that ignore
        that field (and the mock) are unaffected apart from the cost estimate. Images larger
        than llm.VISION_MAX_SIDE are downscaled before sending, so the per image prices hold.
        """
        dets = self._image_details(details, len(images))
        parts: list[Any] = [{"type": "text", "text": prompt}] + [
            llm_mod.image_part(p, detail=d) for p, d in zip(images, dets)]
        res = self._call(role, stage,
                         lambda spec: self._vision_estimate(
                             chat_fn(spec)(spec, system, parts, want_json=True, temperature=0.1), dets),
                         lambda: mock.mock_vision_score(images, intent or prompt), note=task,
                         cache_req=(system, parts, {"json": True, "temperature": 0.1}), fresh=fresh)
        val = dict(res.value) if isinstance(res.value, dict) else {}
        val["_mock"] = res.mock
        return val

    def _image_details(self, details: Optional[list[str]], n: int) -> list[str]:
        """n validated detail values; unknown values fall back to low and are logged once each."""
        out: list[str] = []
        for d in list(details or [])[:n]:
            v = str(d or "").strip().lower()
            if v not in IMAGE_DETAILS:
                with self._lock:
                    first = v not in _BAD_DETAILS_LOGGED
                    _BAD_DETAILS_LOGGED.add(v)
                if first:
                    self.log.warn("unknown image detail, using low", detail=str(d)[:40])
                v = "low"
            out.append(v)
        return out + ["low"] * (n - len(out))

    # ------------------------------------------------------------ image

    def image(self, prompt: str, out_path: Path, stage: str, negative_prompt: str = "",
              note: str = "image") -> tuple[Path, bool]:
        """Generate a 1920x1080 PNG. The configured order is kept; only a failed request falls back.
        negative_prompt goes to the provider's own field, or into the prompt as prose when it has none.
        note labels the cost entry ("image retry" for a regenerated still)."""
        cost = self.settings.cost

        def fn(spec: ProviderSpec) -> CallResult:
            self._image_hour_wait(spec)
            est = image_mod.estimate_cost(spec, cost.image_per_image_usd)
            if est > cost.image_ceiling_usd:
                raise ProviderError(f"{spec.name} cost {est} above ceiling {cost.image_ceiling_usd}")
            if est > cost.image_warn_usd:
                self.log.warn("image cost above warn level", provider=spec.name, cost=est)
            r = image_mod.generate(spec, prompt, out_path, cost.image_per_image_usd, negative=negative_prompt)
            if r.cost_usd > cost.image_ceiling_usd:
                self.log.warn("image cost above ceiling after the call", provider=spec.name, cost=r.cost_usd)
            return r

        res = self._call("image", stage, fn, lambda: mock.mock_image(prompt, out_path), note=note)
        return Path(res.value), res.mock

    def _image_hour_wait(self, spec: ProviderSpec) -> None:
        """options.max_credits_per_hour (Elevate): wait while the key's hourly image credits, read from the
        provider (so other processes on the key count), plus this image would pass the limit."""
        cap = spec.options.get("max_credits_per_hour")
        if not cap or spec.type != "elevate":
            return
        from ..balances import elevate_image_hour
        per = float(spec.options.get("credits_per_image", 4))
        while True:
            try:
                used, resets = elevate_image_hour(self.settings)
            except Exception:  # noqa: BLE001  usage unread: the provider's own hourly limit still holds
                return
            if used + per <= float(cap):
                return
            wait = min(120.0, max(10.0, resets - time.time()))
            self.log.info("image credits for this hour at the limit, waiting", used=used, limit=cap,
                          wait_s=round(wait))
            time.sleep(wait)

    # ------------------------------------------------------------ tts

    def voice_id(self, voice: VoiceConfig, spec: Optional[ProviderSpec] = None) -> str:
        """Voice ids differ by provider: the brand's voice_ids entry for this provider (by name, then
        type), else the brand default voice_id, else ELEVENLABS_VOICE_ID, else the premade default."""
        ids = getattr(voice, "voice_ids", None) or {}
        if spec is not None:
            vid = ids.get(spec.name) or ids.get(spec.type)
            if vid:
                return str(vid)
        return voice.voice_id or self.settings.key("ELEVENLABS_VOICE_ID") or tts_mod.DEFAULT_VOICE_ID

    def tts_option(self, provider: str, key: str, default: Any = None) -> Any:
        """One option of a configured tts provider by name (e.g. force_align), else default."""
        for p in self.providers_for("tts"):
            if p.name == provider:
                return p.options.get(key, default)
        return default

    def tts_engine(self) -> str:
        """Name of the tts seat the next request goes to: the first configured one HEALTH does not hold down
        ("" when none). Narration keeps every chunk of one video on this provider."""
        for p in self.providers_for("tts"):
            if p.configured and not HEALTH.is_held(f"{p.name}:{p.model}"):
                return p.name
        return ""

    def tts(self, text: str, voice: VoiceConfig, out_path: Path, stage: str, language: str = "",
            previous_text: str = "", next_text: str = "") -> tuple[Path, Optional[list[dict]], bool, str]:
        """Synthesize narration. Returns (audio_path, words or None, is_mock, engine)."""
        def fn(spec: ProviderSpec) -> CallResult:
            settings = {"stability": voice.stability, "similarity_boost": voice.similarity}
            entry = TTS_TYPES.get(spec.type)
            if entry is None:
                raise ProviderError(f"tts provider type {spec.type} is not registered")
            synth = getattr(entry, "synthesize", entry)  # a module or the function itself
            return synth(spec, text, self.voice_id(voice, spec), voice.model, out_path.with_suffix(".mp3"),
                         settings, self.settings.cost.tts_per_1k_chars_usd, language=language,
                         previous_text=previous_text, next_text=next_text)

        res = self._call("tts", stage, fn, lambda: mock.mock_tts(text, out_path), note="tts")
        if res.mock:
            path, words, engine = res.value
            return Path(path), words, True, f"mock_{engine}"
        path, words = res.value[0], res.value[1]
        model = res.value[2] if len(res.value) > 2 else res.provider.model  # the model that spoke
        with self._lock:
            first = (res.provider.name, model) not in self._tts_models
            self._tts_models.add((res.provider.name, model))
        if first:
            self.log.info("tts model", provider=res.provider.name, model=model)
        return Path(path), words, False, res.provider.name

    # ------------------------------------------------------------ search

    def web_search(self, query: str, stage: str) -> list[dict[str, str]]:
        res = self._call("search", stage, lambda spec: search_mod.search(spec, query), lambda: mock.mock_search(query),
                         note="search")
        return res.value or []

    def video(self, prompt: str, still: Optional[Path], out_path: Path, seconds: float, stage: str) -> Optional[Path]:
        """Image to video seat. Off by default; returns None when unavailable."""
        def fn(spec: ProviderSpec) -> CallResult:
            from .video import generate_video
            generate_video = getattr(VIDEO_TYPES.get(spec.type), "generate_video", generate_video)  # fal: video.py
            return generate_video(spec, prompt, still, out_path, seconds, self.settings.cost.video_per_second_usd)

        res = self._call("video", stage, fn, lambda: mock.mock_video(prompt, still, out_path, seconds), note="video")
        return Path(res.value) if res.value else None
