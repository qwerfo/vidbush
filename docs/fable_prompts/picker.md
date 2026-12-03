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
     20 rows, all with pick, fitting and loose null. Code returned 15 problems and the whole call was sent again.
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
