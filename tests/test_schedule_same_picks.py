"""The faster schedule of sourcing and judging changes when things happen, never what: the same picks, scores, flags and
notes in the same order, and the same calls to every source and seat (the spend), as one shot after another.

Both runs use the real source_all and judge_and_select on the made-up film of scripts/timing_model.py."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import timing_model as M  # noqa: E402

from vidbush.judge import ahead  # noqa: E402
from vidbush.source import registry  # noqa: E402


def one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ahead, "RESOLVE_SHOTS", 1)
    monkeypatch.setattr(registry, "_workers", lambda: 1)
    for gate in ("_FETCHING", "_SEARCHING", "_FRAMES"):
        monkeypatch.setattr(registry, gate, threading.BoundedSemaphore(1))


@pytest.mark.parametrize("seed", [1, 2])
def test_same_picks_same_spend_same_notes_in_less_time(seed: int, monkeypatch: pytest.MonkeyPatch) -> None:
    world = M.World(shots=16, seed=seed, fixed_search=True)
    fast = M.simulate(world)
    with monkeypatch.context() as m:
        one_by_one(m)
        slow = M.simulate(M.replace(world, ahead=False))
    assert fast.picks == slow.picks
    assert fast.calls == slow.calls
    assert fast.calls and any("requery" in str(p) for p in fast.picks)  # the film did exercise second searches
    assert fast.total < slow.total * 0.6


def test_the_clock_shares_the_line_and_keeps_order() -> None:
    clock, seen = M.Clock(4.0), []

    def job(name: str, seconds: float, mb: float) -> None:
        clock.sleep(seconds)
        clock.transfer(mb, 10.0)
        seen.append((name, clock.now))

    def both() -> None:
        threads = [threading.Thread(target=job, args=a) for a in (("a", 0, 40), ("b", 0, 40), ("c", 100, 4))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    clock.run(both)
    at = dict(seen)
    assert at["a"] == pytest.approx(20, abs=1) and at["b"] == pytest.approx(20, abs=1)  # 80 MB at 4 MB/s
    assert at["c"] == pytest.approx(101, abs=1)


def test_a_thread_the_clock_wakes_reads_the_new_time() -> None:
    clock, seen = M.Clock(4.0), []

    class Woken:
        def set(self) -> None:
            seen.append(clock.now)
    clock._moving[1] = [4.0, 10.0, Woken()]
    clock._step()
    assert seen == [1.0]


def test_the_fingerprint_changes_with_a_pick_or_a_call() -> None:
    def run(pick: str, n: int) -> M.Result:
        return M.Result(1.0, 1.0, M.Counter({("judge", "score"): n}), [("shot_000", pick)], None)
    assert M.fingerprint(run("a", 1)) == M.fingerprint(run("a", 1))
    assert len({M.fingerprint(run(p, n)) for p, n in (("a", 1), ("b", 1), ("a", 2))}) == 3
