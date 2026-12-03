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
the worktree modules: the seven constants, the builders on all 38 stored requests (equal to the stored text),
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
