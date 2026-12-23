"""Re-judge the pictures that already carry blind marks and compare the prompt sets (vidbush/prompt_set.py).

python scripts/judge_blind_replay.py [<blind run folder>] [--live] [--cost-cap 0.50] [--settings-root <checkout>]
    [--sets default,fit] [--save out.json] [--rows hybrid_r2,hybrid_r1,classic_r2]

A blind run holds keys/<film>_<round>.json (which arm each letter was), verdicts_<film>_<round>.json (the mark of
each letter) and run/<passage>/ (the shot list shown, its script and narration); the classic arm is the finished film
in --films. Only real pictures that the judge had scored count, each picture and shot pair judged once. --rows picks
the arm and round (default hybrid_r2; a later one leaves out the pairs of the ones before it).

A folder with pairs.json and marks.json is a marked test set of its own (small frames, the shot and picture records,
the words, one settled mark each; run/<film>/work holds each film's script and narration): --rows is not used then.
The set of 100 pairs from eight films: python scripts/judge_blind_replay.py C:/projects/vidbush_worktrees/judge_marks Per prompt set it prints the seconds
marked fits, loose and wrong at or above 70 and below 70: a better judge moves fits up and wrong down.

The default is a dry run: the number of calls, their estimated cost, and the bands of the stored scores. --live
calls the judge seat; replies are cached, so a run stopped by the cap goes on where it stopped.

A third of the pictures is held back (held_back, by a hash of the picture, fixed before any wording was tuned) and
reported beside the rest, so a wording fitted to the marks it was tuned on shows. --save writes every verdict.
"""
from __future__ import annotations

import argparse
import hashlib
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

FILMS = {"alaska_v3": "alaska_run3", "dunkirk_v3": "dunkirk_prod1"}  # marked film: its classic arm
FILMS_ROOT = "E:/coding projects/Vidbush/output"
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


def held_back(r: Row) -> bool:
    """One picture in three, whichever shots it was shown in: never read while a wording is tuned."""
    asset = r.cand.url or r.cand.title or r.cand.id
    return int(hashlib.sha1(asset.encode("utf-8")).hexdigest(), 16) % 3 == 0


def load_rows(root: Path, which: str = "hybrid_r2", films: Path = Path(FILMS_ROOT)) -> list[Row]:
    """The marked real pictures of each <arm>_<round> in which, one row per key row; passage is the folder of the
    shot list, a passage of the blind run or a finished classic film."""
    def read(p: Path) -> Any:
        return json.loads(p.read_text(encoding="utf-8"))
    rows: list[Row] = []
    lists: dict[Path, dict[str, Shot]] = {}
    for name in which.split(","):
        arm, rnd = name.strip().rsplit("_", 1)
        known = {r.pair for r in rows}
        for film, classic in FILMS.items():
            marks = {v["row"]: v for v in read(root / f"verdicts_{film}_{rnd}.json")["verdicts"]}
            for rid, key in read(root / "keys" / f"{film}_{rnd}.json").items():
                letter = next((x for x, a in key["letters"].items() if a == arm), None)
                if letter is None or rid not in marks:
                    continue
                passage = classic if arm == "classic" else rid.rsplit("_", 1)[0]
                path = (films / classic / "shotlist.json" if arm == "classic" else
                        root / "run" / passage / ("rendered.json" if rnd == "r1" else f"rendered_{rnd}.json"))
                if path not in lists:
                    lists[path] = {s.id: s for s in read_model(path, ShotList).shots}
                shot = lists[path].get(key["shots"][arm])
                cand = shot.selected_candidate() if shot is not None else None
                if cand is not None and J.is_real(cand) and cand.score is not None:
                    row = Row(passage, shot, cand, marks[rid][letter], float(key["seconds"]))
                    if row.pair not in known:
                        rows.append(row)
    return rows


def load_marks(root: Path) -> list[Row]:
    """The rows of a marked test set; passage is the film."""
    marks = {m["id"]: m["mark"] for m in json.loads((root / "marks.json").read_text(encoding="utf-8"))}
    rows = []
    for p in json.loads((root / "pairs.json").read_text(encoding="utf-8")):
        shot = Shot.model_validate(p["shot"])
        cand = shot.selected_candidate()
        cand.keyframes = [str(root / k) for k in cand.keyframes]
        rows.append(Row(p["film"], shot, cand, marks[p["id"]], float(p["seconds"])))
    return rows


def passage_context(root: Path, passage: str, seats: Any = None, settings: Any = None) -> Any:
    """What the judge reads of a stage context, from the passage's (or classic film's) own script and narration."""
    folder = root / "run" / passage
    if not folder.exists():
        folder = Path(FILMS_ROOT) / passage

    def maybe_load(name: str, model: Any) -> Any:
        p = folder / "work" / f"{name}.json"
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


def split_lines(rows: list[Row], scores: dict[tuple[str, str, str], Optional[float]]) -> str:
    """The bands of all rows, then the fitting share of passed time and the fits kept, tuned and held-back rows apart."""
    out = band_lines(rows, scores)
    for label, part in (("all rows", rows), ("tuning rows", [r for r in rows if not held_back(r)]),
                        ("held-back rows", [r for r in rows if held_back(r)])):
        judged = [r for r in part if scores.get(r.pair) is not None]
        passed = [r for r in judged if (scores[r.pair] or 0) >= PASS]
        on_screen, fits = sum(r.seconds for r in passed), sum(r.seconds for r in judged if r.mark == "fits")
        good = sum(r.seconds for r in passed if r.mark == "fits")
        out.append(f"  {label}: {good:.1f} of {on_screen:.1f} s passed fit"
                   + (f" ({100 * good / on_screen:.0f}%)" if on_screen else "")
                   + f", {good:.1f} of {fits:.1f} s of fits kept" + (f" ({100 * good / fits:.0f}%)" if fits else ""))
    return "\n".join(out)


def estimate_usd(pairs: list[Row], root: Path, settings: Any) -> Optional[float]:
    """Cost of judging pairs once under the active prompt set, at the dearest price_per_mtok of the judge seat;
    None when no entry has one."""
    prices = [e["options"]["price_per_mtok"] for e in settings.seats.get("roles", {}).get("judge") or []
              if (e.get("options") or {}).get("price_per_mtok")]
    if not prices:
        return None
    system = J.judge_system()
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
                scores: dict[tuple[str, str, str], Optional[float]], saved: Optional[list[dict[str, Any]]] = None) -> None:
    """Judge every pair under the active prompt set, as the judge stage does, into scores (0 for a hard reject,
    which the film never uses) and the verdicts themselves into saved."""
    for passage in dict.fromkeys(r.passage for r in pairs):
        mine = [r for r in pairs if r.passage == passage]
        fresh = [r.cand.model_copy(deep=True, update={"score": None, "judge_reason": "", "reject_reason": None})
                 for r in mine]
        J.score_many([(r.shot, c) for r, c in zip(mine, fresh)], passage_context(root, passage, seats, settings))
        for r, c in zip(mine, fresh):
            scores[r.pair] = 0.0 if c.reject_reason else c.score
            if saved is not None:
                saved.append({"set": prompt_set.active() or "default", "passage": r.passage, "shot": r.shot.id,
                              "picture": r.cand.id, "title": r.cand.title, "held_back": held_back(r), "mark": r.mark,
                              "stored": r.cand.score, "score": c.score, "reject": c.reject_reason,
                              "reason": c.judge_reason})


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default="C:/projects/vidbush_worktrees/p1_scratch")
    ap.add_argument("--live", action="store_true", help="call the judge seat (paid)")
    ap.add_argument("--cost-cap", type=float, default=0.50, help="USD for the whole live run")
    ap.add_argument("--settings-root", default="", help="checkout with .env and config (default: this one)")
    ap.add_argument("--rows", default="hybrid_r2", help="comma list of <arm>_<round>")
    ap.add_argument("--sets", default=",".join(n or "default" for n in prompt_set.KNOWN), help="prompt sets to run")
    ap.add_argument("--concurrency", type=int, default=0, help="judge calls at once in this run (default: seats.yaml)")
    ap.add_argument("--save", default="", help="JSON file for every verdict of a live run")
    a = ap.parse_args(argv)
    a.sets = ["" if n.strip() == "default" else n.strip() for n in a.sets.split(",") if n.strip()]
    root = Path(a.folder)
    settings = load_settings(Path(a.settings_root) if a.settings_root else ROOT, use_dotenv=a.live)
    rows = load_marks(root) if (root / "marks.json").exists() else load_rows(root, a.rows)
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
    print(split_lines(rows, {r.pair: r.cand.score for r in unique}))

    before = prompt_set.active()
    try:
        if not a.live:
            total = 0.0
            for name in a.sets:
                prompt_set.use(name)
                usd = estimate_usd(pairs, root, settings)
                total += usd or 0.0
                print(f"prompt set {name or 'default'}: {len(pairs)} calls, "
                      + (f"about {usd:.3f} USD" if usd is not None else "no price_per_mtok on the judge seat"))
            print(f"dry run, no call made: {len(pairs) * len(a.sets)} calls, about {total:.2f} USD "
                  f"(cap {a.cost_cap:.2f}); --live judges them")
            return 0
        return _live(a, root, settings, rows, pairs)
    finally:
        prompt_set.use(before)


def _live(a: argparse.Namespace, root: Path, settings: Any, rows: list[Row], pairs: list[Row]) -> int:
    from vidbush.providers.base import CostCapReached, CostTracker, ProviderError
    from vidbush.providers.seats import Seats
    if a.concurrency:
        for e in settings.seats.get("roles", {}).get("judge") or []:
            e["options"] = {**(e.get("options") or {}), "max_concurrency": a.concurrency}
    seats = Seats(settings, CostTracker("judge_blind_replay"))
    seats.cost_cap = a.cost_cap
    if not seats.is_real("judge"):
        print("no configured judge provider: a mock score says nothing about the prompts")
        return 1
    stopped, saved = "", []
    for name in a.sets:
        prompt_set.use(name)
        scores: dict[tuple[str, str, str], Optional[float]] = {}
        try:
            judge_pairs(pairs, root, seats, settings, scores, saved)
        except (CostCapReached, ProviderError) as e:
            stopped = str(e)
        print(f"prompt set {name or 'default'}" + (" (incomplete)" if stopped else ""))
        print(split_lines(rows, scores))
        if a.save:
            Path(a.save).write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
        if stopped:
            break
    print(f"cost {seats.tracker.total_usd:.4f} USD" + (f"; stopped: {stopped}" if stopped else ""))
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
