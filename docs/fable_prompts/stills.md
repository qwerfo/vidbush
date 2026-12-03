### AI still and art prompt builders

Scope: `vidbush/visuals/ai_images.py`, `vidbush/shots/assembler.py` (`ai_prompt` only), `vidbush/art/*.py`,
`vidbush/providers/image.py`, `vidbush/audio/library.py`. Review only, no source file was changed.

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
