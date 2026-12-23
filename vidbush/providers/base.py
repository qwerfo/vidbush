"""Provider client: one wrapper for every external call.

Handles retries on transport errors, fallback on refusal or 4xx, provider down
marking with a 10 minute probe cycle (after repeated transport errors, or at once for an
error about the seat itself: SeatUnavailable), rate limit backoff (429 honours
Retry-After and never marks a provider down), per-provider concurrency
limits, timing, and cost recording.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from ..models import CostEntry, CostReport
from ..util import JsonLogger, NullLogger, write_json

PROBE_INTERVAL_S = 600.0
RATE_LIMIT_RETRIES = 6
RATE_LIMIT_MAX_WAIT_S = 60.0
# model names in config/seats.yaml that are placeholders, never real model ids
PLACEHOLDER_PREFIX = "your-"
# provider types whose requests name a model, so an empty model means not configured
MODEL_TYPES = {"openai_compat", "anthropic", "fal", "runware", "elevate", "algrow"}


class ProviderError(Exception):
    """Base provider failure."""

    cost_usd = 0.0  # what replies already billed for this request cost (ProviderClient books it)
    refused = False  # on "all providers failed": True when a provider answered and refused this one request


class TransportError(ProviderError):
    """Network, timeout or 5xx. Retried with backoff."""


class DeadlineError(TransportError):
    """The request ran its whole timeout without finishing. Retried once only: each try costs the full wait."""


class RateLimitError(TransportError):
    """HTTP 429 (not a spent balance). Retried after Retry-After or backoff; never marks a provider down."""

    def __init__(self, msg: str, retry_after: Optional[float] = None) -> None:
        super().__init__(msg)
        self.retry_after = retry_after


class RefusalError(ProviderError):
    """4xx, content refusal, bad request after adjustment. Falls back once, no retry."""


class SeatUnavailable(RefusalError):
    """An error about the seat itself (bad key, no credit, usage limit, model not in this channel), not about
    one request. The provider:model pair is marked down for the probe interval, so later requests skip it."""


# HTTP statuses and reply words that describe the seat, not the request (checked by http_error_to_exc)
SEAT_STATUSES = {401, 402, 403}
SEAT_WORDS = ("model_not_in_channel", "usage limit", "insufficient", "quota", "credit balance")
# words that make a 429 a spent balance, not a rate window (OpenAI insufficient_quota, copied by relays);
# a bare "quota" stays a rate limit there, because per minute quotas (Gemini RESOURCE_EXHAUSTED) say it too
SPENT_WORDS = ("insufficient", "usage limit", "credit balance", "used up")  # "used up": a relay's hourly image allowance
# words of a content or policy refusal: about this request's content, never the seat (one list for every
# adapter: llm.py, llm_anthropic.py and tts_elevate.py import it)
POLICY_WORDS = ("safety", "content policy", "content_policy", "flagged", "moderation", "content_filter",
                "violat", "prohibited", "policy")


def is_seat_error(status: int, body: str) -> bool:
    """True when an HTTP error says the seat cannot serve any request (see SeatUnavailable)."""
    low = body.lower()
    if any(w in low for w in POLICY_WORDS):
        return False
    return status in SEAT_STATUSES or any(w in low for w in SEAT_WORDS)


class CostCapReached(BaseException):
    """The run's cost cap is spent: raised before a paid call, inside any stage.

    A BaseException on purpose: stage code that turns a failed call into a fallback (except Exception,
    except ProviderError) must not swallow it. The runner (jobs/pipeline.py) catches it, leaves the stage
    pending and ends the run needs_review; the reply cache keeps every reply paid for so far."""

    def __init__(self, total_usd: float, cap_usd: float, role: str = "", stage: str = "") -> None:
        super().__init__(f"cost cap reached: ${total_usd:.2f} spent, cap ${cap_usd:.2f} "
                         f"(next call: {role} in {stage})")
        self.total_usd, self.cap_usd, self.role, self.stage = total_usd, cap_usd, role, stage


class CheapSeatDown(BaseException):
    """Every provider of a cheapest-provider role (seats.CHEAPEST_ROLES) within PRICE_GAP times the seat's
    cheapest is down, or none has a price: raised instead of paying a dearer provider. A BaseException for the
    same reason as CostCapReached; the runner leaves the stage pending and ends the run needs_review, and the
    audit command returns 1 after writing its cost file."""

    def __init__(self, role: str, stage: str, down: list[str], skipped: list[str]) -> None:
        super().__init__(f"cheap seat down: every {role} provider within {PRICE_GAP:g} times the seat's cheapest "
                         f"is down ({', '.join(down) or 'none has a price'}) in {stage}; dearer providers are never "
                         f"used for {role} ({', '.join(skipped) or 'none'}); resume once one is back")
        self.role, self.stage, self.down, self.skipped = role, stage, down, skipped


class NotConfigured(ProviderError):
    """Provider has no key or base URL."""


@dataclass
class ProviderSpec:
    """One entry in a role's ordered provider list."""

    name: str
    type: str  # openai_compat | anthropic | elevenlabs | algrow_tts | fal | runware | elevate | algrow | pexels | pixabay | tavily | serper | brave | mock
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    options: dict[str, Any] = field(default_factory=dict)

    @property
    def configured(self) -> bool:
        """True when the spec has what a real request needs. Placeholder models do not count."""
        if self.type == "mock":
            return True
        if is_placeholder_model(self.model):
            return False
        if self.type in MODEL_TYPES and not self.model:
            return False
        if self.type == "openai_compat":
            return bool(self.base_url and self.api_key)
        return bool(self.api_key)


def is_placeholder_model(model: str) -> bool:
    """A seats.yaml placeholder such as "your-strong-model"."""
    return model.strip().lower().startswith(PLACEHOLDER_PREFIX)


PRICE_GAP = 5.0  # one provider charging more than this many times another per unit, same model, is a warning
PER_UNIT_KINDS = ("tokens", "images")


def price_warnings(entries: list[CostEntry]) -> list[str]:
    """One line per role and model whose providers differ more than PRICE_GAP times in USD per unit (token or
    image). The model is compared by its last path part, so relay vendor prefixes (google/...) group together.
    Free calls (subscriptions, mocks) are left out: a 0 USD price is a contract, not an anomaly."""
    per: dict[tuple[str, str, str], dict[str, list[float]]] = {}
    for e in entries:
        if e.ok and not e.mock and e.model and e.unit_kind in PER_UNIT_KINDS and e.units > 0 and e.cost_usd > 0:
            key = (e.role, e.model.split("/")[-1], e.unit_kind)
            acc = per.setdefault(key, {}).setdefault(e.provider, [0.0, 0.0])
            acc[0] += e.cost_usd
            acc[1] += e.units
    out = []
    for (role, model, kind), provs in sorted(per.items()):
        rates = {p: c / u for p, (c, u) in provs.items()}
        hi, lo = max(rates, key=rates.__getitem__), min(rates, key=rates.__getitem__)
        if len(rates) > 1 and rates[hi] > PRICE_GAP * rates[lo]:
            unit = kind.rstrip("s")
            out.append(f"provider {hi} charged {rates[hi] / rates[lo]:.1f} times {lo} per {unit} for model {model} "
                       f"in role {role} ({rates[hi]:.3g} against {rates[lo]:.3g} USD per {unit})")
    return out


class CostTracker:
    """Collects CostEntry records for a project and writes cost_report.json."""

    def __init__(self, project_id: str, path: Optional[Path] = None) -> None:
        self.project_id = project_id
        self.path = path
        self.log: Optional[JsonLogger] = None  # set by ProviderClient; finalize logs price warnings there
        self.started = time.time()  # entries from here on are this run's (the report also holds earlier runs)
        self._lock = threading.Lock()
        self.report = CostReport(project_id=project_id)
        if path and path.exists():
            self.report = self._load(path)

    @staticmethod
    def _load(path: Path) -> CostReport:
        """The stored report. Never replaced by an empty one: that would forget the spend and reset the cap."""
        for attempt in range(10):
            try:
                return CostReport.model_validate_json(path.read_text(encoding="utf-8"))
            except OSError:  # another process holds the file for a moment (Windows)
                if attempt == 9:
                    raise
                time.sleep(0.1)
            except ValueError as e:
                kept = path.with_name(f"{path.stem}.corrupt-{int(time.time())}{path.suffix}")
                path.replace(kept)
                raise RuntimeError(f"{path} was damaged and is now {kept.name}: the spend recorded in it is not "
                                   "counted; the next run starts a new cost report") from e
        raise AssertionError("unreachable")

    def add(self, entry: CostEntry) -> None:
        with self._lock:
            self.report.entries.append(entry)
            self.report.total_usd = round(sum(e.cost_usd for e in self.report.entries), 5)
            self.report.mock_calls = sum(1 for e in self.report.entries if e.mock)
            if self.path:
                try:
                    write_json(self.path, self.report)
                except OSError as e:
                    # the call is paid and its reply must reach the caller; the next add writes this entry too
                    if self.log is not None:
                        self.log.warn("cost report not written", error=str(e)[:200])

    @property
    def total_usd(self) -> float:
        """Running total of every recorded call (includes earlier runs of the project)."""
        with self._lock:
            return float(self.report.total_usd)

    def finalize(self, minutes: float) -> CostReport:
        with self._lock:
            self.report.per_minute_usd = round(self.report.total_usd / max(minutes, 0.01), 5)
            self.report.warnings = price_warnings([e for e in self.report.entries if e.ts >= self.started])
            for w in self.report.warnings:
                if self.log is not None:
                    self.log.warn("provider price gap", warning=w)
            if self.path:
                write_json(self.path, self.report)
            return self.report


class HealthBoard:
    """Process-wide record of providers marked down, with probe timing."""

    def __init__(self) -> None:
        self._down: dict[str, float] = {}
        self._lock = threading.Lock()

    def is_down(self, key: str) -> bool:
        with self._lock:
            t = self._down.get(key)
            if t is None:
                return False
            if time.time() - t >= PROBE_INTERVAL_S:
                # probe window open: allow one request through
                self._down[key] = time.time()
                return False
            return True

    def is_held(self, key: str) -> bool:
        """True while key is marked down and its probe window is not open yet (is_down without the probe)."""
        with self._lock:
            t = self._down.get(key)
            return t is not None and time.time() - t < PROBE_INTERVAL_S

    def mark_down(self, key: str) -> None:
        with self._lock:
            self._down[key] = time.time()

    def mark_up(self, key: str) -> None:
        with self._lock:
            self._down.pop(key, None)

    def snapshot(self) -> dict[str, float]:
        with self._lock:
            return dict(self._down)


HEALTH = HealthBoard()


class ConcurrencyLimiter:
    """Process-wide semaphores per provider, sized by options.max_concurrency."""

    def __init__(self) -> None:
        self._sems: dict[str, threading.BoundedSemaphore] = {}
        self._lock = threading.Lock()

    def get(self, spec: ProviderSpec) -> Optional[threading.BoundedSemaphore]:
        limit = int(spec.options.get("max_concurrency") or 0)
        if limit <= 0:
            return None
        key = f"{spec.name}:{limit}"
        with self._lock:
            if key not in self._sems:
                self._sems[key] = threading.BoundedSemaphore(limit)
            return self._sems[key]


LIMITS = ConcurrencyLimiter()


@dataclass
class CallResult:
    value: Any
    provider: ProviderSpec
    mock: bool
    cost_usd: float = 0.0
    units: float = 0.0
    unit_kind: str = ""
    credits: Optional[float] = None  # subscription credits the provider reported, recorded beside cost_usd


class ProviderClient:
    """Run a request against a role's ordered provider list."""

    def __init__(self, tracker: CostTracker, logger: Optional[JsonLogger] = None,
                 retries: int = 3, backoff_s: float = 1.5, sleep: Callable[[float], None] = time.sleep) -> None:
        self.tracker = tracker
        self.log = logger or NullLogger()
        if getattr(tracker, "log", None) is None and logger is not None:
            tracker.log = logger
        self.retries = retries
        self.backoff_s = backoff_s
        self.sleep = sleep

    def call(self, role: str, stage: str, providers: list[ProviderSpec],
             fn: Callable[[ProviderSpec], CallResult], note: str = "") -> CallResult:
        """Try providers in order. Only this request falls back; the caller keeps its preference."""
        errors: list[str] = []
        refusals: list[str] = []
        for spec in providers:
            key = f"{spec.name}:{spec.model}"
            if not spec.configured:
                errors.append(f"{spec.name}: not configured")
                continue
            if spec.type != "mock" and HEALTH.is_down(key):
                errors.append(f"{spec.name}: marked down")
                continue
            res = self._try(role, stage, spec, fn, key, errors, refusals, note)
            if res is not None:
                return res
        err = ProviderError(f"all providers failed for {role}: " + "; ".join(errors))
        err.refused = bool(refusals)
        raise err

    def _try(self, role: str, stage: str, spec: ProviderSpec, fn: Callable[[ProviderSpec], CallResult],
             key: str, errors: list[str], refusals: list[str], note: str) -> Optional[CallResult]:
        """Run fn on one provider with transport retries and rate limit backoff. None means move on."""
        transport_fails = rate_fails = deadline_fails = 0
        while True:
            t0 = time.time()
            try:
                res = self._run(spec, fn)
            except RateLimitError as e:
                rate_fails += 1
                self._record(role, stage, spec, ok=False, latency=time.time() - t0, note=f"rate limit: {e}"[:300],
                             cost=e.cost_usd)
                if rate_fails < RATE_LIMIT_RETRIES:
                    self.sleep(self._rate_wait(e, rate_fails))
                    continue
                errors.append(f"{spec.name}: rate limited {e}")
                self.log.warn("provider rate limited", role=role, provider=spec.name, error=str(e)[:300])
                return None
            except TransportError as e:
                transport_fails += 1
                deadline_fails += isinstance(e, DeadlineError)
                self._record(role, stage, spec, ok=False, latency=time.time() - t0, note=f"transport: {e}"[:300],
                             cost=e.cost_usd)
                if transport_fails < self.retries and deadline_fails < 2:
                    self.sleep(self.backoff_s * (2 ** (transport_fails - 1)))
                    continue
                HEALTH.mark_down(key)
                errors.append(f"{spec.name}: transport {e}")
                self.log.warn("provider marked down", role=role, provider=spec.name, error=str(e)[:300])
                return None
            except SeatUnavailable as e:
                self._record(role, stage, spec, ok=False, latency=time.time() - t0, note=f"seat unavailable: {e}"[:300],
                             cost=e.cost_usd)
                HEALTH.mark_down(key)
                errors.append(f"{spec.name}: {e}")
                self.log.warn("seat unavailable, marked down", role=role, provider=spec.name, model=spec.model,
                              error=str(e)[:300])
                return None
            except (RefusalError, NotConfigured) as e:
                self._record(role, stage, spec, ok=False, latency=time.time() - t0, note=f"refusal: {e}"[:300],
                             cost=e.cost_usd)
                errors.append(f"{spec.name}: {e}")
                if isinstance(e, RefusalError):
                    refusals.append(spec.name)
                return None
            except ProviderError as e:
                errors.append(f"{spec.name}: {e}")
                self._record(role, stage, spec, ok=False, latency=time.time() - t0, note=str(e)[:300], cost=e.cost_usd)
                return None
            HEALTH.mark_up(key)
            self._record(role, stage, spec, ok=True, latency=time.time() - t0, note=note,
                         cost=res.cost_usd, units=res.units, unit_kind=res.unit_kind, mock=res.mock,
                         credits=res.credits)
            return res

    @staticmethod
    def _run(spec: ProviderSpec, fn: Callable[[ProviderSpec], CallResult]) -> CallResult:
        sem = LIMITS.get(spec)
        if sem is None:
            return fn(spec)
        with sem:
            return fn(spec)

    def _rate_wait(self, e: RateLimitError, n: int) -> float:
        if e.retry_after is not None and e.retry_after >= 0:
            return min(float(e.retry_after), RATE_LIMIT_MAX_WAIT_S)
        return min(self.backoff_s * (2 ** n), RATE_LIMIT_MAX_WAIT_S)

    def _record(self, role: str, stage: str, spec: ProviderSpec, ok: bool, latency: float, note: str = "",
                cost: float = 0.0, units: float = 0.0, unit_kind: str = "", mock: bool = False,
                credits: Optional[float] = None) -> None:
        self.tracker.add(CostEntry(role=role, provider=spec.name, model=spec.model, stage=stage, ok=ok,
                                   latency_s=round(latency, 3), note=note, cost_usd=round(cost, 6),
                                   units=units, unit_kind=unit_kind, mock=mock or spec.type == "mock",
                                   credits=credits))


def http_error_to_exc(status: int, body: str, retry_after: Optional[str] = None) -> ProviderError:
    """Map an HTTP status to the right exception class (429 to RateLimitError with Retry-After seconds, or to
    SeatUnavailable when its body names a spent balance)."""
    if status == 429:
        if any(w in body.lower() for w in SPENT_WORDS):
            return SeatUnavailable(f"http 429: {body[:300]}")
        return RateLimitError(f"http 429: {body[:300]}", parse_retry_after(retry_after))
    if status in (408, 425) or status >= 500:
        return TransportError(f"http {status}: {body[:300]}")
    if is_seat_error(status, body):
        return SeatUnavailable(f"http {status}: {body[:300]}")
    return RefusalError(f"http {status}: {body[:300]}")


def parse_retry_after(value: Optional[str]) -> Optional[float]:
    """Retry-After as seconds (delta seconds or an HTTP date), or None."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return None
