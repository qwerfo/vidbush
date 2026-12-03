### Describer and small vision prompts

Review only, no source changed. Evidence was read from the stored describe records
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
