# Night 25 December: plan and state

Started 04:14 (laptop clock). Start of phase 3: 08:59 at the latest. Stop work 11:29, end 12:14.
Read this file again after every context compaction.

- Lead: Opus 5.6. Worktree `C:\projects\vidbush_worktrees\night25`, branch `night25/main` from 4345bef.
- Scratch, not in git: `C:\projects\vidbush_worktrees\night25_scratch` (DESIGN.md, CRITIC.md, FAULTS.md, CONTRACT.md,
  pack, sheets, balances, awake.pid).
- Builders: `n25_draw`, `n25_planner25`, `n25_fill`, `n25_faults` beside it, branches `night25/<name>`.
- The machine is shared with other sessions and slow: tests take three to five times as long as usual.

## What the review found (Phase 1)

Why alaska_prod4 is only decent, in order of importance (Fable as critic, both films side by side):

1. Numbers and comparisons are heard, never seen: designed 11 percent of the time, the benchmark 45. Nothing for 87 s.
2. The film is about a map and shows no readable one.
3. About 16 shots are pictures used before.
4. Picture and words out of step in places (the next sentence's subject, or the last one's).
5. Real people, headlines and documents are missing or replaced by generated ones.
6. Small pictures in dark frames, inset maps of a whole continent, no question or chapter card.

The planner of today would give this script 21 percent, half of it "one sticker, same corner, same length": 15 of 30
graphics are one-row number tables, and 0:29 to 1:59 stays empty. Numbers are decorated, no comparison is explained.
The benchmark is stronger in 9 of 12 minutes. Not to copy: template words left in, found figures that do not belong,
subtitles posing as graphics, cards that label two photos and compare nothing.

## Ranked list

| # | Item | What the viewer gains | Effort | Risk | Who | State |
|---|---|---|---|---|---|---|
| 1 | Graphics proposed from meaning by the director model, checked by code (shots/propose.py) | comparisons, shares, processes, people and places get shown | high | wrong or dull cards: code checks every figure, name, date | Opus, planner25 | merged 08:35; refused ones go back to the model twice; review faults being fixed (due 09:25) |
| 2 | New kinds: fact tile, share of a whole, step chain; panel forms of equals, size grid, name card | variety; a number looks designed, not a one-row table | high | looks: Fable directs | Opus, draw | merged 08:50 with the art director's notes; last look: every kind GO, four small fixes due 09:20 |
| 3 | Amount and rhythm from the script: 30 to 45 percent when rich in facts, no gap over 25 s, no kind over 30 percent | no dead minutes, room to breathe | medium | too much | Opus, planner25 | merged; Alaska 29.6 percent, longest gap 53 s, a map in the first five seconds |
| 4 | Two places drawn as outlines on one scale (shape_compare) | size is seen; the critic's first wish | medium | projection must be equal area | lead | done, `mg/layouts/shapes.py` |
| 5 | A picture at most twice in a film, and a repeat shows something new | no "seen that" | medium | more AI stills | Opus, fill | merged 08:04. Alaska repeats 11.0 to 5.7 percent; Dunkirk 34 to 31, it has only 22 usable real pictures |
| 6 | Layouts that need pictures are completed after the judge | split cards, numbers over footage, name cards | medium | face covered, wrong person | Opus, fill | merged 08:04, not yet seen on a real film |
| 7 | A film made again from an earlier one (jobs/remake.py) | prod5 costs little; later films too | low | stale verdicts | lead | done, `remake` |
| 8 | Weak pictures of prod4 searched again (list in CRITIC.md) | fewer wrong pictures | money | cap | lead, phase 3 | waits |
| 9 | Frame check paid twice; audit outside the cap; Elevate wait 26 min; settings leak; QA counts no layouts | money and time | medium | tests with fixed values | Opus, faults | merged 08:10 |
| 10 | A motif said three times keeps one form; a question gets a card its answer fills | the film feels built | medium | planner work | after 1 and 3 | if time |
| 11 | A real surname that is also a town reaches the image model | rule on real persons | low | low | Opus, faults | merged 08:10 |
| 4b | One panel goes on over the cuts of its run (found by the attack on this plan: good graphics die at a cut) | long comparisons and lists can be read | medium | jumps at cuts | lead | done, `stage.py` |
| 12 | Painted maps on Elevate | beauty | 40 min | delay | | only if all else is done |

## State

| Phase | Item | Who | State |
|---|---|---|---|
| 0a | probe, worktrees, awake process | lead | done 04:35. Pairs that pass: closerouter Sonnet 5.5 and Opus 5.5, wellflow Gemini. closerouter Gemini and Grok fail |
| 0b, 0c | upload folder of alaska_prod4 | Opus | done 06:15, WATCH\alaska_prod4_upload, 0.033 USD |
| 1a | review pack | Opus | done 06:10 |
| 1b | critic | Fable | done 06:47, CRITIC.md |
| 1c | designer | Fable | done 05:15, DESIGN.md |
| 1d | engineer | Opus | done 06:10, FAULTS.md |
| 1e | attack on this plan | Fable, fresh | done 07:00. Taken over: runs over cuts, fallbacks, relation checks, amount by data figures, limits on tiles, phone sizes, qualifiers |
| 2 | draw, planner25, fill | Opus | started 06:28 |
| 2 | faults | Opus | done 08:06 |
| 2 | review of the merged change | Opus, fresh, twice | drawing and filling: 10 findings, 9 fixed. Planner and faults: 10 findings, being fixed |
| 2 | last look at every new kind on light, dark and busy | Fable, fresh | done 08:53, all GO |
| 3a, 3b | alaska_prod5 made, planned, searched, judged | lead | done 10:20, about 1.6 USD |
| 3c | sheets marked | Fable, fresh | done 10:30, 14 marks, 12 followed (night25_scratch/edit5.py) |
| 3d | render | lead | done 10:56, sound and length checks passed |
| 3e | blind comparison | Fable, fresh | done 11:01: new film ahead in 9 of 12 minutes, 2 even. Repairs rendered |
| 3f | the same passage with and without picture sounds | | not made, no time |
| 3g | film in WATCH\alaska_prod5.mp4 | lead | done 11:33, sound and length checks passed. Titles, thumbnails, description and chapters done 12:09; tile audit not finished (`python -m vidbush audit alaska_prod5`) |
| 4 | full suite, merge, tag trunk-4 | lead | suite 2,797 passed, 1 failed on timing (the audit cap test, made independent of load, passes now); merged into prod/main and tagged trunk-4 at 11:58 |
| 2 | runs over cuts, shape_compare, remake | lead | done 07:32 |

## The two films, measured

| | alaska_prod4 | alaska_prod5 |
|---|---|---|
| graphics | 17 | 34 |
| something designed on screen | 11.0 percent | 27.1 percent |
| longest stretch without | 87 s | 36 s |
| stretches over 25 s without | 12 | 6 |
| AI stills | 9.9 percent | 10.6 percent |
| source shown before | 13.0 percent | 17.1 percent, mostly other seconds or by hand after Fable's marks |

## What to do next, best value first

1. The planner left seven stated figures without a graphic that were then added by hand (a renamed song line, a count of lakes,
   29 people, a village's size). Find which check or limit refused them.
2. A better place finder for panels: three cards still had no place or too little time.
3. Repeats: a picture taken over by hand or by the filler still comes back within a few shots.
4. The judge stage is 48 minutes, mostly AI stills one by one.
5. A question card that its answer fills later (list item 10).

## Running jobs

- Awake process: pid in `night25_scratch\awake.pid`; stop it at the end.
- Shared machine: take the render (from about 09:45) and the full suite (from about 11:15) through the common lock:
  `node "D:/coding projects/Baton/night/tools/heavy.mjs" run -- <command>`. Agreed with the session "Night lane project landings";
  tell it in one line when the render ends. It may take night25/main into the local main if ready before 11:30.

## Phase 3, commands

From `C:\projects\vidbush_worktrees\night25` with the Python of `C:\projects\vidbush_tmp\.venv`:

    python -m vidbush remake alaska_prod4 alaska_prod5 --refuse <urls of night25_scratch/refuse.txt>
    VIDBUSH_FAIL_AT=motion python -m vidbush resume alaska_prod5 --cost-cap 4      (stops before the drawing stage)
    python -m vidbush resume alaska_prod5 --cost-cap 4 --force shotlist             (a new plan after planner fixes)

If time runs short, leave out in this order: painted maps, the surname fix, other faults except the Elevate wait, the motif,
presentations that change size, a second whole in a share, picture layouts completed after the judge.
