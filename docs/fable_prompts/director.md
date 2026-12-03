### Director and planner (both pipelines)

Review only, no source file changed. Files read: `vidbush/plan/prompts.py`, `vidbush/plan/direct.py`,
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
    (8 of the 11 replies), and `verify_map` uses it to drop real places.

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
