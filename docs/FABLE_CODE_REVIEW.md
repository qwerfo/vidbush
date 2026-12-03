# Fable code review (parallel4)

Branch `fable/code`, cut from `origin/v2/fix` at 7653a3e. No paid calls were made by this lane.
Status of each section is given under its heading. Sections are filled in as the work is done.

## 1. The cache fault (V2 pick stage misses stored replies on rerun)

Status: cause found and proven. The V2 lane found the same two key faults on the same day and holds the fix
uncommitted in its own worktree (v2-fix: `vidbush/providers/reply_cache.py`, `seats.py`, `tests/test_v2_replay.py`),
so this lane did not write a second, competing fix. This lane adds a guard test and the points below.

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

Status: not started.

## 4. The verdict on the design

Status: not started.

## 5. Commits for the other lanes

Status: none yet.
