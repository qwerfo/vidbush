# V2 verdict (parallel1, 2026-12-04, branch v2/fix)

Short answer: the clause planner is not ready to become the default. alaska_v3 beats alaska_run3 on every audit number that was measured, but neither v3 render passes the gate (blank frames, repeats, cut faces, incomplete maps and typed narration are not all at zero), and dunkirk_v3 was not shown to beat dunkirk_base.

## 1. Providers

| Role | Answered by | Price used (USD per million tokens, in / out) | Note |
|---|---|---|---|
| writer | OpenLux claude-opus-5-5 | 2.72 / 9.70 | not called this session (scripts stored) |
| researcher, director, picker | OpenLux claude-sonnet-5-5 | 1.36 / 4.85 | picker at low reasoning effort |
| editor (AI still briefs) | OpenLux grok-4.7 | 1.49 / 4.50 | its own model, no stand-in |
| judge, vision, cheap_classifier, describer | Wellflow gemini-3.8-flash, normal key, streaming | 0.20 / 1.00 (table) | describer refused by the 5x cheapest rule while CloseRouter was down: 5 alaska assets not described |
| auditor | OpenLux claude-sonnet-5-5 | about 0.0076 per tile (measured) | CloseRouter left out of the seat for the run, so OpenLux was its own cheapest |
| image | Elevate (primary), image_fallback twice | credits | at most 20 images in any hour (about 80 credits), under the 300 limit |

- CloseRouter: 402 insufficient balance at every probe (Dec 3 11:4x, 12:15, 14:10; Dec 4 01:42, 04:15, 05:27). Never served.
- OpenRouter: key expired (401). Not used.
- Wellflow: removed from the Sonnet, Opus and Grok chains at 02:36. It dropped the system prompt and the start of long messages for those models (the opening pick answered "none" for 16 of 30 clauses). Gemini on Wellflow was fine. The cheap key is in no chain.
- Anthropic direct: answers, out on price (more than three times Wellflow for the same model).
- No stand-in model was used.

## 2. The cache fault (step 1)

Rerunning the pick missed stored picker replies for four reasons, all fixed (commit 81eeee1 and the judge fixes after it):

1. The same model is spelled differently on each relay (anthropic/claude-sonnet-5.5, claude-sonnet-5-5), so a provider change was a new key. Keys are now canonical (vendor prefix dropped, dots to dashes).
2. The lookup ran per provider, after the cost cap check, so a down first provider or the cap stopped the run before the stored reply of a later provider was found. One lookup over every provider's key now runs before any provider is tried or the cap is checked.
3. A failed attempt reserved an occurrence number, so a replay asked for occurrence 0 while the reply was stored as 1. Stored replies are now taken in rank order.
4. A kept AI still was checked again without the brief it was made with, so the check asked a different question each run, and briefs whose takes all failed made new takes on every rerun. The brief is saved beside each take, and earlier takes count toward the retries.

Proof: runs F and G of the alaska_v3_open pick stage made 0 paid calls (0.00 USD). tests/test_v2_replay.py covers a provider change for the same model, a stored reply from a later provider, a failed first provider and the gap.

Not a cache fault: re-picking alaska_v3 at 05:30 asked the picker again from scene s05 on (4 stored replies served, 5 missed, 0.46 USD), because the describe-time title rule (0c2a6bb) changed the pool text after that pick began. It was stopped there.

## 3. The loops (step 2)

Opening, alaska_v3_open, 0 to 90 s, frame every 0.5 s, independent viewer each pass:

| Pass | Faults (high / medium / low) | Code checks | Main causes fixed after it |
|---|---|---|---|
| 6 | 11 (3 high) | | tall stills, long empty shots, burned-in drone titles |
| 7 | 13 (1 / 6 / 6) | | full layouts show their first element from the cut; prepared still cache |
| 8 | 10 (4 / 4 / 2) | 10 blank frames | closer view of the previous still before black |
| 9 | 11 (3 / 5 / 3) | 0 blank | place match needs the town, not the state; panel pictures count as shown |
| 10 | not viewed | 29 blank frames | a landscape of the wider region when the town has nothing |
| 11 | not viewed | 29 blank frames | none: the 90 s cut's own pool (16 assets) has no unused Alaska picture |

Stopped at pass 11, the sixth pass after pass 5, not clean. Rows: fable_review/rows/parallel1/open_pass6.md to open_pass11.md.

Mid-story, alaska_v3 300 to 390 s (the serum run), frame every 0.5 s:

| Pass | Faults (high / medium / low) | Note |
|---|---|---|
| 1 | 13 (3 / 7 / 3) | render 05:30 |
| 2 | 13 (6 / 6 / 1) | render 06:22; the same pictures, the viewer rated several higher |

Stopped after pass 2. The fix found in it (a still fetched twice is one asset) catches the repeated Seppala photo, but with this pool the freed shots go black, so the render keeps the repeat. The other faults are the picker's or the pool's (see section 6).

## 4. The six numbers

Tile audit shares in percent. Cuts per minute: PySceneDetect ContentDetector on the finished video (threshold 27, min 15 frames).

| Project | real | AI | designed | on words | noticeable | overlay noticeable | cuts/min |
|---|---|---|---|---|---|---|---|
| Benchmark (vidrush-alaska) | 56.4 | 2.6 | 40.7 | 71.3 | 18.6 | 24.8 | 16.3 |
| alaska_run3 | 67.1 | 26.0 | 6.9 | 58.6 | 22.1 | 43.3 | 11.5 |
| alaska_v3 | 59.7 | 12.2 | 27.1 | 65.2 | 10.5 | 8.1 | 12.5 |
| dunkirk_base | 65.9 | 26.8 | 6.8 | 55.0 | 27.3 | 28.1 | 10.4 |
| dunkirk_v3 | not audited | | | | | | 11.3 |

- alaska_v3: 181 of 331 tiles, spread evenly (the full audit would have cost about 2.5 USD and broken the 12 USD cap), audited by OpenLux claude-sonnet-5-5. The other rows used CloseRouter's Sonnet 5.5 on every tile. Same model, other relay and a sample: the numbers may move a little.
- dunkirk_v3: not audited; no money left for it (about 1.7 USD).
- The alaska_v3 audit ran on the 06:22 render; the final render (06:45) differs only in redrawn route maps (checked by eye: Dover now in Kent on both Dunkirk maps).

## 5. The v3 renders

| | alaska_v3 | dunkirk_v3 |
|---|---|---|
| Length | 662.4 s | 439.6 s |
| Shots | 150 | 95 |
| Pick ladder (shot groups) | picked 65, fitting real 24, restated by a layout 25, AI still 23, loose picture 8, none 17 | picked 28, fitting real 6, restated 19, AI still 32 (10 skipped at the cap), loose 4, none 23 |
| Filled after the pick | setting picture 12, own alternate 3, closer view 2, left empty 1 (8.2 s) | setting picture 20, own alternate 2, closer view 1, repeat removed 2 |
| Panels over a picture | 7 | 0 |
| Full-frame layouts | 24 | 11 |
| AI stills shown | 17 (42.7 s) | 21 (57.0 s) |
| Longest AI run | 2 stills, 5.2 s | 2 stills, 6.0 s |
| Sound gate | passed (min correlation 0.997, durations match) | passed (0.997) |
| Code checks (blank / cut faces / repeats) | 8 / 0 / 0 (viewer: 1 cut face, 2 repeats by eye) | 2 single dark frames / 0 / 1 (viewer: 1 cut face, repeats over a minute apart) |
| Viewer faults, whole film (05:30 and 06:22 renders) | 0-120 s 15 (5 high), 120-300 s 19 (2 high), 300-390 s 13 (6 high), 390-663 s 25 (5 high) | 0-120 s 19 (5 high), 120-440 s 35 (15 high) |

Wall clock per stage, minutes, all attempts (the pick includes capped attempts on earlier nights):

| Stage | alaska_v3 | dunkirk_v3 |
|---|---|---|
| shotlist (plan) | 25.3 | 9.7 |
| sourcing | 115.3 | 181.9 |
| judge (describe, pick, ladder, AI stills) | 196.5 (last run 156.7) | 200.6 (last run 106.4) |
| motion | 6.5 | 2.2 |
| mix | 2.1 | 0.8 |
| assembly | 8.9 | 5.0 |

Cost this session, as the pipeline's price table tracks it (USD): alaska_v3 6.11 (OpenLux 4.67, Wellflow 0.18, images 0.01, audit 1.25), dunkirk_v3 4.12 (OpenLux 3.98, Wellflow 0.13, images 0.01), opening loop 1.15 (OpenLux 0.83, Wellflow 0.32). All-time project totals: alaska_v3 10.01, dunkirk_v3 7.45.

The providers' own meters read lower: OpenLux's usage rose 3.68 USD over the session (the table says 10.73 with the audit), and Wellflow's balance fell 2.44 USD (741 to 497 cents), shared with the production lane. The table prices OpenLux about three times too high on these long prompts; Wellflow's table price (0.63 tracked) is low, and this lane's true Wellflow spend is somewhere between 0.63 and 2.44.

Operator steps: both picks ran on fill code older than this session's fill fixes. The current post-pick steps (repeat rule, then fill) were run on the stored picks (scratch/parallel1/refill.py, film pool rebuilt from the shot list's own candidates). No shot was chosen by hand.

## 6. Plain verdict

- Is alaska_v3 better than run 3? On the audit, yes: half the AI share (12 against 26), more on the words (65 against 59), half the noticeable tiles (10.5 against 22.1) and far fewer noticeable overlays (8 against 43). To a viewer it is not finished: 8 s of black at 8:27, the opening glacier back at 0:37, an empty Texas map at 0:55, a summer selfie for a January village at 1:50, and a weak 1958 anecdote stretch.
- Is dunkirk_v3 better than dunkirk_base? Not shown. It was not audited, and the viewer found 54 faults, 20 high: another channel's finished Operation Dynamo graphic four times (the film ends on it), propaganda maps of North America, a pub sign, modern museum footage. Its opening minute is weaker than its own best material.
- Default? No. It does not win on both, and neither render passes the gate.

What stands in the way, by screen time damaged (estimated from the viewer rows):

1. Real pictures that share a place or a noun but not the situation, era or season (about 170 s across both films: aircraft for a train, a glacier for Nome, a hoodie walker for "crawled", modern warships for 1940). Sourcing gap and picker limit (model limit); the setting fill adds some of it (code fault, partly fixed: town before state, no maps or satellite views).
2. Other creators' finished material: burned-in title graphics, vlog selfies and talking heads (about 60 s; the Dynamo clip alone 4 times). Model limit (the describer does not flag them) and code fault (no rule refuses a finished graphic or a person talking to camera).
3. Small stills on a dark slate held 7 to 12 s (about 50 s). Code fault: the small-still framing and the 9 s hold limit together.
4. Repeats: the same picture as two files, and the same clip more than a minute apart (about 30 s). Code fault, partly fixed (a still is keyed by its URL), but with these pools the freed shots go black; needs a pick that knows the film-wide pool.
5. Empty or wrong maps (about 25 s: the Texas and Barrow maps with no outline, routes with no line). Code fault; the Dover geocoding is fixed.
6. Date titles and numbers that cover the best picture or repeat the narration (about 20 s). Code fault.
7. AI stills that break the period or invent a scene (about 20 s: 1950s trucks in 1925, two dogs in one case). Model limit (the fixed-question check passes them).
8. Black: the 8.2 s call to action in alaska_v3 (no proper place, AI stills cap at 4 s, holds at 7 s). Code fault: no rung for a long clause with nothing.

## 7. What is unproven

- dunkirk_v3 has no audit. alaska_v3's audit is a 181-tile sample on another relay.
- The fix after the 06:22 render (a still keyed by its URL) are tested but not in either render, because with these pools they turn repeats into black.
- The picks ran on older fill code; the refill used a smaller pool than the pick had.
- 5 alaska assets were never described (CloseRouter down, the cheapest rule refused Wellflow).
- The production lane shares the reply cache and the Wellflow key; its Sonnet replies through Wellflow may carry the same dropped system prompt. Not checked.

## 8. Picking pass (parallel1, 2026-12-10, branch v2/fix)

Brief: stop V2 throwing away good pictures, never show black. Spend 0.78 USD (anthropic_direct picker and director 0.74, wellflow describer 0.04).

What changed (each with its test in tests/test_picker.py or tests/test_plan_live.py):
- Identity check passes on the distinguishing proper names of the thing (kind words like port, map, destroyer do not count), a date alone never passes, a named person needs the surname and no clashing given name.
- A pick removed by the identity check stays available as a fill (ladder rung removed_pick).
- A quote that belongs to exactly one other card moves the pick to that card.
- Shortlist: exact proper names in the title rank before word overlap; the record the picker reads leads with the source title.
- Second look: when the picker leaves clauses open, one more call offers the next page of the pool and the neighbour scenes' unused assets before the ladder.
- Never black: the last fill steps are the best described loose asset of the whole film, then a designed card in house style. A held setting covers its shot in parts.
- The pick stage fails, not "done", when a cost cap or a down describer thinned the pools; the clause setting reaches the AI still brief; small stills on a dark fill are held at most 4 s; the repeat rule sees pictures inside layouts; describe records survive a moved cache.

Before and after. The stored v3 picks cannot be replayed on today's code (pools differ, the title field changes every request) and a live re-pick cost 0.12 USD a picker call and took 35 minutes for two scenes, so v4 is the stored v3 pick run through today's post-pick code. The identity, quote and second-look fixes are therefore proven by tests and two live scenes, not by the v4 films.

| screen seconds | alaska v3 | alaska v4 | dunkirk v3 | dunkirk v4 |
|---|---|---|---|---|
| black | 8.2 | 0 | 0 | 0 |
| real pick (incl. holds) | 390.3 | 446.7 | 209.2 | 233.2 |
| layout drawn | 122.1 | 77.1 | 54.9 | 21.5 |
| setting picture | 77.0 | 42.0 | 105.0 | 43.3 |
| loose (film pool) | 0 | 20.2 | 0 | 8.2 |
| designed card | 0 | 17.5 | 0 | 68.2 |
| AI still | 42.7 | 42.7 | 53.5 | 57.0 |

Viewer check of the v3 renders (contact sheets, helpers that had not seen the work): alaska_v3 black 1, incomplete graphics 5, typed narration 1 (burned-in captions run under every frame by design), other 25; dunkirk_v3 black 0, incomplete 2, typed 1, other 27. Most "other" faults are pictures off the words (modern museum signs, vlog selfies, a stadium for Barrow) and repeats within a minute. The v4 viewer check did not run in the session's time: the renders finished too late.
