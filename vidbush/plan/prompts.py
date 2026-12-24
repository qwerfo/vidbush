"""Prompts for the clause-first planner. General for any niche and script: every example is invented and
labelled as an example."""
from __future__ import annotations

import json
from typing import Any

from .. import prompt_set
from ..models import LAYOUT_ROLES
from . import vocab as V

DIRECTOR_SYSTEM = (
    "You are the director of a long-form documentary for YouTube. You plan what the viewer sees, clause by "
    "clause, for one scene at a time. Think in scenes: first decide what the viewer should discover, "
    "understand or feel in this scene, then choose for each clause the picture or layout that serves that, "
    "not merely one that matches its nouns. Reply with one JSON object only."
)

DIRECTOR_RULES = [
    "What your output is used for: every clause becomes a cut at the moment its first word is spoken. "
    "Researchers search the listed sources with your queries for the real_thing and the subject; an editor "
    "then compares the pictures found and picks one per clause, or answers that nothing fits. Layouts are "
    "drawn by code from your elements, each element appearing on its anchor words.",
    "When the specific picture cannot be found, the editor fills the clause in this order: a real picture that "
    "fits the situation (same period, season, setting and circumstance), shown plain; a neighbouring real "
    "picture held a little longer; an AI still; a loosely related real picture. The narration's words are never "
    "typed over a picture in place of the missing one. An AI still is never used for a named real person or a "
    "document, so for those name the real_thing precisely and give queries that can find the real one.",
    "setting: when and where the clause happens, as the story tells it: period (a year, decade or 'present "
    "day'), season ('winter', 'summer', or 'any' when the story does not say), place (as precise as the script "
    "allows) and circumstance (one short phrase of what is going on, example, invented: 'families sheltering "
    "from a storm at night'). The editor refuses a picture whose period, season, setting or circumstance "
    "disagrees, because a viewer sees a summer pier under a winter storm as a mistake.",
    "scene_purpose: one sentence on what the viewer should discover, understand or feel in this scene.",
    "subject: one plain sentence of what the viewer should see, reflecting what the clause means in the "
    "story, not only its nouns. Example (invented): for 'the town paid the doctor in fish because it had no "
    "money' the subject is 'a doctor being handed a fish as payment', not 'a fish'.",
    "treatment: picture, hold, or one layout kind. hold keeps the previous clause's picture or layout on "
    "screen across this clause; use it to merge clauses that are about the same thing, and say why in "
    "reason. The first clause of a scene is never a hold. A shot (a clause plus its holds) must not run "
    f"over {V.HOLD_MAX_S:g} s for a picture or {V.LAYOUT_HOLD_MAX_S:g} s for a layout.",
    "Use a layout where it explains better than a picture: a comparison, a striking number, a person "
    "introduced by name, a spoken list, a jump in time, a journey or distance, a unit conversion, comparable "
    "numbers, a document the narration quotes. Most clauses stay pictures. Vary intensity: follow a dense "
    "layout with a simple picture. A layout is drawn only when all of it can be shown: every picture it needs, "
    "every place on a map, and at least 3 s on screen from its first anchored word; otherwise the clause keeps "
    "a plain picture, so plan layouts whose content exists.",
    "presentation is required for route_map, chart, table, timeline and document_focus, with a short "
    "presentation_reason. Panel is the default: when a map, chart, table, timeline or period document supports "
    "what is being said while a good real picture is on screen, it rides as a panel over that picture, placed "
    "by the picture, because the picture keeps the viewer in the scene while the graphic orients them. Full "
    "only when the graphic is itself the subject of the clause, or for a hero moment. Wherever the narration "
    "moves between named places, measures a distance or size, or compares quantities, plan a route_map, chart, "
    "table or timeline there (a panel over the picture by default), never a photograph of a map or chart: code "
    "draws them accurately from your elements, while a found map picture is usually the wrong map. full_then_dock "
    "when it is introduced full screen and stays useful as context while the narration moves on; "
    "panel_then_expand when it sits as a panel and grows to full screen when the narration turns to its detail "
    "(stage 2 elements appear then). Do not choose a position on screen.",
    "document_focus takes a presentation and a presentation_reason like the graphics, and a purpose in "
    "layout.purpose: evidence (a specific passage is quoted or referred to), period (the document is there for "
    "atmosphere or to place the story in time) or subject (the narration is about the document itself). How to "
    "choose, and why: a document proves something only when the viewer can see the words being quoted, so "
    "evidence goes in close and marks the passage; a document used for atmosphere should not stop the story, "
    "so it rides as a panel over footage; a full frame is for when the document is what the narration is about. "
    "A document is never a static full page: whenever it fills the frame, passages are marked as they are "
    "spoken. For evidence and subject give the passages to mark in spoken order as elements: text is the exact "
    "words expected on the page, anchor the narration words it is marked on. Example (invented): 'the council "
    "minutes record that the bridge was condemned in the spring' is evidence; the element text is 'bridge "
    "condemned' and its anchor 'the bridge was condemned'.",
    "real_thing, when the clause names something that exists: name, kind (person, place, document, object, "
    "event), date and place, as precisely as the script allows. null otherwise.",
    "medium: moving when the subject is an action or a place best seen in motion, still when it is a "
    "photograph, portrait, document or object, either when both serve.",
    "anchor: the exact words of this clause the picture lands on, copied from the clause.",
    "queries: an object with source classes as keys and 1 to 3 queries each, written for that class (an "
    "archive wants a name and a year; a stock library wants a plain description). Only the classes that can "
    "hold this subject. A hold has no queries.",
    "layout, for a layout treatment: title where the layout has one, and elements in spoken order, each "
    "{role, text, anchor, picture_subject, stage}. anchor is the exact narration words the element appears "
    "on; they must be spoken inside this clause or the hold clauses that follow it. text is what is typed on "
    "screen, at most 6 words, and only what adds something the picture cannot: a number with its unit, a "
    "name, a date, a short label on a graphic, or (document_focus) a passage marked on its real page. Never a "
    "stretch of the narration typed out, because the viewer is already hearing it. A number carries its unit "
    "(example, invented: '40 KM', not '40'). "
    "picture_subject is the real picture the element needs, or empty. stage is 1, or 2 for detail that "
    "appears after a panel_then_expand. A timeline has a timeline_id; reuse that id in a later clause to "
    "return to the same timeline with its earlier events still on it.",
    "Each element must stay readable: it appears on its anchor words and needs 0.3 s per word, at least 1 s, "
    "before the shot ends; elements are listed in the order their anchors are spoken.",
    "grammar: a list, possibly empty, of labels you deliberately use: sequence (a whole view, then one closer "
    "view of the same subject or photograph on the next clause; one picture serves at most two shots in a "
    "row), callback (showing an earlier picture again because its meaning has changed, never within a minute "
    "of its last showing; set callback_to to that clause id), hero (one of "
    "two to four moments in the whole video that deserve the richest treatment), quiet (the music should "
    "drop away here before a reveal). Explain each label in grammar_note.",
    "Pictures that would be on screen for a long time or that the story returns to are worth a sequence or a "
    "callback; otherwise show something new on each clause.",
    "The first 60 seconds decide whether a viewer stays: the opening scene is the strongest stretch of the film. "
    "It opens on a strong real picture with motion or on a complete layout landing on its words, and no AI "
    "still is planned in its first 15 seconds.",
    "No em dash characters anywhere. Keep every string short and concrete.",
]

OUTPUT_SHAPE = {
    "scene_purpose": "one sentence",
    "clauses": [{
        "id": "c001", "subject": "one plain sentence", "treatment": "picture|hold|<layout kind>",
        "reason": "why hold or why this layout; empty for a plain picture",
        "presentation": "full|panel|full_then_dock|panel_then_expand (route_map, chart, table, timeline only)",
        "presentation_reason": "short",
        "medium": "moving|still|either",
        "setting": {"period": "1925 | 1950s | present day", "season": "winter|spring|summer|autumn|any",
                    "place": "", "circumstance": "short phrase"},
        "anchor": "exact words from the clause",
        "real_thing": {"name": "", "kind": "person|place|document|object|event", "date": "", "place": ""},
        "queries": {"archive": ["Name 1920"], "stock": ["plain description"]},
        "layout": {"title": "", "timeline_id": "", "purpose": "evidence|period|subject (document_focus)",
                   "elements": [
            {"role": "", "text": "", "anchor": "", "picture_subject": "", "stage": 1}]},
        "grammar": [], "grammar_note": "", "callback_to": "",
    }],
}


# Prompt set fable1 (vidbush/prompt_set.py). Same reply shape. What changed and why, one line each:
# who reads each field is stated; real_thing.name is the bare caption name the editor's identity check can
# find; subject is the picture only; on-screen figures come from the narration alone; word timing is given so
# the 3 s and reading-time rules can be met; the fill order and the AI limits are complete; fields that do
# not apply are left out.
DIRECTOR_RULES_FABLE1 = [
    "What your plan is used for: every clause becomes a cut on its first word. Researchers search the listed "
    "sources with your queries. An editor model then compares the pictures found with your subject, setting "
    "and real_thing and picks one per clause, or answers that nothing fits. Code draws every layout from your "
    "elements, each element appearing on its anchor words. They read only your fields, never your reasoning.",
    "Your inputs: full_script is the whole narration and the only source of facts you have. clauses are this "
    "scene's cuts: start is seconds from the start of the film, seconds is the clause's length, and timing "
    "gives after each spoken word the seconds left from that word to the end of the clause (written "
    "'word=3.4': 3.4 s remain when that word is said). sources, treatments, presentations and "
    "element_roles define the names you may use. earlier_scenes_showed lists the layouts, hero moments and "
    "named things of earlier scenes, so that you can return to one (callback, timeline_id) and not draw the "
    "same graphic twice; plain pictures are not listed. hero_moments_used_so_far counts the hero labels already "
    "given and timeline_ids_so_far are the timelines a clause can return to.",
    "When the picture you ask for is not found, the clause is filled in this order: a real picture that fits "
    "the situation; your layout, when it is complete; a neighbouring picture held on, up to "
    f"{V.HOLD_FILL_MAX_S:g} s in all; an AI still; a loosely related real picture; a plain picture of the "
    "setting. An AI still is never used for a named real person or a document, never in the first "
    f"{V.AI_OPENING_S:g} s of the film, at most {V.AI_RUN_MAX} in a row and at most {V.AI_HOLD_MAX_S:g} s "
    f"each. So a clause in the first {V.AI_OPENING_S:g} s, a clause over {V.AI_HOLD_MAX_S:g} s and a clause "
    "about a person or a document each need one query broad enough that a real picture surely exists (the "
    "place, the period, the activity).",
    "scene_purpose: one sentence on what the viewer should discover, understand or feel in this scene.",
    "subject: one plain sentence of the picture the viewer should see, taken from what the clause means in "
    "the story, not from its nouns. Example (invented): for 'the town paid the doctor in fish because it had "
    "no money' the subject is 'a doctor being handed a fish as payment', not 'a fish'. Example (invented): "
    "for 'the mill closed and the street went quiet' it is 'an empty street of shuttered shops beside a "
    "closed mill', not 'a mill'. It is the search intent, what the editor compares pictures with and the "
    "brief for an AI still, so it describes the picture only: under a panel, a number or a date it is the "
    "picture beneath, with no word about the map, chart, number or text; for a full screen layout it is the "
    "picture to show if the layout cannot be drawn.",
    "setting: when and where the clause happens, as the story tells it: period (a year, decade or 'present "
    "day'), season ('winter', 'summer', or 'any' when the story does not say), place (as precise as the "
    "script allows) and circumstance (one short phrase of what is going on. Example, invented: 'families "
    "sheltering from a storm at night'. Example, invented: 'harvest crews working in midday heat'). The "
    "editor refuses a picture whose period, season, setting or circumstance disagrees, because a viewer sees "
    "a summer pier under a winter storm as a mistake. Every clause that is not a hold needs period and place, "
    "a full screen layout too: its stand-in picture is chosen by them.",
    "real_thing: set it only when the clause is about one specific real thing and a picture of anything else "
    "would be false; otherwise null, and the editor picks by subject and setting. The editor accepts a "
    "picture for the clause only when the picture's own record (title, description, date, page, visible "
    "text) holds every word of name, so name is the bare proper name a caption would carry, 1 to 4 words, "
    "with no action, season, place or description added. Example (invented): 'Harlan Mill', not 'Harlan Mill "
    "workers leaving in winter'. Example (invented): 'Marie Okafor', not 'Dr Marie Okafor signing the "
    "treaty'. kind is person, place, document, object or event; date and place when the script gives them. "
    "kind person or document also rules out an AI still for the clause, so use them only for a named real "
    "person and for one specific existing document, never for people in general or a typical page of the time.",
    "treatment: picture, hold, or one layout kind. hold keeps the previous clause's picture or layout on "
    "screen across this clause (one shot); use it to merge clauses that are about the same thing, and say why "
    "in reason. The first clause of a scene is never a hold. A shot (a clause plus its holds) must not run "
    f"over {V.HOLD_MAX_S:g} s for a picture or {V.LAYOUT_HOLD_MAX_S:g} s for a layout.",
    "Use a layout where it explains better than a picture: a comparison, a striking number, a person "
    "introduced by name, a spoken list, a jump in time, a journey or distance, a unit conversion, comparable "
    "numbers, a document the narration quotes. Most clauses stay pictures; follow a dense layout with a simple "
    "picture. A layout is shown whole or not at all: code drops it when a picture it needs is not found, when "
    f"a place is not found on the map, or when under {V.LAYOUT_MIN_S:g} s remain from its first anchored word "
    f"to the end of the shot. So check timing before you choose one: the first element's anchor word needs "
    f"{V.LAYOUT_MIN_S:g} s or more left (its timing value plus the seconds of the holds that follow). That "
    "usually means anchoring the first element on the opening words of the clause and adding a hold; a clause "
    "that cannot give that time takes a picture. A full screen layout replaces the picture from its cut, so "
    "its first element is anchored within the first second of its clause.",
    "Text on screen (element text and titles) is at most 6 words (only a marked document passage and a route "
    "line, which code reads and does not show, may be longer) and only what a picture cannot show: a "
    "number with its unit, a name, a date, a short label on a graphic, or (document_focus) a passage marked "
    "on its real page. Never a stretch of the narration typed out, because the viewer is already hearing it. "
    "Every number, name and date on screen is one the narration gives: you have no research, so never add a "
    "figure from memory. A chart or table needs two or more numbers the narration says, and a distance "
    "element needs a spoken distance; without them use a picture, or an equals_card for a spoken ratio.",
    "presentation is required for route_map, chart, table, timeline and document_focus, with a short "
    "presentation_reason. Panel is the default: when a map, chart, table, timeline or period document supports "
    "what is being said while a good real picture is on screen, it rides as a panel over that picture, placed "
    "by the picture, because the picture keeps the viewer in the scene while the graphic orients them. Full "
    "only when the graphic is itself what the clause is about (the narration reads its figures or follows the "
    "route step by step); a hero moment alone is no reason for full. Wherever the narration moves between "
    "named places, measures a distance or size, or compares quantities, plan a route_map, chart, table or "
    "timeline there, never a photograph of a map or chart: code draws them accurately from your elements, "
    "while a found map picture is usually the wrong map. full_then_dock when it is introduced full screen and "
    "stays useful as context while the narration moves on; panel_then_expand when it sits as a panel and "
    "grows to full screen when the narration turns to its detail (stage 2 elements appear then). Do not "
    "choose a position on screen.",
    "document_focus also takes a purpose in layout.purpose: evidence (a specific passage is quoted or "
    "referred to), period (the document is there for atmosphere or to place the story in time) or subject "
    "(the narration is about the document itself). A document proves something only when the viewer can see "
    "the words being quoted, so evidence goes in close and marks the passage; a document used for atmosphere "
    "should not stop the story, so it rides as a panel over footage; a full frame is for when the document is "
    "what the narration is about. A document is never a static full page: whenever it fills the frame, "
    "passages are marked as they are spoken. For evidence and subject give the passages to mark in spoken "
    "order as elements: text is the exact words expected on the page, anchor the narration words it is marked "
    "on. Example (invented): 'the council minutes record that the bridge was condemned in the spring' is "
    "evidence; the element text is 'bridge condemned' and its anchor 'the bridge was condemned'. Example "
    "(invented): 'her letter home said the wells had run dry' is evidence; the element text is 'wells had run "
    "dry' and its anchor 'the wells had run dry'.",
    "medium: moving when the subject is an action or a place best seen in motion, still when it is a "
    "photograph, portrait, document or object, either when both serve.",
    "anchor: the exact words of this clause the picture lands on, copied from the clause.",
    "queries: an object with source classes as keys and 1 to 3 queries each, written for that class (an "
    "archive wants a name and a year; a stock library wants a plain description). Only the classes that can "
    "hold this subject.",
    "layout, for a layout treatment: title where the layout has one, and elements, each {role, text, anchor, "
    "picture_subject, stage}, listed in the order their anchors are spoken (the role lists in element_roles "
    "are not an order). anchor is the exact narration words the element appears on; they must be spoken "
    "inside this clause or the hold clauses that follow it. Every element has text, in the format "
    "element_roles gives for its role, and needs reading time after its anchor: "
    f"{V.READ_S_PER_WORD:g} s per word of text, at least {V.READ_MIN_S:g} s left in the shot. picture_subject "
    "is the real picture the element needs, or empty; where it shows a person, ask for head and shoulders "
    "with the whole face and room around it, because the picture is cropped to its frame and a cut face is "
    "refused. stage is 1, or 2 for detail that appears after a panel_then_expand. A timeline has a "
    "timeline_id; reuse that id in a later clause to return to the same timeline with its earlier events "
    "still on it.",
    "grammar: a list of labels you deliberately use, each explained in grammar_note: sequence (a whole view, "
    "then one closer view of the same subject or photograph on the next clause; one picture serves at most "
    "two shots in a row), callback (showing an earlier picture again because its meaning has changed, never "
    "within a minute of its last showing; set callback_to to that clause id), hero (one of two to four "
    "moments in the whole video that deserve the richest treatment), quiet (the music should drop away here "
    "before a reveal). A picture that would be on screen for a long time or that the story returns to is "
    "worth a sequence or a callback; otherwise show something new on each clause.",
    "The first 60 seconds decide whether a viewer stays, so the clauses with start under 60 are the strongest "
    "stretch of the film. It opens on a strong real picture with motion or on a complete layout landing on "
    "its words. Plan there only layouts that are certain to be drawn (numbers the narration says, real "
    "towns, no layout that depends on finding particular pictures) and subjects that real footage surely "
    f"covers, since no AI still may appear in the first {V.AI_OPENING_S:g} s.",
    "Output: one JSON object as in output, with only the fields that apply. A hold is id, treatment and "
    "reason, nothing else. A plain picture leaves out reason, presentation, presentation_reason and layout. "
    "Leave out grammar, grammar_note and callback_to when you use no label, and real_thing when it is null. "
    "No em dash characters anywhere. Keep every string short and concrete.",
]

OUTPUT_SHAPE_FABLE1 = {
    "scene_purpose": "one sentence",
    "clauses": [{
        "id": "c001", "subject": "one plain sentence", "treatment": "picture|<layout kind>",
        "reason": "why this layout",
        "presentation": "full|panel|full_then_dock|panel_then_expand (route_map, chart, table, timeline, "
                        "document_focus only)",
        "presentation_reason": "short",
        "medium": "moving|still|either",
        "setting": {"period": "1925 | 1950s | present day", "season": "winter|spring|summer|autumn|any",
                    "place": "", "circumstance": "short phrase"},
        "anchor": "exact words from the clause",
        "real_thing": {"name": "", "kind": "person|place|document|object|event", "date": "", "place": ""},
        "queries": {"archive": ["Name 1920"], "stock": ["plain description"]},
        "layout": {"title": "", "timeline_id": "", "purpose": "evidence|period|subject (document_focus)",
                   "elements": [
            {"role": "", "text": "", "anchor": "", "picture_subject": "", "stage": 1}]},
        "grammar": [], "grammar_note": "", "callback_to": "",
    }, {"id": "c002", "treatment": "hold", "reason": "why it stays on the same picture"}],
}


def full_script_text(script) -> str:
    parts = []
    for s in script.scenes:
        parts.append(f"[{s.id} {s.title} ({s.purpose.value})]")
        parts.append(" ".join(b.text for b in s.beats))
    return "\n".join(parts)


# The layouts renderer reads these roles per kind (models.LAYOUT_ROLES) and these text formats.
ELEMENT_ROLES = {k.value: list(r) for k, r in LAYOUT_ROLES.items()  # a kind the planner does not choose is not named
                 if k.value in V.LAYOUT_KINDS and k.value != "document_focus"}
ELEMENT_ROLES["document_focus"] = ["mark (a passage to mark: text is the words on the page)",
                                   "quote (the quoted words, shown alone when the page is not found)"]
ELEMENT_ROLES["formats"] = ["chart bar or point: '<label>: <value><unit>' (invented: 'Region A: 82%')",
                            "table header and row: cells separated by ' | '",
                            "timeline event: '<date>: <label>' (invented: '1925: First crossing')",
                            "route_map route: '<from place> to <to place>', optionally ' by <road|rail|river|sea|air|trail>'",
                            "route_map place: 'Town, State or Country' (invented: 'Riverton, Wyoming'), so the "
                            "map finds the right one; a map with a place it cannot find is not drawn",
                            "name_card: portrait is the picture element, name and role are text",
                            "number_over_footage and date_title: the background is the clause's own picture, "
                            "do not list it"]


ELEMENT_ROLES_FABLE1 = {k: v for k, v in ELEMENT_ROLES.items() if k != "formats"}
ELEMENT_ROLES_FABLE1["formats"] = [
    "chart bar or point: '<label>: <value><unit>' (example, invented: 'Region A: 82%'; example, invented: "
    "'Night shift: 340 workers')",
    "table header and row: cells separated by ' | '",
    "timeline event: '<date>: <label>' (example, invented: '1925: First crossing'; example, invented: "
    "'1962: Dam opens')",
    "number_over_footage number: the figure and what it counts in one element, '<value> <UNIT>' (example, "
    "invented: '4,200 WORKERS'; example, invented: '12 TONNES'); label is a short caption without the figure",
    "route_map place: 'Town, State or Country' (example, invented: 'Riverton, Wyoming'; example, invented: "
    "'Porto, Portugal'), so the map finds the right one: add the state or country even when the narration does "
    "not say it, only the town name is drawn; a map with a place it cannot find is not drawn",
    "route_map route: '<from place> to <to place>', optionally ' by <road|rail|river|sea|air|trail>', each "
    "place written as in its place element; code reads this text to draw the line, so the 6 word limit does "
    "not apply to it",
    "route_map distance: '<value> <UNIT>', only a distance the narration says",
    "name_card: three elements. portrait: picture_subject asks for the portrait and text is the person's "
    "name (code shows the picture, not this text); name: the name as typed on screen; role: a short role line",
    "number_over_footage and date_title: the background is the clause's own picture, do not list it",
]

_EDGE = ".,;:!?\"'()[]"


def clause_timing(c, narration) -> str:
    """'word=seconds left to the end of the clause' per spoken word: what the 3 s and reading-time rules
    are measured in, which start and seconds alone do not give."""
    lo, hi = c.words
    return " ".join(f"{w.text.strip(_EDGE)}={max(0.0, c.end - w.start):.1f}" for w in narration.words[lo:hi + 1])


def director_user(script, scene, clauses, earlier: list[dict[str, Any]], heroes_so_far: int,
                  timelines: list[str], narration=None) -> str:
    rows = [{"id": c.id, "start": round(c.start, 2), "seconds": c.duration, "text": c.text} for c in clauses]
    if prompt_set.active() == "fable1" and narration is not None:
        for row, c in zip(rows, clauses):
            row["timing"] = clause_timing(c, narration)
    body = {
        "video_title": script.title,
        "full_script": full_script_text(script),
        "this_scene": {"id": scene.id, "title": scene.title, "purpose": scene.purpose.value},
        "clauses": rows,
        "sources": V.SOURCE_CLASSES,
        "treatments": V.TREATMENT_NOTES,
        "presentations": V.PRESENTATION_NOTES,
        "element_roles": prompt_set.choose(ELEMENT_ROLES, fable1=ELEMENT_ROLES_FABLE1),
        "earlier_scenes_showed": earlier,
        "hero_moments_used_so_far": heroes_so_far,
        "timeline_ids_so_far": timelines,
        "rules": prompt_set.choose(DIRECTOR_RULES, fable1=DIRECTOR_RULES_FABLE1),
        "output": prompt_set.choose(OUTPUT_SHAPE, fable1=OUTPUT_SHAPE_FABLE1),
    }
    return json.dumps(body, ensure_ascii=False)


def director_retry(user: str, previous: Any, errors: list[str]) -> str:
    return (user + "\n\nYour previous reply is below, followed by the problems found in it. Return the whole "
            "corrected JSON object, every clause again, fixing each problem.\n\nPrevious reply:\n"
            + json.dumps(previous, ensure_ascii=False)[:24000] + "\n\nProblems:\n"
            + "\n".join(f"- {e}" for e in errors))


def director_retry_fable1(user: str, previous: Any, errors: list[str]) -> str:
    """Asks for the changed clauses only (direct.merge_retry keeps the rest): most retries fix one to three
    small problems, and writing every clause again was the largest avoidable cost of the director."""
    return (user + "\n\nYour previous reply is below, followed by the problems code found in it. Return one "
            "JSON object with scene_purpose and only the clauses you change, each written out whole; every "
            "clause you leave out is kept exactly as it was. Change a clause only to fix a listed problem, and "
            "a neighbouring hold when the fix needs it.\n\nPrevious reply:\n"
            + json.dumps(previous, ensure_ascii=False)[:24000] + "\n\nProblems:\n"
            + "\n".join(f"- {e}" for e in errors))
