# Fable eyes: where do the bad pictures come from

Lane parallel2, branch `fable/eyes`, 2026-12-03 to 2026-12-04. No paid calls. Every verdict below was made by
looking at the rendered frame and the stored candidate pictures. Status: COMPLETE.

Evidence, scripts, every verdict and the side by side images: `E:/coding projects/Vidbush/fable_review/eyes/`.

## The answer in short

- In the V2 clause planner films the largest loss is **picking**: 40% (Alaska) and 54% (Dunkirk) of judged
  screen time, about three times the next class (sourcing, 11% and 19%). A fitting picture had been found
  and was not shown.
- Most of that is not the picker model's taste. It is two pieces of code around the picker:
  the **40 asset cap** that cuts two thirds of what sourcing found before any model sees it (22% of judged
  screen time), and the **identity check** that removes a correct pick because the record does not contain the
  plan's own phrase (10%).
- In the classic film (alaska_run3) the largest loss is **planning**: 29% of screen time, 45% of the first
  90 seconds. The plan asks for the subject of a neighbouring sentence, or is an empty template.
- The picker is not choosing blind: it gets the pictures and mostly accurate descriptions. The code checks
  after it are the blind part: they read text only.

## The question

When a picture that does not fit its words reached the screen, which of these failed?

- sourcing gap: no fitting picture was ever found
- picking fault: a fitting picture was in the pool but was not chosen
- later-stage fault: the fitting picture was chosen, then replaced, cropped or overlaid badly
- planning fault: the plan asked for the wrong thing
- fine: the picture fits

## 1. Evidence collected

One table per project in `eyes/<project>/table.jsonl` (time, words, plan, candidates, pick with the picker's
stated reason, code check result, what is on screen), built by `eyes/scripts/build.py` from `direct.json`,
`clauses.json`, `plan_v2.json`, `sourcing.shotlist.json`, the final `shotlist.json` and frames cut from
`final.mp4`. For the V2 projects the script rebuilds the pool the picker was shown with the project's own
code (`scene_pool`, `shortlist`, the describe cache) and lists every asset that sourcing found and the picker
never saw (`eyes/<project>/pool/<scene>.json`, field `unoffered`).

| project | kind | what exists | sample judged |
|---|---|---|---|
| alaska_run3 | classic, rendered | shot list, candidates with judge scores, film | 60 shots, 289 s of 662 s |
| alaska_v2b | V2 night 2, rendered | plan, pools, picker replies, film | 75 clauses, 291 s of 662 s |
| dunkirk_v2 | V2 night 2, rendered | plan, pools, picker replies, film | 75 clauses, 289 s of 440 s |
| alaska_v3_open | V2 newest code, first 92 s rendered | plan, pools, film | 20 clauses, 92 s (all of it) |
| alaska_v3 | V2 night 3, never rendered | plan and pool only | 60 clauses, 247 s |
| dunkirk_v3 | V2 night 3, never rendered | plan and pool only | 60 clauses, 239 s |

Every sample holds the whole first 90 seconds, then an even spread over the rest.

What sourcing found against what the picker was shown:

| project | assets found | shown to picker | cut by the 40 cap | removed after the cap |
|---|---|---|---|---|
| alaska_v2b | 1055 | 333 (32%) | 615 (58%) | 107 |
| dunkirk_v2 | 716 | 161 (22%) | 436 (61%) | 119 |
| alaska_v3 | 1055 | 288 (27%) | 615 (58%) | 152 |
| alaska_v3_open (2 scenes) | 201 | 63 (31%) | 121 (60%) | 17 |

## 2. Judging standard and sample

The written standard is `eyes/STANDARD.md`; the brief every judge got is `eyes/BRIEF.md`. Six helper agents
at a time, each with one slice of one timeline and the same standard. A picture fits when it matches the
situation the words describe (period, season, setting, who is doing what), not when it shares a noun.
Grades: fits, loose, wrong. Defects are recorded apart from the class: narration typed over footage, face
cut, repeat, AI look, AI run, broken layout, black gap, low quality, watermark.

Each case goes in exactly one class. Tie rules: if a fitting asset was anywhere in what sourcing found, the
case is picking, not sourcing. Picking is split in four: never offered (found, cut before the picker saw it),
offered and passed over, picked wrong, refused by code (picker chose it, a code check removed it). For the
two projects without a render the class "pool holds a fit, outcome unknown" is used in place of a guess.

## 3. Counts: share of judged screen time by class

Whole sample:

| project | judged s | fine | planning | sourcing | picking | later stage | pool holds a fit, outcome unknown |
|---|---|---|---|---|---|---|---|
| alaska_run3 (classic) | 289 | 49% | 29% | 11% | 5% | 5% | |
| alaska_v2b | 291 | 31% | 9% | 11% | 40% | 10% | |
| dunkirk_v2 | 289 | 23% | 1% | 19% | 54% | 4% | |
| alaska_v3_open (newest code) | 92 | 50% | 0% | 10% | 26% | 14% | |
| alaska_v3 (plan only) | 247 | 5% | 12% | 25% | 5% | | 54% |
| dunkirk_v3 (plan only) | 239 | 18% | 7% | 31% | 15% | | 29% |

First 90 seconds alone:

| project | fine | planning | sourcing | picking | later stage | pool holds a fit, outcome unknown |
|---|---|---|---|---|---|---|
| alaska_run3 (classic) | 37% | 45% | 12% | 6% | 0% | |
| alaska_v2b | 32% | 3% | 21% | 20% | 23% | |
| dunkirk_v2 | 14% | 0% | 19% | 61% | 6% | |
| alaska_v3_open (newest code) | 51% | 0% | 10% | 24% | 14% | |
| alaska_v3 (plan only) | 0% | 2% | 26% | 0% | | 72% |
| dunkirk_v3 (plan only) | 36% | 3% | 37% | 24% | | 0% |

Picking, split (seconds of judged screen time):

| project | never offered (cap) | refused by code | offered, passed over | picked wrong |
|---|---|---|---|---|
| alaska_v2b | 54.5 | 36.5 | 14.6 | 9.9 |
| dunkirk_v2 | 70.7 | 24.5 | 46.3 | 13.5 |
| alaska_v3_open | 15.0 | 0 | 8.7 | 0 |
| both night 2 films, share of 580 s | 22% | 11% | 11% | 4% |

Other sub classes worth naming (seconds): sourcing "queries right, nothing found" 27.6 and 42.1 in the two
night 2 films, 32.6 in classic; planning "plan asks for something no library holds" 27.4 in alaska_v2b;
later stage "layout rendered empty or broken" 18.2 in alaska_v2b; classic planning "wrong subject" 39.4.

Defects, on top of the class (seconds): narration typed over footage 103 (alaska_v2b) and 107 (dunkirk_v2);
black screen 16 and 45; low quality 28 and 71; AI look 17 and 23. In the newest code (alaska_v3_open) typed
narration is gone, and black screen is 23 of 92 s: four shots in a row from 37.5 to 60.5 s.

**Largest loss.** V2: picking, 40% and 54% of screen time against 11% and 19% for sourcing, so 3.6 and 2.8
times the next class. In the first 90 seconds of Dunkirk it is 61%. Classic: planning, 29% against 11% for
sourcing, 2.6 times; 45% in the first 90 seconds.

The fit grade itself, for scale: of 580 s judged in the two night 2 films, 167 s fits, 190 s loose, 224 s wrong.

## 4. Causes

The same causes are in the code on `origin/v2/fix` today unless marked "old code only".

### Picking cause A: the pool is cut to 40 by word count before anything looks at the pictures

`vidbush/plan/edit.py`: `MAX_ASSETS = 40`, `shortlist()`. A scene's pool is cut to 40 assets before
description. The rank is the number of clause words that also appear in the asset's sourcing text (title,
description, query, page URL). So an asset with a long text wins over an asset with a short exact title, and
an asset found by a query that repeats the clause wins over one found by a query for the real thing. Measured:
median length of title plus description is 175 characters for assets that got through and 62 for assets that
were cut (Alaska); about 365 and 146 (Dunkirk). Stock sites lose most (96% of Pexels and 97% of Pixabay
assets cut in Dunkirk), long YouTube and archive.org descriptions win, including off topic ones.

General statement: a relevance cut made on words, ahead of the step that can see, throws away the best
pictures with the shortest captions. 22% of judged screen time in the night 2 films, 16% in the newest code.

- A1 alaska_v2b shot_009, "At the statehood celebrations in Anchorage,": shown the Texas Capitol with the
  words typed over it. A 1958 home movie titled "Statehood celebration in Anchorage, 1958" was found and cut.
- A2 dunkirk_v2 shot_113, "a breakwater never meant to hold a single ship,": shown an AI dock. The Imperial
  War Museum photo HU1150 of troops on the mole was found and cut.
- A3 dunkirk_v2 shot_039, "A soldier standing in the surf could wait a whole day for a boat.": shown a 1942
  feature film. The photograph of men wading out to a boat was found and cut.
- A4 alaska_v3_open shot_005 and shot_016 (newest code): AI stills of a capitol and of Manhattan; real
  footage of both was found and cut.
- A5 alaska_v3_open shot_011 and shot_012 (newest code): black screen; choir clips of the state song were
  found and cut.

Fix: describe the whole scene pool (the describer is the cheap vision model and is cached by content hash),
then shortlist on the description, not on the sourcing text; `shortlist()` already has that branch
(`recs` given). If one call cannot take more than 40 pictures, run the picker per group of clauses with its
own 40. Remove exact junk first (same video cut into many segments counts once). Size: medium, one to two
days with tests; costs about three times the describe calls. Applies to V2. Classic has no such cap.

### Picking cause B: the identity check asks for the plan's phrase, not for the thing

`vidbush/plan/edit.py`: `identity_supported()`. When the plan names a real thing, the picker must quote
record words that identify it, and the code then needs every content word of the plan's `real_thing.name`
inside that quote. The plan's name is often a description ("Destroyer alongside the East Mole, Dunkirk",
"Port of Dunkirk", "Statehood parade float"), so a record that names the actual ship, dog or map fails.
After the removal the ladder falls to a worse picture, an AI still of the named thing, or black.
11% of judged screen time in the night 2 films.

General statement: a text check that needs an exact phrase punishes a correct picture for how its caption is
worded, and the punishment is a worse picture, never a better one.

- B1 dunkirk_v2 shot_048, "brought its destroyers right alongside the wall.": the picker quoted "British
  troops boarding the destroyer HMS VANQUISHER at low tide from the Mole at Dunkirk". Removed: "the record
  does not show it is Destroyer alongside the East Mole, Dunkirk". Screen: black for 5 s. (The picker also
  wrote card number 17 for card 22 here; the check fails on the right card as well, since "alongside" and
  "East" are not in the caption.)
- B2 alaska_v2b shot_093, "Togo ran the longest stretch by about two hundred miles,": the picker chose the
  photograph of Leonhard Seppala with his dogs. Removed. Screen: the statue of Balto, the other dog.
- B3 alaska_v2b shot_148, "The map came from the National Atlas.": the picker chose the National Atlas map.
  Removed. Screen: an empty drawn map.
- B4 dunkirk_v2 shot_017, "The panzers were within striking distance of Dunkirk, the last open port.": the
  picker chose a destroyer at the pier at Dunkirk, May 1940. Removed: "the record does not show it is Port of
  Dunkirk". Screen: 1945 concentration camp footage with the words typed over it.
- B5 alaska_v3_open shot_010 (newest code), the same pattern for documents: a real 1958 front page was
  refused by the exact passage check (`document_not_found`) and the screen went black.

Fix: (1) the check passes when the quoted words are in the record and the picker states they identify the
thing; the code keeps only the hard cases it can decide (a named person, a dated document) and for those
accepts the distinguishing words (the proper nouns), not the descriptive ones. (2) When a pick is removed,
the removed asset stays available as a "loose" fill and is used before any AI still or black. (3) If the
quote is not in the record of the chosen number, look for it in the other records of the pool and take that
card. Size: small, half a day with tests. Applies to V2.

### Picking cause C: the picker passes over a picture that fits by eye (11%)

The prompt in `vidbush/judge/pick_prompts.py` makes the model refuse when the record does not name the place
or event, when the plan says `medium: moving` and the fit is a still, or when the plan's literal staging is
not in the picture. Cases: dunkirk_v2 shot_021 (soldiers on the beach refused, no place name in the record),
alaska_v3_open shot_020 (village clip offered, a clip without a village shown). Fix: prompt rule "what you
see decides; a missing place name is a reason to prefer another fitting card, not a reason to show nothing;
medium and staging are wishes". Size: small. V2.

### Picking cause D: the pool is per scene

`scene_pool()` only takes assets found for shots inside the scene. A fitting asset found for the scene
before is out of reach (part of "never offered"). Fix: add the described assets of neighbouring scenes that
share the real thing. Size: small. V2.

### Sourcing causes (11% and 19% in V2, 11% in classic; 25% to 37% in the plan only projects)

- S1 Specific, dated, named things are searched with the clause's words on general sources and return
  homonyms: Togo the country for the dog, an Atlas missile for the National Atlas, San Francisco for
  "bay", other nations' flags for the Texas flag, a school shooting video for "Florida high school".
- S2 Things that exist in public archives were never asked for there: Census Bureau photos of the January
  2020 count at Toksook Bay, the Balto mount in Cleveland, Coast Guard footage of Healy and Renda at Nome,
  the standard "Alaska over the lower 48" map.
- S3 The re-search step of the ladder (`ladder_resource`) is off by default, so the picker's
  `search_again` wishes are dropped.
- S4 alaska_v3 and dunkirk_v3 reuse the sourcing of the earlier run (sourcing dated Nov 18, plan Nov 19),
  so the queries do not belong to the plan.
- S5 Feature films and unrelated atrocity footage enter through loose queries (Dunkirk 2017, Darkest Hour,
  Vanilla Sky, the 1945 camp film) and nothing marks them.

General statement: a query made from the sentence finds pictures that share its nouns; a query made from the
real thing's name, sent to the archive that holds such things, finds the thing.

Fix: for every plan row with a real thing, one query of the proper name alone on the archive sources
(Commons category, Library of Congress, IWM, NARA, DVIDS), and a filter that drops candidates whose title
shares only a homonym; turn on the re-search step for rows that end with no fit; flag feature film sources
from the title. Size: medium to large. Both classic and V2.

### Planning (classic: 29%, first 90 s 45%; V2: 1% to 9%)

- P1 Classic only: the planned subject belongs to a neighbouring sentence. In alaska_run3 shots 002 to 017
  the classroom map, the press, the front page, the Texas Capitol and the tundra lakes each land one to three
  shots away from their words. Correct picks then sit under the wrong words.
- P2 Classic only: empty template plans ("Footage of planes, 2010s", "Footage of a bay, 2020s",
  "Archival footage of people, 1950s").
- P3 Both: the plan asks for a staging nobody filmed (hands unrolling an atlas, a map with a string along
  the coast, a pregnant woman stepping off a bush plane), where a real findable thing or a drawn layout was
  the answer.
- P4 Both: a size or number fact is planned as a photograph, or a callout that states something the words
  do not say is laid over the picture.

Fix: P1 and P2 are solved by the V2 clause planner (planning is 1% to 9% there); do not repair the classic
planner. P3 and P4: one director rule, "ask only for things that exist as pictures; a comparison, count or
route is a drawn layout", plus a code check that a callout's words come from the clause. Size: small. V2.

### Later stage (4% to 14%)

- L1 Black screen: when every pick and fill is refused the shot renders black (`filled:nothing`). Newest
  code: 23 of 92 s. Fix: the last step of `fill_empty_shots` shows the best described loose asset of the
  scene; black is never an outcome. Size: small. V2.
- L2 A picked asset replaced by a hold of the neighbour: alaska_v3_open shot_003, atlas map picked, a Sitka
  street shown (flag `held_over`). Fix with L1.
- L3 Route maps whose places do not geocode render as an empty map (alaska_v2b, 18 s). Fix: a map layout
  with unresolved places is dropped before render and the row goes back to the ladder. Size: small. Both.
- L4 Old code only: fills typed the narration over an undescribed asset (103 and 107 s). Already removed.
- L5 Classic: code floors (video under 720p, still under about 640 px) remove the true period picture
  unseen, then modern stock wins: the 1925 antitoxin vial photo (416 px), the 1959 "49th Star" newsreel
  (240p). Fix: a small true picture is shown small inside a frame, not thrown out. Size: small to medium. Both.

### Fixes ranked by screen time recovered per unit of work

| rank | fix | judged screen time it touches | work | where |
|---|---|---|---|---|
| 1 | B: identity check accepts the thing, removed pick stays as a fill, number slip repaired | 11% | half a day | V2 |
| 2 | L1 and L2: never black, never a neighbour over a pick | black is 5% to 25% of screen time | half a day | V2 |
| 3 | A: describe the whole pool, shortlist after description | 22% (16% in newest code) | one to two days, three times the describe calls | V2 |
| 4 | C and D: picker prompt rule, neighbour scene assets | up to 11% | half a day, yield less certain | V2 |
| 5 | P3 and P4: director rule and callout check | 1% to 9% | half a day | V2 |
| 6 | L3 and L5: empty maps, small true pictures | 3% to 6% | one day | both |
| 7 | S: proper name queries on archives, homonym filter, re-search on | 11% to 19% now, more once picking is fixed | three days or more | both |
| 8 | P1 and P2: classic planner | 29% of classic | none: use the V2 planner | classic |

Fixes 1 to 3 together touch about a third of all screen time in the V2 films for about three days of work.

## 5. The descriptions the picker reads

50 assets from the pools of alaska_v2b and dunkirk_v2, stored description read against the picture
(`eyes/descriptions/result_1.json`, `result_2.json`).

| fact | right | wrong | missing though visible | does not apply |
|---|---|---|---|---|
| period | 45 | 0 | 4 | 1 |
| season | 12 | 0 | 4 | 34 |
| setting | 48 | 0 | 2 | 0 |
| people | 43 | 3 | 1 | 3 |
| text in frame | 48 | 1 | 1 | 0 |
| document or not | 47 | 1 | 2 | 0 |

Overall: 28 good, 22 partly right, 0 misleading. So the descriptions are accurate about what is visible.
What they lack:

- Identity that is visible is not stated: Times Square, the White Cliffs of Dover, German helmets, a
  Bundesarchiv credit. The stock phrase is "no sign names the place".
- Season has no field. It appears only when the prose happens to mention snow or leaves.
- In 39 of 50 the title or source text holds a fact that decides fitness and the description does not
  (which ship, which year, which event). In three cases it reverses fitness: a white supremacist broadcast,
  concentration camp footage, a feature film clip all read as harmless in the description.
- Fields are cut in mid word (`_clean` in `vidbush/judge/describe.py`: shows 300, place 200, period 160
  characters). `ocr_text` is mostly empty or garbled.
- Staged, feature film or generated footage is not marked as such.

Is the picker choosing blind? No. It gets the card pictures at high detail and the text records together
(`pick_call`). The blind steps are the two code steps around it: the 40 cut before description reads only
sourcing text, and the identity check after the pick reads only text. Small fixes to the describer: add a
season field, name a landmark or uniform when it is recognisable, add "staged or feature film" to the look,
stop cutting fields in mid word, and warn on graphic content.

## 6. What could not be checked

- alaska_v3 and dunkirk_v3 were never rendered. Their rows are plan and pool evidence only; picking and
  later stage cannot be measured there, and their pools were inherited from the earlier runs.
- alaska_v3_open: another lane rewrote its plan and pick sheets on Dec 3 and replaced `final.mp4` on Dec 4
  at 01:45, after it was judged. The verdicts are for the Dec 3 render (frames kept in
  `eyes/alaska_v3_open/frames/`). Picker replies could not be matched to cards, so judges matched by picture,
  and "refused by code" could not be told apart from "replaced" there. It is 92 s, 20 shots: a small sample.
- alaska_v2b and dunkirk_v2 were rendered with night 2 code. The typed narration fill is gone from current
  code; the cap, the identity check and the per scene pool were confirmed in current code by reading it, not
  by a new render.
- Verdicts are one judge per row, with no second reader. Confidence was marked low on about one row in six.
  Rows near a class border (overlay against planning, picked wrong against sourcing) could move a class by a
  few points; the order of the classes would not change.
- One picker card number slip was confirmed by eye (dunkirk_v2 shot_048). How many of the other "refused by
  code" cases include a slip was not measured.
- Classic candidate sheets showed only the first 12 candidates per shot.
- Repeats and AI runs across slice borders were not checked. No audio was judged.
- Screen time shares are of the judged sample (44% to 100% of each film), not of the whole film.
- No fix was tried. The "screen time touched" column is the size of the class, an upper bound on recovery.
