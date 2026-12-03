### Classic judge, QA, auditor, AI checks, writer, editor, repair messages

Review only, no source file changed. Evidence was read from the reply cache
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
`E:\coding projects\Vidbush\logs\alaska_v3_open_pass4.log` and `pass5.log`). No "truncated twice" or "continued reply still not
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
