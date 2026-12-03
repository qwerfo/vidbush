# Fable code review (parallel4)

Branch `fable/code`, cut from `origin/v2/fix` at 7653a3e. No paid calls were made by this lane.
Status of each section is given under its heading. Sections are filled in as the work is done.

## 1. The cache fault (V2 pick stage misses stored replies on rerun)

Status: cause found and proven. The V2 lane found the same two key faults on the same day and has since
committed the fix in its own worktree as 81eeee1 ("A rerun with unchanged inputs makes no paid call", on local
branch `v2/fix`, not yet pushed when this was written). This lane did not write a second, competing fix. It adds
a guard test (6b37770) and the points below.

- V2 lane: nothing to take for the fault itself. Push 81eeee1 (`git push origin v2/fix`), and take the guard
  test with `git fetch origin fable/code && git cherry-pick 6b37770`.
- Production lane: the fault is in shared code and the classic judge is its largest victim. In the prod
  worktree, once 81eeee1 is pushed: `git cherry-pick -n 81eeee1`, then
  `git checkout HEAD -- config/seats.yaml tests/test_seat_policy.py docs/DECISIONS.md`, then commit. The commit
  carries the V2 lane's seat order and its tests as well as the fix; prod has its own seat order, and a dry
  check showed `tests/test_seat_policy.py` conflicts. The fix itself (`providers/reply_cache.py`, `seats.py`,
  `base.py`, `judge/pick_stage.py`, `tests/test_v2_replay.py`) applies cleanly to `prod/main`. This lane ran
  only the dry check, not the cherry-pick or prod's suite after it.

### How it was checked

The reply cache stores replies only, never the request, so a stored request cannot be read back. Instead:

- Every file of the stored cache (`E:\coding projects\Vidbush\vidbush_tmp\data\reply_cache`, 3,418 files) was
  tallied by role, model spelling and stored occurrence index.
- The picker requests of `alaska_v3_open` scenes s01 and s02 (call and retry, 4 requests) were rebuilt twice
  from the stored project with no provider call (`scratch/fable-code/cache/replay_keys.py`), into two different
  folders, and each key was looked up in the store.

### What the request is made of, field by field

| Field | Varies between runs with unchanged inputs? |
|---|---|
| role, system prompt | No. |
| model | YES. It is the provider's own spelling: `anthropic/claude-sonnet-5.5` on closerouter, `claude-sonnet-5-5` on openlux and anthropic_direct. Fault 1. |
| prompt text: clause rows, records, previous picks, note | No, in two rebuilds. Floats are rounded in code. No time, path or random id is in the text. |
| asset numbering and pool order | No. The pool follows the sourcing snapshot order, the shortlist keeps pool order. |
| asset card images (base64 in the key) | No on one machine: the card is drawn from the describe cache frames and saved at a fixed JPEG quality; the folder it is saved to is not in the key. On another machine (other Pillow or other fonts) every card would differ, so a cache does not travel between host and Docker. |
| options (json, temperature) | No. |
| occurrence index (which stored reply is asked for) | YES. Fault 2. |
| the pool itself | YES when the describer is down or the cap is reached: undescribed assets are left out (s01 had 27 assets on night 3 and has 32 now that 5 more records exist), so the request changes. By design, but it means every describer outage changes all picker requests of the scenes it touches. |

Result of the rebuild: all 4 requests came out identical in both rebuilds and all 4 keys are in the store under
`claude-sonnet-5-5`. The request itself is stable. The misses come from the key and the lookup, not from the prompt.

### The causes

1. Model spelling in the key, and the lookup walks the providers in order (`providers/seats.py` `_call.cached`,
   `providers/base.py` `ProviderClient.call`). A reply stored under `claude-sonnet-5-5` is looked for under
   `anthropic/claude-sonnet-5.5` first, because closerouter is first in the chain. That lookup misses, and the code
   then goes live on closerouter before it ever looks under the second spelling. With closerouter out of balance
   this was free (http 402, then the next provider's key hit). At the cost cap it is fatal: the cap check fires on
   the miss. This is pass 6 of night 3: the log shows `cost cap reached (next call: picker in judge)` 0.65 s after
   the s01 shortlist, with no provider call between. With closerouter paid up again, it will answer live and bill
   for every reply stored under the other spelling. The store holds picker replies under both spellings (70 and 73).
2. The occurrence counter advances once per attempt, not once per request (`reply_cache.take` is called inside the
   function the client retries). openlux and anthropic_direct share one spelling, so one key: three failed openlux
   attempts use occurrences 0 to 2 and the anthropic_direct reply is stored as occurrence 3. A rerun asks for
   occurrence 0 and pays. Files in the store with no occurrence 0: picker 5 of 143, cheap_classifier 54 of 790,
   vision 17 of 170 (11 of them at occurrence 6, the six rate limit attempts), judge 16 of 453, editor 13 of 301,
   director 6 of 242, describer 2, writer 2. A gapped file heals on the next clean rerun (which pays once).
3. A kept AI take was checked again without its brief (`judge/pick_stage._earlier_take`), so the check prompt
   differed from the one stored and every rerun paid for the check (found by the V2 lane, in its uncommitted fix).

### Same class of fault in other stages

Faults 1 and 2 sit in `Seats._call`, so every cached role has them, in both pipelines: director and picker (plan,
pick), judge and vision (classic judge stage, QA, thumbnails), cheap_classifier (prefilter), editor (AI prompt
rewrites, revise), describer, writer, auditor. The tally shows two or three spellings stored for every role except
writer. The classic judge stage is hit hardest by fault 2 because it runs in volume under rate limits.
Not affected: caches keyed by content (describe records, segments, motion and layout clips, narration chunks).
One related weakness: a describe record stores absolute frame paths, and `edit.seeable` silently leaves an asset
out of the pool when its frame file is gone, so moving the describe cache folder shrinks pools without a word.

### Review of the V2 lane's uncommitted fix

Read only. It does the right three things: canonical model name in the key, one lookup over every provider of the
role before any provider is tried or the cap checked, and the n-th request takes the n-th stored reply. Two notes:

- The picker chain ends in Gemini fallbacks. With one lookup over all providers, a reply once stored by the Gemini
  fallback is served on every rerun even when Sonnet is back. The lane's seat changes of today remove those
  fallbacks from the picker, which closes it for the picker. Roles whose chain mixes models keep the weakness.
- The production lane needs the same commit: the fault is in shared code and the classic judge is the largest
  victim of fault 2.

### What this lane committed

`tests/test_pick_request_stable.py`: two runs of `edit.pick_call` over the same pool, drawn into two different
folders, with a retry, must produce identical reply cache keys; a second test shows the guard is not vacuous (a
reordered pool is another request). It passes on v2/fix as it is, and protects the stable request from here on.

## 2. The judge stage wall clock (classic pipeline)

Status: accounted, main fix committed (cd9c50e). Scripts and the timeline are in
`E:\coding projects\Vidbush\scratch\fable-code\judge-clock`. Measured means read from `project.json`,
`cost_report.json` (a call's interval is its timestamp minus its latency) and the run logs. The newer classic run
`alaska_prod1` had not reached the judge stage, so all judge evidence is `alaska_run3`.

### What the 171 minutes were

The stage ran twice. Attempt 1 (148 min, 2026-11-15) ended in the network outage that scored 301 candidates 0.
Attempt 2 (171 min, 10,257 s) is the number quoted. It was a re-judge, not a full judge.

| Phase of attempt 2 | Wall s | Call seconds | Calls running at once |
|---|---|---|---|
| Start (load, prefilter, model list) | 50 | 0 | 0 |
| First scoring, 6 workers | 1,061 | 5,856 | 5.5 |
| Resolve (requery, convert to AI), 4 workers | 1,353 | 3,984 | 2.9 |
| Selection, serial | 7,793 | 6,951 | 0.9 |
| Total | 10,257 | 16,791 | 1.6 |

- 71% of the stage ran exactly one call at a time, 9% ran none.
- Selection is 76% of the stage. Seven shots (003, 065, 076, 077, 096, 098, 102) had their AI stills made one
  after another inside selection: 18 takes, 7,503 s, about 417 s a take. The rest of selection is 290 s.
- By kind, attempt 2: judge model calls 6,432 s ok (350 calls, mean 18 s) and 573 s failed; still checks 775 s;
  editor (scene brief and prompt rewrite for stills) 7,127 s ok (74 calls, mean 96 s, 150 s inside selection);
  image generation 1,495 s (35 stills, 18 of them rejected and made again). The whole still chain is about
  10,400 of the 16,791 call seconds (estimated).
- Waits and retries: no rate limit sleeps, no outage waits, at most 66 s of transport backoff (estimated),
  961 s inside failed calls. Requery sourcing: none in attempt 2 (35 requeries in attempt 1, about 280 s each).
- Local work: 50 s. Unexplained: 856 s with no call running, in gaps of 15 to 75 s between the calls of a take.

### What can change without changing picks

| Change | Where | Saves (attempt 2) | State |
|---|---|---|---|
| Stills that selection asks for are made side by side | `judge/director_loop.py` `_select_all` | selection 7,793 s to about 2,100 to 2,400 s | DONE, cd9c50e |
| Judge and fixed-question check of one take in two threads | `director_loop.py` `add_ai` | about 50 s on the longest chain | open, small |
| Requery judging with the judge pool, not 2 workers | `director_loop.py` `_requery` (`workers=2`) | 0 here, about 600 s on a run with 35 requeries | open, one line |
| Judge pool 6 to the provider's cap of 8 | `judge/judge.py` `JUDGE_WORKERS` | about 265 s, if latency holds at 8 (not measured) | open, config choice |
| Resolve pool 4 to 8 | `director_loop.py` `RESOLVE_WORKERS` | about 550 s | open; 8 shots re-sourcing at once may trip host bot checks, which would change candidates |

No model call can be skipped with the same inputs and the same selection rule. These would be faster and do
change picks, so they were left alone: one scene brief reused across the takes of a shot (the editor is asked
again per take with identical input, 106 to 150 s each), no still check when the judge already failed the take,
a faster editor model, a still made in resolve where the code now waits to borrow, fewer AI retries.

### The committed change (cd9c50e)

Selection stays serial, because each pick depends on the picks before it. A still depends only on its own shot.
The loop now runs twice: a rehearsal on a copy starts each still in the background when it is asked for (4 at a
time, the existing `RESOLVE_WORKERS`, behind the seats' own concurrency limits) and puts a stand-in in its
place; the real pass is the same serial loop and takes each finished still when it asks. A borrow the rehearsal
had re-judged keeps that answer, so no judge call is paid twice. A still the rehearsal did not foresee is made on
the spot; one it foresaw wrongly (a still upstream failed, so later picks moved) is left unused, which is the
only extra spend possible. Tests: `tests/test_judge_stills_ahead.py` (two stills in the making at once and once
each; a failed still falls back as before; same picks and the same number of judge calls as one serial pass).

The production lane touched no file under `vidbush/judge/` (its speed work is seat order and concurrency in
`config/seats.yaml`), so the commit applies cleanly there.

### Expected wall clock

| Case | Before | After cd9c50e | With the four open changes too |
|---|---|---|---|
| The work of attempt 2 (a re-judge) | 171 min | about 81 min | about 56 min |
| A full clean judge of this film (estimated baseline) | about 290 min | about 200 min | about 117 min |

Assumptions: latencies as in run 3, no outage, editor latency does not rise with 4 chains at once (resolve
already runs 4 with no sign of it), 35 requery shots. The floor after all of this is the longest single still
chain (1,581 s here, three takes) plus first scoring. Past that point only pick-changing choices help, and the
largest is the editor: two calls of 90 to 150 s for every take.

## 3. Fault review

Status: done, with one limit. Five readers each took one area and reported 42 findings (full text with the
traced code paths: `E:\coding projects\Vidbush\scratch\fable-code\reports\review_*.json`). The planned second
pass, one skeptic per area to refute each finding, did not run (the helpers ran out of usage). So:

- "checked" below means this lane traced the code path itself. All five fixes are of that kind, each with a
  test that fails without the fix.
- "one reader" means one helper traced it and nobody tried to refute it. Treat "certain" there as "likely".

### Fixed in this lane

| Damage | Fault | Where | Commit |
|---|---|---|---|
| High, both pipelines | Editor edits are thrown away by the render that follows them. The editor forces stages; a forced stage read the snapshot from before the edit; `final.mp4` came out unchanged and the edit was overwritten. Every swap, split, merge, retime and overlay edit. | `jobs/context.py` `shotlist_source`, `editor/ops.py` `apply_and_render` | 4ffb645 |
| High on the clock, classic | AI stills that selection asks for were made one after another: 76% of the judge stage. | `judge/director_loop.py` `_select_all` | cd9c50e |
| Medium, both | The length and drift check ran after the new file had replaced `final.mp4`, so a bad mux destroyed the last good file. | `render/assemble.py` | 7cabd3d |
| Medium on the bill, V2 and prod | The tile audit at the end of a run (about 0.5 USD) started even when the cost cap was reached. | `jobs/stages.py` `audit_at_end` | e645d8f |
| Low, both | Sound QA listed a "fast ramp" fault on every mix with no crossfade or no ambience bed. | `audio/sound_qa.py` | fc842a4 |

### Open, ranked by damage

On screen:

| # | Damage | Fault | Where | Pipeline | Sure? | Fix |
|---|---|---|---|---|---|---|
| 1 | High | Adam's AI still rulings (none in the first 15 s, at most two in a row, at most 4 s, never a named person) are coded for V2 only. Stored classic films: run 3 has 26 of 31 AI stills over 4 s and a run of 4; dunkirk_base 23 of 24 over 4 s. | `judge/director_loop.py` `_resolve`, `_try_ai`, `_choose` | classic | one reader, counts from stored shot lists | Medium. One shared predicate from `plan/vocab.py`; when it fails keep the best real candidate. |
| 2 | High | Ruling A (text only for a number, name, date or label) is not on the classic path: paraphrase callouts and lower thirds ship ("No road reaches Nome"). 13 callouts in run 3. | `shots/seat.py:62`, `shots/rules.py` `screen_guard` | classic | one reader | Medium. V2 wording in the prompt, and drop a callout with no digit that is not a held name. |
| 3 | High | Video cover crop is a blind centre crop, then the letterbox takes 12.8% more top and bottom: cut heads on 4:3 archive film. Ruling F gap in both pipelines. | `render/segment.py:260` | both | one reader; the night 3 report saw it | Medium. Port the still path: faces from 3 frames, `placement.cover_window`. |
| 4 | High | Face-safe still crops ignore the letterbox bars, so a face kept "whole" is cut by the top bar. | `render/segment.py:332` | both | one reader, with a probe | Small. Test faces against the visible band. |
| 5 | High | The mix is not rebuilt when the shot list changes after it (judge, visuals, motion reruns, edits): effects play where a graphic used to be, new graphics are silent. | `jobs/pipeline.py:39` `STAGE_INPUTS["mix"]` | both | one reader; the table is as described | Small: add `motion` to the mix inputs. It reorders nothing but reruns mix more often, so left for the lanes to take knowingly. |
| 6 | High | The V2 pick stage swallows the cost cap and a down describer, ends "done" with thinned pools, and resume never redoes it. A film can finish from a fraction of its pool. | `judge/describe.py:329`, `judge/pick_stage.py` | V2 | one reader; matches night 3 logs | Small. Serve stored records, then re-raise after the loop. Reverses a night 3 choice (9249837), so the V2 lane decides. |
| 7 | High | The AI brief with the clause's setting is built but not sent: place and circumstance never reach the still. This is the "snow against summer" fault of night 3; its recorded fix is not effective. | `judge/pick_stage.py:98` `_generate_ai` | V2 | one reader. The V2 lane changed this function today (81eeee1); recheck there. | Small. |
| 8 | High | An editor re-source on a V2 project runs the whole pick on a one-shot list, pays a picker call per scene, and installs the film's first shot in the edited slot. | `editor/ops.py:350` | V2 | one reader | Small: refuse the op for clause projects until a single-shot re-pick exists. |
| 9 | Medium | Ruling G (no asset again within 60 s, at most two in a row) is only a score penalty on the classic path; and on V2 it is not enforced on shots that carry a layout, nor on the alternate the fill gives a number or date shot. | `judge/director_loop.py:401`; `plan/live.py:233`, `:353` | both | one reader (two readers for the V2 half) | Small each. |
| 10 | Medium | A name card portrait, comparison side or list picture has no identity check: the one place a wrong face is labelled on screen. Also a named person passes the identity check on the year alone. | `plan/edit.py:427`, `:171` | V2 | checked in code for the year rule; an existing test accepts a date as identity for a place, so the rule needs a ruling: date alone only for events | Small. |
| 11 | Medium | Classic map and chart insets are rewritten into word-timed panels that lose shaded regions, arrows, labels and extra series, and vanish when a marker name is not spoken. `alaska_prod1` is the first classic render through this path. | `mg/layouts/stage.py:195` `legacy_panel` | classic | one reader, "likely" | Small: keep the old inset when the payload has what the panel cannot draw. |
| 12 | Medium | A panel with no clear position is dropped, though the docs say it goes full frame (6 s of the night 3 opening). An anchor also spoken just before the cut drops the layout or shows it early. | `mg/layouts/stage.py:298`, `timing.py:67` | V2 | one reader | Small each. |
| 13 | Medium | A layout's picture start comes from another shot's copy of the same asset; the fill tries only the first alternate; the fill's alternate under a number or date is never drawn; ruling A text is reported to the director but never removed on the third repeat; chart text cut with an ellipsis still shows. | `plan/emit.py:225`, `plan/live.py:344`, `:346`, `plan/direct.py:200`, `mg/layouts/data.py:227` | V2 | one reader each | Small each. |
| 14 | Medium | Describe records store absolute frame paths: a moved describe cache empties every pool without a word, and the film is filled by the ladder. | `judge/describe.py:274` | V2 | one reader; consistent with `edit.seeable` | Small: rebuild frames on a cache hit and log the drop. |
| 15 | Low | A still move falls back silently to the old random pan with no face check. Every second effect of a kind plays an unreviewed take although an approved one exists. Quiet spans are not moved after a beat is re-narrated. | `render/cache.py:137`, `audio/mixer.py:378`, `audio/sound_plan.py:144` | both, both, V2 | one reader | Small each. |

On the bill:

| # | Damage | Fault | Where | Pipeline | Sure? | Fix |
|---|---|---|---|---|---|---|
| 16 | Medium | Web image search is a paid call that never passes the seats: no cap check, no cost entry. 71 searches an Alaska run, none in any cost report. | `source/webimage.py:149` | both | one reader, with counts | Small. |
| 17 | Medium | The audit's spend is not in the project total, so the report and the batch table understate a run by about 0.5 USD. (The cap half is fixed, e645d8f.) | `jobs/stages.py`, `audit/cli.py` | both | checked | Small. |
| 18 | Low | Sound effect and bed generation is paid, uncapped and unrecorded (about 0.40 USD for the whole library so far). | `audio/library.py:249` | both | two readers | Small. |
| 19 | Low | The ladder orders a paid AI still for a number or date clause that cannot show it; the picker's label rule costs a paid retry though no renderer draws the label; the restate prompt's example names the deleted kind `text_over_footage`, inviting a rejected reply and a second call. | `judge/ladder.py:382`, `plan/edit.py:393`, `judge/pick_prompts.py:152` | V2 | one reader; the example line was checked | Small each. All three change prompts or picks, so they are the V2 lane's to take. |
| 20 | Low | A text call whose stream carries no usage is recorded at 0 USD; the describe step can fall back to the `vision` role, outside the cheapest-provider rule. | `providers/seats.py:333`, `judge/describe.py:245` | both, V2 | one reader, "possible" | Small. |
| 21 | Clock only | The segment hash carries absolute frame numbers and the film-wide grade, so one changed early shot re-renders every later segment. | `render/cache.py:183` | both | one reader | Small: hash lengths, not positions. |

Rulings coded for one pipeline only are items 1, 2, 9 (classic lacks them) and 3 (neither has it). They matter
most for the recommendation in section 4: the classic pipeline is the one that publishes.

## 4. The verdict on the design

Status: done. Evidence tables and the scripts behind them are in
`E:\coding projects\Vidbush\scratch\fable-code\compare` and `scratch\fable-code\reports\verdict-evidence.md`.
Limits: no frame or sound of any render was looked at by this lane; audit numbers are an AI reviewer's; the only
audited V2 render is from before the night 2 and night 3 fixes.

### 4.1 Stage by stage

Costs are per run as measured; Alaska is an 11 minute film, Dunkirk 7.3 minutes.

| Stage | Classic | V2 (clause planner) | Evidence that it works |
|---|---|---|---|
| Script, narration | Parse, TTS per scene. 1.84 USD, 72 s (0 USD now on Elevate narration) | Same code, always reused | Classic: three finished renders. Shared. |
| Plan | Director ideas per beat, then slots drawn from a pacing table. 0.20 USD, 11 min | Clauses from word timings, one director call per scene. 0.31 to 1.67 USD, 10 to 25 min | Classic: audited renders, picture on its words 58.6% and 55.0%. V2: replay only (anchor words inside the shot 100% against 68%; 16.1 cuts a minute against 11.3). No audited render. |
| Sourcing | Per shot, cap 8. 0 USD, 32 to 40 min | One pool per scene, 71 to 139 assets, wider sources, frame-sheet classifier. 2.1 to 3.0 USD, 115 to 182 min | Classic: renders. V2: pools exist; most of the cost is the classifier at a flat 0.01 USD a call on one relay. |
| Choose pictures | Judge scores each candidate 0 to 100, requery, AI still when nothing passes; every shot always ends with a pick. 0.63 to 1.19 USD, 119 to 171 min (about 81 min after cd9c50e) | Describe each asset once, picker compares per scene, code checks, ladder fills the rest. 2.4 to 4.6 USD, 82 to 125 min for one clean pass; 5 to 17 attempts per project in practice | Classic: renders and audits, though the score is a weak signal. V2: one audited render (dunkirk_v2, before the fixes), worse than classic on every picture number. |
| AI stills | Made inside the judge. 23% of run 3 screen time | Made by the ladder. 13 to 21% of screen time, audit AI share 25.0% against classic 26.8% | No measured drop in AI share from V2. |
| Graphics | Callouts, inset maps, lower thirds. Audit: designed 6.9%, overlay tiles noticeable 43% and 28% | Eleven layouts and placed panels. Audit: designed 30.9%, overlay tiles noticeable 62% (before the typed-narration text was deleted) | Classic: weak but audited. V2: more graphics, worse graphics in the only audit; after the deletion only a 90 s opening exists. Three layouts have never rendered. |
| Sound | One ducked bed until now; the planned mix is on by default for both | Planned mix: music per scene, quiets, ambience, effects | Measured by code on three V2 renders (-14 LUFS, no faults on two). No record that Adam has heard it. |
| Assembly | Segments, concat, mux. 7 to 37 min | Same code plus the sound gate | Both render. |
| QA, audit | Frame check; audit by hand | Same; audit inside packaging | Three classic audits; one V2 audit, of a file no longer on disk. |
| Whole run, without narration | 0.78 to 1.40 USD, 189 to 283 min | 4.87 to 10.05 USD, 227 min on last attempts only | |

Audit, same script (Dunkirk), classic against the pre-fix V2 render: picture on its words 55.0 against 48.2;
noticeable 27.3 against 38.2; overlay tiles noticeable 28.1 against 62.2; AI 26.8 against 25.0.

### 4.2 Is the V2 design sound?

The planner half is sound. The picking half has a structural problem, not only a list of faults.

**Sound: clause cuts.** Cutting at clause starts is deterministic code, costs nothing, and its replay numbers
are the one clear V2 win. It fixes the cause the first review ranked third (cuts fixed before content).

**Structural: the plan asks for more specific pictures than the pool can supply, and nothing guarantees a fill.**

- The plan has 170 to 180 shots (median clause 3.0 s) where run 3 had 126. 151 Alaska rows need a picture.
- Sourcing is per scene, not per clause, and only 40 assets a scene are described. The 40 are chosen before
  anyone has looked at them, by words shared with the search text. 58 to 61% of what sourcing found is never
  described or shown. The picker sees 2.2 assets per picture it must place (Alaska) and 1.35 (Dunkirk).
- The picker answers "nothing fits" for 54% of Alaska rows and 71% of Dunkirk rows (42% and 67% of runtime).
- Of what it does pick, code removes a further 8 to 22% because the asset's record text does not name the thing.
  The picker does see the frames (they are on the asset cards in its request), so it is not blind; the identity
  check is the part that works from text alone, and archive and stock records are thin. It removed 31 of
  Alaska's 69 picks.
- A real picked picture is kept for 20 to 24% of the rows that need one. The other three quarters of the film is
  made by the fallback ladder: related pictures, holds, restated layouts, AI stills, empty shots. Two of those
  fills (typed words over a picture) were deleted by ruling A, which leaves about 225 s of Alaska and 139 s of
  Dunkirk with no proven fill.
- The classic pipeline is cruder and safer: it sources for each shot, and every shot ends with the least bad
  candidate. Its weakness is known and bounded (a noisy score). V2 moved the hard problem, finding a specific
  real picture, from sourcing to a stricter picker, without increasing supply per shot.

So the faults are nameable but they are not finite in the useful sense: each night fixed its list and the next
render showed a new list from the same root. Three sessions, 17 pick attempts on one 90 s opening, no full
render that can be compared.

**Structural: the cost and the loop.** Describe, pick, ladder and AI stills are one stage. A change to any of
them reruns the stage, and until today's cache fix every rerun paid again. A V2 film costs 3 to 7 times a
classic one before narration. That is why the lane ran out of cap before it ran out of faults.

### 4.3 Which V2 parts are proven and cheap to move

| Part | Proven on screen? | Tied to V2 data? | Cost to use in classic |
|---|---|---|---|
| Face-aware crops (stills) | 0 cut faces by detector on the night 3 opening | No | Already shared. Gaps: video cover crops, and the letterbox band (section 3). |
| Sound lane | Measured clean; not heard | No. Reads any shot list; only the quiet labels come from the clause plan | Already on for classic. One fault to fix first: the mix is not rebuilt when shots change after it (section 3). |
| Placed word-timed panels | Four panel shots in all stored renders, none audited | No | Already wired: `legacy_panel` turns classic map and chart insets into placed panels. `alaska_prod1` will be the first classic render with it; check the conversion fault in section 3 before trusting it. |
| Wider sourcing | Web image and archive assets were picked and shown | Adapters shared; per-class queries are V2 | Already shared. Web image search needs its cost entry and cap check (section 3). |
| Layouts for numbers, comparisons, routes | Rendered; the only audit is bad and predates the text deletion | Yes: `Shot.layout` is written only by `plan/emit.py` | One session: the classic planner already writes number, map and chart ideas (38 in the run 3 plan, none reached the screen). Map those to `number_over_footage`, `split_comparison` and `route_map` layouts. |
| Clause cuts | Replay only | It is the V2 planner | Not cheap, but the best idea in V2. See path C. |
| Describe once, picker by comparison, ladder | No | Yes | Do not move. |

### 4.4 The three paths

| Path | What it needs | Sessions | Risk |
|---|---|---|---|
| A. Finish V2 as designed | A fill for three quarters of the film that is not AI or text; supply per clause (describe more than 40, or source per unfilled clause); a looser identity rule; a cost near classic; then a full render that beats classic on the audit | 4 to 6, and 30 to 50 USD of paid runs | High. No sign of convergence yet, and the result may still lose to classic. |
| B. Keep classic, move the proven parts in | Crops, sound, panels and sources are already in. Left: Adam's rulings on the classic path (AI stills, on-screen text, repeats: section 3), layouts from the classic plan's own number and map ideas, the judge speed work | 2 to 3. Volume can start now at run 3 quality (22% of tiles noticeable against the benchmark's 19%) | Low. Does not fix cuts landing off their words (16% early or late in run 3). |
| C. Classic spine, clause cuts | The clause planner makes the shots; the classic per-shot sourcing, judge and guaranteed pick fill them. Keeps V2's proven half and drops its unproven half | 2 to 3, after B | Medium. Shorter shots mean more shots to source and judge (about 40% more calls and time), and 3 s shots need the judge speed work first. |

### 4.5 Recommendation

**Path B now, then C as one measured experiment. Stop paying for full V2 pick runs.**

- Publish from the classic pipeline. It is the only one with finished, audited films, it costs 1 to 2 USD a film
  and, with cd9c50e, about 3 hours.
- Next two sessions on classic: the rulings that are coded for V2 only (section 3), then layouts fed from the
  classic plan. Both are audited by the same tile audit, so progress is visible without Adam watching.
- Then try clause cuts on the classic spine (path C) on one film and audit it. Target from the first review:
  early plus late tiles at 8% or less, with noticeable no worse than classic.
- The V2 lane keeps value only where it is free: with the cache fix in, replays of the stored picker replies
  cost nothing and can test fill rules on stored pools. No more capped full runs.

What would change this:

- A full-length V2 render on current code, same script as a classic render, whose audit beats classic on picture
  on its words and on noticeable tiles, with AI share no higher, at under about 3 USD before narration. One such
  render and path A is alive again. The V2 lane is trying for it now.
- `alaska_prod1` (classic on current code, in sourcing as this is written) auditing clearly worse than run 3.
  Then the shared changes since run 3 have hurt classic and that is the first thing to fix.
- Adam watching a classic film and judging it not publishable for a reason only V2 addresses.

## 5. Commits for the other lanes

All on `origin/fable/code`. Each is one fault with its test and applies on its own
(`git fetch origin fable/code && git cherry-pick <id>`).

| Commit | What | For |
|---|---|---|
| 6b37770 | Guard test: a rerun of the pick stage builds byte-identical picker requests | V2 |
| cd9c50e | Judge selection makes the AI stills it asks for side by side | production |
| 7cabd3d | The length and drift check reads the new file before it takes the name final.mp4 | both |
| fc842a4 | Sound QA reports no fast ramp where nothing ramps | both |
| 4ffb645 | The render of an editor edit reads the edited shot list | both |
| e645d8f | The tile audit at the end of a run does not start once the cost cap is reached | both |

4ffb645 adds a keyword argument to `run_project` and touches `jobs/pipeline.py`, `jobs/context.py` and
`editor/ops.py`; its test imports helpers from `tests/test_v2_replay.py`, which the V2 lane also edited (no
overlap in lines).

Test suite on the final code commit e645d8f: 1935 passed, 17 skipped, 0 failed (27 min; log at
`E:\coding projects\Vidbush\logs\fable_code_full_suite_final.log`). Two earlier runs under heavy machine load
each had timing or file-lock failures in tests this lane did not touch; all passed when rerun alone.
