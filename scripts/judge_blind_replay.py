"""Re-judge the pictures that already carry blind marks and compare the prompt sets (vidbush/prompt_set.py).

python scripts/judge_blind_replay.py [<blind run folder>] [--live] [--cost-cap 0.50] [--settings-root <checkout>]

A blind run holds keys/<film>_r2.json (which arm each letter was), verdicts_<film>_r2.json (the mark of each
letter) and run/<passage>/ (the shot list shown, its script and narration). Only real pictures of the hybrid arm
that the judge had scored count, each picture and shot pair judged once. Per prompt set it prints the seconds
marked fits, loose and wrong at or above 70 and below 70: a better judge moves fits up and wrong down.

The default is a dry run: the number of calls, their estimated cost, and the bands of the stored scores. --live
calls the judge seat; replies are cached, so a run stopped by the cap goes on where it stopped.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # this checkout's vidbush, not an installed one

from vidbush import prompt_set  # noqa: E402
from vidbush.config import load_settings  # noqa: E402
from vidbush.judge import judge as J  # noqa: E402
from vidbush.models import Candidate, Shot, ShotList  # noqa: E402
from vidbush.util import NullLogger, read_model  # noqa: E402

FILMS = ("alaska_v3", "dunkirk_v3")
PASS = 70.0
MARKS = ("fits", "loose", "wrong")
# shortcut: a call's image and reply tokens as the P1 judge calls averaged them (3,300 tokens in all), read the
# provider's own usage when the estimate must be exact
IMAGE_TOKENS, REPLY_TOKENS = 600, 700


class Row(NamedTuple):
    passage: str
    shot: Shot
    cand: Candidate
    mark: str
    seconds: float

    @property
    def pair(self) -> tuple[str, str, str]:
        return self.passage, self.shot.id, self.cand.id


def load_rows(root: Path) -> list[Row]:
    """The marked real pictures of the hybrid arm, round r2, one row per key row."""
    def read(p: Path) -> Any:
        return json.loads(p.read_text(encoding="utf-8"))
    rows, lists = [], {}
    for film in FILMS:
        marks = {v["row"]: v for v in read(root / f"verdicts_{film}_r2.json")["verdicts"]}
        for rid, key in read(root / "keys" / f"{film}_r2.json").items():
            letter = next((x for x, arm in key["letters"].items() if arm == "hybrid"), None)
            if letter is None or rid not in marks:
                continue
            passage = rid.rsplit("_", 1)[0]
            if passage not in lists:
                lists[passage] = {s.id: s for s in read_model(root / "run" / passage / "rendered_r2.json", ShotList).shots}
            shot = lists[passage].get(key["shots"]["hybrid"])
            cand = shot.selected_candidate() if shot is not None else None
            if cand is not None and J.is_real(cand) and cand.score is not None:
                rows.append(Row(passage, shot, cand, marks[rid][letter], float(key["seconds"])))
    return rows


def passage_context(root: Path, passage: str, seats: Any = None, settings: Any = None) -> Any:
    """What the judge reads of a stage context, from the passage's own script and narration."""
    def maybe_load(name: str, model: Any) -> Any:
        p = root / "run" / passage / "work" / f"{name}.json"
        return read_model(p, model) if p.exists() else None
    return SimpleNamespace(seats=seats, settings=settings, stage="judge", log=NullLogger(), maybe_load=maybe_load)


def band_lines(rows: list[Row], scores: dict[tuple[str, str, str], Optional[float]]) -> list[str]:
    """Seconds per mark at or above PASS and below it; rows without a score are named, never counted as low."""
    out = []
    for label, high in ((f">= {PASS:g}", True), (f"<  {PASS:g}", False)):
        c: Counter[str] = Counter()
        for r in rows:
            score = scores.get(r.pair)
            if score is not None and (score >= PASS) == high:
                c[r.mark] += r.seconds
        out.append(f"  {label}: " + ", ".join(f"{m} {c[m]:.1f} s" for m in MARKS))
    unscored = sum(r.seconds for r in rows if scores.get(r.pair) is None)
    return out + ([f"  not judged: {unscored:.1f} s"] if unscored else [])


def estimate_usd(pairs: list[Row], root: Path, settings: Any) -> Optional[float]:
    """Cost of judging pairs once under the active prompt set, at the dearest price_per_mtok of the judge seat;
    None when no entry has one."""
    prices = [e["options"]["price_per_mtok"] for e in settings.seats.get("roles", {}).get("judge") or []
              if (e.get("options") or {}).get("price_per_mtok")]
    if not prices:
        return None
    fable = prompt_set.active() in ("fable1", "fit")
    system = J.JUDGE_SYSTEM_FABLE1 if fable else J.JUDGE_SYSTEM
    ctxs = {r.passage: passage_context(root, r.passage) for r in pairs}
    beats = {p: J.narration_by_beat(c) for p, c in ctxs.items()}
    words = {p: J.narration_words(c) for p, c in ctxs.items()}
    prompt_tokens = 0.0
    for r in pairs:
        user = J.judge_prompt(r.shot, r.cand, beats[r.passage].get(r.shot.beat_id, ""),
                              J.spoken_in(words[r.passage], r.shot.start, r.shot.end), J.film_topic(ctxs[r.passage]))
        prompt_tokens += (len(system) + len(user)) / 4 + IMAGE_TOKENS
    return max((prompt_tokens * p["prompt"] + len(pairs) * REPLY_TOKENS * p["completion"]) / 1e6 for p in prices)


def judge_pairs(pairs: list[Row], root: Path, seats: Any, settings: Any,
                scores: dict[tuple[str, str, str], Optional[float]]) -> None:
    """Judge every pair under the active prompt set, as the judge stage does, into scores."""
    for passage in dict.fromkeys(r.passage for r in pairs):
        mine = [r for r in pairs if r.passage == passage]
        fresh = [r.cand.model_copy(deep=True, update={"score": None, "judge_reason": "", "reject_reason": None})
                 for r in mine]
        J.score_many([(r.shot, c) for r, c in zip(mine, fresh)], passage_context(root, passage, seats, settings))
        scores.update({r.pair: c.score for r, c in zip(mine, fresh)})


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default="C:/projects/vidbush_worktrees/p1_scratch")
    ap.add_argument("--live", action="store_true", help="call the judge seat (paid)")
    ap.add_argument("--cost-cap", type=float, default=0.50, help="USD for the whole live run")
    ap.add_argument("--settings-root", default="", help="checkout with .env and config (default: this one)")
    a = ap.parse_args(argv)
    root = Path(a.folder)
    settings = load_settings(Path(a.settings_root) if a.settings_root else ROOT, use_dotenv=a.live)
    rows = load_rows(root)
    unique = list({r.pair: r for r in rows}.values())
    pairs = []
    for r in unique:
        gone = [k for k in r.cand.keyframes if not Path(k).exists()]
        if gone or not r.cand.keyframes:
            print(f"missing keyframes: {r.passage} {r.shot.id} {r.cand.id}: {', '.join(gone) or 'none listed'}")
        if len(gone) < len(r.cand.keyframes):
            pairs.append(r)
    print(f"{len(rows)} marked rows, {len(unique)} picture and shot pairs, {len(pairs)} with a keyframe to judge")
    print("stored scores")
    print("\n".join(band_lines(rows, {r.pair: r.cand.score for r in unique})))

    before = prompt_set.active()
    try:
        if not a.live:
            total = 0.0
            for name in prompt_set.KNOWN:
                prompt_set.use(name)
                usd = estimate_usd(pairs, root, settings)
                total += usd or 0.0
                print(f"prompt set {name or 'default'}: {len(pairs)} calls, "
                      + (f"about {usd:.3f} USD" if usd is not None else "no price_per_mtok on the judge seat"))
            print(f"dry run, no call made: {len(pairs) * len(prompt_set.KNOWN)} calls, about {total:.2f} USD "
                  f"(cap {a.cost_cap:.2f}); --live judges them")
            return 0
        return _live(a, root, settings, rows, pairs)
    finally:
        prompt_set.use(before)


def _live(a: argparse.Namespace, root: Path, settings: Any, rows: list[Row], pairs: list[Row]) -> int:
    from vidbush.providers.base import CostCapReached, CostTracker, ProviderError
    from vidbush.providers.seats import Seats
    seats = Seats(settings, CostTracker("judge_blind_replay"))
    seats.cost_cap = a.cost_cap
    if not seats.is_real("judge"):
        print("no configured judge provider: a mock score says nothing about the prompts")
        return 1
    stopped = ""
    for name in prompt_set.KNOWN:
        prompt_set.use(name)
        scores: dict[tuple[str, str, str], Optional[float]] = {}
        try:
            judge_pairs(pairs, root, seats, settings, scores)
        except (CostCapReached, ProviderError) as e:
            stopped = str(e)
        print(f"prompt set {name or 'default'}" + (" (incomplete)" if stopped else ""))
        print("\n".join(band_lines(rows, scores)))
        if stopped:
            break
    print(f"cost {seats.tracker.total_usd:.4f} USD" + (f"; stopped: {stopped}" if stopped else ""))
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
