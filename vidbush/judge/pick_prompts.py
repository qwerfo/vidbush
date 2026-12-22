"""Prompts for the picker (describe once, pick by comparison) and for the ladder's re-direct.

General for any niche and script: every example is invented and labelled as an example. Each principle
carries its reason, because a model applies a rule it understands more consistently than a bare order.
"""
from __future__ import annotations

import json
from typing import Any

from .. import prompt_set
from ..plan import vocab as V

PICK_SYSTEM = (
    "You are the picture editor of a documentary. For one scene you get its purpose, each clause with what "
    "it should show, and the pool of assets found for the scene: a written record of each asset and a "
    "numbered image of each. You assign pictures to clauses by comparing the assets with each other. "
    "Reply with one JSON object only."
)

PICK_RULES = [
    "What your output is used for: each pick is cut in at the clause's first word and plays from the start "
    "time you give, shown plain: no words are ever typed over it. A clause you leave without a pick is filled "
    "in this order: your fitting picture, a complete layout, a neighbouring picture held a little longer, an AI "
    "still (only where allowed), your loose picture. So saying nothing fits is cheap; a wrong picture is not.",
    "pick: the asset that shows the thing the clause is about at the moment it is said, because the viewer "
    "hears the words and looks for them on screen. Example (invented): for 'the mill closed in the winter of "
    "the flood' a picture of the mill closed or of the flood is the pick.",
    "Fit means the situation, not a shared noun. Each clause has a setting (period, season, place, "
    "circumstance) and each asset a record (shows, place, period, look). An asset fits a clause only when "
    "period, season, setting and circumstance agree with what is being said; refuse a mismatch, because the "
    "viewer sees a summer street under a line about a winter storm, or a modern crowd under a line about a "
    "1920s celebration, as a mistake. A modern picture may cover a historical clause only when its subject is "
    "unchanged by time (a landscape, a mountain, a coastline, the open sea). Sharing a word with the "
    "narration is not fitting.",
    "fitting: for a clause with no pick, and for every full layout clause (in case the layout cannot be "
    "drawn), the asset that best fits the situation described, by the rule above, though it does not show "
    "the specific thing. Example (invented): for 'in the winter of 1890 the miners slept in tents on the ice' "
    "a black and white photograph of a tent camp in snow fits; a modern summer campsite does not. Null when "
    "nothing fits.",
    "fitting and loose are always a photograph or film of the real world: never a page, newspaper, letter, "
    "map, drawing, cartoon or graphic, because a viewer reads a page as the very document the line names.",
    "Never pick, as pick, fitting or loose, a clip from a feature film or television drama (recognisable "
    "actors, a film's staging), a picture whose main content is a small sign, plaque or page the viewer cannot "
    "read full screen, or a picture with a burned-in title, channel name or caption.",
    "hold: for a clause with no pick, 'previous' or 'next' when that neighbouring clause's picture also fits "
    "this clause's situation and could stay on screen across it, else empty.",
    "loose: for every clause with neither pick nor fitting (even when a hold or an AI still may fill it), the "
    "real asset that best keeps the viewer in the "
    "story: the same place, the same people or the same subject, shown plain while the narration explains. "
    "A landscape or street of the story's region is a good loose picture for almost any line about it. Null "
    "only when every asset would show the viewer something false (a different named place or person, or "
    "modern objects under a historical line); a clause with nothing at all is far worse than a loose picture.",
    "A named real thing (the clause's real_thing) is only shown by an asset whose record supports that it is "
    "that thing: its title, description, page text, date, or the text visible in the frame. A look-alike is "
    "refused, because a viewer who knows the subject sees the substitution and stops trusting the film. For "
    "every pick of a clause with a real_thing, copy into identity the exact words of the record that show "
    "it is that thing, and name the record field they come from (title, description, page_url, date, "
    "text_in_frame, ocr_text). Code checks that the record names it (its proper names, not every word of the "
    "clause's description of it).",
    "The moment matters as much as the name: a picture of the named place or object in another period "
    "(a modern photograph of a place the clause shows in a war, a ruin for a working building) is related, "
    "not the thing at the moment it is said, because the viewer sees the wrong time. Use the record's period, "
    "look and date. Example (invented): for 'the pier was crowded with refugees in 1912' a recent photo of "
    "the empty pier is related.",
    "A document is only accepted as evidence when the quoted words were found on the page: a page that only "
    "looks similar would put the marks on words that are not there. For a document_focus with passages, "
    "pick a document only when its ocr_text or text_in_frame contains each passage; code checks this.",
    "Between two assets that both fit, prefer the one with an open licence (public domain or Creative "
    "Commons) because it can be published safely; then the sharper one; then the one that has not already "
    "been near this subject in the film, so the film keeps showing new things.",
    "Never pick an asset whose record lists a watermark, a stock preview mark, burned-in subtitles or a "
    "channel logo (they are removed from the pool before you see it; if one slips through, refuse it).",
    "start: for a video, the second in the asset where the shot begins, inside one of the record's usable "
    "ranges, so that start plus the shot length stays inside the clip. The record's frame times tell you what "
    "plays when. For a still, leave start null.",
    "One asset may cover at most two shots in a row (a whole view, then one closer view): never three. Using "
    "an asset again anywhere else is allowed only as a deliberate callback at least 60 s after its last "
    "showing: set callback true and say what changed.",
    "The previous scene's last picks are given so the cut into this scene reads as continuous: do not open "
    "with the same picture, and prefer a first picture that follows on from them.",
    f"AI stills are marked ai. Never pick one for a named real person or a document, and never in the first "
    f"{V.AI_OPENING_S:g} s of the film. At most {V.AI_RUN_MAX} AI stills in a row, each on screen at most "
    f"{V.AI_HOLD_MAX_S:g} s. Never give an AI still as fitting or loose.",
    "label: a place, name or date label, only when the picked asset's record supports it (the label words "
    "appear in its title, description, date, page text or visible text). Give label_source, the record "
    "field it comes from. Otherwise empty: a label is never written from what the clause hoped to show.",
    "For a clause with no pick: set pick null, say in reason what the pool has and what is missing, and give "
    "search_again: 1 to 3 queries that could find the missing picture, written from what the pool did "
    "contain and what it lacked (example, invented: the pool has the modern bridge but no photograph of its "
    "opening, so 'bridge opening ceremony 1931 photograph').",
    "For layout clauses, pick pictures for the elements that have a picture_subject (element_picks), and "
    "for over-picture layouts and panels the picture beneath (pick). For a document_focus, document_pick is "
    "the document itself, never AI; pick is the footage beneath it unless its presentation is full.",
    "No em dash characters anywhere.",
]

PICK_OUTPUT = {
    "picks": [{"clause": "c001", "pick": 12, "start": 3.5, "reason": "short", "identity": "",
               "identity_field": "", "label": "", "label_source": "", "callback": False,
               "search_again": [], "element_picks": [{"element": 0, "pick": 7, "start": None}],
               "document_pick": None, "fitting": None, "fitting_start": None, "hold": "",
               "loose": None, "loose_start": None}],
}


def pick_prompt(scene_purpose: str, clauses: list[dict[str, Any]], records: list[dict[str, Any]],
                previous: list[dict[str, Any]], image_note: str) -> str:
    if prompt_set.active() == "fable1":
        return pick_prompt_fable1(scene_purpose, clauses, records, previous, image_note)
    body = {"scene_purpose": scene_purpose, "clauses": clauses, "assets": records,
            "previous_scene_last_picks": previous, "images": image_note, "rules": PICK_RULES,
            "output": PICK_OUTPUT}
    return json.dumps(body, ensure_ascii=False)


def pick_retry(prompt: str, previous: Any, errors: list[str]) -> str:
    return (prompt + "\n\nYour previous reply is below, followed by the problems code found in it. Return the "
            "whole corrected JSON object, every clause again, fixing each problem.\n\nPrevious reply:\n"
            + json.dumps(previous, ensure_ascii=False)[:16000] + "\n\nProblems:\n"
            + "\n".join(f"- {e}" for e in errors))


RESTATE_SYSTEM = (
    "You are the director of a documentary. The editor found no picture for some clauses. You restate each "
    "one as a layout that needs no missing picture. Reply with one JSON object only."
)

RESTATE_KINDS = {
    "number_over_footage": "a number from the clause, with its unit, over real footage we have",
    "split_comparison": "two things we do have pictures of, side by side",
    "date_title": "a date or period title over related real footage",
    "route_map": "a map of the places or the route the clause names",
}

RESTATE_RULES = [
    "What your output is used for: code draws the layout from your fields over the asset you name, so the "
    "clause states its point without the picture that could not be found. A layout that needs a picture we "
    "lack fails again.",
    "Choose kind from the list given. Use only assets from the pool list, by number, and only ones whose "
    "record shows real footage or a real photograph (never an AI still beneath a named real person, event "
    "or document).",
    "The asset beneath must not contradict the clause's place or period (no modern beach under a past "
    "event), because the typed words then sit on a picture that says something else.",
    "text: what is typed on screen, at most 6 words: only a number with its unit, a date, or short labels; "
    "never a stretch of the narration typed out. anchor: the exact clause words the text appears on.",
    "A layout is drawn only when it is complete: both pictures of a comparison, every place of a map, the "
    "picture beneath. When it cannot be complete, set kind null.",
    "For route_map give places, the place names in the order they are said. For split_comparison give "
    "pictures, two asset numbers, and text as 'left words / right words'. For the other kinds give beneath, "
    "the asset the text sits over.",
    "When no layout can state the clause honestly with what we have, set kind null and say why.",
    "No em dash characters anywhere.",
]

RESTATE_OUTPUT = {"restated": [{"clause": "c001", "kind": "text_over_footage", "text": "", "anchor": "",
                                "beneath": 4, "pictures": [], "places": [], "reason": "short"}]}


def restate_prompt(scene_purpose: str, clauses: list[dict[str, Any]], pool: list[dict[str, Any]]) -> str:
    if prompt_set.active() == "fable1":
        return restate_prompt_fable1(scene_purpose, clauses, pool)
    return json.dumps({"scene_purpose": scene_purpose, "clauses_with_nothing": clauses, "pool": pool,
                       "kinds": RESTATE_KINDS, "rules": RESTATE_RULES, "output": RESTATE_OUTPUT},
                      ensure_ascii=False)


# ---------------------------------------------------------------- prompt set fable1
# Chosen at call time by pick_prompt and restate_prompt (and by ladder.py for the restate system prompt).
# What changed and why is in docs/FABLE_PROMPTS.md. Order of each text: what the reply is used for,
# the inputs field by field, the rules, the data, and the reply format last, so a request cut from the front
# still ends with the format and the answer to give when the data is missing.

PICK_BRIEF_FABLE1 = (
    "Your choices go straight into the film: code checks your reply against the asset records and cuts each "
    "picture in at its clause, and nobody reviews them before the render. The viewer hears each clause and "
    "looks at the screen for what the words say, so a picture from the wrong time, season or place reads as "
    "a mistake, and a clause with nothing on screen is the worst result.\n\n"
    "What happens to a clause. A pick is cut in at the clause's first word and plays from your start time, "
    "shown plain: no narration is ever typed over it. A clause without a pick is filled by the first of these "
    "that works: your fitting asset, a layout drawn by code, your hold, an AI still where allowed, your loose "
    "asset. So fitting and loose decide most clauses that have no exact picture.\n\n"
    "Inputs.\n"
    "clauses, one row each: words (what is said), at_s (seconds from the start of the film), seconds (how long "
    "its picture is on screen), subject (what the director hoped to see), setting (the period, season, place "
    "and circumstance of what is said), real_thing (a named real person, place, object, event or document the "
    "picture must truly be), treatment and presentation (picture, or a layout: see Layout clauses), needs_pick "
    "(false: a layout fills the screen and pick stays null), medium (what the director prefers: moving, still "
    "or either), grammar (the director's labels: sequence asks for one asset on this clause and the next, "
    "callback for a return to an earlier picture). Layout clauses only: element_pictures, needs_document_pick, "
    "document_purpose and passages.\n"
    "assets, one row each; n is the asset's number and the number on its image.\n"
    "- shows, people, place, period, look, text_in_frame, quality, usable: what a describer saw in this asset's "
    "frames. ocr_text: text a reader found in them. Trust these and the image for what is on screen.\n"
    "- facts (title, description, source, date, page_url): what the uploader or archive wrote about the whole "
    "upload. A clip can be a few seconds of a long video, so facts say where an asset comes from, not what "
    "these frames show.\n"
    "- ai (an AI still), open_licence, clip (first and last second of a video), frame_times (the times of the "
    "frames in its image), used_earlier_at (the clause of an earlier scene that already shows it).\n"
    "previous_scene_last_picks: the last pictures of the scene before."
)

PICK_RULES_FABLE1 = [
    "Fit means the situation, not a shared word. An asset fits a clause only when period, season, place and "
    "circumstance (its shows, place, period, look and image against the clause's setting) agree with what is "
    "being said. Refuse a mismatch: the viewer sees a summer street under a line about a winter storm, or a "
    "modern crowd under a line about a 1920s celebration, as a mistake. A modern picture may cover a "
    "historical clause only when its subject is unchanged by time (a landscape, a mountain, a coastline, the "
    "open sea).",
    "pick: the asset that shows the thing the clause is about, at the moment it is said, and fits. The same "
    "place or object in another period (a modern photograph of a place the clause shows in a war, a ruin for a "
    "working building) is related, not the thing. If your reason would say 'not X, but the closest', it is not "
    "a pick: give it as fitting or loose, so the steps in between still get their turn. Example (invented): "
    "for 'the mill closed in the winter of the flood', a photograph of the shut mill in snow is a pick and "
    "last summer's photograph of the same mill is not. Example (invented): for 'the comet returned in 1910', "
    "a 1910 photograph of that comet is a pick and a modern photograph of another comet is not.",
    "A clause with a real_thing takes a pick only when two things hold. The frames show it: shows, place or "
    "text_in_frame describe that thing, not merely something else from an upload that is about it (animals in "
    "a field, from a video titled with a road's name, do not show the road). And the record names it: copy "
    "into identity one unbroken run of words from a single field, containing every word of real_thing.name "
    "apart from small words such as 'the' and 'of', spelled the same, and put that field in identity_field "
    "(title, description, page_url, date, text_in_frame or ocr_text). Code applies this second test word for "
    "word and removes a pick that fails it. A date alone is not identity. When the record names the thing "
    "only in other words, or does not name it, the asset is not a pick: give it as fitting if it shows the "
    "right situation. A look-alike is never a pick, because a viewer who knows the subject sees the "
    "substitution and stops trusting the film.",
    "fitting: for every clause without a pick (also when needs_pick is false, in case the layout cannot be "
    "drawn), the real asset whose situation agrees with the clause though it does not show the exact thing. "
    "Say in reason what agrees and what is missing. Null when nothing fits. Example (invented): for 'in the "
    "winter of 1890 the miners slept in tents on the ice', a black and white photograph of a tent camp in snow "
    "fits and a modern summer campsite does not, though both show tents. Example (invented): for 'the "
    "orchestra spent its first season in a borrowed hall', a 1930s photograph of musicians rehearsing in a "
    "plain hall fits and a modern concert under stage lights does not.",
    "loose: for every clause with neither pick nor fitting, the real asset that best keeps the viewer in the "
    "story: the same place, the same people or the same subject, shown plain while the narration explains. A "
    "landscape or a street of the story's region serves almost any line about it.",
    "fitting and loose are a photograph or film of the real world. Never an AI still, and never a page, map, "
    "drawing or graphic (look document or illustration), because a viewer reads a page as the very document "
    "the line names. Never a picture the viewer would take for a different named person or place, one with "
    "modern objects under a historical line, or one whose quality lists low_resolution (code refuses it).",
    "Every clause that needs a picture names a pick, a fitting or a loose asset: code sends the reply back "
    "otherwise. Leave all three null only when every asset would show the viewer something false.",
    f"An asset fills one clause in the whole film. The one exception is a pick on two clauses in a row (a "
    f"whole view, then a closer one): never three, and at most {V.HOLD_MAX_S:g} s on screen together. Code "
    f"refuses any pick on a clause longer than {V.HOLD_MAX_S:g} s: give that asset as fitting instead. When "
    f"several clauses name one asset as fitting or loose, only the earliest gets it and the rest go to an AI "
    f"still or stay empty. So decide which clause each asset serves best, and give different assets to "
    f"different clauses for as long as the pool allows; repeat one as loose only when nothing else suitable "
    f"is left.",
    f"An asset with used_earlier_at is spent: code refuses it as pick, fitting or loose. The exception is a "
    f"deliberate return to an earlier picture: pick it with callback true and say in reason what has changed "
    f"(code refuses a return within {V.REPEAT_GAP_S:g} s).",
    "The first 60 seconds decide whether the viewer stays. Clauses with at_s under 60 get first call on the "
    "strongest real assets (sharp, plainly the subject, moving where there is a choice), ahead of later "
    "clauses, and each of them names a pick, a fitting or a loose asset wherever any asset can be shown "
    "without telling the viewer something false.",
    f"hold: 'previous' when the picture of the clause before also fits this clause and can stay on screen "
    f"across it, 'next' when the picture of the clause after can start early. Only when that neighbour has a "
    f"real pick, the two clauses together last at most {V.HOLD_FILL_MAX_S:g} s and, for 'next', the clause "
    f"after is a plain picture clause; else empty. A hold can fail, so name loose as well.",
    f"An AI still (ai true) can only be a pick, and only when no real asset is a pick for the clause: never "
    f"for a clause whose real_thing is a person or a document, never where at_s is under {V.AI_OPENING_S:g}, "
    f"only for a clause of at most {V.AI_HOLD_MAX_S:g} s, and at most {V.AI_RUN_MAX} in a row.",
    "Never use, as pick, fitting or loose: a clip from a feature film or television drama (recognisable "
    "actors, staged scenes); a picture whose main content is a small sign, plaque or page the viewer cannot "
    "read full screen; a picture with a burned-in title, channel name, caption, watermark or subtitles "
    "(quality lists these).",
    "Between two assets that both fit, prefer open_licence true, because it can be published safely; then the "
    "sharper one; then the one less like what the film has already shown near this subject.",
    "start: for a video, the second in the asset where the shot begins, inside a usable range and no later "
    "than the clip's end minus the clause's seconds, so the shot stays inside the clip. Null for a still. "
    "fitting_start and loose_start likewise.",
    "label: a place, a name or a date printed on the picture. Only for a pick whose frames show the named "
    "thing, and only words found in the asset's facts or visible text; put that field in label_source. "
    "Otherwise empty. A label never comes from what the clause hoped to show, nor from the title of an upload "
    "whose frames show something else.",
    "search_again: for a clause with no pick, 1 or 2 search queries for the missing picture: the subject in "
    "its situation, with the place, the period or year and the medium (photograph, film, newsreel). Never ask "
    "for a map, chart or graphic. Example (invented): the pool has the modern bridge but not its opening, so "
    "'bridge opening ceremony 1931 photograph'. Example (invented): the pool has studio portraits but nobody "
    "at work, so 'telephone operators at switchboard 1920s film'.",
    "Layout clauses. Where a layout sits over a picture or in a panel (needs_pick true), pick is the picture "
    "beneath, chosen by these same rules. element_picks: for each entry of the clause's element_pictures, the "
    "asset that shows its picture_subject, as {\"element\": 0, \"pick\": 7, \"start\": null}; leave an entry "
    "out when no asset shows it. For a document_focus clause, document_pick is the document itself, never AI, "
    "and only an asset whose ocr_text or text_in_frame contains each of the clause's passages (code checks; a "
    "page that only looks similar would put the marks on words that are not there). Its pick is the footage "
    "beneath, unless presentation is full.",
    "Do not open the scene on a picture from previous_scene_last_picks; prefer a first picture that follows "
    "on from them.",
    "reason: one or two short sentences. No em dash characters anywhere.",
]

# Two rows from two invented films; the same fields as PICK_OUTPUT, which the parser reads (edit.PICK_KEYS).
PICK_OUTPUT_FABLE1 = {
    "picks": [
        {"clause": "c012", "pick": 7, "start": 3.5,
         "reason": "Asset 7 shows the shut mill under snow and its title names the mill.",
         "identity": "Harlan Mill in the flood winter", "identity_field": "title", "label": "Harlan Mill",
         "label_source": "title", "callback": False, "search_again": [], "element_picks": [],
         "document_pick": None, "fitting": None, "fitting_start": None, "hold": "", "loose": None,
         "loose_start": None},
        {"clause": "c013", "pick": None, "start": None,
         "reason": "No picture of the 1910 comet. Asset 4 is a night sky over rooftops in those years: period "
                   "and circumstance agree, the comet is missing.",
         "identity": "", "identity_field": "", "label": "", "label_source": "", "callback": False,
         "search_again": ["comet over rooftops 1910 photograph"], "element_picks": [], "document_pick": None,
         "fitting": 4, "fitting_start": None, "hold": "", "loose": None, "loose_start": None},
    ],
}


def _rows(items) -> str:
    """One compact JSON row a line: the same data as the original prompt's lists in fewer characters.
    An empty list is said in words, so it does not read as data lost on the way."""
    return "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in items) or "(none)"


def _numbered(rules: list[str]) -> str:
    return "\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1))


def _lean(record: dict[str, Any]) -> dict[str, Any]:
    """An asset row without what the picker cannot use: the pixel size, the licence string (open_licence
    carries it) and a video page address, which holds an id and no words."""
    facts = {k: v for k, v in (record.get("facts") or {}).items() if k not in ("size", "licence")}
    if "youtu" in str(facts.get("page_url", "")):
        del facts["page_url"]
    return {**record, "facts": facts}


def pick_prompt_fable1(scene_purpose: str, clauses: list[dict[str, Any]], records: list[dict[str, Any]],
                       previous: list[dict[str, Any]], image_note: str) -> str:
    with_pick, without = (json.dumps(r, ensure_ascii=False) for r in PICK_OUTPUT_FABLE1["picks"])
    # an empty pool is a real case (nothing was found for the scene): the rows are still wanted, for their
    # reason and search_again, so it must not be taken for a request that lost its data
    assets = _rows(_lean(r) for r in records) if records else (
        "(none: no asset was found for this scene. Give every clause its row with pick, fitting and loose "
        "null, a reason and search_again.)")
    return (f"{PICK_BRIEF_FABLE1}\n\nHow to decide.\n{_numbered(PICK_RULES_FABLE1)}\n\n"
            f"scene_purpose: {scene_purpose}\n\nclauses:\n{_rows(clauses)}\n\n"
            f"assets:\n{assets}\n\n"
            f"previous_scene_last_picks:\n{_rows(previous)}\n\nimages: {image_note}\n\n"
            'Reply format. One JSON object, {"picks": [...]}, with one row for every clause, in order, and '
            "every field in every row.\n"
            f"Example row with a pick (invented): {with_pick}\n"
            f"Example row without a pick (invented, another film): {without}\n"
            'If this request reached you without its clauses, reply {"picks": []} and nothing else.')


RESTATE_SYSTEM_FABLE1 = (
    "You are the director of a documentary. The picture editor found no picture for some clauses of one "
    "scene. For each you decide whether a simple layout drawn by code (a number, a date, two pictures side by "
    "side, a map) states the clause's point, or whether the clause is better left to a plain picture. Reply "
    "with one JSON object only."
)

RESTATE_BRIEF_FABLE1 = (
    "What your reply is used for. Code draws each layout you give from your fields alone, and nobody reviews "
    "it before the render. A clause you leave at kind null is not lost: it is filled next by a neighbouring "
    "picture held on, an AI still or a loosely related real picture. So kind null is the usual answer, and a "
    "layout is worth giving only when the clause says a number, a date, a comparison or a route the viewer "
    "should read. A layout that cannot be drawn whole is dropped.\n\n"
    "Inputs.\n"
    "clauses_with_nothing, one row each: words (what is said), seconds (how long the layout would be on "
    "screen), treatment (what the director first planned), subject and setting (what the director hoped to "
    "see: its period, season, place and "
    "circumstance), real_thing (a named real thing the picture must truly be), names_it (the pool assets "
    "whose record names that real_thing), why_nothing (the picture editor's note on what the pool lacks).\n"
    "pool, one row for each real asset not yet shown in the film: n (its number), media, shows, place, period "
    "and look (what a describer saw in its frames), title (the uploader's title for the whole upload, which "
    "may say more than these frames show), clip_s (the length of a video in seconds)."
)

RESTATE_KINDS_FABLE1 = {
    "number_over_footage": "a number the clause says, with its unit, over a pool picture",
    "split_comparison": "two things the clause compares, each shown by a pool picture, side by side",
    "date_title": "a date or period the clause says, over a pool picture",
    "route_map": "a map drawn by code from place names alone: two or more places the clause names. It uses no "
                 "pool asset, and a map picture in the pool is not a route_map",
}

RESTATE_RULES_FABLE1 = [
    f"text: what is typed on screen, at most 6 words: a number in digits with its unit, a date, or a short "
    f"label, taken from what the clause says. Never a stretch of the narration typed out. anchor: the exact "
    f"words of the clause the text appears on.",
    "beneath (number_over_footage and date_title): the pool asset the text sits on. It must fit the clause as "
    "a picture would: its period, season, place and circumstance agree with the clause's setting, because "
    "typed words on a picture from another situation tell the viewer two different things. Sharing a word or "
    "a region with the clause is not fitting. It is a photograph or film, never a map, page, drawing or "
    "graphic (look document or illustration). Example (invented): '340 beds', for a line about a new "
    "hospital, sits on a period photograph of one of its wards, not on a clip of the town's harbour. Example "
    "(invented): 'March 1931', for a line about a bank closing, sits on a 1930s street with a queue at a "
    "door, not on a modern shopping street.",
    "Under a clause with a real_thing the viewer reads the picture beneath as that thing, so beneath must be "
    "one of the clause's names_it numbers. When names_it is empty, give route_map if the clause names two "
    "places, else kind null.",
    "Each asset serves one clause: code keeps the first clause that names it and drops the others, so never "
    "name one asset twice.",
    f"A video beneath needs clip_s of at least the clause's seconds. A still beneath only where seconds is at "
    f"most {V.HOLD_MAX_S:g}.",
    "split_comparison: pictures is two asset numbers, each plainly showing its side, and text is 'left words "
    "/ right words'.",
    "route_map: places is the place names in the order they are said, each written so a map can find it "
    "('town, region or country'). No text, anchor or beneath.",
    "When no layout states the clause honestly with what the pool has, set kind null and give only clause, "
    "kind and reason.",
    "No em dash characters anywhere.",
]

# Three rows from three invented films: two current kinds and the usual null answer.
RESTATE_OUTPUT_FABLE1 = {
    "restated": [
        {"clause": "c020", "kind": "number_over_footage", "text": "340 beds",
         "anchor": "three hundred and forty beds", "beneath": 4, "pictures": [], "places": [],
         "reason": "The clause states the size of the new hospital; asset 4 is one of its wards in those years."},
        {"clause": "c021", "kind": "route_map", "text": "", "anchor": "", "beneath": None, "pictures": [],
         "places": ["Lisbon, Portugal", "Recife, Brazil"],
         "reason": "The clause names both ends of the crossing."},
        {"clause": "c022", "kind": None, "reason": "A question to the viewer: no number, date or place to read."},
    ],
}


def restate_prompt_fable1(scene_purpose: str, clauses: list[dict[str, Any]], pool: list[dict[str, Any]]) -> str:
    kinds = "\n".join(f"- {k}: {v}" for k, v in RESTATE_KINDS_FABLE1.items())
    examples = "\n".join(f"Example row (invented): {json.dumps(r, ensure_ascii=False)}"
                         for r in RESTATE_OUTPUT_FABLE1["restated"])
    return (f"{RESTATE_BRIEF_FABLE1}\n\nKinds.\n{kinds}\n\nHow to decide.\n{_numbered(RESTATE_RULES_FABLE1)}\n\n"
            f"scene_purpose: {scene_purpose}\n\nclauses_with_nothing:\n{_rows(clauses)}\n\n"
            f"pool:\n{_rows(pool)}\n\n"
            'Reply format. One JSON object, {"restated": [...]}, with one row for every clause, in order.\n'
            f"{examples}\n"
            'If this request reached you without its clauses, reply {"restated": []} and nothing else.')
