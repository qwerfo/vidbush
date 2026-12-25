"""Director seat: model visual ideas per beat, one call per scene (or batch of beats), validated.

director_ideas() splits the script into chunks of at most CHUNK_BEATS beats
(scene boundaries first) and sends them one after another, so every call can
see the story so far. Each call carries a compact MotionSpec schema plus the
continuity context: a one paragraph summary of the whole script (written
once by the director seat and cached in work/script_summary.json), the ideas
already chosen for the previous two chunks (intent and type only), the
visual anchors used so far and the narration of the next beat. Only ideas
that validate are kept (pydantic, maps rebuilt from gazetteer places and real
route geometry by verify_map, chart numbers checked against fact cards).
Ideas for beats outside a chunk are ignored, so a canned mock fixture that holds the whole plan still
works chunk by chunk. A chunk (or the summary) that falls back to heuristics
while a real director provider is configured is reported through
seats.note_fallback so QA shows it and the project ends needs_review.
"""
from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pydantic import ValidationError

from .. import prompt_set
from ..mg import builders as b
from ..models import (Brand, ChartPayload, DirectorPlan, MapLabel, MapMarker, MapPayload, MapRoute, MotionKind, MotionSpec,
                      Research, Scene, Script, StyleProfile, VisualIdea)
from ..util import no_em_dash, read_json, stable_hash, write_json
from . import ideas as I

CHUNK_BEATS = 8
SEAT_TIMEOUT_S = 600.0
DISTANCE_TOLERANCE = 0.25  # a claimed distance further than this from the drawn geometry is dropped
PREVIOUS_CHUNKS = 2
SUMMARY_FILE = "script_summary.json"
SUMMARY_MAX_WORDS = 160
# No highlight box or arrow: the seat never sees the picture, so a box or arrow at fixed coordinates points at
# nothing (run 2 boxed a subscribe button as 'Town'). The kinds still render for old shot lists.
OVERLAY_KINDS = {MotionKind.lower_third, MotionKind.callout, MotionKind.text_overlay, MotionKind.map,
                 MotionKind.bar_chart, MotionKind.line_chart}

SUMMARY_SYSTEM = (
    "You summarise documentary scripts for the visual director. Reply with strict JSON only: "
    '{"summary": "..."}. One paragraph of at most 120 words: the story arc from start to end, the main '
    "places, people, objects and periods, and where the story moves between places. No em dashes."
)

# Visual rules sent with every director call, stated as principles with the reason behind each.
DIRECTOR_RULES = [
    "For every beat give exactly 1 footage idea, 1 still idea and at most 1 motion idea.",
    "footage and still ideas: intent (what is on screen, no purpose clauses), must_show, must_avoid, 2 to 4 "
    "search queries, most specific first, era correct, and anchor: the exact narration words the picture "
    "illustrates, because the picture is placed on those words; the two ideas of one beat anchor different "
    "words. A lower third names only what must_show holds. Optional overlay: a MotionSpec of an overlay "
    "kind, only naming or drawing something the narration of that beat supports, with anchor set to the "
    "exact narration words it belongs to: it appears the moment the narrator says them.",
    "On-screen text never repeats the narration, because the captions already show every spoken word. A "
    "callout, text overlay or text card adds what the narrator does not say (a number, date, place or role "
    "label, a unit conversion, the source) or makes the point in different words, in 2 to 6 words. With "
    "nothing to add, give no overlay: the shot stays plain footage.",
    "Animation moves over the picture: reference channels show most maps, charts, callouts and arrows as "
    "overlays on footage or stills, and use full screen cards sparingly (at most one per "
    "full_screen_card_spacing_s seconds, the opening included, each on screen a few seconds as its words are "
    "spoken), because a run of cards reads as a slideshow and loses the viewer. Prefer a map or chart as an "
    "overlay, and a name, number or short phrase as a lower third or callout on the picture; keep motion ideas "
    "for the moments that need the whole frame.",
    "Keep a visual subject on screen across consecutive beats about it rather than cutting to something new "
    "every beat: the viewer follows one thing while the narration develops it. Read previous_ideas and "
    "visual_anchors_so_far and continue the subjects the story is still on.",
    "Vary framing between consecutive shots (wide, medium, close detail) and say it in the intent: two shots "
    "in a row with the same framing read as a jump cut, while a change of framing on the same subject reads "
    "as continuity.",
    "intent and must_show state the counts and relationships the narration gives: who pulls, rides, carries "
    "or holds what, and how many (a team of dogs pulling a sled with a musher riding behind, not a musher "
    "beside a dog). Put the defining relationship into must_show as one item and keep it in frame at every "
    "framing, because a picture without it tells a different story.",
    "The first 60 seconds decide whether a viewer stays: the opening is the strongest stretch of the film. In "
    "it prefer footage with real activity (people working, machines, water, traffic): movement holds attention "
    "while the hook is made. Plan no AI still in the first 15 seconds. opening_safe true only for footage with "
    "real activity, people or movement.",
    "Plan a map wherever the narration describes a journey or a distance between named places (from X to Y, "
    "as far as X then on to Y, N miles from X to Y), with the endpoints as from_place and to_place and the "
    "mode as via, because the viewer follows geography on a map (a route with no line data still shows both "
    "endpoints); a beat that only names one place gets a lower third, not a map. The code writes the map "
    "title from what is drawn.",
    "A map names places, never coordinates: markers by place, routes by from_place, to_place and via. The code "
    "looks up every place, draws a route only along real rail, road or river lines (sea and air as a "
    "dashed arc, line tries rail then road) and checks distances itself, and drops anything it cannot find, "
    "so name real towns, "
    "countries, states or provinces, never descriptions like 'Westernmost point'.",
    "Use a chart only when two or more comparable numbers appear in the beat or its facts, and only with "
    "numbers from the facts with a source_note: a single number is a number card or a callout, not a chart.",
    "next_beat is the narration that follows this chunk: plan the last beat's visuals so the cut into it is "
    "natural (same subject, or a matching place or movement).",
    "No maps, lower thirds or number cards on subscribe or call to action beats.",
    "No em dashes. Concise strings. Use payload keys exactly as in motion_spec_schema.",
]

# Prompt set fable1 (vidbush/prompt_set.py). Same reply shape. What changed and why: the seat is told it
# never sees the chosen picture, so a name or date label is given only where the queries ask for that named
# thing; on-screen text is a number, date, label or source and never the narration in other words; a graphic
# gets 3 s or is not planned; one picture serves at most two shots in a row; queries carry the situation.
DIRECTOR_RULES_FABLE1 = [
    "What your ideas are used for: researchers search stock libraries and archives with your queries, a "
    "judge model compares the pictures found with intent, must_show and must_avoid and picks one per shot, "
    "and code draws maps, charts and cards from your payloads. You never see the pictures, so any text you "
    "put on screen must be true whichever picture is chosen.",
    "For every beat give exactly 1 footage idea, 1 still idea and at most 1 motion idea.",
    "footage and still ideas: intent (what is on screen, no purpose clauses), must_show, must_avoid, 2 to 4 "
    "search queries and anchor. Queries go most specific first and carry the period, season and setting the "
    "narration gives, because a picture fits by its situation, not by a shared noun. Example (invented): a "
    "summer harbour does not illustrate a winter storm. Example (invented): a modern motorway does not "
    "illustrate a road journey of the 1930s. The last query is broad enough that a real picture of that "
    "situation surely exists. anchor is the exact narration words the picture illustrates, because the picture is "
    "placed on those words; the two ideas of one beat anchor different words.",
    "Optional overlay: a MotionSpec of an overlay kind, with anchor set to the exact narration words it "
    "belongs to: it appears the moment the narrator says them.",
    "Text on screen is only one of these: a number with its unit, a date, a short place or role label, a "
    "unit conversion, a source. Never a sentence, and never the narration's point in its own or in other "
    "words, because the viewer is already hearing it. Code deletes a callout or text overlay that copies two "
    "or more narration words in a row, so a figure the narrator speaks is not typed again in those words: "
    "show it as a number_card, or add what is not spoken (the figure in another unit, the date, the source). "
    "With nothing of that kind to add, give no overlay: the shot stays plain footage.",
    "A lower third or label that names a person or place is true only when the chosen picture shows that "
    "person or place. So give one only when must_show holds that same name and the queries ask for that "
    "named thing itself; when must_show is an object, a crowd or a general scene, give none. A date label "
    "follows the same test: only on a picture asked for from that date and place.",
    "A map or chart rides as an overlay over the footage or still (it is drawn as an inset panel): that is "
    "the default, because the picture keeps the viewer in the scene while the graphic orients them. A full "
    "screen card is the exception, for the moment the graphic itself is what the beat is about, at most one "
    "per full_screen_card_spacing_s seconds, the opening included, because a run of cards reads as a "
    "slideshow and loses the viewer. A graphic is shown whole for at least 3 seconds or not at all: plan a "
    "map, chart or card only on a beat of 3 s or more (end minus start) and anchor it in the first half of "
    "the beat.",
    "Stay on a subject while the narration develops it, and ask for a new view of it each time (other "
    "framing, other queries): the viewer follows one thing, but one picture serves at most two shots in a "
    "row and is not shown again within a minute. Read previous_ideas and visual_anchors_so_far and continue "
    "the subjects the story is still on.",
    "Vary framing between consecutive shots (wide, medium, close detail) and say it in the intent: two shots "
    "in a row with the same framing read as a jump cut, while a change of framing on the same subject reads "
    "as continuity. A person is framed head and shoulders or wider, never so close that the frame cuts the "
    "face.",
    "intent and must_show state the counts and relationships the narration gives: who pulls, rides, carries "
    "or holds what, and how many. Example (invented): 'a team of oxen pulling a loaded wagon with the driver "
    "walking beside it', not 'a driver and an ox'. Example (invented): 'two divers carrying a third between "
    "them', not 'three divers'. Put the defining relationship into must_show as one item and keep it in "
    "frame at every framing, because a picture without it tells a different story.",
    "The first 60 seconds are the strongest stretch of the film: prefer footage with real activity (people "
    "working, machines, water, traffic), because movement holds attention while the hook is made, and ask "
    "there for things that surely exist as real footage, since no AI picture is used in the first 15 "
    "seconds. opening_safe true only for footage with real activity, people or movement.",
    "Plan a map wherever the narration describes a journey or a distance between named places (from X to Y, "
    "as far as X then on to Y, N miles from X to Y), with the endpoints as from_place and to_place and the "
    "mode as via, because the viewer follows geography on a map (a route with no line data still shows both "
    "endpoints); a beat that only names one place gets no map. The code writes the map title from what is "
    "drawn.",
    "A map names places: markers by place, routes by from_place, to_place and via, never a coordinate for a "
    "marker or a route. The code looks up every place, draws a route only along real rail, road or river "
    "lines (sea and air as a dashed arc, line tries rail then road), checks distances and drops anything it "
    "cannot find, so name real towns, countries, states or provinces, never a description. Example "
    "(invented): 'the westernmost point' is not a place name. Example (invented): 'a village near the border' "
    "is not one either. center and zoom are the rough middle of the area and how close the map is: code uses "
    "them to choose between towns that share a name and reframes the map when the places do not fit.",
    "Use a chart only when two or more comparable numbers appear in the beat or its facts, and only with "
    "numbers from the facts with a source_note: a single number is a number card or a callout, not a chart.",
    "next_beat is the narration that follows this chunk: plan the last beat's visuals so the cut into it is "
    "natural (same subject, or a matching place or movement).",
    "No maps, lower thirds or number cards on subscribe or call to action beats.",
    "No em dashes. Concise strings. Use payload keys exactly as in motion_spec_schema.",
]


@dataclass
class DirectorContext:
    """What one director call knows beyond its own beats: the story, recent choices and what comes next."""

    summary: str = ""
    previous: list[dict[str, str]] = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)
    next_beat: Optional[dict[str, str]] = None

SYSTEM = (
    "You are the director of a long-form faceless YouTube documentary. For every narration beat propose "
    "concrete visual ideas a researcher can find or build. Reply with strict JSON only, no prose, no markdown. "
    "Keep every string short and concrete."
)

# Compact MotionSpec schema shown to the model: exact payload keys per kind, duration optional.
MOTION_SCHEMA: dict[str, Any] = {
    "spec": {"kind": "<kind>", "payload": {}, "source_note": "required for charts (maps get the data source)",
             "duration": "optional seconds, omit to fit the shot",
             "anchor": "overlays: the exact narration words this overlay belongs to"},
    "kinds": {
        "map": {"center": [9.1, -79.7], "zoom": 6,
                "markers": [{"place": "Colon", "label": "Colon"}],
                "routes": [{"from_place": "Colon", "to_place": "Panama City", "via": "rail",
                            "label": "Panama Railroad"}],
                "shaded_regions": ["Panama"],
                "_note": "place names only, the code adds coordinates; via: road, rail, river, sea, trail, air or "
                         "line; a distance label is checked against the drawn line; shaded_regions: countries, "
                         "states or provinces; zoom 1 world, +1 doubles scale"},
        "bar_chart": {"title": "Distance by sea", "labels": ["Before", "After"],
                      "series": [{"name": "miles", "values": [13000, 5200]}], "units": "miles",
                      "_note": "only numbers that appear in the facts"},
        "line_chart": {"title": "...", "labels": ["1900", "1910", "1920"], "series": [{"values": [1, 2, 3]}]},
        "number_card": {"number": "5,600", "label": "workers died", "sublabel": "1904 to 1914",
                        "_note": "label required: a bare number says nothing"},
        "title_card": {"title": "Chapter title", "subtitle": ""},
        "lower_third": {"title": "Name or place", "subtitle": "a person's role, or empty"},
        "callout": {"title": "2 to 6 words the narration does not say: a fact, number, date, place, unit or "
                             "source, or the point in other words; never the narration's own words",
                    "subtitle": ""},
        "text_overlay": {"title": "1914", "subtitle": "", "position": "upper_left",
                         "_note": "like callout: adds to the narration, never copies it"},
    },
    "motion_kinds": ["map", "bar_chart", "line_chart", "number_card", "title_card", "text_overlay", "callout"],
    "overlay_kinds": ["map", "bar_chart", "line_chart", "lower_third", "callout", "text_overlay"],
    "_overlay_note": "a map or chart overlay is drawn as an inset panel over the footage or still",
}

# fable1: placeholders in place of one filled subject (every value was the same canal). The map keeps center
# and zoom, as placeholders with their purpose stated: verify_map picks between towns of one name by that
# view (in_own_view), so a map without it draws the best known homonym wherever it lies.
MOTION_SCHEMA_FABLE1: dict[str, Any] = {
    "spec": MOTION_SCHEMA["spec"],
    "kinds": {
        "map": {"center": ["<latitude of the middle of the area, a number>", "<longitude, a number>"],
                "zoom": "<a number: 1 the world, 4 a country, 6 a region; +1 doubles the scale>",
                "markers": [{"place": "<real town or city>", "label": "<its name or a short label>"}],
                "routes": [{"from_place": "<town>", "to_place": "<town>",
                            "via": "road|rail|river|sea|trail|air|line", "label": "<route name, or empty>"}],
                "shaded_regions": ["<country, state or province>"],
                "_note": "markers and routes by place name only, the code adds their coordinates; center and "
                         "zoom tell towns of the same name apart; a distance label is checked against the "
                         "drawn line"},
        "bar_chart": {"title": "<what is compared>", "labels": ["<item>", "<item>"],
                      "series": [{"name": "<unit>", "values": [0, 0]}], "units": "<unit>",
                      "_note": "values are numbers, only ones that appear in the facts"},
        "line_chart": {"title": "<what changes>", "labels": ["<year>", "<year>", "<year>"],
                       "series": [{"values": [0, 0, 0]}]},
        "number_card": {"number": "<the figure in digits>", "label": "<what it counts>",
                        "sublabel": "<period or source, or empty>",
                        "_note": "label required: a bare number says nothing"},
        "title_card": {"title": "<chapter title>", "subtitle": ""},
        "lower_third": {"title": "<the name of the person or place the picture is asked to show>",
                        "subtitle": "<a person's role, or empty>"},
        "callout": {"title": "<2 to 6 words: a number with its unit, a date, a place or role label, a unit "
                             "conversion or a source; never a sentence>",
                    "subtitle": ""},
        "text_overlay": {"title": "<a year or a date>", "subtitle": "", "position": "upper_left",
                         "_note": "like callout"},
    },
    "motion_kinds": MOTION_SCHEMA["motion_kinds"],
    "overlay_kinds": MOTION_SCHEMA["overlay_kinds"],
    "_overlay_note": MOTION_SCHEMA["_overlay_note"],
}

OUTPUT_EXAMPLE_FABLE1 = {"ideas": [{
    "beat_id": "b001", "family": "footage|still|motion", "intent": "...", "must_show": ["<what must be in frame>"],
    "must_avoid": [], "queries": [], "anchor": "<exact narration words>",
    "overlay": "null, or a spec of an overlay kind as in motion_spec_schema.spec",
    "motion": "null for footage and still; for motion a spec of a motion kind",
    "priority": 1.0, "opening_safe": True}]}


# ---------------------------------------------------------------- chunks

def chunk_beats(script: Script, size: int = CHUNK_BEATS) -> list[list[tuple[Scene, Any]]]:
    """(scene, beat) chunks: one per scene, long scenes split into batches of about size beats."""
    out: list[list[tuple[Scene, Any]]] = []
    for sc in script.scenes:
        beats = list(sc.beats)
        n = max(1, -(-len(beats) // size))
        step = -(-len(beats) // n) if beats else 0
        for k in range(0, len(beats), max(1, step)):
            out.append([(sc, bt) for bt in beats[k:k + step]])
    return [c for c in out if c]


# ---------------------------------------------------------------- calls

def director_ideas(script: Script, spans: dict[str, tuple[float, float]], research: Optional[Research],
                   profile: StyleProfile, brand: Brand, seats: Any, log: Any,
                   work_dir: Optional[Path] = None) -> list[VisualIdea]:
    """Model ideas for every chunk, in order, each call carrying the continuity context.

    Chunks run one after another because each call needs the ideas chosen before it. A failed chunk keeps
    heuristic ideas for its beats. When every chunk fails with a ProviderError (real providers configured
    and all down) the error is raised so the stage fails and resume can retry.
    """
    from ..jobs.remake import IDEAS
    if work_dir is not None and (Path(work_dir) / IDEAS).exists():  # a film made again keeps the subjects it was given
        kept = read_json(Path(work_dir) / IDEAS)
        if kept.get("script_hash") in (None, stable_hash(script)):
            return DirectorPlan.model_validate({"ideas": kept["ideas"]}).ideas
        log.warn("stored ideas belong to another version of the script, asking the seat")
    if seats is None:
        return []
    chunks = chunk_beats(script)
    if not chunks:
        return []
    summary = script_summary(script, seats, log, work_dir)
    history: list[list[VisualIdea]] = []
    errors: list[Exception] = []
    out: list[VisualIdea] = []
    for k, chunk in enumerate(chunks):
        context = DirectorContext(summary=summary, previous=previous_ideas(history[-PREVIOUS_CHUNKS:]),
                                  anchors=anchors_so_far(out, research), next_beat=next_beat(chunks, k))
        try:
            ideas = _chunk_ideas(chunk, script, spans, research, profile, brand, seats, log, context)
            if not ideas:  # an answer with nothing usable is asked once more before its beats go heuristic
                log.warn("director answer had no usable ideas, asking once more", beats=len(chunk))
                ideas = _chunk_ideas(chunk, script, spans, research, profile, brand, seats, log, context)
        except Exception as e:  # noqa: BLE001 - one failed chunk keeps heuristic ideas for its beats
            log.warn("director seat failed for a chunk, using heuristics", beats=len(chunk), error=str(e)[:300])
            errors.append(e)
            ideas = []
            _note_chunk(seats, chunk, f"director call failed: {type(e).__name__}: {str(e)[:160]}")
        else:
            if not ideas:
                _note_chunk(seats, chunk, "director answer had no usable ideas")
        history.append(ideas)
        out += ideas
    if errors and len(errors) == len(chunks) and all(_is_provider_error(e) for e in errors):
        raise errors[0]
    log.info("director ideas validated", chunks=len(chunks), failed=len(errors), kept=len(out))
    return out


def _note_chunk(seats: Any, chunk: list[tuple[Scene, Any]], reason: str) -> None:
    """Report a heuristic fallback for every scene of a chunk (only counted when the seat is real)."""
    for scene_id in dict.fromkeys(sc.id for sc, _bt in chunk):
        note_fallback(seats, "director", "shotlist", scene_id, reason)


def note_fallback(seats: Any, role: str, stage: str, scene_id: str, reason: str) -> None:
    """seats.note_fallback when the seat object has it (test doubles may not)."""
    fn = getattr(seats, "note_fallback", None)
    if callable(fn):
        fn(role, stage, scene_id, reason)


def next_beat(chunks: list[list[tuple[Scene, Any]]], k: int) -> Optional[dict[str, str]]:
    """The first beat after chunk k (id, scene and narration), or None at the end of the script."""
    if k + 1 >= len(chunks) or not chunks[k + 1]:
        return None
    sc, bt = chunks[k + 1][0]
    return {"id": bt.id, "scene_title": sc.title, "text": bt.text}


def previous_ideas(chunks: list[list[VisualIdea]]) -> list[dict[str, str]]:
    """Intent and type of ideas already chosen, oldest first: type is the family, or the motion kind."""
    out = []
    for ideas in chunks:
        for idea in ideas:
            kind = idea.motion.kind.value if idea.family == "motion" and idea.motion else idea.family
            item = {"beat_id": idea.beat_id, "type": kind, "intent": idea.intent[:140]}
            if idea.overlay is not None:
                item["overlay"] = idea.overlay.kind.value
            out.append(item)
    return out


def _idea_text(idea: VisualIdea) -> str:
    parts = [idea.intent, *idea.must_show, *idea.queries]
    for spec in (idea.motion, idea.overlay):
        if spec is not None:
            parts.append(json.dumps(spec.payload, ensure_ascii=False))
    return " ".join(parts).lower()


def anchors_so_far(ideas: list[VisualIdea], research: Optional[Research], limit: int = 16) -> list[str]:
    """Visual anchors already on screen, in first-use order: research anchors the ideas mention, else the
    must_show subjects of the ideas (most recent last)."""
    if research and research.anchors:
        blob = " ".join(_idea_text(i) for i in ideas)
        named = [a.name for a in research.anchors if a.name and re.search(rf"\b{re.escape(a.name.lower())}\b", blob)]
        return named[:limit]
    seen: dict[str, None] = {}
    for idea in ideas:
        for m in idea.must_show:
            key = m.strip()
            if key:
                seen.pop(key, None)
                seen[key] = None
    return list(seen)[-limit:]


# ---------------------------------------------------------------- script summary

def script_summary(script: Script, seats: Any, log: Any, work_dir: Optional[Path] = None) -> str:
    """One paragraph summary of the whole script, written once by the director seat and cached in
    work/script_summary.json (keyed by a hash of the script). Falls back to the scene openings."""
    key = stable_hash(script)
    cache = Path(work_dir) / SUMMARY_FILE if work_dir else None
    if cache is not None and cache.exists():
        try:
            data = read_json(cache)
            if data.get("script_hash") == key and data.get("summary"):
                return str(data["summary"])
        except (OSError, ValueError, AttributeError):
            pass
    text, source = _ask_summary(script, seats, log), "director"
    if not text:
        text, source = heuristic_summary(script), "heuristic"
        note_fallback(seats, "director", "shotlist", "all", "script summary fell back to scene openings")
    if cache is not None and cache.parent.exists():
        write_json(cache, {"script_hash": key, "source": source, "summary": text})
    return text


def _ask_summary(script: Script, seats: Any, log: Any) -> str:
    body = {"title": script.title, "format": script.format.value,
            "scenes": [{"title": sc.title, "purpose": sc.purpose.value, "text": " ".join(b.text for b in sc.beats)}
                       for sc in script.scenes]}
    try:
        raw = seats.llm_json("director", "script_summary", SUMMARY_SYSTEM, json.dumps(body, ensure_ascii=False),
                             "shotlist")
    except Exception as e:  # noqa: BLE001 - the summary is context, never a reason to fail the stage
        log.warn("script summary failed, using scene openings", error=str(e)[:300])
        return ""
    text = raw.get("summary") if isinstance(raw, dict) else raw if isinstance(raw, str) else ""
    return _clip_words(no_em_dash(str(text or "")).strip(), SUMMARY_MAX_WORDS)


def heuristic_summary(script: Script) -> str:
    """Title plus the first sentence of every scene, clipped to SUMMARY_MAX_WORDS."""
    from ..script.parser import split_sentences
    parts = [script.title.strip().rstrip(".") + "." if script.title else ""]
    for sc in script.scenes:
        if sc.beats:
            first = split_sentences(sc.beats[0].text)
            parts.append(first[0] if first else sc.beats[0].text)
    return _clip_words(no_em_dash(" ".join(p for p in parts if p)), SUMMARY_MAX_WORDS)


def _clip_words(text: str, n: int) -> str:
    words = text.split()
    return text if len(words) <= n else " ".join(words[:n]).rstrip(",;") + "."


def _is_provider_error(e: Exception) -> bool:
    try:
        from ..providers.base import ProviderError
    except ImportError:
        return False
    return isinstance(e, ProviderError)


def _chunk_ideas(chunk: list[tuple[Scene, Any]], script: Script, spans: dict[str, tuple[float, float]],
                 research: Optional[Research], profile: StyleProfile, brand: Brand, seats: Any,
                 log: Any, context: Optional[DirectorContext] = None) -> list[VisualIdea]:
    user = director_prompt(script, spans, research, profile, brand, chunk, context)
    kwargs: dict[str, Any] = {}
    if "timeout" in _params(seats.llm_json):
        kwargs["timeout"] = SEAT_TIMEOUT_S
    raw = seats.llm_json("director", "director", SYSTEM, user, "shotlist", **kwargs)
    items = raw.get("ideas") if isinstance(raw, dict) else raw if isinstance(raw, list) else None
    if not isinstance(items, list):
        return []
    beat_ids = {bt.id for _sc, bt in chunk}
    lengths = {bid: max(0.5, spans.get(bid, (0.0, 6.0))[1] - spans.get(bid, (0.0, 6.0))[0]) for bid in beat_ids}
    mine = [it for it in items if isinstance(it, dict) and it.get("beat_id") in beat_ids]
    texts = {bt.id: bt.text for _sc, bt in chunk}
    return [idea for idea in (validate_idea(it, beat_ids, research, lengths, texts) for it in mine) if idea]


def _params(fn: Any) -> set[str]:
    try:
        return set(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        return set()


def director_prompt(script: Script, spans: dict[str, tuple[float, float]], research: Optional[Research],
                    profile: StyleProfile, brand: Brand, chunk: Optional[list[tuple[Scene, Any]]] = None,
                    context: Optional[DirectorContext] = None) -> str:
    """User message for one director call: the chunk's beats, the continuity context (summary, previous
    ideas, anchors so far, next beat), facts they cite, research anchors, schema and rules."""
    pairs = chunk if chunk is not None else [(sc, bt) for sc in script.scenes for bt in sc.beats]
    ctx = context or DirectorContext()
    beats = [{"id": bt.id, "scene": sc.id, "scene_title": sc.title, "purpose": sc.purpose.value, "text": bt.text,
              "start": round(spans.get(bt.id, (0, 0))[0], 2), "end": round(spans.get(bt.id, (0, 0))[1], 2),
              "facts": bt.facts_used} for sc, bt in pairs]
    cited = {f for _sc, bt in pairs for f in bt.facts_used}
    facts = [{"id": f.id, "claim": f.claim[:240], "numbers": f.numbers, "source": f.source_title, "date": f.date}
             for f in (research.facts if research else []) if f.id in cited or not cited]
    anchors = [a.model_dump(exclude_defaults=True) for a in (research.anchors if research else [])]
    brief = {
        "title": script.title, "format": script.format.value, "channel_notes": brand.niche_notes,
        "script_summary": ctx.summary, "previous_ideas": ctx.previous, "visual_anchors_so_far": ctx.anchors,
        "beats": beats, "next_beat": ctx.next_beat, "facts": facts[:40], "anchors": anchors[:12],
        "full_screen_card_spacing_s": profile.pacing.card_spacing_s,
        "motion_spec_schema": prompt_set.choose(MOTION_SCHEMA, fable1=MOTION_SCHEMA_FABLE1),
        "rules": prompt_set.choose(DIRECTOR_RULES, fable1=DIRECTOR_RULES_FABLE1),
        "output": {"ideas": [{"beat_id": "b001", "family": "footage|still|motion", "intent": "...",
                              "must_show": ["Colon"], "must_avoid": [], "queries": [], "anchor": "reached Colon",
                              "overlay": {"kind": "lower_third", "payload": {"title": "Colon", "subtitle": ""},
                                          "anchor": "reached Colon"},
                              "motion": None, "priority": 1.0, "opening_safe": True}]},
    }
    if prompt_set.active() == "fable1":
        brief["output"] = OUTPUT_EXAMPLE_FABLE1
    return json.dumps(brief, ensure_ascii=False)


# ---------------------------------------------------------------- validation

def _with_duration(spec: Any, seconds: float) -> Any:
    """A model spec without duration gets the beat length (retimed to the shot later)."""
    if isinstance(spec, dict) and spec.get("duration") in (None, "", 0):
        return {**spec, "duration": round(seconds, 2)}
    return spec


def _overlay(raw: Any, research: Optional[Research] = None, *context: str) -> Optional[MotionSpec]:
    """A valid overlay spec; a map or chart overlay gets the motion checks and a transparent background
    (it renders as an inset over the picture)."""
    try:
        spec = MotionSpec.model_validate(raw)
    except (ValidationError, TypeError, ValueError):
        return None
    if spec.kind not in OVERLAY_KINDS:
        return None
    if spec.kind == MotionKind.map:
        spec = verify_map(spec, *context)
        if spec is None or not (spec.payload["markers"] or spec.payload["routes"]):  # an inset map shows where
            return None
    elif not _payload_ok(spec):
        return None
    if spec.kind in (MotionKind.bar_chart, MotionKind.line_chart):
        spec = check_chart(spec, research)
    return spec.model_copy(update={"background": "transparent", "start_at": 0.0}) if spec is not None else None


QUOTE_KINDS = {MotionKind.callout, MotionKind.text_overlay}


def validate_idea(item: Any, beat_ids: set[str], research: Optional[Research],
                  lengths: Optional[dict[str, float]] = None,
                  texts: Optional[dict[str, str]] = None) -> Optional[VisualIdea]:
    """Pydantic validation plus content checks; None when the idea is unusable.

    A bad overlay only clears the overlay; a missing spec duration takes the beat length. texts (beat id to
    narration) give a map the travel mode the narration names. Text that repeats the beat's narration is
    dropped, never replaced: an overlay is cleared and a quote or callout card is rejected.
    """
    if not isinstance(item, dict):
        return None
    seconds = (lengths or {}).get(str(item.get("beat_id")), 6.0)
    raw_overlay = _with_duration(item.get("overlay"), seconds)
    # a null or non-text anchor means 'none', never a reason to lose the whole idea
    anchor = item.get("anchor") if isinstance(item.get("anchor"), str) else ""
    body = {**item, "overlay": None, "motion": _with_duration(item.get("motion"), seconds), "anchor": anchor}
    try:
        idea = VisualIdea.model_validate(body)
    except (ValidationError, TypeError, ValueError):
        return None
    if idea.beat_id not in beat_ids:
        return None
    narration = (texts or {}).get(idea.beat_id, "")
    idea.overlay = _overlay(raw_overlay, research, idea.intent, narration) if raw_overlay else None
    if I.spec_repeats_narration(idea.overlay, narration) or I.spec_clause_text(idea.overlay):
        idea.overlay = None
    idea = _clean_text(idea)
    if idea.family != "motion":
        idea.motion = None
        return idea
    if idea.motion is None:
        return None
    if idea.motion.kind == MotionKind.map:
        idea.motion = verify_map(idea.motion, idea.intent, narration)
        if idea.motion is None:  # nothing true left on the map: the slot falls back to footage
            return None
    elif not _payload_ok(idea.motion) or I.bare_number(idea.motion):
        return None
    if idea.motion.kind in QUOTE_KINDS and I.spec_repeats_narration(idea.motion, narration):
        return None
    idea.overlay = None
    if idea.motion.kind in (MotionKind.bar_chart, MotionKind.line_chart):
        chart = check_chart(idea.motion, research)
        if chart is None:
            return None
        idea.motion = chart
    return idea


def _payload_ok(spec: MotionSpec) -> bool:
    try:
        spec.typed_payload()
    except (ValidationError, TypeError, ValueError, KeyError):
        return False
    return True


def _clean_text(idea: VisualIdea) -> VisualIdea:
    """Strip em dashes from every string the idea carries."""
    data = idea.model_dump(mode="json")
    return VisualIdea.model_validate(_strip(data))


def _strip(v: Any) -> Any:
    if isinstance(v, str):
        return no_em_dash(v)
    if isinstance(v, list):
        return [_strip(x) for x in v]
    if isinstance(v, dict):
        return {k: _strip(x) for k, x in v.items()}
    return v


KM_PER_MILE = 1.609344
_DISTANCE_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*-?\s*(miles?|mi|kilomet(?:er|re)s?|km)\b", re.I)


def distance_claim(text: str) -> Optional[tuple[float, str]]:
    """(miles, unit word) of the first distance a text claims ('58 miles', 'fifty-eight miles', '240 km')."""
    m = _DISTANCE_RE.search(I.spelled_to_digits(text or ""))
    if m is None:
        return None
    km = m.group(2).lower().startswith("k")
    value = float(m.group(1).replace(",", ""))
    return (value / KM_PER_MILE if km else value), ("km" if km else "miles")


def checked_distance(text: str, measured: Optional[float]) -> str:
    """text when it claims no distance or the drawn geometry (measured miles) confirms the claim within
    DISTANCE_TOLERANCE, else ''. A confirmed claim keeps its researched number: simplified geometry only
    confirms it, so the title and labels never show two different numbers."""
    claim = distance_claim(text)
    if claim is None:
        return text
    return text if measured and abs(claim[0] - measured) <= DISTANCE_TOLERANCE * measured else ""


def _dicts(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _model(cls: Any, **fields: Any) -> Any:
    try:
        return cls(**fields)
    except (ValidationError, TypeError, ValueError):
        return None


def _director_view(p: dict) -> Optional[tuple[list[float], float, Optional[float]]]:
    """(center, zoom, zoom_end) the director asked for, or None when it is missing or out of range."""
    try:
        center = [float(p["center"][0]), float(p["center"][1])]
        zoom = float(p.get("zoom", 3.0))
        zoom_end = float(p["zoom_end"]) if p.get("zoom_end") is not None else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not (-90 <= center[0] <= 90 and -180 <= center[1] <= 180 and 0.5 <= zoom <= 12):
        return None
    return center, zoom, zoom_end


def verify_map(spec: MotionSpec, *context: str) -> Optional[MotionSpec]:
    """The one check every director map passes (full screen card and overlay inset alike). None when nothing
    true is left, so the slot falls back to footage.

    Markers and labels are places the gazetteer resolves: the director names them and the code looks up the
    coordinates. A marker outside the director's own view is sign-checked (a homonym inside the view, or a
    view written with a flipped sign) and otherwise dropped. A route is real geometry between two resolved
    endpoints that pass the same view check (routes.route_points; via inferred from the label, title and
    context texts, the intent and beat narration, when the director gives none); a route with an endpoint out
    of view is dropped with its endpoint markers, one with no geometry is dropped and its endpoint markers
    stay. A mode nobody names ('line') tries rail, then road, and is never a straight line over the land; only
    sea and air are a dashed arc. Arrows carry raw coordinates and are dropped. The title is rebuilt from
    what is drawn (builders.drawn_title), never the director's words, so it cannot name a place that did not
    resolve. Distances in labels must match the drawn geometry. Shaded regions must exist in the bundled admin
    0 or admin 1 layers; a name a state shares with a country is the one whose box holds a marker or the view center.
    source_note is the fixed data source, never model text.
    """
    from ..mg import geo
    from ..mg import routes as R
    p = spec.payload
    title = str(p.get("title") or "")
    view = _director_view(p)
    refit = view is None

    def resolve(name: Any, near: Any = ()) -> Optional[geo.GeoHit]:
        text = str(name or "").strip()
        # small: the director names each map place explicitly, so GNIS towns may answer
        return geo.lookup(text.title() if text.isupper() else text, near=near, small=True) if text else None

    # A name resolves to the homonym nearest the map's own places (the other names it gives, else its view),
    # so a small town drawn beside Talkeetna is the Alaska one, not one in another state.
    named = [m.get("place") or m.get("label") for m in _dicts(p.get("markers"))]
    named += [r.get(k) for r in _dicts(p.get("routes")) for k in ("from_place", "to_place")]
    # a town that shares its name: the state or country its marker gives picks the one place inside it
    # (hit: the place itself, when code has settled it)
    known = {str(m.get("place")): h for m in _dicts(p.get("markers"))
             if (h := m["hit"] if isinstance(m.get("hit"), geo.GeoHit) else
                 geo.homonym(str(m.get("place")), str(m["in"])) if m.get("in") else None) is not None}
    first = [h for h in (known.get(str(n)) or resolve(n) for n in named) if h is not None]
    # the map's other places are the context a homonym is judged by; the view centre only when none resolves
    near = [(h.lat, h.lon) for h in first] or ([tuple(view[0])] if view else [])
    _resolve = resolve

    def resolve(name: Any) -> Optional[geo.GeoHit]:  # noqa: F811 - the near-aware resolver every check uses
        if str(name) in known:
            return known[str(name)]
        # The plain hit (the well known place) wins unless it is off the director's own view: near only places a
        # name the plain lookup cannot, or one whose plain hit is off the map. The centre of far apart places is
        # no place at all (Santa Monica and Jacksonville averaged to Texas and picked the Texas homonyms). A place
        # beyond NEAR_RADIUS_DEG of a wide view still resolves by its unique name; in_own_view then keeps it only
        # when it is in view.
        plain = _resolve(name)
        if plain is not None and (view is None or b.in_view(view[0], view[1], (plain.lat, plain.lon), safe=False)):
            return plain
        if view is not None and sum(b.in_view(view[0], view[1], (h.lat, h.lon), safe=False)
                                    for h in geo.candidates(str(name or "").strip())) > 1:
            return None  # two homonyms on this map (Santa Monica, Texas and California): no dot beats a wrong one
        return _resolve(name, near) or plain

    def in_own_view(name: str, hit: Optional[geo.GeoHit]) -> Optional[geo.GeoHit]:
        nonlocal refit
        if hit is None or view is None or b.in_view(view[0], view[1], (hit.lat, hit.lon), safe=False):
            return hit
        homonym = [h for h in geo.candidates(name) if b.in_view(view[0], view[1], (h.lat, h.lon), safe=False)]
        if homonym:
            return homonym[0]
        lat, lon = view[0]
        if any(b.in_view(c, view[1], (hit.lat, hit.lon), safe=False) for c in ([-lat, lon], [lat, -lon], [-lat, -lon])):
            refit = True  # the director wrote the view with a flipped sign; the place itself is right
            return hit
        return None

    markers: list[MapMarker] = []
    names: list[str] = []
    for m in _dicts(p.get("markers")):
        name = str(m.get("place") or m.get("label") or "")
        hit = in_own_view(name, resolve(name))
        marker = _model(MapMarker, lat=hit.lat, lon=hit.lon, label=str(m.get("label") or hit.name),
                        appear_at=m.get("appear_at", 0.0)) if hit else None
        if marker is not None:
            markers.append(marker)
            names.append(hit.name)
    routes: list[MapRoute] = []
    lengths: list[float] = []
    for r in _dicts(p.get("routes")):
        a, z = (in_own_view(str(r.get(k) or ""), resolve(r.get(k))) for k in ("from_place", "to_place"))
        if a is None or z is None or geo.distance_deg((a.lat, a.lon), (z.lat, z.lon)) < 0.01:
            continue
        label = str(r.get("label") or "")
        via = r.get("via") if r.get("via") in R.VIAS else R.infer_via(label, title, *context)
        route = _model(MapRoute, reveal_start=r.get("reveal_start", 0.5), reveal_end=r.get("reveal_end", 3.0),
                       from_place=a.name, to_place=z.name)
        if route is None:
            continue
        for hit, at in ((a, route.reveal_start), (z, route.reveal_end)):  # endpoints show even without a line
            if not any(geo.distance_deg((hit.lat, hit.lon), (m.lat, m.lon)) < 0.05 for m in markers):
                markers.append(MapMarker(lat=hit.lat, lon=hit.lon, label=hit.name, appear_at=at))
                names.append(hit.name)
        # a mode nobody names is never a straight line over the land: real rail, then road, else no line
        pts, route.via = next(((q, v) for v in R.modes(via)
                               if (q := R.route_points((a.lat, a.lon), (z.lat, z.lon), v))), (None, via))
        if pts is None:
            continue
        lengths.append(R.path_miles(pts))
        route.points, route.label = R.thin(pts), checked_distance(label, lengths[-1])
        route.dashed = route.via in R.ARC_VIAS
        routes.append(route)
    labels = []
    for lb in _dicts(p.get("labels")):
        text = str(lb.get("text") or "")
        hit = in_own_view(text, resolve(text))
        label = _model(MapLabel, lat=hit.lat, lon=hit.lon, text=text, size=lb.get("size", "medium")) if hit else None
        if label is not None:
            labels.append(label)
    regions = p.get("shaded_regions") if isinstance(p.get("shaded_regions"), list) else []
    near = [(m.lat, m.lon) for m in markers] + ([(view[0][0], view[0][1])] if view else [])
    shaded = list(dict.fromkeys(n for n in (geo.region_name(str(x), near) for x in regions) if n))
    if not (markers or routes or shaded):
        return None
    # A distance in a marker label is checked against the one route, else the two markers' separation.
    pair = R.miles((markers[0].lat, markers[0].lon), (markers[1].lat, markers[1].lon)) if len(markers) == 2 else None
    measured = lengths[0] if len(routes) == 1 else None if routes else pair
    for m, name in zip(markers, names):
        m.label = checked_distance(m.label, measured) or name
    content = [(m.lat, m.lon) for m in markers] + [(q[0], q[1]) for r in routes for q in r.points]
    boxes = [box for box in (geo.region_bbox(name) for name in shaded) if box]
    # a shaded region alone is framed whole; next to markers or a route its middle must be on screen
    content += [pt for x in boxes for pt in ([(x[0], x[1]), (x[2], x[3])] if not content
                                              else [((x[0] + x[2]) / 2, (x[1] + x[3]) / 2)])]
    center, zoom, zoom_end = view if view else ([0.0, 0.0], 3.0, None)
    deep = max(zoom, zoom_end) if zoom_end is not None else zoom
    if content and (refit or not all(b.in_view(center, deep, q) for q in content)):
        delta = zoom_end - zoom if zoom_end is not None else None
        center, zoom = b.map_view(content)
        zoom_end = round(zoom + delta, 2) if delta is not None else None
    mp = MapPayload(center=center, zoom=zoom, zoom_end=zoom_end, markers=markers, routes=routes, labels=labels,
                    shaded_regions=shaded)
    mp.title = b.drawn_title({**mp.model_dump(), "markers": [{"label": n} for n in names]})  # resolved names
    return spec.model_copy(update={"payload": mp.model_dump(), "source_note": b.MAP_SOURCE})


def check_chart(spec: MotionSpec, research: Optional[Research]) -> Optional[MotionSpec]:
    """With research, every charted value must appear in a fact card; fills a missing source_note."""
    chart = ChartPayload(**spec.payload)
    facts = research.facts if research else []
    values = [v for s in chart.series for v in s.values]
    if not values:
        return None
    if not facts:
        return spec if spec.source_note else spec.model_copy(update={"source_note": "Illustrative"})
    cited = [I.number_is_cited(v, facts) for v in values]
    if not all(cited):
        return None
    if spec.source_note:
        return spec
    return spec.model_copy(update={"source_note": b.source_note_for(cited[0].source_title)})
