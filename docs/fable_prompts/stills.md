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
