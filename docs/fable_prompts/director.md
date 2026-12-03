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
