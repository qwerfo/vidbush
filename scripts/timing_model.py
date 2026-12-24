"""Offline timing model of the sourcing and judge stages: the real code on a made-up film, under a virtual clock.

    python scripts/timing_model.py                     an 11 minute film, delays as measured
    python scripts/timing_model.py --check             the measured runs against the model (with VIDBUSH_ROOT at trunk-2)
    python scripts/timing_model.py --what-if           minutes saved when one resource had no limit

registry.source_all and director_loop.judge_and_select run unchanged, with their real threads, pools, per host rates
and per provider limits. Only the outside world is fake: sources, seats, ffmpeg work and the internet line cost
virtual seconds. The clock moves on when every thread is waiting, so hours pass in about a minute. Every score,
search result and file size follows from a hash, so two versions of the code can be compared pick by pick and call
by call (tests/test_schedule_same_picks.py).

An 11 minute film takes some minutes here on a busy laptop; CI runs it on request:
    gh workflow run tests --ref <branch> -f model="--what-if;trunk-2:--check 0"
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import heapq
import io
import math
import os
import re
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict
from concurrent.futures import ALL_COMPLETED
from concurrent.futures import thread as futures_thread
from concurrent.futures import wait as real_wait
from concurrent.futures._base import DoneAndNotDoneFutures
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator, Optional
from unittest import mock

# VIDBUSH_ROOT: measure the code of another checkout (the runs in CHECKS were made by the code up to trunk-2)
ROOT = Path(os.environ.get("VIDBUSH_ROOT") or Path(__file__).resolve().parents[1]).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vidbush import util  # noqa: E402
from vidbush.config import load_settings  # noqa: E402
from vidbush.jobs.context import build_context  # noqa: E402
from vidbush.jobs.pipeline import create_project  # noqa: E402
from vidbush.judge import classic_rulings, director_loop, judge  # noqa: E402
from vidbush.models import Candidate, InputMode, Shot, ShotList, ShotType, SourceKind  # noqa: E402
try:
    from vidbush.judge.ahead import source_ahead as source
except ImportError:  # an older checkout, measured with this same file
    from vidbush.source.registry import source_all as source  # type: ignore[assignment]
from vidbush.source import base, firstlook, keyframes, registry, throttle  # noqa: E402


def unit(*key: Any) -> float:
    """A number in 0..1 that depends only on key."""
    return int(hashlib.sha1("|".join(map(str, key)).encode()).hexdigest()[:12], 16) / 16 ** 12


# ---------------------------------------------------------------- virtual time

PARKED = {threading.__file__, futures_thread.__file__}  # the files a waiting thread's top frame is in
BARE = {throttle.slot.__wrapped__.__code__, throttle.exclusive.__wrapped__.__code__}  # these wait on a bare lock
STUCK = 400

class Clock:
    """Virtual seconds for real threads. sleep() and transfer() park the caller; run() moves the time to the next
    event once no other thread has executed anything between a few looks at their frames. Events are kept on a grid
    of GRID_S seconds (nearest point, so no bias), which bounds how often the threads must be looked at."""
    GRID_S = 0.25

    def __init__(self, line_mb_s: float) -> None:
        self.now, self.line = 0.0, line_mb_s
        self._lock = threading.Lock()
        self._due: list[tuple[float, int, threading.Event]] = []
        self._moving: dict[int, list[Any]] = {}  # id -> [MB left, MB/s cap, event]
        self._n = 0
        self.moved_mb = 0.0

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            self.timer(seconds).wait()

    def timer(self, seconds: float, ev: Optional[threading.Event] = None) -> threading.Event:
        ev = ev or threading.Event()
        with self._lock:
            self._n += 1
            at = round((self.now + seconds) / self.GRID_S) * self.GRID_S
            heapq.heappush(self._due, (at, self._n, ev))
        return ev

    def transfer(self, mb: float, cap_mb_s: float) -> None:
        """mb over the shared line, never faster than one connection of that host gets."""
        ev = threading.Event()
        with self._lock:
            self._n += 1
            self._moving[self._n] = [mb, cap_mb_s, ev]
            self.moved_mb += mb
        ev.wait()

    def _rates(self) -> dict[int, float]:
        """The line split evenly, what a capped connection leaves going to the others."""
        out, left = {}, self.line
        todo = sorted(self._moving.items(), key=lambda kv: kv[1][1])
        for i, (k, (_, cap, _ev)) in enumerate(todo):
            out[k] = min(cap, left / (len(todo) - i))
            left -= out[k]
        return out

    def _far(self) -> bool:
        with self._lock:
            return not self._moving and (not self._due or self._due[0][0] > self.now + 20)

    def _step(self) -> bool:
        with self._lock:
            while self._due and self._due[0][2].is_set():
                heapq.heappop(self._due)  # a timeout whose wait ended early
            rates = self._rates()
            ends = [self.now + m[0] / rates[k] for k, m in self._moving.items()]
            if self._due:
                ends.append(self._due[0][0])
            if not ends:
                return False
            t = max(self.now, round(min(ends) / self.GRID_S) * self.GRID_S)
            past, self.now = t - self.now, t  # before anyone is woken: a woken thread reads the time at once
            for k, m in list(self._moving.items()):
                m[0] -= rates[k] * past
                if m[0] <= rates[k] * self.GRID_S / 2:
                    del self._moving[k]
                    m[2].set()
            while self._due and self._due[0][0] <= t:
                heapq.heappop(self._due)[2].set()
            return True

    @staticmethod
    def _settle(looks: int = 3) -> None:
        """Return once every other thread is parked in a lock or a queue and none of them moved between looks. A
        thread inside a system call (a file read) is not parked, however still its frame looks, unless it stays so for
        STUCK looks: then it waits for a bare lock this list does not know."""
        me, last, same, still = threading.get_ident(), None, 0, 0
        while same < looks:
            time.sleep(0.00005)
            snap, parked = {}, True
            for t, f in sys._current_frames().items():
                if t != me:
                    snap[t] = (id(f), f.f_lasti)
                    parked = parked and (f.f_code.co_filename in PARKED or f.f_code in BARE)
            still = still + 1 if snap == last else 0
            same = same + 1 if parked and snap == last else 0
            if still > STUCK:
                return
            last = snap

    def run(self, fn: Callable[[], Any]) -> Any:
        box: dict[str, Any] = {}

        def work() -> None:
            try:
                box["value"] = fn()
            except BaseException as e:  # noqa: BLE001  handed to the caller below
                box["error"] = e

        th = threading.Thread(target=work, daemon=True)
        switch = sys.getswitchinterval()
        sys.setswitchinterval(1e-4)
        try:
            th.start()
            idle = time.monotonic()
            while th.is_alive():
                self._settle()
                if self._far():  # a long jump over a thread that was only slow to wake would skip its work
                    self._settle(60)
                if self._step():
                    idle = time.monotonic()
                elif time.monotonic() - idle > 300:
                    for f in sys._current_frames().values():
                        traceback.print_stack(f, limit=6)
                    raise RuntimeError("the model stands still: a thread waits for something no clock event ends")
        finally:
            sys.setswitchinterval(switch)
        if "error" in box:
            raise box["error"]
        return box["value"]

    def wait(self, fs: Any, timeout: Optional[float] = None, return_when: str = ALL_COMPLETED) -> Any:
        """concurrent.futures.wait with its timeout in virtual seconds."""
        if timeout is None:
            return real_wait(fs, return_when=return_when)
        fs, ev = list(fs), self.timer(timeout)
        left = [len(fs)]
        lock = threading.Lock()

        def one(_f: Any) -> None:
            with lock:
                left[0] -= 1
                if left[0] == 0:
                    ev.set()

        for f in fs:
            f.add_done_callback(one)
        ev.wait()
        done = {f for f in fs if f.done()}
        return DoneAndNotDoneFutures(done, set(fs) - done)


# ---------------------------------------------------------------- the outside world

@dataclass(frozen=True)
class Source:
    """One source: seconds per search, and per file its MB, MB/s of one connection, fixed seconds and local work."""
    host: str
    media: frozenset[str]
    search_s: float
    mb: float
    conn: float
    fixed_s: float
    local_s: float
    parts: int = 1
    rich: float = 1.0  # how much of what is asked for a search finds


BOTH, VIDEO, IMAGE = frozenset({"video", "image"}), frozenset({"video"}), frozenset({"image"})
# file sizes and seconds fitted to the log of dunkirk_src1 (449 files, 4.2 GB, mean seconds per source)
SOURCES: dict[str, Source] = {
    "youtube": Source("youtube", VIDEO, 5, 32, 0.45, 14, 16, parts=3, rich=2.6),
    "wikimedia": Source("upload.wikimedia.org", BOTH, 1.0, 12, 0.5, 2, 4, rich=2.5),
    "webimage": Source("web", IMAGE, 1.5, 0.8, 0.8, 2, 1),
    "openverse": Source("api.openverse.org", IMAGE, 1.0, 0.8, 0.8, 2, 1),
    "archive": Source("archive.org", BOTH, 2.5, 22, 0.4, 12, 10),
    "nara": Source("catalog.archives.gov", BOTH, 2.0, 6, 0.9, 3, 3, rich=0.6),
    "nasa": Source("images-api.nasa.gov", BOTH, 1.5, 28, 0.6, 4, 8, rich=0.3),
    "pexels": Source("videos.pexels.com", BOTH, 1.0, 9, 1.2, 1, 4),
    "pixabay": Source("pixabay.com", BOTH, 1.0, 11, 0.9, 1, 4),
}


@dataclass(frozen=True)
class World:
    """Everything the model assumes. The defaults are the measured figures; see CHECKS for each run's own."""
    shots: int = 135  # 11 minutes at the measured 4.9 s a shot
    graphics: float = 0.1  # share of shots that need no sourced picture
    hard: float = 0.6  # share of shots whose first search finds nothing that passes
    seed: int = 1
    file_size: float = 1.0  # against the files of dunkirk_src1
    line_mb_s: float = 4.0
    llm_slots: int = 8  # calls at once at the provider that serves every text and vision seat
    judge_s: float = 8.0
    writer_s: float = 40.0  # editor seat: scene brief and prompt rewrite of a still
    director_s: float = 10.0
    look_s: float = 8.0
    still_s: float = 60.0
    still_slots: int = 3
    stills_per_hour: int = 72  # 290 credits an hour at 4 a still
    still_pass: float = 0.5
    stall: float = 0.012  # share of files that hang for minutes
    cpu_slots: int = 6
    frames_s: float = 25.0  # keyframes of one video: the log shows 1.8 min a shot between its last file and the next
    ahead: bool = True  # score a shot as soon as its candidates are ready (code that can)
    fixed_search: bool = False  # every query is sent and answered: what a shot finds no longer hangs on which host was
    # quickest, whose turn the last of a budget came on or when a slow source was stopped, so two runs can be compared pick by pick
    one_by_one: bool = False  # code before 2026-12-04: a shot's files one after another, eight of them always


class Adapter:
    uses_real_thing = False
    matches_description = True
    classes = base.SOURCE_CLASSES

    def __init__(self, name: str, sim: "Sim") -> None:
        self.name, self.sim, self.src = name, sim, SOURCES[name]
        self.media = set(self.src.media)

    def search(self, query: str, media: str, n: int, settings: Any, shot: Any = None, **_: Any) -> list[Any]:
        with throttle.slot(self.src.host, max_wait=1e6 if self.sim.world.fixed_search else throttle.MAX_WAIT_S):
            self.sim.clock.sleep(self.src.search_s)
        self.sim.count("search", self.name)
        found = int(unit("found", self.name, query, media) * (n + 2) * self.src.rich)
        return [base.RawResult(source=self.name, url=f"https://{self.name}.test/{base.url_hash(f'{query}|{media}|{i}')}",
                               title=f"{query} {i}", media=media, width=1920, height=1080, duration=60.0)
                for i in range(min(found, n))]

    def fetch(self, raw: Any, out_dir: Path, shot: Shot, settings: Any) -> list[Candidate]:
        sim, src, key = self.sim, self.src, raw.url
        size = src.mb * sim.world.file_size * min(6.0, -math.log(1 - unit("size", key))) * (0.15 if raw.media == "image" and src.media == BOTH else 1)
        stall = 300 + 500 * unit("stall_s", key) if unit("stall", key) < sim.world.stall else 0.0
        if self.name == "youtube":
            with throttle.slot("youtube", max_wait=1e6):
                sim.clock.sleep(src.fixed_s / 3)
            sim.seats.vision_json("cheap_classifier", "segment", "", key, [], "sourcing")
        else:
            with throttle.slot(src.host, max_wait=1e6 if sim.world.fixed_search else 60):
                sim.clock.sleep(src.fixed_s)
        for k in range(src.parts):
            hold = (throttle.download_slot("youtube", settings.sources.youtube_download_workers, max_wait=1e6)
                    if self.name == "youtube" else contextlib.nullcontext())
            with hold, throttle.paced(src.host, max_wait=1e6):
                sim.clock.transfer(size / src.parts, src.conn)
                sim.clock.sleep(stall if k == 0 else 0)
        sim.local(src.local_s)
        sim.count("fetch", self.name)
        if unit("broken", key) < 0.08:
            raise base.Rejected("no usable file")
        return [Candidate(id="x", source=SourceKind(self.name), url=raw.url, local_path=f"{key}.mp4", media=raw.media,
                          out_point=12.0, width=1920, height=1080, licence="Public domain", title=f"asset {key}")]


class Seats:
    """Every seat, with the provider's parallel call limit in front as providers.base has it."""

    def __init__(self, sim: "Sim") -> None:
        self.sim, w = sim, sim.world
        self.llm, self.stills = threading.BoundedSemaphore(w.llm_slots), threading.BoundedSemaphore(w.still_slots)
        self.hours: Counter[int] = Counter()

    def providers_for(self, role: str) -> list[Any]:
        n = self.sim.world.still_slots if role == "image" else self.sim.world.llm_slots
        return [SimpleNamespace(options={"max_concurrency": n}, configured=True)]

    def is_real(self, role: str) -> bool:
        return True

    def _ask(self, seconds: float, *key: Any) -> None:
        with self.llm:
            self.sim.clock.sleep(seconds * (0.6 + 0.8 * unit("latency", *key)))

    def llm_json(self, role: str, task: str, system: str, user: str, stage: str, **_: Any) -> Any:
        self._ask(self.sim.world.director_s if role == "director" else self.sim.world.writer_s, role, user)
        self.sim.count(role, task, hashlib.sha1(user.encode()).hexdigest()[:10])
        if task == "requery":
            sid = re.search(r"number (\d+)", user).group(1)
            return {"queries": [f"harbour convoy {sid} {w}" for w in ("arrival", "crew", "quayside")]}
        if task == "ai_scene_brief":
            sid = re.search(r"number (\d+)", user)
            return {"agent": "a crew", "action": "unload", "object": "crates", "place": "a harbour", "era": "1940",
                    "people": [], "moment": f"A crew unloads crates on quay number {sid.group(1) if sid else 0}"}
        return {"prompt": user.split("Prompt: ", 1)[1].split("\n")[0], "removed": []}

    def vision_json(self, role: str, task: str, system: str, prompt: str, images: list[str], stage: str,
                    intent: str = "", details: Any = None, fresh: bool = False) -> Any:
        ai = next((Path(p).name for p in images if Path(p).parent.name == "ai"), "")
        m = re.search(r"asset (https://\S+?)[\s\"'.,;)]", prompt + " ")
        sid = re.search(r"number (\d+)", intent or prompt)
        what = ai or (m.group(1) if m else hashlib.sha1(prompt.encode()).hexdigest()[:10])
        self._ask(self.sim.world.look_s if role == "cheap_classifier" else self.sim.world.judge_s, role, task, what, sid)
        self.sim.count(role, task, what, sid.group(1) if sid else "")
        if task == "ai_check":
            return {"answers": {q: {"ok": True, "reason": ""} for q in self.sim.questions}}
        if role != "judge":
            return {}
        return {"score": self.sim.score(what, sid.group(1), bool(ai)), "reason": f"seen {what[-8:]}", "rejects": []}

    def image(self, prompt: str, out: Path, stage: str, negative_prompt: str = "", note: str = "image") -> Any:
        w, clock = self.sim.world, self.sim.clock
        with self.stills:
            while True:
                hour = int(clock.now // 3600)
                with self.sim.lock:
                    if self.hours[hour] < w.stills_per_hour:
                        self.hours[hour] += 1
                        break
                clock.sleep(min(120.0, max(10.0, (hour + 1) * 3600 - clock.now)))
            clock.sleep(w.still_s * (0.7 + 0.6 * unit("still", out.name)))
        self.sim.count("image", out.name)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(self.sim.png)
        return out, False


class Log:
    def __init__(self, clock: Clock) -> None:
        self.rows: list[tuple[float, str, dict[str, Any]]] = []
        self.clock = clock

    def _add(self, msg: str, **kw: Any) -> None:
        self.rows.append((self.clock.now, msg, kw))

    info = warn = error = debug = _add


# ---------------------------------------------------------------- one run

@dataclass
class Result:
    sourcing_min: float
    judge_min: float
    calls: Counter  # what was asked of the world, by kind: the spend
    picks: list[tuple[Any, ...]]
    shotlist: ShotList
    log: list[tuple[float, str, dict[str, Any]]] = field(repr=False, default_factory=list)
    mb: float = 0.0
    marks: list[tuple[str, float, float]] = field(default_factory=list)  # step of the judge stage, from and to minute

    @property
    def total(self) -> float:
        return self.sourcing_min + self.judge_min


class Sim:
    def __init__(self, world: World, work: Path) -> None:
        from vidbush.judge.ai_checks import QUESTIONS
        from PIL import Image
        self.world, self.work, self.clock = world, work, Clock(world.line_mb_s)
        self.lock, self.calls, self.questions = threading.Lock(), Counter(), list(QUESTIONS)
        self.cpu = threading.BoundedSemaphore(world.cpu_slots)
        buf = io.BytesIO()
        Image.new("RGB", (1920, 1080), (90, 110, 130)).save(buf, "PNG")
        self.png = buf.getvalue()
        self.seats = Seats(self)
        self.spans: dict[str, tuple[float, float]] = {}
        self.adapters = [Adapter(n, self) for n in SOURCES]

    def count(self, *key: Any) -> None:
        with self.lock:
            self.calls[key] += 1

    def local(self, seconds: float) -> None:
        with self.cpu:
            self.clock.sleep(seconds)

    def score(self, what: str, sid: str, ai: bool) -> float:
        u, v = unit("score", self.world.seed, what, sid), unit("points", what, sid)
        if ai:
            return round(72 + 20 * v if u < self.world.still_pass else 30 + 35 * v, 1)
        hard = unit("hard", self.world.seed, sid) < self.world.hard
        passes = 0.02 if hard else 0.45
        return round(70 + 28 * v if u < passes else 55 + 14 * v if u < passes + 0.05 else 5 + 44 * v, 1)

    def film(self) -> ShotList:
        """Shots of about 5 s in beats of one to three; a share of them graphics, one in twenty a planned AI still."""
        shots, t, beat = [], 0.0, 0
        for i in range(self.world.shots):
            u, d = unit("type", self.world.seed, i), round(3.2 + 3.4 * unit("length", i), 2)
            beat += unit("beat", i) < 0.55
            typ = (ShotType.motion_graphic if u < self.world.graphics
                   else ShotType.ai_image if u < self.world.graphics + 0.05 and t > 20
                   else ShotType.image if u < 0.35 else ShotType.footage)
            shots.append(Shot(id=f"shot_{i:03d}", index=i, beat_id=f"b{beat}", scene_id=f"s{beat // 8}", start=round(t, 2),
                              end=round(t + d, 2), duration=d, type=typ, must_show=["harbour", "convoy"],
                              intent=f"Convoy ships unload in the harbour at quay number {i}",
                              must_avoid=["modern ships"] if unit("avoid", i) < 0.2 else [],
                              queries=[f"harbour convoy {i} {w}" for w in ("ships", "unloading", "1940")]))
            t += d
        return ShotList(project_id="model", duration=round(t, 2), shots=shots)

    @contextlib.contextmanager
    def patched(self) -> Iterator[None]:
        clock = self.clock
        shim = SimpleNamespace(monotonic=lambda: clock.now, time=lambda: clock.now, sleep=clock.sleep)

        def frames(c: Candidate, out: Any, play_s: float = 0.0) -> list[str]:
            self.local(self.world.frames_s if c.media == "video" else 1.5)
            c.keyframes = [f"{c.id}_k1.jpg"]
            return c.keyframes

        def prefilter(cands: list[Candidate], settings: Any, log: Any = None) -> list[Candidate]:
            clock.sleep(0.2 * sum(1 for c in cands if c.score is None and c.source != SourceKind.ai_image))
            return []

        def look(shot: Shot, raws: list[Any], settings: Any, words: str = "") -> dict[int, dict[str, Any]]:
            clock.sleep(2)
            self.seats.vision_json("cheap_classifier", "first_look", "", "|".join(r.url for r in raws), [], "sourcing")
            nothing = unit("nothing_fits", shot.id, len(shot.queries)) < 0.12
            return {i: {"fit": 0 if nothing else int(unit("fit", r.url) * 3), "kind": []} for i, r in enumerate(raws)}

        found: dict[tuple[Any, ...], list[Any]] = {}  # the search cache without its files

        def cache_get(adapter: str, query: str, media: str, n: int, settings: Any, variant: str = "") -> Any:
            hit = found.get((adapter, query.lower(), media, n, variant))
            return None if hit is None else [r.model_copy(deep=True) for r in hit]

        def cache_put(adapter: str, query: str, media: str, n: int, results: list[Any], settings: Any,
                      variant: str = "") -> None:
            found[(adapter, query.lower(), media, n, variant)] = [r.model_copy(deep=True) for r in results]

        throttle.reset()
        swaps = [(registry, "cache_get", cache_get), (registry, "cache_put", cache_put),
                 (throttle, "time", shim), (registry, "time", shim), (judge, "time", shim), (registry, "wait", clock.wait),
                 (registry, "active_adapters", lambda ctx: self._adapters(ctx)), (keyframes, "extract_keyframes", frames),
                 (director_loop, "apply_prefilter", prefilter), (firstlook, "look", look),
                 (judge, "local_reject", lambda c: None), (util.os, "fsync", lambda fd: None),
                 (util, "ffprobe", lambda path: {"format": {"duration": "12.0"}, "streams": []})]
        swaps += [(mod, name, self._timed(name, getattr(mod, name)))
                  for mod, name in ((director_loop, "_seed_ai"), (director_loop, "_prefilter_and_score"),
                                    (director_loop, "_requery"), (director_loop, "_select_all"),
                                    (classic_rulings, "enforce_rulings"))]
        if self.world.fixed_search:
            swaps += [(registry, "enough_results", lambda per, cap: False), (throttle, "take_budget", lambda *a, **k: True),
                      (registry, "straggler_grace", lambda elapsed: 1e6)]
        if self.world.one_by_one:
            swaps += [(registry, "SHOT_FETCH_WORKERS", 1), (firstlook, "fetch_cap", lambda media, cap, plan: cap)]
        with contextlib.ExitStack() as stack:
            for obj, name, new in swaps:
                stack.enter_context(mock.patch.object(obj, name, new))
            yield
        throttle.reset()

    def _timed(self, name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        def timed(*a: Any, **k: Any) -> Any:
            t = self.clock.now
            try:
                return fn(*a, **k)
            finally:
                with self.lock:
                    was = self.spans.get(name, (t, t))
                    self.spans[name] = (min(was[0], t), max(was[1], self.clock.now))
        return timed

    def _adapters(self, ctx: Any) -> list[Adapter]:
        throttle.configure(ctx.settings.sources)
        return self.adapters

    def context(self) -> Any:
        s = load_settings(ROOT, use_dotenv=False)
        s.offline = True
        s.output_folder, s.data_folder = str(self.work / "output"), str(self.work / "data")
        s.source_cache_folder = str(self.work / "cache")
        script = self.work / "script.md"
        script.write_text("# Harbour\n\nThe convoy came in.", encoding="utf-8")
        ctx = build_context(s, create_project(s, "model", InputMode.script, script_path=str(script), seed=1), echo=False)
        ctx.seats, ctx.log = self.seats, Log(self.clock)
        return ctx

    def run(self) -> Result:
        ctx, sl = self.context(), self.film()
        with self.patched():
            ctx.stage = "sourcing"
            ctx.extra["judge_follows"] = self.world.ahead
            sl = self.clock.run(lambda: source(sl, ctx))
            t1 = self.clock.now
            ctx.stage = "judge"
            sl = self.clock.run(lambda: director_loop.judge_and_select(sl, ctx))
        picks = [(s.id, s.start, s.end, s.type.value, s.selected, s.judge_score, tuple(s.flags), s.judge_notes)
                 for s in sl.shots]
        return Result(t1 / 60, (self.clock.now - t1) / 60, self.calls, picks, sl, ctx.log.rows, self.clock.moved_mb,
                      [(k.strip("_"), a / 60, b / 60) for k, (a, b) in self.spans.items()])


def simulate(world: World) -> Result:
    with tempfile.TemporaryDirectory(prefix="vidbush_model_", ignore_cleanup_errors=True) as tmp:
        return Sim(world, Path(tmp)).run()


# ---------------------------------------------------------------- report

# (run, world, measured sourcing minutes, measured judge minutes); None where the log has no clean figure
CHECKS = [
    ("dunkirk_src1: 90 shots, laptop nearly free", World(shots=90, hard=0.94, graphics=0), 71, None),
    ("dunkirk_prod1: laptop and line shared with two films, slow relay, files one by one",
     World(shots=90, hard=0.97, graphics=0, line_mb_s=2.2, frames_s=20, llm_slots=6, judge_s=20, writer_s=45, look_s=14, director_s=22,
           still_s=35, still_pass=0.4, cpu_slots=2, one_by_one=True), 119, 417),
    ("alaska_run3: 126 shots, light files, files one by one",
     World(shots=126, hard=0.35, file_size=0.1, frames_s=3, judge_s=14, writer_s=75, director_s=9, still_s=40, still_pass=0.35, one_by_one=True),
     None, 148),
]
# stages the model does not cover, minutes for an 11 minute film: the measured runs scaled by film length
OTHER = {"narration": 5, "shotlist": 12, "visuals and motion": 5, "mix": 3, "assembly": 13, "packaging": 43}


def phases(r: Result) -> str:
    """Minutes from the start: downloads of sourcing, second searches, then what follows them."""
    def last(msg: str, before: float = 1e12) -> float:
        return max((t for t, m, _ in r.log if m == msg and t <= before), default=0.0) / 60
    marks = ", ".join(f"{name} {a:.0f} to {b:.0f}" for name, a, b in r.marks)
    return f"last file of sourcing at {last('source asset fetched', r.sourcing_min * 60):.0f}, {marks}"


def spend(r: Result) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for key, n in r.calls.items():
        out[key[0]] += n
    return dict(out)


def fingerprint(r: Result) -> str:
    """Equal for two runs that picked the same pictures, scores, flags and notes and asked the same of every seat and
    source. Compare runs with fixed_search: a real search budget goes to whoever asks first."""
    picks, calls = (hashlib.sha1(repr(x).encode()).hexdigest()[:12] for x in (r.picks, sorted(r.calls.items(), key=repr)))
    return f"{len(r.picks)} picks {picks}, {sum(r.calls.values())} calls {calls}"


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", type=int, nargs="*", metavar="RUN", help="measured runs by number, all without one")
    ap.add_argument("--what-if", action="store_true")
    ap.add_argument("--shots", type=int, default=World.shots)
    ap.add_argument("--hard", type=float, default=World.hard)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--set", action="append", default=[], metavar="FIELD=NUMBER", help="another World field")
    ap.add_argument("--picks", choices=("serial", "scheduled"), help="print a fingerprint of picks and calls, "
                    "sourced and judged one shot after another or as the pipeline does")
    a = ap.parse_args(argv)
    if a.check is not None:
        for name, world, src, jud in [CHECKS[i] for i in a.check or range(len(CHECKS))]:
            r = simulate(world)
            print(f"{name}\n  sourcing {r.sourcing_min:.0f} min (measured {src or '-'}), judge {r.judge_min:.0f} min "
                  f"(measured {jud or '-'}), {r.mb / 1000:.1f} GB, {spend(r)}", flush=True)
        return
    more = {k: type(getattr(World, k))(float(v)) for k, v in (x.split("=") for x in a.set)}
    world = World(shots=a.shots, hard=a.hard, seed=a.seed, **more)
    if a.picks:
        world = replace(world, fixed_search=True, ahead=a.picks == "scheduled")
        if a.picks == "serial":
            registry._workers, director_loop.RESOLVE_WORKERS = lambda: 1, 1
        r = simulate(world)
        print(f"{world.shots} shots, seed {world.seed}, {a.picks}: {fingerprint(r)}, {r.total:.0f} min", flush=True)
        return
    r = simulate(world)
    rest = sum(OTHER.values())
    print(f"{world.shots} shots, {world.hard:.0%} hard {more or ''}: sourcing {r.sourcing_min:.0f} min, judge {r.judge_min:.0f} min, "
          f"other stages {rest} min, film {(r.total + rest) / 60:.1f} h\n  {phases(r)}\n  {spend(r)}", flush=True)
    if a.what_if:
        for name, change in {"no file stalls": {"stall": 0.0}, "line 40 MB/s": {"line_mb_s": 40.0},
                             "no hourly still limit": {"stills_per_hour": 10 ** 6}, "stills at once 30": {"still_slots": 30},
                             "model calls at once 80": {"llm_slots": 80}, "local work free": {"cpu_slots": 100}}.items():
            x = simulate(replace(world, **change))
            print(f"  {name}: {r.total - x.total:+.0f} min saved (sourcing {x.sourcing_min:.0f}, judge {x.judge_min:.0f})",
                  flush=True)


if __name__ == "__main__":
    main()
