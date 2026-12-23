# Fable prompt review (lane parallel3, branch fable/prompts)

Every instruction the pipeline sends to a model or a search engine was listed, read against stored replies,
and rewritten where the wording causes a fault. Nothing changes by default: each rewritten prompt sits
beside the original and is chosen by one setting. No model or provider was called in this lane, so every
claimed gain is argued from stored replies and still needs the A/B runs in section 5.

## 1. The switch

- Setting: `prompt_set` in `config/vidbush.yaml`, or env `VIDBUSH_PROMPT_SET`. Empty (default) sends the
  original prompts. `fable1` sends the rewritten set. `fit` (off, tested live 24 December 2026,
  see DECISIONS "Judge that means it") sends the original texts except the judge: `JUDGE_SYSTEM_FIT`, which is
  `JUDGE_SYSTEM_FABLE1` plus the moment and four checks, with the film topic and the source record; the score is
  capped by the checks and the fit the judge names. An unknown name fails at start.
- Code: `vidbush/prompt_set.py`. Builders call `prompt_set.choose(OLD, fable1=NEW)` when they build the
  text, or branch on `prompt_set.active() == "fable1"` where the text is built by code.
- The reply cache key holds the prompt text, so the two sets never share stored replies. A first run with
  `fable1` pays for every call whose prompt changed. Describe records go to `describe_cache\fable1\`, so
  every asset is described again.
- Default proven unchanged per group: each verifier exported `origin/v2/fix` with `git archive`, ran the
  same builders on both trees with the setting empty and compared the output. Tests
  `tests/test_prompts_fable_<group>.py` pin it.

## 2. Counts

| Group | Sites listed | With a real fault | Rewritten | Fixed text, old tokens | new tokens |
|---|---|---|---|---|---|
| Picker | 16 | 11 | 11 | 2,259 | 3,756 |
| Describer and small vision | 12 | 8 | 8 | 859 | 2,296 |
| Director and planner | 15 | 10 | 10 | 9,988 | 8,734 |
| Classic judge, QA, auditor, writer, editor | 24 | 7 | 7 | 3,515 | 6,413 |
| AI still and art builders | 15 | 10 | 9 | 1,464 | 3,319 |
| Search query builders | 15 | 6 | 6 | 224 | 1,140 |
| Total | 97 | 52 | 51 | 18,309 | 25,658 |

Token honesty: the fixed instruction text grows by about 40 percent. There is no token saving on the
request side. The picker request as a whole grows 1.7 to 6.4 percent (compact data rows give most of the
rule text back), the describer user message grows from about 561 to about 1,640 tokens per asset, and the
V2 director request over a film stays about level. A saving is expected only from fewer repair calls
(16 of 18 stored scenes needed the picker repair call; 14 director scenes were generated twice) and from
plans about 17 percent shorter. Neither is proven without the A/B.

## 3. The standard: Adam's rulings

- A. No narration typed over footage. On-screen text is only a number with its unit, a name on a picture that
  really shows it, a date, a short label, or a marked passage in a document.
- B. Fill order when the ideal picture is missing: a fitting real picture, a complete layout, a hold of up to
  7 seconds, an AI still, a loose real picture, a setting fill. AI stills never show a named real person or a
  generated document, none in the first 15 seconds, at most two in a row, at most 4 seconds each.
- C. A picture fits by situation (period, season, setting), not by a shared noun.
- D. Panels over picture are the default way to show a map, chart, table or document. Full screen is the
  exception.
- E. A graphic is shown whole for at least 3 seconds or not at all.
- F. No face cut by a crop.
- G. No asset in more than two consecutive shots or again within 60 seconds.
- H. The first 60 seconds are the strongest stretch.

### Rulings that did not reach the models

| Ruling | Where it was missing or contradicted in the original prompts | fable1 |
|---|---|---|
| A | Classic director gave a licence to paraphrase narration as text. The restate example row still named the removed kind `text_over_footage`. Picker took a label from the upload title. Auditor scored typed narration as a true overlay. Describer had no label for text laid over a picture. | Carried in all five. |
| B | Picker rules contradicted themselves on empty rows and never said an asset fills one clause. Classic judge hard rejected near misses, so the loose and setting steps had nothing to draw on. V2 director lacked the layout step, the 7 second hold and the AI limits. Requery prompt did not rank real before AI. "No generated document" did not reach the still brief. | Carried. The timing limits for AI stills stay with planner and picker; no still prompt can carry them. |
| C | Classic judge named season as a detail to ignore and gave no meaning for "fits". Requery prompt asked for "broader, concrete nouns". Query builders cut situation words. Describer wrote period as prose and had no season or setting field. Restate asked only that the picture "not contradict". The planner's place, period and season never reached the still brief. | Carried. Two code paths outside this lane still match by noun: `plan/edit.py` `shortlist` and `identity_supported`. |
| D | Describer could not say "this is a map, chart, table or document". Classic director carried it weakly. QA and auditor had no place for a panel over picture. | Carried. Restated `route_map` is still full screen in code (`ladder._commit`). |
| E | Absent from restate and from the classic director. V2 director stated it but had no word timing to obey it. QA and auditor did not ask whether a graphic is whole. | Carried; the 3 second test itself is code. |
| F | Absent everywhere: describer, picker, judge ("minor crops pass"), both directors, still frame rule. | Describer records face and head at edge; judge caps the score; directors ask for head and shoulders room; stills ask for whole heads. The crop itself is renderer code. |
| G | Classic director contradicted it (keep the subject, no limit). Picker had unexplained `used` and `used_earlier_at` fields. | Carried. |
| H | Absent from the picker. V2 director said only "opening scene". | Carried in picker and both directors. |

## 4. The five most damaging faults

1. Identity test never stated (picker, V2 director). Code accepts a pick only when the quoted record text
   holds every content word of the director's `real_thing.name`, or a full date. The director writes names
   as descriptions ("Eisenhower signing the Alaska statehood proclamation"), so right pictures are refused
   and a bare date passes. 21 of 59 picker problems in the replays; `alaska_v3_open` ends with 19 of 21
   shots flagged `nothing_fits` and 9 AI stills, `dunkirk_v2` with 81 of 116 and 33 AI stills. Evidence:
   `reply_cache\picker\72\726d78d7*.json`, `output\alaska_v3\work\direct.json`.
2. Picker rules contradict themselves on empty rows, and nothing says an asset fills one clause. "Saying
   nothing fits is cheap" against a code check that requires a loose picture: 28 of 36 Dunkirk picker
   problems. One asset named as the loose picture of 4 or more clauses in 18 of 58 reply files; code grants
   it once, the rest fall to AI or stay empty. Evidence: `reply_cache\picker\1d\1d9af4e1*.json`,
   `reply_cache\picker\c0\c0407a88*.json`.
3. Classic judge passes on a shared noun and hard rejects near misses. The prompt orders 70 or more "even
   when it misses ... season" and gives no meaning for "fits": Texas State Capitol scored 75 for a line
   about the Anchorage Daily Times; modern stock sea scored 75 for a 1940 line. `wrong_subject` is on 652 of
   1,305 verdicts in run 3, which empties the loose and setting steps of ruling B. Evidence:
   `output\alaska_run3\work\shotlist.json`, `output\dunkirk_base\work\shotlist.json`.
4. Search builders cut the situation out of the query. `archive_query` fills its three slots with
   capitalised words: "empty New York City streets Manhattan deserted" is sent as "New York City" and
   returns "Duck and Cover"; 339 distinct planned Dunkirk queries become 259. Code-built ideas send one bare
   noun ("people", "truck", "bay"). The requery prompt asks for "broader, concrete nouns". Evidence:
   `output\alaska_v3\work\plan_v2.json`, cached search answers named in the search section.
5. The describer record lacks what the picker and the code read. `usable` is tied to the three frame times,
   so the median clip loses a third of its length and short clips fail the length check. `look` has no value
   for a map, chart or table: 53 of 114 map records are filed as plain photographs and pass the stand-in
   refusal. `period` is prose that `live.period_agrees` cannot read in 341 of 1,082 records. No label for a
   burned-in title. Evidence: `describe_cache\00d862faad629ac87335bd1b_35.1-43.7.json`,
   `describe_cache\1ff06f3b7ec15531aa5f2680.json`.

Next in line: the planner's place, period and season never reach the AI still brief, and the film's place
is stamped on every still (a paper map "on the Alaskan tundra", one request answered era "1950s", "1987",
"1950s"); the V2 director is asked for reading time and the 3 second minimum without word timing (10 of 30
first attempt problems in `alaska_v3`); `name_card` says the portrait is a picture while the validator
demands text, so whole scenes were generated twice for one empty string.

## 5. A/B checks for the other lanes, in order of expected gain

Run each on a copy of the project folder (a `resume --force` overwrites the stored plan that holds the
baseline figures). Use the project venv python. Run once with `VIDBUSH_PROMPT_SET=fable1` and once with the
setting empty. The exact commands, inputs and what to compare are in the "A/B checks" part of each group
section below. None of these commands was run in this lane; flags were checked against `vidbush/cli.py`.

| # | What | Command (set `VIDBUSH_PROMPT_SET=fable1`, `PYTHONPATH=.`) | Compare | Gain |
|---|---|---|---|---|
| 1 | Picker and restate | `python -m vidbush.judge.pick_replay "<output>\dunkirk_v3" "<out dir>"`; same on `alaska_v3` with `--scenes s04,s06,s10` | first attempt problems per scene, empty rows, clauses filled by a real picture against AI or none, repair calls | high |
| 2 | V2 director | `python -m vidbush resume <copy of alaska_v3> --force shotlist --cost-cap 3`; same on `alaska_v3_open` and `dunkirk_v3` | `real_thing` names that pass the identity test, scenes generated twice, layouts under 3 s, first 60 s | high |
| 3 | Describer | `python -m vidbush resume <copy of alaska_v3> --force judge --cost-cap 3` | usable share of clip, records with a readable period, maps with kind set, picker reasons that had to find a caption themselves | high |
| 4 | Classic judge and AI check | `python -m vidbush resume <copy of dunkirk_base> --force judge --cost-cap 6`; same on `alaska_run3` | share of `wrong_subject`, shots ending as AI stills, noun-only passes at 70 or more, cut faces found by QA after render | high |
| 5 | Search builders and requery | `python -m vidbush resume <copy of dunkirk_v3> --force sourcing --cost-cap 3`; requery rides check 4 | distinct sent queries, empty lookups, first results on topic; look at the cut clips for the segment chooser | high |
| 6 | AI still brief | `python -m vidbush resume <copy of alaska_v3_open> --force judge --cost-cap 5`; classic on `dunkirk_base` | place and period agree across stills of one scene, retakes per still, stills rejected after payment | high |
| 7 | Classic director | `python -m vidbush resume <copy of alaska_run3> --force shotlist --cost-cap 3` | text overlays that copy narration, panels against full screen graphics, repeats | high |
| 8 | Auditor | `python -m vidbush audit <copy of dunkirk_v2> --out <new dir> --limit 120`, then `audit-compare` | typed narration now a defect; subtitle against typed narration line | medium |
| 9 | QA, revise, thumbnails, art prove | see the judge, describer and stills sections | as listed there | medium to low |

## 6. Left alone, and why

- Provider repair and continue messages (`providers/llm.py`, `llm_anthropic.py`): every logged non-JSON
  event is a relay error page, not a model failure.
- Research, fact check and outline prompts, and the researcher's search queries: never ran in a stored run,
  so there is no evidence to review against.
- `PICK_SYSTEM`, `pick_retry`, V2 `DIRECTOR_SYSTEM`, classic `SUMMARY_SYSTEM`, `describe.SYSTEM`, packaging
  titles and description, the scene check, the clip check, the map paint rules: stored replies show no fault.
- Negative prompt text for the image model: a change would be a guess without pictures.
- Pass-through source adapters, `keyword_query`, `flat_queries`, `comment_query`: the planned query reaches
  the engine whole, or the text is the operator's own.

## 7. Open items for the other lanes (code, not wording)

- `vidbush/plan/edit.py` `identity_supported`: still accepts a date alone and needs every word of the name
  ("West Quoddy Head Lighthouse" against "West Quoddy Head Light"). The prompts now state the test; the
  test itself is the largest remaining loss of right pictures.
- `vidbush/plan/edit.py` `shortlist` ranks by shared words before the picker sees the pool (ruling C), and
  `prompt_record` does not pass the describer's new `kind` to the picker. Empty `usable` still falls back
  to the clip start.
- `vidbush/judge/ai_checks.py` `check_prompt`: under fable1 the still prompt drops a document item from
  must show, but the checker still gets the full list, so a still can fail "subject" for the missing
  document and buy retakes. Not fixed.
- `vidbush/judge/describe.py` `BLOCKING` gained `overlaid_text` outside the switch. Inert: no default record
  can carry the label (checked on 1,108 stored records). `plan/live.py` imports the constant.
- `vidbush/judge/ladder.py` `_commit` sets every restated `route_map` to full screen (ruling D).
- `vidbush/plan/vocab.py` notes are sent verbatim in the V2 director request and have no fable1 version.
- Under fable1 only, beyond wording: the V2 validator adds a 3 second check and a partial retry, clauses
  under 3 seconds are not sent to restate, restate runs at temperature 0.1, archive search may send one
  more request per query. An A/B result mixes these with the wording.
- No film-level sheet for recurring people and animals across AI stills was built; it needs a new model
  call per film. The plan setting covers place, period and season only.
- The black and white before 1935, period colour before 1975 rule for stills is copied from the classic
  code; the cut years are Adam's call.
- QA still fails a generic picture under a line that names a specific thing, although ruling B allows a
  loose picture as a late step. Same in the old prompt.

## 8. Group sections

Each section holds the inventory, the faults with evidence, the old and new prompt texts side by side, the
offline checks on stored inputs, the A/B commands, what was left alone, and the token count.



---

### Picker (choice among described candidates)

Scope: `vidbush/judge/pick_prompts.py`, `vidbush/judge/ladder.py`, `vidbush/judge/pick_stage.py`,
`vidbush/judge/pick_replay.py`. All sites are in the clause planner V2. The classic pipeline has no picker.

How the evidence was paired. The reply cache stores replies only. The prompts were rebuilt offline from
`output\alaska_v3\work` and `output\dunkirk_v3\work` (script, narration, clauses, `direct.json`, the stored
candidates and the describe records) with a fake seat that reads stored replies and reaches no provider
(`E:\coding projects\Vidbush\scratch\fable_prompts_picker\capture.py`). The request key of each rebuilt prompt
was then computed with `reply_cache.request_key`. 18 of 23 rebuilt picker prompts and 31 of 34 rebuilt restate
prompts hash to a stored reply file, so those pairs are exact (same text, same images). Rebuilt prompts are in
`scratch\fable_prompts_picker\prompts\`, the replayed outcomes in `scratch\fable_prompts_picker\out_alaska_v3.txt`
and `out_dunkirk_v3.txt`. In the paths below `RC` means `E:\coding projects\Vidbush\vidbush_tmp\data\reply_cache`
and a key is given by its first 8 characters (file `RC\<role>\<first 2>\<key>.json`).

Counts over stored replies: 188 picker replies (2,975 clause rows) and 183 restate replies. Of those, 63 picker
replies (873 rows) and 58 restate replies were made after commit 2e5f491 (2026-11-19), which removed
`text_over_footage` and added `fitting`, `hold` and `loose`. Faults are judged on those later replies unless
stated.

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| PK1 | pick_prompts.py:13 `PICK_SYSTEM` | system prompt of the picker | `picker` (Sonnet 5.5, then Gemini Flash; `vision` when no picker provider is configured) | act as picture editor, assign pictures to clauses by comparison, one JSON object | (with PK4) | V2 | 80 |
| PK2 | pick_prompts.py:20 `PICK_RULES` | rule list, 22 rules | picker | how to choose pick, fitting, hold, loose, identity, label, start, callback, search_again, element and document picks | (with PK4) | V2 | 1,700 |
| PK3 | pick_prompts.py:96 `PICK_OUTPUT` | reply schema, one example row | picker | 17 fields a clause | (with PK4) | V2 | 110 |
| PK4 | pick_prompts.py:105 `pick_prompt()` | user message: one JSON object with keys scene_purpose, clauses, assets, previous_scene_last_picks, images, rules, output, followed by one numbered image an asset | picker | one row a clause | `{"picks": [...]}`, 6,000 to 12,000 characters | V2 | 10,000 to 16,500 text (40,000 to 66,000 characters) plus 17 to 32 images at high detail |
| PK5 | pick_prompts.py:113 `pick_retry()` | repair message: the whole PK4 text, the previous reply (cut at 16,000 characters), the list of problems code found; all images are sent again | picker | the whole corrected object, every clause again | as PK4 | V2 | PK4 plus 2,000 to 2,500 |
| PK6 | pick_prompts.py:120 `RESTATE_SYSTEM` | system prompt of the restate step | `director` (Sonnet 5.5), text only, temperature 0.6 (the `llm_json` default) | restate each clause with no picture as a layout that needs no missing picture | (with PK10) | V2 | 45 |
| PK7 | pick_prompts.py:125 `RESTATE_KINDS` | the four layout kinds with one line each | director | choose one kind or null | (with PK10) | V2 | 75 |
| PK8 | pick_prompts.py:132 `RESTATE_RULES` | rule list, 9 rules | director | kind, text of at most 6 words, anchor, beneath, pictures, places | (with PK10) | V2 | 340 |
| PK9 | pick_prompts.py:152 `RESTATE_OUTPUT` | reply schema, one example row | director | 8 fields a clause | (with PK10) | V2 | 40 |
| PK10 | pick_prompts.py:156 `restate_prompt()` | user message: scene_purpose, clauses_with_nothing, pool, kinds, rules, output | director | one row a clause | `{"restated": [...]}` | V2 | 2,300 to 5,600 (9,000 to 22,000 characters) |
| PK11 | ladder.py:204 to 207 | code-built rows of PK10: each open clause with `why_nothing` (the picker's reason), each real asset as n, media, shows, title, used | director | (input of PK10) | | V2 | 60 to 95 an asset |
| PK12 | ladder.py:217 | restate repair message: PK10 text, the previous reply as a Python repr cut at 8,000 characters, the problems | director | a corrected reply | as PK10 | V2 | PK10 plus 600 to 900 |
| PK13 | ladder.py:240 to 283 | 12 problem sentences written by `_apply_restate` and sent back through PK12 | director | fix the named problem | | V2 | 25 to 60 each |
| PK14 | ladder.py:128 to 140 `step_resource`, pick_stage.py:134 `resource()` | search queries: the picker's `search_again` strings, at most 3 a clause, passed unchanged with the clause subject and real_thing to `source_pool` | no model: the search sources. Off by default (`judge.ladder_resource` false) | new candidates for open clauses | candidates | V2 | 5 to 12 a query |
| PK15 | ladder.py:163 | second picker call after a re-source, for the open clauses only, over new assets first: PK1 to PK5 again with sheet tag `_r` | picker | as PK4 | as PK4 | V2 | as PK4 |
| PK16 | pick_stage.py:100 | direction for a regenerated AI still: the failed check's reject reason, cut at 300 characters, passed as `problem=` | image seat, through `visuals/ai_images.py` (text built there) | a new still that fixes the problem | an image | V2 | 75 |

`pick_replay.py` builds no model text. It wraps the seats with a disk cache and adds a salt to the cache key of
`plan_pick` calls only (line 66).

#### Faults

1. **PK2 identity rule and PK5 problem text: the test code applies is not stated, so correct pictures are
   refused and a date alone passes.** The rule says to copy "the exact words of the record that show it is
   that thing". Code (`plan/edit.py:159 identity_supported`) accepts the quote only when it holds every content
   word of the director's `real_thing.name`, or every token of its date. The picker is never told this, and the
   problem sentence ("the identity words do not name X. Copy the record words that show it, or answer nothing
   fits") does not say it either. Breaks review questions "clear with no other context" and "format causes
   retries", and rulings C and H.
   - Right picture lost at 10 s of the film: `RC\picker\72\726d78d7*.json` (dunkirk s01, second attempt, exact
     pair with `prompts\dunkirk_v3_c001_plan_pick_2.json`), clause c004: `"identity": "soldiers were evacuated
     from the beaches of Dunkirk", "identity_field": "description"`. Refused because the director's name is
     "Dunkirk evacuation, Operation Dynamo". The clause ends with no picture (`out_dunkirk_v3.txt`, c004 `[none]`).
   - Date loophole on the first shot of the film, same reply, clause c001: `"identity": "In 1940"` with the
     reason "The record only says '1940', not Dunkirk, so the identification rests on the footage itself."
     Code accepts it because the date tokens are in the quote.
   - Near synonym refused: `RC\picker\64\648202d4*.json` c029, identity "Visit the Candy-Striped West Quoddy Head
     Lighthouse in Lubec, Maine" against the name "West Quoddy Head Light".
   - Size: 21 of 59 picker check problems in the two replays are this test (16 Alaska, 5 Dunkirk).

2. **PK2 contradicts itself on empty clauses.** Rule 1 ends "So saying nothing fits is cheap; a wrong picture
   is not." The loose rule says "a clause with nothing at all is far worse than a loose picture" and code
   rejects a row with no pick, fitting, hold or loose. PK3 shows `fitting`, `hold` and `loose` empty in its
   only example row. Breaks "contradicts another prompt" and "format causes retries".
   - `RC\picker\1d\1d9af4e1*.json` (dunkirk s03, exact pair with `prompts\dunkirk_v3_c034_plan_pick_1.json`):
     20 rows, 15 of them with pick, fitting and loose all null. Code returned 15 problems and the whole call
     was sent again.
   - `RC\picker\6b\6bd519e7*.json` (dunkirk s06): 12 problems of the same kind. 28 of the 36 Dunkirk picker
     problems are this one.

3. **PK2 loose and fitting, PK8 beneath: nothing says an asset can serve one clause only.** `step_alternate`
   and `_apply_restate` grant an asset once in the film. The models name one asset for many clauses, so only the
   first is filled and the rest fall to an AI still or stay empty. Breaks ruling G and "decision without
   information".
   - `RC\picker\c0\c0407a88*.json` (dunkirk s03, second attempt): `"loose": 1` for c038, c041, c042, c043, c044
     and more, with reasons such as "Asset 1 is only a wartime footage loose cover". In 18 of the 58 later reply files in
     `RC\picker` one asset is the loose picture of 4 or more clauses (the largest count is 16).
   - `RC\director\c1\c11a3116*.json` (dunkirk s06 restate): asset 13 ("A column of soldiers in steel helmets")
     is `beneath` for c091, c092, c098, c099, c100 and c101.

4. **PK8 asks only that the picture beneath "must not contradict" the clause, not that it fits.** This is the
   noun or region match ruling C forbids, now with a number or title typed on it.
   - `RC\director\04\04d19fe2*.json` (alaska s04, exact pair): c076 "24 years" over a drone clip of a dog sled on
     a frozen lake, for a line about the woman who ran the mothers' home. Reason: "does not contradict".
   - `RC\director\d3\d301a2e1*.json` (alaska s07): c122 "300+ flights" over "A map of Alaska and western Canada
     with black route lines"; c129 "800 pounds each" over a sunset on a snow plain.
   - `RC\director\dc\dcdc008f*.json` (dunkirk s03): c036 "Operation Dynamo, 1940" typed over a telephone exchange
     room for "Just the machine humming in the corner. Dynamo."
   - `RC\director\9a\9a0897d0*.json` (alaska s05): c086 "Anchorage, 1925" over a colour map of a historic trail
     (a graphic used as the footage beneath).

5. **PK8 and PK11 leave out three rules that code enforces, and the pool rows lack the facts to obey them.**
   The restate pool row is n, media, shows, title and `used`. No rule explains `used`. No rule says that under a
   clause with a real_thing the asset's record must name that thing, and the row has no description, date or
   visible text to judge it by. No clip length is given. Breaks "decision without information" and "format
   causes retries".
   - In the 15 exactly paired first restate replies, 12 `beneath` choices have `used: true`.
   - Replays: 24 "would be read as X but its record does not name it" problems, 16 "is already used" problems,
     4 clip length problems, out of 48 restate problems (`out_alaska_v3.txt`, `out_dunkirk_v3.txt`). 16 of 18
     scenes needed the restate repair call, and 11 still had problems after it.

6. **PK9 still shows the removed kind.** The example row is `"kind": "text_over_footage"`, which is not in
   PK7 and is the layout ruling A forbids. In replies before the removal it was the most used kind: 635 of 905
   restated rows (for example `E:\coding projects\Vidbush\picker\alaska\cache`). No later reply used it, so the
   example is ignored today, but it contradicts the rules beside it. Breaks ruling A and "contradicts another
   prompt". Effect on later replies: by reading only.

7. **PK8 has no minimum time for a layout.** Ruling E: a graphic is shown whole for at least 3 seconds or not
   at all. The clause row carries `seconds` but no rule uses it, and `_apply_restate` has no check. In the exact
   pairs 9 of 42 restated layouts sit on a clause under 3 s: `RC\director\94\94869aa3*.json` c049 date_title
   "February 2020" on 1.92 s; `RC\director\4b\4b5c2e6c*.json` c167 "August 2007" on 1.97 s;
   `RC\director\c1\c11a3116*.json` c092, c099 and c100 on 2.8 s each.

8. **Restated maps are always full screen, and "route_map" is misread.** `ladder.py:305` sets
   `presentation="full"` for every restated route_map, and no rule mentions a panel (ruling D). PK7 describes
   route_map as "a map of the places or the route the clause names", which the model reads as "use a map asset
   from the pool": `RC\director\7e\7e82ae37*.json` (alaska s10) c175 and c181 give route_map with a reason about
   asset 6 ("a National Atlas shaded-relief map"), and c181 and c186 give one place only (`["Hawaii"]`,
   `["Aleutian Islands"]`), a map with a lone pin. The full screen setting is code in this group's file, not
   prompt text.

9. **PK2 trusts the uploader's words for any clip of the upload.** Identity and label may come from title,
   description, page_url and date (facts about the whole video or page) as well as text_in_frame and ocr_text
   (facts about the frames). A 6 second clip from a 20 minute video inherits the video's title. Breaks rulings A
   and C.
   - `RC\picker\ec\ec8dafe3*.json` (alaska s04, exact pair) c064 "The Dalton Highway is mostly gravel": pick 2,
     whose record `shows` is "Two young deer-like animals, one with a spotted coat, walk and trot across a flat
     green meadow", accepted on `"identity": "The Dalton Highway", "identity_field": "title"`.
   - `RC\picker\64\648202d4*.json` c035: `"label": "Toksook Bay, Alaska", "label_source": "title"` on a clip the
     reason describes as "a Census bag beside a plane on the snow".
   - Identity field counts in later replies: title 64, description 21, text_in_frame 16, page_url 1.

10. **PK2 repeat rule asks for arithmetic on times it is not given.** "A deliberate callback at least 60 s
    after its last showing": an asset used in an earlier scene carries `used_earlier_at` with a clause id (for
    example "c034") and no time, and no rule names that field. Inside the scene the picker must add up `at_s`
    itself. Result: `callback` is false in all 873 later rows; repeats are settled by code after the reply.
    Ruling G. The missing time: by reading (`plan/edit.py:245`).

11. **Nothing in PK2 is about the opening.** Ruling H. The only opening rule is "no AI still in the first
    15 s". The picker is not told that clauses in the first 60 s must never be left without a real picture or
    that its best assets belong there. Stored outcome: `E:\coding projects\Vidbush\output\alaska_v3_open\work\plan_v2.json`,
    the 30 shots of scenes s01 and s02 (the first 125 s) are filled by: none 16, AI still 12, pick 2. Dunkirk
    replay, first 36 s: c003, c004, c005 and c010 end `[none]`.

12. **PK2 "pick" is used for the closest thing, not the thing.** The rule defines pick as "the asset that
    shows the thing the clause is about". Without a real_thing there is no check, and the model picks while
    saying it does not show it. A pick ends the fill order for that clause, so the layout and hold steps are
    never tried. `RC\picker\7c\7c4acb90*.json` (alaska s03): c044 "It is not a driveway, but it is the closest",
    c046 "It is not aerial, but it is the best roadless river-village view available".
    `RC\picker\ec\ec8dafe3*.json` c082: a man kneeling beside a car on a wet city street for "the best way across
    that much frozen country was a team of dogs" ("It is a street scene, not a frozen landscape").

13. **PK2 fitting still matches on nouns in places.** The situation rule is clear and is quoted back in many
    reasons, so the wording works more often than not. Counter cases: `RC\picker\4b\4ba9af57*.json` (alaska s03)
    c052 "Its first road was the river": fitting 5, a minivan on "a paved mountain road in a snowy alpine
    valley", reason "A vehicle on a snowy road is the closest"; c061: fitting 7, a serpentine road on a green
    forested mountainside from a stock site, for a road reaching a small northern town. The rule gives one
    example pair only, and no instruction to say which of period, season, place and circumstance agree.

14. **PK4 puts the data first and the instructions last, and is long enough to be cut by a provider.** Two
    replies stored on 2026-12-03 for the unchanged Alaska s01 prompt (exact key match with
    `prompts\alaska_v3_c001_plan_pick_1.json`, 58,305 characters and 32 images) show the model received the end
    of the request only: `RC\picker\2d\2dc785f2*.json`: "The request I received is only the tail end of the
    picking rules and the output schema. It contains no clause texts ... The four visible assets (#29 ... #32)".
    `RC\picker\f5\f5e94577*.json`, stored 9 minutes later (its request was not rebuilt), answered with `"picks": {"c004": "#31", "c005": "#31", ...}` (a map, not
    the list the parser reads) and a `note` key. Nothing in PK1 or PK2 tells the model what to return when the
    clauses or records are missing.

15. **PK5 pays for the whole call again.** The repair message repeats the full prompt, adds the previous reply
    and resends every image, and asks for every clause again. 16 of 18 replayed scenes needed it
    (`out_*.txt`, lines "pick attempt 1"). Most first-attempt problems come from faults 1 and 2 (49 of 59), so
    the cure is in PK2, not in PK5.

16. **PK2 asks for search queries that are not run by default.** `judge.ladder_resource` is false since
    commit 3c513f3, so `search_again` is unused in a default run, yet 638 of 673 later rows with no pick carry
    1 to 3 queries (1,340 queries). The queries themselves ask by situation with place, year and medium (for
    example "Bethel Alaska 1960s wooden house photograph", "German infantry advancing France May 1940
    newsreel"); 36% hold a year. Two weaknesses when the step is on: some ask for a graphic or a page that the
    fitting and loose rules refuse ("Alaska 663000 square miles Texas 268000 comparison graphic"), and the rule
    does not say which sources will be searched (stock sites and archives get the same string).

17. **PK10 is called for every open clause at temperature 0.6.** 103 of 145 rows in the exact pairs come back
    `kind: null` (a question to the viewer, a line with no number, date or place). The picker call runs at 0.1;
    the restate call uses the `llm_json` default 0.6, so a replay with a changed prompt cannot be compared
    one to one. PK12 feeds the previous reply back as a Python repr (`'kind': None`), not JSON
    (`prompts\alaska_v3_c042_plan_restate_2.json`).

18. **PK2 hold: one direction is never used and the limit is not stated.** `hold` is "previous" in 39 later
    rows and "next" in none. The rule says "held a little longer"; the limit code applies is 7 s in total
    (ruling B). By reading only for the effect of the missing number.

19. **Tokens the picker does not need.** Each asset row is 1,000 to 1,500 characters. It carries `size`,
    `licence` (already reduced to `open_licence`), `page_url`, and up to 160 characters of uploader description
    that is often sponsor text (asset 22 of `prompts\alaska_v3_c042_plan_pick_1.json`: "Go to
    https://surfshark.com/noelphilips or use code NOELPHILIPS"). The rule about watermarks says the assets were
    already removed. The builder is `plan/edit.py:226` (not in this group). The record's `place` and `period`
    arrive cut mid-sentence ("No sig", "the falling snow looks like "), which removes the words "no sign names
    the location" that the identity rule depends on.

Checked and not a fault: the invented examples are not copied. In the 58 later reply files in `RC\picker` "mill",
"tent camp", "miners", "pier", "refugees" and "bridge opening" never appear, `"reason": "short"` is never
copied, and `start: 3.5` appears twice in 2,975 rows. No reply after 2026-11-19 contains an em dash in a
reason; one label does (`RC\picker\3b\3b0e630c*.json` c031). Each example stands alone, though: the brief asks
for two examples from different subjects wherever one is given.

#### Rulings not reaching this group's models

Picker (PK1 to PK5):
- A: carried ("shown plain: no words are ever typed over it", label only from the record). Gap: a label may
  come from the title of the whole upload, not from what the frames show (fault 9).
- B: the fill order is stated. Missing: the 7 s limit of a hold, and the last step (a setting fill). The AI
  limits are stated.
- C: carried by the best rule in the prompt. Gaps: pick used for the closest thing (fault 12), one example
  only (fault 13).
- D: not carried and not needed: presentation is chosen upstream. The picker is told that a panel's `pick` is
  the picture beneath.
- E: not carried and not needed for plain pictures.
- F: not carried. The record gives `people.count` and `facing_camera` but no face position, and the picker is
  not told that a still will be cropped to the frame shape. By reading only.
- G: stated without the times needed to follow it (fault 10) and without the one-use rule for loose and
  fitting (fault 3).
- H: not carried at all (fault 11).

Restate (PK6 to PK13):
- A: carried in the rules, contradicted by the example in PK9 (fault 6).
- B: partly. The AI rule is there; the model is not told where its layout sits in the fill order.
- C: not carried: "must not contradict" replaces "fits" (fault 4).
- D: not carried, and code forces full screen (fault 8).
- E: completeness is carried; the 3 s minimum is not (fault 7).
- F: not relevant.
- G: not carried: `used` is unexplained and one asset is named many times (faults 3 and 5).
- H: not carried.

After the rewrite (prompt set fable1): the picker carries A (label only when the frames show the thing), B
(order, the 7 s hold, the AI limits), C, G (one asset, one clause; `used_earlier_at` explained) and H. The
restate step carries A, B (its place in the order, null as the usual answer), C, E (in code: a clause under
3 s is not asked) and G. Still not carried, and why: F, because no record field gives the position of a face
and the picker cannot know the crop (it belongs to the describer record and the renderer); D for restated
maps, because the clause is open exactly because no picture was found, so there is nothing to put a panel
over (`ladder.py` `_commit` keeps `presentation="full"`); the last step of B (a setting fill), which is
`live.py`, not a model.

#### Old and new, side by side

All new texts are in `vidbush/judge/pick_prompts.py` below the line `prompt set fable1`, chosen at call time
(`VIDBUSH_PROMPT_SET=fable1`). With the setting empty the text sent is the original, byte for byte
(`tests/test_prompts_fable_picker.py`, hashes from `origin/v2/fix`). The independent check proved it a second
way: `E:\coding projects\Vidbush\scratch\fable_prompts_picker\verify\test_prove_default.py` loads
`pick_prompts.py`, `plan/edit.py` and `ladder.py` from `origin/v2/fix` as shadow modules and compares them with
the worktree modules: the seven constants, the builders on all 68 stored requests (equal to the stored text),
and `check`, `resolve` and the whole ladder with its restate and repair calls on 4,000 random replies.

**PK2, PK3, PK4: the picker request.** Old: `PICK_RULES`, `PICK_OUTPUT`, `pick_prompt()`. New:
`PICK_BRIEF_FABLE1`, `PICK_RULES_FABLE1`, `PICK_OUTPUT_FABLE1`, `pick_prompt_fable1()`, `_lean()`. `PICK_SYSTEM`
is unchanged. Both rule lists are over 80 lines, so the changed passages are quoted.

Shape of the request, old:

```
{"scene_purpose": ..., "clauses": [...], "assets": [...], "previous_scene_last_picks": [...],
 "images": ..., "rules": [22 rules], "output": {"picks": [one example row]}}
```

Shape of the request, new:

```
PICK_BRIEF_FABLE1 (what the reply is used for, what happens to a clause, the inputs field by field)

How to decide.
1. ... 20. (PICK_RULES_FABLE1)

scene_purpose: ...
clauses:   one compact JSON row a line
assets:    one compact JSON row a line, without size, licence and a video page address
           (an empty pool is said in words: "(none: no asset was found for this scene. Give every clause
           its row with pick, fitting and loose null, a reason and search_again.)")
previous_scene_last_picks: ...   ("(none)" for the first scene)
images: ...

Reply format. One JSON object, {"picks": [...]}, with one row for every clause, in order, and every
field in every row.
Example row with a pick (invented): {...}
Example row without a pick (invented, another film): {... "fitting": 4 ...}
If this request reached you without its clauses, reply {"picks": []} and nothing else.
```

Old, the empty clause (rule 1 against the loose rule):

```
... So saying nothing fits is cheap; a wrong picture is not.
... a clause with nothing at all is far worse than a loose picture.
```

New:

```
Every clause that needs a picture names a pick, a fitting or a loose asset: code sends the reply back
otherwise. Leave all three null only when every asset would show the viewer something false.
```

Old, identity:

```
A named real thing (the clause's real_thing) is only shown by an asset whose record supports that it is
that thing: its title, description, page text, date, or the text visible in the frame. ... copy into
identity the exact words of the record that show it is that thing, and name the record field they come
from (title, description, page_url, date, text_in_frame, ocr_text). Code checks that the words are in
that field.
```

New:

```
A clause with a real_thing takes a pick only when two things hold. The frames show it: shows, place or
text_in_frame describe that thing, not merely something else from an upload that is about it (animals in
a field, from a video titled with a road's name, do not show the road). And the record names it: copy
into identity one unbroken run of words from a single field, containing every word of real_thing.name
apart from small words such as 'the' and 'of', spelled the same, and put that field in identity_field
(title, description, page_url, date, text_in_frame or ocr_text). Code applies this second test word for
word and removes a pick that fails it. A date alone is not identity. When the record names the thing
only in other words, or does not name it, the asset is not a pick: give it as fitting if it shows the
right situation. ...
```

Old, repeats:

```
One asset may cover at most two shots in a row (a whole view, then one closer view): never three. Using
an asset again anywhere else is allowed only as a deliberate callback at least 60 s after its last
showing: set callback true and say what changed.
```

New (two rules, plus the opening rule that had no old text):

```
An asset fills one clause in the whole film. The one exception is a pick on two clauses in a row (a
whole view, then a closer one): never three, and at most 9 s on screen together. Code refuses any pick
on a clause longer than 9 s: give that asset as fitting instead. When several clauses name one asset as
fitting or loose, only the earliest gets it and the rest go to an AI still or stay empty. So decide
which clause each asset serves best, and give different assets to different clauses for as long as the
pool allows; repeat one as loose only when nothing else suitable is left.

An asset with used_earlier_at is spent: code refuses it as pick, fitting or loose. The exception is a
deliberate return to an earlier picture: pick it with callback true and say in reason what has changed
(code refuses a return within 60 s).

The first 60 seconds decide whether the viewer stays. Clauses with at_s under 60 get first call on the
strongest real assets (sharp, plainly the subject, moving where there is a choice), ahead of later
clauses, and each of them names a pick, a fitting or a loose asset wherever any asset can be shown
without telling the viewer something false.
```

Old, pick, hold, label, search_again:

```
pick: the asset that shows the thing the clause is about at the moment it is said ...
hold: for a clause with no pick, 'previous' or 'next' when that neighbouring clause's picture also fits
this clause's situation and could stay on screen across it, else empty.
label: a place, name or date label, only when the picked asset's record supports it ...
... give search_again: 1 to 3 queries that could find the missing picture, written from what the pool
did contain and what it lacked (example, invented: ... 'bridge opening ceremony 1931 photograph').
```

New:

```
pick: ... If your reason would say 'not X, but the closest', it is not a pick: give it as fitting or
loose, so the steps in between still get their turn. Example (invented): ... Example (invented): ...
hold: 'previous' when the picture of the clause before also fits this clause and can stay on screen
across it, 'next' when the picture of the clause after can start early. Only when that neighbour has a
real pick, the two clauses together last at most 7 s and, for 'next', the clause after is a plain
picture clause; else empty. A hold can fail, so name loose as well.
label: a place, a name or a date printed on the picture. Only for a pick whose frames show the named
thing, and only words found in the asset's facts or visible text; put that field in label_source.
Otherwise empty. A label never comes from what the clause hoped to show, nor from the title of an upload
whose frames show something else.
search_again: for a clause with no pick, 1 or 2 search queries for the missing picture: the subject in
its situation, with the place, the period or year and the medium (photograph, film, newsreel). Never ask
for a map, chart or graphic. Example (invented): ... Example (invented): 'telephone operators at
switchboard 1920s film'.
```

What changed and why. The rules now come before the data and the reply format comes last, with the answer to
give when the data is missing (fault 14). The inputs are explained field by field, and the record is split
into what the describer saw in the frames (trusted for what is on screen) and what the uploader wrote about
the whole upload (trusted for where it comes from): a pick of a named thing and a label now need both (fault
9). The identity rule states the word test code applies (fault 1). The contradiction on empty clauses is gone
and the second example row shows a filled no-pick row (fault 2). One asset, one clause, and
`used_earlier_at`, are stated (faults 3 and 10); the opening rule is new (fault 11); "closest" goes to
fitting (fault 12); every example has a second one from another subject and fitting asks the reason to say
what agrees and what is missing (fault 13); hold names its 7 s (fault 18); queries never ask for a graphic
and are 1 or 2, since the step is off by default (fault 16). The situation rule keeps its wording. The rule
"marked assets are removed before you see it" was folded into one refusal rule that names `quality`.

Added by the independent check, each from a code path the first rewrite left unstated:
- An empty pool reached the sentence for missing data ("without its clauses or its assets"), so a scene with
  nothing found would answer `{"picks": []}` and lose every reason and `search_again`. `edit_scene` calls the
  picker whatever the pool size (`plan/edit.py:653`). The sentence now names the clauses only (a request cut at
  the front loses them first) and an empty pool is said in words.
- `edit.check` refuses any pick that stays on screen over 9 s (`plan/edit.py:380`), so a clause longer than
  9 s can never take a pick: 4 of 274 clauses in the ten stored first-attempt inputs (for example c054, 10.4 s,
  in `prompts\alaska_v3_c042_plan_pick_1.json`). The repeat rule now says so and sends the asset to fitting.
- `step_hold` refuses 'next' when the clause after is a layout, and an AI neighbour (`ladder.py`, `step_hold`);
  `edit.alternate` refuses a fitting or loose asset marked low_resolution (`plan/edit.py:313`). Both are in
  the rules now.
- The AI rule did not say which field it governs; it now says an AI still can only be a pick.
- The opening rule said no opening clause "is left without a fitting or loose asset", against the rule that
  allows all three null when every asset would show something false; it now carries that exception.
- The brief explains `medium`, `grammar` and the layout-only clause fields, which the rows carry (`medium` on
  274 of 274 stored clause rows) and no text named. The restate brief names `treatment`.

**PK5: picker repair.** `pick_retry()` is unchanged in both sets: under fable1 it carries the new request
(the format section, then the previous reply and the problems). The cure for 49 of 59 first-attempt problems
is in the rules, not in this message (fault 15).

**PK6 to PK10: the restate request.** Old: `RESTATE_SYSTEM`, `RESTATE_KINDS`, `RESTATE_RULES`,
`RESTATE_OUTPUT`, `restate_prompt()`. New: `RESTATE_SYSTEM_FABLE1`, `RESTATE_BRIEF_FABLE1`,
`RESTATE_KINDS_FABLE1`, `RESTATE_RULES_FABLE1`, `RESTATE_OUTPUT_FABLE1`, `restate_prompt_fable1()`.

Old system:

```
You are the director of a documentary. The editor found no picture for some clauses. You restate each
one as a layout that needs no missing picture. Reply with one JSON object only.
```

New system:

```
You are the director of a documentary. The picture editor found no picture for some clauses of one
scene. For each you decide whether a simple layout drawn by code (a number, a date, two pictures side by
side, a map) states the clause's point, or whether the clause is better left to a plain picture. Reply
with one JSON object only.
```

Old kinds and rules (whole text):

```
number_over_footage: a number from the clause, with its unit, over real footage we have
split_comparison: two things we do have pictures of, side by side
date_title: a date or period title over related real footage
route_map: a map of the places or the route the clause names

1 What your output is used for: code draws the layout from your fields over the asset you name, so the
  clause states its point without the picture that could not be found. A layout that needs a picture we
  lack fails again.
2 Choose kind from the list given. Use only assets from the pool list, by number, and only ones whose
  record shows real footage or a real photograph (never an AI still beneath a named real person, event
  or document).
3 The asset beneath must not contradict the clause's place or period (no modern beach under a past
  event), because the typed words then sit on a picture that says something else.
4 text: what is typed on screen, at most 6 words: only a number with its unit, a date, or short labels;
  never a stretch of the narration typed out. anchor: the exact clause words the text appears on.
5 A layout is drawn only when it is complete: both pictures of a comparison, every place of a map, the
  picture beneath. When it cannot be complete, set kind null.
6 For route_map give places, the place names in the order they are said. For split_comparison give
  pictures, two asset numbers, and text as 'left words / right words'. For the other kinds give beneath,
  the asset the text sits over.
7 When no layout can state the clause honestly with what we have, set kind null and say why.
8 No em dash characters anywhere.

output: {"restated": [{"clause": "c001", "kind": "text_over_footage", "text": "", "anchor": "",
         "beneath": 4, "pictures": [], "places": [], "reason": "short"}]}
```

New (whole text, the brief shortened to its first paragraph; the rest is the field list):

```
What your reply is used for. Code draws each layout you give from your fields alone, and nobody reviews
it before the render. A clause you leave at kind null is not lost: it is filled next by a neighbouring
picture held on, an AI still or a loosely related real picture. So kind null is the usual answer, and a
layout is worth giving only when the clause says a number, a date, a comparison or a route the viewer
should read. A layout that cannot be drawn whole is dropped.

Kinds.
- number_over_footage: a number the clause says, with its unit, over a pool picture
- split_comparison: two things the clause compares, each shown by a pool picture, side by side
- date_title: a date or period the clause says, over a pool picture
- route_map: a map drawn by code from place names alone: two or more places the clause names. It uses
  no pool asset, and a map picture in the pool is not a route_map

How to decide.
1. text: what is typed on screen, at most 6 words: a number in digits with its unit, a date, or a short
   label, taken from what the clause says. Never a stretch of the narration typed out. anchor: the exact
   words of the clause the text appears on.
2. beneath (number_over_footage and date_title): the pool asset the text sits on. It must fit the clause
   as a picture would: its period, season, place and circumstance agree with the clause's setting,
   because typed words on a picture from another situation tell the viewer two different things. Sharing
   a word or a region with the clause is not fitting. It is a photograph or film, never a map, page,
   drawing or graphic (look document or illustration). Example (invented): '340 beds', for a line about
   a new hospital, sits on a period photograph of one of its wards, not on a clip of the town's harbour.
   Example (invented): 'March 1931', for a line about a bank closing, sits on a 1930s street with a
   queue at a door, not on a modern shopping street.
3. Under a clause with a real_thing the viewer reads the picture beneath as that thing, so beneath must
   be one of the clause's names_it numbers. When names_it is empty, give route_map if the clause names
   two places, else kind null.
4. Each asset serves one clause: code keeps the first clause that names it and drops the others, so
   never name one asset twice.
5. A video beneath needs clip_s of at least the clause's seconds. A still beneath only where seconds is
   at most 9.
6. split_comparison: pictures is two asset numbers, each plainly showing its side, and text is 'left
   words / right words'.
7. route_map: places is the place names in the order they are said, each written so a map can find it
   ('town, region or country'). No text, anchor or beneath.
8. When no layout states the clause honestly with what the pool has, set kind null and give only clause,
   kind and reason.
9. No em dash characters anywhere.

Reply format. One JSON object, {"restated": [...]}, with one row for every clause, in order.
Example row (invented): {"clause": "c020", "kind": "number_over_footage", "text": "340 beds", ...}
Example row (invented): {"clause": "c021", "kind": "route_map", ... "places": ["Lisbon, Portugal",
  "Recife, Brazil"], ...}
Example row (invented): {"clause": "c022", "kind": null, "reason": "A question to the viewer: no number,
  date or place to read."}
If this request reached you without its clauses, reply {"restated": []} and nothing else.
```

What changed and why. The model is told where its layout sits in the fill order and that null is the usual
answer, since 103 of 145 stored rows are null anyway (fault 17). "Must not contradict" became the picker's
situation rule, with two examples, and a map or page is never the picture beneath (fault 4). The three rules
code enforces are stated with the facts to obey them (fault 5). The removed kind is gone from the example and
there are three rows of different kinds (fault 6). route_map says it is drawn by code from two or more named
places and never from a pool asset (fault 8).

**PK11, PK12, PK13: the code-built parts of the restate call** (`ladder.py`, `step_restate`,
`_restate_pool_fable1`, `_apply_restate`), all branched on `prompt_set.active() == "fable1"`.

Old pool row and repair text:

```
{"n": 13, "media": "video", "shows": "...", "title": "...", "used": true}

<prompt>\n\nYour previous reply and the problems found in it:\n{'restated': [{'clause': 'c072',
'kind': None, ...}]}\n\nProblems:\n- ...
```

New:

```
{"n":13,"media":"video","shows":"...","place":"...","period":"...","look":"...","title":"...","clip_s":8.4}
(used assets are left out; each clause with a real_thing gets "names_it":[4,9])

<prompt>\n\nYour previous reply is below, followed by the problems code found in it. Return the whole
corrected JSON object; where a problem cannot be fixed, set that clause's kind null.\n\nPrevious
reply:\n{"restated": [{"clause": "c072", "kind": null, ...}]}\n\nProblems:\n- ...
```

Also under fable1 only: a clause shorter than `LAYOUT_MIN_S` (3 s) is not sent to the restate step at all
(ruling E, fault 7: the model could obey a "seconds under 3" rule, but code can decide it for certain, so it
moved to code); a route_map with one place is refused; the call runs at temperature 0.1 instead of the 0.6
default, so two runs can be compared; the look-alike problem sentence points at `names_it` instead of
offering "a date_title over something else", which failed the same check.

#### Offline checks

No model was called. Each input is an exact key match from `scratch\fable_prompts_picker\prompts\`; the new
request was rebuilt from the same clauses and assets with `scratch\fable_prompts_picker\rw\offline.py`, which
also asserts that the default builder still returns the stored text for all ten picker inputs.

Picker request (PK2 to PK4), five first-attempt inputs, with the retry reply where it shows the fault:

1. `alaska_v3_c063_plan_pick_1` (reply d36f617d, retry ec8dafe3), scene s04, 17 clauses, 24 assets. Old reply:
   c064 picks asset 2, whose `shows` is two deer in a meadow, on identity "Dalton Highway" from the title; c065
   quotes "Coldfoot, Alaska Dalton Highway" for the name "Coldfoot Camp truck stop" and is refused by code;
   asset 19 is loose for 3 clauses; two queries ask for maps. New wording: the brief says facts describe the
   whole upload and the identity rule needs `shows`, `place` or `text_in_frame` to describe the thing, with
   this very case as the bracketed illustration in general words (animals in a field under a road's name), so
   c064 becomes a no-pick with a fitting road picture. For c065 the word test is stated, the picker can see
   that no field holds "Coldfoot Camp truck stop" in one run, and gives the asset as fitting, where it is
   shown plain with no label instead of being picked, refused and sent again. Map queries are ruled out.
2. `alaska_v3_c103_plan_pick_1` (7dde0d95), s06, 13 clauses, 30 assets. Old: c113 quotes a whole video title
   for "Unveiling Balto statue" (refused: "unveiling" is not in it); asset 2 is fitting for 3 clauses and
   asset 1 loose for 3, with 30 assets in the pool. New: the one asset, one clause rule says only the earliest
   clause gets it, and with 30 assets for 13 clauses the pool allows different assets. Expected: no asset named
   more than once. The c113 case goes to fitting by the stated test.
3. `alaska_v3_c175_plan_pick_1` (05200566), s10, 13 clauses, 26 assets. Old: c189 quotes "West Quoddy Head
   Lighthouse" for the name "West Quoddy Head Light" and c175 quotes the map's own title for a name ending in
   "wall map"; both are refused by code; asset 14 is loose for 4 clauses; 2 map queries. New: "spelled the
   same" makes the picker give these as fitting. That removes the retry and still shows the picture, but
   without its label, and it is the right picture: the loss is in `plan/edit.py identity_supported` and in the
   director's long names, not in wording. Needs an A/B, and a code change by the owner of `plan/edit.py` would
   gain more than any wording here.
4. `dunkirk_v3_c001_plan_pick_1` (f25ddddd, retry 726d78d7), s01, 18 clauses of which 17 start before 60 s,
   25 assets. Old: c001 passes on identity "In 1940" (the date loophole); c004 quotes a true description and is
   refused, picks another asset on the retry, is refused again and ends with nothing at 10 s; 12 clauses have
   no pick. New: "a date alone is not identity" closes the loophole from the prompt side (code still accepts
   it). For c004 the picker is told in advance that a quote without every name word fails, so the lifeboat
   picture goes to fitting, which is step one of the fill order and is not identity checked: the clause is
   filled. The opening rule tells it these 17 clauses get the strongest assets first and none is left without
   fitting or loose. Whether Sonnet really reorders its choices for the opening needs an A/B.
5. `dunkirk_v3_c034_plan_pick_1` (1d9af4e1, retry c0407a88), s03, 20 clauses, 15 assets. Old first reply: 20
   rows, 15 with pick, fitting and loose all null, the direct result of "saying nothing fits is cheap" and an
   example row with all three empty. Old retry: asset 1 is loose for 16 clauses, so one is filled and 15 fall
   through. New: the sentence is gone, the rule says code sends an empty row back, the second example row is a
   filled no-pick row, and assets must be spread. With 15 assets for 20 clauses some rows will still share or
   stay null. Expected: no repair call for empty rows, and 10 or more clauses filled by a real picture instead
   of 1. The exact count needs an A/B.

Request order (fault 14): the stored reply 2dc785f2 saw only the tail of the old request (rules and output)
and wrote prose. Under the new order a request cut at the front still ends with the reply format and the
sentence for missing data, so the reply is `{"picks": []}`, which `edit.check` reads as "no answer" for each
clause (test `test_the_reply_for_a_request_without_its_data_is_read_without_error`). A request cut at the
front loses the rules instead of the data; neither set can prevent the cut itself.

Restate request (PK6 to PK13), five first-attempt inputs. The new pool rows need the describe records, so
`names_it` was not computed for these inputs; sizes are estimates:

1. `alaska_v3_c072_plan_restate_1` (f1fde5ff, retry 04d19fe2), 6 clauses, pool 24. Old: c072 "1967, Bethel,
   Alaska" over asset 13 (a close-up of a pregnant belly, `used: true`, not named as Bethel); c076 "24 years"
   over asset 18 (`used: true`), and on the retry over a dog sled clip "because it does not contradict". New:
   3 of the 6 clauses are under 3 s and are not asked; the 10 used assets are not in the pool, so 13 and 18
   cannot be named; c072 may only use a `names_it` asset; for c076 the beneath rule asks for the situation of
   the line (a woman who ran a home for 24 years), and its two examples are of exactly this kind of mismatch,
   so the expected answer is kind null.
2. `alaska_v3_c085_plan_restate_1` (9a0897d0), 8 clauses, pool 30. Old: c086 "Anchorage, 1925" over a colour
   map of a trail; c087 and c100 over used assets; c088 and c098 over look-alikes for a named plane type and a
   named musher. New: a map is never the picture beneath; used assets are absent; c088 and c098 are limited to
   `names_it`. Expected: 2 or 3 layouts instead of 5, none refused.
3. `alaska_v3_c175_plan_restate_1` (7e82ae37), 8 clauses, pool 26. Old: route_map for c175 and c181 reasoned
   from map asset 6; c181 `["Hawaii"]` and c186 `["Aleutian Islands"]` are one-place maps; c177 and c181 are
   2.5 s and 2.4 s. New: c177 and c181 are not asked; the kind line says route_map uses no pool asset and
   needs two places, and code refuses one place; c190 cannot use the spent asset 24. Open risk: c175 names
   "Texas, Florida" and the model may still give a two-place map for a line that is about a map, not a route.
   Needs an A/B.
4. `dunkirk_v3_c036_plan_restate_1` (dcdc008f), 19 clauses, pool 15. Old: 17 null; c036 types "Operation
   Dynamo, 1940" over a telephone exchange (used, and the line says no date); c038 "45,000 men" over soldiers
   crouching in woodland. New: 10 of 19 clauses are under 3 s and are not asked, which removes about half the
   request; c036 has no date in the clause ("a date or period the clause says") and its asset is not offered;
   c038 is a number the clause says, so a layout is right, and whether the model accepts woodland soldiers for
   a line about planners' expectations needs an A/B.
5. `dunkirk_v3_c091_plan_restate_1` (c11a3116, retry c1202f5e), 15 clauses, pool 15. Old: asset 13 is beneath
   for 6 clauses, 3 of them 2.8 s long. New: those 3 are not asked; "never name one asset twice" with its
   reason (code keeps the first) leaves one of c091, c098 and c101 on asset 13, and c091 (a named siege) only
   if 13 is in its `names_it`. Expected: 1 or 2 layouts, no "already used" repair.

Repair message (PK12): `prompts\alaska_v3_c042_plan_restate_2.json` shows the old reply fed back as
`{'kind': None, ...}`. Under fable1 it is the JSON the model wrote
(`test_fable1_restate_call_carries_the_facts_code_checks`). With used assets gone and `names_it` given, 40 of
the 48 replayed restate problems (24 look-alike, 16 already used) cannot arise in the first place.

#### A/B checks

`pick_replay` reads the stored candidates and director plans and makes paid picker and restate calls (its
own cache is in the out folder, so the two sets never share replies). Not run here. Run from the worktree,
once with the setting empty into `...\ab_old\<film>` and once with `VIDBUSH_PROMPT_SET=fable1` into
`...\ab_fable1\<film>`:

| prompts | command | what to compare | expected gain |
|---|---|---|---|
| PK2 to PK5, empty rows and spread | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. /c/projects/vidbush_tmp/.venv/Scripts/python.exe -m vidbush.judge.pick_replay "E:\coding projects\Vidbush\output\dunkirk_v3" "E:\coding projects\Vidbush\picker\ab_fable1\dunkirk_v3" --direct-from "E:\coding projects\Vidbush\output\dunkirk_v3" --scenes s01,s03,s06 --budget 4` | in `picks.json` and `metrics.json`: problems on pick attempt 1 (old replay: s03 15, s06 12), scenes needing the repair call, clauses with `filled_by` none or ai_still, the largest number of clauses naming one asset as loose (old: 16) | high |
| PK2, identity and frames | the same command on `output\alaska_v3`, `--scenes s04,s06,s10` | identity problems on attempt 1 (old: 16 in the film); c064 no longer picks the deer clip; picks whose `identity_field` is title while `shows` does not describe the thing (read 20 by eye); right pictures now shown as fitting without a label (c189, c065) | high |
| PK2, opening | the dunkirk command, scene s01, and `output\alaska_v3_open` with `--scenes s01,s02` | `filled_by` of every clause with `at_s` under 60 (old alaska_v3_open: none 16, ai_still 12, pick 2); whether later clauses of s01 lose assets to earlier ones | medium |
| PK6 to PK13 | the same runs (the restate step runs inside them) | restate problems on attempt 0 (old: 48 over the two films), scenes needing the restate repair (old: 16 of 18), layouts kept, and by eye whether each picture beneath fits the line (c076, c038, c175) | high |
| request order | the alaska command with `--scenes s01` (58,000 characters, 32 images) | whether a reply ever comes back as prose or as a map of picks; if it does, the provider is cutting the request and the pool size is the cure | low |

The restate call under fable1 runs at temperature 0.1 and the old one at 0.6: compare counts over whole
scenes, not single rows.

#### Left alone, and why

- PK1 `PICK_SYSTEM`: short and correct. The sentence for missing data sits at the end of the new request.
- PK5 `pick_retry()`: the format works; its volume falls when PK2 stops causing the problems.
- PK2 situation rule: kept almost word for word; stored reasons quote it back.
- PK2 document, start and licence rules: no fault in stored replies; reworded only to name record fields.
- PK7 lines for number_over_footage, split_comparison and date_title: the meaning is unchanged.
- PK14 `step_resource` and `pick_stage.resource()`: pass the picker's queries on unchanged; the wording of
  the queries is set in PK2. Off by default.
- PK15: the same request as PK4, so it follows the set.
- PK16 `pick_stage.py:100`: passes a reject reason; the text is built in `visuals/ai_images.py` (stills group).
- `pick_replay.py`: builds no model text.
- `ladder.py` `_commit`, `presentation="full"` for a restated route_map: there is no picture to put a panel
  over on a clause that is open because no picture was found. Reported, not changed.
- Ruling F: not put in any prompt of this group, because the picker cannot judge it from its inputs.

Unowned sites this group depends on (not edited here; `plan/edit.py` already carries three fable1 branches from
an earlier pass: the empty-clause sentence, the start range in the clip problem, and a null element pick):
`plan/edit.py:159 identity_supported` (the date pass and the every-word test, the largest remaining loss of
right pictures), `plan/edit.py:201 shortlist` (a shared-word filter before the picker sees the pool),
`plan/edit.py:226 prompt_record` (160 character facts with sponsor text), `plan/sheets.py:81 asset_card`,
`judge/resource.py:16 shots_for`, `judge/describe.py` (place and period cut mid-sentence).

#### Token count

Characters divided by 4. Instructions alone:

| prompt | old | new |
|---|---|---|
| PK1 `PICK_SYSTEM` | 82 | 82 |
| PK2 rules (new: brief 576 plus rules 2,008) | 1,675 | 2,584 |
| PK3 example rows | 90 | 226 |
| PK6 restate system | 45 | 83 |
| PK7 kinds | 74 | 106 |
| PK8 rules (new: brief 302 plus rules 478) | 337 | 780 |
| PK9 example rows | 38 | 148 |
| group total, instructions | 2,341 | 4,009 |

Whole requests on the stored inputs (text only; the images are the same):

| request | old | new |
|---|---|---|
| picker, alaska s04 (c063) | 11,880 | 12,080 |
| picker, alaska s06 (c103) | 12,540 | 12,790 |
| picker, alaska s10 (c175) | 11,600 | 11,970 |
| picker, dunkirk s01 (c001) | 12,790 | 13,020 |
| picker, dunkirk s03 (c034) | 9,310 | 9,910 |
| restate, alaska c072 | 3,090 | about 3,040 |
| restate, alaska c085 | 3,760 | about 4,330 |
| restate, alaska c175 | 3,840 | about 4,200 |
| restate, dunkirk c036 | 4,170 | about 3,840 |
| restate, dunkirk c091 | 4,190 | about 4,120 |

The new columns include the 160 picker and 11 restate tokens the independent check added. The instructions
grew by 1,670 tokens and the compact rows gave most of it back, so a picker request is 1.7 to 6.4 percent
longer and a restate request between 8 percent shorter and 15 percent longer. The saving is in
calls, not in words: each picker repair resends the whole request and every image (16 of 18 scenes), and each
restate repair resends its request (16 of 18 scenes). The asset rows are still 1,000 to 1,500 characters
each; trimming them further is `plan/edit.py prompt_record`.


---

### Describer and small vision prompts

Review first, then the rewrite (sections from "Old and new" on). Evidence was read from the stored describe records
(`E:\coding projects\Vidbush\describe_cache\*.json`, 1082 records), the reply cache
(`E:\coding projects\Vidbush\vidbush_tmp\data\reply_cache\`, plus the v2-audit and v2-picker worktree caches) and the
work folders under `E:\coding projects\Vidbush\output\`. Counting scripts are in
`E:\coding projects\Vidbush\scratch\fable_prompts_describer\` (stats.py, replies.py, cases.py, picker.py, lowres.py,
small.py).

Two facts that frame everything below:

- The describer seat lists Gemini Flash first, but 1009 of the 1081 stored describer replies came from
  `claude-sonnet-5-5` (the openlux fallback), 72 from Gemini Flash. A rewrite has to read well for both models. Sonnet
  writes about 60 percent more per record (mean 895 characters against 556).
- The picker does not read the record as stored. `vidbush/plan/edit.py:226` (`prompt_record`) passes only `shows`,
  the whole `people` object, `place`, `period`, `look`, `text_in_frame` cut to 400 characters, `ocr_text` cut to 600,
  `quality` and `usable`. A new top level field does not reach the picker until that function passes it. A new key
  inside `people` does.

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| D1 | vidbush/judge/describe.py:39 `SYSTEM` | describer (fallback role: vision) | describer: closerouter Gemini 3.8 Flash, then openlux Sonnet 5.5, then wellflow Gemini | Describe one asset for a picture editor, only what is visible, one JSON object | system text only | V2 | 65 |
| D2 | vidbush/judge/describe.py:45 `RULES` (9 rules, built with `LOOKS` line 37 and `QUALITY` line 33) | same | same | Field by field instructions: shows, people, place, period and look, text_in_frame, quality, usable | sent inside D4 | V2 | 450 |
| D3 | vidbush/judge/describe.py:70 `OUTPUT` | same | same | The reply shape, as an empty JSON skeleton | sent inside D4 | V2 | 60 |
| D4 | vidbush/judge/describe.py:206 `_prompt` (call at line 269) | same | same | User message: JSON of `asset` (one sentence: a still, or a clip with its frame times), `rules`, `output`. Sent with 1 frame (still) or 3 frames (video) at 640 px, detail high | JSON: shows, people{count, doing, facing_camera}, place, period, look, text_in_frame, quality[], usable[{from, to, note}]. Cleaned and cut by `_clean` (line 215) | V2 | 560 in, 150 to 250 out |
| S1 | vidbush/learn/style_learner.py:36 `CLASSIFY_SYSTEM` | cheap_classifier | closerouter Gemini 3.8 Flash, then openlux, wellflow | Classify one shot of a reference video from two keyframes, strict JSON | `{"type", "score", "reason"}`; code reads only `type` (line 104) | neither (the `learn` command) | 45 |
| S2 | vidbush/learn/style_learner.py:39 `CLASSIFY_PROMPT` (call at line 102) | cheap_classifier | same | The nine labels with one line each | as S1 | neither | 120 |
| T1 | vidbush/render/thumbnails.py:37 `JUDGE_SYSTEM` and :38 `JUDGE_PROMPT` (call at line 98) | judge | Gemini 3.8 Flash | Score one frame as a thumbnail background for "a video about: {shot.intent}" | `{"score": 0-100, "reason"}`; code reads `score` | both (packaging) | 75 |
| T2 | vidbush/render/thumbnails.py:41 `SYSTEM`, user built at :151 (call at line 153) | writer | Opus 5.5 | Three thumbnail texts, 2 to 4 words, uppercase, from the title options | `{"texts": [3]}`; `_short` drops any text over 4 words or 24 characters | both (packaging) | 90 |
| T3 | vidbush/render/thumbnails.py:137 `_ai_background` (call at line 139) | image | Elevate gpt-image, then Algrow | Image prompt: "Cinematic, dramatic documentary still illustrating: {title}. ... no text, no logos." | one image file | both (packaging) | 35 |
| P0 | vidbush/render/package.py:71 `system_prompt` | writer | Opus 5.5 | Adds "Write every text in {language}." to T2, P1, P2 | text | both | 6 |
| P1 | vidbush/render/package.py:27 `SYSTEM`, context :172 `_context`, user :182 (call at line 184) | writer | Opus 5.5 | Three titles under 70 characters and 10 to 15 tags, from title, format, chapter titles and the first three beats | `{"titles": [3], "tags": [..]}` | both (packaging) | 300 |
| P2 | vidbush/render/package.py:287 (call at line 289), same system and context | writer | Opus 5.5 | A 150 to 250 word description in 2 or 3 paragraphs | `{"description": "..."}` | both (packaging) | 300 in, 300 out |

No model or search text in `vidbush/judge/prefilter.py`: it is local OCR and OpenCV only. Its reject strings
("burned_in_captions (prefilter: ...)", "channel_logo (...)", "talking_head (...)") are read by code and logs, never by a
model. No retry or repair message and no query builder exists in any of the five files.

#### Faults

Each entry: prompt id, the fault, the ruling or review question it breaks, the evidence.

**F1. D2 and D4, `usable` is tied to the frame times, so a third of most clips is lost.** Review question: the format
steers the answer. The rule says "the time ranges worth using, from the frame times given" and the asset line says "The 3
images are frames at these times". Three frames sit at 1/6, 3/6 and 5/6 of the clip, so a model that follows the rule
answers "first frame time to last frame time", which is 67 percent of the clip. Of 437 stored videos with a range, 256
have ranges covering 60 to 70 percent of the clip and the median share is 0.67; only 78 cover the whole clip. Example:
`describe_cache\00d862faad629ac87335bd1b_35.1-43.7.json`, clip 35.1 to 43.7 s, frames at 36.51, 39.4, 42.28, usable
"from 36.5 to 42.3". The picker is told to start inside a usable range and reasons with it:
`reply_cache\picker\19\191a888e...5dcd299ee045c00.json` c045 "The usable range of 2.4 s covers the 2.24 s clause." Short
clips fail the length check that a whole clip would pass, which costs fitting real pictures (ruling B, first step).

**F2. D2, no quality label for a burned-in title, caption bar or name strap, and an empty `usable` blocks nothing.**
Contradicts another prompt: `vidbush/judge/pick_prompts.py` tells the picker never to pick "a picture with a burned-in
title, channel name or caption", but the describer rule narrows `burned_in_subtitles` to "dialogue or narration text".
85 records mention a caption, title card or text overlay in their own words; 70 of them list no blocking quality.
`describe_cache\29026cc575f56d8de40014ef_1.4-8.9.json`: shows "... with a title overlay reading 'SEASON ONE ALASKA' and,
in later frames, a colourful illustrated bus driving across", quality `[]`, usable `[]`. The model used the empty range
to say "do not use", but `edit.py:275` falls back to the clip start when there is no range, so the clip stays pickable.
151 of 588 video records have no usable range; 51 of those carry no blocking label. The picker had to find this itself:
`reply_cache\picker\24\24bf18c4...05afb70ccadfcd3.json` c109 "both web images with a caption burned in ('Balto of
Nome') ... A burned-in caption rules them out"; the two records (`describe_cache\94444288d1eb7e013fae470a.json`,
`bad581f2e740998f6fd2b534.json`) have text_in_frame "Balto of Nome." and quality `[]`.
`reply_cache\picker\28\28f0c889...c44c3c7a5c5f81e.json` c158 "Starts after the burned-in title text is gone."

**F3. D2 and D3, `look` has no value for a map, chart or table, so they are filed as photographs.** Rulings D and C,
and it defeats a code check. `LOOKS` mixes the medium (black_and_white, colour_film, modern_digital) with the kind
(illustration, document). Of 114 records whose `shows` names a map, look is modern_digital 38, illustration 35, document
25, black_and_white 11, colour_film 4, unknown 1. `STAND_IN_REFUSED_LOOKS = ("document", "illustration")`
(`edit.py:284`, used at `edit.py:309` and `live.py:305`) is what keeps pages and drawings out of the fitting, loose and
setting fill steps, so 53 map records pass as plain photographs. Example:
`describe_cache\1ff06f3b7ec15531aa5f2680.json`, shows "A wall map of the United States with each state tinted a different
colour ...", look "modern_digital". Nothing in the record tells the planner or picker "this asset is a map, a chart, a
table, a document page", which is what the panel default (ruling D) needs to know.

**F4. D2, `period` is free prose but code reads it for a year.** Asks for a form the reader cannot use.
`live.period_agrees` (`vidbush/plan/live.py:272`) needs a four digit year or decade, or one of the words present, today,
contemporary, modern, recent. 341 of 1082 records have neither; 220 of those do name the time, in words the code cannot
read: `describe_cache\04d721d0e44e253a9542e4be_4.3-9.4.json` "Mid-20th century military setting, judging by the steel
helmets, long greatcoats and webbing straps, shot on black and white film." Such a record "never agrees with a
historical clause", so the setting fill (ruling B, last step, and ruling C) cannot use it. A further 159 records spend
the field on what is absent: "No clothing, vehicles or buildings are visible ..." (23 records open with exactly this).

**F5. D2 and D3, no season, no time of day, no indoor or outdoor.** Ruling C (fit by period, season, setting). The
record has no place to say winter or summer, so the picker cannot match on it:
`reply_cache\picker\36\368643b2...02f36dcc447138d.json` c010 "The pool has no photo or film placed in Anchorage in
summer 1958. The 49th-star moose float is a statehood party but the place and season are not stated in its record." The
record is `describe_cache\4c720f28f69538efa5864c53.json` (place "A city street in front of a plain multi-storey concrete
building, with utility poles and a tree in the background. No si", cut). Season words turn up only by chance (snow in
223 records, summer in 4).

**F6. D2, no length guidance, so `_clean` cuts fields in mid sentence, and the cut removes the useful end.** Format
fault and token waste. Raw replies against the caps in `_clean`: place over 200 characters in 425 of 1081 replies,
people.doing over 160 in 227, usable note over 120 in 236 of 522, period over 160 in 91. 418 stored places end in mid
word: `00d862faad...json` "... The horizon is lost in haze. No sign or landmar". The cut hits the end of the field,
which is where the model puts the naming evidence the place rule asks for
(`describe_cache\2201592eb106822f67c8e141.json` place ends "A caption bar names the Alaska State Library - Historical
Collections.", just inside the cap). Much of the length is filler about absence: 411 places say no sign or text names
the location, 343 of the 632 records with count 0 fill `doing` with "No people are visible.", and F4's 159 periods.

**F7. D2, `low_resolution` asks for a judgement the model cannot make.** Asks for a decision without the information.
The model sees a 640 px frame whatever the source size. Of 320 stills matched back to their files, 30 are flagged
low_resolution and 7 of those have a short side of 1080 or more, for example
`describe_cache\c6b68e3723969e217a79dad2.json` (7567 x 5786 archive card, flagged because its small type is unreadable
at 640 px), while 95 stills under 1000 px on the long side are not flagged
(`describe_cache\c3dffaff2c1d4e1c21fe4ec2.json`, 491 x 407). Code refuses a stand-in on this label (`edit.py:309`,
`live.py:305`), so good large scans are lost and small pictures pass.

**F8. D2 and D3, nothing about where faces sit in the frame.** Ruling F. `people` has count, doing and facing_camera
only. 450 records show people; the crop and zoom steps get no warning that a head is large, or at or over a frame edge.
23 records mention an edge unprompted (`describe_cache\1e672174a207e6a4e0d6d46b_0.2-6.2.json` "another person sits on
a wooden sled at the right edge of the frame"), which shows the model sees it when it matters. `facing_camera` also
merges "looks at the camera" with "speaks to the camera": 75 records are true, 25 of them with presenter_to_camera, so
50 are ordinary portraits and the field tells the picker nothing the quality label does not. By reading only for the
effect on crops: no stored reply records a cut face.

**F9. D2, `text_in_frame` asks for every word, pays for it, and does not say which text was added on top.** Token
waste and ruling A support. "every readable text in the frames, transcribed exactly" produced up to 3989 characters; 9
replies pass the 1200 cap, 44 pass the 400 the picker is shown, and for stills the local reader already stores the page
(177 stills have both fields, mean 258 and 280 characters). The field does not separate text that belongs to the scene
(a sign, a newspaper page) from text someone laid over the picture, which is the difference F2 needs. "transcribed
exactly" also collides with "No em dash characters anywhere":
`describe_cache\adf52a3db164c6389d75210c_0.2-12.0.json` carries one in text_in_frame.

**F10. D2, one example only.** Review question on examples, by rule. The place rule has a single example ("a harbour
town with wooden houses under snowy hills"). The lane standard is two labelled examples from different subjects. Copy
check: one record uses harbour and town together (`describe_cache\9ab94103dbcc5d0a02769a0c.json`) and it is a real
harbour town, so no copying was found.

**F11. D4 and the cache, switch hazard, not a wording fault.** `describe_one` stores the record under the content
hash with `VERSION = 1` (`describe.py:255` to 279) and ignores the prompt set. With the set switched to fable1 every
asset already described is served its old record, and new records land in the same folder. The rewrite has to keep the
two sets' records apart without moving the default path.

**F12. T1, the frame is scored against one shot's wish, not against the film.** Asks the wrong question.
`JUDGE_PROMPT.format(intent=shot.intent)` puts the shot's intent where the prompt says "a video about". Stored judge
replies (matched by content, the request was not rebuilt):
`reply_cache\judge\03\03215bd4...1061c71710a5062772c.json` score 15 "The image features Winston Churchill rather than a
case file, is low in color contrast, and contains a prominent watermark";
`reply_cache\judge\04\047e7278...8ac0a0fa8bc9bfc1801.json` score 38 "depicts a large crowd rather than a lone soldier or
visible departing ship". A strong frame of the film's subject loses to a dull one that matches its own shot. The rubric
has no anchors (72 thumbnail style replies spread evenly from 0 to 89), does not ask for room for the text block the
compositor adds, and does not mention a face cut by the edge (ruling F) although `comp_subject` then crops to 60
percent of the frame.

**F13. T3, the AI background carries none of the AI still limits.** Ruling B. The prompt is the raw title plus "no
text, no logos". It does not forbid a recognisable real person, a map or a document, and it skips the safety rewrite
the film's AI stills go through (`vidbush/visuals/ai_images.py:319`). Stored outputs:
`output\alaska_v3_open\work\thumbs\ai_background.png` is a landscape with a glowing, wrongly drawn outline map of the
state laid over it (a generated map); `output\dunkirk_v2\work\thumbs\ai_background.png` is a close view of invented
soldiers' faces at a real event. A title that names a person would ask the image model for that person.

**F14. S1 and S2, small faults, by reading only.** No reply is stored (the 815 cheap_classifier replies in the cache
all have the shape `{best, frames}` from another task, and no learned profile in `config/style_profiles` has
`mix: classified`). The reply asks for `score` and a five word `reason` that no code reads. The labels ask the model to
tell an AI still from a photograph on two keyframes. The result is then written as `full_screen_cards` with
`animated_overlays: 0` (`style_learner.py:170`), so a learned profile teaches the planner that full screen graphics
are the reference style, against ruling D; that part is code, not wording.

**F15. T2, the 24 character limit is not in the prompt.** By reading only. `_short` silently drops a text over 24
characters and a heuristic takes its place. The two stored replies fit
(`reply_cache\writer\f8\f8f1cbfb...f918a8a570bc1a505495b5cfc878aa7b391.json` "AS WIDE AS I-10", "MAPS SHRANK ALASKA",
"COAST TO COAST WIDE").

No repair retries were found for this group: 3 of 1081 describer files hold a second occurrence, each a full valid
reply for the same asset (a repeat inside one process, not a repair), and no stored reply is truncated or non JSON.
Two writer replies are stored under occurrence "1" only (`...e1e120ca346cd78cb0d1d4b45cf0df5346b.json`,
`...f918a8a570bc1a505495b5cfc878aa7b391.json`), which means the same request went out twice in one run; both are valid.

#### Rulings not reaching this group's models

| ruling | should reach | state now |
|---|---|---|
| A, no narration typed over footage; text on screen is limited | D2: mark text that was laid over the picture by an earlier editor (title, caption bar, name strap, credit), since showing it breaks the rule as surely as typing our own | missing (F2, F9) |
| B, fill order and AI still limits | D2: the record decides whether a real asset can serve as a fitting or loose picture, so it must say page, map or drawing reliably (F3) and give whole usable ranges (F1). T3: no named real person, no generated map or document | missing in both |
| C, fit by period, season, setting | D2: period in a form code and picker can compare, season, day or night, indoor or outdoor | period is prose (F4), the rest is absent (F5) |
| D, panels are the default for a map, chart, table or document | D2 and D3: say which of these the asset is, and whether it reads whole at small size | missing (F3). S2 has no wording on it and the learner writes overlays as 0 (F14) |
| E, a graphic whole for 3 seconds or not at all | D2: for a map or chart, whether the whole graphic is in frame or only part of it | missing, by reading only |
| F, no face cut by a crop | D2: how large the faces are and whether one touches a frame edge. T1: a whole face, and space beside it | missing (F8, F12) |
| G, no asset repeated | none: the describer sees one asset; code handles repeats | not needed here |
| H, the first 60 seconds are the strongest | none for the describer. T1 could prefer a frame from the opening, but the thumbnail is outside the film | not needed here |

#### Old and new, side by side

All new texts are chosen at call time by `vidbush/prompt_set.py` (`VIDBUSH_PROMPT_SET=fable1`). With the setting
empty every text is the original, checked by sha256 against `origin/v2/fix` in
`tests/test_prompts_fable_describer.py`. The blocks below are printed from the constants by
`scratch\fable_prompts_describer\build_section.py`, wrapped for reading; the sent text has no line breaks.

**D1 `describe.SYSTEM`**: unchanged and shared by both sets (sound).

**D2 `describe.RULES` to `describe.RULES_FABLE1`, with the new `describe.USED_FOR_FABLE1`** (`vidbush/judge/describe.py`)

Old (`RULES`):

```
- What your output is used for: the editor reads your record instead of watching the asset, and code refuses an
asset whose record lists a watermark, a stock preview mark, burned-in subtitles or a channel logo. A missed mark
ships a faulty picture; an invented one loses a good picture. Report only what you see.
- shows: one plain sentence of what the asset shows, the main subject first.
- people: how many people are visible (0 when none), what they are doing, and whether anyone faces or speaks to the
camera.
- place: the place as far as the frames show it (landscape, buildings, signs). Name a specific place only when
visible text or an unmistakable landmark shows it; otherwise describe it (example, invented: 'a harbour town with
wooden houses under snowy hills').
- period: the period as far as the frames show it (clothing, vehicles, film stock), and look: one of
black_and_white, colour_film, modern_digital, illustration, document, unknown.
- text_in_frame: every readable text in the frames, transcribed exactly (headlines, signs, captions, page text).
Empty when there is none. Do not transcribe a watermark here; list it under quality.
- quality: the problems you see, from this list only: burned_in_subtitles, watermark, stock_preview_mark,
channel_logo, low_resolution, presenter_to_camera, screen_recording. burned_in_subtitles is dialogue or narration
text burned into the picture; a sign or a newspaper page is not. stock_preview_mark is a stock agency's preview mark
or tiled watermark. screen_recording is a computer or phone screen, a browser or an app window. presenter_to_camera
is someone talking to the camera.
- usable, for a video only: the time ranges worth using, from the frame times given, each with one line of what
plays there. Leave out ranges with a quality problem, a black frame or a title card. Empty for a still.
- No em dash characters anywhere.
```

New (`USED_FOR_FABLE1`, sent as the first key `used_for`, then `RULES_FABLE1`):

```
used_for: The editor never watches the asset. They read your record beside the records of many other assets and choose between
them, so write what would let someone with no eyes on it tell this asset from the others. Code reads four fields
directly: quality (an asset with a mark, logo, subtitles or overlaid text is refused), look (pages and drawings are
kept out of slots that need a plain photograph), period (compared with the years the narration speaks of) and usable
(where a clip may be cut). A missed fault ships a faulty picture; an invented one loses a good picture. Report only
what you see.

- Length: the parser cuts longer text in mid sentence, so keep to the word limits given and put the most identifying
fact first. Say what is there. When something is absent leave the field empty instead of saying so (not 'no people
are visible', not 'no sign names the place').
- kind: what fills the frame (for a video, in most of its frames), one of real_scene, map, chart, table, document,
artwork, screen. real_scene is a photograph or film of the real world. document is a page, letter, newspaper, card
or form. artwork is a painting, drawing, cartoon or computer render. screen is a computer or phone screen, a browser
or an app window (list screen_recording under quality as well). A map or page photographed on a wall or desk is
still a map or a document; a street with a poster in it is a real_scene.
- shows: one plain sentence, at most 40 words, the main subject first. For anything but a real_scene start with what
it is ('A map of ...', 'A bar chart of ...') and say 'part of' when the frame cuts it off, because a graphic is only
ever shown whole.
- people: count is how many people are visible (0 when none, an estimate for a crowd). doing is what they are doing,
at most 20 words, empty when count is 0. facing_camera is true only when someone looks into the lens. face is the
size of the largest face: none (no face, or too small to recognise), small, or large (the head takes a fifth of the
frame height or more). head_at_edge is true when any head touches or is cut by the edge of the frame. The last two
warn the editor off a zoom or crop that would cut a face.
- place: at most 30 words. Start with 'indoors' or 'outdoors' when the frames show which. Then the name of the
place, only when visible text or an unmistakable landmark gives it, with the words that give it; then what the place
looks like (landscape, buildings, weather). Example (invented): 'outdoors: Halden station, named on the platform
sign; a small brick station on a single track in flat farmland'. Example (invented): 'indoors: a mill floor with
rows of looms under skylights'.
- period: the time the picture shows, at most 20 words. Start with exactly one of: a decade or span of decades in
digits, as narrow as the visible evidence supports and no narrower ('1930s', '1900s to 1920s'; never a century in
words, which code cannot read); 'present day'; or 'undated' when neither the subject nor the picture itself gives a
clue. Code compares only the years you write, so for a span wider than three decades write every decade in it. Then
the season and day or night when the frames show them (snow cover, bare or leafed trees, summer dress),
because a picture fits a line by its situation. Then the clue you dated it by. Example (invented): '1920s to 1930s,
summer, daylight: open-top cars, cloche hats'. Example (invented): 'present day, winter, night: LED street lights,
recent cars'.
- look: one of black_and_white, colour_film, modern_digital, illustration, document, unknown. black_and_white,
colour_film (older colour stock) and modern_digital are for a real_scene. Write document for a map, chart, table or
document however it was photographed, and illustration for artwork. unknown only when you cannot tell.
- text_in_frame: the readable text, at most 60 words, most identifying first: headline, caption, names, dates, sign
wording; for a page its heading and first lines. The editor is shown only the start, and a local text reader stores
the full page of a still separately. Copy the wording as written, with a hyphen in place of any long dash. After
text that sits on a border, mount or strip outside the picture itself, add where it sits in brackets, so the editor
knows the frame carries it. Empty when there is none. Do not copy a watermark here; list it under quality.
- quality: the problems you see, from this list only: burned_in_subtitles, watermark, stock_preview_mark,
channel_logo, low_resolution, presenter_to_camera, screen_recording, overlaid_text. burned_in_subtitles is dialogue
or narration text burned into the picture. overlaid_text is any other text that an editor or broadcaster laid over
the picture itself: a title, a programme or episode name, a caption bar, a name strap, a credit. Text that belongs
to the scene or to the object (a sign, a banner, a page, writing on an old print, an archive's strip outside the
picture) is neither; when unsure leave the label out and copy the text into text_in_frame. For a video list
overlaid_text only when every frame carries it; when only some do, keep those times out of usable instead.
stock_preview_mark is a stock agency's preview mark or tiled watermark. screen_recording is a computer or phone
screen, a browser or an app window. presenter_to_camera is someone talking to the camera. low_resolution means
visibly soft, blocky or pixelated at the size you see it; small type you cannot read is not a reason, because you
see a reduced copy and code knows the true size.
- usable, for a video only: the time ranges an editor may cut from, in seconds of the clip, each with a note of at
most 15 words on what plays there. The frames are samples, not limits: when no frame shows a fault, give one range
from the clip start to the clip end, as the output shows. When a frame shows a fault (overlaid text, a title card, a
black frame, a quality problem) start or end the range halfway to the nearest clean frame. When every frame shows
it, give no range. Empty list for a still.
- No em dash characters anywhere.
```

What changed and why: the purpose moved out of the rule list into its own first key and now names the four fields
code reads, so the model knows which answers are machine read. Each field has a word limit that matches the cut in
`_clean` and "leave empty, never state absence" (F6). `period` opens with digits, "present day" or "undated", then
season and day or night (F4, F5, ruling C). `place` opens with indoors or outdoors and puts the naming evidence first.
`look` is `document` for any map, chart, table or page, with the new optional `kind` (F3, rulings B and D). The new
label `overlaid_text` covers a title, caption bar or name strap (F2, ruling A). `low_resolution` is redefined as what
the model can see (F7). `people` gains `face` and `head_at_edge` (F8, ruling F). `usable` runs clip start to clip end
unless a frame shows a fault (F1). `text_in_frame` is capped at 60 words, most identifying first (F9). Place and
period each carry two labelled invented examples from different subjects (F10).

**D3 `describe.OUTPUT` to `describe.OUTPUT_FABLE1`**

Old:

```
{"shows": "", "people": {"count": 0, "doing": "", "facing_camera": false}, "place": "", "period": "", "look":
"unknown", "text_in_frame": "", "quality": [], "usable": [{"from": 0.0, "to": 0.0, "note": ""}]}
```

New (for a video `_prompt_fable1` fills `usable` with the clip bounds; a still gets the empty list):

```
{"kind": "", "shows": "", "people": {"count": 0, "doing": "", "facing_camera": false, "face": "none",
"head_at_edge": false}, "place": "", "period": "", "look": "unknown", "text_in_frame": "", "quality": [], "usable":
[{"from": 0.2, "to": 6.2, "note": ""}]}
```

What changed and why: `kind`, `people.face` and `people.head_at_edge` are optional additions; `_clean` accepts a reply
with or without them and a reply with none cleans to the same record as before. The old skeleton showed
`{"from": 0.0, "to": 0.0}` to stills too; the new one shows the real clip range as the default answer, so the format
steers toward the whole clip instead of the frame span.

**D4 `describe._prompt` to `describe._prompt_fable1`** (asset line; example clip 0.2 to 6.2 s)

Old:

```
A video clip from 0.2 s to 6.2 s. The 3 images are frames at these times, in order: 1.2 s, 3.2 s, 5.2 s.
A still image (photograph, document page, painting or graphic). The one image is the asset.
```

New:

```
A video clip that plays from 0.2 s to 6.2 s. The 3 images are sample frames taken at 1.2 s, 3.2 s, 5.2 s, in order.
The clip plays on before, between and after them.
A still image (photograph, document page, map, chart, painting or graphic), reduced in size.
```

What changed and why: the frames are called samples and the clip is said to play on before, between and after them
(F1). The still line says the image is reduced in size, which is the reason `low_resolution` cannot be judged from type
size (F7), and names map and chart among the things a still can be.

Code that goes with D2 to D4, all inside `describe.py` and inactive with the setting empty:
- `QUALITY_FABLE1 = QUALITY + ("overlaid_text",)`; `_clean` filters by the active set's list. `BLOCKING` gained
  `overlaid_text`; no default record can carry it, because the default `_clean` drops it.
- `_clean` under fable1 keeps `kind`, `people.face`, `people.head_at_edge` when valid, and sets `look` from `kind`
  (`KIND_LOOK`: map, chart, table, document to `document`; artwork to `illustration`), so the existing stand-in
  checks (`plan.edit.STAND_IN_REFUSED_LOOKS`) work unchanged even when the model names a photograph look.
- `describe_one` stores fable1 records in `<describe cache>\fable1\<key>.json` (F11). The default path is unchanged,
  frames are shared.

**T1 `thumbnails.JUDGE_PROMPT` to `JUDGE_PROMPT_FABLE1`** (`vidbush/render/thumbnails.py`; `JUDGE_SYSTEM` unchanged)

Old:

```
Score this frame as a YouTube thumbnail background for a video about: {intent}. Rubric: one clear subject, strong
contrast and colour, readable at small size, no burned-in text, no logos or watermarks. Return the JSON object.
```

New:

```
You are choosing the background picture for the YouTube thumbnail of a documentary titled: {title}. Code crops this
frame to 16:9, may zoom to its most detailed area, and sets two to four large words over one side or along the
bottom. Score how well the frame serves that, 0 to 100. 80 to 100: one clear subject from this film's world, strong
contrast and colour, and a calm area on one side or along the bottom for the words. 50 to 79: a clear subject with
one weakness (flat colour, busy all over, or the subject small). 20 to 49: no clear subject, or unreadable at small
size. 0 to 19: text, a logo or a watermark already in the picture, a face cut by the frame edge, or a picture from
another subject altogether. A whole face well inside the frame is a strength. The picture need not illustrate the
title literally: any strong picture from the film's world is right. Return the JSON object.
```

What changed and why: the frame is scored for the film (`{title}`, the first packaged title, else the project title)
instead of for its own shot's intent (F12). Four score bands give the judge anchors. Text already in the picture and a
face cut by the edge are in the lowest band (rulings A and F); a calm side for the words is in the top band, because
the compositor sets words there. Reply stays `{"score", "reason"}`. `best_frames` takes an optional `title`;
`make_thumbnails` passes `titles[0]`. The call branches on `prompt_set.active()`, so with the setting empty neither
the title nor `ctx.project` is read.

**T2 `thumbnails.SYSTEM` to `SYSTEM_FABLE1`**

Old:

```
You write YouTube thumbnail text. Two to four punchy words each, uppercase, accurate, no clickbait, no emojis, no em
dashes. Reply with strict JSON only.
```

New:

```
You write YouTube thumbnail text. Two to four punchy words each and at most 24 characters with spaces, because the
text is set in huge capitals over the picture and a longer one is dropped as unreadable on a phone. Uppercase,
accurate, no clickbait, no emojis, no em dashes. Reply with strict JSON only.
```

What changed and why: one added clause, the 24 character limit `_short` enforces, with its reason (F15). Reply shape
unchanged.

**T3 `thumbnails._ai_background` prompt, new builder `_ai_background_prompt`** (branches on `prompt_set.active()`)

Old (example title: The Canal That Cost a Fortune):

```
Cinematic, dramatic documentary still illustrating: The Canal That Cost a Fortune. Strong subject, bold lighting,
rich colour, high contrast, no text, no logos.
```

New:

```
Cinematic, dramatic documentary still for a film titled: The Canal That Cost a Fortune. One strong subject from the
film's world: a place, an object, weather, or anonymous figures seen from behind or far off. If the title names a
person, show their setting, not them. Bold lighting, rich colour, high contrast. Keep the lower third calm and dark,
because words are laid over it. Do not show a recognisable real person, a close-up face, a map, a chart, a document
or page, or any lettering, text or logo.
```

What changed and why: carries the AI still limits of ruling B (no recognisable real person, no close face, no map,
chart, document or lettering) and keeps the lower third calm for `comp_centered` (F13). "If the title names a person,
show their setting, not them" is a decision the image model can make from the title alone. The safety rewrite in
`vidbush/visuals/ai_images.py` is still bypassed; routing T3 through it is a code change outside this group.

**S1 and S2 `style_learner.CLASSIFY_SYSTEM`, `CLASSIFY_PROMPT` to `_FABLE1`** (`vidbush/learn/style_learner.py`)

Old:

```
You classify one shot of a faceless YouTube documentary from two keyframes. Reply with strict JSON only, no prose:
{"type": "<label>", "score": <0-100 confidence>, "reason": "<five words>"}.

Labels: footage (live action video), footage_overlay (video with a graphic or text overlay that is not a caption),
image (a still photo or painting, often with slow zoom), image_overlay (a still with a graphic overlay), ai_image
(an AI generated still), ai_video (AI generated motion), motion_graphic (full frame map, chart, number or title
card), talking_head (a person speaking to camera), unknown. Ignore burned captions and black letterbox bars. Pick
one label.
```

New:

```
You label one shot of a reference documentary video from two of its frames, taken at one third and two thirds of the
shot. The labels are counted to learn how much of the video is footage, stills, graphics over a picture and
full-frame graphics, so label what the viewer sees, not what the shot is about. Reply with strict JSON only, no
prose: {"type": "<label>"}.

Labels: footage (live action video: things in the scene move between the two frames), image (a still photo, painting
or page: the same picture in both frames apart from a slow zoom or pan), footage_overlay (video with a graphic over
part of it: a map, chart, table or document panel, a label or a number), image_overlay (a still with such a graphic
over part of it), motion_graphic (a map, chart, number, table or title card that fills the whole frame with no
picture behind it), ai_image or ai_video (only when the picture has plain signs of generation, such as warped
lettering or melted hands; when unsure use image or footage), talking_head (a person speaking to camera), unknown
(you cannot tell). A burned-in caption of the narration and black letterbox bars are not an overlay: ignore them.
Pick one label.
```

What changed and why: the reply asks for `type` only, since `score` and `reason` were never read (F14). The system
text says what the labels are counted for. Each label has the visible test that separates it from its neighbour
(movement between the two frames, a graphic over part of the frame against one that fills it), and the AI labels are
limited to plain signs of generation with a fallback, because two frames rarely show it. The parser reads `type` or
`label` as before, so a reply that still carries `score` is accepted.

#### Offline checks

No model was called. Each case is a stored input, the stored reply under the old wording, and what the new wording
asks of the same model on the same frames. Records are in `E:\coding projects\Vidbush\describe_cache\`, frames in
`describe_cache\frames\<key>_<i>.jpg`. `scratch\fable_prompts_describer\offline.py` fed 11 stored `visual` objects
(the 7 below and `94444288d1eb7e013fae470a`, `c3dffaff2c1d4e1c21fe4ec2`, `1e672174a207e6a4e0d6d46b_0.2-6.2`,
`adf52a3db164c6389d75210c_0.2-12.0`) through the new `_clean` under both sets: all 11 clean to themselves. The whole
folder was not scanned (listing it on E: timed out).

**D2 to D4, five inputs and two extras**

1. `00d862faad629ac87335bd1b_35.1-43.7` (video, frames at 36.5, 39.4, 42.3). Old reply: usable 36.5 to 42.3, place
   cut at "No sign or landmar", doing "No people are visible.", period "Nothing in the frames dates it. ...".
   New wording: the output skeleton already holds `{"from": 35.1, "to": 43.7}` and the rule says to give that range
   when no frame shows a fault; no frame does, so the expected range is the whole 8.6 s (was 5.8 s). `doing` empty,
   place about "outdoors: open sea with broken ice and melt ponds, seen from a ship's deck", period "present day,
   daylight: digital video". Nothing is cut because each field is under its limit. Prevented by wording: F1, F6.
2. `29026cc575f56d8de40014ef_1.4-8.9` (video, title overlay in all three frames). Old reply: quality `[]`, usable
   `[]`, the overlay only described in `shows`; code then fell back to the clip start and the clip stayed pickable.
   New wording: a programme or episode title laid over the picture is the definition of `overlaid_text`, and every
   frame carries it, so the label is listed and `BLOCKING` refuses the record. Prevented: F2. Edge left to an A/B:
   whether the model keeps to "only when every frame carries it" on clips where the title fades after the first frame.
3. `1ff06f3b7ec15531aa5f2680` (still, wall map). Old reply: look `modern_digital`, period "Modern printed map
   photographed in a digital image; no clothing or vehicles visible to date it.". New wording: the `kind` rule names
   this exact case ("a map or page photographed on a wall or desk is still a map"), the `look` rule says document for
   a map however photographed, and if the model still answers `modern_digital` with kind `map`, `_clean` files it as
   `document` (tested). `shows` starts "A map of ...". Period "present day" or "undated". Prevented in wording and
   in code: F3.
4. `2201592eb106822f67c8e141` (still, studio portrait with handwriting on the print and an archive strip). Old
   reply: period "Early 20th century, judging by ..." (unreadable by `period_agrees`), place ends with the caption
   bar, quality `[]`. New wording: period must open with digits, so "1900s to 1920s: fur parka, black and white
   studio print"; `period_agrees("1925", ...)` is then true (the test checks the two examples in the rule). The
   handwriting and the archive strip are named as not `overlaid_text` ("writing on an old print, an archive's strip
   outside the picture"), and text_in_frame marks the strip with where it sits, so the picker is told the frame
   carries it. `face` small, `head_at_edge` false. Prevented: F4. Needs an A/B: whether the picker still wants such
   a still refused (the stored picker reply c109 refused "Balto of Nome" captions); the new record gives it the
   wording and the position, and leaves the choice to it.
5. `c6b68e3723969e217a79dad2` (still, 7567 x 5786 archive card). Old reply: `low_resolution`, because the small
   type cannot be read at 640 px. New wording: "small type you cannot read is not a reason, because you see a reduced
   copy"; the card is sharp at the size sent, so no label. kind `document`, shows "A microfilm target card ...".
   Prevented: F7. Not fixed by wording: the 95 small stills that were not flagged; the model cannot see the true
   size, and `source_facts.size` already holds it, so that check belongs in code (unowned, `plan/edit.py`).
6. Extra, `04d721d0e44e253a9542e4be_4.3-9.4` (video, about 60 soldiers on a dune). Old: period "Mid-20th century
   military setting ...", usable 5.2 to 8.6, doing cut. New: period "1930s to 1940s, daylight: steel helmets,
   greatcoats", usable 4.3 to 9.4, doing within 20 words, `face` none, `head_at_edge` as seen.
7. Extra, `4c720f28f69538efa5864c53` (still, parade float). Old: place cut at the cap with nothing on season; the
   picker wrote "the place and season are not stated in its record". New: place opens "outdoors:", period "1950s,
   summer, daylight: leafed tree, shirtsleeves, 1950s cars" when the frame shows it. The place name is still not
   in the frame, and the rule still forbids guessing it; that part of the picker's complaint is correct behaviour.

Risk seen by reading: the fable1 user message is about 2.8 times the old one. Gemini Flash follows long field lists
well in the stored replies (0 malformed in 1081), but adherence to seven word limits at once needs the A/B.

**T1, five stored frames** (`output\dunkirk_v2\work\thumbs\shot_002, 014, 019, 021, 029.png`; contact sheet
`scratch\fable_prompts_describer\t1_five.jpg`; packaged title from the stored writer reply, project title is the
script's first words "In the summer of nineteen forty, a third of a")

1. shot_002, a beach crowd with "330,000 MEN" set over it. Old: scored against "Vast lines of soldiers stretched
   across the sand ...", a match, so a high score for a frame with large text in it. New: 0 to 19, text already in
   the picture.
2. shot_014, a street with "24 May 1940" over it. Old: intent is "The date 24 May 1940 as a title over footage",
   which rewards the text. New: 0 to 19.
3. shot_019, a full-frame map with labels. Old: intent "German armored column halted on a road", so a low score
   for the wrong reason (the stored replies of this kind say "rather than"). New: 0 to 19 for lettering, the right
   reason.
4. shot_021, a dark panel layout with labels. Old: low against its intent. New: 0 to 19.
5. shot_029, a name card with a small satellite map. Old: intent names a person the frame does not show. New: 0 to
   19.
All five stored frames are our own graphics, so the new rubric ranks them last and a clean footage frame first;
the old prompt could rank 1 and 2 first. That every grabbed frame of this project carries text is a code matter:
`_frame_for` grabs rendered shots (unowned behaviour inside an owned file, left alone because it changes the default).
What cannot be judged offline: whether the bands spread the scores of clean frames. Needs an A/B.

**T2, the two stored title sets** (`reply_cache\writer\*`, titles for `dunkirk_v2` and `alaska_v3_open`). Both
stored replies already fit 24 characters ("AS WIDE AS I-10", "MAPS SHRANK ALASKA", "COAST TO COAST WIDE"), so the
old wording did not fail on stored input. The new clause only removes the silent drop in `_short` for a longer title
set. Low gain, no A/B needed beyond the packaging run below.

**T3, two stored titles.** Old outputs: `output\alaska_v3_open\work\thumbs\ai_background.png` (a wrongly drawn
outline map over a landscape) and `output\dunkirk_v2\work\thumbs\ai_background.png` (invented soldiers' faces in
close-up). New wording forbids both in so many words (a map; a close-up face; figures only from behind or far off)
and asks for one subject from the film's world. A title that names a person now gets that person's setting. Whether
the image model obeys a negative list is the known weak point of image prompts: needs an A/B (two images).

**S1 and S2.** No stored input or reply exists for this task. By reading: the old labels gave no test for footage
against image on two frames, or for an overlay against a full-frame graphic, which is the count ruling D depends on.
The new labels give one each. Needs an A/B only if `learn-style` is run again.

#### A/B checks

Run from another lane; these spend money. Python as in the lane notes
(Git Bash: `cd "/e/coding projects/Vidbush/worktrees/fable-prompts"` first; `python` below stands for
`/c/projects/vidbush_tmp/.venv/Scripts/python.exe`, the project venv, since a bare `python` may lack the
dependencies).

| prompt | command | what to compare | expected gain |
|---|---|---|---|
| D2 to D4 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume alaska_v3 --force judge --cost-cap 3` (the describe calls are logged under stage `judge`; new records land in `describe_cache\fable1\`, old ones stay) | For the same keys in `describe_cache\` and `describe_cache\fable1\`: share of clip covered by `usable` (now 0.67 median, want over 0.9); count of fields cut at the cap (now 425 places of 1081, want near 0); share of periods `live.period_agrees` can read (now 741 of 1082, want over 95 percent); maps with look `document` (now 25 of 114, want all); records with `overlaid_text` against the 85 that mention a title or caption in words; false `overlaid_text` on signs and pages (read 20 by eye); mean reply length. Check both seats: Gemini Flash and the Sonnet fallback | high |
| D2, picker effect | same run, then read `work\pick_sheets\` and the picker reasons | fewer reasons of the kind "season is not stated", "usable range too short", "a burned-in caption rules them out" | medium |
| T1, T2, T3 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume dunkirk_v2 --force packaging --cost-cap 1` (and `alaska_v3_open`) | T1: scores of text-bearing frames against clean frames in the log, and which frames `best_frames` returns; T2: all three texts within 24 characters; T3: `work\thumbs\ai_background.png` has no face in close-up, no map, no lettering, and a calm lower third | T1 medium, T2 low, T3 medium |
| S1, S2 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush learn-style <reference url> <profile name>` | label counts against a hand count of 30 shots of the reference | low |

#### Independent check (second helper)

- Default unchanged, proven by code: `scratch\fable_prompts_describer\verify_default.py` loads the group's five
  modules from a `git archive origin/v2/fix` copy and from the worktree with the setting empty, and compares 65
  module constants, the describer prompt for 5 assets, `_clean` on the 1108 stored `visual` objects (3 assets each)
  and on malformed replies, the request and record file of `describe_one`, the thumbnail judge, text and AI
  background requests, and the classifier request. The only difference is the constant `BLOCKING` (it gained
  `overlaid_text`); no stored record and no default `_clean` output carries that label, so no call differs.
- Fixed: the thumbnail judge call read `ctx.project.title` with the setting empty (the original never did there);
  it now branches. The `kind` rule did not define `screen` and did not say what to do for a video; both added.
  The `period` rule allowed "1900s to 1940s", of which `live.period_agrees` reads only the two end years, so a
  clause in 1920 would not agree; the rule now asks for every decade of a span wider than three. The
  `learn-style` A/B command lacked its second argument.
- Not fixed, outside this group: `live._NOW` holds "modern" and "recent", so a dated record whose clue says "modern"
  agrees with a present day clause (true of the old wording too).

#### Left alone, and why

- D1 `describe.SYSTEM`: states the reader, the purpose and "never guess a name"; no stored reply invents a place
  name. Shared by both sets.
- T1 `JUDGE_SYSTEM`: only fixes the reply shape, which the parser reads.
- P0 `package.system_prompt`, P1 `package.SYSTEM` with titles, P2 description: all stored writer replies are valid,
  titles under 70 characters, 14 to 15 tags, descriptions in 3 paragraphs. No fault found, no change.
- `vidbush/judge/prefilter.py`: local OCR and OpenCV, no model text.
- `style_learner.py:170` writing `animated_overlays: 0`: against ruling D, but it is code and changes what a learned
  profile contains by default, so it is reported here and not changed.
- Decisions moved out of the prompt instead of asked for: true pixel size (`low_resolution` from `source_facts.size`
  belongs in code), and whether an asset repeats (ruling G, code).
- Unowned, needed for the full gain: `vidbush/plan/edit.py` `prompt_record` does not pass `kind` (the picker still
  sees `look: document` and a `shows` that starts with "A map of"); `edit.py` `time_problem` treats an empty `usable`
  as usable from the clip start, so "when every frame shows it, give no range" only blocks when a blocking label is
  also listed; `edit.py` `shortlist` still ranks by shared words (ruling C).

#### Token count

Characters divided by 4. Input only; the image tokens are the same in both sets.

| prompt | old | new |
|---|---|---|
| D1 describe system (shared) | 67 | 67 |
| D2 to D4 describe user, video | 561 | 1639 |
| D2 to D4 describe user, still | 558 | 1611 |
| T1 thumbnail judge | 56 | 224 |
| T2 thumbnail text system | 38 | 76 |
| T3 AI background | 40 | 126 |
| S1 classify system | 48 | 91 |
| S2 classify prompt | 116 | 203 |
| group total (one of each call, describe as video) | 926 | 2426 |

The describer user message grows by about 1000 tokens per asset, once per asset for all runs (records are cached).
The reply should shrink: the stored Sonnet replies average 895 characters (about 224 tokens) and the new limits
allow about 185 words in total, with empty fields where the old replies wrote a sentence about absence. Reply length
is measured by the first A/B above, not here.


---

### Director and planner (both pipelines)

The review came first; the rewritten texts then went in beside the old ones under the prompt set `fable1`
(section "Old and new, side by side"), and an independent check followed (last section). The `file:line`
values in the inventory are those of `origin/v2/fix`. Files read: `vidbush/plan/prompts.py`, `vidbush/plan/direct.py`,
`vidbush/plan/live.py`, `vidbush/plan/edit.py`, `vidbush/shots/seat.py` (worktree `fable-prompts`, branch
`fable/prompts`). Evidence paths are under `E:\coding projects\Vidbush\` unless a drive is given. `cache` means
`vidbush_tmp\data\reply_cache\director\`. Token sizes are characters divided by 4.

How the evidence was paired. The V2 director request was rebuilt offline from `output\<project>\work\script.json`,
`clauses.json` and `direct.json` with the worktree code, and its reply cache key computed
(`scratch\fable_prompts_director\pair.py`). All 18 scenes of `alaska_v3` and `dunkirk_v3` match a stored reply, so the
current prompt text is the text that produced those two plans. The classic director request needs research and
profile inputs that are not stored, so its 11 stored replies were matched to `alaska_run3` by beat ids and anchor
words.

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| D1 | `vidbush/plan/prompts.py:11` `DIRECTOR_SYSTEM` | system prompt | director (Sonnet 5.5; closerouter, openlux, anthropic_direct) | plan what the viewer sees, clause by clause, one scene per call | one JSON object | V2 | 90 |
| D2 | `vidbush/plan/prompts.py:18` `DIRECTOR_RULES` | rule list (20 rules) inside the user JSON | director | fill order, setting, subject, treatment, holds, layouts, presentation, documents, real_thing, queries, elements, grammar, first 60 s | n/a (shapes D3) | V2 | 1,900 |
| D3 | `vidbush/plan/prompts.py:103` `OUTPUT_SHAPE` | reply schema | director | `scene_purpose` plus one object per clause with 14 fields | read by `direct.validate` | V2 | 240 |
| D4 | `vidbush/plan/prompts.py:133` `ELEMENT_ROLES` | field description: roles per layout kind and text formats | director | element roles and the text format each renderer reads | layout elements | V2 | 290 |
| D5 | `vidbush/plan/prompts.py:147` `director_user` | user template (one JSON blob) | director | title, full script, this scene, clauses with start and seconds, source classes, treatment and presentation notes, earlier scenes, hero count, timeline ids, D2, D3 | the plan for every clause of the scene | V2 | 5,500 (first scene) to 12,000 (last scene) |
| D6 | `vidbush/plan/prompts.py:168` `director_retry` | retry message | director | D5 again, the previous reply (cut at 24,000 chars), the problem list, "every clause again" | the whole plan again | V2 | D5 plus 1,700 to 4,900 in; 1,700 to 4,900 out |
| D7 | `vidbush/plan/direct.py:64` `validate` (error strings, lines 68 to 195) | repair feedback, about 24 message forms | director | one plain sentence per problem, fed into D6 | corrected clauses | V2 | 30 each |
| D8 | `vidbush/plan/direct.py:280` `earlier_summary` | payload builder for D5 `earlier_scenes_showed` | director | every non hold clause of every earlier scene: id, treatment, subject cut at 90 chars | read for callbacks and variety (never stated) | V2 | 0 to 5,900 |
| E1 | `vidbush/plan/edit.py:107` `clause_row` | payload builder: one row per shot for the picker user message | picker (Sonnet 5.5, then Gemini Flash), fallback seat vision | carries the director's subject, setting, real_thing, medium, grammar, passages, element pictures | picks per clause | V2 | 60 to 120 per shot |
| E2 | `vidbush/plan/edit.py:225` `prompt_record` | payload builder: one record per asset | picker | describe record fields, clip range, frame times, source facts cut at 160 chars | asset numbers | V2 | 100 to 250 per asset, up to 40 assets |
| E3 | `vidbush/plan/edit.py:584` `_previous_note` | payload builder: last two picks of the previous scene | picker | words and picture, 160 chars each | continuity | V2 | 80 |
| E4 | `vidbush/plan/edit.py:597` image note in `pick_call` | f-string in the user message | picker | explains the numbered asset images | n/a | V2 | 50 |
| E5 | `vidbush/plan/edit.py:317` `check` (error strings, lines 326 to 475) | repair feedback, about 21 message forms, fed to `pick_prompts.pick_retry` | picker | one sentence per problem | corrected picks | V2 | 30 to 60 each |
| C1 | `vidbush/shots/seat.py:45` `SUMMARY_SYSTEM`, user body at `:292` | system prompt plus JSON user (title, format, scene texts) | director | one paragraph, at most 120 words, story arc, places, people, periods | `{"summary": "..."}` | classic | 70 system, 2,500 to 3,000 user, 150 out |
| C2 | `vidbush/shots/seat.py:111` `SYSTEM` | system prompt | director | concrete visual ideas per beat | strict JSON | classic | 50 |
| C3 | `vidbush/shots/seat.py:52` `DIRECTOR_RULES` | rule list (14 rules) | director | 1 footage, 1 still, at most 1 motion idea per beat; anchors; overlays; cards; maps; charts | n/a | classic | 1,400 |
| C4 | `vidbush/shots/seat.py:118` `MOTION_SCHEMA` | schema with one filled example per kind | director | exact payload keys per motion kind | `motion` and `overlay` specs | classic | 580 |
| C5 | `vidbush/shots/seat.py:354` `director_prompt` (output example at `:374`) | user template (one JSON blob) | director | up to 8 beats with start and end, summary, previous ideas, anchors so far, next beat, facts, C3, C4 | `{"ideas": [...]}`, 8 to 16 ideas, 5,800 to 10,700 chars | classic | 3,500 to 4,500 in (estimate, request not stored), 1,500 to 2,700 out |
| C6 | `vidbush/shots/seat.py:190` re-ask in `director_ideas` | retry with no message: the identical request is sent once more when no idea validates | director | same as C5 | same | classic | same as C5 |

`vidbush/plan/live.py` builds no text for a model or a search engine. It writes shot flags and log notes only.

#### Faults

Order: most damage first.

1. **D2 `real_thing` (rule 9). The name is written as a description, and the picker's identity check then cannot
   pass.** The rule says "name, kind (person, place, document, object, event), date and place, as precisely as the
   script allows". It does not say that the editor must find every word of the name in the asset's own record
   (`edit.identity_supported`, `plan/edit.py:158`), nor that a clause naming no specific thing gets `null`.
   Review question: asks for a field without saying who reads it; decision the model has no information for.
   Rulings B and C: a fitting real picture is refused and the clause falls to an AI still.
   - `output\alaska_v3\work\direct.json`: 80 of 162 non hold clauses carry a real_thing, 40 of the names have four
     or more words: "Eisenhower signing the Alaska statehood proclamation" (c007), "Nome, Alaska in winter" (c079),
     "2020 Census enumeration in rural Alaska" (c031). c001 names `{"name": "Alaska", "kind": "place"}` for a
     generic aerial. `dunkirk_v3`: 42 of 112, 23 long: "Dunkirk evacuation beach scenes" (c001), "German panzers
     halted before Dunkirk" (c010).
   - `output\alaska_v2b\work\plan_v2.json` `edit_attempts`: "c066: asset 10 is not shown to be Dalton Highway north
     of Coldfoot: the identity words do not name Dalton Highway north of Coldfoot." The same form for c007, c029,
     c054, c083, c101, c102. `output\dunkirk_v2\work\plan_v2.json`: c001, c003, c004, c018, c052, c055.
   - Result on screen: `output\alaska_v3_open\work\shotlist.json` has 19 of 21 shots flagged `nothing_fits` and 9
     AI stills; `dunkirk_v2` has 81 of 116 `nothing_fits` and 33 AI stills.
   - Kind matters too: 11 documents and 9 persons in `alaska_v3` close the AI step for those clauses. dunkirk_v3
     c005 marks a generic "British front page on the Dunkirk evacuation" as a document.

2. **D2, D4, D7 `name_card` portrait text. The format says the portrait is a picture, the validator demands text.**
   D4: "name_card: portrait is the picture element, name and role are text". `direct.validate` line 168 answers
   "text is empty." for every element. Review question: contradiction between two parts of one prompt; output
   format causes repair retries.
   - First attempt errors in `direct.json`: alaska_v3 c038, c096, c161; dunkirk_v3 c024, c033, c120. Five of the 14
     retried scenes include it, and in alaska_v3 s02 and dunkirk_v3 s02 and s07 it is the only problem, so the
     whole scene was generated twice for one empty string.
   - The repair is junk text that a renderer may draw: "Portrait of Leonhard Seppala" (alaska_v3 c096),
     "Winston Churchill portrait" (dunkirk_v3 c120).

3. **D2 rule 14 and D5. Reading time and the 3 second minimum are asked of a model that cannot see when a word is
   spoken.** D5 gives each clause `start` and `seconds` only. Rule 14 asks that an element "needs 0.3 s per word,
   at least 1 s, before the shot ends"; rule 7 asks "at least 3 s on screen from its first anchored word".
   Review question: decision the model has no information to make. Ruling E.
   - The largest error class: "appears N s before the cut, under the N s needed to read it; anchor it earlier or
     hold longer." 10 of 30 first attempt problems in alaska_v3 (c001, c050 twice, c067, c091, c122, c125 twice, c156,
     c164) and c001 again on the second attempt; 7 in dunkirk_v2 and 7 in alaska_v2a under the earlier wording.
   - Layouts planned on shots that leave under 3 s after the first anchored word, in the final plan of alaska_v3:
     c125 route_map (2.9 s), c139 number_over_footage (2.9 s), c142 document_focus (2.4 s), c163
     number_over_footage (2.5 s). `validate` has no 3 s check, so these pass and are dropped later:
     `output\alaska_v3\work\plan_v2.json` `layout_drops`: "shot_134: layout dropped, 2.8 s on screen".
   - A full layout whose first element is anchored late leaves bare ground and is dropped: `alaska_v3_open`
     `layout_drops`: "shot_015: layout dropped, words late and no picture" (c022, a full chart whose first bar is
     anchored on "Ten Thousand Lakes", the end of the clause). No rule says the first element of a full layout is
     anchored on the opening words of its clause.
   - Net effect in the opening: the director planned 8 layouts for the two scenes of `alaska_v3_open`, 2 reached
     the shot list (`work\shotlist.json`: route_map 1, chart 1).

4. **D2, D4, D7 route text. The required format breaks the 6 word limit and the narration check.** D4: "route_map
   route: '<from place> to <to place>', optionally ' by <mode>'" and "route_map place: 'Town, State or Country'".
   Rule 13: "at most 6 words" and "Never a stretch of the narration typed out". `validate` applies both to every
   element that is not a document mark. Review question: contradiction inside one prompt; repair retries.
   - alaska_v3 first attempts: "'Dutch Harbor, Alaska to Nome, Alaska by sea' is over 6 words" (c125), the same
     for c050, c066, c156, c164; "'Santa Monica to Jacksonville by road' types out the narration" (c001).
   - The repairs lose information the map needs: c066 becomes "Coldfoot, Alaska to Deadhorse, Alaska" (mode
     dropped), c050 becomes "Bethel to Red Devil by river" (state dropped, the form D4 warns "a map with a place
     it cannot find is not drawn").

5. **D2 rule 5 `subject`. On a panel or over-picture layout the subject describes the graphic as well as the
   picture.** The subject is the search intent, the picker's row (`edit.clause_row`) and the AI still brief
   (`plan/emit.py:146` `ai_brief`). No rule says it names only the picture beneath. Ruling B (an AI still never
   shows a generated document) and ruling C.
   - Paired reply `cache\3e\3e1df4e5692de8cad11c9a3aaac12b6943587fbe6bec043ab5a10976c84cf891.json` (alaska_v3
     s01): c001 "A slow aerial flight over endless Alaskan mountains, rivers and glaciers with no town or road in
     sight, with a small map panel showing the length of Interstate 10."; c007 "The president signing the
     proclamation that made Alaska the 49th state, with a 49-star flag, while a small bar chart compares Alaska's
     area to Texas's."
   - 7 such subjects in alaska_v3 (c001, c007, c017, c083, c101, c119, c125), 4 in dunkirk_v3 (c002 "A vast crowd
     of soldiers packed along the dunes, with a big number laid over them.").

6. **D2 number unit (rule 13). The unit rule is read as "somewhere in the layout".** The rule sits in the middle
   of a 150 word rule with one example ("'40 KM', not '40'"), and D4 has no format line for `number`.
   Review question: instruction unclear; repair retries.
   - dunkirk_v3 first attempts: "the number '2/3' needs its unit" (c059), '800' (c069), '40,000' (c087, c098),
     '338,000' (c101). Paired reply `cache\6c\6c3b8f240edf77c7a4acda42311d8b573d1e8d446761f8800e9106c96efc038d.json`:
     number "800" with label "small vessels". Three of the seven dunkirk_v3 scenes (s04, s05, s06) were retried for
     this alone or with one other problem.

7. **D2 charts and distances. The model writes figures the narration never gives, and it has no facts.** D5 carries
   no research facts (the classic prompt does). `vocab.TREATMENT_NOTES` says a chart is for "comparable numbers
   the narration gives" but no rule forbids a figure from memory. Review question: decision without information.
   - Paired reply `3e1df4e5...`: c007 bars "Alaska: 665,000 sq mi" and "Texas: 269,000 sq mi"; the narration says
     only "nearly two and a half times the size of Texas". c001 "2,460 MILES"; the narration gives no figure
     (`output\alaska_v3\work\script.json` has neither number). The classic director wrote "Alaska: 663,000 square
     miles / Texas: 268,000" for the same line (`cache\21\217e65e5...54f766e1.json`, b003): two runs, two figures.
   - A name card adds a surname the script does not hold: "Lizzie Chimiugak" (c038).

8. **C3 rule 3 (classic). It allows paraphrased narration as text on footage.** "A callout, text overlay or text
   card adds what the narrator does not say (...) or makes the point in different words, in 2 to 6 words."
   Ruling A allows a number with its unit, a name on a picture that shows it, a date, a short label, a marked
   passage. Its reason ("because the captions already show every spoken word") is a profile setting, not a fact.
   - Stored replies for `alaska_run3`: "largest became boldest" (`cache\21\217e65e5...`, b006), "Feet from the
     Arctic Ocean" on the narration "just feet from the Arctic Ocean" (`cache\b9\b9e5296e...`, b057), "Ridge taller
     than a house" (`cache\67\6762c1ad...`, b043), "Run for 24 years by one woman" (`cache\dc\dc6ae279...`, b025),
     "Nine boxes to true scale" and "Map scale shrunk to fit" (`cache\ea\ea4cdbe4...` b060, `cache\42\42fe3b76...`
     b047). At least 11 of the 41 callouts and text overlays in the 11 replies are a restated sentence.

9. **C3 rule 2 (classic). Names and dates are attached before the picture is known.** "A lower third names only
   what must_show holds." `must_show` is the wish, not the chosen picture. Ruling A (a name on a picture that
   really shows it). Review question: decision without information.
   - "Anchorage Hospital" on a must_show of "crate of serum vials" (`cache\97\9727f7b8...`, b030); "Central Park,
     1925" and "Los Angeles, 1927" (`cache\d3\d3bbec71...`, b038, b040); "Nome, January 1925" (`cache\97\...`, b029).
     `docs/FABLE_REVIEW.md` RC4 records the result on screen: "NOME, 1925" on modern Central Park (5:57).

10. **D5, D6, D8 token cost. The director is the largest model cost of a V2 run and most of it is repetition.**
    `docs/V2_NIGHT3_REPORT.md`: alaska_v3 director 2.40 USD of 5.16 USD.
    - `earlier_scenes_showed` grows to 23,582 chars (about 5,900 tokens) by alaska_v3 s11, half of that request.
      It lists every non hold clause of every earlier scene. No rule says what it is for.
    - `full_script` (10,542 chars) is sent with all 11 scenes, and again in every retry.
    - 14 of 18 scenes in alaska_v3 and dunkirk_v3 were retried, one of them twice. Each retry resends D5 plus the
      previous reply and asks for "every clause again": 15 extra requests, most for one to three small problems.
    - D3 makes the model write every field on every clause. A hold costs 545 chars on average (paired reply
      `3e1df4e5...`, c002 and c006 carry subject, setting, medium and anchor that nothing reads); every clause
      writes `"presentation": "", "presentation_reason": "", "layout": null, "grammar": [], "grammar_note": "",
      "callback_to": ""`. `validate` reads all of these with `.get`, so omitted fields already parse.

11. **D2 `setting` on a full layout.** Rule 3 defines setting as when and where the clause happens; `validate`
    line 110 demands period and place on every non hold clause, a full equals_card or chart included, where
    nothing uses it. Review question: repair retries; pays for unused fields.
    - alaska_v3 first attempts: "c067: setting needs period and place (and season, circumstance)." (equals_card),
      c091 (equals_card), c197 (full chart).

12. **D2 spoken order.** Stated twice (rules 12 and 14) and still broken, because D4 lists roles in a fixed order
    (place, route, distance) that the model copies. alaska_v3 first attempts: c050 three elements, c119, c196;
    dunkirk_v3 c038. Review question: example order leads the model.

13. **E5 picker feedback states something false and repeats without effect.** "no pick, fitting, hold or loose,
    and no AI still may fill it; name the loose real asset (...)" is sent for every open clause, including
    clauses an AI still then fills. Ruling B puts a loose real picture after the AI still.
    - `output\alaska_v3_open\work\plan_v2.json` `edit_attempts`: 28 of these across two scenes and both attempts,
      so the retry changed nothing; the shot list then shows `fallback:ai_still` 9 times.

14. **E5 null element pick.** A picker that answers "no asset for this element" with `"pick": null` gets a Python
    dict in the message: "element pick {'element': 0, 'pick': None, 'start': None} names no element of this
    layout or no asset." `output\alaska_v2b\work\plan_v2.json`: 11 times (c004); `dunkirk_v2`: 8 times (c067).
    Review question: repair retries caused by the reply format; message unclear to the model.

15. **E5 clip time arithmetic.** "start 4.7 s plus 9.2 s is outside the clip (2.9 to 13.8 s); give a start inside
    the clip or pick another asset." The message does not give the latest start that works. alaska_v2b 13 times
    (c050), dunkirk_v2 6 times (c015).

16. **C3, C4, C5 examples (classic).** By reading only for copying: no stored reply copies "Colon", "Panama" or
    "reached Colon". The faults stand by the task rules: every schema and output example is one subject (the
    Panama Canal) and none is labelled as an example; rule 7 carries a test film example with no label ("a team of
    dogs pulling a sled with a musher riding behind, not a musher beside a dog"). C4 shows `"center": [9.1,
    -79.7]` while rule 10 says "A map names places, never coordinates"; 13 of 16 stored maps carry a centre
    (8 of the 11 replies), and `verify_map` uses it to drop real places. It also uses it to choose between
    towns that share a name, which is why the fable1 schema keeps it (see C4 below and the independent check).

17. **C3 rule 1 (classic). Two ideas per beat whatever its length.** The stored replies have exactly 2 ideas for 67
    of 69 beats. Review question: decision without information (the model sees beat start and end but is told to
    ignore them). Same finding as `docs/FABLE_REVIEW.md` RC3.

18. **D3 against D2.** D3 says presentation is for "(route_map, chart, table, timeline only)"; rule 8 and
    `validate` require it for document_focus too. By reading only: no "needs presentation" error is stored.

19. **D2 examples.** By reading only: no reply copies an example ("doctor being handed a fish", "families
    sheltering", "bridge condemned", "40 KM", "Region A", "Riverton", "First crossing" all count 0 in six
    `direct.json` files). Each rule has one example where the lane standard asks for two from different subjects.

20. **C1 summary.** Sound in practice (stored summaries 98 to 113 words, no retry). By reading only: the prompt
    says 120 words, the clip is at 160 (`SUMMARY_MAX_WORDS`), and it does not say the summary is the only view of
    the whole script the director gets.

#### Rulings not reaching this group's models

| Ruling | V2 director (D1 to D8) | Classic director (C1 to C6) | Picker feedback (E5) |
|---|---|---|---|
| A. No narration typed over footage | Carried (rules 2 and 13, checked by `types_narration`). The route text format collides with it (fault 4). | Not carried: rule 3 allows "the point in different words"; lower thirds are tied to `must_show`, not to the picture (faults 8, 9). | n/a |
| B. Fill order, AI limits | Partly. Rule 2 gives the order as fitting real picture, held neighbour, AI still, loose real picture. Missing: the complete layout step, the 7 s hold, the setting fill, at most two AI stills in a row, 4 s each. The model is not told that `real_thing` and its kind decide whether a real picture can be accepted and whether AI is closed (fault 1). | Not carried at all. | Contradicted: the open clause message says no AI still may fill (fault 13). |
| C. Fit by situation | Carried (system prompt, rules 3 and 5). Weakened by subjects that describe the graphic (fault 5). | Partly: "era correct" queries and rule 7 on relationships. Nothing on season or setting. | n/a |
| D. Panels are the default | Carried since night 3 (rule 8). alaska_v3: route_map 7 panel and 2 full, chart 1 panel and 2 full. The "hero moment" exception is used for 2 of 3 charts. | Carried in substance (rule 4, "Prefer a map or chart as an overlay"), not stated as the default for tables and documents. | n/a |
| E. Whole for 3 s or not at all | Stated (rule 7) but not usable: no word times, no check in `validate`, nothing on anchoring the first element early (fault 3). | Not carried: "each on screen a few seconds". | n/a |
| F. No face cut by a crop | Not carried. Relevant to name_card portraits and split_comparison picture subjects (ask for a head and shoulders picture with room around the face). | Not carried (rule 6 asks for "close detail" framing with no face rule). | n/a |
| G. No asset in more than two consecutive shots or again within 60 s | Carried (rule 15: sequence at most two in a row, callback never within a minute). The model cannot see times of earlier scenes, only ids. | Contradicted: rule 5 asks to keep a subject on screen across consecutive beats with no limit. | Carried in the messages. |
| H. First 60 s strongest | Carried in one sentence (rule 17). Not said: which clauses fall in the first 60 s is visible only from `start` of this scene; nothing about a layout in the opening needing content that surely exists. | Partly: rule 8 asks for footage with activity in the first 60 s. Nothing on AI or on a complete graphic. | n/a |

#### Old and new, side by side

Every new text sits beside the old one and is chosen at call time (`prompt_set.choose` or
`prompt_set.active() == "fable1"`). With the setting empty the five stored V2 requests rebuild to their
stored cache keys (`scratch\fable_prompts_director\offline.py`, "key match: True" five times), which proves
the default text is byte for byte unchanged. Texts over 80 lines are quoted by changed passage only; read
the constant for the rest.

**D2 V2 director rules.** `vidbush/plan/prompts.py` `DIRECTOR_RULES` to `DIRECTOR_RULES_FABLE1`, chosen in
`director_user`. Faults 1, 3, 5, 7, 10, 11, 12, 19 and the missing parts of rulings B, E, F, H.

Old (changed passages):
```
real_thing, when the clause names something that exists: name, kind (person, place, document, object,
event), date and place, as precisely as the script allows. null otherwise.

subject: one plain sentence of what the viewer should see, reflecting what the clause means in the story,
not only its nouns. Example (invented): for 'the town paid the doctor in fish because it had no money' the
subject is 'a doctor being handed a fish as payment', not 'a fish'.

When the specific picture cannot be found, the editor fills the clause in this order: a real picture that
fits the situation (...), shown plain; a neighbouring real picture held a little longer; an AI still; a
loosely related real picture. (...) An AI still is never used for a named real person or a document, so
for those name the real_thing precisely and give queries that can find the real one.

A layout is drawn only when all of it can be shown: every picture it needs, every place on a map, and at
least 3 s on screen from its first anchored word; otherwise the clause keeps a plain picture, so plan
layouts whose content exists.

Full only when the graphic is itself the subject of the clause, or for a hero moment.

Each element must stay readable: it appears on its anchor words and needs 0.3 s per word, at least 1 s,
before the shot ends; elements are listed in the order their anchors are spoken.

The first 60 seconds decide whether a viewer stays: the opening scene is the strongest stretch of the
film. It opens on a strong real picture with motion or on a complete layout landing on its words, and no
AI still is planned in its first 15 seconds.

No em dash characters anywhere. Keep every string short and concrete.
```
New (the matching passages):
```
Your inputs: full_script is the whole narration and the only source of facts you have. clauses are this
scene's cuts: start is seconds from the start of the film, seconds is the clause's length, and timing
gives after each spoken word the seconds left from that word to the end of the clause (written
'word=3.4': 3.4 s remain when that word is said). (...) earlier_scenes_showed lists the layouts, hero
moments and named things of earlier scenes, so that you can return to one (callback, timeline_id) and not
draw the same graphic twice; plain pictures are not listed. hero_moments_used_so_far counts the hero
labels already given and timeline_ids_so_far are the timelines a clause can return to.

real_thing: set it only when the clause is about one specific real thing and a picture of anything else
would be false; otherwise null, and the editor picks by subject and setting. The editor accepts a picture
for the clause only when the picture's own record (title, description, date, page, visible text) holds
every word of name, so name is the bare proper name a caption would carry, 1 to 4 words, with no action,
season, place or description added. Example (invented): 'Harlan Mill', not 'Harlan Mill workers leaving
in winter'. Example (invented): 'Marie Okafor', not 'Dr Marie Okafor signing the treaty'. (...) kind
person or document also rules out an AI still for the clause, so use them only for a named real person
and for one specific existing document, never for people in general or a typical page of the time.

subject: (two labelled examples) It is the search intent, what the editor compares pictures with and the
brief for an AI still, so it describes the picture only: under a panel, a number or a date it is the
picture beneath, with no word about the map, chart, number or text; for a full screen layout it is the
picture to show if the layout cannot be drawn.

When the picture you ask for is not found, the clause is filled in this order: a real picture that fits
the situation; your layout, when it is complete; a neighbouring picture held on, up to 7 s in all; an AI
still; a loosely related real picture; a plain picture of the setting. An AI still is never used for a
named real person or a document, never in the first 15 s of the film, at most 2 in a row and at most 4 s
each. So a clause in the first 15 s, a clause over 4 s and a clause about a person or a document each
need one query broad enough that a real picture surely exists (the place, the period, the activity).

A layout is shown whole or not at all: code drops it when a picture it needs is not found, when a place
is not found on the map, or when under 3 s remain from its first anchored word to the end of the shot. So
check timing before you choose one: the first element's anchor word needs 3 s or more left (its timing
value plus the seconds of the holds that follow). That usually means anchoring the first element on the
opening words of the clause and adding a hold; a clause that cannot give that time takes a picture.

Text on screen (element text and titles) is at most 6 words (only a marked document passage and a route
line, which code reads and does not show, may be longer) (...)
Every number, name and date on screen is one the narration gives: you have no research, so never add a
figure from memory. A chart or table needs two or more numbers the narration says, and a distance element
needs a spoken distance; without them use a picture, or an equals_card for a spoken ratio.

Full only when the graphic is itself what the clause is about (the narration reads its figures or follows
the route step by step); a hero moment alone is no reason for full.

layout (...) elements, each {role, text, anchor, picture_subject, stage}, listed in the order their
anchors are spoken (the role lists in element_roles are not an order). (...) Every element has text, in
the format element_roles gives for its role (...) where it shows a person, ask for head and shoulders
with the whole face and room around it, because the picture is cropped to its frame and a cut face is
refused.

The first 60 seconds decide whether a viewer stays, so the clauses with start under 60 are the strongest
stretch of the film. (...) Plan there only layouts that are certain to be drawn (numbers the narration
says, real towns, no layout that depends on finding particular pictures) and subjects that real footage
surely covers, since no AI still may appear in the first 15 s.

Output: one JSON object as in output, with only the fields that apply. A hold is id, treatment and
reason, nothing else. A plain picture leaves out reason, presentation, presentation_reason and layout.
Leave out grammar, grammar_note and callback_to when you use no label, and real_thing when it is null.
```
What changed and why: each field now says who reads it and how it is checked, so the name passes the
editor's identity check and the subject stays a picture. The model gets the word timing it needs for the
3 second rule instead of a rule it could not apply. The fill order and the AI limits are complete
(ruling B), a face rule is added (F), "the opening scene" became "clauses with start under 60" (H), and
numbers must come from the narration. Order is now purpose, inputs, fields, output last. The numbers come
from `vocab.py` constants, so prompt and code cannot drift.

**D3 V2 output shape.** `prompts.py` `OUTPUT_SHAPE` to `OUTPUT_SHAPE_FABLE1`. Faults 10 and 18.

Old (changed lines):
```
"treatment": "picture|hold|<layout kind>",
"reason": "why hold or why this layout; empty for a plain picture",
"presentation": "full|panel|full_then_dock|panel_then_expand (route_map, chart, table, timeline only)",
(one clause object)
```
New:
```
"treatment": "picture|<layout kind>",
"reason": "why this layout",
"presentation": "full|panel|full_then_dock|panel_then_expand (route_map, chart, table, timeline, document_focus only)",
(the full clause object, then) {"id": "c002", "treatment": "hold", "reason": "why it stays on the same picture"}
```
What changed and why: a hold is shown as its own three field object, because stored holds cost about 500
characters each for fields nothing reads. document_focus is listed where rule text already required it.
`validate` reads every optional field with `.get`, so both reply forms parse (tested).

**D4 V2 element formats.** `prompts.py` `ELEMENT_ROLES["formats"]` to `ELEMENT_ROLES_FABLE1["formats"]`.
Faults 2, 4, 6.

Old:
```
chart bar or point: '<label>: <value><unit>' (invented: 'Region A: 82%')
table header and row: cells separated by ' | '
timeline event: '<date>: <label>' (invented: '1925: First crossing')
route_map route: '<from place> to <to place>', optionally ' by <road|rail|river|sea|air|trail>'
route_map place: 'Town, State or Country' (invented: 'Riverton, Wyoming'), so the map finds the right one; a map with a place it cannot find is not drawn
name_card: portrait is the picture element, name and role are text
number_over_footage and date_title: the background is the clause's own picture, do not list it
```
New:
```
chart bar or point: '<label>: <value><unit>' (example, invented: 'Region A: 82%'; example, invented: 'Night shift: 340 workers')
table header and row: cells separated by ' | '
timeline event: '<date>: <label>' (example, invented: '1925: First crossing'; example, invented: '1962: Dam opens')
number_over_footage number: the figure and what it counts in one element, '<value> <UNIT>' (example, invented: '4,200 WORKERS'; example, invented: '12 TONNES'); label is a short caption without the figure
route_map place: 'Town, State or Country' (example, invented: 'Riverton, Wyoming'; example, invented: 'Porto, Portugal'), so the map finds the right one: add the state or country even when the narration does not say it, only the town name is drawn; a map with a place it cannot find is not drawn
route_map route: '<from place> to <to place>', optionally ' by <road|rail|river|sea|air|trail>', each place written as in its place element; code reads this text to draw the line, so the 6 word limit does not apply to it
route_map distance: '<value> <UNIT>', only a distance the narration says
name_card: three elements. portrait: picture_subject asks for the portrait and text is the person's name (code shows the picture, not this text); name: the name as typed on screen; role: a short role line
number_over_footage and date_title: the background is the clause's own picture, do not list it
```
What changed and why: the portrait line no longer contradicts the validator (every element has text). The
number format is its own line. The route line says it is machine text; `direct.validate` skips the 6 word
and typed narration checks for a route_map route element under fable1 only, since the required form
cannot meet them. Each example now has a second one from another subject. The place line says the state
or country is added although the narration does not say it: the renderer draws only the town name
(`mg/layouts/routemap.py` `split_place`), so this does not break "every name on screen is one the
narration gives".

**D5 V2 request body.** `prompts.py` `director_user` (new optional argument `narration`; under fable1 each
clause row gains `timing` from `clause_timing`). Fault 3.

Old clause row:
```
{"id": "c007", "start": 21.36, "seconds": 2.8, "text": "When Alaska became a state in nineteen fifty-nine"}
```
New clause row (same stored clause):
```
{"id": "c007", "start": 21.36, "seconds": 2.8, "text": "...", "timing": "When=2.7 Alaska=2.5 became=2.1 a=1.8 state=1.6 in=1.4 nineteen=1.3 fifty-nine=0.9"}
```
What changed and why: reading time and the 3 second rule are measured from a spoken word to the cut. The
old request gave only clause start and length, so the model was asked for a decision it had no data for.
Cost: about 2,000 characters per scene.

**D6 earlier scenes.** `vidbush/plan/direct.py` `earlier_summary` to `earlier_summary_fable1`, chosen in
`direct_all`. Fault 10.

Old row, one per non hold clause of every earlier scene:
```
{"id", "treatment", "subject", ...}   (every plain picture included; 23,582 characters at alaska_v3 s11)
```
New row, only for a layout, a hero moment or a clause with a real_thing:
```
{"id": "c017", "treatment": "document_focus", "subject": "<real_thing name, or the first 60 characters of the subject>", "hero": true}
```
What changed and why: no rule used the list of plain pictures. The list is now what a later scene can act
on (a graphic already drawn, a timeline to return to, a callback candidate) and the rules say so.
alaska_v3 s11: 23,582 to 10,566 characters.

**D7 V2 validator, fable1 only.** `direct.py` `validate`. Faults 3 and 4. Messages, not prompts, but the
model reads them on the retry.

Old: no check of the 3 second rule; a short layout passed and `emit.keep_layouts_whole` dropped it later.
New message:
```
c142: the document_focus is on screen 2.6 s from its first anchored word to the cut, under the 3 s a
layout needs; anchor its first element on earlier words, add a hold, or make the clause a picture.
```
What changed and why: the check uses the same sum as `emit.keep_layouts_whole`, at the one point where
the director can still choose a picture with queries. Decision moved to code: whether a layout survives
is computed, the model only reacts to it.

**D8 V2 retry.** `prompts.py` `director_retry` to `director_retry_fable1`, with `direct.merge_retry`.
Fault 10.

Old:
```
(...) Return the corrected JSON object, every clause again, fixing each problem.
```
New:
```
Your previous reply is below, followed by the problems code found in it. Return one JSON object with
scene_purpose and only the clauses you change, each written out whole; every clause you leave out is kept
exactly as it was. Change a clause only to fix a listed problem, and a neighbouring hold when the fix
needs it.
```
What changed and why: 14 of 18 scenes were retried and each retry wrote 8,000 to 19,000 characters again
to fix one to three small problems. `merge_retry` also reads a reply that writes every clause, and the
partial form is used only after a reply that parsed.

**E5 picker feedback.** `vidbush/plan/edit.py` `check` and `time_problem`. Faults 13, 14, 15.

Old:
```
c001: no pick, fitting, hold or loose, and no AI still may fill it; name the loose real asset that best
keeps the viewer in the story (its place, its people, its subject), unless every asset would show the
viewer something false.
c001: element pick {'element': 0, 'pick': None, 'start': None} names no element of this layout or no asset.
start 27.0 s plus 5.0 s is outside the clip (10.0 to 30.0 s)
```
New:
```
c001: no pick, fitting or loose is named for this clause. If a real asset fits its situation, name it in
fitting. If none does, name in loose the real asset that best keeps the viewer in the story (its place,
its people, its subject): it is shown only as the last resort, after a held neighbour and an AI still,
and neither of those is certain. Leave both empty only if every asset would show the viewer something
false.
(a null element pick is accepted without a message; a wrong one gets:)
c001: an element pick names no element of this layout or no asset number; leave the entry out when no asset fits the element.
start 27.0 s plus 5.0 s is outside the clip (10.0 to 30.0 s); a start from 10.0 to 25.0 s fits
```
What changed and why: the old first message stated something false for most clauses and put loose before
AI, against ruling B; 28 sends changed nothing. The new one asks for fitting first, the first step of
the fill order, and loose only when nothing fits. A null element pick is an answer, not a fault. The clip
message gives the valid range so the picker does not do the subtraction.

**C3 classic director rules.** `vidbush/shots/seat.py` `DIRECTOR_RULES` to `DIRECTOR_RULES_FABLE1`, chosen
in `director_prompt`. Faults 8, 9, 16 and rulings A, C, D, E, F, G, H.

Old (changed passages):
```
(...) A lower third names only what must_show holds.

On-screen text never repeats the narration, because the captions already show every spoken word. A
callout, text overlay or text card adds what the narrator does not say (a number, date, place or role
label, a unit conversion, the source) or makes the point in different words, in 2 to 6 words.

Keep a visual subject on screen across consecutive beats about it rather than cutting to something new
every beat (...)

(a team of dogs pulling a sled with a musher riding behind, not a musher beside a dog)

a beat that only names one place gets a lower third, not a map.
```
New (the matching passages):
```
What your ideas are used for: researchers search stock libraries and archives with your queries, a judge
model compares the pictures found with intent, must_show and must_avoid and picks one per shot, and code
draws maps, charts and cards from your payloads. You never see the pictures, so any text you put on
screen must be true whichever picture is chosen.

Text on screen is only one of these: a number with its unit, a date, a short place or role label, a unit
conversion, a source. Never a sentence, and never the narration's point in its own or in other words,
because the viewer is already hearing it. Code deletes a callout or text overlay that copies two or more
narration words in a row, so a figure the narrator speaks is not typed again in those words: show it as a
number_card, or add what is not spoken (the figure in another unit, the date, the source). With nothing
of that kind to add, give no overlay.

A map names places: markers by place, routes by from_place, to_place and via, never a coordinate for a
marker or a route. (...) never a description. Example (invented): 'the westernmost point' is not a place
name. Example (invented): 'a village near the border' is not one either. center and zoom are the rough
middle of the area and how close the map is: code uses them to choose between towns that share a name and
reframes the map when the places do not fit.

A lower third or label that names a person or place is true only when the chosen picture shows that
person or place. So give one only when must_show holds that same name and the queries ask for that named
thing itself; when must_show is an object, a crowd or a general scene, give none. A date label follows
the same test: only on a picture asked for from that date and place.

(...) A graphic is shown whole for at least 3 seconds or not at all: plan a map, chart or card only on a
beat of 3 s or more (end minus start) and anchor it in the first half of the beat.

Stay on a subject while the narration develops it, and ask for a new view of it each time (other framing,
other queries): (...) one picture serves at most two shots in a row and is not shown again within a minute.

Example (invented): 'a team of oxen pulling a loaded wagon with the driver walking beside it', not 'a
driver and an ox'. Example (invented): 'two divers carrying a third between them', not 'three divers'.

a beat that only names one place gets no map.
```
What changed and why: "makes the point in different words" was the licence for paraphrased narration on
footage; it is gone. The seat is told it never sees the chosen picture, which is the reason a place label
on a generic picture is false. Queries carry period, season and setting (C). The 3 second rule uses beat
start and end, which the request already holds (E). The dog team example from the test film is replaced
by two invented ones. A person is framed head and shoulders or wider (F).

**C4 classic motion schema, C5 classic output example.** `seat.py` `MOTION_SCHEMA` to
`MOTION_SCHEMA_FABLE1`, and `OUTPUT_EXAMPLE_FABLE1` in `director_prompt`. Fault 16.

Old (examples of the values): `"place": "Colon"`, `"shaded_regions": ["Panama"]`, a map `center` and
`zoom`, `"number": "5,600", "label": "workers died"`, callout title `"... or the point in other words;
never the narration's own words"`, output example `"must_show": ["Colon"], "anchor": "reached Colon"`.

New: the same keys with placeholders (`"<real town or city>"`, `"<what it counts>"`), `center` and `zoom`
kept as placeholders that say what they are (`"<latitude of the middle of the area, a number>"`), callout
title `"<2 to 6 words: a number with its unit, a date, a place or role label, a unit
conversion or a source; never a sentence>"`, output example `"must_show": ["<what must be in frame>"]`.

What changed and why: every filled value came from one subject and none was labelled an example. The
callout slot repeated the paraphrase licence. The map centre stays: the first rewrite removed it because
it read against "never coordinates", but `verify_map` (`in_own_view`) picks between towns of one name by
that view. Without it, markers Wellington and Wichita draw Wellington in New Zealand; with a view on
Kansas they draw the Kansas town (tested, and the same for Paris with Dallas, Cambridge with Boston, Perth
with Dundee). The rule now says coordinates are never given for a marker or a route and what the view is
for. A payload without centre or zoom, or with the placeholders copied, still parses (tested).

#### Offline checks

No model was called. `scratch\fable_prompts_director\offline.py` rebuilds each stored request under both
settings and runs `validate` on the stored first reply under both; `offline2.py` counts first attempt
problem classes over all 18 scenes; `classic5.py` prints the overlays of the five classic replies. Under
the empty setting `validate` returns exactly the errors stored in `direct.json` attempts[0] for all five.

D2 to D8 (V2 director), the five stored scenes:

1. alaska_v3 s01 (3 attempts). Old reply: c001 route_map panel on a 3.5 s clause, first anchor
   "Interstate Ten" with 1.7 s left; c007 chart on a 2.8 s clause with invented areas; c022 chart full
   with 1.4 s left; "Santa Monica to Jacksonville by road" refused as typed narration. Of 8 layouts in the
   opening 2 reached the shot list. New: timing shows "Interstate=1.7" and "When=2.7" in the request, and
   the rule says a clause that cannot give 3 s takes a picture, so c007, c010 and c022 should become
   pictures or gain a hold; the chart has no two spoken numbers, so the narration only rule removes it;
   the route error is gone under fable1 validate. The reading time error on "Jacksonville, Florida" (0.9
   s) stays as a check, and the model can now see it coming. Whether Sonnet does the sum from the timing
   string needs an A/B.
2. alaska_v3 s04. Old errors: route text over 6 words (gone under fable1), "setting needs period and
   place" on equals_card c067 (now stated for full layouts), reading time on c067. c072 date_title on a
   1.84 s clause and c079 timeline on 2.72 s are visible as too short in the timing column. The
   earlier scenes list falls from 7,261 to 3,286 characters.
3. alaska_v3 s11. Old errors: setting on full chart c197 (now stated), spoken order on c196 (now stated
   beside the element shape with "the role lists are not an order"), anchor not spoken in the shot on
   c192 (unchanged wording, needs an A/B). Request falls from 48,396 to 40,845 characters.
4. dunkirk_v3 s01. No first attempt error under either setting, so this is the regression case: the new
   3 second check adds no error to the stored reply. c002 anchors "a third of a million men" at 3.7 s
   left, which the new rule accepts. Request grows from 22,296 to 28,741 characters, the cost of the
   longer rules and the timing column with no earlier scenes to save on.
5. dunkirk_v3 s04. Old errors: "the number '2/3' needs its unit" and "'800' needs its unit". The new
   format line asks for value and unit in one element with two examples. c059 (2.96 s, anchor at 0.9 s
   left), c066 and c069 are all under 3 s: the new validate sends them back, the old one let them through
   to be dropped at emit.

Over all 18 stored scenes: 14 were retried. Of 40 first attempt problems, 6 are removed in code (route
text), and 11 reading time, 6 spoken order, 6 empty portrait text, 5 number unit and 3 setting problems
are each addressed by a stated rule or by data the model now has. Final stored plans: two alaska_v3
layouts (c142 2.6 s, c163 2.8 s) pass the old validate and fail the new one, which is the fault 3 loss
caught one step earlier. real_thing: 33 of 80 names in alaska_v3 and 12 of 42 in dunkirk_v3 are over 4
words ("Eisenhower signing the Alaska statehood proclamation"); the new rule states the check and the
bare name form. Whether the picker then accepts more real pictures needs an A/B. Reply size: writing only
the fields that apply cuts the stored final plans by 17 and 18 percent.

E5 (picker feedback), stored `edit_attempts`:

1. alaska_v3_open: the open clause message 28 times over two attempts with no change, then 9 AI stills.
   The new text no longer says AI is impossible and asks for loose as the last resort. Needs an A/B: the
   picker may still answer that nothing fits.
2. alaska_v2b c004: the Python dict message 11 times. Under fable1 a null pick raises no message.
3. dunkirk_v2 c067: the same 8 times, same result.
4. alaska_v2b c050: clip time 13 times. The new text carries the valid start range.
5. dunkirk_v2 c015: clip time 6 times, same.

C3 to C5 (classic director), five stored replies fed to `classic5.py` (requests cannot be rebuilt):

1. `21\217e65e5...` b001 to b007: "largest became boldest" (paraphrase), "Alaska: 663,000 square miles"
   on a must_show of empty terrain, "Anchorage, Alaska / Summer 1958" on must_show "crowd celebrating".
   New rules: the first has no allowed kind; the third fails the name test (must_show holds no name).
2. `97\9727f7b8...` b029 to b035: "Anchorage Hospital" on "crate of serum vials", "Map scale: tiny box",
   "170 miles out, then back". The first fails the name test; the second and third are not a number with
   unit, date, label or source. "Leonhard Seppala and Togo" on a must_show without the name: under the
   new rule the model must put the name in must_show and the queries, or give no label.
3. `dc\dc6ae279...` b021 to b028: "Run for 24 years by one woman", "58 villages, no roads to Bethel"
   (sentences), "Bethel, Alaska" on "pregnant woman carrying a bag". All three excluded by the new text.
4. `b9\b9e5296e...` b052 to b058: "Feet from the Arctic Ocean" (paraphrase) excluded. "Over $500,000
   raised" is a number with its unit and stays, which is right.
5. `ea\ea4cdbe4...` b059 to b064: "Nine boxes to true scale", "Crosses the 180th meridian" excluded; 4 of
   5 maps carry a centre, which the new schema still asks for (it tells towns of one name apart).

Whether Sonnet keeps overlay density sensible once paraphrase is closed (the risk is too few overlays)
needs an A/B. The 3 second rule for classic cannot be checked offline because beat lengths per reply were
not paired.

#### A/B checks

These spend money and were not run. Run from another lane on a copy of the project folder, so the stored
`work\direct.json` and plan are kept for comparison. Stage names: the V2 director logs under `shotlist`,
the V2 picker under `judge`.

| prompt | command | what to compare | expected gain |
|---|---|---|---|
| D2 to D8 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume alaska_v3 --force shotlist --cost-cap 3` (clause planner profile) | `work\direct.json`: scenes with a first attempt error (now 8 of 11), count of "appears N s before the cut" and "a layout needs" errors, real_thing names over 4 words (now 33 of 80), subjects that mention a map, chart or number (now 7), chart numbers absent from `script.json`; director cost in the run log (now 2.40 USD) | high |
| D2 to D8 | same on `dunkirk_v3` | first attempt errors (now 6 of 7 scenes), "needs its unit" (now 5), "text is empty" (now 3) | medium |
| D2 opening | same on `alaska_v3_open`, then `--force judge` | layouts planned in the first 60 s that reach `shotlist.json` (now 2 of 8), shots with nothing_fits (now 19 of 21), AI stills (now 9) | high |
| E5 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume alaska_v3_open --force judge --cost-cap 2` | `plan_v2.json` edit_attempts: repeats of the open clause message (now 28), clauses that end with a loose real asset against AI stills | medium |
| C3 to C5 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume alaska_run3 --force shotlist --cost-cap 3` (classic planner) | `work\director_plan.json`: callouts and text overlays that are a sentence or a paraphrase (now at least 11 of 41), lower thirds whose name is not in must_show, map markers on the wrong town of a shared name, overlays per minute (must not fall to near zero) | high |

#### Left alone, and why

- D1 `plan/prompts.py` `DIRECTOR_SYSTEM`: short, states purpose and situation over nouns; no stored fault.
- D2 panel default and "never a stretch of the narration typed out": followed in both v3 plans (route_map
  7 panel to 2 full). The wording is carried into the fable1 list unchanged, except the hero exception.
- C1 `shots/seat.py` `SUMMARY_SYSTEM`, C2 `SYSTEM`, C6 the re-ask: stored summaries are 98 to 113 words and
  no classic retry is stored.
- C3 rule 1 (exactly one footage and one still idea per beat, fault 17): kept. A third idea changes what
  the assembler receives, and that is a behaviour change to judge with a live run, not a wording fix.
- E1 to E4 payload builders in `plan/edit.py` and all of `plan/live.py`: no model text of their own.
- `plan/vocab.py` `TREATMENT_NOTES`, `PRESENTATION_NOTES`, `SOURCE_CLASSES`: not this group's file and no
  stored fault traced to them; sent unchanged under fable1.
- Decisions dropped from the model or moved to code: whether a layout has 3 seconds (now checked in
  `validate`), asset availability (the rules state the fill
  order and ask for one broad query, they do not ask the director to guess what exists).

#### Token count

Characters / 4, from `offline.py`.

| prompt | old | new |
|---|---|---|
| D2 V2 rules | 1,931 | 2,897 |
| D3 V2 output shape | 242 | 256 |
| D4 V2 element roles and formats | 288 | 486 |
| D5 timing column, per scene | 0 | about 500 |
| D6 earlier scenes, alaska_v3 s11 | 5,895 | 2,641 |
| D8 retry instruction | 45 | 88 |
| C3 classic rules | 1,015 | 1,521 |
| C4 classic schema | 482 | 543 |
| C5 classic output example | about 90 | 97 |
| Group fixed text, total | 4,093 | 5,888 |

The fixed text grows by about 1,200 tokens per V2 call and 600 per classic call, because the new rules explain the inputs and the
checks. Over a film the request side is about level: all first requests of alaska_v3 go from 413,723 to
408,742 characters (11 scenes), dunkirk_v3 from 205,066 to 219,257 (7 scenes, fewer earlier scenes to
trim). The saving is on the reply side, which costs five times more per token: 17 to 18 percent fewer
characters per plan, and a retry that returns one to three clauses instead of all of them (14 of 18 scenes
were retried). The net director cost needs the A/B above to confirm.

#### Independent check

A second helper checked the rewrite without having written it. Scripts are in
`scratch\fable_prompts_director\verify\` and call no model.

Default unchanged, proven by code. `dump.py` runs once in an export of `origin/v2/fix`
(`verify\base\`, made with `git archive`) and once in the worktree with the setting empty, and the two
result files are byte for byte the same (`cmp verify\base.json verify\work.json`). It covers:

- the constants `DIRECTOR_SYSTEM`, `DIRECTOR_RULES`, `OUTPUT_SHAPE`, `ELEMENT_ROLES` (V2) and `SYSTEM`,
  `SUMMARY_SYSTEM`, `DIRECTOR_RULES`, `MOTION_SCHEMA` (classic);
- 119 V2 director requests, first requests and retries, built by `direct_all` for every scene of
  `alaska_v3`, `dunkirk_v3`, `alaska_v2b`, `dunkirk_v2` and `alaska_v3_open` with a stub seat that answers from
  the stored `direct.json`, plus the scene plans, the errors of every attempt, `validate`, `repair` and
  `earlier_summary` on the stored plans;
- 123 classic director requests from the stored scripts and narrations of `alaska_run3`, `alaska_run2` and
  `dunkirk_base`, with and without research and continuity context;
- 4,000 seeded random picker replies through `edit.check` and `edit.resolve` (26,905 messages, among them
  658 open clause, 5,985 null or wrong element pick and 716 clip time messages) and `time_problem`.

To run it again:
```
cd "E:\coding projects\Vidbush\scratch\fable_prompts_director\verify\base"
PYTHONPATH=. VIDBUSH_OFFLINE=1 python ../dump.py ../base.json
cd "E:\coding projects\Vidbush\worktrees\fable-prompts"
PYTHONPATH=. VIDBUSH_OFFLINE=1 python "E:/coding projects/Vidbush/scratch/fable_prompts_director/verify/dump.py" "E:/coding projects/Vidbush/scratch/fable_prompts_director/verify/work.json"
cmp base.json work.json
```

`choose()` is called only inside `director_user`, `direct_all`, `check` and `director_prompt`, never at import.
Each fable1 text is reached from the call that sends it: `planner.plan_shotlist` and `replay` to `direct_all`
to `direct_scene` (which passes the narration, so the timing column is sent); `pick_call` to `check`;
`_chunk_ideas` to `director_prompt`. `fable_check.py` replays both v3 films under fable1 without a crash and
confirms the two claims above: only c142 and c163 of `alaska_v3` gain the 3 second message, `dunkirk_v3` gains
none.

Defects found and fixed in this check:

1. Classic map schema (C4). The rewrite removed `center` and `zoom`. `verify_map` uses that view to choose
   between towns that share a name, so the removal would have put the best known homonym on the map
   wherever it lies (five of five tried pairs). Restored as labelled placeholders, with the rule reworded.
2. Classic text rule (C3). The rule allowed "a number with its unit" with no word on spoken figures, while
   `ideas.repeats_narration` deletes a callout or text overlay that copies two narration words in a row
   ("58 miles" on "fifty-eight miles" is deleted). The rule now says so and points a spoken figure to a
   number_card.
3. Classic rules, unlabelled single examples ("a summer harbour does not illustrate a winter storm",
   "'Westernmost point'"). Each is now two labelled invented examples.
4. V2 route_map place format (D4) against "every name on screen is one the narration gives": the state or
   country of 'Town, State' is usually not narrated. The format line now says to add it and that only the
   town name is drawn.
5. V2 text rule (D2): "at most 6 words" stood without its two exceptions (a marked passage, a route line),
   which the validator already grants. Stated.
6. V2 inputs rule (D2): `hero_moments_used_so_far` and `timeline_ids_so_far` were sent but not explained.
7. `direct.merge_retry`: an element time (`at`) written by the earlier `validate` pass stayed on a kept
   clause, so an element whose anchor was no longer spoken (its hold changed in the retry) would still
   count as timed in `repair` and `emit`. The merged reply drops it and `validate` times every element again.
8. Picker open clause message (E5): it asked for loose only. Fitting is the first step of the fill order,
   so the message now asks for fitting when an asset fits and loose otherwise.
9. This file: the first line still said no source file had changed, and the C4 text, the token table and
   the A/B row for the classic director described the removed map view.

Still open, for the A/B: the opening rule forbids in the first 60 seconds every layout that depends on
finding a picture (name card, comparison, list, document). That follows the stored evidence (2 of 8
opening layouts drawn) but may make openings plainer; compare the first minute of both sets. The fable1
V2 rules are about 970 tokens longer than the original per director call.

A/B commands, checked against `vidbush/cli.py`: `resume`, `--force` and `--cost-cap` exist and `shotlist` and
`judge` are stage names. `resume --force shotlist` writes over the project's own `work\direct.json` and
`plan_v2.json`, which are the baseline figures quoted above, so copy the project folder first or, for the V2
director rows, write to a new folder with the replay tool (it reads the stored project and never changes it):
```
VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush.plan.replay "E:/coding projects/Vidbush/output/alaska_v3" "E:/coding projects/Vidbush/plan_v2/fable1_alaska_v3" --stop-after direct
```


---

### Classic judge, QA, auditor, AI checks, writer, editor, repair messages

The review comes first (inventory, faults, rulings); the rewrites start at "Old and new, side by side". Evidence was read from the reply cache
(`E:\coding projects\Vidbush\vidbush_tmp\data\reply_cache`, called "cache" below), the work folders under
`E:\coding projects\Vidbush\output` (called "output" below) and the logs. Scratch scripts that produced the counts are in
`E:\coding projects\Vidbush\scratch\fable_prompts_judge\` (`judged.py`, `judged2.py`, `qa_replies.py`, `audit_rows.py`,
`find_inputs.py`).

What the stores hold for this group:

- Classic judge (task `judge`): only 6 replies in the cache (the classic judge mostly ran before the cache existed). The
  evidence is the verdicts stored on candidates in `work/shotlist.json`: 1,305 in `alaska_run3`, 913 in `dunkirk_base`.
- QA (task `qa`, role `vision`): 160 replies. AI still check (task `ai_check`, role `judge`): 322 replies.
- Auditor: 1,463 replies in two caches and 2,474 rows in nine `audit.jsonl` files.
- Editor role: 301 files, all from `ai_prompt_safety` and `ai_scene_brief` (another group). No `revise` or `rewrite_beat` reply
  is stored. Writer role: 6 files, all packaging (titles, description, thumbnail text). No research, fact check, outline or
  script reply and no `research.json` or `outline.json` exists in any work folder: every stored run was given a script.
  Faults on those prompts are marked "by reading only".

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| J1 | `vidbush/judge/judge.py:41` `JUDGE_SYSTEM` (with `HARD_REJECTS` :38, `REJECT_RULES` :39) | judge | gemini-3.8-flash | score one candidate for one shot, 70 means usable, six hard reject labels | `{"score","reason","rejects"}` | classic | 400 in, 50 out |
| J2 | `vidbush/judge/judge.py:152` `judge_prompt` | judge | gemini-3.8-flash | user text: spoken words, beat narration, intent, must show, must avoid, shot type, candidate source and title, 1 to 3 keyframes | same reply | classic | 120 to 220 plus images |
| J3 | `vidbush/judge/judge.py:60` `_LABEL_RULES`, :59 `_NONE_RE` | none (reply repair) | none | regex that maps free text in `rejects` onto labels | labels | classic | 0 |
| Q1 | `vidbush/judge/qa.py:339` `QA_SYSTEM` (with `QA_REJECTS` :335) | vision | gemini-3.8-flash | describe the frames, six named checks, a score, reject labels | `{"seen","checks","fails","score","reason","rejects"}` | both (runs on any rendered shot list) | 720 in, 150 out |
| Q2 | `vidbush/judge/qa.py:377` `qa_prompt`, :215 `ON_SCREEN_PROMPT` | vision | gemini-3.8-flash | user text: words during the shot, 6 s before and after, topic, picture kind, intent, on-screen text items with times, must avoid, up to 3 frames | same reply | both | 150 to 300 plus images |
| K1 | `vidbush/judge/ai_checks.py:33` `SYSTEM`, :20 `QUESTIONS` | judge | gemini-3.8-flash | seven yes or no questions about one AI still, a reason for each | `{"answers": {q: {"ok","reason"}}}` | both (called from the director loop and `pick_stage`) | 190 system, 170 out |
| K2 | `vidbush/judge/ai_checks.py:39` `check_prompt` | judge | gemini-3.8-flash | user text: narration in the shot, beat, brief fields, brief people, must show, the seven questions; one band-cropped image | same reply | both | 330 plus image |
| U1 | `vidbush/audit/auditor.py:18` `SYSTEM` | auditor | claude-sonnet-5-5 | one frame of the finished video: kind, shows, overlay, overlay_true, match, defect, noticeable | one JSON object with those seven keys | both (audit command) | 1,200 in, 120 out |
| U2 | `vidbush/audit/auditor.py:89` `USER`, :95 `GENERATED_NOTE` | auditor | claude-sonnet-5-5 | time, NOW, BEFORE, AFTER words, optional provenance line | same reply | both | 60 to 150 plus image |
| W1 | `vidbush/script/prompts.py:38` `RESEARCH_SYSTEM`, :45 `RESEARCH_USER`, :33 `STYLE_RULES`, :29 `language_line` | researcher | claude-sonnet-5-5 | fact cards and visual anchors from source excerpts | `{"facts":[...],"anchors":[...]}` | both (before planning) | 110 system, up to 8,000 user |
| W2 | `prompts.py:64` `RESEARCH_MORE_USER` | researcher | claude-sonnet-5-5 | more facts that do not repeat the known ones | `{"facts":[...]}` | both | up to 8,000 |
| W3 | `prompts.py:80` `RESEARCH_ANCHORS_USER` | researcher | claude-sonnet-5-5 | 5 to 10 visual anchors tied to fact ids | `{"anchors":[...]}` | both | 300 to 1,500 |
| W4 | `prompts.py:91` `FACTCHECK_SYSTEM`, :98 `FACTCHECK_USER` (call in `research/factcheck.py:54`, not owned) | researcher | claude-sonnet-5-5 | verified, unverified or contradicted per fact card | `{"verdicts":[...]}` | both | up to 7,000 |
| W5 | `prompts.py:106` `OUTLINE_SYSTEM`, :112 `OUTLINE_USER`, :131 `DOC_STRUCTURE`, :137 `TOP10_STRUCTURE` (call in `script/outline.py:58`, not owned) | writer | claude-opus-5-5 | outline sections with word targets | `{"title","sections":[...]}` | both | 80 system, 500 to 2,000 user |
| W6 | `prompts.py:143` `SCRIPT_SYSTEM`, :152 `SCRIPT_USER`, :169 `SECTION_LINE`, :171 `CONTINUITY`, :173 `FULL_OUTLINE` (built in `script/writer.py:109` and :158) | writer | claude-opus-5-5 | narration beats per section | `{"title","scenes":[{"beats":[...]}]}` | both | 170 system, 500 to 4,000 user |
| W7 | `prompts.py:179` `TOO_SHORT` (used in `writer.py:51` and :136) | writer | claude-opus-5-5 | repair note: the draft was too short, write full length | same as W6 | both | 40 |
| E1 | `vidbush/editor/revise.py:53` `SYSTEM`, :32 `VOCABULARY`, :98 user text | editor | grok-4.7 | turn an operator's revision message into edit operations | `{"ops":[{"op","args","reason"}]}` | both (edit commands) | 110 system, 350 vocabulary, 30 per shot line |
| E2 | `vidbush/editor/ops.py:695` `REWRITE_SYSTEM`, :707 user text | editor | grok-4.7 | rewrite one narration beat to an instruction | `{"text": "..."}` | both | 70 system, 100 to 200 user |
| P1 | `vidbush/providers/llm_anthropic.py:50` `JSON_INSTRUCTION` | every seat on the Anthropic adapter | per seat | appended to the system prompt when JSON is wanted | none | both | 25 |
| P2 | `vidbush/providers/llm.py:59` `CONTINUE_PROMPT` (also `llm_anthropic.py:358`) | every seat | per seat | continue a reply cut by the length limit | the rest of the reply | both | 35 |
| P3 | `vidbush/providers/llm.py:89` `"Respond in JSON."` | seats on a relay that demands the word json | per seat | appended to the system prompt after a 400 | none | both | 5 |
| S1 | `vidbush/research/researcher.py:109` `_queries` | none (Wikipedia search) | none | topic, and topic plus angle | page titles | both | 0 |
| S2 | `vidbush/research/researcher.py:116` `web_queries` | search seat | web_search (tavily) | topic plus angle; topic plus "ranked list" or "facts and figures" | result pages | both | 0 |
| S3 | `vidbush/research/researcher.py:203` | researcher | claude-sonnet-5-5 | text put in place of excerpts when none were fetched: "none fetched, use well established knowledge only" | none | both | 10 |

`vidbush/providers/base.py` builds no text for a model. `vidbush/script/writer.py` holds fallback narration written by code
(for example `writer.py:295`, an outro that asks the viewer to subscribe); it is spoken, not sent to a model.

#### Faults

**J1-a. A real picture passes on one shared noun (ruling C).** The system prompt says a real picture "that fits those words
scores 70 or more even when it misses an intent detail no viewer would look for (an exact angle, count, season, prop or camera
move)". It names season as a detail to ignore, gives no definition of "fits", and the user text carries no topic or period.
Stored verdicts in `output\alaska_run3\work\shotlist.json`:
- shot_014, spoken line "The editor of the Anchorage Daily Times printed an apology": Texas State Capitol, 75, "Clearly shows
  the Texas State Capitol building fitting the reference to Texas".
- shot_006, line "The government's own atlas drew Hawaii at full size. Alaska, it shrank": northern lights, 72, "establish
  Alaska naturally without breaking immersion, though it lacks direct statehood imagery".
- shot_017, line "one headline just said Texas No Longer Largest": a lake, 70, "suitably evokes Alaska's vast wilderness".
- shot_023, line "One school bus could take them all": 75, "supports the mention of Alaska, though it lacks the village".
In `output\dunkirk_base\work\shotlist.json`, shot_015, line "By the twenty-fourth of May, nineteen forty": modern stock
"Sea, coast, waves", 75, "Coastal landscape matches the sea context, though archival army footage would be preferred".
The model itself writes the concession and still scores 70 or more, because the prompt orders it to.

**J1-b. `wrong_subject` is a catch-all hard reject, so near misses are thrown away (ruling B, wrong rejects).** 652 of 1,305
verdicts in run 3 and 396 of 913 in `dunkirk_base` carry it. The prompt says "a picture that contradicts [the narration] is
wrong_subject even when it fits the intent" and the model applies it to any mismatch of detail. Examples at 35 to 50, all hard
rejected: run 3 shot_003 "The map lacks the inset box of Alaska and Hawaii" (35); `dunkirk_base` shot_006 "The boats are not in
the water and contain no soldiers" (40), "The subjects are clearly modern civilians, not WWII soldiers, making it a
wrong_subject" (50); shot_012 "Shows Dover Castle instead of the requested planning papers and map" (40). A rejected candidate
ranks below every unrejected one (`vidbush/judge/director_loop.py:135`), so the "loose real picture" and "setting fill" rungs of
ruling B have nothing to draw on and the shot goes to an AI still.

**J1-c. No label for a feature film, a re-enactment, a title card or a screen recording, so the model picks one at random.**
`dunkirk_base` shot_001, the same YouTube asset judged four times: "explicitly from the 2017 Dunkirk movie which the brief
forbids" labelled `wrong_subject` once and `anachronism` three times. shot_009: "Candidate consists of title cards rather than
historical footage" labelled `wrong_subject`.

**J1-d. Hard reject labels have no size or duration bar.** `dunkirk_base` shot_012, one asset: "despite having a temporary
subtitle", 75, no reject; and "though the first frame has a small caption", 75, `burned_in_captions`. shot_004: 75 with
`watermark`. The label decides, the score is ignored, and the prompt says only "a big watermark" and "burned in captions".

**J1-e. Cut faces are not checked (ruling F).** The prompt says "minor crops pass" and never says the picture is shown in a
2.39 to 1 band or that a face at the frame edge is a fault. Real candidates with cut heads are found only after render:
`output\alaska_run3\qa_report.json` worst list, shot_068 "severely misframed, cutting off heads and torsos entirely to show only
legs", shot_014 "the top of the dome is awkwa[rdly cut]". Only 6 of 2,218 stored judge reasons mention a crop.

**J1-f. The score is a verdict, not a scale.** Run 3 commonest scores: 0 (400), 10 (146), 15 (126), 25 (110), 75 (65), 72 (52).
72 values between 40 and 69. AI stills sit at 68 to 75 whatever they show (`judged2.py` output: 70 x7, 72 x14, 74 x4). "70
means usable" pulls every pass to 72 or 75, so the code's bars at 50 and 55 and the ranking between two passes work on noise.

**J1-g. An example from one film is fixed in a general prompt.** "one dog beside a person where the brief is a team pulling a
sled". One example, one subject. By reading only (too few cached replies to search for copies).

**J1-h. Undefined words and unused fields.** "the brief" is used twice and never defined; the user text sends "Shot type,
framing, seconds on screen" with no instruction that uses them; the film's topic and period are withheld (QA gets the topic,
`qa.py:385`). The line "Return strict JSON with score, reason and rejects." repeats the system prompt. By reading only.

**J3. The repair regex makes hard rejects out of notes.** `wrong|subject|unrelated|mismatch` turns any free-text entry that
contains "subject" into `wrong_subject`; `logo|bug|channel`, `modern` and `speak` behave the same. By reading only (the stored
verdicts hold the mapped label, not the raw entry).

**Q1-a. `clean` misses feature film footage and burned-in source text.** cache
`vision\34\34fcddd5ccf1f296a08224625d517552128f7e48c705c7299b2585f58c141d64.json`: seen "A scene from the 2017 film Dunkirk ...
with a source chapter title '1. THE MOLE' visible in the background and prominent overlay text reading 'OVER TWO-THIRDS' with
'left by the mole' beneath it", every check true, score 90.

**Q1-b. Ruling A reaches QA only as "a title repeating the narration word for word".** That wording works on verbatim copies:
`vision\35\35be3b56...json` ("with the sea at their backs": "the title repeats the spoken narration word for word"),
`vision\ab\abe24807...json` ("hold the line"), `vision\4e\4eee7d65...json` ("When Leel finally surrendered, the Germans"). It
does not state what on-screen text is allowed, so a reworded fragment passes (Q1-a: "left by the mole", text_true true).

**Q1-c. Examples from one film are fixed in a general prompt.** "mountains, forest or a European village for a flat treeless
Arctic town", "men carrying what the words say a dog team carried", "a town name over empty wilderness, a ship name over
another ship". One reply repeats the words "European village" (`vision\ab\abe24807...json`); the fault is the rule, by reading.

**Q1-d. "Be strict" against the judge's "good enough is the bar".** The same picture passes selection and fails QA: run 3 QA
failed 52 of 126 shots, 39 on `matches_words` (`output\alaska_run3\qa_report.json`, summary line "Pipeline judge: 88.1% of shots
at or above 70; the rendered frames pass 58.7%"). The two prompts must state one standard.

**Q1-e. A decision without the information: frozen footage from still frames.** `qa_report.json` worst list, shot_014: "The
shot is completely frozen with no movement despite being sourced footage". Three frames cannot show motion, and a still held
on purpose looks the same. `frozen_frame` and "no black or frozen frame" ask for it twice.

**Q1-f. Paid tokens that nothing reads.** The score is used only below 40 (`qa.py:560`), yet 39 passing replies sit at 60 to 69
under "70 is usable" (`qa_replies.py` output). `rejects` repeats the `clean` check. `Must avoid` is sent and no check uses it.
`text_true` holds style rules ("a subtitle that only adds a country or a decade") that `local_checks` already decides.

**Q1-g. Format is sound.** 160 replies, all six checks boolean in every one, no `fails` key without a false check, no reject
outside the label list. Files that hold only occurrence "6" (9 files) or "1" are the same shot checked again by the opening
loop or after a provider error (`E:\coding projects\Vidbush\logs\alaska_v3_open_pass4.log`: "all providers failed for vision ...
Upstream temporarily unavailable"), not format repairs.

**K1-a. `framing` fails stills for trivial or unavoidable crops, and each fail buys a new still (ruling F is about faces).**
73 of 322 replies fail it. Reasons: "A background figure's head is cropped at the left edge" (`judge\08\08b3ce01...json`),
"Figures along the left and right edges are partially cropped by the frame" (`judge\0d\0dfca9ba...json`), "The dog's ears are
cropped at the top edge" (`output\alaska_v2b\work\shotlist.json` shot_082), "headgear is slightly cropped" (`dunkirk_base`
shot_069). `dunkirk_base` shot_004: three takes in a row failed on crowd heads at the edges. The question asks three things at
once (every head, the main subject, artifacts).

**K1-b. `subject` asks for the named person, against `no_named_face` and ruling B.** `output\dunkirk_base\work\shotlist.json`
shot_022, take 2: subject failed with "The framing shows Göring from behind rather than head and shoulders". The check rejected
a still for not showing a named real person's face. `no_named_face` failed once in 322 replies (run 3 shot_029, "Shows the face
of named individual Lizzie"); a generated face is never "recognisable", so the question as worded can almost never fail.

**K1-c. `no_text` fails incidental marks.** 9 fails: "Number 32 is clearly legible on a football jersey"
(`judge\55\551d7e21...json`), "Legible numbers appear on the dashboard dials" (`judge\84\849336b5...json`), "A visible postal
logo is shown on the blue mailbox" (`judge\77\77c3e4ff...json`). The ruling bans a generated document, not a jersey number.

**K1-d. A brief that asks for what an AI still may not show is failed take after take.** `output\dunkirk_v2\work\shotlist.json`
shot_013: five takes, each failed with "soldiers on a beach instead of a commemorative poster". Also `judge\12\129ff1b0...json`
"Depicts military officers planning rather than a title card", `judge\15\15c1fbe5...json` "No evacuation poster is shown". The
reply has no way to say "no new take can fix this".

**K1-e. `count` demands exact numbers in crowds.** "Specific count of 29 people is not discernible" (`judge\16\165e0ea3...json`),
"Fewer German guards are visible than the requested thirty" (`judge\16\1658e533...json`).

**K1-f. Format is sound, output is longer than needed.** 322 replies, all seven questions answered with a boolean in every one.
A reason is written for every passing question (mean reply 678 characters); only failed reasons are used (`ai_checks.py:112`).

**U1-a. Narration typed over footage is scored as a correct overlay (ruling A).** `overlay_true` is defined as "correct for the
words and for the picture", so a half sentence copied from the narration is true by definition. `output\dunkirk_v2\audit\audit.jsonl`:
- t=76: overlay "For three days, the tanks that", overlay_true true, noticeable false.
- t=126: overlay "The room gave the operation its", overlay_true true, noticeable false.
- t=132: overlay "When Ramsay's staff ran", overlay_true true, noticeable false, though its own defect says "the overlay is a
  truncated running caption that duplicates the subtitle".
- t=52: "German tanks had torn across France", true; t=58: "The panzers were within striking distance", true.
31 overlay rows across the nine audits are a run of four or more NOW words. The measure Adam relies on does not count the fault
he named first.

**U1-b. The rule for `noticeable` contradicts itself on `related`.** `related` means "not a subject of NOW", noticeable only
"when the gap is obvious"; the last sentence says "When your defect says the picture shows another subject ... noticeable is
true". 208 rows have a defect that names a mismatch and noticeable false, for example `output\alaska_run2\audit\audit.jsonl`
t=44: related, "Generic printing press footage stands in for the Anchorage Daily Times editor's apology", noticeable false.
`defect` is asked for "the main problem a viewer could see", so the model writes one for every `related` tile.

**U1-c. Cut faces and repeated or half-shown graphics are not in the fault list (rulings E, F).** The visible faults list has
"deformed people" and "cut off" text, not a face cut by the frame or a panel caught half built; 3 of 2,474 rows mention a cut
head. By reading, with that count.

**U1-d. Format is sound.** 0 error rows in 2,474, no file with a second occurrence in 1,463.

**W6-a. The script system prompt fixes the audience.** "for long-form documentary YouTube channels with an older US audience"
is in the system text while the user text carries `Audience: {audience}`. A brand with another audience gets both. By reading only.

**W6-b. The writer is not told that pictures are matched to clauses.** "covers one idea that can be shown on screen" is the only
link to the picture side. Nothing says the first 60 seconds are the strongest stretch beyond the hook line in `DOC_STRUCTURE`
(ruling H), or that a number should be spoken with its unit so a number panel can be built (rulings A, D). By reading only.

**E1-a. The revise vocabulary offers typed text with no limit (ruling A).** `set_overlay` and `change_type` list `text_overlay`
with a free `title` and `subtitle`. The seat is not told what on-screen text is allowed, and it does not get the narration, so
"the shot where he mentions X" cannot be resolved. A partly valid answer silently loses its invalid ops. By reading only.

**E2-a. The rewrite prompt fixes English and gives no length.** "write plain spoken English" ignores the brand language that
every script prompt carries; "keep every fact ... that stays" is circular; the shots are retimed to the result and no length
target is given. By reading only.

**P1, P2, P3. Sound.** Every non JSON reply in the logs is a relay error page, not a model that ignored the format ("model did
not return JSON (finish stop, 47 chars): Upstream temporarily unavailable, please retry", 19 lines in
`E:\coding projects\Vidbush\logs\alaska_v3_open_pass4.log` and `alaska_v3_open_pass5.log`). No "truncated twice" or "continued reply still not
JSON" line exists in any log. One gap, by reading: the bad JSON retry (`llm.py:137`) resends the same text and never tells the
model what failed.

**W1 to W5, W7, S1 to S3.** No stored reply or output. Nothing found by reading that breaks a ruling, except W6 above.

#### Rulings not reaching this group's models

| Ruling | Classic judge J1 | QA Q1 | AI check K1 | Auditor U1 | Writer W6 | Editor E1, E2 |
|---|---|---|---|---|---|---|
| A. No narration typed on screen | not its job | partly: only "word for word" titles | not its job | missing: typed narration scores as a true overlay | not told which words can become on-screen text | missing in E1 |
| B. Fill order, AI limits | missing: near misses are hard rejected, no "loose" or "setting" grade | not its job | partly: `no_named_face` cannot fail, `subject` asks for the named person, no way to flag a brief for a document | carried for AI stand-ins ("a generated picture standing in for a specific real person, event or record") | not its job | missing: `regenerate_ai` and `change_type ai_image` carry no limit |
| C. Fit by situation | missing: season listed as ignorable, no topic or period, "fits those words" undefined | carried ("wrong period", "setting that contradicts the named place") | carried (`setting`) | carried (`wrong`: "another place, person, period, season, quantity") | not its job | not its job |
| D. Panels are the default | not its job | missing: no check tells a panel over picture from a full screen graphic | not its job | missing: `kind` has no value for a panel over picture, it is read as an overlay | missing | missing: `change_type motion_graphic` is the only graphic offered |
| E. Graphic whole for 3 s or not at all | not its job | missing: QA has the shot length and text times and is not asked | not its job | partly: "a box or layout that is empty or half built" | not its job | not its job |
| F. No face cut by a crop | missing: "minor crops pass", band shape not stated | carried (`quality`), works | carried too strictly (`framing`) | missing from the fault list | not its job | not its job |
| G. No asset repeated | cannot know (one candidate) | decided by code (`picture_repeat`) | cannot know | cannot know from one tile | not its job | not its job |
| H. First 60 seconds strongest | missing: the shot's time in the film is not sent | missing: same | not its job | time is sent, not used | partly: hook line only | not its job |

#### Old and new, side by side

Status: the faults above are now rewritten in the source as the `fable1` prompt set. The default (setting empty) sends
the original text byte for byte; `tests/test_prompts_fable_judge.py` holds a hash of every original constant taken from
`origin/v2/fix`. Texts below are wrapped for reading; the constants hold them unwrapped. To print them again:
`E:\coding projects\Vidbush\scratch\fable_prompts_judge\tokens.py dump`.

**J1. `vidbush/judge/judge.py`: `JUDGE_SYSTEM` beside `JUDGE_SYSTEM_FABLE1` (with `FIT_RULE_FABLE1`, `FITS_FABLE1`,
`HARD_REJECTS_FABLE1`); user text `judge_prompt` beside `_judge_prompt_fable1`.**

Old system:

```
You are the picture editor of a long-form documentary channel. You judge whether a candidate clip or still can cover
one narration beat. House principles: good enough is the bar. Fail a candidate only when the difference is big
enough to break viewer immersion. Small prop differences, minor crops and slight colour shifts pass. Judge in this
order: first the place must make sense, then the subject must be right, then the action. Hard rejects: burned in
captions or subtitles (burned_in_captions), a big watermark (watermark), a channel logo (channel_logo), a person
speaking to camera (talking_head), a visible modern anachronism when the brief says to avoid it (anachronism), a
clearly wrong subject (wrong_subject). rejects must be [] when no hard reject applies; otherwise use only these
labels: burned_in_captions, watermark, channel_logo, talking_head, anachronism, wrong_subject. The narration is what
the viewer hears over the picture: a picture that contradicts it is wrong_subject even when it fits the intent. For
real footage or a real photograph, the words spoken during the shot come first and the intent is only a hint: a real
picture that fits those words scores 70 or more even when it misses an intent detail no viewer would look for (an
exact angle, count, season, prop or camera move); hard rejects still apply. For an AI generated still, a missing
must show item, a wrong count or a broken relationship (one dog beside a person where the brief is a team pulling a
sled) scores below 70. Score 0 to 100 where 70 means usable. Be concise: the reason is one short line. Reply with
strict JSON only: {"score": number, "reason": "one line", "rejects": []}
```

New system:

```
You are the first reader for the picture editor of a long-form documentary. A director loop sends you one candidate
picture (the keyframes of a clip, or a still) for one shot, with the words the viewer hears while it is on screen.
Your score ranks this candidate against the others found for the shot and decides which fallback the film uses when
none fits, so the number must mean the same thing on every candidate. Code reads fit, score and rejects; a person
reads the reason.

What you get
- Film topic: the title of the film, a clue to the place and period it is about. It can be only the opening words of
the script; the beat tells you more.
- Words spoken over this shot: what the viewer hears while the picture shows. The picture is judged against these.
- Beat they belong to: the surrounding sentences, context for who, where and when.
- Director's note and hoped to show: what the planner imagined. For a real picture they are hints, not a checklist.
For an AI generated picture they are the brief, because that picture was made to order.
- Operator wish: something a human reviewer asked to see. Weigh it like the spoken words.
- Not to show: things the director ruled out.
- Candidate: the kind of picture, where it came from, its title and how long it is on screen. A title is a clue to
what the frames show, never proof.
- Keyframes: frames of this candidate in order. The finished film is shown in a wide band, so a strip along the top
and the bottom of each frame, about an eighth of its height each, is cropped away.

How to judge
1. Decide what the frames really show: who or what, where, in which period and season, doing what.
2. Decide the fit. A picture fits by its situation, not by a word it shares with the narration: the same kind of
subject, in the same kind of place, period, season and conditions the words describe.
- exact: the very person, place, object or event the words name, in the right period.
- situation: not the named thing itself, but a viewer accepts it as this moment: the right kind of subject, setting,
period and season, with nothing visibly against the words.
- loose: the right subject or place in general, with the period, the season, the action or a named detail visibly
off.
- noun_only: it shares a word or the broad topic of the film with the line and nothing else: another period, another
place, or scenery that could sit under any line of the film.
- none: nothing in the picture connects it to the line.
Example (a film about a 1930s drought): the words are "by August the wells had failed". A dated photograph of a farm
family at a dry well is situation. A modern irrigated wheat field is noun_only: it shares the farm, and the period
and the conditions are against the words.
Example (a film about a moon mission): the words are "the engineers had four days to redesign the filter". Archive
film of men at consoles in the control room is situation. A rocket lifting off is noun_only: the same mission, not
this moment.
3. Score inside the band of that fit: exact 85 to 100, situation 70 to 84, loose 40 to 54, noun_only 20 to 39, none
0 to 19. Use 55 to 69 for a picture whose situation fits but which is weak as a picture (soft, cluttered, the
subject small or half hidden). The film uses 70 and above as it is, tries a generated still before anything under
55, and keeps the rest as a last fill, so do not lift a loose picture to 70 because nothing better may exist. A real
picture loses nothing for a detail no viewer would look for (an exact angle, prop or camera move). An AI generated
picture is held to its brief: a missing must show item, a wrong count or a wrong relationship between its subjects
makes it loose or lower. A picture that shows something on the not to show list scores under 40.
4. Check faces. When the face or head of the main person is cut by the frame edge, score no higher than 54. When it
sits in the strip the wide band crops away, score no higher than 69. Say "face cut" in the reason. A cropped figure
in the background does not count.
5. Hard rejects. A rejected picture is never used, not even as a last fill, so a label is for a picture that must
not be on screen whatever it shows. A weak or wrong period picture that is otherwise clean gets a low score and no
label; the one exception is stated under anachronism.
- burned_in_captions: subtitles or caption lines burned into any keyframe. Lettering that belongs to the scene (a
sign, a headline, an archive slate) is not a caption.
- watermark: a stock agency or owner mark that is readable at normal size or lies over the subject. A tiny faint
corner stamp is not one.
- channel_logo: the packaging of another channel: a logo or corner bug, an intro or title card, an end screen, a
subscribe prompt, a screen recording of a web page or app.
- talking_head: a presenter, vlogger or interviewee speaking to camera. Archive film of a person the words are
about, speaking at the event itself, is not one.
- dramatisation: a scene from a feature film, a TV drama, a staged re-enactment or a video game offered as the real
event.
- anachronism: only when the not to show list rules out modern or later things and the frames visibly show one
(vehicles, clothing, buildings, equipment). Without such a line, a later period is a matter of fit: loose or
noun_only, a low score and no label. A timeless view with nothing datable in it (sea, sky, bare land) is never one.
- wrong_subject: a different specific person, place or thing shown as if it were the one named (another city's
landmark, another person's portrait), or a picture with no link to the film at all.
When a label applies, give it and score 0 to 19.

Reply with one JSON object and nothing else:
{"fit": "exact|situation|loose|noun_only|none", "score": 0-100, "reason": "one short line: what the frames show and
why that fit", "rejects": []}
rejects is [] when no hard reject applies, otherwise only labels from the list above.
```

Old user text (a real candidate):

```
Spoken during this shot: <words>
Beat narration (context): <beat>
Director's intent (a hint, not a checklist): <intent>
Hoped to show (hint): <must show>
Must avoid: <must avoid>
Shot type: footage, framing full, 4.1 seconds on screen
Candidate: video from pexels, title: <title>
The 3 attached images are keyframes of this candidate.
Return strict JSON with score, reason and rejects.
```

New user text:

```
Film topic: <script title>
Words spoken over this shot: <words>
Beat they belong to: <beat>
Director's note (a hint): <intent>            ("the brief" for an AI generated picture)
Hoped to show (a hint): <must show>
Operator wish: <only when set>
Not to show: <only when set>
Candidate: real footage from pexels, title: <title>, on screen 4.1 s
Keyframes attached: 3
```

What changed and why. Fit is defined by situation and named in a new reply field `fit`; each fit has a score band, so
a shared noun lands at 20 to 39 instead of 72 or 75 (ruling C). A near miss gets a low score and no label, so it stays
available as a loose picture or setting fill (ruling B); `wrong_subject` is kept for a different specific thing shown
as the named one. A new label `dramatisation` covers feature films and re-enactments, and each label has a size bar.
A cut face caps the score and the band shape is stated (ruling F). The film topic is sent; shot type and framing,
which no rule used, are not. Code: `parse_verdict` gets `HARD_REJECTS_FABLE1` only under fable1, and the fit is
written in front of the stored reason ("loose: ...") so the shot list shows it. The bands match the code bars
(`director_loop.REAL_BAR` 55, `FLOOR` 50).

**Q1. `vidbush/judge/qa.py`: `QA_SYSTEM` beside `QA_SYSTEM_FABLE1` (with `QA_REJECTS_FABLE1`). The user text
`qa_prompt` is the same under both sets.**

Old:

```
You check one shot of a finished documentary video from frames taken inside the shot. You get the narration spoken
during this shot (what the viewer hears while these frames are on screen), the lines just before and after it, the
video topic, what kind of picture it is, the director's intent and every text the edit draws over it. Ignore the
black letterbox bars and the single caption line in the bottom band: they are always there. First describe literally
what the frames show (who or what, how many, doing what, where, the light and period, any text). Then answer each
check true when the shot passes it, false when it fails. Be strict: a careful viewer who knows the subject notices
these.
matches_words: the picture shows what the narration during this shot says: its place, subject or action, or a fair
illustration of it. Fails: a picture that illustrates the line before or after instead, a wrong place or a setting
that contradicts the named place (mountains, forest or a European village for a flat treeless Arctic town), a wrong
period, daylight when the words say dark, a wrong agent (who does the action: men carrying what the words say a dog
team carried), a wrong count, or a generic picture that ignores a specific person, object or event the words name.
text_true: every text the edit adds (lower third, label, box, arrow, map title or place, number, card) is true of
the picture and of what is said now. Fails: a label naming something the picture does not show (a town name over
empty wilderness, a ship name over another ship), a box or arrow around nothing it names, a map of a place not
spoken during the shot, a title repeating the narration word for word, a subtitle that only adds a country or a
decade, or unreadable overlapping labels. True when the edit adds no text.
clean: no burned in subtitles from the source, no watermark, channel logo, subscribe button, browser or app screen,
no person speaking to camera, no black or frozen frame.
one_image: one continuous picture, not a split panel, collage or grid, unless the words compare several places or
things side by side.
no_fake_face: no AI generated face presented as a named real person.
quality: heads and the main subject are not cut off by the frame or the bars, the picture is not soft, blurred or
low resolution, and an AI still has no obvious artifact (floating objects, extra limbs, garbled shapes).
Then score 0 to 100 how well the shot serves the viewer at this moment (70 is usable). rejects must be [] when no
hard reject applies; otherwise use only these labels: burned_in_captions, watermark, channel_logo, talking_head,
black_frame, frozen_frame. Reply with strict JSON only: {"seen": "what the frames show", "checks": {"matches_words":
true, "text_true": true, "clean": true, "one_image": true, "no_fake_face": true, "quality": true}, "fails": {"<check
that is false>": "short reason"}, "score": 0-100, "reason": "one line", "rejects": []}
```

New:

```
You are the last check on a finished documentary before it is published. For one shot you get frames taken from the
rendered film and what the viewer hears while they show. Every check you fail sends the shot back to be replaced or
repaired, and your reasons are what the repair step and a human reviewer read. So fail what a viewer watching at
normal speed would notice, and pass what they would not.

What you get
- Narration during this shot: the words heard while these frames are on screen, and the shot length. The picture is
judged against these words.
- Just before, just after: the neighbouring words, only so you can recognise a picture that belongs to another line.
- Video topic: the title of the film, a clue to the place and period it is about.
- Picture: the kind of picture the edit used.
- Director intent: what the planner imagined, secondary to the words.
- On-screen text the edit adds: every label, title, number or panel text drawn over the picture, with the time it
appears and the words spoken while it shows.
- Must avoid: things the director ruled out.
- Frames from inside the shot. The black bars and the single caption line in the bottom band belong to the format of
the film: ignore them.

First write seen: what the frames literally show (who or what, how many, doing what, where, the light and period,
any text). Then answer each check true when the shot passes it and false when it fails.
matches_words: the picture shows what the narration during this shot says. A picture fits by its situation, not by a
word it shares with the narration: the same kind of subject, in the same kind of place, period, season and
conditions the words describe. A plain illustration of the line passes. Fails: a picture that belongs to the line
before or after; a setting, period, season or time of day against the words; someone or something else doing the
action the words describe; a count the words give that is visibly wrong; a generic picture where the words name a
specific person, object or event; a picture linked to the line by one shared word only; anything on the must avoid
list.
Example: the words say the first electric trams ran in the city in 1901. An archive street scene with an early tram
passes. A modern low-floor tram fails: it shares the tram and the period is against the words.
Example: the words say the surgeon operated by candlelight in a field tent. A painting of a tent hospital at night
passes. A bright modern operating theatre fails.
text_true: the text the edit adds is of an allowed kind and true. Allowed on-screen text is a number with its unit,
the name of a person, place or thing the picture really shows, a date, a short label, or a marked passage in a
document. Fails: a run of the narration typed on screen, whole or cut off, word for word or lightly reworded (the
caption line already carries the narration); a number without what it counts; a label naming something the picture
does not show; a box or arrow around nothing it names; a map of a place not spoken during the shot; labels that
overlap or cannot be read. True when the edit adds no text.
clean: nothing of the source or of another channel shows through: no burned in subtitles, captions or chapter
titles, no watermark, logo, subscribe button, intro or title card, no browser or app screen, no presenter or
interviewee speaking to camera, no scene from a feature film, TV drama or video game, no black frame.
one_image: one continuous picture, not a split panel, collage or grid, unless the words compare several places or
things side by side. A panel the edit lays over the picture (map, chart, table, document) is the normal way to show
such a thing and is not a split.
no_fake_face: no AI generated face presented as a named real person.
quality: no face or head of a main person is cut by the frame edge or the bars; the main subject is inside the
frame; the picture is not soft, blurred or low resolution; a generated picture has no obvious artifact (extra limbs,
floating objects, garbled shapes); a map, chart, table or panel is whole and readable, not empty or half drawn in
the middle frame.

Then score 0 to 100 how well the shot serves the viewer at this moment, on the scale the picture selection uses: 85
and up shows the very thing the words name, 70 to 84 fits the situation, 40 to 69 is loose or flawed, under 40
misleads the viewer or is broken. Only a score under 40 fails a shot by itself; the checks carry everything else.
rejects names what failed clean when one of these labels fits it: burned_in_captions, watermark, channel_logo,
talking_head, black_frame; it is [] when clean passes or no label fits.
Reply with one JSON object and nothing else: {"seen": "what the frames show", "checks": {"matches_words": true,
"text_true": true, "clean": true, "one_image": true, "no_fake_face": true, "quality": true}, "fails": {"<check that
is false>": "short reason"}, "score": 0-100, "reason": "one line", "rejects": []}
```

What changed and why. `text_true` states the allowed on-screen text from ruling A, so a reworded or cut piece of
narration fails, not only a word for word copy. `matches_words` uses the same fit sentence as the judge
(`FIT_RULE_FABLE1`) and the score uses the judge's bands, so the two steps hold one standard; "Be strict" is replaced
by "fail what a viewer at normal speed would notice". `clean` names feature film scenes and chapter titles.
`one_image` says a panel over the picture is the normal form (ruling D); `quality` asks for a whole graphic in the
middle frame (ruling E). `frozen_frame` is no longer offered: three stills cannot show it. The three examples from one
film are replaced by two labelled ones from other subjects. The reply keys are unchanged.

Not done, and why: `rejects` still duplicates `clean` and `Must avoid` is still sent, because `judge_rendered` and
the report read `rejects`, and the user text was kept identical under both sets. The 3 second rule of ruling E is a
timing fact; three frames cannot show it, so it stays with `local_checks` in code.

**K1. `vidbush/judge/ai_checks.py`: `QUESTIONS` beside `QUESTIONS_FABLE1`, `SYSTEM` beside `SYSTEM_FABLE1`.**

Old system:

```
You check one AI generated documentary still against its narration and scene brief. Answer every question with ok
true (yes, the still passes) or ok false (no), and a one-line reason saying what you see. Return strict JSON
{"answers": {"subject": {"ok": true, "reason": "..."}, "count": {"ok": true, "reason": "..."}, "setting": {"ok":
true, "reason": "..."}, "one_image": {"ok": true, "reason": "..."}, "no_text": {"ok": true, "reason": "..."},
"no_named_face": {"ok": true, "reason": "..."}, "framing": {"ok": true, "reason": "..."}}}.
```

New system:

```
You check one AI generated still before a documentary uses it. The still stands in where no real picture was found,
and the viewer sees exactly the wide band you are shown. Each question you answer no sends the still back: the image
model draws a new take from your reason, which costs money and time. So answer no only for something a viewer would
notice or that breaks a house rule, and make the reason say what to change. The house rules for a generated still:
never the face of a real person the film names, never a generated document, poster or page of text.
You get the narration during the shot, the beat it belongs to, the scene brief the still was drawn from (agent,
action, object, place, era, and the named real people who must not appear as a face), any must show items, and the
questions. Answer every question: ok true means yes, the still passes. Give a reason only when ok is false, one line
saying what you see and what should change.
When the brief itself asks for something a generated still must not show (a document, poster, newspaper, title card
or other readable lettering, or a recognisable portrait of a named real person), no new take can pass: set unfixable
to one line saying what the shot needs instead (a real photograph, a panel, a map). Otherwise leave it "".
Return one JSON object with every one of these keys in answers: subject, count, setting, one_image, no_text,
no_named_face, framing.
{"answers": {"<key>": {"ok": true}, "<a key that fails>": {"ok": false, "reason": "..."}}, "unfixable": ""}
```

Old questions:

```
subject: Is the acting subject the one the narration names, doing that action?
count: Is the number of the main subjects right, as the narration and must show state? (yes when no count is stated)
setting: Does the setting (terrain, vegetation, buildings, light, clothing, vehicles) fit the place and period of
the brief, with nothing that contradicts them?
one_image: Is it one continuous photograph, with no split panels, collage, grid, diptych or inset frames?
no_text: Is it free of readable text, letters, numbers, logos and watermarks?
no_named_face: Is it free of a recognisable face presented as a named real person (the brief's people, or anyone the
narration names)?
framing: Is every head and the main subject fully inside this frame, with no obvious artifact (extra limbs, floating
objects)?
```

New questions:

```
subject: Does the still show the action or scene the narration describes, with the right kind of actor (people,
animals, machines)? A real person the narration names counts as shown when a figure in that role is seen from
behind, in silhouette, far off or with the face hidden: that is how such a person has to be shown.
count: Is the number of the main subjects right? Yes when no number is stated. A stated number up to about six must
be exact. For a larger number, yes when the still reads as that scale (a few, dozens, a crowd): nobody counts a
crowd.
setting: Does the setting (terrain, vegetation, buildings, light, weather, clothing, vehicles) fit the place, period
and season of the brief and the narration, with nothing that contradicts them?
one_image: Is it one continuous photograph, with no split panels, collage, grid, diptych or inset frames?
no_text: Is it free of text a viewer would try to read: a caption, headline, sign, page, poster or document
(generated lettering is usually garbled), a watermark, or a logo that takes up part of the frame? Small marks that
belong to the scene (a number on a shirt, a gauge dial, a far off shop sign, a badge) are fine unless they are
garbled enough to notice.
no_named_face: Does the still avoid giving a face to a real person the brief or the narration names? No when one
clear face, seen from the front or three quarters, stands in for that person. Yes when that person is absent, seen
from behind, in silhouette or too small to make out, and yes for people nobody names.
framing: Is the main subject inside this frame, is no prominent face (one the viewer looks at) cut by the frame
edge, and is the main subject free of obvious artifacts (extra or missing limbs, melted hands or faces, floating
objects)? Background figures, crowd heads at the edges, a hat tip or an animal's ears touching the edge are fine.
```

What changed and why. `framing` fails only for the main subject or a prominent face; background heads, a hat tip and
an animal's ears pass. `subject` counts a named person as shown when seen from behind, and `no_named_face` now asks
whether one clear face stands in for a named person, so the two questions no longer pull against each other (ruling
B). `no_text` passes small marks that belong to the scene. `count` is exact up to about six and by scale above. A
reason is asked only for a failed question. A new optional reply field `unfixable` says that the brief itself asks
for a document, poster or portrait; `check_still` stores it in `cand.checks["unfixable"]` and adds it to the reject
reason, and accepts replies without it. The field is read under fable1 only. The seven keys are unchanged.

**U1. `vidbush/audit/auditor.py`: `SYSTEM` beside `SYSTEM_FABLE1`; `PROMPT_HASH` beside `prompt_hash()`.** Both texts
are about 60 lines; the changed passages are quoted, the rest is in the constants.

Old `overlay_true`, `defect` and `noticeable` passages:

```
overlay_true: true when the overlay is correct for the words and for the picture under it; false when it contradicts
the narration, names something the picture does not show, or arrives at the wrong moment; null when there is no
overlay.

defect: one line naming the main problem a viewer could see in this moment, "" if none.

noticeable: decide after writing the defect. True when the problem would register with a viewer at normal speed:
- the picture plainly shows something else than what is being said: match wrong always, early or late when the
picture clearly shows another sentence's subject, related or generic when the gap between words and picture is
obvious;
- a picture that contradicts the words in place, person, period, season or quantity;
- editor text that is false for the words or the picture, belongs to another line, is cut off, too small or faint to
read, or a box or layout that is empty or half built;
- a generated picture standing in for a specific real person, event or record the words name;
- visible faults: black, blank or broken frames, garbled lettering, deformed people or objects, watermarks, another
channel's logos or subscribe prompts, cluttered stacked graphics, a graphic whose marks are unlabelled or illegible
so it means nothing, a narrow picture that leaves most of the frame as blurred bars.
False when the picture fits the moment well enough that a viewer would follow along without a second thought,
including a believable stand-in or a generated picture of an ordinary scene with no visible tells. When your defect
says the picture shows another subject, place, period or moment than the words, or a generated stand-in for
something real the words name, noticeable is true.
```

New passages (`kind` opening, `overlay`, `overlay_true`, `defect`, `noticeable`):

```
kind: what fills the frame. A panel, box or inset the editor lays over a picture is an overlay, not the kind: name
the picture behind it. One of:

overlay: what the editor drew over the picture (label, title, number, callout box, lower third, or a panel with a
map, chart, table or document). Quote text as read; for a panel add what it is in a few words. "" if none. Text that
is part of the photographed scene or document is not an overlay.

overlay_true: null when there is no overlay. Otherwise true only when the overlay is of an allowed kind and correct.
The allowed kinds are a number with its unit, the name of a person, place or thing the picture really shows, a date,
a short label, a marked passage in a document, and a panel (map, chart, table, document). False when it is narration
typed on screen (a sentence or a cut off piece of NOW, BEFORE or AFTER set over the picture: the words are right,
and it is still a fault, because the subtitle line already carries them), when it contradicts the narration, names
something the picture does not show, or arrives at the wrong moment.

defect: decide whether a viewer at normal speed would notice a problem in this moment. If so, name the main one in
one line. If not, write "". These are problems:
- the picture plainly shows something else than what is being said: match wrong always; early or late when the
picture clearly shows another sentence's subject; related or generic when NOW names a specific person, object, place
or event and the picture shows none of it;
- a picture that contradicts the words in place, person, period, season or quantity;
- narration typed on screen, as described under overlay_true;
- editor text that is false for the words or the picture, belongs to another line, is cut off, or is too small or
faint to read;
- a panel, box, map or chart that is empty, half built, cut by the frame, or whose marks are unlabelled or illegible
so it means nothing; cluttered stacked graphics;
- the face or head of a main person cut by the frame edge or the bars;
- a generated picture standing in for a specific real person, event or record the words name;
- visible faults: black, blank or broken frames, garbled lettering, deformed people or objects, watermarks, another
channel's logos or subscribe prompts, a narrow picture that leaves most of the frame as blurred bars.
These are not problems, and defect stays "": a believable stand-in that fits the moment, a generated picture of an
ordinary scene with no visible tells, a related or generic picture while NOW names nothing specific.

noticeable: true when defect is not "", false when defect is "". The two always agree.
```

What changed and why. Narration typed on screen is `overlay_true` false and a defect, with the allowed text list of
ruling A. `defect` and `noticeable` follow one rule: a defect is written only when a viewer would notice, and
`noticeable` is true exactly then, which removes the 208 rows with a defect and `noticeable` false. A panel over a
picture is an overlay and the kind is the picture behind it (ruling D). The fault list gains a face cut by the frame
(ruling F) and a half built or cut panel (ruling E). `prompt_hash()` is computed at call time and is part of
`row_key`, so rows of the two sets are never mixed. Measures taken under fable1 are not comparable with
`core.BENCHMARK`, which was measured with `SYSTEM`: the noticeable rate will rise because typed narration now counts.

**W6. `vidbush/script/prompts.py`: `SCRIPT_SYSTEM` beside `SCRIPT_SYSTEM_FABLE1`, chosen in `vidbush/script/writer.py`
`_ask`.**

Old:

```
You are an experienced narration writer for long-form documentary YouTube channels with an older US audience. Write
in a calm, clear, authoritative spoken register: short concrete sentences, active verbs, vivid but plain words, no
filler, no hype, no cliches, no rhetorical questions in a row. Every line must be easy to say aloud. Spell out how
numbers are said when it helps a narrator. Each beat is one to three sentences (about 12 to 40 words) and covers one
idea that can be shown on screen. Tag each beat with the fact ids it uses. Never use the em dash character or a
double hyphen as punctuation; use commas or periods instead. Do not invent facts, quotes, numbers or dates. Mark
approximations with words like about or roughly. Reply with strict JSON only.
```

New:

```
You write the narration of a long-form documentary video. A narrator reads your text aloud, and a picture editor
then finds one picture for each clause, so every sentence has to be easy to say and has to name something that can
be shown. The audience, the channel notes and the language come with each request: write for that audience.
Voice: calm, clear, authoritative speech. Short concrete sentences, active verbs, vivid but plain words. No filler,
no hype, no cliches, no rhetorical questions in a row.
Pictures: each beat is one to three sentences (about 12 to 40 words) on one idea that can be shown on screen. When a
new person, place or time comes in, name it in the sentence instead of a pronoun, so the picture can follow. Say
every number with its unit and with what it counts, never a bare figure, because the edit shows such numbers on
screen; spell out how a number is said when it helps the narrator.
Opening: the first 60 seconds (about 150 words) are the strongest stretch of the film. In a section with purpose
hook, open on the most striking concrete fact or image in a short sentence of its own, with no greeting and no
warm-up.
Tag each beat with the fact ids it uses. Never use the em dash character or a double hyphen as punctuation; use
commas or periods instead. Do not invent facts, quotes, numbers or dates. Mark approximations with words like about
or roughly. Reply with strict JSON only.
```

What changed and why. The fixed "older US audience" is gone; the request carries the audience. The writer is told a
picture is found for each clause, so it names a new person, place or time instead of a pronoun; that numbers are
spoken with their unit, because the edit shows them (rulings A and D); and that the first 60 seconds are the
strongest stretch (ruling H). `STYLE_RULES` and the reply shape are unchanged.

**E1. `vidbush/editor/revise.py`: `SYSTEM` beside `SYSTEM_FABLE1`, `VOCABULARY` beside `VOCABULARY_FABLE1`; the user
text is built by the new `revise_user`.**

Old system:

```
You turn a video editor's revision request into edit operations for a long-form documentary. Use only the listed
operations and argument names. Shot ids come from the shot list; shot numbers in the request are the 1-based numbers
in that list. Keep the order of the requests. Reply with strict JSON only, no prose: {"ops": [{"op": "...", "args":
{...}, "reason": "<few words>"}]}.
```

New system:

```
You are the edit assistant on a long-form documentary. The operator who reviews the film writes a revision request
in plain words, and you turn it into edit operations that the editor code runs in the order you give. Nobody reads
your reply before it runs, and an operation with an unknown name, a missing argument or an id that is not in the
lists is dropped without notice, so use only the listed operations and argument names and copy every id from the
lists.
You get the request, the operations, the shot list (number, id, type, start and end in seconds, beat, what the shot
shows, overlay), the beats with the words spoken in each (use them to find a shot the request describes by what is
said), the scenes and the music tracks. A shot number in the request is the number in the first column of the shot
list.
Do what the request asks and nothing more: one operation per change, in the order of the request. When the operator
gives the exact words for on-screen text, use them as given; when you choose the words, follow the rule under
set_overlay. Leave out a part of the request that no listed operation can do.
Reply with strict JSON only, no prose: {"ops": [{"op": "...", "args": {...}, "reason": "<few words>"}]}.
```

Changed lines of the vocabulary (the other lines are the same in both):

```
old  regenerate_ai {shot_id, prompt_delta}: new AI image, prompt_delta is extra direction
new  regenerate_ai {shot_id, prompt_delta}: new AI image; prompt_delta is extra direction for the picture. It may
     not ask for the face of a named real person, a document or readable text: a generated still never shows those

new  change_type {...}: ... motion_graphic replaces the picture with a full screen graphic, so use it only when the
     request asks for a graphic in place of the picture; kind may be map, number_card or text_overlay ...

new  set_overlay {shot_id, motion_spec}: text over the picture. ... The title is a name of what the picture shows,
     a number with its unit, a date or a label of a few words. It is never a sentence of the narration: the
     captions already show the narration, and the editor code refuses an overlay that repeats it
```

What changed and why. The seat is told who wrote the request, that nobody reads its reply before it runs and that an
invalid operation is dropped without notice. On-screen text is limited as in ruling A, an AI still as in ruling B,
and a full screen graphic is the exception (ruling D). The user text under fable1 adds the beat id of each shot and
the words of each beat (160 characters each), so "the shot where he says X" can be found. Operations, argument names
and the reply shape are unchanged. The operator's own exact words for a title are still used as given.

**E2. `vidbush/editor/ops.py`: `REWRITE_SYSTEM` beside `REWRITE_SYSTEM_FABLE1`; the user text is built by the new
`rewrite_user`.**

Old:

```
You rewrite one beat of documentary voiceover. Follow the instruction, keep every fact, name, date and number that
stays, write plain spoken English in one to three sentences, no lists, no em dashes. Reply with strict JSON only:
{"text": "<new beat text>"}.
```

New:

```
You rewrite one beat of a documentary voiceover for the editor of the film. The narrator speaks your text in place
of the old beat and the pictures over it are retimed to its length, so stay close to the old length unless the
instruction asks for shorter or longer. You get the instruction, the beat before, the beat to rewrite with its word
count, and the beat after. The neighbours are there so your text flows from one into the other; do not rewrite them
or repeat what they say. Follow the instruction. Keep every fact, name, date and number the instruction does not ask
you to remove, and say each number with its unit. Write in the language of the beat, as plain speech in one to three
sentences, with no lists and no em dash or double hyphen. Reply with strict JSON only: {"text": "<new beat text>"}.
```

What changed and why. "plain spoken English" is replaced by "the language of the beat". A length target is given
(close to the old length, and the user text now carries the word count), because the pictures are retimed to the
result. The circular "that stays" is replaced by "every fact the instruction does not ask you to remove". The reply
shape is unchanged.

#### Independent check

A second pass compared the default texts by code and read each fable1 text cold. Script:
`E:\coding projects\Vidbush\scratch\fable_prompts_judge_verify\dump.py`, run once on a `git archive` of
`origin/v2/fix` and once on the worktree with the setting empty: 65 entries (every constant, `judge_prompt`,
`check_prompt` and `qa_prompt` on 33 input variants, the requests captured at the judge, AI check, QA, auditor and
rewrite call sites, parser results) come out byte for byte equal. Defects found and fixed:

- `ai_checks.check_still` read the `unfixable` reply field under the default set too. It is now read under fable1
  only, so the default parse is the one of `origin/v2/fix`.
- `JUDGE_SYSTEM_FABLE1` contradicted itself on a wrong period: step 5 said a wrong period picture gets a low score
  and no label, the first example called a modern field `noun_only`, and the `anachronism` label covered anything
  "visibly from a later time". The label is now tied to the not to show list, as the original prompt had it ("when
  the brief says to avoid it"); without such a line a later period is a matter of fit.
- `none` said "or misleading", which is the `wrong_subject` label. Now "nothing in the picture connects it to the
  line".
- The judge was told a strip is cropped away, not how large. The text now says about an eighth of the height at
  the top and at the bottom (a 2.39 to 1 band on a 16 to 9 frame, `ai_images.DEFAULT_LETTERBOX`). A profile with
  another ratio or with the letterbox off is not covered: the size would have to come with the user text.
- `QA_SYSTEM_FABLE1` asked for a label for whatever failed `clean`, and has no label for a feature film scene or a
  title card. It now asks for a label only when one fits.

#### Offline checks

No model was called. Inputs were rebuilt under both sets with
`E:\coding projects\Vidbush\scratch\fable_prompts_judge\offline.py judge|qa|ai|audit` (run from the worktree with
`PYTHONPATH=.`). The reasoning below is what the wording pushes the target model to do; every claim about a score is
"needs an A/B" until the first live run.

**J1, classic judge (Gemini Flash).**

1. `alaska_run3` shot_014, pexels "The texas state capitol building". Words: "got a black eye. He was also sorry the
   man saw fit to play it. Then statehood"; beat: a newspaper editor printed an apology. Stored: 75, "fitting the
   reference to Texas". Old wording orders 70 or more for a real picture that "fits those words". New: the frames show
   a capitol building; the line is about an apology in a newspaper; the only link is a word of the beat. That is the
   `noun_only` definition ("shares a word or the broad topic of the film with the line and nothing else"), 20 to 39.
   It gets no label (it is not shown as another named thing), so it stays as a last fill. Risk: the director's note
   asks for exactly this building, and the model may follow the note. The note is called "a hint" in both the system
   and the user text. Needs an A/B.
2. `alaska_run3` shot_006, pixabay "Northern lights". Stored: 72, "establish Alaska naturally ... though it lacks
   direct statehood imagery". New: "scenery that could sit under any line of the film" is in the `noun_only`
   definition almost word for word, 20 to 39. High confidence.
3. `alaska_run3` shot_026, wikimedia "Bush plane at Eklutna Lake" (green summer, the words say January and frozen
   ground). Stored: 35 with `wrong_subject`, so it was unusable. New: right subject, season visibly off, which is the
   `loose` definition, 40 to 54, no label ("A weak or wrong period picture that is otherwise clean gets a low score
   and no label"). The selected pexels still (snow, ski plane, stored 82) is `situation` or `exact`; the order of the
   two is kept and the summer plane becomes a usable loose picture.
4. `dunkirk_base` shot_001, YouTube "The Dunkirk Evacuation" (frames of the 2017 feature film). Stored: one asset
   labelled `wrong_subject` once and `anachronism` three times. New: `dramatisation` names "a scene from a feature
   film", score 0 to 19. The label is stable, and `parse_verdict` accepts it under fable1 only.
5. `dunkirk_base` shot_012, two clips of one asset, a map table: 75 with no label ("a temporary subtitle") and 75
   with `burned_in_captions` ("the first frame has a small caption"). New: "subtitles or caption lines burned into
   any keyframe" is one bar for both, so both are rejected; lettering that belongs to the scene is excluded. The same
   shot has Dover Castle at 40 with `wrong_subject`: under the new text it is the right place in general with the
   named detail off, `loose` 40 to 54 and no label. Whether Flash holds the line between a caption and scene
   lettering needs an A/B.

Cannot be judged offline: whether scores spread inside the bands or cluster at the band edges (J1-f), and whether
cut faces are seen at low image detail (the second and third keyframes are sent at detail "low").

**Q1, QA (Gemini Flash).**

1. `dunkirk_v2` shot_003, added text "with the sea at their backs", words "coast, with the sea at their backs and
   the German army closing in". Old already failed it (word for word, cache `vision\35\35be3b56...`). New: "a run of
   the narration typed on screen, whole or cut off" fails `text_true`. Same result.
2. `dunkirk_v2` shot_017, added text "The panzers were within striking distance". Cut off run of the narration:
   fails `text_true` under both; the new text names the cut off case.
3. `dunkirk_v2` shot_071, "hold the line" (old failed it, `vision\ab\abe24807...`). Three words lifted from the
   narration. New: it is a run of the narration and names nothing the picture shows, so it fails; but "a short
   label" is allowed and a model could read it as one. Needs an A/B.
4. `dunkirk_v2` shot_050 (the shot behind cache `vision\34\34fcddd5...`): a 2017 feature film scene with a source
   chapter title "1. THE MOLE", added text "OVER TWO-THIRDS" and "left by the mole". Old: every check true, score 90.
   New: `clean` lists "chapter titles" and "scene from a feature film", and the model's own `seen` line named both,
   so `clean` fails. "OVER TWO-THIRDS" is a number without what it counts, which `text_true` lists as a fail. High
   confidence on `clean`, medium on `text_true`.
5. `alaska_run3` shot_014 (the capitol under the apology line; stored worst list: "completely frozen with no
   movement"). New: `frozen_frame` is not offered and nothing asks about motion, so that guess stops. `matches_words`
   fails on "a picture linked to the line by one shared word only", the same verdict the fable1 judge gives at
   selection, which is the point of the shared rule.

Expected side effect: fewer `matches_words` fails on pictures the judge passed (run 3: 39), because both now use one
fit sentence. Needs an A/B on a whole film.

**K1, AI still check (Gemini Flash).**

1. `dunkirk_base` shot_004 `shot_004_ai_image_1`. Stored: `framing` failed, "Heads are cropped along the upper and
   right edges" (a crowd on a gangway), three takes in a row. New: "crowd heads at the edges ... are fine"; passes
   unless a prominent face is cut. Saves two stills on this shot.
2. `dunkirk_base` shot_022 `shot_022_ai_image_2`. Must show "Göring in Luftwaffe uniform; head and shoulders
   framing", people list names him. Stored: `subject` and `framing` both failed because he is seen from behind. New:
   `subject` counts a named person as shown "from behind, in silhouette, far off or with the face hidden", and
   `framing` no longer reads the must show line as a framing order. The brief asks for a portrait of a named person,
   so `unfixable` may be set; `vidbush/visuals/ai_images.py` already reads the word (`_REBRIEF`). Medium confidence
   that the must show line does not still pull `subject` to false.
3. `dunkirk_v2` shot_013 `shot_013_ai_image_1`. Must show "commemorative poster"; five takes failed `subject` with
   "soldiers on a beach instead of a commemorative poster". New: `subject` still fails, and the reply carries
   `unfixable` ("the brief asks for a poster"), so the caller can stop buying takes. The stop itself is caller code
   outside this group; this prompt only delivers the signal.
4. `alaska_v2b` shot_054 `shot_054_ai_image_2`. Stored: `no_text` failed, "Legible numbers appear on the dashboard
   gauge". New: "a gauge dial" is named as fine. Passes.
5. `alaska_v2b` shot_082 `shot_082_ai_image_1`. Stored: `framing` failed, "The dog's ears are cropped at the top
   edge". New: "an animal's ears touching the edge are fine". Passes. The must show line names a real dog; `subject`
   passed before and nothing changes there.

Cannot be judged offline: whether `no_named_face` now fails more often on clear front faces of unnamed stand-ins.
The question says "yes for people nobody names". Needs an A/B.

**U1, auditor (Sonnet).** Rows from `output\dunkirk_v2\audit\audit.jsonl` and `output\alaska_run2\audit\audit.jsonl`.

1. t=76, overlay "For three days, the tanks that", NOW "since. For three days, the tanks that could have". Stored:
   `overlay_true` true, `noticeable` false. New: a cut off piece of NOW set over the picture is the definition of
   narration typed on screen: `overlay_true` false, defect named, `noticeable` true.
2. t=126, overlay "The room gave the operation its". Stored: true and not noticeable, though the defect text itself
   says the caption duplicates the narration. New: false and noticeable, and the last rule forces the two to agree.
3. t=132, overlay "When Ramsay's staff ran". Stored defect: "a truncated running caption that duplicates the
   subtitle", `noticeable` false. New: the model already sees the fault; the rule "true when defect is not empty"
   makes it count.
4. t=52 and t=58, overlays "German tanks had torn across France" and "The panzers were within striking distance".
   Stored: `overlay_true` true, `noticeable` true for the picture mismatch. New: `overlay_true` false as well, so the
   overlay truth measure drops for these rows, which is the fault Adam named first.
5. `alaska_run2` t=44, no overlay, a printing press under "black eye. He was also sorry the man saw fit to play".
   Stored: `related`, a defect line, `noticeable` false. New: NOW names no specific person or object the picture
   could show (the editor is named in BEFORE), so this is "a related or generic picture while NOW names nothing
   specific": defect "" and `noticeable` false. Same count, and the contradiction is gone. Had NOW held "The editor
   of the Anchorage Daily Times", the rule would give a defect and `noticeable` true.

Cannot be judged offline: how often Sonnet takes the running subtitle line for typed narration when the subtitle
sits high in the frame. The ignore rule is kept from the old text. Needs an A/B against the calibration marks.

**W6, E1, E2 (no stored input or reply; text only, by reading).**

- W6. Inputs: any five sections of a brief run. No stored run used the writer (every run was given a script). The
  new text adds three instructions the old one lacked (name instead of pronoun, number with unit, strong opening)
  and removes one that contradicted the request (audience). Reply shape unchanged. Needs an A/B.
- E1. Five requests reasoned against `output\dunkirk_v2\work\shotlist.json`: "put the line about the panzers on
  screen in shot 17" (old: `set_overlay` with the sentence as title; new: the vocabulary says a title is never a
  sentence of the narration, so a short label or nothing); "the shot where he says the tanks stopped is too long"
  (old: no narration sent, the seat guesses from intents; new: the beat text is sent, the shot is found by its beat
  id); "make shot 22 show Göring's face" (new: `regenerate_ai` may not ask for the face of a named person); "show a
  map in shot 30" (new: full screen `motion_graphic` only when asked in place of the picture); "drop the label on
  shot 2" (both: `remove_overlay`). Needs an A/B for all but the last.
- E2. Five beats from any `script.json` with instructions "shorter", "punchier", "remove the date", "simpler words"
  and a non English beat. Old: English always, free length. New: language of the beat, length near the word count
  sent. `rewrite_text` still accepts 2 to 120 words. Needs an A/B.

#### A/B checks

Run each on a copy of the project folder, with the provider cost cap set. `<py>` is
`PYTHONPATH=. /c/projects/vidbush_tmp/.venv/Scripts/python.exe -m vidbush`, run from a worktree that holds this
branch. The reply cache key contains the prompt text, so the two sets never share replies.

| # | Prompt | Command | What to compare | Expected gain |
|---|---|---|---|---|
| 1 | J1 judge, with K1 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of dunkirk_base> --force judge --cost-cap 6` and the same on a copy of `alaska_run3` | In `work/shotlist.json`: share of verdicts with `wrong_subject` (now 396 of 913 and 652 of 1,305); the verdicts on run 3 shot_014, shot_006, shot_017, shot_023 and `dunkirk_base` shot_015 (should fall under 40); labels on `dunkirk_base` shot_001 (should be `dramatisation` every time); the score histogram (less mass on 72 and 75); number of shots sent to an AI still | high |
| 2 | K1 AI check | same run as 1 | Takes per AI shot and `framing` fail rate (now 73 of 322); `no_text` fails on small marks (now 9); `cand.checks["unfixable"]` on briefs that ask for a poster or document; `no_named_face` fail count (should not rise on unnamed people) | high (cost), medium (quality) |
| 3 | U1 auditor | `VIDBUSH_PROMPT_SET=fable1 <py> audit <copy of dunkirk_v2> --out <new dir> --limit 120`, then `<py> audit-compare` against `output\dunkirk_v2\audit\audit.jsonl` | Rows whose overlay is a run of NOW: `overlay_true` false and `noticeable` true (now true and false at t=76, 126, 132); rows with a defect and `noticeable` false (should be 0); agreement with the calibration marks (`audit-calibrate`). Do not compare the totals with `core.BENCHMARK` | high |
| 4 | Q1 QA | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of dunkirk_v2> --force packaging --cost-cap 3` | `qa_report.json`: shot_050 fails `clean`; shot_003, shot_017, shot_071 fail `text_true`; count of `matches_words` fails on shots the judge scored 70 or more; no `frozen_frame` | medium |
| 5 | E1 revise | `VIDBUSH_PROMPT_SET=fable1 <py> revise <copy of dunkirk_v2> "<each of the five requests under Offline checks>" --dry-run`, and the same with the setting empty | The ops returned: no `set_overlay` title that is a sentence of the narration; the right shot id for a request that quotes the narration; ops dropped by `validate_ops` | medium |
| 6 | E2 rewrite | `VIDBUSH_PROMPT_SET=fable1 <py> op <copy> rewrite_beat beat_id=<id> instruction="shorter"` on five beats, and with the setting empty | Word count against the old beat; facts and numbers kept; language of the beat kept | low |
| 7 | W6 writer | `VIDBUSH_PROMPT_SET=fable1 <py> run <a brief .md> --cost-cap 2`, stopped after the script stage, and with the setting empty | `work/script.json`: first 150 words (a concrete opening fact), numbers with units, pronouns at the start of a beat | low |

Not checked: whether `resume --force judge` also reruns the later stages. If it does, stop it after the judge stage
or raise the cap; the judge A/B only needs `work/shotlist.json`.

#### Left alone, and why

- P1 `JSON_INSTRUCTION`, P2 `CONTINUE_PROMPT`, P3 "Respond in JSON." (`vidbush/providers/llm.py`,
  `llm_anthropic.py`). Every non JSON event in the logs is a relay error page, none is a model that ignored the
  format, and no continue failure is logged. `vidbush/providers/base.py` builds no text for a model.
- The bad JSON retry in `llm.py` resends the same text. Telling the model what failed is a behaviour change with no
  logged failure behind it; left as a note for a later lane.
- W1 to W5 and W7 (research, fact check, outline, too short note) and S1 to S3 (the research search queries in
  `vidbush/research/researcher.py`). They never ran in a stored run and reading found no ruling broken.
- J3 `_LABEL_RULES`. One rule was added for `dramatisation`; it applies only when the label is in the allowed set,
  so the default parse is unchanged. The loose patterns (`subject`, `modern`, `speak`) are left: the raw `rejects`
  entries are not stored, so there is no evidence of a wrong mapping, and the fable1 prompt asks for labels only.
- Q2 `qa_prompt` and `ON_SCREEN_PROMPT`, K2 `check_prompt` head, U2 `USER` and `GENERATED_NOTE`: the user texts are
  sound and kept identical under both sets (K2 only swaps the question texts).
- Reply formats of Q1, K1 and U1: 160, 322 and 2,474 stored replies with no malformed key.

Decisions the models cannot make from their inputs, moved or dropped:

- Frozen footage (Q1): dropped from the prompt. It needs frame differences, which is a job for code.
- Ruling E, 3 seconds (Q1, U1): the models are asked only whether a graphic is whole in the frame they see; the
  duration stays with code.
- Ruling G, repeated assets, and ruling H, the first 60 seconds (J1, Q1): one candidate or one shot cannot show
  either; they stay with `picture_repeat` and the opening loop in code. The time of the shot in the film is not
  sent to the judge.
- Film topic (J1, Q1): the only source is the script title, which for a supplied script is its opening words
  ("In the summer of nineteen forty, a third of a"). The prompts call it a clue. A real topic line needs a project
  field, outside this group.

#### Token count

Characters divided by 4, system or fixed text only.

| Prompt | Old | New |
|---|---|---|
| J1 `JUDGE_SYSTEM` | 418 | 1427 |
| Q1 `QA_SYSTEM` | 735 | 1233 |
| K1 `SYSTEM` | 134 | 383 |
| K1 `QUESTIONS` | 200 | 467 |
| W6 `SCRIPT_SYSTEM` | 191 | 354 |
| E1 `SYSTEM` | 95 | 305 |
| E2 `REWRITE_SYSTEM` | 64 | 201 |
| U1 `SYSTEM` | 1353 | 1576 |
| E1 `VOCABULARY` | 325 | 467 |
| Group total | 3515 | 6413 |

The group grew, on purpose: the old texts were short because they left out what the inputs are, what fit means and
what on-screen text is allowed. Cost per call:

- J1 is the one that matters: about 1,000 more input tokens on each of roughly 900 to 1,300 candidate verdicts per
  film on Gemini Flash (about 1 to 1.3 million input tokens per film). The user text is about 25 tokens shorter. The
  reply gains one short field. If the A/B shows the gain, the two examples and the label notes are the first places
  to cut.
- K1: about 500 more input tokens per still, and the reply falls from about 170 tokens to about 50 because passed
  questions carry no reason. Fewer retakes (73 of 322 stills failed `framing`) is the larger saving, since each
  retake is a paid image.
- Q1: about 500 more per rendered shot. U1: about 220 more per tile. W6, E1, E2: a few calls per film.


---

### AI still and art prompt builders

Scope: `vidbush/visuals/ai_images.py`, `vidbush/shots/assembler.py` (`ai_prompt` only), `vidbush/art/*.py`,
`vidbush/providers/image.py`, `vidbush/audio/library.py`. The faults below were found by reading; the rewritten
texts sit beside the old ones under the fable1 prompt set (section "Old and new, side by side"), and the default
prompt set sends the old text unchanged.

Evidence read: 166 scene brief replies and 200 safety rewrite replies in
`E:\coding projects\Vidbush\vidbush_tmp\data\reply_cache\editor\` (303 files, 39 of them with more than one
occurrence); the stored `brief` and `prompt` of every AI still candidate in the `work\shotlist.json` of
alaska_v2b (58), dunkirk_v2 (44), alaska_v3_open (16), alaska_run3 (68), dunkirk_base (45) and alaska_run2 (112);
the `ai image generated` log lines of `worktrees\v2-fix\data\logs\alaska_v3_open.jsonl` (44) and
`worktrees\v2-base\data\logs\{alaska_v2b,dunkirk_v2}.jsonl` (113 and 83); the art reports in
`E:\coding projects\Vidbush\review_run3\art_project\work\art\art_report*.json` (39 painted maps, 42
illustrations, 35 clips) and `output\alaska_v3_open\work\art\art_report.json`. The requests are not stored, so
each reply was paired with its shot by content. Counting scripts are in
`E:\coding projects\Vidbush\scratch\fable_prompts_stills\`.

Answer to the lane question "does a shared story sheet reach each still prompt": no. Nothing in this group
holds a film-level sheet of people, place, season and period. Each still is briefed alone from the narration
window, the beat narration and the video title, and the brief is asked again on every retry take.

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| S1 | `vidbush/visuals/ai_images.py:427` `BRIEF_SYSTEM`, user text built at `:477` | editor, task `ai_scene_brief` | editor (Grok 4.7), temperature 0.2 | One still planned from the narration during the shot (primary), beat narration and title (context), director intent and must show (secondary) | JSON `{agent, action, object, place, era, people, moment}` read by `_valid_brief` | both | system 260, user 80 to 250, reply 150 |
| S2 | `vidbush/visuals/ai_images.py:92` `SAFE_SYSTEM`, user and the two repair lines built at `:307` and `:316` | editor, task `ai_prompt_safety` | editor (Grok 4.7), temperature 0.2 | Reword the whole image prompt so no named person, brand or readable text is left, keeping every Must keep item | JSON `{prompt, removed}` read by `_answer`; an old shape (bare string, or no `removed`) is accepted | both | system 240, user 200 to 350, reply 130 |
| S3 | `vidbush/visuals/ai_images.py:21` `_STYLE`, `:27` `_BAND`, `:29` `_FULL`, `:50` `build_prompt`, `:501` `_brief_prompt`, `:510` `_lock`, `:535` "Must clearly show", `:538` people sentence | code-built image prompt | image seat (Elevate, then Algrow) | The photograph: moment, must show, house style, framing band, place and period lines | a PNG | both | 140 to 170 (stored mean 109 words) |
| S4 | `vidbush/visuals/ai_images.py:39` `BASE_NEGATIVE`, `:65` `negative_prompt`; `vidbush/providers/image.py:348` `with_negative` | code-built negative list | image seat; fal and Runware get a negative field, every other provider gets "Do not include: ..." appended to the prompt | What must not appear | nothing | both | 45 |
| S5 | `vidbush/shots/assembler.py:493` `ai_prompt` | code-built text stored on `shot.ai_prompt` | none at generation; read by the operator regenerate (`vidbush/editor/ops.py:267`) and as the reuse key of an earlier take | Era look (black and white before 1935, vintage colour before 1975), subject, must show | text | classic | 60 |
| S6 | `vidbush/art/illustrate.py:40` `ILLUSTRATE_SYSTEM`, user at `:132` (one JSON row for every shot of the film) | director, task `art_illustrations` | director (Sonnet 5.5) | Which shots become an illustration, with a category and a brief | JSON `{picks: [{shot_id, category, brief}]}` read by `_validate` | both (art layer) | system 180, user about 60 a shot (10,000 for 170 shots), reply 60 a pick |
| S7 | `vidbush/art/illustrate.py:32` `DEFAULT_STYLE`, `:34` `RULES`, `:144` `prompt_for` | code-built image prompt | image seat, Elevate `art.illustration_model` | Style line, the brief with capitalised names removed, fixed rules | a PNG | both (art layer) | 130 to 180 |
| S8 | `vidbush/art/common.py:83` `SCENE_SYSTEM`, user at `:93` | vision, task `art_scene_check` | vision (Gemini Flash) | Two yes or no questions on one illustration | JSON `{panels, frame}` | both (art layer) | 70 plus one image |
| S9 | `vidbush/art/paint.py:36` `PAINT_SYSTEM`, user at `:105` | director, task `art_map_prompt` | director (Sonnet 5.5), temperature 0.7 | Land, water, up to two touches and light for one painted map | JSON `{land, water, touches, light}` | both (art layer) | system 150, user 60, reply 110 |
| S10 | `vidbush/art/paint.py:50` `LEAD`, `:54` `TRACE_AGAIN`, `:56` `FIXED_RULES`, `:58` `MAP_STYLE`, `:98` `map_prompt` | code-built image prompt with a reference image | image seat, Elevate `art.map_model` and its fallback model | Repaint the reference map in place | a PNG | both (art layer) | 280 to 330 |
| S11 | `vidbush/art/paint.py:130` `APPEAL_SYSTEM`, user at `:143` | vision, task `art_map_appeal` | judge (Gemini Flash), low detail images | Appeal and fit scores and two yes or no questions per painting | JSON `{maps: [{appeal, fit, text, lines}]}` | both (art layer) | 110 plus up to four images |
| S12 | `vidbush/art/clips.py:37` `CHECK_SYSTEM`, `:39` `CHECK_PROMPT` | vision, task `art_clip_check` | vision (Gemini Flash) | Five fixed yes or no questions on first, middle and last frame | JSON of five booleans | both (art layer) | 180 plus three images |
| S13 | `vidbush/art/clips.py:51` `MOTION`, `:60` `RULES`, `:100` `motion_prompt` | code-built image to video prompt | video seat (Elevate veo_3_1) | Subtle motion of the still, nothing new | an MP4 | both (art layer) | 90 to 130 |
| S14 | `vidbush/art/prove.py:41` `MOMENTS_SYSTEM`, user at `:176` | director, task `art_map_moments` | director (Sonnet 5.5), temperature 0.4 | Moments of the narration that suit a painted map, with places | JSON `{moments: [{start, end, places, why}]}` | proving tool only (`art_prove`), not a film stage | system 120, user the whole timed narration (2,000 to 3,000) |
| S15 | `vidbush/audio/library.py:31` `BED_LOOP`, `:32` `PLACES[*].prompt`, `:72` `PAPER_IDENTITY`, `:73` `EFFECTS[*].take`, `:118` `bed_prompt`, `:122` `effect_prompt` | code-built sound prompts | ElevenLabs sound effects, called by the library build command only | One ambience loop or one paper foley sound | audio | library tool, not a film stage | 30 to 45 each |

No prompt text is built in `vidbush/art/elevate.py`, `hooks.py`, `mapref.py`, `plan.py`, `sheet.py`,
`__init__.py`; `vidbush/providers/image.py` passes the prompt through unchanged except `with_negative` (S4).

#### Faults

1. **S1 and S3, the planner's setting never reaches the still (V2).** The clause planner writes subject, place,
   period and season to `shot.ai_prompt` (`vidbush/plan/emit.py:142`). `generate_ai_candidate` does not pass it
   to the brief: S1 gets only the narration, the title, the intent and must show, and the only use of
   `shot.ai_prompt` is `setting_words`, which is checked only when the old prompt already held the word. The
   editor then decides the place again with less information. Breaks ruling C and the question "does it ask for
   a decision the model has no information to make".
   Evidence: `output\alaska_v3_open\work\plan_v2.json` clause c028 has subject "A single yellow school bus
   parked with its door open and rows of empty seats visible." and setting place "United States", period
   "present day". The brief reply is place "Alaska, vast open terrain with tundra, mountains, sparse vegetation,
   and few buildings" (`reply_cache\editor\9b\9b6db0a12658ba71ff2bab14ad59b3e9d096cfd601685a90255f45f3a602dc1d.json`)
   and the prompt logged four times was "A lone yellow school bus parks with its door open revealing rows of seats
   occupied by people in the vast Alaskan landscape." (`worktrees\v2-fix\data\logs\alaska_v3_open.jsonl`, shot_020
   takes 1 and 2; the selected still is shot_020_ai_image_2). The empty seats became occupied seats as well.

2. **S1, the film's place is stamped on every still.** The prompt says "use the title for the place" and demands
   "the real place by name plus its physical look (terrain, vegetation, buildings)" for every shot. A close-up,
   an object on a table, or a scene in another place all get the film's landscape, and the `Place:` line is added
   after the safety rewrite so nothing can remove it. Breaks ruling C.
   Evidence: shot_112 of `output\alaska_v2b\work\shotlist.json`, a thumb tapping a phone, ends "Place: Alaska,
   vast snowy tundra with snow-covered ground, evergreen forests, and distant mountain ranges. Period: 2020s.";
   `reply_cache\editor\14\14fce157ba5d27f136d9e60f3eb2aace2a26d936663e14ac6928d9d68f2037ce.json` occurrence 0:
   "An open 1970 National Atlas map lies on the Alaskan tundra"; `reply_cache\editor\00\00e5bb4571d0f742d910ae626b9fb34623557a30141bc49ae62f0159db5cbd12.json`
   occurrence 0: a paper map "spread on rocky moss-dotted tundra". The beat narration bleeds in the same way:
   the selected shot_154_ai_image_6 of alaska_v2b is "An open 1970 National Atlas page rests on the Interstate 10
   shoulder", and shot_014_ai_image_5 puts a singing ceremony beside "straight lanes of Interstate 10".

3. **S1, no shared story sheet, so period and place drift between stills and between takes.** The model is asked
   for "the period (a year or a decade)" with no fact to take it from. Of 166 briefs the era is "2020s" 42 times
   and "2010s" 6 times for the same present-day film; one request answered "1950s", "1987", "1950s" on its three
   occurrences (`reply_cache\editor\43\43e91858e7a2f36f3a21cf656362be3f5ebbab61dec4a157e754020b0edeb575.json`);
   `reply_cache\editor\22\226e23e3a224e53f03c82257e33d43a3f0fc19b587cfa6ecca7cbccf230f2928.json` answered
   "1950s", "2000s", "2000s"; one scene of alaska_v2b carries "Period: 1958." on shot_008 and "Period: 1959." on
   shot_011; shot_061 was sent "Period: unspecified."
   (`reply_cache\editor\ec\ec67410e95c0c96db4581cafbd97a1c9f902c8ee7bdd38a638f7ce155eed63c7.json`); a 1940 scene
   got era "Napoleonic era (early 19th century)"
   (`reply_cache\editor\14\14b7dc7032c2bd61296e095074254f53098b024cc25ec0c4eef3b26cae41888a.json`). A wrong period
   was caught only after the image was paid for: shot_045_ai_image_1 of alaska_v2b, reject "The woman's vintage
   wool coat and cap appear historical rather than 202...". Breaks ruling C and the lane requirement that stills
   of one story agree.

4. **S1 flow, the brief is asked again on every retry take and changes the picture.** A take rejected for a
   cropped head gets a new subject, place and period, because the same request is sent again and the reply cache
   serves the next occurrence. 39 of 303 editor cache files hold two or three occurrences.
   Evidence: `reply_cache\editor\28\286c08f94187c5e90a01c3367045c45be50a1137fa3cbee3f467060dc4eac074.json`: "a
   dozen German soldiers", then "about thirty German infantrymen", then "a dozen"; alaska_v2b shot_023 takes 6 and
   7 place the shot at "Pochnoi Point, Semisopochnoi Island" and take 8 at "West Quoddy Head, Lubec, Maine";
   shot_014 take 4 is "Period: 2020s", take 5 "Period: 1958".

5. **S1 and S2, generated documents, maps, posters and screens are briefed and reworded, never refused.**
   Ruling B forbids a generated document. S1 has no such rule. S2 only removes the words, which turns the request
   into a "wordless" document. 20 of 166 briefs and 24 of 200 rewrites keep a map, atlas page, folder, poster or
   phone screen as the subject.
   Evidence: `reply_cache\editor\88\883db5afb430cde97daf93fb8e8a139666919f61f873abd0735bdb160d0763ee.json`: "a
   thick stamped file folder marked Operation Dynamo"; `reply_cache\editor\0e\0eb2672c55ccc9c7f727fead71f43f920cecd97bdc2bde2667f44e20107ec5e4.json`:
   "a creased, wordless paper map of Alaska"; dunkirk_v2 shot_013, five takes rejected "soldiers on a beach instead
   of a commemorative poster" and the selected sixth take carries "A wordless commemorative evacuation poster
   clearly shown."; alaska_v2b shot_154, a generated atlas page, was selected; shot_054 was rejected twice for
   "Legible numbers appear on the dashboard gauge" after the rewrite asked for "an unmarked dial".

6. **S3, the framing sentence does not stop cropped heads (ruling F).** `_BAND` speaks only of picture height
   ("the middle half of the picture height with headroom"). It says nothing about the left and right edges, about
   whole figures, or about background figures. Framing is the largest cause of paid retries: it is named in 50 of
   the 78 failed takes (alaska_v2b 14 of 21, alaska_run3 18 of 23, dunkirk_base 11 of 16, alaska_v3_open 4 of 7,
   dunkirk_v2 3 of 11).
   Evidence: alaska_v2b shot_008_ai_image_4 "Figures at the far left and right edges have their heads cropped.";
   shot_014_ai_image_4 "Several background figures on the outer edges are cut off by the frame."; shot_161 three
   takes in a row "The top of the lighthouse lantern is cropped". The editor adds the missing rule itself on the
   retry ("Every figure is wholly inside the frame with margin at both edges", shot_014_ai_image_5), which shows
   the wording that works is known and is only missing from the first take.

7. **S2, the fixed house style is sent through the rewrite.** The style, band and anonymity sentences are appended
   before `safe_prompt`, so the editor re-words fixed text on every call. 194 of 200 replies restate the style
   (mean reply 88 words, about 60 of them style); 18 drop the "anonymous figures" sentence; 21 exceed the "under
   90 words" limit, which contradicts "keep every subject ... and composition" when the input is already about 105
   words; 18 leak instruction words into the image prompt. The look of the stills of one film therefore differs by
   the wording each rewrite happened to keep. Breaks "pays for tokens it does not need" and "contradicts another
   prompt".
   Evidence: `worktrees\v2-fix\data\logs\alaska_v3_open.jsonl` shot_008 take 2 "Photographic documentary still
   natural light realistic detail era correct clothing vehicles and architecture 35mm lens" against take 5
   "Documentary photograph, natural light, realistic detail, era-correct clothing and architecture, 35mm lens";
   `reply_cache\editor\0b\0bc4d12ab668603984f6d8b76bf71cd61850fd0c95c39c404c70d84a434b6075.json` ends "Must keep
   Manhattan clearly shown."; `reply_cache\editor\09\09b5ef4bcee606883ee5ccaced9ce10dc98c596a8bf306d60c259046dd569bf5.json`
   has no anonymity sentence.

8. **S1, "with the count" produces invented or undrawable counts.** 31 of 166 briefs write the count as a tag
   ("thumb (1)", "storm (1)", "damp chalk walls and wooden doors (count: multiple sections)"), and a statistic in
   the narration becomes the number of things in the picture.
   Evidence: dunkirk_base shot_001 agent "British soldiers (300,000)"; `reply_cache\editor\12\12402c7a157b9f63fac1e6b757c671e83ab494ba7be533519d5318bf7180c55f.json`
   "around eight hundred small vessels"; `reply_cache\editor\0b\0bc4d12ab668603984f6d8b76bf71cd61850fd0c95c39c404c70d84a434b6075.json`
   "Exactly twenty-nine lone anonymous figures"; `reply_cache\editor\a8\a87fdc706701f80d2100695220a14f1aa1c213c2981bd27f97285b368bed8f67.json`
   "Five weekend sailors ... three small civilian pleasure yachts" on one occurrence and "dozens of small civilian
   pleasure boats" on the next.

9. **S1, the moment carries the narration's argument instead of something a camera can see.** The prompt does
   not tell the model that an image model reads the sentence and can only draw visible things.
   Evidence: `worktrees\v2-fix\data\logs\alaska_v3_open.jsonl` shot_016 "one Texas city visibly fuller of people
   than all of Alaska"; `reply_cache\editor\0f\0fc6c71725e4792f02ab42f773953fb036744d44bb43722ec4ebdc62e64667ca.json`
   "illustrating why destroyers cannot approach the shore as a destroyer cannot get near them";
   `reply_cache\editor\1f\1f85326bc5abebf255f8e88e515c72efd841d1dab1a04033a3ea53669796474b.json` occurrence 1
   "the visible price of every man still waiting to be lifted". The model also copies the prompt's own wording
   into the moment: 7 briefs open "A single continuous photograph shows" or similar.

10. **S1, the place field lists what is absent, and the absent things reach the positive prompt.** 27 of 166
    briefs end the place with "no vegetation", "no buildings" or "no trees", because the field demands terrain,
    vegetation and buildings even where there are none. The `Place:` line is added after the negation filter of
    `build_prompt`, so the words go to the image model and contradict must show.
    Evidence: alaska_v2b shot_023_ai_image_6: "with West Quoddy Head Light clearly visible" and, in the same
    prompt, "with no trees or buildings. Period: 2020s"; its reject is "The scene includes vehicles and structures
    despite the uninhabited brief."; `reply_cache\editor\00\00e5bb4571d0f742d910ae626b9fb34623557a30141bc49ae62f0159db5cbd12.json`
    occurrence 1: "printed map of the United States, paper surface, no vegetation, no buildings".

11. **S3 and S5, the period look is decided and then lost.** `assembler.ai_prompt` chooses black and white before
    1935 and vintage colour before 1975, but the generator does not read `shot.ai_prompt`, and `_STYLE` has no
    word on colour or film stock. Of 99 stored prompts with a period before 1975 (alaska_v2b 21, dunkirk_v2 8,
    dunkirk_base 45, alaska_run3 25) only 2 say black and white and none say colour, so the look of each old
    scene is left to chance. `_STYLE` also says "natural light" for every still, including night scenes: alaska_v2b
    shot_080_ai_image_1 "A pitch-black night documentary photograph ... Natural light". Breaks ruling C (period).

12. **S1, the brief asks for text on the picture and the people list takes non-names.** Ruling A: 11 briefs ask
    for words in the frame, for example alaska_v2b shot_097 "text 'November 2011' overlaid" (removed later by S2,
    so one model writes what the next must delete). The `people` field is described as "named real persons" but
    one reply lists "a Texan" (`reply_cache\editor\f0\f0adcf2affd0c70344f982bae0bb6b7d925c959030a98c11afc612833d077ba3.json`),
    which adds the "seen from behind" sentence, sets the `real_person_photo_wanted` flag and deletes the words "a
    Texan" as a name. Only 6 of 166 briefs fill the field.

13. **S7, the illustration prompt deletes the place that defines the picture.** `prompt_for` removes every
    capitalised word that does not open a sentence, to stop lettering. The subject goes with it.
    Evidence: `output\alaska_v3_open\work\art\art_report.json`, shot_017: brief "A wide aerial view of Manhattan
    island with its grid of streets" became prompt "A wide aerial view of island with its grid of streets". The
    same strip is applied to the clip prompt (S13).

14. **S6, the illustration brief is not told it is one frozen frame.** Briefs describe sequences and camera moves,
    carry their own negations into the image prompt, and name a style that contradicts the brand style line.
    Evidence in `review_run3\art_project\work\art\art_report*.json`: shot_126 "A glowing line wraps once around the
    equator, then keeps going and loops around a second time ... No text or labels."; shot_023 "The camera pulls
    back down the long aisle"; shot_108 "hauling huge rolls ... then the rolls being slid into the cargo hold";
    shot_099 "Split scene. On one side ..."; 6 of 26 briefs ask for a printed map (the prompt version in force for
    those picks is not recorded, so this count is a warning, not proof against today's text). In
    `output\alaska_v3_open\work\art\art_report.json` the brief says "realistic illustration style" against the
    gouache style line. The user message also lists every shot of the film, including shots `_eligible` will
    refuse, with no word on which are eligible (by reading only).

15. **S7, the fixed rules name the things they forbid.** `RULES` says "no borders, frame or bars" and "the middle
    band". 9 illustration variants in the run 3 reports were rejected "bars painted at the frame edge" (for example shot_126
    both variants, shot_023, shot_092, shot_068). The code comment at
    `vidbush/art/common.py:72` already records that a model which hears "letterbox" paints bars.

16. **S13, the motion prompt contradicts itself and describes the intent, not the picture.** `MOTION["ai_image"]`
    allows "a slow subtle camera drift at most" and `RULES` ends "No cut, no zoom, no camera move." "The picture
    shows:" is filled with the shot intent cut to 30 words, with capitalised words removed, so it can name things
    that are not in the still.
    Evidence: clip checks in `review_run3\art_project\work\art\art_report*.json`: photo-style stills passed 6 of
    18 (new_objects true 8, morphing true 9, same_layout false 5); painted maps passed 0 of 5 (new_objects true 4,
    same_layout false 3); illustrations passed 8 of 12.

17. **S9, unlabelled examples from the test film's subject, and a niche in the role line.** The system prompt
    lists "(an animal herd, boats, a dog team on a frozen river, a railway)" without calling them examples, and
    opens "an animation-heavy geography documentary".
    Evidence: touches written into the stored map prompts repeat them: "dog sled team traveling across frozen
    terrain" (2), "railway track cutting north through the forested valley" (2), "small train with several cars on
    the tracks" (2). The film is about that subject, so copying cannot be separated from fit here; the wording
    still fails the rule that examples are labelled and come from two subjects.

18. **S4, by reading only.** The module states "Prompts are positive only" but for the providers in use (Elevate,
    Algrow) `with_negative` appends "Do not include: text, captions, ... split panels, collage, diptych, grid,
    multiple frames, border." to the positive prompt, which names every unwanted thing. No stored reply isolates
    its effect.

19. **S11 and S14, by reading only.** Both role lines say "geography documentary". S14 adds "Prefer towns and
    coasts", a rule from one film. The 17 stored appeal rows sit between 64 and 73 for appeal, so the score
    separates paintings weakly; the yes or no answers were all usable.

Sound, no fault found: S8 (5 stored replies, all valid, all two keys), S12 (35 clips, every reply held all five
answers, failures are countable), S10 (after version p5 the registration passes: three of three variants ok in
`art_report_attempt2.json` and `art_report_attempt3.json`), S15 (fixed library text, not built per film), S5 as a
function (its text is not what is sent; the loss is fault 11). Format: no brief or rewrite needed a repair in the
stored runs (zero "rewrite dropped content", "named no removals" or "scene brief unusable" warnings in the three
V2 logs; the 54 "unusable" warnings in `C:\projects\vidbush_tmp\data\logs\alaska_run3.jsonl` are provider
outages).

#### Rulings not reaching this group's models

- **A (text on screen).** S1 does not say that the picture carries no words and that dates and labels are drawn
  by the renderer; briefs ask for overlaid text (fault 12). S6 says it, S7 and S10 say it.
- **B (AI stills).** "Never a named real person" reaches S1, S2, S3, S6 and S7. "Never a generated document" does
  not reach S1, S2 or S3 (fault 5): there is no way for the brief to answer "this subject is a document, do not
  make a still". The limits "none in the first 15 seconds, at most two in a row, at most 4 seconds each" are
  planner rules and cannot be carried by a still prompt; the classic runs break them (dunkirk_base has an AI still
  at 0.0 s, alaska_run3 a run of 4 and 26 selected stills over 4 seconds) and the V2 runs keep them.
- **C (fits by situation).** The planner's period, season and place do not reach S1 or S3 (faults 1, 2, 3, 11).
  This is the ruling this group breaks most.
- **F (no face cut by a crop).** S3 carries height only; the side edges and whole figures are missing (fault 6).
  S7 has no word on heads at all.
- **D, E, G, H.** Not for this group's models: they are layout, timing and reuse rules. One link to E: an
  illustration or painted map that fails its checks is dropped whole, which is right.

#### Old and new, side by side

Each new text sits beside the old one and is chosen at call time with `prompt_set`. Line breaks in the blocks are added for this page; the constants hold the exact text. The user text of S1 changes too and is shown first.

**S1 user text** (`scene_brief`, vidbush/visuals/ai_images.py). Old:

```text
Narration during this shot (primary): <window>
Beat narration (context): <beat>
Video title (context for the place): <title>
Director intent (secondary): <intent>
Must show (secondary): <items>
```

New:

```text
Narration during this shot: <window>
Narration around it: <beat>
Film title: <title>
Planned picture: <shot.ai_prompt of the clause planner, else the intent>
Setting from the film plan: place <place>; period <period>; season <season>
Must show: <items>
Problem with the last picture: <only when the last take failed on subject or setting>
```

**S1 scene brief** (vidbush/visuals/ai_images.py): `BRIEF_SYSTEM` against `BRIEF_SYSTEM_FABLE1`. Old:

```text
You plan one documentary still for a photographic image model. The narration spoken during the shot is what the
picture must show; the beat narration and the video title are context (use the title for the place); the
director intent and must show are secondary. Decide who or what acts (with the count), the action, the object
acted on, the real place by name plus its physical look (terrain, vegetation, buildings), the period (a year or
a decade), and ONE moment: one sentence for one continuous photograph, never a sequence. When the moment is
about a named real person, describe the context instead (the place, the object, the event, figures seen from
behind or at a distance, no face) and list the person in people. Return JSON {"agent": "<who or what acts, with
count>", "action": "...", "object": "...", "place": "<name, terrain, vegetation, buildings>", "era": "<year or
decade>", "people": ["<named real persons the picture would show>"], "moment": "<one sentence>"}.
```

New:

```text
You write the brief for one generated still in a documentary film. The still stands in where no real picture was
found. Code turns your brief into the prompt of a photographic image model, which draws exactly what the words
say and nothing they only imply, and a checker then compares the picture with the narration. The stills of one
film must agree with each other, so a fact you are given is kept, never decided again.
What you get:
- Narration during this shot: the words heard while the still is on screen. The still shows what these words are
about.
- Narration around it: the neighbouring sentences, to understand the shot. What they mention belongs to other
shots.
- Film title: the subject of the film. It is the place of this shot only when this shot's narration is set
there.
- Planned picture: what the film plan wants in this shot.
- Setting from the film plan: the place, period and season fixed for this shot. These are facts: copy the period
into era and build place on the plan's place.
- Must show: things that have to be visible.
- Problem with the last picture (retries only): what a checker saw wrong. Change what it names and keep the
rest.
How to decide:
1. moment: one sentence on what a camera sees at one instant: who or what, doing what, where. Only visible
things: an idea, a cause, a comparison or a statistic cannot be photographed, so choose the visible thing the
narration points at. One instant, not a sequence. Open with the subject itself.
2. Counts: give a number only when it can be counted in a picture (one to about five). For more, give a scale (a
few, a dozen or so, a crowd). A statistic in the narration is not a head count.
3. place: what surrounds the subject in this shot, which may be a room, a table top or the inside of a vehicle,
with a few words on what is there (ground, plants, buildings, weather, and the season when the plan or the
narration gives one). Write only what is present; a thing you call absent gets drawn. Leave place empty for a
close-up whose surroundings are out of view.
4. era: the plan's period when there is one. Otherwise a year or decade only when the narration states or
clearly implies it, "present day" when it speaks of now, and empty when you cannot tell.
5. Nothing to read: the film's renderer adds dates, names and labels, and an image model garbles lettering. Ask
for no text, caption, number or screen content.
6. No generated document: a generated map, chart, page, letter, poster, newspaper or screen would be a fake.
When one of these is the subject, brief the real scene it is about (the people, place or event) and say so in
not_a_still.
7. Named real people: the model must not draw their face. Brief the place, the object, the event, or a figure in
that role seen from behind or far off, and list the name in people. people holds names of real individuals only;
a role or a nationality is not a name.
Example (a film about a canal), narration "Twenty thousand workers died digging it", setting from the film plan
"period 1880s": {"agent": "a crowd of labourers", "action": "digging with picks and shovels", "object": "a deep earth cutting", "place": "a jungle
cutting, red mud, heavy rain", "era": "1880s", "people": [], "moment": "A crowd of labourers with picks and
shovels digs at the bottom of a deep muddy cutting in heavy rain."}
Example (a film about a chess champion), narration "Vera Menchik studied the board for forty minutes", planned
picture "her scoresheet": {"agent": "one woman", "action": "leaning over", "object": "a chessboard", "place": "a
tournament hall, rows of tables", "era": "", "people": ["Vera Menchik"], "moment": "A woman seen from behind leans
over a chessboard in a quiet tournament hall.", "not_a_still": "a scoresheet is a document"}
Return JSON {"agent": "<who or what acts>", "action": "...", "object": "...", "place": "...", "era": "...",
"people": ["<name>"], "moment": "<one sentence>", "not_a_still": "<only when rule 6 applied: which document was
asked for>"}.
```

The plan's place, period and season go in as facts under their own field, and code writes period and season back over the reply (`plan_setting`, `scene_brief`), so the editor no longer decides them from the title (faults 1, 2, 3). Place is where this shot happens and may be a room or empty; absent things are not listed, and code strips any that come back (`_ABSENT`). Counts only when countable, moment only what a camera sees (faults 8, 9). A document subject is briefed as the real scene and reported in the optional `not_a_still` (ruling B, fault 5); `_valid_brief` takes replies with and without it. An empty era is allowed and `_lock` skips it. On a retry for framing, count, text or panels the first brief is kept and no new brief is asked (`_kept_brief`, fault 4).

**S2 safety rewrite** (vidbush/visuals/ai_images.py): `SAFE_SYSTEM` against `SAFE_SYSTEM_FABLE1`. Old:

```text
You rewrite prompts for a photographic image model used in documentaries. Change wording, never content: keep
every subject with its count, every action and every relationship (who pulls, rides, carries or holds what),
every Must keep item, and the scene, place, era, mood and composition. Remove every named real person (describe
an anonymous person of the right age and role instead), every brand, company, channel or station name, and
anything that asks for readable text: headlines, signs, captions, labels, numbers, charts, maps with words. The
narration is context: use it to keep the subject true to what is said, never copy its names or text. A Problem
line says what the last image got wrong: write the prompt so the picture shows the Must keep items instead, and
never describe the wrong picture. Return JSON {"prompt": "<one paragraph, under 90 words>", "removed": ["<every
person name, brand, company, channel or station name and readable text you removed, as written in the
prompt>"]}.
```

New:

```text
You make one scene description safe for a photographic image model. The scene is a generated still in a
documentary film. Your text is sent to the image model word for word, in front of style and framing sentences
that code adds, and the model draws every word it reads. So write only what the picture shows, in plain whole
sentences: no labels, no instructions, no style or camera words.
What you get:
- Prompt: the scene as planned.
- Must keep: things that have to stay visible. Work them into the sentences.
- Narration: what the viewer hears during the still. It keeps the subject true; take no names or wording from
it.
- Problem (retries only): what a checker saw wrong in the last picture. Write the scene so the picture comes out
right by saying what is there (for a cut head: the whole figure with space around it). Do not describe the wrong
picture, the model would draw it again.
- Must keep these words, Remove what the last rewrite still named (second ask only): your last answer lost or
kept these, so fix exactly that.
Change only this:
1. A named real person becomes an anonymous person of the same role, age and dress, because the model would
invent a face for the name.
2. A brand, company, channel or station name becomes the plain thing it is on.
3. Anything to be read (a headline, sign, caption, label, written number, chart, screen, lettered map) becomes the plain
object or is left out, because the model garbles lettering.
Keep everything else: every subject with its count, every action and who does what to what (who pulls, rides,
carries or holds what), the place and its name, the period, season, light and mood. When nothing needs changing,
return the scene as it is, and add nothing of your own.
Return JSON {"prompt": "<the scene, one paragraph>", "removed": ["<each person name, brand, company, channel or
station name and each piece of readable text you took out, as written in the Prompt>"]}.
```

Only the scene sentences go through the rewrite; style, band, the anonymity sentence and the place, season and period lines are fixed text added after it (`_prompt_fable1`), so the editor cannot re-word or drop them (fault 7). The prompt says an image model reads the answer word for word, which is why labels such as 'Must keep' must not come back. The 'under 90 words' limit is gone: the input is now about 35 words and 'return the scene as it is' bounds the length. Reply shape unchanged.

**S3 house style and band** (vidbush/visuals/ai_images.py): `house_style(2.39)` against `house_style_fable1(2.39, era) + _PEOPLE_FABLE1`. Old:

```text
Photographic documentary still, natural light, realistic detail, era-correct clothing, vehicles and
architecture, 35mm lens. One single continuous photograph of one moment, one unbroken frame from edge to edge.
Composed for a wide cinematic 2.39:1 frame: every head and the main subject sit inside the middle half of the
picture height with headroom, nothing important in the top or bottom quarter. People appear only as anonymous
figures, never as the likeness of a named real person.
(with people) Every person is small in the frame or seen from behind; no face fills the frame.
```

New:

```text
Black and white documentary photograph, available light, realistic detail, everything in the picture true to its
period, 35mm lens. One single continuous photograph of one moment, one unbroken picture from edge to edge.
Composed for a wide cinematic 2.39:1 frame that shows only the middle of the picture height: every head and the
main subject from top to bottom sit inside the middle half of the picture height, with open space above the
highest point. Every figure is wholly inside the picture with clear margin at the left and right edges; a crowd
is seen from far enough back that every figure in it is whole. A tall subject is complete, with open space
above its top. People appear only as anonymous figures, never as the likeness of a named real person.
(1935 to 1974) Documentary photograph in the muted colour of period film stock, ...
(later or no period) Documentary photograph, ...
(with people) Every person is small in the picture, far off or seen from behind.
```

The first take already asks for whole figures with margin at the left and right edges, a crowd seen from far enough back that every figure is whole and a tall subject complete with open space above (ruling F, fault 6): the sense of the wording that passed on stored retries, without "sky" so it also holds indoors. The look comes from the period (black and white before 1935, period colour before 1975), the rule `shots.assembler.ai_prompt` had and never sent (fault 11); an era given only as a century counts when it is the 19th or earlier. 'natural light' became 'available light' so a night scene is not contradicted, and 'vehicles and architecture' is gone because it drew both into empty land. 'no face fills the frame' was a negation inside a positive prompt and is dropped.

**S6 illustration picks** (vidbush/art/illustrate.py): `ILLUSTRATE_SYSTEM` against `ILLUSTRATE_SYSTEM_FABLE1`. Old:

```text
You pick moments of a documentary that should be shown as an illustration.
An illustration is for what no footage or photograph can show: a process (how something works or
happens), a comparison, a sense of scale, or a scene from before cameras existed. Pick only such
moments, where the narration makes the illustration meaningful.
For each pick write a brief: what to draw, in plain words. No person names, no brand names, no
readable text, never the likeness of a named real person (an anonymous figure is fine).
One single scene, never split panels or a collage. Never a map, chart, graph, diagram with labels, document or
screen: maps and charts are drawn by the
renderer, where every word is checked.
Answer JSON: {"picks": [{"shot_id": "...", "category": "process|comparison|scale|before_cameras|other",
"brief": "..."}]} with at most the number of picks asked for, best first.
```

New:

```text
You choose which moments of a documentary film are shown as a painted illustration, and you write what the
painter paints.
An illustration is used only for what no camera could record: a process (how something works or happens), a
comparison, a sense of scale, or a scene from before cameras existed. Everything else is shown with real footage
and photographs, so pick only moments where the narration needs such a picture. Fewer picks than the limit is
fine.
Each brief goes to an image model that paints one still picture from it. Code adds the film's style line and the
framing rules. The model paints every thing it reads, including a thing you say is absent.
You get the number of picks wanted and the shots that may take an illustration. Per shot: id, start and duration
in seconds, type, the source and judge score of the picture it has now (null when it has none), the planned
intent, and the narration spoken during the shot.
For each pick write:
- brief: one frozen moment as a painter sees it: what is there, where each thing is, the light and the weather.
One scene from one viewpoint. Something that happens in steps is shown at its most telling instant. A comparison
is one scene with both things in it together at their true relative size.
  Write only what is in the picture: no camera words (pulls back, zooms, pans), no style words (the film has one
style) and no "no ..." phrases (leave an unwanted thing unmentioned).
  Nothing to read: no lettering, and no map, chart, graph, labelled diagram, document or screen. The film's
renderer draws those, where every word is checked.
  A real person the film names is painted as an anonymous figure in that role: write the role, not the name. No
brand names.
- places: the real place names in your brief that tell the painter what the land or the town looks like. Code
removes every other capitalised name from the brief before the painter sees it.
- category: process, comparison, scale, before_cameras or other.
Example (a film about a cathedral): {"shot_id": "shot_041", "category": "process", "brief": "Masons on wooden
scaffolding lower a carved keystone into the top of a half-built stone arch, ropes taut, morning sun through the
open roof.", "places": []}
Example (a film about a river delta): {"shot_id": "shot_112", "category": "scale", "brief": "The Mekong delta
from high above at dusk, dozens of brown channels fanning through green rice fields to the sea, one small ferry
on the widest channel.", "places": ["Mekong"]}
Answer JSON: {"picks": [{"shot_id": "...", "category": "...", "brief": "...", "places": ["..."]}]} with at most
the number of picks asked for, best first.
```

The brief is one frozen moment with no camera, style or 'no ...' words, and the director is told why: the painter paints every thing it reads (fault 14). The optional `places` list names the real places the painter needs; `_validate` takes replies with and without it. Under fable1 only shots that can take an illustration are sent (`choose`), which also cuts the request; with no eligible shot the director is not called.

**S7 illustration image prompt** (vidbush/art/illustrate.py): `RULES (in prompt_for)` against `RULES_FABLE1 (in prompt_for)`. Old:

```text
Clearly an illustration, not a photograph. No text, letters, numbers, signs, captions or logos. No recognisable
real person. One single scene, no split panels, no collage. A full-bleed 16:9 landscape picture that fills the
frame edge to edge, with no borders, frame or bars; the subject sits in the middle band, nothing important near
the top or bottom edge.
```

New:

```text
Clearly a painted illustration. The picture carries no lettering anywhere: a place named above is shown by how
it looks, never by a written name. Any person in it is an anonymous figure. One single scene from one viewpoint
that fills the whole 16:9 landscape picture, the paint running out to all four edges. The subject sits in the
middle of the picture height with open space above and below it, and the head of any figure is wholly inside
the picture.
```

`prompt_for` keeps the place names the director listed and still strips every other capitalised name (fault 13). The rules state what fills the picture instead of naming bars, frames and borders, the words that 9 stored variants painted (fault 15). One sentence on whole heads carries ruling F, which S7 lacked.

**S9 painted map words** (vidbush/art/paint.py): `PAINT_SYSTEM` against `PAINT_SYSTEM_FABLE1`. Old:

```text
You art-direct one illustrated map in an animation-heavy geography documentary. You get the narration spoken
while the map is on screen, the places the map marks and the region it shows. Describe what the painter should
show on THIS land so the map reads as the place the narration describes: terrain relief, water that looks like
water, vegetation, ice or desert, and at most two small illustrated touches the narration makes relevant (an
animal herd, boats, a dog team on a frozen river, a railway), placed where they belong. Never write any proper
name, place name, person name or number: the painter must not letter anything. Reply with strict JSON only:
{"land": "one sentence", "water": "one sentence", "touches": ["short phrase"], "light": "short phrase"}
```

New:

```text
You art-direct one painted map for a documentary film. The outlines of the map come from the film's own map
renderer. An image model repaints that exact map, seen flat from directly above, and your words tell it what the
land and the water look like. The renderer then draws every label, marker and name on top, so the painting
itself carries no lettering.
You get the narration spoken while the map is on screen, the places the map marks, and the centre (latitude,
longitude) and zoom of the view.
Write:
- land: one sentence on what covers this land seen from above (relief, forest, grass, ice, sand, farmland), true
to this region and to the season the narration implies.
- water: one sentence on the sea, lakes and rivers of this view.
- touches: none, one or two small things the narration itself mentions, each a tiny symbol at the scale of the
whole map, with where it sits. Leave the list empty when the narration mentions nothing that fits. Example (a
film about a spice trade): "a small sailing ship off the southern cape". Example (a film about a desert
railway): "a thin line of camels crossing the dunes".
- light: a short phrase.
Use common nouns only, with no name of a place or person and no number: code deletes them, because a name
invites the painter to letter it.
Reply with strict JSON only: {"land": "one sentence", "water": "one sentence", "touches": ["short phrase"],
"light": "short phrase"}
```

Neutral role, the fields explained one by one, and two labelled touch examples from different subjects in place of the unlabelled list that came from the test film (fault 17). `_version()` adds `f1` to the PROMPT_VERSION in file names, so paintings of one set are never reused by the other. LEAD, TRACE_AGAIN and FIXED_RULES are untouched.

**S11 painted map choice** (vidbush/art/paint.py): `APPEAL_SYSTEM` against `APPEAL_SYSTEM_FABLE1`. Old:

```text
You are the art director of a geography documentary. Several illustrated map paintings of the same view are
attached, in order. For each, score appeal (beautiful, cinematic, reads clearly as land and water) and fit
(shows what the narration describes) from 0 to 100, and answer two yes or no questions: text (any letters,
numbers or labels painted in) and lines (border lines, grid lines or a frame painted in). Reply with strict JSON
only: {"maps": [{"appeal": n, "fit": n, "text": false, "lines": false}]}
```

New:

```text
You choose between painted versions of one map for a documentary film. The paintings attached, in order, all
show the same view. The best one becomes the map's background and the film's renderer draws the labels and
markers on top, so a painting with its own lettering or lines cannot be used. You get the narration spoken over
the map. For each painting give: appeal from 0 to 100 (it reads at a glance as land and water, with pleasing
light and colour; use the whole scale, and give paintings that differ different scores), fit from 0 to 100 (the
land and water look like what the narration describes), text (true when any letters, numbers or labels are
painted in) and lines (true when border lines, grid lines or a frame are painted in). Reply with strict JSON
only: {"maps": [{"appeal": n, "fit": n, "text": false, "lines": false}]}
```

No niche in the role line, what the winner is used for, and what each score means (fault 19). Reply shape unchanged.

**S13 motion prompt** (vidbush/art/clips.py): `MOTION['ai_image'] + RULES (in motion_prompt)` against `MOTION_FABLE1['ai_image'] + RULES_FABLE1`. Old:

```text
Gentle natural motion of what is already in the picture, a slow subtle camera drift at most.
Keep the composition, the framing and every object exactly where it is. No new people, animals or objects.
Nothing appears or disappears. No morphing. No text, letters or logos. No cut, no zoom, no camera move.
```

New:

```text
Gentle natural motion of what is already in the picture only: water, smoke, cloth, grass or light move softly.
The camera is locked off: the framing, the horizon and every object stay exactly where they are from the first
frame to the last. The picture holds the same people, animals and objects throughout, each keeping its shape,
and every surface stays as it is in the first frame, free of lettering.
```

One camera rule: the old ai_image line allowed 'a slow subtle camera drift' and RULES forbade any camera move (fault 16). The rules say what stays instead of listing what must not come. 'The picture shows' is filled only from the brief moment of the very still that is animated (`generate`: the selected candidate must be that file, so a map or illustration clip never gets the brief of another picture); the narration window is no longer used, because it put sentence fragments about other things into the prompt. The map and illustration motion lines are unchanged.

**S14 map moments (proving run)** (vidbush/art/prove.py): `MOMENTS_SYSTEM` against `MOMENTS_SYSTEM_FABLE1`. Old:

```text
You plan illustrated maps for a geography documentary. From the timed narration, pick moments where the
narration establishes a place or describes what a region is like (its land, climate, wildlife or way of life),
not moments about a route, a distance or a border. Each moment names one to three real places that a gazetteer
knows (towns, cities, mountains, rivers, states or countries) spelled as in an atlas, and the start and end
second of the narration it serves. Prefer different regions. Reply with strict JSON only: {"moments": [{"start":
s, "end": s, "places": ["..."], "why": "short"}]}
```

New:

```text
You choose where a documentary film shows a painted map. Each moment you pick becomes one map: code looks the
places up in a gazetteer, draws the view that holds them, and an image model paints its land and water. You get
the narration as timed sentences, each with its start and end second. Pick moments where the narration
establishes a place or says what a region is like (its land, climate, wildlife or way of life). Skip moments
about a route, a distance or a border: the film draws those as line maps. For each moment give one to three real
places the narration names there (towns, cities, mountains, rivers, regions or countries), spelled as in an
atlas so the gazetteer finds them, and the start and end second of the narration the map serves. Spread the
picks over different regions, because two maps of one view look like a repeat. Reply with strict JSON only:
{"moments": [{"start": s, "end": s, "places": ["..."], "why": "short"}]}
```

No niche in the role line, what a pick is used for, and why routes are skipped. The retry line 'Prefer towns and coasts' suited one film and is replaced by 'These places already have a map, pick others' (fault 19). Reply shape unchanged.

#### Offline checks

No model was called. The requests were rebuilt from the stored work folders with the code under both prompt sets
(scratch `fable_prompts_stills\offline.py` and `offline2.py`, output in `offline.txt`), and the stored briefs,
prompts and check verdicts were read beside them. "Rebuilt" below means the exact text was produced by the code;
what the model would answer is reasoning and is marked "needs an A/B" where it cannot be settled by reading.

**S1 scene brief** (five rebuilt requests)

1. `alaska_v3_open` shot_020 (clause planner; in the current shotlist this id is the village shot, the bus clause
   has moved). Old request: no setting at all, "Video title (context for the place)". Stored brief: place
   "Toksook Bay, Alaska ... no roads", era "2020": a named village and a year the film never gave. New request
   carries "Setting from the film plan: place remote village, western Alaska; period present day; season winter".
   Code then sets era to "present day" and locks "Season: winter" whatever the editor answers, and strips
   "no roads". The bus fault of the review (plan place "United States", brief place "Alaska, vast open terrain")
   has the same shape and is covered by a test with a setting flag.
2. `alaska_v2b` shot_023 (classic, no setting flag). Old: takes 6 and 7 briefed Pochnoi Point from the beat
   narration against the must show "West Quoddy Head Light", take 8 briefed Maine. New request names the plan
   ("Planned picture: The rocky Maine coast at sunrise with a lighthouse") and says that the neighbouring
   sentences belong to other shots and that the title is the place only when this shot is set there. Expected:
   Maine on the first take. The narration window itself says "Alaska holds a record you'd swear belongs to
   Maine", so a model that knows the record may still go to the Aleutians: needs an A/B. The two stored rejects
   ("vehicles and structures despite the uninhabited brief") came from "with no trees or buildings" in the Place
   line and "vehicles and architecture" in the style; both are gone under fable1 by code, with no model involved.
3. `alaska_v2b` shot_154. Old: three briefs, all an atlas page, the third "rests on the shoulder of Interstate
   10" (the title used as the place). New rule 6 asks for the real scene and `not_a_still`; code drops the must
   show "Hawaii inset on the National Atlas map" (rebuilt: dropped). What the real scene of a sentence about a
   map is, the editor has to choose (the islands themselves, a classroom wall): needs an A/B. The true fix is
   upstream: this clause wants a map layout, not a still. `not_a_still` is logged and stored on the candidate so
   the picker lane can act on it; nothing acts on it yet.
4. `alaska_v2b` shot_112. Old: place "Alaska, vast snowy tundra with ... evergreen forests" on a close-up of a
   thumb on a phone. New rule 3 allows a table top or an empty place for a close-up and the title is no longer
   the place, so the tundra has no source. The planned picture asks for a subscribe button and a notification,
   which is screen content: under rules 5 and 6 the brief becomes a hand holding a phone. The stored reject
   ("there is no subscribe button present") shows the checker wanted the screen: needs an A/B together with the
   judge group's fable1 check questions.
5. `dunkirk_v2` shot_013. Old: five takes rejected, the sixth brief changed to rearguard soldiers but the must
   show put "A wordless commemorative evacuation poster clearly shown" into the prompt. New: rule 6 gives the
   soldiers on the first take, and code drops the poster item (rebuilt: dropped). Five paid takes saved if the
   editor follows rule 6: needs an A/B for the rate.

Not carried, and why: the review asked for one film-level sheet with recurring people and animals described
once. That needs a new model call per film and a place to store it; it is not built. Under fable1 the clause
planner's setting (place, period, season per clause) does that job for place and time, and the kept brief does it
within one shot. Two stills of the same person in different shots can still disagree on how the person looks.

**S2 safety rewrite and S3 house style** (five rebuilt inputs from stored `candidate.brief`)

1. `alaska_v2b` shot_023_ai_image_6. Old input 109 words against "under 90 words". Stored output re-worded the
   style, cut "never as the likeness of a named real person" and wrote "with West Quoddy Head Light clearly
   visible"; the Place line ended "with no trees or buildings". New input 36 words, scene only; the style block is
   appended whole; the Place line ends "... and the gray Bering Sea." The headland and lighthouse contradiction
   comes from the stored brief and stays in this replay; S1 is what removes it.
2. `alaska_v2b` shot_154_ai_image_6. Old input 118 words. Stored output moved the framing sentence into the scene
   and invented "any anonymous figures in era-correct clothing" on a picture of a page. New input 34 words with no
   style in it, so there is nothing to merge; the look is "muted colour of period film stock" for 1970.
3. `alaska_v2b` shot_097_ai_image_1. The stored brief asks for "text 'November 2011' overlaid". Old and new both
   remove it (rule 3, with the reason). New adds "The picture also shows Nome waterfront" although the moment
   says "waterfront of Nome": a harmless repeat, the must show check is an exact phrase match.
4. `alaska_v2b` shot_080_ai_image_1 (1925, a pitch-black night, one named person). Old output: "Natural light",
   no word on black and white, and the people sentence re-worded. New tail: "Black and white documentary
   photograph, available light", the people sentence added after the rewrite word for word, Place line "...
   wind-driven snow, barren." without "no vegetation or buildings".
5. `dunkirk_v2` shot_013_ai_image_6. Old output carried the wordless poster and shortened the anonymity sentence
   to "Anonymous figures only". New: no poster in the input, anonymity sentence intact. The look for "June 1940"
   is period colour, the rule taken from `assembler.ai_prompt` (black and white only before 1935); whether 1935
   is the right year is Adam's call, it is one number in `_look`.

Whether the fuller band sentence cuts framing rejects (50 of 78 failed takes named framing) needs an A/B: it is
the wording of stored retries that passed, moved to the first take, but only pictures can show the rate.

**S6 illustration picks and S7 illustration prompt** (six stored briefs, prompt rebuilt under both sets)

1. review_run3 shot_126: "wraps once around the equator, then keeps going and loops around a second time ... No
   text or labels." A sequence and a negation. New system text: one frozen moment at its most telling instant,
   no "no ..." phrases. Two variants were rejected "bars painted at the frame edge"; RULES_FABLE1 has no "bars",
   "frame" or "borders" in it.
2. review_run3 shot_023: "The camera pulls back down the long aisle". Camera words are now named and excluded.
3. review_run3 shot_099: "Split scene. On one side ... On the other" against RULES "no split panels". New text
   asks for one scene with both things in it. A car park and a village airstrip cannot share one scene, so the
   director must choose one or drop the pick: needs an A/B.
4. review_run3 shot_108: "... then the rolls being slid into the cargo hold": two moments. Same rule as 1.
5. review_run3 shot_115: "Flat illustrated map of the lower 48 states ... nine identical boxes". A map as an
   illustration, scored 38 to 42. The new text gives the reason (the renderer draws maps, where every word is
   checked), and name stripping no longer breaks the sentence for listed places ("inset of in the corner").
6. `alaska_v3_open` shot_017: "Manhattan island" was sent as "island", with "no traffic, no crowds" and
   "realistic illustration style". With places ["Manhattan"] the name stays (unit test); negations and style
   words are excluded by the new system text.

For the stored briefs the two sets differ only in the rule line, because the briefs were written under the old
system text; the gain of S6 needs an A/B.

**S9 painted map words and S11 map choice.** Not rebuilt: the request (narration window and places) is the same
under both sets, only the system text changes. Inputs named by the review: the map moments at 63, 105, 166, 266
and 556 s of review_run3. Stored prompts repeat "dog sled team", "railway track" and "small train", the old
unlabelled examples, on a film where they also fit. The new examples (a sailing ship, a line of camels) cannot
fit that film, so a copied example would now be visible: needs an A/B, best on a second film.

**S13 motion prompt** (five stored clips, prompt rebuilt under both sets)

1. shot_003 ai_image. Old: "The picture shows: But on your old classroom map, it's a little box beside. The
   government's own atlas." Check failed on text. New: the line is absent (the still has no stored brief moment).
2. shot_054 ai_image. Old: "The picture shows: formed. A local family gave them a house ...". Check failed on
   layout, new objects and morphing. New: no narration in the prompt, one locked camera rule.
3. shot_087 ai_image. Old: "The picture shows: into town. Two rescues, one town ...". Failed on subject, layout,
   new objects, morphing. Same change.
4. shot_106 ai_image. Old: "... with the lines marked in flour., a football mom from". Failed on text and
   morphing. Same change.
5. shot_023 illustration. Passed under the old text. The illustration motion line is unchanged; the rules are
   the new positive ones. A regression here is possible: needs an A/B.

The old rules were a list of "No ..." and the new ones say what stays. Video models differ in how they take
either form, so the whole of S13 needs an A/B before it becomes the default.

**S14 map moments.** By reading only: the stored answers (`prove_moments.json`, `prove_moments2.json`) show no
fault of form. The change removes the niche from the role line and the "towns and coasts" hint.

#### A/B checks

These spend money and belong to another lane. Run each on a copy of the project folder, with Python as in the
lane notes (`cd "E:\coding projects\Vidbush\worktrees\fable-prompts" && PYTHONPATH=. python -m vidbush ...`).

| prompt | command | what to compare | expected gain |
|---|---|---|---|
| S1, S2, S3 (clause planner) | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume alaska_v3_open --force judge --cost-cap 5` | per AI shot in `work\shotlist.json`: `candidate.brief` place, era and season against the clause setting in `work\plan_v2.json` (old: bus clause in "Alaska, vast open terrain"); number of takes per shot and the share of `ai_check` reasons that name framing (old 50 of 78 failed takes); prompts with "Must keep" or "Clearly showing" in them (old 18 of 200, want 0); briefs with `not_a_still` and what they drew | high |
| S1, S2, S3 (classic) | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush resume dunkirk_base --force judge --cost-cap 5` (and `alaska_v2b`) | eras in `candidate.brief` across the film (old: 2020s 42 times, "unspecified", "Napoleonic era" on a 1940 scene); period look named in `candidate.prompt` (old 2 of 99 pre-1975 prompts); document subjects (old 20 of 166 briefs); shot_013 of dunkirk and shot_023, shot_112, shot_154 of alaska_v2b by eye | high |
| S1 with the judge group's check | same runs, read `ai_check` answers | a still of a role figure seen from behind, or of the real scene behind a document, must pass `subject`; if it fails, the two groups' texts disagree | medium |
| S6, S7 | `VIDBUSH_PROMPT_SET=fable1 PYTHONPATH=. python -m vidbush.art.prove --source <finished classic project> --review <new folder> --maps 0 --illustrations 6 --clips 0 --ai-clips 0 --image-cap 5` | in `art_report.json`: briefs with "then", "camera", "no " or a style word (old: 4 of the 6 read); variants rejected "bars painted at the frame edge" (old 9); picks that are maps (old 6 of 26); place names kept | medium |
| S9, S11 | same command with `--maps 5 --illustrations 0`, on a film that is not the test film | touches in the stored map prompts that the narration does not mention (a ship or camels would be a copied example); registration pass rate against version p5; spread of appeal scores | low |
| S13 | same command with `--maps 0 --illustrations 0 --clips 6 --ai-clips 6` | clip check pass rate by kind (old: ai_image 6 of 18, painted maps 0 of 5, illustrations 8 of 12); any regression on illustrations | medium |
| S14 | same command with `--maps 8`, read `prove_moments.json` | moments are places and regions, not routes; different regions | low |

#### Left alone, and why

- **S4 negatives** (`BASE_NEGATIVE`, `negative_prompt`, ai_images.py; `with_negative`, providers/image.py). The
  "Do not include: ..." sentence goes into the positive prompt only for providers with no negative field. The
  code comment records why (dropping it let text and logos into stills on a model that follows prose), and no
  stored reply shows harm from it. A change here is a guess without pictures.
- **S5** `shots.assembler.ai_prompt`. Its text is not what is sent to the image model. Its one useful rule, the
  look of the period, now reaches the image model through `_look`.
- **`build_prompt`** (ai_images.py). The original path and the operator regenerate use it; fable1 does not call
  it. Unchanged.
- **S8** `SCENE_SYSTEM` (art/common.py): 5 stored replies, all valid.
- **S10** `LEAD`, `TRACE_AGAIN`, `FIXED_RULES` (art/paint.py): registration passes since version p5.
- **S12** `CHECK_SYSTEM`, `CHECK_PROMPT` (art/clips.py): 35 clips, every reply held all five answers.
- **S15** audio/library.py: fixed library text built by a tool, not per film.
- **providers/image.py** adapters: transport only, no wording of their own beyond `with_negative`.
- **Limits of ruling B that are not wording** (none in the first 15 seconds, at most two in a row, at most 4
  seconds each): planner and picker rules, no still prompt can carry them.

Decisions taken away from the model and given to code under fable1: the period and the season of a planned
clause (written back over the reply), the style block and the anonymity sentence (added after the rewrite), an
absent thing in the place (stripped), a document in must show (dropped), and whether a retry needs a new brief
(only when the check names subject or setting).

#### Token count

Rough count, characters / 4, system text or fixed text only.

| prompt | old | new |
|---|---|---|
| S1 scene brief | 244 | 985 |
| S2 safety rewrite | 249 | 480 |
| S3 house style and band | 121 | 193 |
| S6 illustration picks | 221 | 662 |
| S7 illustration image prompt | 89 | 111 |
| S9 painted map words | 190 | 354 |
| S11 painted map choice | 126 | 209 |
| S13 motion prompt | 75 | 90 |
| S14 map moments (proving run) | 149 | 235 |
| total | 1464 | 3319 |

The group's fixed text grows by a factor of about 2.3, most of it in S1 and S6, where the old text gave no inputs, no reasons and no examples. Per still the cost moves the other way in two places: the safety rewrite now receives about 35 words in place of about 110 and returns as many, and a retry for framing, count, text or panels no longer asks a new brief (39 of 303 stored editor files held 2 or 3 briefs of one shot). S6 sends only eligible shots, which cuts its user text by the share of shots that are graphics or already have good real material. The image prompt itself is about 80 tokens longer (S3).

#### Independent check

A second pass compared the default prompt set with origin/v2/fix by code: the tree of that commit was
extracted (`git archive`) to `E:\coding projects\Vidbush\scratch\fable_prompts_stills_verify\orig`, and
`matrix.py` in that folder ran 1,891 cases on both trees (every constant; 1,800 stills over shot kind, brief
reply, rewrite reply, retry problem, letterbox, operator prompt and narration; the illustration, painted map,
appeal, motion, clip and map moment builders). Every text sent to a seat is byte for byte the same. The one
difference in the output is not sent text: a brief reply that carries `not_a_still` now keeps that key on the
stored candidate under either set (the default prompt never asks for it).

Changed by the check, all inside the fable1 branch: the band and full frame sentences no longer say "sky" (an
indoor crowd or a tall thing in a room was pushed outdoors); the S1 examples no longer break their own rules
(the canal example took a decade from nowhere against rule 4, the chess example listed a placeholder as a
person); "number" in S2 rule 3 became "written number" (it read against "every subject with its count");
"Every surface is plain" in S7 and S13 could flatten painted or filmed texture and now speaks of lettering
only; "People are anonymous figures" in S7 invited people into a landscape; `_ABSENT` kept deleting "no man's
land" from a place; a map or illustration clip took the brief of whatever other still the shot had selected;
the director was called with an empty shot list when no shot could take an illustration.

Open, for the lanes that own the code: `judge/ai_checks.py` still hands the full must show list to the
checker, so a document item that `_prompt_fable1` dropped can fail the still on `subject` until the check or
the planner drops it too. The classic planner's period is the first year of the beat's fact cards
(`shots/ideas.py` `era_from_facts`), a guess that fable1 now sends as a plan fact and writes back; a present
day shot in a beat that cites an old date gets the old period and its look. The A/B on a classic film should
read the eras for this.


---

### Search query builders

Review first (inventory and faults below), then the rewrites (from "Old and new, side by side" on). Scope: every place in `vidbush/source/*.py`, `vidbush/shots/ideas.py` (query building), `vidbush/plan/emit.py`, `vidbush/judge/director_loop.py` and `vidbush/review/fixes.py` that builds text for a search engine or a model. Two of the sites are model prompts (S1 requery, S13 segment chooser); the rest are plain code. A rewrite of a code builder is a second code path taken only when `prompt_set.active() == "fable1"`.

Evidence sources used: `E:\coding projects\Vidbush\output\<run>\work\{plan_v2.json,shotlist.json}`, the search cache `E:\coding projects\Vidbush\vidbush_tmp\data\source_cache\search\<adapter>\<key>.json` (each file holds the query as sent and the raw results), the segment records `...\source_cache\segments\<key>.json` (subject sent, frame times, reply), the run logs `C:\projects\vidbush_tmp\data\logs\{alaska,alaska_run2,alaska_run3}.jsonl` (message `requery`), and the reply cache role `cheap_classifier`. The analysis scripts are in `E:\coding projects\Vidbush\scratch\fable_prompts_search\` (`sent_queries.py`, `more_evidence.py`, `requery_logs.py`, `seg_sample.py`, `cache_roles.py`) with their outputs beside them (`*.out`).

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| S1 | `vidbush/judge/director_loop.py:58` `REQUERY_SYSTEM` and the user text at `:241` | model prompt: new queries for a shot whose first search had nothing usable | director (Sonnet 5.5, task `requery`) | "broader, concrete nouns: the place, the subject, the action. Drop styling words." Input: intent, must show, must avoid, queries tried, up to 4 judge reasons | `{"queries": [3 to 6]}`; code keeps at most 6, drops the ones already tried, sends them flat to every source | classic | system 75, user 120 to 220, reply 60 to 90 |
| S2 | `vidbush/judge/director_loop.py:260` `heuristic_queries`, word list `_STOP` at `:64`, `_ERA` at `:71` | code builder: requery fallback when the seat fails or returns nothing new | none | each tried query without styling and era words, its first two words, each must_show term alone, first four words of the intent and of the scene title | up to 6 flat queries | classic | none |
| S3 | `vidbush/source/base.py:173` `archive_query`, `:192` `archive_queries`; called from `registry.py:340` `sent_query` and inside `archive.py:126`, `wikimedia.py:389`, `nara.py:101`, `nasa.py:68`, `loc.py:99` | code builder: the query an every-word engine receives | none (search engines: Internet Archive, Wikimedia Commons text search, NARA, NASA, Library of Congress) | proper names first, then other specific words, 3 words in all (`keyword_words = 3`), plus the first year; second try without the year when the first is empty | search results; the sent form is also the search cache key | both | none |
| S4 | `vidbush/source/base.py:155` `keyword_query` | code builder: first N specific words, years removed | none (Chronicling America, `chronam.py:53`, N = 4) | every word must match | newspaper pages | both | none |
| S5 | `vidbush/source/registry.py:172` `shot_queries` | code builder: the shot's first 3 queries, or the first 8 raw words of the intent when it has none | none | flat queries for every source | queries | both | none |
| S6 | `vidbush/source/registry.py:257` `adapter_queries` with `QUERIES_PER_SHOT = 3` (`:67`), `:251` `thing_query` | code router: which queries one source sends; the real thing's name plus year leads on sources that hold named things | none | at most 3 queries per source per shot, round robin over the source's classes | queries per adapter | both | none |
| S7 | `vidbush/shots/ideas.py:444` `_queries`, used at `:491` (footage), `:513`, `:522`, `:531` (stills) | code builder: queries of a code-built idea (used when the director seat gives no idea for a beat) | none | joins place, one or two nouns, a view word, a decade label and a medium word; also `[noun, "film"]`, `[noun, "photograph"]`, `[noun, "historical"]` | up to 5 queries on the idea | classic | none |
| S8 | `vidbush/plan/emit.py:28` `flat_queries` (`QUERY_CAP = 8`, `CLASS_ORDER` at `:25`), used at `:300` | code builder: flattens the planner's per class queries into `Shot.queries`; the per class form is kept in `Shot.source_queries` | none | nothing new, order and cap only | flat list, 8 at most | V2 | none |
| S9 | `vidbush/review/fixes.py:50` `comment_query` (`QUERY_WORDS = 12`) | code builder: a query from the wanted part of an operator review comment | none | the operator's own words after "I want", "show", "use"; negations cut | one query added with `add_queries` | both | none |
| S10 | `vidbush/source/webimage.py:70` `newspaper_query`, `:141` `class_query` | code builder: appends "newspaper page" to a newspaper class query | none (Serper or Brave image search) | a page scan, not a photo | image results | V2 (per class queries) | none |
| S11 | `vidbush/source/chronam.py:47` `search_params`, `:35` `year_span` | code builder: exact phrase when the query without its year is 2 to 5 words, else S4; the year becomes a date range | none (loc.gov) | pages whose OCR text has the words | pages | both | none |
| S12 | `vidbush/source/wikimedia.py:137` `entity_names`, text search string at `:390` | code builder: names to resolve as Wikidata items (real thing name, then the query, then their proper name runs), then S3 plus `filetype:` | none (Wikidata, Commons) | the item's own media first, text search second | media of the named thing | both | none |
| S13 | `vidbush/source/segment.py:46` `SYSTEM`, `:105` user prompt, `:66` `subject_of` | model prompt with one contact sheet image: which sampled frames of a long video show the shot's subject | cheap_classifier (Gemini 3.8 Flash, task `segment`) | "Which frames show it: the thing itself on screen, not a title card, a presenter talking, a map or an unrelated scene?" | `{"frames": [best first], "best": n or 0}`; code uses `best`, then the first valid frame; 0 means the default cut is used | both | system 30, user 60 to 140 plus one image, reply 10 to 40 |
| S14 | pass through adapters: `youtube.py:594` (`ytsearch10:<query>`), `pexels.py:83`, `pixabay.py:71` (first 100 characters), `openverse.py:63`, `webimage.py:158` | no builder: the planned query is sent whole | none | nothing added or removed | results | both | none |
| S15 | `vidbush/source/base.py:200` `relevance`, `registry.py:431` `relevant` | code screen, not a query: a result that shares fewer than 1 in 3 of the query's specific words in its title, description and tags becomes a filler | none | ranking only | reordered results | both | none |

No stored requery reply exists in any reply cache (`cache_roles.py` read 242 director files: 147 restate, 70 clause plans, 11 ideas, none with only `queries`), so S1 is judged from the logged queries and from the queries stored on the shots.

#### Faults

**S3-a. A name of two or three words takes all three slots, so the situation is never sent.** Breaks ruling C and the review question "one noun becomes the whole query". `archive_query(query, 3)` fills the three slots with capitalised words first.
- `alaska_v3\work\plan_v2.json` clause c027, class web_video: planned "empty New York City streets Manhattan deserted", setting "present day, any, Manhattan, nearly empty city street with a few people". Sent "New York City". Stored answer `search\archive\1078d246e709645a5c883e97.json`: "Duck and Cover", "Nazi Concentration Camps", "The Child Molester (1964)".
- Same file, c004: "National Atlas of the United States map" is sent as "National Atlas United" (the name is cut inside itself and "map" is lost). `search\archive\606341379225311a1e15f221.json`: "Gerhard Richter (German, 1932 - )", "The Outsider (Analysis of the Self)". `search\nasa\690f6fb31f8fb6a39a3b75b0.json`: "GOES-S Rollout to Pad" three times.
- Same file, Toksook Bay clauses: five planned queries ("Toksook Bay Alaska village winter", "... aerial winter", "... snowmobile house", ...) all become "Toksook Bay Alaska".
- Counts (`sent_queries.out`): alaska_v3 486 planned queries, 301 of them on a shot whose setting names a season or weather, 94 carry such a word, 19 still carry it after `archive_query`. alaska_run3: 98, 57, 11. The specific words dropped most in alaska_v3 are map 29, ice 28, winter 25, village 20, field 20, sea 19, snow 16, frozen 16.

**S3-b. Different situations collapse into one sent query.** Breaks ruling C; also wastes the planner's work (it wrote 2 or 3 queries per class so that they differ).
- `dunkirk_v3\work\plan_v2.json`: 339 distinct planned queries become 259 sent ones. "British soldiers digging defensive positions Dunkirk 1940", "British soldiers queue Dunkirk beach 1940", "British soldiers queueing Dunkirk dunes 1940" and "British soldiers resting Dunkirk dunes 1940" are all sent as "British soldiers Dunkirk 1940". "Dunkirk evacuees arriving Dover 1940" and four more become "Dunkirk evacuees Dover 1940".
- Words dropped most in dunkirk_v3: troops 27, soldiers 24, evacuation 16, beach 15, boats 12, ships 10, destroyer 9. In dunkirk_base: soldiers 20, troops 14, destroyer 9, beach 8, sand 8, queue 7.

**S3-c. A month, a nationality adjective or a sentence-initial capital counts as a name and pushes the subject out.** Breaks ruling C.
- dunkirk_v3 c003, class archive: "German infantry advance France May 1940" is sent as "German France May 1940" (no subject, no action). `search\archive\e1f912d5c1088a8905b50bad.json`: first result "Pink Floyd Goodbye Blue Sky London Blitz".
- dunkirk_v3: "French prisoners marched Dunkirk June 1940", "French soldiers Dunkirk perimeter June 1940" and three more are all sent as "French Dunkirk June 1940".

**S3-d. Digits and short words are removed from names and headlines, which changes what is asked.** Review question: clear instruction to the engine.
- alaska_v3 c017, class newspaper: "Texas No Longer Largest headline 1958 Alaska statehood" is sent as "Texas Longer Largest 1958" ("No" is under three letters, "Alaska statehood" does not fit). `search\archive\eb25d0b638b725e26c87c859.json`: "MAJESTIC 12 Files". `search\nara\876982f1d5eb7565cd5d2592.json`: "Hurricanes Puerto Rico [1956]".
- alaska_run3 shot_006: "49-star American flag archival photo" is sent as "star American flag". `search\archive\efe13415fc0677a6c5e02fad.json`: "Voyage to the Planet of Prehistoric Women", "Boys Beware", "Communism".
- alaska_run3 shot_001: "Interstate 10 traffic aerial" is sent as "Interstate traffic"; "I-10 desert highway trucks driving" as "desert highway trucks".

**S3-e. Nothing narrower is tried first and nothing wider than a year drop is tried after.** `archive_queries` has two steps (with year, without year). The every-word engines return nothing for long queries, which is why the cap exists, but the cap is applied before any search instead of after an empty one. Of 499 cached lookups for alaska_run3 sent forms on archive, nara and nasa, 304 are empty; dunkirk_v3 42 of 74; alaska_v3 137 of 221 (`sent_queries.out`, lines "cache hits"). By reading only for the proposed order (situation form first, then the present form): no stored search shows what a four or five word situation form returns.

**S7-a. A code-built idea sends one bare noun.** Breaks ruling C directly. `_queries` builds `[noun, "film"]`, `[noun, "photograph"]`, `[noun, "historical"]`, `[noun, "close up"]`; S3 then removes the medium word because it is in `GENERIC_WORDS`.
- `alaska_run3\work\shotlist.json` shot_024, intent "Archival footage of people, 1950s.", queries "people 1950s archival footage", "people film", "people historical". Sent "people". `search\archive\a361b65569f4758cb1147155.json`: "pnl-instl", "Sky Cinema Select", "Bbc America", "GoLogoC". The shot ended as an AI still with flags `no_match_accepted`, `below_floor`.
- Same file, shot_043 "Close detail photograph of a truck.": "truck photograph" and "truck close up" are sent as "truck". `search\archive\3852bfdbb7d1d9df5c184f2d.json`: "Norm Macdonald Live", "Hitman 2 (PC)", "Rick Astley Never Gonna Give You Up".
- Same file, shot_027 "Footage of a bay, 2020s.": "bay footage", "bay documentary" are sent as "bay". `search\archive\916e829df487ab19ee9ac605.json`: "About Bananas", "Banjo-Tooie (N64)".
- `dunkirk_base\work\shotlist.json` shot_040 "Archival footage of men, 1940s.": "men film", "men historical". shot_010: "Dunkirk film", "Dunkirk historical" (this prompt-free builder is the only place where the film's place is the whole query).
- Counts: alaska_run3 has 11 such shots and 25 one-word sent queries; dunkirk_base 9 shots and 14; alaska_run2 14 shots.

**S7-b. The video topic sentence is used as the subject when a beat has no noun.** Breaks ruling A in spirit (narration words as the query) and ruling C. `footage_ideas` and `still_ideas` fall back to `bc.topic`.
- `alaska_run2\work\shotlist.json` shot_053: "Alaska is about as wide as Interstate Ten is long people film", "Alaska is about as wide as Interstate Ten is long archival footage". shot_029, shot_031 and shot_068 carry the same sentence. S3 sends "Alaska Interstate Ten" for all of them.

**S7-c. The decade label is put in the query as a word ("2020s", "2010s").** No title carries it. alaska_run3 shot_027 "bay 2020s footage", shot_083 "sea crews 2010s footage", shot_087 "sea town 2010s footage" (`search\archive\eebca9109f00d1dceb192daa.json` for "sea town 2010s": one result, "Gerhard Richter (German, 1932 - )"). A present day shot needs no period word; a past one needs the year or decade the script gives, not a label derived from the upload era.

**S1-a. The prompt asks for nouns and for broader queries, the opposite of ruling C and of the director's own rule "most specific first, era correct" (`vidbush/shots/seat.py:55`).** "Prefer broader, concrete nouns: the place, the subject, the action. Drop styling words."
- Year share of logged requery queries: alaska 6 percent of 311, alaska_run2 11 percent of 588, alaska_run3 27 percent of 207 (`requery_logs.py`).
- `alaska_run3.jsonl`, requery for shot_004 (intent: hands unrolling a large paper atlas map on a table, a finger tracing the lower left corner): "finger pointing at map", "man studying old world map", "unfolding map", "cartographer examining map on table". Shared noun "map", no period, no setting.
- `alaska_run2.jsonl`, shot_002 (an old printed atlas with the Alaska and Hawaii insets): "hands flipping book pages close up", "person looking at paper road atlas", "librarian turning pages of large book". shot_008 (a 1950s newspaper press): "typewriter keys close up hands typing", "journalist typing on typewriter black and white".

**S1-b. The model is asked for a decision it has no information for: it sees no narration, no topic, no period, no place, no medium (film or still), and not one title of what the failed searches returned.** Review question 4. It invents the period.
- `dunkirk_base\work\shotlist.json` shot_029 (queries 4 and 5 are the requery's): "World War II bombing raid aerial footage", "1944 troops advancing across field newsreel" for a film about May and June 1940. shot_027: "bombed harbor 1941 archive photo". shot_050: "World War II naval convoy Atlantic newsreel", "1940s cargo ship harbor dock" for small boats crossing the Channel. shot_040: "1940s factory workers black and white".
- `alaska.jsonl` shot_008: the first queries say "Anchorage statehood celebration 1958"; the requery writes "Alaska statehood celebration 1959" and "Anchorage celebration crowd 1959".
- `alaska_run3.jsonl` shot_024: "1950s family picnic home movie", "1950s shoppers department store", "1950s children playing neighborhood" for a film about Alaska.

**S1-c. Half of the reply is never sent.** Review question 7. The prompt asks for "3 to 6 short queries"; `source_shot` passes them as a flat list and `adapter_queries` returns `qs[:QUERIES_PER_SHOT]`, which is 3. alaska_run3: 33 of 35 requeries returned 6 queries; alaska_run2: 98 of 98. The model is not told that order matters.

**S1-d. No purpose, no reader, no example.** The prompt does not say that some sources are archives that match every word and others are stock libraries that match descriptions, so the same six queries go to both. "Short" is not defined; logged queries run from 2 to 13 words, most 5 to 7. By reading only for the effect of the missing examples.

**S1-e. Yield.** alaska_run2: 76 of 98 requeries added no candidate (mean 0.9 new per requery). alaska: 6 of 59. alaska_run3: 0 of 35 (mean 7.0). The run 2 log does not say whether the searches were empty or the budget was spent, so this is context for S1-a to S1-c, not a fault on its own.

**S2-a. The fallback removes the period on purpose and sends two-word and one-word queries.** Breaks ruling C. By reading only for live effect: the three logs have no "requery seat failed" line, so the fallback did not run in the stored runs. Computed offline on stored shots (`more_evidence.out`): alaska_run3 shot_003, tried "Hawaii map 1950s photograph", gives "Hawaii map", "map", "Hawaii", "map Hawaii". shot_002 gives "classroom pull", "school wall", "roll down". shot_005 gives "National Atlas", "USGS National", "US map".

**S5-a. A shot without queries searches with the first eight raw words of its intent, shot-size words included.** Breaks ruling C (the cut usually removes the subject). By reading only for live effect; computed on stored intents: alaska_run3 shot_001 gives "Wide shot of highway traffic on a long", shot_004 "Medium shot of hands unrolling and smoothing a", shot_002 "Close view of an old pull down classroom".

**S13-a. The subject text given to the frame chooser carries things no frame can show, and the prompt demands "the thing itself".** Review questions 1 and 4. `subject_of` sends the real thing's name, or must_show plus the whole intent cut at 300 characters. In V2 the intent is the planner's `subject`, which includes the overlay and the purpose.
- Of 125 answered records sampled from `source_cache\segments\`, 78 say no frame shows it; in the reply cache 461 of 744 segment replies have `best` 0.
- `segments\05412b8e2fd4e799c6819fb1.json`: subject "A frozen Bering Sea shoreline in January, the date on screen.", 20 frames, reply `{"frames": [], "best": 0}`.
- `segments\0623fe2e12b8f3abf9377103.json`: "The same island nearly deserted: an empty Manhattan street with only a few tiny figures, a big number over it.", reply none.
- `segments\0476222bf91a156fb07193c0.json`: "A small cargo plane flying low over a huge roadless valley, hinting that distance decides how goods travel.", reply none.
- `segments\0449b180ead5496d80541045.json`: the intent ends "framing leading toward the next scene's story of Nome".
- Classic intents hold two pictures ("Wide shot of X, then a medium shot of Y"); the chooser returns one time for both (`segments\074c29c98452e7c4022abd5c.json`, a house on a snowy lane, then a key handed over: `{"frames": [2], "best": 2}`).

**S13-b. The prompt does not carry ruling C.** It asks which frames show the subject, not which frames show it in the right period, season and setting; it names a title card, a presenter and a map as wrong but not a modern re-enactment, a colourised or film-poster frame, or the right place in the wrong season. By reading only: the records store frame times, not the sheet, so no stored reply can be checked against its picture. The real thing form does give the date ("British troops waiting on beach at Dunkirk (event, 1940, Dunkirk)", `segments\00a6294a79e024d2462cb619.json`), the must_show form does not.

**S13-c. The prompt does not say what the answer is used for.** The window that is cut is centred on the chosen frame (`segment.centred`, called from `base.py:553`, `youtube.py:457` and `segment.focus_window`), so the model should prefer a frame whose neighbours show the same scene; the prompt gives neither the shot length nor the spacing of the frames. In 13 of 287 replies with frames, `best` is not the first of `frames`, and 9 replies list all 20 frames. By reading only for the effect on the cut.

**S13-d. Reply format: sound, with two small leaks.** No repair retry in 744 replies (no occurrence above 0). Two replies give numbers as strings (`cheap_classifier\04\0435f819...json` `{"frames": ["1"], "best": "1"}`), which `pick` already accepts. One reply uses 0 as a frame (`cheap_classifier\04\046daa72...json` `{"frames": [0], "best": 0}`). `frames` is read only when `best` is invalid, so it can stay but should be capped ("at most 5").

**S6-a. Every archive class query goes to every archive class source, whatever the source holds.** Review question 7 (paid or budgeted searches that cannot succeed). NASA's library receives "Dunkirk evacuation beach 1940" (`search\nasa\17b1eb6cdcec6dc90607990d.json`, empty), "British soldiers Dunkirk 1940", "Anchorage Daily Times 1958"; for "National Atlas United" it answers "GOES-S Rollout to Pad". This is routing, not wording, and is listed so the rewriter does not try to fix it in the query text.

**S15-a. The relevance screen ranks by shared words in the title, which is the shared noun test of ruling C in code.** 2394 "off-topic results demoted to fillers" lines in `alaska_run3.jsonl`. Not a query builder and not in this lane's scope to change; it matters to the rewrite because it scores results against the planned query, so a longer situation query lowers the share a good result reaches (2 of 6 passes, 2 of 8 does not).

#### Rulings not reaching this group's models

- **C (fit by situation: period, season, setting):** S1 should carry it and says the opposite ("broader, concrete nouns"). S13 should carry it (which frames show the subject in the right period and setting) and does not. The code builders S2, S3, S5 and S7 remove the words that state the situation; they need a fable1 path that keeps one setting or action word and the year next to the name.
- **B (fill order; an AI still only after real pictures):** S1 is the last real search before the shot is converted to an AI still (`director_loop.py`, attempt 2 is the requery, attempt 3 converts). The prompt should say that a fitting real picture of the same situation is wanted and that a loose real picture (same period and place, another moment) is a valid second aim, in that order. It says neither.
- **A (no narration typed over footage):** not a search matter, but S7-b sends a narration sentence as a query; the fable1 path must never use `bc.topic` as a subject.
- **F (no face cut by a crop):** S13 could prefer a frame where a named person's face is whole. Low value; leave out unless free.
- **D, E, G, H:** not for this group. G is enforced in code after sourcing (`plan_shot`, the recent set). H could reach S1 as one clause ("this shot is in the first 60 seconds") only if the user text gains the shot's start time; optional.

#### What a rewrite should do, per site

- **S3 (fable1 code path in `base.archive_query` and `archive_queries`):** keep a run of capitalised words as one name and never cut inside it; do not treat a month or a sentence-initial common word as a name; keep tokens with digits ("49-star", "I-10", "Interstate 10") and short words inside a name or headline; after the name keep at least one non-name word in the query's own order (the action or setting word) before the year; try that form first and fall back to the present three-word form, then to the form without the year, only when a step finds nothing. `registry.sent_query` and `replay.py:127` use the same function for the cache key, so the key follows without further change, and the two sets do not share cached searches.
- **S1 (`REQUERY_SYSTEM_FABLE1` and a fable1 user text):** state the purpose and the reader (a search on film archives, encyclopedias, the open web and stock libraries; only the first three queries are sent, best first); ask for the same moment by situation (who or what, doing what, where, when, in which season or light), then the same period and place at another moment; forbid a year, place or name that the input does not give; add to the user text the narration of the shot, the film's topic and period, the medium wanted, the real thing if any and the titles of the rejected candidates with the judge's reason. Reply format unchanged: `{"queries": [...]}`. Two labelled examples from different subjects, neither about the test films.
- **S2 and S5 (fable1 branches):** keep the year or decade and the place; no query of fewer than two specific words; S5 builds from the intent's specific words after the leading shot-size phrase, not the first eight raw words.
- **S7 (fable1 branch in `_queries` callers):** every query holds the noun plus a place or a year plus, when the beat has one, an action word; drop the `[noun, medium]` forms; never use the topic sentence; no decade label for present-day beats.
- **S13 (`SYSTEM_FABLE1`, fable1 prompt and subject text):** say what the answer is used for (a stretch centred on the chosen frame is cut, the shot is N seconds long, frames are M seconds apart); ask for the subject in its period and setting and name the wrong kinds (re-enactment or feature film when a real event is wanted, wrong season, title card, presenter, map); under fable1 `subject_of` drops clauses about overlays and purpose and uses the first picture of a two-picture intent. Reply format unchanged; `frames` capped at 5.

#### Sound, leave alone

- **S8 `flat_queries`:** order and cap only; the per class form is what sourcing reads (`Shot.source_queries`).
- **S9 `comment_query`:** the operator's own words, already limited to the wanted part.
- **S10 `newspaper_query`:** adds the medium, removes nothing.
- **S11 `search_params`:** exact phrase first, year as a date range. loc.gov answers this connection with a bot check (DECISIONS, "V2: sources"), so there is no stored result to judge it by; by reading it already asks by phrase and year.
- **S12 `entity_names`:** resolves the named thing first with kind, date and place as tie breaks; its text search fallback inherits the S3 faults and gains from the S3 path.
- **S14 pass through adapters:** the planned query reaches the engine whole.
- **`thing_query` in S6:** name plus year, the form archives index a named thing under.

#### Old and new, side by side

Every new path is taken only when `prompt_set.active() == "fable1"` (or through `prompt_set.choose` at call time). With the setting empty the output is what `origin/v2/fix` gives: `tests/test_prompts_fable_search.py` compares against values produced by running the same cases on that tree. Site ids are the inventory's.

**S1. `vidbush/judge/director_loop.py`: `REQUERY_SYSTEM` and `REQUERY_SYSTEM_FABLE1`; user text in `requery_queries` and `requery_user_fable1`.**

Old system:

```
You are the director of a long-form documentary. Stock and archive searches for one shot found nothing usable. Using the judge's reasons, write new search queries that will find usable footage or stills. Prefer broader, concrete nouns: the place, the subject, the action. Drop styling words. Be concise. Reply with strict JSON only: {"queries": ["query", ...]} with 3 to 6 short queries.
```

Old user text:

```
Shot intent: <intent>
Must show: <must_show>
Must avoid: <must_avoid>
Queries tried: <queries>
Judge reasons: <up to 4 reasons>
```

New system:

```
You write search queries for the picture researcher of a long-form documentary. The first searches for one shot found nothing the judge could accept. Yours is the last search before the shot falls back to a generated still, so a real picture that fits is the aim. Your queries go unchanged to film archives and encyclopedias, which match titles and catalogue words, and to web video and stock libraries, which match descriptions. Only the first three are sent, so put the best first.

What you get:
- Film: the title. It usually names the subject, place and period of the whole film; when it is only a line of narration, take it as one more line of context.
- Scene: the chapter title, a rough hint only. When it names something the narration does not, follow the narration.
- Narration: the words spoken over this shot. The picture must fit this moment.
- Shot: what the director wanted to see. Wanted as: film or still.
- Real thing: the named person, place, document, object or event the shot is about, when there is one.
- Must show, Must avoid: the judge's checklist.
- Queries tried: already sent. Do not repeat one or only reorder its words.
- Found and rejected: titles the tried queries returned, each with its source and the judge's reason.

How to write the queries:
1. Queries 1 and 2 ask for the same moment by its situation: who or what, doing what, where, and when (the year or decade, and the season or time of day when the input gives one). A picture fits by its situation, not by a noun it shares with the narration. A query of one or two bare nouns returns any picture of that noun from any place and year, which is what failed.
2. Query 3 asks for the same place and period at another moment: the people, street, ship, building or landscape around this event, in that year. A real picture that fits loosely is the second best result.
3. Take every year, place and name from the input. When the input gives no year, write none. Do not guess a period and do not move the shot to a better known event.
4. Read the rejection reasons. A reason about the picture (wrong subject, wrong period, wrong place) means the tried words attracted it: change those words. A reason about the copy (watermark, logo, captions, low resolution) means the subject words were right: keep them and change the other words (the medium word, the word for the action), so that another copy of the same thing is found.
5. Each query is 3 to 7 plain search words, no quotes, not a sentence. No styling words such as cinematic or dramatic. Use a medium word (newsreel, photograph, front page) only when it narrows the search to what the shot wants.

Example (film: the 1906 San Francisco earthquake; narration: By noon the fire had reached Market Street; tried: fire, San Francisco earthquake; rejected: a modern wildfire, wrong subject):
{"queries": ["Market Street San Francisco fire 1906", "San Francisco 1906 crowd watching buildings burn", "San Francisco 1906 refugees ruins street"]}
Example (film: deep sea fishing today; narration: The crew haul the nets before dawn; tried: fishing boat; rejected: a harbour postcard, wrong subject):
{"queries": ["trawler crew hauling nets on deck night", "fishermen pulling net trawler deck dawn", "trawler at sea crew working on deck"]}

Reply with strict JSON only: {"queries": ["query", ...]} with 3 or 4 queries, best first.
```

New user text (a line is left out when its value is missing):

```
Film: <script title>
Scene: <scene title>
Narration: <the beat's words>
Shot: <intent>
Wanted as: film | still
Real thing: <name (kind, date, place)>
Must show: <must_show>
Must avoid: <must_avoid>
Queries tried: <queries>
Found and rejected:
- <title> (<source>: <reject reason or judge reason>)   up to 4 distinct titles, no generated picture
```

What changed and why: the old text asked for "broader, concrete nouns" and gave no film, narration or found titles, so the seat wrote noun queries and invented the period. The new one states the purpose (last real search before a generated still, ruling B), who reads the queries, that three are sent, asks for the situation (ruling C) and then for the same place and period at another moment, and forbids any year, place or name the input lacks. The reply shape `{"queries": [...]}` and the parser are unchanged. A generated picture is not listed as a search result.

**S2. `director_loop.py`: `heuristic_queries` and `heuristic_queries_fable1` (code, the requery fallback).**

```
old   each tried query without styling and era words; its first two words; each must_show term alone;
      the first four words of the intent and of the scene title
      shot with queries "Texas No Longer Largest headline 1959", ... gives
      "Texas No Longer Largest headline", "Texas No", "newspaper Alaska", "Alaska statehood", ...
new   each tried query without styling words; the must_show terms together; the intent's subject; each with
      the year the shot names; a query under two specific words (medium words not counted) is not written
      same shot gives "Alaska statehood headline Texas loses title 1959",
      "headline text Texas No Longer Largest newsprint 1959", "newspaper headline reading Texas No Longer Largest 1959"
```

What changed and why: the old fallback removed the period on purpose and wrote one and two word queries. The new one keeps the year, writes no bare noun and leaves the scene title out (a chapter name is often not what the shot shows). A shot that has only a bare noun gets no fallback query; the search then repeats the tried ones from the cache and the shot goes on to its next step.

**S3. `vidbush/source/base.py`: `archive_query`, `archive_queries` and `archive_query_fable1` (code; Internet Archive, Commons text search, NARA, NASA, LoC). `wikimedia.py` lets its text search try all the forms (3 under fable1, 2 before).**

```
old   capitalised words first, then other specific words, 3 in all, plus the first year; then the same without the year
      "empty New York City streets Manhattan deserted"   sends  "New York City"
      "German infantry advance France May 1940"          sends  "German France May 1940", then "German France May"
      "49-star American flag archival photo"             sends  "star American flag"
new   the first name is kept whole (joined by of, the, No and short numbers); a later name is kept while the
      names fit in 4 words, a longer one by its first two words and never cut at a joiner; a month beside a
      year or a lone capitalised common word is not a name; a token with a digit stays; words until 4 are kept
      and at least one that is not a name (a link word such as across or beside is not one); then the year.
      The two old forms follow, each sent only when the form before it finds nothing.
      "empty New York City streets Manhattan deserted"   sends  "empty New York City Manhattan", then "New York City"
      "Russian tanker Renda Nome Alaska 2012"            sends  "Russian tanker Renda Nome Alaska 2012", then the old two
      "Manhattan aerial Central Park to Battery"         sends  "Manhattan Central Park"
      "German infantry advance France May 1940"          sends  "German infantry advance France 1940", then the old two
      "49-star American flag archival photo"             sends  "49-star American flag", then "star American flag"
```

What changed and why: the old form sent the name and dropped the situation, so four planned situations at one place became one search (ruling C). The new form leads with name, one action or setting word and the year; because the old forms stay as the fallback, nothing found today is lost and the cost is one more request when the first form is empty. `registry.sent_query` and `replay.py` call the same function, so the search cache key follows.

**S5. `vidbush/source/registry.py`: `shot_queries` and `intent_queries_fable1` (code; a shot with no queries).**

```
old   the first 8 raw words of the intent:  "Medium shot of hands unrolling and smoothing a"
new   the specific words of the intent's first clause without shot-size words, and of must_show, each with the
      intent's year:  "hands unrolling smoothing large paper atlas", "hands handling large atlas map finger"
      (under two specific words: the old form, so a shot with an intent always searches)
```

What changed and why: the shot size led the query and the cut removed the subject.

**S7. `vidbush/shots/ideas.py`: `_queries` lists in `footage_ideas` and `still_ideas`, and `situation_queries_fable1` with `_beat_name` (code; ideas built when the director seat gives none).**

```
old   [place, nouns, view, decade, medium], [nouns, view, decade, medium], [place, noun], [noun, "film"],
      [nouns, "historical"]; detail still: [noun, medium], [noun, decade], [noun, "close up"]
      beat "...Past the truck stop at Coldfoot..."  gives  "truck photograph", "truck 2020s", "truck close up"
new   [name, nouns, action, season, year], [name, nouns, another noun of the beat, season, year],
      [name, noun, year, medium]
      name: the town or landmark; else the proper name beside the noun in its sentence, with the wider area
      year: the year the beat gives, else the era's decade for a beat before 1990, else nothing
      same beat  gives  "Coldfoot Alaska truck close up", "Coldfoot Alaska truck close up photograph"
```

What changed and why: the old lists paired the noun with a medium word, which the archive form strips, so one bare noun was sent. The new lists never hold a noun alone or a noun with only a medium word, put no decade label on a present-day beat, and never use the topic sentence as the subject (its name is the context only when the beat gives no name, setting, action or season). When the beat gives nothing at all the old list is kept, so an idea always has queries. The name is looked for one sentence at a time, so the last word of one sentence and the first of the next are never joined into a name.

**S13. `vidbush/source/segment.py`: `SYSTEM` and `SYSTEM_FABLE1`; user prompt in `ask` and `ask_prompt_fable1`; `subject_of` and `visible_intent`.**

Old system:

```
You help a documentary editor find the right part of a long video. You see numbered frames sampled in time order. Reply with JSON only.
```

Old user text:

```
20 numbered frames sampled in time order from one video titled "<title>". The shot needs: <subject>.
Which frames show it: the thing itself on screen, not a title card, a presenter talking, a map or an unrelated scene? Reply {"frames": [the frame numbers that show it, best first], "best": the best frame number, or 0 when none shows it}.
```

New system:

```
You help the picture researcher of a documentary find the right part of a long video. You see one contact sheet of numbered frames sampled in time order. A stretch of the video around the frame you choose is cut out and offered to the editor for one shot. When you choose none, a stretch is cut by a fixed rule instead, without anyone looking at it. Reply with JSON only.
```

New user text (frame spacing and shot length are filled in by code):

```
20 numbered frames from one video titled "<title>", in time order, about 12 seconds apart. The shot is 4 seconds long. The shot needs: <subject>.
A frame counts when it shows that subject itself, in the period, season and setting those words give. These do not count: a title card or a screen of text, a presenter or an interview, a map or diagram (unless the subject is one), a re-enactment or feature film scene when a real past event is wanted, and the right place in the wrong season or era.
Prefer a frame whose neighbours show the subject too, because the stretch cut out is longer than one frame. When no frame shows the subject itself, choose the frame that shows its setting in the right period (the same place and season without the exact action): that is better than the blind default. Answer 0 only when no frame is from the right setting at all.
Reply {"frames": [up to 5 frame numbers that count, best first; empty when none counts], "best": the best frame number (the setting frame when none counts), or 0 when no frame is from the right setting}.
```

Subject text:

```
old   must_show; the whole intent:  "A frozen Bering Sea shoreline in January, the date on screen."
new   must_show; the first picture of the intent without overlay and purpose clauses:
      "A frozen Bering Sea shoreline in January"       (the real thing form "name (kind, date, place)" is unchanged)
```

What changed and why: the seat was asked for "the thing itself" while the subject carried things no frame can show, and 461 of 744 stored replies chose no frame. It now knows what the answer does (a stretch around the frame is cut, 0 means a blind default), is asked for the subject in its period, season and setting (ruling C) with the wrong kinds named, and for the right setting when the exact moment is not there (ruling B: a loose real picture before a blind one). Reply shape and `pick` are unchanged; `frames` is capped at 5 in the wording. Under fable1 the stored answer (`source_cache\segments\<key>.json`) is keyed with the set name, so an answer the old question got is never reused for the new one (a real thing subject is the same text under both sets).

Decisions moved out of a prompt: none of the new texts asks for a judgement the inputs cannot support. The old requery asked the seat to choose a period with no film or narration in front of it; that is now forbidden in words and the facts are supplied. Ruling F (no face cut by a crop) is not carried by S13: the seat picks a time, not a crop.

#### Offline checks

No provider or network call was made. Code builders were run on the stored inputs under both sets (`E:\coding projects\Vidbush\scratch\fable_prompts_search\offline_check.py`, output `offline_check.out`). For the two model prompts the stored input was rebuilt and the expected reply reasoned through; no requery reply is stored and the contact sheets are not stored, so every claim about a model reply below needs an A/B.

**S3 (computed).**

| stored input | old sent forms | fable1 sent forms |
|---|---|---|
| alaska_v3 c004 "National Atlas of the United States map" | "National Atlas United" (stored answer: "Gerhard Richter") | the whole title with "map", then the old form |
| alaska_v3 c017 "Texas No Longer Largest headline 1958 Alaska statehood" | "Texas Longer Largest 1958" (stored answer: "MAJESTIC 12 Files") | "Texas No Longer Largest headline 1958", then the old two |
| alaska_v3 c027 "empty New York City streets Manhattan deserted" | "New York City" (stored answer: "Duck and Cover") | "empty New York City Manhattan", then "New York City" |
| dunkirk_v3 c001 "British soldiers queue Dunkirk beach 1940" | "British soldiers Dunkirk 1940" | "British soldiers queue Dunkirk 1940", then the old two |
| dunkirk_v3 c003 "German infantry advance France May 1940" | "German France May 1940" (stored answer: Pink Floyd) | "German infantry advance France 1940", then the old two |
| alaska_run3 shot_006 "49-star American flag archival photo" | "star American flag" | "49-star American flag", then the old form |
| alaska_run3 shot_001 "Interstate 10 traffic aerial" | "Interstate traffic" | "Interstate 10 traffic", then the old form |

The four "British soldiers ... Dunkirk 1940" situations now send four different first forms (digging, queue, resting). Unchanged where the old form was already a situation ("Dunkirk evacuation beach 1940"). Known limits: c027 keeps "empty" and drops "streets" and "deserted" (one situation word beside two names); a second name of three words beside a two word first name is dropped ("Winston Churchill addressing House of Commons June 1940" sends "Winston Churchill addressing 1940", then the old forms). Needs an A/B: what the engines return for a four or five word form; when it is empty the old form runs, so the worst case is one wasted request per query.

**S7 (computed from the same run's `script.json`).**

| stored input | old queries (sent form in brackets) | fable1 queries |
|---|---|---|
| alaska_run3 shot_043, beat b021 (truck stop at Coldfoot) | "truck photograph", "truck close up" ("truck": "Norm Macdonald Live") | "Coldfoot Alaska truck", "Coldfoot Alaska truck close up" |
| alaska_run3 shot_027, beat b011 (count began in Toksook Bay, frozen ground) | "bay 2020s footage", "bay footage" ("bay": "About Bananas") | "Toksook Bay frozen", "Toksook Bay workers frozen", "Toksook Bay footage" |
| alaska_run3 shot_024, beat b010 (counting the people in the villages) | "people film", "people historical" ("people") | "people counting 1950s", "people 1950s" |
| alaska_run3 shot_003, beat b001 | "map photograph", "map historical" | "Hawaii map 1950s" |
| alaska_run3 shot_019, beat b007 | "lakes film", "lakes historical" | "Alaska lakes 1950s" |
| dunkirk_base shot_010, beat b004 | "Dunkirk film", "Dunkirk historical" | "Dunkirk 1940s", "Dunkirk boats 1940s" |
| dunkirk_base shot_050, beat b026 | "boats film", "boats ships historical" | "Royal Navy boats ships steering 1940s", "Royal Navy boats ships crews 1940s" |

The judge's stored reasons for shot_027 and shot_043 name exactly the missing words ("instead of Toksook Bay, Alaska", "do not depict the Dalton Highway"); the new queries carry the place. Still weak: shot_024 has no name in its beat, so "people counting 1950s" is only a little better than "people", and its decade comes from the era carried forward from an earlier beat (the beat itself is present day). That era rule is `beat_contexts`, not a query builder, and is unchanged.

**S1 (user text rebuilt; reply reasoned, needs an A/B).** For "Queries tried" only the first three stored queries were used.

- alaska_run3 shot_004 (hands unrolling an atlas map). Old reply (log): "finger pointing at map", "unfolding map", "man studying old world map". New input adds the narration ("The government's own atlas drew Hawaii at full size...") and the found titles. Rule 1 asks for who, doing what, where and when, and says a one or two noun query is what failed, so "unfolding map" should not come back; rule 3 forbids a year the input lacks. Expected: queries about a printed United States atlas with inset maps, on a table.
- alaska_run3 shot_015 (headline Texas No Longer Largest, 1959 front page). The found list shows "Alaska Becomes 49th State - 1959 (youtube: channel_logo)". Rule 4 (a reason about the copy means the subject words were right) should keep the subject and ask for another holding, for example a front page by its date, instead of drifting to "vintage newspaper front page close up" as the old reply did.
- alaska_run3 shot_024 (people, 1950s). Old reply: "1950s family picnic home movie", "1950s shoppers department store". The new input gives the film title and the narration about counting people in the villages, and rule 3 forbids moving the shot to a better known scene. Expected: village and census queries. The "1950s" in the intent is itself wrong (see S7) and the seat may keep it: the narration gives no year, so the prompt cannot correct it.
- dunkirk_base shot_029 (a war, 1940s). Old reply: "1944 troops advancing across field newsreel", "ruined city after bombardment 1945". The narration names a Royal Navy vice-admiral and the harbour; rule 3 forbids 1944 and 1945, which are not in the input. Expected: Royal Navy headquarters or harbour queries in 1940 or the 1940s.
- dunkirk_base shot_050 (boats and ships, 1940s). Old reply: "World War II naval convoy Atlantic newsreel", "landing craft Normandy 1944 beach". The narration (civilians steering their own boats, the Royal Navy requisitioned the little ships) gives the situation; "Atlantic" and "Normandy 1944" are forbidden by rule 3. Query 3 (same place and period, another moment) gives the loose real picture ruling B wants before an AI still.

Risk to watch in the A/B: the film title of both test scripts is a narration sentence, not a topic ("In the summer of nineteen forty, a third of a"), so "Film:" gives less than the prompt promises on these two projects.

**S2 and S5 (computed, same five shots).**

| shot | S2 old | S2 fable1 | S5 old | S5 fable1 |
|---|---|---|---|---|
| alaska_run3 shot_004 | "hands unfolding", "finger tracing", "atlas pages" | "atlas pages turning", "hands handling large atlas map finger tracing", "hands unrolling smoothing large paper atlas map" | "Medium shot of hands unrolling and smoothing a" | "hands unrolling smoothing large paper atlas" |
| alaska_run3 shot_015 | "Texas No", "newspaper Alaska", "Alaska statehood" | three queries, each with the headline or statehood and 1959 | "Close detail of a newspaper headline reading Texas" | "headline text Texas No Longer Largest 1959" |
| alaska_run3 shot_024 | "people" | none | "Archival footage of people 1950s" | the same (under two specific words) |
| dunkirk_base shot_029 | "war", "war film" | none | "Wide establishing archival footage of a war 1940s" | the same |
| dunkirk_base shot_050 | "boats ships", "boats", "ships" | "boats ships 1940s" | "Archival footage of boats and ships 1940s" | "boats ships 1940s" |

Neither path ran in the stored runs (no "requery seat failed" line, no shot without queries), so the gain is by reading only.

**S13 (subject text computed; reply reasoned, needs an A/B).**

| stored record | old subject, stored reply | fable1 subject |
|---|---|---|
| 05412b8e2fd4e799c6819fb1 | "A frozen Bering Sea shoreline in January, the date on screen." reply: no frame | "A frozen Bering Sea shoreline in January" |
| 0623fe2e12b8f3abf9377103 | "...an empty Manhattan street with only a few tiny figures, a big number over it." reply: no frame | "The same island nearly deserted, an empty Manhattan street with only a few tiny figures" |
| 0476222bf91a156fb07193c0 | "A small cargo plane flying low over a huge roadless valley, hinting that distance decides how goods travel." reply: no frame | "A small cargo plane flying low over a huge roadless valley" |
| 0449b180ead5496d80541045 | "...at dusk on a snowfield, framing leading toward the next scene's story of Nome" reply: frame 11 | "...Wide shot of a dog team and sled with a musher silhouetted at dusk on a snowfield" |
| 00a6294a79e024d2462cb619 | real thing form, reply: frame 12 | unchanged |

In the first three the old text asked for something a frame cannot hold (a date on screen, a number, a hint) under "the thing itself", and the seat answered none. The new subject is a picture, and the prompt adds a second aim (the right setting in the right period) with 0 kept for a sheet from the wrong setting. Two of the three sheets sample every 119 and 133 seconds, so a frame of the exact subject may not be on the sheet at all; the setting rule covers that case. Risk: more chosen frames can mean more wrong ones. Known limit: "The same island" is a back reference the code cannot resolve.

#### A/B checks

Run each on a copy of the project so the stored run is kept: copy `E:\coding projects\Vidbush\output\<run>` to `output\<run>_fable1` and pass that folder name (`resume` takes a project id under the output folder, not a path; `--force` takes stage names from `vidbush/models.py` `STAGES`). `<copy of X>` below is that id. Run from the lane's worktree (`cd` into it first) with the config that points at that output folder. `<py>` is `PYTHONPATH=. /c/projects/vidbush_tmp/.venv/Scripts/python.exe -m vidbush`. The search cache is keyed by the sent form, so the fable1 run pays the archive searches again (free engines; the paid part is the judge after it).

| site | command | what to compare | expected gain |
|---|---|---|---|
| S3 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of dunkirk_v3> --force sourcing --cost-cap 3`, and the same on a copy of `alaska_v3` | In `data/source_cache/search/{archive,nara,nasa,wikimedia}`: share of empty answers for the first form (old sent forms: 42 of 74 and 137 of 221 empty), number of distinct sent queries (now 259 of 339 planned in dunkirk_v3), titles returned for c003, c004, c017, c027; in the log, count of "off-topic results demoted to fillers"; in `shotlist.json`, candidates per shot from archive class sources | high |
| S1 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of dunkirk_base> --force judge --cost-cap 6`, and the same on a copy of `alaska_run3` | Log lines `requery`: queries with a year or place not in the script (now "1944", "Normandy", "Atlantic"), share of queries of one or two words, `new_candidates`; in `shotlist.json`: shots converted to an AI still after a requery (flags `no_match_accepted`, `below_floor`), and the judge score of the picture chosen on shot_004, shot_015, shot_024 (run 3) and shot_029, shot_050 (dunkirk_base) | high |
| S7 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of alaska_run3> --force shotlist --cost-cap 6`; the code-built ideas are used only for beats where the director seat gives none, so count those shots first (not checked: how to force that path without a mock seat) | `shotlist.json` queries of shots whose intent starts "Archival footage of" or "Close detail photograph of": none is a noun plus a medium word; judge `wrong_subject` share on those shots (11 such shots in run 3) | medium |
| S13 | same run as S3 (the chooser runs while sourcing long videos) | New records in `data/source_cache/segments`: share with `t` null (now 78 of 125 sampled); for 20 records with a frame chosen, look at the cut clip: does it show the subject or its setting, or a title card or presenter | medium |
| S2, S5 | no run needed: the paths did not fire in any stored run. Unit tests cover them | | low |

#### Left alone, and why

- **S4 `keyword_query`, S11 `chronam.search_params`:** exact phrase and a year range already ask by the headline and its date; loc.gov cannot be checked from this connection.
- **S6 `adapter_queries`, `thing_query`:** routing and the name plus year form; the fault there (every archive query also goes to NASA) is not wording.
- **S8 `plan/emit.py` `flat_queries`:** order and cap only.
- **S9 `review/fixes.py` `comment_query`:** the operator's own words.
- **S10 `webimage.newspaper_query`, S14 pass through adapters (youtube, pexels, pixabay, openverse, webimage):** the planned query reaches the engine whole.
- **S12 `wikimedia.entity_names`:** entity first; only its text search loop changed, to let the three fable1 forms run.
- **S15 `base.relevance`, `registry.relevant`:** still scores results against the planned query, not the sent form, so the longer first form does not change which results become fillers.
- **Person portrait queries in `still_ideas`:** a named person with "portrait" is already a specific ask.
- **Not owned by this group, fault stands:** the planner's queries rule (`vidbush/plan/prompts.py`), the picker's `search_again` queries (`vidbush/judge/pick_prompts.py`), the director's queries rule (`vidbush/shots/seat.py`). Ruling C has to reach those to change what is planned; this group only stops the builders from throwing the situation away.

#### Token count

Characters divided by 4. Code builders send no model tokens.

| prompt | old | new |
|---|---|---|
| S1 system (`REQUERY_SYSTEM`) | 96 | 840 |
| S1 user text | 120 to 220 | 200 to 320 |
| S13 system (`SYSTEM`) | 33 | 92 |
| S13 user text, without the subject | 84 | 262 (plus one image, unchanged) |
| group total per call pair | about 385 | about 1455 |

The new texts are longer, not shorter: the old ones were short because they left out the purpose, the inputs and the rule that mattered. Cost effect: the requery ran 35 to 98 times per film, so about 700 more input tokens each on the director seat (under 70,000 tokens per film); the frame chooser adds about 220 text tokens beside an image on the cheapest seat.

#### Independent check

A second pass over this group, by a helper that did not write it. Scripts and outputs: `E:\coding projects\Vidbush\scratch\fable_prompts_search\` (`verify_dump.py`, `verify_inspect.py`, `verify_arch2.py`, outputs `v_orig.json`, `v_new_empty.json`, `v_new_fable1.json`).

**Default unchanged: proven by code.** `git archive origin/v2/fix vidbush assets config` was unpacked to `scratch\fable_prompts_search\orig` and `verify_dump.py` was run on that tree and on the worktree with the setting empty. It builds, for all 1465 shots of the 12 stored projects under `output\` and all beats of their scripts (5888 idea sets, four era values each): `archive_query` and `archive_queries` (3 and 4 words), `keyword_query`, `sent_query`, `shot_queries` (with, without and with given queries), `query_plan`, `heuristic_queries`, the full system and user text of the requery call and what is read from its reply, `subject_of`, the full system and user text of the frame chooser call, and every query, intent, must_show and must_avoid of `footage_ideas` and `still_ideas`. The two dumps are equal. The constants `REQUERY_SYSTEM` and `segment.SYSTEM` are equal. `wikimedia.py`: `budget.left = max(2, len(forms))` is 2 for the one or two default forms, as before.

**Call time.** Every `prompt_set.choose` and `prompt_set.active` in the group's files is inside a function body (grep). Each fable1 path is reached from the call that sends: `registry.sent_query` and the adapters' `archive_queries` loops (archive, nara, nasa, loc, wikimedia); `registry.query_plan` to `shot_queries`; `director_loop._requery` to `requery_queries` to `seats.llm_json`; `segment._choose` to `ask` to `seats.vision_json`; `ideas.py:1256` to `footage_ideas` and `still_ideas`.

**Found and fixed.**

- S3 `archive_query_fable1` dropped every later name that did not fit in three words, so the first form lost the place or the subject and, not being empty, never fell back: "Churchill 1940 Imperial War Museum film" sent "Churchill 1940", "German army Arc de Triomphe 1940" sent "German army 1940", "Russian tanker Renda Nome Alaska 2012" sent "Russian tanker 2012", "Manhattan aerial Central Park to Battery" sent the one word "Manhattan" (25 of the 4112 distinct stored queries had fewer words than the old form; `verify_arch2.py`). Later names now fit in 4 name words, a longer one is kept by its first two words unless that cuts at a joiner. 7 remain shorter, each by a dropped month or link word.
- S3: the one situation word could be a link word ("snowmobile towing sled across", "fuel barge turned back", "vast Alaska wilderness seen"). `LINK_WORDS` are skipped for that slot.
- S7 `_beat_name`: `geo.tokens` keeps the full stop on the word, so a name run joined two sentences ("Dynamo. When Ramsay's staff" gave the name "Dynamo When Ramsay"; "From the War Files. Read" gave "War Files Read") and a sentence start after a full stop was taken as a name ("Your" from "Your mail carrier", sent as "Your Alaska town"). The name is now looked for one sentence at a time.
- S13: the reply line said `best` is 0 "when none counts" while the paragraph above it asked for the setting frame when none counts. A model following the reply line would still answer 0. The reply line now says the same as the rule.
- S13: the system text said the default stretch is "near the start"; the default is a transcript window or a fixed offset (`segment.py` module text). Now "cut by a fixed rule".
- S13: the stored answer was keyed by video and subject only, so under fable1 a real thing subject (same text in both sets) reused the answer the old question got, and the A/B would have counted old answers. The key holds the set name when one is active; with the setting empty the key is the old one (tested).
- S1: the first example reply held "April", which the example input does not give, against rule 3 of the same prompt; the second held "rough weather". Both removed.
- S1: rule 4 asked for "its formal name, its collection", names the input does not hold (against rule 3). Now: change the medium or action word.
- S1: "Scene:" was given as plain fact, but stored scene titles are often a name from another beat (alaska_run3 shot_031: scene "Red Devil", narration about Toksook Bay; dunkirk_v3 shot_071: scene "French First Army", shot of small boats). The system text now calls it a rough hint that the narration overrules, and says the film title may be a line of narration (it is in both test scripts).
- This file: S13-c said the clip starts at the chosen frame; it is centred on it. The A/B commands gave a folder copy where `resume` takes a project id.

**Left as it is.** S5 keeps a link word in a six word intent query ("snowmobile parked driveway beside small Alaska"); the path did not fire in any stored run. S7 still uses a person's surname as the name when the beat has no place ("Churchill soldiers men 1940s"). The requery prompt lists "Queries tried" from `Shot.queries` only; a V2 shot with per class queries and an empty flat list would show "none" (the requery is a classic pipeline step, so this did not occur in stored shots).
