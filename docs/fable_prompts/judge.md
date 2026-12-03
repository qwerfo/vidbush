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
