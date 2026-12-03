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
