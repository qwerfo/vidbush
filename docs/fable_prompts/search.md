### Search query builders

Review first (inventory and faults below), then the rewrites (from "Old and new, side by side" on). Scope: every place in `vidbush/source/*.py`, `vidbush/shots/ideas.py` (query building), `vidbush/plan/emit.py`, `vidbush/judge/director_loop.py` and `vidbush/review/fixes.py` that builds text for a search engine or a model. Two of the sites are model prompts (S1 requery, S13 segment chooser); the rest are plain code. A rewrite of a code builder is a second code path taken only when `prompt_set.active() == "fable1"`.

Evidence sources used: `E:\coding projects\Vidbush\output\<run>\work\{plan_v2.json,shotlist.json}`, the search cache `E:\coding projects\Vidbush\vidbush_tmp\data\source_cache\search\<adapter>\<key>.json` (each file holds the query as sent and the raw results), the segment records `...\source_cache\segments\<key>.json` (subject sent, frame times, reply), the run logs `C:\projects\vidbush_tmp\data\logs\{alaska,alaska_run2,alaska_run3}.jsonl` (message `requery`), and the reply cache role `cheap_classifier`. The analysis scripts are in `E:\coding projects\Vidbush\scratch\fable_prompts_search\` (`sent_queries.py`, `more_evidence.py`, `requery_logs.py`, `seg_sample.py`, `cache_roles.py`) with their outputs beside them (`*.out`).

#### Inventory

| id | file:line | role | model seat | what it asks for | what it gets back | pipeline | tokens approx |
|---|---|---|---|---|---|---|---|
| S1 | `vidbush/judge/director_loop.py:58` `REQUERY_SYSTEM` and the user text at `:241` | model prompt: new queries for a shot whose first search had nothing usable | director (Sonnet 5.5, task `requery`) | "broader, concrete nouns: the place, the subject, the action. Drop styling words." Input: intent, must show, must avoid, queries tried, up to 4 judge reasons | `{"queries": [3 to 6]}`; code keeps at most 6, drops the ones already tried, sends them flat to every source | classic | system 75, user 120 to 220, reply 60 to 90 |
| S2 | `vidbush/judge/director_loop.py:260` `heuristic_queries`, word list `_STOP` at `:64`, `_ERA` at `:71` | code builder: requery fallback when the seat fails or returns nothing new | none | each tried query without styling and era words, its first two words, each must_show term alone, first four words of the intent and of the scene title | up to 6 flat queries | classic | none |
| S3 | `vidbush/source/base.py:173` `archive_query`, `:192` `archive_queries`; called from `registry.py:340` `sent_query` and inside `archive.py:126`, `wikimedia.py:389`, `nara.py:101`, `nasa.py:68`, `loc.py:99` | code builder: the query an every-word engine receives | none (search engines: Internet Archive, Wikimedia Commons text search, NARA, NASA, Library of Congress) | proper names first, then other specific words, 3 words in all (`keyword_words = 3`), plus the first year; second try without the year when the first is empty | search results; the sent form is also the search cache key | both | none |
| S4 | `vidbush/source/base.py:155` `keyword_query` | code builder: first N specific words, years removed | none (Chronicling America, `chronam.py:53`, N = 4) | every word must match | newspaper pages | both | none |
| S5 | `vidbush/source/registry.py:172` `shot_queries` | code builder: the shot's first 3 queries, or the first 8 raw words of the intent when it has none | none | flat queries for every source | queries | both | none |
| S6 | `vidbush/source/registry.py:257` `adapter_queries` with `QUERIES_PER_SHOT = 3` (`:67`), `:251` `thing_query` | code router: which queries one source sends; the real thing's name plus year leads on sources that hold named things | none | at most 3 queries per source per shot, round robin over the source's classes | queries per adapter | both | none |
| S7 | `vidbush/shots/ideas.py:444` `_queries`, used at `:491` (footage), `:513`, `:522`, `:531` (stills) | code builder: queries of a code-built idea (used when the director seat gives no idea for a beat) | none | joins place, one or two nouns, a view word, a decade label and a medium word; also `[noun, "film"]`, `[noun, "photograph"]`, `[noun, "historical"]` | up to 5 queries on the idea | classic | none |
| S8 | `vidbush/plan/emit.py:28` `flat_queries` (`QUERY_CAP = 8`, `CLASS_ORDER` at `:25`), used at `:300` | code builder: flattens the planner's per class queries into `Shot.queries`; the per class form is kept in `Shot.source_queries` | none | nothing new, order and cap only | flat list, 8 at most | V2 | none |
| S9 | `vidbush/review/fixes.py:50` `comment_query` (`QUERY_WORDS = 12`) | code builder: a query from the wanted part of an operator review comment | none | the operator's own words after "I want", "show", "use"; negations cut | one query added with `add_queries` | both | none |
| S10 | `vidbush/source/webimage.py:70` `newspaper_query`, `:141` `class_query` | code builder: appends "newspaper page" to a newspaper class query | none (Serper or Brave image search) | a page scan, not a photo | image results | V2 (per class queries) | none |
| S11 | `vidbush/source/chronam.py:47` `search_params`, `:35` `year_span` | code builder: exact phrase when the query without its year is 2 to 5 words, else S4; the year becomes a date range | none (loc.gov) | pages whose OCR text has the words | pages | both | none |
| S12 | `vidbush/source/wikimedia.py:137` `entity_names`, text search string at `:390` | code builder: names to resolve as Wikidata items (real thing name, then the query, then their proper name runs), then S3 plus `filetype:` | none (Wikidata, Commons) | the item's own media first, text search second | media of the named thing | both | none |
| S13 | `vidbush/source/segment.py:46` `SYSTEM`, `:105` user prompt, `:66` `subject_of` | model prompt with one contact sheet image: which sampled frames of a long video show the shot's subject | cheap_classifier (Gemini 3.8 Flash, task `segment`) | "Which frames show it: the thing itself on screen, not a title card, a presenter talking, a map or an unrelated scene?" | `{"frames": [best first], "best": n or 0}`; code uses `best`, then the first valid frame; 0 means the default cut is used | both | system 30, user 60 to 140 plus one image, reply 10 to 40 |
| S14 | pass through adapters: `youtube.py:594` (`ytsearch10:<query>`), `pexels.py:83`, `pixabay.py:71` (first 100 characters), `openverse.py:63`, `webimage.py:158` | no builder: the planned query is sent whole | none | nothing added or removed | results | both | none |
| S15 | `vidbush/source/base.py:200` `relevance`, `registry.py:431` `relevant` | code screen, not a query: a result that shares fewer than 1 in 3 of the query's specific words in its title, description and tags becomes a filler | none | ranking only | reordered results | both | none |

No stored requery reply exists in any reply cache (`cache_roles.py` read 242 director files: 147 restate, 70 clause plans, 11 ideas, none with only `queries`), so S1 is judged from the logged queries and from the queries stored on the shots.

#### Faults

**S3-a. A name of two or three words takes all three slots, so the situation is never sent.** Breaks ruling C and the review question "one noun becomes the whole query". `archive_query(query, 3)` fills the three slots with capitalised words first.
- `alaska_v3\work\plan_v2.json` clause c027, class web_video: planned "empty New York City streets Manhattan deserted", setting "present day, any, Manhattan, nearly empty city street with a few people". Sent "New York City". Stored answer `search\archive\1078d246e709645a5c883e97.json`: "Duck and Cover", "Nazi Concentration Camps", "The Child Molester (1964)".
- Same file, c004: "National Atlas of the United States map" is sent as "National Atlas United" (the name is cut inside itself and "map" is lost). `search\archive\606341379225311a1e15f221.json`: "Gerhard Richter (German, 1932 - )", "The Outsider (Analysis of the Self)". `search\nasa\690f6fb31f8fb6a39a3b75b0.json`: "GOES-S Rollout to Pad" three times.
- Same file, Toksook Bay clauses: five planned queries ("Toksook Bay Alaska village winter", "... aerial winter", "... snowmobile house", ...) all become "Toksook Bay Alaska".
- Counts (`sent_queries.out`): alaska_v3 486 planned queries, 301 of them on a shot whose setting names a season or weather, 94 carry such a word, 19 still carry it after `archive_query`. alaska_run3: 98, 57, 11. The specific words dropped most in alaska_v3 are map 29, ice 28, winter 25, village 20, field 20, sea 19, snow 16, frozen 16.

**S3-b. Different situations collapse into one sent query.** Breaks ruling C; also wastes the planner's work (it wrote 2 or 3 queries per class so that they differ).
- `dunkirk_v3\work\plan_v2.json`: 339 distinct planned queries become 259 sent ones. "British soldiers digging defensive positions Dunkirk 1940", "British soldiers queue Dunkirk beach 1940", "British soldiers queueing Dunkirk dunes 1940" and "British soldiers resting Dunkirk dunes 1940" are all sent as "British soldiers Dunkirk 1940". "Dunkirk evacuees arriving Dover 1940" and four more become "Dunkirk evacuees Dover 1940".
- Words dropped most in dunkirk_v3: troops 27, soldiers 24, evacuation 16, beach 15, boats 12, ships 10, destroyer 9. In dunkirk_base: soldiers 20, troops 14, destroyer 9, beach 8, sand 8, queue 7.

**S3-c. A month, a nationality adjective or a sentence-initial capital counts as a name and pushes the subject out.** Breaks ruling C.
- dunkirk_v3 c003, class archive: "German infantry advance France May 1940" is sent as "German France May 1940" (no subject, no action). `search\archive\e1f912d5c1088a8905b50bad.json`: first result "Pink Floyd Goodbye Blue Sky London Blitz".
- dunkirk_v3: "French prisoners marched Dunkirk June 1940", "French soldiers Dunkirk perimeter June 1940" and three more are all sent as "French Dunkirk June 1940".

**S3-d. Digits and short words are removed from names and headlines, which changes what is asked.** Review question: clear instruction to the engine.
- alaska_v3 c017, class newspaper: "Texas No Longer Largest headline 1958 Alaska statehood" is sent as "Texas Longer Largest 1958" ("No" is under three letters, "Alaska statehood" does not fit). `search\archive\eb25d0b638b725e26c87c859.json`: "MAJESTIC 12 Files". `search\nara\876982f1d5eb7565cd5d2592.json`: "Hurricanes Puerto Rico [1956]".
- alaska_run3 shot_006: "49-star American flag archival photo" is sent as "star American flag". `search\archive\efe13415fc0677a6c5e02fad.json`: "Voyage to the Planet of Prehistoric Women", "Boys Beware", "Communism".
- alaska_run3 shot_001: "Interstate 10 traffic aerial" is sent as "Interstate traffic"; "I-10 desert highway trucks driving" as "desert highway trucks".

**S3-e. Nothing narrower is tried first and nothing wider than a year drop is tried after.** `archive_queries` has two steps (with year, without year). The every-word engines return nothing for long queries, which is why the cap exists, but the cap is applied before any search instead of after an empty one. Of 499 cached lookups for alaska_run3 sent forms on archive, nara and nasa, 304 are empty; dunkirk_v3 42 of 74; alaska_v3 137 of 221 (`sent_queries.out`, lines "cache hits"). By reading only for the proposed order (situation form first, then the present form): no stored search shows what a four or five word situation form returns.

**S7-a. A code-built idea sends one bare noun.** Breaks ruling C directly. `_queries` builds `[noun, "film"]`, `[noun, "photograph"]`, `[noun, "historical"]`, `[noun, "close up"]`; S3 then removes the medium word because it is in `GENERIC_WORDS`.
- `alaska_run3\work\shotlist.json` shot_024, intent "Archival footage of people, 1950s.", queries "people 1950s archival footage", "people film", "people historical". Sent "people". `search\archive\a361b65569f4758cb1147155.json`: "pnl-instl", "Sky Cinema Select", "Bbc America", "GoLogoC". The shot ended as an AI still with flags `no_match_accepted`, `below_floor`.
- Same file, shot_043 "Close detail photograph of a truck.": "truck photograph" and "truck close up" are sent as "truck". `search\archive\3852bfdbb7d1d9df5c184f2d.json`: "Norm Macdonald Live", "Hitman 2 (PC)", "Rick Astley Never Gonna Give You Up".
- Same file, shot_027 "Footage of a bay, 2020s.": "bay footage", "bay documentary" are sent as "bay". `search\archive\916e829df487ab19ee9ac605.json`: "About Bananas", "Banjo-Tooie (N64)".
- `dunkirk_base\work\shotlist.json` shot_040 "Archival footage of men, 1940s.": "men film", "men historical". shot_010: "Dunkirk film", "Dunkirk historical" (this prompt-free builder is the only place where the film's place is the whole query).
- Counts: alaska_run3 has 11 such shots and 25 one-word sent queries; dunkirk_base 9 shots and 14; alaska_run2 14 shots.

**S7-b. The video topic sentence is used as the subject when a beat has no noun.** Breaks ruling A in spirit (narration words as the query) and ruling C. `footage_ideas` and `still_ideas` fall back to `bc.topic`.
- `alaska_run2\work\shotlist.json` shot_053: "Alaska is about as wide as Interstate Ten is long people film", "Alaska is about as wide as Interstate Ten is long archival footage". shot_029, shot_031 and shot_068 carry the same sentence. S3 sends "Alaska Interstate Ten" for all of them.

**S7-c. The decade label is put in the query as a word ("2020s", "2010s").** No title carries it. alaska_run3 shot_027 "bay 2020s footage", shot_083 "sea crews 2010s footage", shot_087 "sea town 2010s footage" (`search\archive\eebca9109f00d1dceb192daa.json` for "sea town 2010s": one result, "Gerhard Richter (German, 1932 - )"). A present day shot needs no period word; a past one needs the year or decade the script gives, not a label derived from the upload era.

**S1-a. The prompt asks for nouns and for broader queries, the opposite of ruling C and of the director's own rule "most specific first, era correct" (`vidbush/shots/seat.py:55`).** "Prefer broader, concrete nouns: the place, the subject, the action. Drop styling words."
- Year share of logged requery queries: alaska 6 percent of 311, alaska_run2 11 percent of 588, alaska_run3 27 percent of 207 (`requery_logs.py`).
- `alaska_run3.jsonl`, requery for shot_004 (intent: hands unrolling a large paper atlas map on a table, a finger tracing the lower left corner): "finger pointing at map", "man studying old world map", "unfolding map", "cartographer examining map on table". Shared noun "map", no period, no setting.
- `alaska_run2.jsonl`, shot_002 (an old printed atlas with the Alaska and Hawaii insets): "hands flipping book pages close up", "person looking at paper road atlas", "librarian turning pages of large book". shot_008 (a 1950s newspaper press): "typewriter keys close up hands typing", "journalist typing on typewriter black and white".

**S1-b. The model is asked for a decision it has no information for: it sees no narration, no topic, no period, no place, no medium (film or still), and not one title of what the failed searches returned.** Review question 4. It invents the period.
- `dunkirk_base\work\shotlist.json` shot_029 (queries 4 and 5 are the requery's): "World War II bombing raid aerial footage", "1944 troops advancing across field newsreel" for a film about May and June 1940. shot_027: "bombed harbor 1941 archive photo". shot_050: "World War II naval convoy Atlantic newsreel", "1940s cargo ship harbor dock" for small boats crossing the Channel. shot_040: "1940s factory workers black and white".
- `alaska.jsonl` shot_008: the first queries say "Anchorage statehood celebration 1958"; the requery writes "Alaska statehood celebration 1959" and "Anchorage celebration crowd 1959".
- `alaska_run3.jsonl` shot_024: "1950s family picnic home movie", "1950s shoppers department store", "1950s children playing neighborhood" for a film about Alaska.

**S1-c. Half of the reply is never sent.** Review question 7. The prompt asks for "3 to 6 short queries"; `source_shot` passes them as a flat list and `adapter_queries` returns `qs[:QUERIES_PER_SHOT]`, which is 3. alaska_run3: 33 of 35 requeries returned 6 queries; alaska_run2: 98 of 98. The model is not told that order matters.

**S1-d. No purpose, no reader, no example.** The prompt does not say that some sources are archives that match every word and others are stock libraries that match descriptions, so the same six queries go to both. "Short" is not defined; logged queries run from 2 to 13 words, most 5 to 7. By reading only for the effect of the missing examples.

**S1-e. Yield.** alaska_run2: 76 of 98 requeries added no candidate (mean 0.9 new per requery). alaska: 6 of 59. alaska_run3: 0 of 35 (mean 7.0). The run 2 log does not say whether the searches were empty or the budget was spent, so this is context for S1-a to S1-c, not a fault on its own.

**S2-a. The fallback removes the period on purpose and sends two-word and one-word queries.** Breaks ruling C. By reading only for live effect: the three logs have no "requery seat failed" line, so the fallback did not run in the stored runs. Computed offline on stored shots (`more_evidence.out`): alaska_run3 shot_003, tried "Hawaii map 1950s photograph", gives "Hawaii map", "map", "Hawaii", "map Hawaii". shot_002 gives "classroom pull", "school wall", "roll down". shot_005 gives "National Atlas", "USGS National", "US map".

**S5-a. A shot without queries searches with the first eight raw words of its intent, shot-size words included.** Breaks ruling C (the cut usually removes the subject). By reading only for live effect; computed on stored intents: alaska_run3 shot_001 gives "Wide shot of highway traffic on a long", shot_004 "Medium shot of hands unrolling and smoothing a", shot_002 "Close view of an old pull down classroom".

**S13-a. The subject text given to the frame chooser carries things no frame can show, and the prompt demands "the thing itself".** Review questions 1 and 4. `subject_of` sends the real thing's name, or must_show plus the whole intent cut at 300 characters. In V2 the intent is the planner's `subject`, which includes the overlay and the purpose.
- Of 125 answered records sampled from `source_cache\segments\`, 78 say no frame shows it; in the reply cache 461 of 744 segment replies have `best` 0.
- `segments\05412b8e2fd4e799c6819fb1.json`: subject "A frozen Bering Sea shoreline in January, the date on screen.", 20 frames, reply `{"frames": [], "best": 0}`.
- `segments\0623fe2e12b8f3abf9377103.json`: "The same island nearly deserted: an empty Manhattan street with only a few tiny figures, a big number over it.", reply none.
- `segments\0476222bf91a156fb07193c0.json`: "A small cargo plane flying low over a huge roadless valley, hinting that distance decides how goods travel.", reply none.
- `segments\0449b180ead5496d80541045.json`: the intent ends "framing leading toward the next scene's story of Nome".
- Classic intents hold two pictures ("Wide shot of X, then a medium shot of Y"); the chooser returns one time for both (`segments\074c29c98452e7c4022abd5c.json`, a house on a snowy lane, then a key handed over: `{"frames": [2], "best": 2}`).

**S13-b. The prompt does not carry ruling C.** It asks which frames show the subject, not which frames show it in the right period, season and setting; it names a title card, a presenter and a map as wrong but not a modern re-enactment, a colourised or film-poster frame, or the right place in the wrong season. By reading only: the records store frame times, not the sheet, so no stored reply can be checked against its picture. The real thing form does give the date ("British troops waiting on beach at Dunkirk (event, 1940, Dunkirk)", `segments\00a6294a79e024d2462cb619.json`), the must_show form does not.

**S13-c. The prompt does not say what the answer is used for.** The clip starts at the chosen frame and runs for the shot's length, so the model should prefer a frame followed by more frames of the same scene; the prompt gives neither the shot length nor the spacing of the frames. In 13 of 287 replies with frames, `best` is not the first of `frames`, and 9 replies list all 20 frames. By reading only for the effect on the cut.

**S13-d. Reply format: sound, with two small leaks.** No repair retry in 744 replies (no occurrence above 0). Two replies give numbers as strings (`cheap_classifier\04\0435f819...json` `{"frames": ["1"], "best": "1"}`), which `pick` already accepts. One reply uses 0 as a frame (`cheap_classifier\04\046daa72...json` `{"frames": [0], "best": 0}`). `frames` is read only when `best` is invalid, so it can stay but should be capped ("at most 5").

**S6-a. Every archive class query goes to every archive class source, whatever the source holds.** Review question 7 (paid or budgeted searches that cannot succeed). NASA's library receives "Dunkirk evacuation beach 1940" (`search\nasa\17b1eb6cdcec6dc90607990d.json`, empty), "British soldiers Dunkirk 1940", "Anchorage Daily Times 1958"; for "National Atlas United" it answers "GOES-S Rollout to Pad". This is routing, not wording, and is listed so the rewriter does not try to fix it in the query text.

**S15-a. The relevance screen ranks by shared words in the title, which is the shared noun test of ruling C in code.** 2394 "off-topic results demoted to fillers" lines in `alaska_run3.jsonl`. Not a query builder and not in this lane's scope to change; it matters to the rewrite because it scores results against the planned query, so a longer situation query lowers the share a good result reaches (2 of 6 passes, 2 of 8 does not).

#### Rulings not reaching this group's models

- **C (fit by situation: period, season, setting):** S1 should carry it and says the opposite ("broader, concrete nouns"). S13 should carry it (which frames show the subject in the right period and setting) and does not. The code builders S2, S3, S5 and S7 remove the words that state the situation; they need a fable1 path that keeps one setting or action word and the year next to the name.
- **B (fill order; an AI still only after real pictures):** S1 is the last real search before the shot is converted to an AI still (`director_loop.py`, attempt 2 is the requery, attempt 3 converts). The prompt should say that a fitting real picture of the same situation is wanted and that a loose real picture (same period and place, another moment) is a valid second aim, in that order. It says neither.
- **A (no narration typed over footage):** not a search matter, but S7-b sends a narration sentence as a query; the fable1 path must never use `bc.topic` as a subject.
- **F (no face cut by a crop):** S13 could prefer a frame where a named person's face is whole. Low value; leave out unless free.
- **D, E, G, H:** not for this group. G is enforced in code after sourcing (`plan_shot`, the recent set). H could reach S1 as one clause ("this shot is in the first 60 seconds") only if the user text gains the shot's start time; optional.

#### What a rewrite should do, per site

- **S3 (fable1 code path in `base.archive_query` and `archive_queries`):** keep a run of capitalised words as one name and never cut inside it; do not treat a month or a sentence-initial common word as a name; keep tokens with digits ("49-star", "I-10", "Interstate 10") and short words inside a name or headline; after the name keep at least one non-name word in the query's own order (the action or setting word) before the year; try that form first and fall back to the present three-word form, then to the form without the year, only when a step finds nothing. `registry.sent_query` and `replay.py:127` use the same function for the cache key, so the key follows without further change, and the two sets do not share cached searches.
- **S1 (`REQUERY_SYSTEM_FABLE1` and a fable1 user text):** state the purpose and the reader (a search on film archives, encyclopedias, the open web and stock libraries; only the first three queries are sent, best first); ask for the same moment by situation (who or what, doing what, where, when, in which season or light), then the same period and place at another moment; forbid a year, place or name that the input does not give; add to the user text the narration of the shot, the film's topic and period, the medium wanted, the real thing if any and the titles of the rejected candidates with the judge's reason. Reply format unchanged: `{"queries": [...]}`. Two labelled examples from different subjects, neither about the test films.
- **S2 and S5 (fable1 branches):** keep the year or decade and the place; no query of fewer than two specific words; S5 builds from the intent's specific words after the leading shot-size phrase, not the first eight raw words.
- **S7 (fable1 branch in `_queries` callers):** every query holds the noun plus a place or a year plus, when the beat has one, an action word; drop the `[noun, medium]` forms; never use the topic sentence; no decade label for present-day beats.
- **S13 (`SYSTEM_FABLE1`, fable1 prompt and subject text):** say what the answer is used for (the clip starts at the chosen frame and runs for N seconds, frames are M seconds apart); ask for the subject in its period and setting and name the wrong kinds (re-enactment or feature film when a real event is wanted, wrong season, title card, presenter, map); under fable1 `subject_of` drops clauses about overlays and purpose and uses the first picture of a two-picture intent. Reply format unchanged; `frames` capped at 5.

#### Sound, leave alone

- **S8 `flat_queries`:** order and cap only; the per class form is what sourcing reads (`Shot.source_queries`).
- **S9 `comment_query`:** the operator's own words, already limited to the wanted part.
- **S10 `newspaper_query`:** adds the medium, removes nothing.
- **S11 `search_params`:** exact phrase first, year as a date range. loc.gov answers this connection with a bot check (DECISIONS, "V2: sources"), so there is no stored result to judge it by; by reading it already asks by phrase and year.
- **S12 `entity_names`:** resolves the named thing first with kind, date and place as tie breaks; its text search fallback inherits the S3 faults and gains from the S3 path.
- **S14 pass through adapters:** the planned query reaches the engine whole.
- **`thing_query` in S6:** name plus year, the form archives index a named thing under.

#### Old and new, side by side

Every new path is taken only when `prompt_set.active() == "fable1"` (or through `prompt_set.choose` at call time). With the setting empty the output is what `origin/v2/fix` gives: `tests/test_prompts_fable_search.py` compares against values produced by running the same cases on that tree. Site ids are the inventory's.

**S1. `vidbush/judge/director_loop.py`: `REQUERY_SYSTEM` and `REQUERY_SYSTEM_FABLE1`; user text in `requery_queries` and `requery_user_fable1`.**

Old system:

```
You are the director of a long-form documentary. Stock and archive searches for one shot found nothing usable. Using the judge's reasons, write new search queries that will find usable footage or stills. Prefer broader, concrete nouns: the place, the subject, the action. Drop styling words. Be concise. Reply with strict JSON only: {"queries": ["query", ...]} with 3 to 6 short queries.
```

Old user text:

```
Shot intent: <intent>
Must show: <must_show>
Must avoid: <must_avoid>
Queries tried: <queries>
Judge reasons: <up to 4 reasons>
```

New system:

```
You write search queries for the picture researcher of a long-form documentary. The first searches for one shot found nothing the judge could accept. Yours is the last search before the shot falls back to a generated still, so a real picture that fits is the aim. Your queries go unchanged to film archives and encyclopedias, which match titles and catalogue words, and to web video and stock libraries, which match descriptions. Only the first three are sent, so put the best first.

What you get:
- Film: the title. It tells you the subject, place and period of the whole film.
- Scene: the chapter this shot is in.
- Narration: the words spoken over this shot. The picture must fit this moment.
- Shot: what the director wanted to see. Wanted as: film or still.
- Real thing: the named person, place, document, object or event the shot is about, when there is one.
- Must show, Must avoid: the judge's checklist.
- Queries tried: already sent. Do not repeat one or only reorder its words.
- Found and rejected: titles the tried queries returned, each with the judge's reason.

How to write the queries:
1. Queries 1 and 2 ask for the same moment by its situation: who or what, doing what, where, and when (the year or decade, and the season or time of day when the input gives one). A picture fits by its situation, not by a noun it shares with the narration. A query of one or two bare nouns returns any picture of that noun from any place and year, which is what failed.
2. Query 3 asks for the same place and period at another moment: the people, street, ship, building or landscape around this event, in that year. A real picture that fits loosely is the second best result.
3. Take every year, place and name from the input. When the input gives no year, write none. Do not guess a period and do not move the shot to a better known event.
4. Read the rejection reasons. A reason about the picture (wrong subject, wrong period, wrong place) means the tried words attracted it: change those words. A reason about the copy (watermark, logo, captions, low resolution) means the subject words were right: keep them and ask for another holding of the same thing, by its formal name, its collection or a different catalogue word.
5. Each query is 3 to 7 plain search words, no quotes, not a sentence. No styling words such as cinematic or dramatic. Use a medium word (newsreel, photograph, front page) only when it narrows the search to what the shot wants.

Example (film: the 1906 San Francisco earthquake; narration: By noon the fire had reached Market Street; tried: fire, San Francisco earthquake; rejected: a modern wildfire, wrong subject):
{"queries": ["Market Street San Francisco fire April 1906", "San Francisco 1906 crowd watching buildings burn", "San Francisco 1906 refugees ruins street"]}
Example (film: deep sea fishing today; narration: The crew haul the nets before dawn; tried: fishing boat; rejected: a harbour postcard, wrong subject):
{"queries": ["trawler crew hauling nets on deck night", "fishermen pulling net trawler deck dawn", "trawler at sea rough weather deck"]}

Reply with strict JSON only: {"queries": ["query", ...]} with 3 or 4 queries, best first.
```

New user text (a line is left out when its value is missing):

```
Film: <script title>
Scene: <scene title>
Narration: <the beat's words>
Shot: <intent>
Wanted as: film | still
Real thing: <name (kind, date, place)>
Must show: <must_show>
Must avoid: <must_avoid>
Queries tried: <queries>
Found and rejected:
- <title> (<source>: <reject reason or judge reason>)   up to 4 distinct titles, no generated picture
```

What changed and why: the old text asked for "broader, concrete nouns" and gave no film, narration or found titles, so the seat wrote noun queries and invented the period. The new one states the purpose (last real search before a generated still, ruling B), who reads the queries, that three are sent, asks for the situation (ruling C) and then for the same place and period at another moment, and forbids any year, place or name the input lacks. The reply shape `{"queries": [...]}` and the parser are unchanged. A generated picture is not listed as a search result.

**S2. `director_loop.py`: `heuristic_queries` and `heuristic_queries_fable1` (code, the requery fallback).**

```
old   each tried query without styling and era words; its first two words; each must_show term alone;
      the first four words of the intent and of the scene title
      shot with queries "Texas No Longer Largest headline 1959", ... gives
      "Texas No Longer Largest headline", "Texas No", "newspaper Alaska", "Alaska statehood", ...
new   each tried query without styling words; the must_show terms together; the intent's subject; each with
      the year the shot names; a query under two specific words (medium words not counted) is not written
      same shot gives "Alaska statehood headline Texas loses title 1959",
      "headline text Texas No Longer Largest newsprint 1959", "newspaper headline reading Texas No Longer Largest 1959"
```

What changed and why: the old fallback removed the period on purpose and wrote one and two word queries. The new one keeps the year, writes no bare noun and leaves the scene title out (a chapter name is often not what the shot shows). A shot that has only a bare noun gets no fallback query; the search then repeats the tried ones from the cache and the shot goes on to its next step.

**S3. `vidbush/source/base.py`: `archive_query`, `archive_queries` and `archive_query_fable1` (code; Internet Archive, Commons text search, NARA, NASA, LoC). `wikimedia.py` lets its text search try all the forms (3 under fable1, 2 before).**

```
old   capitalised words first, then other specific words, 3 in all, plus the first year; then the same without the year
      "empty New York City streets Manhattan deserted"   sends  "New York City"
      "German infantry advance France May 1940"          sends  "German France May 1940", then "German France May"
      "49-star American flag archival photo"             sends  "star American flag"
new   a name is kept whole (joined by of, the, No and short numbers); a month beside a year or a lone capitalised
      common word is not a name; a token with a digit stays; words until 4 are kept and at least one that is not
      a name; then the year. The two old forms follow, each sent only when the form before it finds nothing.
      "empty New York City streets Manhattan deserted"   sends  "empty New York City", then "New York City"
      "German infantry advance France May 1940"          sends  "German infantry advance France 1940", then the old two
      "49-star American flag archival photo"             sends  "49-star American flag", then "star American flag"
```

What changed and why: the old form sent the name and dropped the situation, so four planned situations at one place became one search (ruling C). The new form leads with name, one action or setting word and the year; because the old forms stay as the fallback, nothing found today is lost and the cost is one more request when the first form is empty. `registry.sent_query` and `replay.py` call the same function, so the search cache key follows.

**S5. `vidbush/source/registry.py`: `shot_queries` and `intent_queries_fable1` (code; a shot with no queries).**

```
old   the first 8 raw words of the intent:  "Medium shot of hands unrolling and smoothing a"
new   the specific words of the intent's first clause without shot-size words, and of must_show, each with the
      intent's year:  "hands unrolling smoothing large paper atlas", "hands handling large atlas map finger"
      (under two specific words: the old form, so a shot with an intent always searches)
```

What changed and why: the shot size led the query and the cut removed the subject.

**S7. `vidbush/shots/ideas.py`: `_queries` lists in `footage_ideas` and `still_ideas`, and `situation_queries_fable1` with `_beat_name` (code; ideas built when the director seat gives none).**

```
old   [place, nouns, view, decade, medium], [nouns, view, decade, medium], [place, noun], [noun, "film"],
      [nouns, "historical"]; detail still: [noun, medium], [noun, decade], [noun, "close up"]
      beat "...Past the truck stop at Coldfoot..."  gives  "truck photograph", "truck 2020s", "truck close up"
new   [name, nouns, action, season, year], [name, nouns, another noun of the beat, season, year],
      [name, noun, year, medium]
      name: the town or landmark; else the proper name beside the noun in its sentence, with the wider area
      year: the year the beat gives, else the era's decade for a beat before 1990, else nothing
      same beat  gives  "Coldfoot Alaska truck close up", "Coldfoot Alaska truck close up photograph"
```

What changed and why: the old lists paired the noun with a medium word, which the archive form strips, so one bare noun was sent. The new lists never hold a noun alone or a noun with only a medium word, put no decade label on a present-day beat, and never use the topic sentence as the subject (its name is the context only when the beat gives no name, setting, action or season). When the beat gives nothing at all the old list is kept, so an idea always has queries.

**S13. `vidbush/source/segment.py`: `SYSTEM` and `SYSTEM_FABLE1`; user prompt in `ask` and `ask_prompt_fable1`; `subject_of` and `visible_intent`.**

Old system:

```
You help a documentary editor find the right part of a long video. You see numbered frames sampled in time order. Reply with JSON only.
```

Old user text:

```
20 numbered frames sampled in time order from one video titled "<title>". The shot needs: <subject>.
Which frames show it: the thing itself on screen, not a title card, a presenter talking, a map or an unrelated scene? Reply {"frames": [the frame numbers that show it, best first], "best": the best frame number, or 0 when none shows it}.
```

New system:

```
You help the picture researcher of a documentary find the right part of a long video. You see one contact sheet of numbered frames sampled in time order. A stretch of the video around the frame you choose is cut out and offered to the editor for one shot. When you choose none, a default stretch near the start is cut instead, without anyone looking at it. Reply with JSON only.
```

New user text (frame spacing and shot length are filled in by code):

```
20 numbered frames from one video titled "<title>", in time order, about 12 seconds apart. The shot is 4 seconds long. The shot needs: <subject>.
A frame counts when it shows that subject itself, in the period, season and setting those words give. These do not count: a title card or a screen of text, a presenter or an interview, a map or diagram (unless the subject is one), a re-enactment or feature film scene when a real past event is wanted, and the right place in the wrong season or era.
Prefer a frame whose neighbours show the subject too, because the stretch cut out is longer than one frame. When no frame shows the subject itself, choose the frame that shows its setting in the right period (the same place and season without the exact action): that is better than the blind default. Answer 0 only when no frame is from the right setting at all.
Reply {"frames": [up to 5 frame numbers that count, best first], "best": the best frame number, or 0 when none counts}.
```

Subject text:

```
old   must_show; the whole intent:  "A frozen Bering Sea shoreline in January, the date on screen."
new   must_show; the first picture of the intent without overlay and purpose clauses:
      "A frozen Bering Sea shoreline in January"       (the real thing form "name (kind, date, place)" is unchanged)
```

What changed and why: the seat was asked for "the thing itself" while the subject carried things no frame can show, and 461 of 744 stored replies chose no frame. It now knows what the answer does (a stretch around the frame is cut, 0 means a blind default), is asked for the subject in its period, season and setting (ruling C) with the wrong kinds named, and for the right setting when the exact moment is not there (ruling B: a loose real picture before a blind one). Reply shape and `pick` are unchanged; `frames` is capped at 5 in the wording.

Decisions moved out of a prompt: none of the new texts asks for a judgement the inputs cannot support. The old requery asked the seat to choose a period with no film or narration in front of it; that is now forbidden in words and the facts are supplied. Ruling F (no face cut by a crop) is not carried by S13: the seat picks a time, not a crop.

#### Offline checks

No provider or network call was made. Code builders were run on the stored inputs under both sets (`E:\coding projects\Vidbush\scratch\fable_prompts_search\offline_check.py`, output `offline_check.out`). For the two model prompts the stored input was rebuilt and the expected reply reasoned through; no requery reply is stored and the contact sheets are not stored, so every claim about a model reply below needs an A/B.

**S3 (computed).**

| stored input | old sent forms | fable1 sent forms |
|---|---|---|
| alaska_v3 c004 "National Atlas of the United States map" | "National Atlas United" (stored answer: "Gerhard Richter") | the whole title with "map", then the old form |
| alaska_v3 c017 "Texas No Longer Largest headline 1958 Alaska statehood" | "Texas Longer Largest 1958" (stored answer: "MAJESTIC 12 Files") | "Texas No Longer Largest headline 1958", then the old two |
| alaska_v3 c027 "empty New York City streets Manhattan deserted" | "New York City" (stored answer: "Duck and Cover") | "empty New York City", then "New York City" |
| dunkirk_v3 c001 "British soldiers queue Dunkirk beach 1940" | "British soldiers Dunkirk 1940" | "British soldiers queue Dunkirk 1940", then the old two |
| dunkirk_v3 c003 "German infantry advance France May 1940" | "German France May 1940" (stored answer: Pink Floyd) | "German infantry advance France 1940", then the old two |
| alaska_run3 shot_006 "49-star American flag archival photo" | "star American flag" | "49-star American flag", then the old form |
| alaska_run3 shot_001 "Interstate 10 traffic aerial" | "Interstate traffic" | "Interstate 10 traffic", then the old form |

The four "British soldiers ... Dunkirk 1940" situations now send four different first forms (digging, queue, resting). Unchanged where the old form was already a situation ("Dunkirk evacuation beach 1940"). Known limit: c027 keeps "empty" and drops "streets" and "deserted" (one situation word beside a three word name). Needs an A/B: what the engines return for a four or five word form; when it is empty the old form runs, so the worst case is one wasted request per query.

**S7 (computed from the same run's `script.json`).**

| stored input | old queries (sent form in brackets) | fable1 queries |
|---|---|---|
| alaska_run3 shot_043, beat b021 (truck stop at Coldfoot) | "truck photograph", "truck close up" ("truck": "Norm Macdonald Live") | "Coldfoot Alaska truck", "Coldfoot Alaska truck close up" |
| alaska_run3 shot_027, beat b011 (count began in Toksook Bay, frozen ground) | "bay 2020s footage", "bay footage" ("bay": "About Bananas") | "Toksook Bay frozen", "Toksook Bay workers frozen", "Toksook Bay footage" |
| alaska_run3 shot_024, beat b010 (counting the people in the villages) | "people film", "people historical" ("people") | "people counting 1950s", "people 1950s" |
| alaska_run3 shot_003, beat b001 | "map photograph", "map historical" | "Hawaii map 1950s" |
| alaska_run3 shot_019, beat b007 | "lakes film", "lakes historical" | "Alaska lakes 1950s" |
| dunkirk_base shot_010, beat b004 | "Dunkirk film", "Dunkirk historical" | "Dunkirk 1940s", "Dunkirk boats 1940s" |
| dunkirk_base shot_050, beat b026 | "boats film", "boats ships historical" | "Royal Navy boats ships steering 1940s", "Royal Navy boats ships crews 1940s" |

The judge's stored reasons for shot_027 and shot_043 name exactly the missing words ("instead of Toksook Bay, Alaska", "do not depict the Dalton Highway"); the new queries carry the place. Still weak: shot_024 has no name in its beat, so "people counting 1950s" is only a little better than "people", and its decade comes from the era carried forward from an earlier beat (the beat itself is present day). That era rule is `beat_contexts`, not a query builder, and is unchanged.

**S1 (user text rebuilt; reply reasoned, needs an A/B).** For "Queries tried" only the first three stored queries were used.

- alaska_run3 shot_004 (hands unrolling an atlas map). Old reply (log): "finger pointing at map", "unfolding map", "man studying old world map". New input adds the narration ("The government's own atlas drew Hawaii at full size...") and the found titles. Rule 1 asks for who, doing what, where and when, and says a one or two noun query is what failed, so "unfolding map" should not come back; rule 3 forbids a year the input lacks. Expected: queries about a printed United States atlas with inset maps, on a table.
- alaska_run3 shot_015 (headline Texas No Longer Largest, 1959 front page). The found list shows "Alaska Becomes 49th State - 1959 (youtube: channel_logo)". Rule 4 (a reason about the copy means the subject words were right) should keep the subject and ask for another holding, for example a front page by its date, instead of drifting to "vintage newspaper front page close up" as the old reply did.
- alaska_run3 shot_024 (people, 1950s). Old reply: "1950s family picnic home movie", "1950s shoppers department store". The new input gives the film title and the narration about counting people in the villages, and rule 3 forbids moving the shot to a better known scene. Expected: village and census queries. The "1950s" in the intent is itself wrong (see S7) and the seat may keep it: the narration gives no year, so the prompt cannot correct it.
- dunkirk_base shot_029 (a war, 1940s). Old reply: "1944 troops advancing across field newsreel", "ruined city after bombardment 1945". The narration names a Royal Navy vice-admiral and the harbour; rule 3 forbids 1944 and 1945, which are not in the input. Expected: Royal Navy headquarters or harbour queries in 1940 or the 1940s.
- dunkirk_base shot_050 (boats and ships, 1940s). Old reply: "World War II naval convoy Atlantic newsreel", "landing craft Normandy 1944 beach". The narration (civilians steering their own boats, the Royal Navy requisitioned the little ships) gives the situation; "Atlantic" and "Normandy 1944" are forbidden by rule 3. Query 3 (same place and period, another moment) gives the loose real picture ruling B wants before an AI still.

Risk to watch in the A/B: the film title of both test scripts is a narration sentence, not a topic ("In the summer of nineteen forty, a third of a"), so "Film:" gives less than the prompt promises on these two projects.

**S2 and S5 (computed, same five shots).**

| shot | S2 old | S2 fable1 | S5 old | S5 fable1 |
|---|---|---|---|---|
| alaska_run3 shot_004 | "hands unfolding", "finger tracing", "atlas pages" | "atlas pages turning", "hands handling large atlas map finger tracing", "hands unrolling smoothing large paper atlas map" | "Medium shot of hands unrolling and smoothing a" | "hands unrolling smoothing large paper atlas" |
| alaska_run3 shot_015 | "Texas No", "newspaper Alaska", "Alaska statehood" | three queries, each with the headline or statehood and 1959 | "Close detail of a newspaper headline reading Texas" | "headline text Texas No Longer Largest 1959" |
| alaska_run3 shot_024 | "people" | none | "Archival footage of people 1950s" | the same (under two specific words) |
| dunkirk_base shot_029 | "war", "war film" | none | "Wide establishing archival footage of a war 1940s" | the same |
| dunkirk_base shot_050 | "boats ships", "boats", "ships" | "boats ships 1940s" | "Archival footage of boats and ships 1940s" | "boats ships 1940s" |

Neither path ran in the stored runs (no "requery seat failed" line, no shot without queries), so the gain is by reading only.

**S13 (subject text computed; reply reasoned, needs an A/B).**

| stored record | old subject, stored reply | fable1 subject |
|---|---|---|
| 05412b8e2fd4e799c6819fb1 | "A frozen Bering Sea shoreline in January, the date on screen." reply: no frame | "A frozen Bering Sea shoreline in January" |
| 0623fe2e12b8f3abf9377103 | "...an empty Manhattan street with only a few tiny figures, a big number over it." reply: no frame | "The same island nearly deserted, an empty Manhattan street with only a few tiny figures" |
| 0476222bf91a156fb07193c0 | "A small cargo plane flying low over a huge roadless valley, hinting that distance decides how goods travel." reply: no frame | "A small cargo plane flying low over a huge roadless valley" |
| 0449b180ead5496d80541045 | "...at dusk on a snowfield, framing leading toward the next scene's story of Nome" reply: frame 11 | "...Wide shot of a dog team and sled with a musher silhouetted at dusk on a snowfield" |
| 00a6294a79e024d2462cb619 | real thing form, reply: frame 12 | unchanged |

In the first three the old text asked for something a frame cannot hold (a date on screen, a number, a hint) under "the thing itself", and the seat answered none. The new subject is a picture, and the prompt adds a second aim (the right setting in the right period) with 0 kept for a sheet from the wrong setting. Two of the three sheets sample every 119 and 133 seconds, so a frame of the exact subject may not be on the sheet at all; the setting rule covers that case. Risk: more chosen frames can mean more wrong ones. Known limit: "The same island" is a back reference the code cannot resolve.

#### A/B checks

Run each on a copy of the project so the stored run is kept. `<py>` is `PYTHONPATH=. /c/projects/vidbush_tmp/.venv/Scripts/python.exe -m vidbush`. The search cache is keyed by the sent form, so the fable1 run pays the archive searches again (free engines; the paid part is the judge after it).

| site | command | what to compare | expected gain |
|---|---|---|---|
| S3 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of dunkirk_v3> --force sourcing --cost-cap 3`, and the same on a copy of `alaska_v3` | In `data/source_cache/search/{archive,nara,nasa,wikimedia}`: share of empty answers for the first form (old sent forms: 42 of 74 and 137 of 221 empty), number of distinct sent queries (now 259 of 339 planned in dunkirk_v3), titles returned for c003, c004, c017, c027; in the log, count of "off-topic results demoted to fillers"; in `shotlist.json`, candidates per shot from archive class sources | high |
| S1 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of dunkirk_base> --force judge --cost-cap 6`, and the same on a copy of `alaska_run3` | Log lines `requery`: queries with a year or place not in the script (now "1944", "Normandy", "Atlantic"), share of queries of one or two words, `new_candidates`; in `shotlist.json`: shots converted to an AI still after a requery (flags `no_match_accepted`, `below_floor`), and the judge score of the picture chosen on shot_004, shot_015, shot_024 (run 3) and shot_029, shot_050 (dunkirk_base) | high |
| S7 | `VIDBUSH_PROMPT_SET=fable1 <py> resume <copy of alaska_run3> --force shotlist --cost-cap 6`; the code-built ideas are used only for beats where the director seat gives none, so count those shots first (not checked: how to force that path without a mock seat) | `shotlist.json` queries of shots whose intent starts "Archival footage of" or "Close detail photograph of": none is a noun plus a medium word; judge `wrong_subject` share on those shots (11 such shots in run 3) | medium |
| S13 | same run as S3 (the chooser runs while sourcing long videos) | New records in `data/source_cache/segments`: share with `t` null (now 78 of 125 sampled); for 20 records with a frame chosen, look at the cut clip: does it show the subject or its setting, or a title card or presenter | medium |
| S2, S5 | no run needed: the paths did not fire in any stored run. Unit tests cover them | | low |

#### Left alone, and why

- **S4 `keyword_query`, S11 `chronam.search_params`:** exact phrase and a year range already ask by the headline and its date; loc.gov cannot be checked from this connection.
- **S6 `adapter_queries`, `thing_query`:** routing and the name plus year form; the fault there (every archive query also goes to NASA) is not wording.
- **S8 `plan/emit.py` `flat_queries`:** order and cap only.
- **S9 `review/fixes.py` `comment_query`:** the operator's own words.
- **S10 `webimage.newspaper_query`, S14 pass through adapters (youtube, pexels, pixabay, openverse, webimage):** the planned query reaches the engine whole.
- **S12 `wikimedia.entity_names`:** entity first; only its text search loop changed, to let the three fable1 forms run.
- **S15 `base.relevance`, `registry.relevant`:** still scores results against the planned query, not the sent form, so the longer first form does not change which results become fillers.
- **Person portrait queries in `still_ideas`:** a named person with "portrait" is already a specific ask.
- **Not owned by this group, fault stands:** the planner's queries rule (`vidbush/plan/prompts.py`), the picker's `search_again` queries (`vidbush/judge/pick_prompts.py`), the director's queries rule (`vidbush/shots/seat.py`). Ruling C has to reach those to change what is planned; this group only stops the builders from throwing the situation away.

#### Token count

Characters divided by 4. Code builders send no model tokens.

| prompt | old | new |
|---|---|---|
| S1 system (`REQUERY_SYSTEM`) | 96 | 796 |
| S1 user text | 120 to 220 | 200 to 320 |
| S13 system (`SYSTEM`) | 33 | 94 |
| S13 user text, without the subject | 84 | 244 (plus one image, unchanged) |
| group total per call pair | about 385 | about 1395 |

The new texts are longer, not shorter: the old ones were short because they left out the purpose, the inputs and the rule that mattered. Cost effect: the requery ran 35 to 98 times per film, so about 700 more input tokens each on the director seat (under 70,000 tokens per film); the frame chooser adds about 220 text tokens beside an image on the cheapest seat.
