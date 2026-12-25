"""Graphics proposed from meaning by the director seat, and the checks each one passes before it may be shown.

propose() sends the script in a few parallel chunks and keeps the raw answers in work/graphic_proposals.json, so a
film is planned again without paying. A dead or mock seat, or an unusable answer, leaves the graphics code reads in
the words (graphics.py) and a log line, never a failed stage.

checked() turns raw answers into the Graphic objects plan_graphics chooses from. The model decides what a passage
means and which form shows it; code decides whether every word of it is true:
- an element is anchored on exact spoken words, in spoken order, close to the others;
- a figure is spoken in the graphic's own sentences (or stands in a fact its beat cites) and is written with the
  qualifier, sign and unit it is spoken with;
- a name, a place and a month is in the script; a label is short, no sentence and no stretch of narration;
- only one measure is compared in one chart, and places go through the checked geography.
What fails is dropped with its reason, the element alone when the rest still says something.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from functools import cached_property
from pathlib import Path
from typing import Any, Optional, Sequence

from pydantic import BaseModel, Field

from ..models import LayoutElement, LayoutKind, LayoutSpec, MotionKind, MotionSpec, Research, Script, VisualIdea
from ..util import no_em_dash, read_json, stable_hash, write_json
from . import graphics as G
from . import ideas as I

FILE = "graphic_proposals.json"
TASK = "graphic_proposals"
CHUNK_BEATS = 12
WORKERS = 4
TIMEOUT_S = 300.0
TILE_WORDS = 5  # what a tile shows large
ANCHOR_WORDS = 8  # a figure spoken later than this after the anchor comes on with its own words
LABEL_WORDS = 8  # a label holds at most this many words
COPIED_WORDS = 4  # and at most this many narration words in a row, figures and names apart
WORTH = {5: 5.0, 4: 3.6, 3: 2.3, 2: 0.9}  # on the scale of the graphics code reads itself (graphics.py)

# What the model may ask for: the layout that draws it and the roles of its elements.
KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "bar_chart": ("chart", ("bar",)), "line_chart": ("chart", ("point",)), "timeline": ("timeline", ("event",)),
    "share": ("share", ("group", "rest", "mark")), "equals": ("equals_card", ("left", "right")),
    "size_grid": ("size_grid", ("one", "many")), "split": ("split_comparison", ("left", "right")),
    "route_map": ("route_map", ("place", "route")), "place_map": ("route_map", ("place",)),
    "steps": ("step_chain", ("step", "tag")), "cause": ("step_chain", ("cause", "tag")),
    "fact_sheet": ("table", ("row",)), "list": ("list_slideshow", ("item",)), "name_card": ("name_card", ("name", "role")),
    "date_title": ("date_title", ("date", "label")), "document": ("document_focus", ("quote", "source")),
    "big_number": ("number_over_footage", ("number", "label")), "fact_tile": ("fact_tile", ("value", "label")),
    "shape_compare": ("shape_compare", ("base", "over", "label")),
}
_CAUSAL = re.compile(r"\b(because|so|led to|leads to|caused?|causes|that is why|that's why|therefore|as a result|which meant|"
                     r"thanks to|due to|made|makes|forced|and the reason)\b", re.I)
LEAST = {"chart": 2, "timeline": 2, "equals_card": 2, "size_grid": 2, "split_comparison": 2, "step_chain": 3, "table": 2,
         "list_slideshow": 3, "shape_compare": 2}
_BUILDS = {"bar_chart", "line_chart", "timeline", "steps", "share", "fact_sheet"}
SIDE = {"label", "rest", "source", "role", "tag"}  # elements that may come on with the one before them
ORDERED = {"steps", "cause", "line_chart", "timeline"}
MOST = {"chart": 5, "timeline": 3, "step_chain": 8, "table": 3, "list_slideshow": 3, "share": 3}
# Drawn over or from a chosen picture: planned without one, filled after the judge has chosen.
PICTURED = {LayoutKind.split_comparison, LayoutKind.list_slideshow, LayoutKind.date_title, LayoutKind.document_focus,
            LayoutKind.number_over_footage}

SYSTEM = """You propose designed on-screen graphics for a narrated documentary. The narrator speaks, a picture runs, and a \
graphic comes on where it makes the words easier to grasp: it explains, compares, locates, counts or gives structure. \
Name that job in at most five words (purpose); if you cannot, propose nothing. Reply with strict JSON only.

Read for meaning, not for numbers. Look for: a cause and what follows from it, a process, parts of a whole, a \
ranking, before and after, one thing measured against another, a turning point, a term being explained, a person \
introduced, a date that opens a chapter, a question and its later answer, a journey, a place. Go through the beats \
one by one: every beat that holds a figure, a comparison, a place, a journey, an order, a stated cause, a term or a \
quoted text gets at least one proposal, two when two different forms or two different facts deserve it. Code drops what \
is false and keeps the best third, so a missing proposal is worse than a spare one; the worth says how good it is. \
Vary the kinds. A headline, a sign or a rule quoted word for word is a document. A beat without facts gets none.

A graphic belongs to the beat where it starts and may take elements from the beats after it: a process or a comparison \
told over three beats is ONE graphic with all its parts, never three.

KINDS, and the elements of each (role: text format)
- bar_chart: two to five amounts in ONE unit. bar: "<label>: <value with unit>"
- line_chart: one amount at two or more dates. point: "<date>: <value>"
- timeline: two to five dated events. event: "<date>: <label>"
- share: parts of one whole (the same measure of different places or times is a bar_chart). group: "<label>: <N%>" or "<label>: <N of M>" or "<label>: two-thirds" as spoken; for a part the narrator asks the viewer to \
guess "<label>: ?"; rest: \
the label of what is left, with its figure only when the script says one ("Without a boat, fewer than 1 in 5"); mark: a \
value to hold it against, "<label>: <N%>"
- equals: the words say one amount or thing is as much as another. left: one side; right: the other side (several \
right elements are a sum)
- size_grid: something is N times another. one: "<label of the single one>"; many: "<N> times <label>"
- shape_compare: the words compare the size of two countries or states (N times the size of, as \
big as, laid over). base: the one measured with; over: the other; only the names. label: one short line, the figure in it
- split: then and now, with and without, one changed word: two pictures side by side. left, right: short labels
- route_map: travel or a distance between named places. place: "<name>" (one element each), route: "<A> to <B> by \
<road|rail|river|sea|air|trail>". A place that shares its name with others gets "in": "<state or country>" beside its text
- place_map: where one or more named places lie. place: "<name>"
- steps: the ordered steps of a process, three to five. step: a label; tag: a figure of the step before it
- cause: a cause and what it leads to, three to five links, only when the script says the link in words (because, so, \
led to, caused, that is why). cause: a label; tag: a figure of the link before it
- fact_sheet: two or three facts about one thing, in different units. row: "<what> | <figure or word>"
- list: three to five things named one after the other. item: a label
- name_card: a person at the first naming. name; role: what they are, in words of the script
- date_title: a date that opens a chapter. date; label: the place
- document: printed or written words the narrator quotes. quote: the exact words; source: who printed them
- big_number: the one figure a passage turns on. number; label: what it counts
- fact_tile: one striking figure, or a term as it is explained. value: figure or term (1 to 4 words); label: what it \
is. Use it when no other kind fits: a figure the words set against something else is a comparison, not a tile.

TEXT
- A label has at most six words (count them) and is never a sentence. Never more than four narration words in a row, except \
figures, names and quoted print. Use words of the script, no abstract captions of your own.
- Every figure, name and date is spoken in the script. Digits for numbers. Keep the qualifier (about, nearly, more \
than), the unit and a minus as spoken. Never convert, add, subtract, round or work anything out.
- anchor: 1 to 6 consecutive words copied exactly from the beat, where the element appears; the words that say it. \
No element without its anchor. A figure and its label come from the same sentence. A graphic may \
build over up to three sentences of one chapter (some fifty words): hold together what the script compares, whole.
- heading: optional, at most five words: the measure, or the thing all elements are about.
- Never join facts the script does not join, and never compare different measures.

NOTHING for: a joke or its punchline, a tease, a call to action, a sign-off, a beat with no fact. In an emotional \
passage (a certain person in danger, pain, loss, death, rescue, reunion) at most a name card, a date or a map; list those \
beats in emotional_beats, only where one certain person is at stake. Ages and durations inside a story are not data. A date alone is spoken, not shown, unless it \
opens a chapter.

A question put to the viewer that open_questions shows and the script answers later: the same kind twice, first with \
"?", then filled (answers_beat: the id of the beat that asked). A sentence construction that returns with new figures: the \
same kind and the same motif word each time.

worth: 5 answers the main question or holds several figures the ear cannot; 4 explains a relation; 3 one surprising \
figure or a needed place; 2 helps a little; 1 only repeats the voice. presentation: panel is the rule; full only for \
worth 5; large_to_corner when the words go on about it; corner_to_large when elements build up to a conclusion.

EXAMPLES (invented)
"A summer hive holds about fifty thousand bees. By midwinter, ten thousand are left." {"beat":"b1","kind":"bar_chart",\
"purpose":"Compares hive size by season","heading":"Bees in the hive","elements":[{"role":"bar","text":"Summer: about \
50,000 bees","anchor":"about fifty thousand bees"},{"role":"bar","text":"Midwinter: 10,000","anchor":"ten thousand"}],\
"presentation":"panel","worth":4}
"Because the dam silted up, the fields dried out, and so the mill had nothing to grind." {"beat":"b2","kind":\
"cause","purpose":"Links dam to mill","heading":"","elements":[{"role":"cause","text":"Dam silted up","anchor":"the dam \
silted up"},{"role":"cause","text":"Fields dried out","anchor":"the fields dried out"},{"role":"cause","text":"Nothing to grind","anchor":\
"the mill had nothing"}],"presentation":"panel","worth":4}
"He played the final blind in one eye, and told no one." Nothing: emotional, the picture carries it.
Wrong: "80% fewer bees" (worked out, never spoken); "He told no one" (a sentence of the narration)."""

OUTPUT = {"graphics": [{"beat": "<beat id>", "kind": "<kind>", "purpose": "<at most five words>", "heading": "",
                        "elements": [{"role": "<role>", "text": "<text>", "anchor": "<exact words>"}],
                        "presentation": "panel|full|large_to_corner|corner_to_large", "worth": 3,
                        "answers_beat": "", "motif": ""}],
          "emotional_beats": ["<beat id>"], "one_person_story": "true when the whole script follows what one person lived through"}


class Proposed(BaseModel):
    """The raw answers of one film."""

    graphics: list[dict[str, Any]] = Field(default_factory=list)
    emotional: list[str] = Field(default_factory=list)  # beats that stay clear but for one name or date
    person: bool = False  # the script follows one person's experience


# ---------------------------------------------------------------- asking

def _chunks(script: Script) -> list[list[Any]]:
    beats = script.beats()
    n = max(1, round(len(beats) / CHUNK_BEATS))
    size = -(-len(beats) // n) if beats else 1
    return [beats[k:k + size] for k in range(0, len(beats), size)]


def _prompt(script: Script, chunk: list[Any], summary: str, research: Optional[Research]) -> str:
    beats = script.beats()
    a, z = beats.index(chunk[0]), beats.index(chunk[-1])
    first = {sc.beats[0].id for sc in script.scenes if sc.beats}
    cited = {f for bt in chunk for f in bt.facts_used}
    body = {
        "title": script.title, "summary": summary,
        "before": " ".join(b.text for b in beats[max(0, a - 2):a]), "after": " ".join(b.text for b in beats[z + 1:z + 3]),
        "open_questions": [{"beat": b.id, "text": s} for b in beats for s in re.findall(r"[^.!?]+\?", b.text)],
        "beats": [{"id": b.id, "text": b.text, **({"opens_chapter": True} if b.id in first else {}),
                   **({"facts": b.facts_used} if b.facts_used else {})} for b in chunk],
        "facts": [{"id": f.id, "claim": f.claim[:240], "numbers": f.numbers} for f in (research.facts if research else [])
                  if f.id in cited],
        "wanted": f"at least {len(chunk) + 6} graphics when the beats hold that many facts, of six kinds or more; fact_tile, "
                  "fact_sheet and big_number together at most a third of them. Before you choose one of these three, look for "
                  "what the figure is measured against (bar_chart, share, size_grid, equals), for the place or journey "
                  "(place_map, route_map), the order (steps, timeline) or the stated cause (cause).",
        "note": "Propose only for the beats listed; before and after are covered by others.", "output": OUTPUT}
    return json.dumps(body, ensure_ascii=False)


def _usable(raw: Any) -> bool:
    return isinstance(raw, dict) and isinstance(raw.get("graphics"), list)


def propose(script: Script, research: Optional[Research], seats: Any, log: Any, work: Optional[Path] = None) -> Proposed:
    """What the director seat proposes for the whole script; stored answers are used again."""
    ask = getattr(seats, "llm_json", None)
    if not callable(ask) or not script.beats():
        return Proposed()
    from .seat import _params, script_summary
    path = Path(work) / FILE if work is not None else None
    key = stable_hash(script)
    have: dict[str, Any] = {}
    if path is not None and path.exists():
        try:
            data = read_json(path)
            have = dict(data["answers"]) if data.get("script_hash") == key else {}
        except (OSError, ValueError, KeyError, TypeError):
            have = {}
    chunks = _chunks(script)
    todo = [c for c in chunks if c[0].id not in have]
    if todo:
        try:
            summary = script_summary(script, seats, log, work)
        except Exception as e:  # noqa: BLE001 - the summary is context only
            log.warn("graphic proposals: no summary", error=str(e)[:200])
            summary = ""
        extra = {"timeout": TIMEOUT_S} if "timeout" in _params(ask) else {}

        def one(chunk: list[Any]) -> Any:
            try:
                return ask("director", TASK, SYSTEM, _prompt(script, chunk, summary, research), "shotlist", **extra)
            except Exception as e:  # noqa: BLE001 - without an answer the graphics code reads are shown
                log.warn("graphic proposals failed for a chunk", beats=chunk[0].id, error=str(e)[:300])
                return None

        with ThreadPoolExecutor(min(WORKERS, len(todo))) as pool:
            for chunk, raw in zip(todo, pool.map(one, todo)):
                if _usable(raw):
                    have[chunk[0].id] = raw
                else:
                    log.warn("graphic proposals: no usable answer, only graphics read in the words", beats=chunk[0].id)
        if path is not None and path.parent.is_dir() and have:
            write_json(path, {"script_hash": key, "answers": have})
    return merged([have[c[0].id] for c in chunks if c[0].id in have] + [v for k, v in have.items() if k.startswith(MENDED)])


MENDED = "mended"  # the answers of the second round, kept beside the first ones
ROUNDS = 2  # times what the checks refuse goes back to the seat
MEND = """A check refused the proposals listed under "refused", each for the reason beside it. For each beat send a new one \
that passes: correct the text, the anchor or the role, take the kind that fits what the words really say, or show another \
fact of the same beat. "more than X" is no bar of X: write the bound in a fact_tile or an equals sign's place in words. \
Leave out what can only be shown by breaking a rule. "beats" gives the words. Answer in the same JSON form."""


def mend(raw: Proposed, script: Script, narration: Any, research: Optional[Research], ideas: Sequence[VisualIdea],
         spans: dict[str, tuple[float, float]], seats: Any, log: Any, work: Optional[Path] = None) -> Proposed:
    """Two more rounds, once a film: what the checks refused goes back to the seat with the reasons, the second time
    only for beats that still have nothing. The new answers pass the same checks. Without a seat, or on a failure, raw
    as it is."""
    ask = getattr(seats, "llm_json", None)
    path = Path(work) / FILE if work is not None else None
    if not callable(ask) or not raw.graphics or path is None or not path.exists():
        return raw
    if any(k.startswith(MENDED) for k in read_json(path)["answers"]):
        return raw
    ck = _Checker(G._Reader(narration, ideas), script, research)
    for k in range(ROUNDS):
        raw, more = _round(raw, ck, spans, ask, log, path, k)
        if not more:
            break
    return raw


def _round(raw: Proposed, ck: _Checker, spans: dict[str, tuple[float, float]], ask: Any, log: Any, path: Path,
           nth: int) -> tuple[Proposed, bool]:
    refused, done = [], set()
    for item in _joined(raw.graphics, list(ck.beats)):
        notes: list[str] = []
        try:
            g, why = _one(item, ck, ck.rd, spans, notes)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        if g is not None:
            done.add(str(item["beat"]))
        elif why != "a call to action":
            refused.append({"proposal": item, "reason": "; ".join([why, *notes])})
    if nth:
        refused = [r for r in refused if str(r["proposal"].get("beat")) not in done]
    if not refused:
        return raw, False
    order = list(ck.beats)
    from .seat import _is_provider_error, _params
    extra = {"timeout": TIMEOUT_S} if "timeout" in _params(ask) else {}
    n = max(1, round(len(refused) / CHUNK_BEATS))
    size = -(-len(refused) // n)

    def one(part: list[dict[str, Any]]) -> Any:
        at = {order.index(str(r["proposal"].get("beat"))) for r in part if str(r["proposal"].get("beat")) in order}
        near = sorted({k for i in at for k in range(max(0, i - 1), min(len(order), i + 2))})
        body = {"task": MEND, "refused": part, "beats": [{"id": order[k], "text": ck.beats[order[k]].text} for k in near],
                "output": {"graphics": OUTPUT["graphics"]}}
        try:
            return ask("director", TASK, SYSTEM, json.dumps(body, ensure_ascii=False), "shotlist", **extra)
        except Exception as e:  # noqa: BLE001 - the first round stands
            log.warn("graphic proposals: asking again failed", error=str(e)[:300])
            # a seat that is down is asked again by the next run, one that was paid for a useless reply is not
            return {} if not _is_provider_error(e) or getattr(e, "cost_usd", 0.0) or getattr(e, "refused", False) else None

    with ThreadPoolExecutor(WORKERS) as pool:
        replies = [a for a in pool.map(one, [refused[k:k + size] for k in range(0, len(refused), size)]) if a is not None]
    new = [a for a in replies if _usable(a)]
    if not replies:
        return raw, False
    data = read_json(path)
    if not new:  # asked and paid: a rerun must not ask again
        data["answers"][f"{MENDED}{nth}_0"] = {"graphics": []}
        write_json(path, data)
        return raw, False
    data["answers"].update({f"{MENDED}{nth}_{k}": {"graphics": a["graphics"]} for k, a in enumerate(new)})
    write_json(path, data)
    got = merged(new)
    log.info("graphic proposals: asked again", refused=len(refused), new=len(got.graphics))
    return raw.model_copy(update={"graphics": raw.graphics + got.graphics}), True


def _clean(item: dict[str, Any]) -> dict[str, Any]:
    """A proposal with every field in the form the checks read: a model also writes "4", a list or a number there."""
    def text(v: Any) -> str:
        return str(v) if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""

    worth, elements = text(item.get("worth")).removesuffix(".0"), item.get("elements")
    return {**{k: text(v) for k, v in item.items()}, "worth": int(worth) if worth.isascii() and worth.isdigit() else 0,
            "elements": [{k: text(v) for k, v in e.items()} for e in (elements if isinstance(elements, list) else [])
                         if isinstance(e, dict)]}


def merged(answers: Sequence[Any]) -> Proposed:
    out, person = Proposed(), 0
    told = [a for a in answers if isinstance(a, dict) and "one_person_story" in a]
    for raw in answers:
        if not _usable(raw):
            continue
        out.graphics += [_clean(g) for g in raw["graphics"] if isinstance(g, dict)]
        marked = raw.get("emotional_beats")
        out.emotional += [str(b) for b in (marked if isinstance(marked, list) else []) if isinstance(b, (str, int))]
        person += str(raw.get("one_person_story")).lower() == "true"
    out.person = bool(told) and 2 * person > len(told)
    return out


def stored(work: Path) -> Proposed:
    """The answers kept in a film's work folder (nothing when it has none)."""
    try:
        return merged(list(read_json(Path(work) / FILE)["answers"].values()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Proposed()


# ---------------------------------------------------------------- figures

_FIGURE = re.compile(r"(?:(?<![\w.,])[-\u2212])?[$£€]?\d[\d,]*(?:\.\d+)?(?:\s*(?:thousand|million|billion)\b)?\s?%?", re.I)
# 'no more than fifty' is a bound from above, not 'more than fifty'
_BOUNDS = {f"{n} {w} than": bound for w, bound in (("more", "at most"), ("fewer", "at least"), ("less", "at least"))
           for n in ("no", "not", "never")}
_QUALIFIERS = (*_BOUNDS, "more than", "fewer than", "less than", "at least", "at most", "up to", "close to", "as many as", "as much as",
               "about", "around", "nearly", "almost", "roughly", "approximately", "over", "under", "perhaps", "some", "barely",
               "only", "just")
_PLAIN = {"some": "about", "only": "", "just": "", **_BOUNDS}  # how a spoken qualifier is written
_QUALIFIED = re.compile(r"(?:\b(?:" + "|".join(_QUALIFIERS) + r")\s+|[~<>]\s*)+$", re.I)
_CURRENCY = {"$": "dollars", "£": "pounds", "€": "euros"}


def _value(figure: str) -> float:
    low = figure.lower().replace("\u2212", "-")
    v = float(re.search(r"\d[\d,]*(?:\.\d+)?", low).group().rstrip(",").replace(",", ""))
    v *= next((f for w, f in G._SCALES.items() if w in low), 1)
    return -v if low.lstrip().startswith("-") else v


class _Said(BaseModel):
    """A number as it is spoken: where, with what before and after it."""

    lo: int
    hi: int
    value: float
    before: str = ""  # its qualifier
    unit: str = ""  # the last word of what it counts, 'percent' and 'dollars' included
    below: str = ""  # what a temperature lies below: 'sixty degrees below zero', 'fifty below' ("zero"), 'below freezing'
    change: bool = False  # 'cut by three percent': a difference, no size


def _below(toks: list[str], low: list[str], hi: int, unit: str) -> str:
    k = next((k for k in range(hi + 1, min(hi + 3, len(low))) if low[k] == "below"), 0)
    if not k or unit not in ("", "degrees") or low[hi + 1:k] not in ([], ["degrees"]):
        return ""  # 'twenty feet below the deck' is a depth
    return "zero" if k + 1 == len(low) or G._stops(toks[k]) else low[k + 1]


_TENTHS = {w: 10 * (k + 4) for k, w in enumerate("fortieth fiftieth sixtieth seventieth eightieth ninetieth hundredth".split())}


def _said(rd: G._Reader, a: int, b: int) -> list[_Said]:
    """Every number spoken in the sentences sent[a..b]."""
    out = []
    for s in range(max(0, a - 1), b + 1):  # the sentence before lends its unit: 'the best, ninety percent. The worst, ten.'
        x, y = rd.sent[s]
        toks = [w.text for w in rd.words[x:y + 1]]
        low = [G.bare(t) for t in toks]
        units = {q.lo: q for q in rd.quant[s]}
        for lo, hi, v, _d in G._numbers(toks):
            before = " ".join(low[max(0, lo - 3):lo])
            q = next((w for w in _QUALIFIERS if re.search(rf"(?:^|\s){w}$", before)), "")
            unit = units[x + lo].unit.split()[-1].lower() if x + lo in units and units[x + lo].unit else ""
            if not unit and hi + 1 < len(low) and low[hi + 1] in ("percent", "dollars"):
                unit = low[hi + 1]
            if not unit and hi == len(low) - 1 and not G._is_year(toks, lo, hi, v) and out and out[-1].lo >= rd.sent[max(0, s - 1)][0]:
                unit = out[-1].unit
            ahead = low[max(0, lo - 3):lo]
            out.append(_Said(lo=x + lo, hi=x + hi, value=v, before=_PLAIN.get(q, q), unit=unit,
                             below=_below(toks, low, hi, unit),
                             change="by" in ahead and all(w in G._HEDGES for w in ahead[ahead.index("by") + 1:])))
        for k, w in enumerate(low):
            if w in ("a", "an") and k + 1 < len(low) and (low[k + 1] in G._MEASURES or low[k + 1] + "s" in G._MEASURES
                                                          or low[k + 1] + "es" in G._MEASURES):
                q = next((h for h in _QUALIFIERS if " ".join(low[max(0, k - 2):k]).endswith(h)), "")
                out.append(_Said(lo=x + k, hi=x + k, value=1.0, before=_PLAIN.get(q, q)))  # 'about an inch'
            if w in G._ORDINALS or w in _TENTHS:
                out.append(_Said(lo=x + k, hi=x + k, value=float(G._ORDINALS.get(w) or _TENTHS[w])))
    return [s for s in out if s.lo >= rd.sent[a][0]]


def _cited(fig: str, after: str, facts: list[Any]) -> bool:
    """A cited fact states exactly this figure, in the unit the label gives it."""
    from .placing import content_stems
    sign = "percent" if "%" in fig else _CURRENCY.get(fig.lstrip("-\u2212")[:1], "")
    named = {sign} if sign else content_stems(re.split(r"[|:]", after)[0])
    return any(abs(m.value - _value(fig)) < 1e-6 and ((m.unit == sign if sign else bool(content_stems(m.unit) & named)) if m.unit
                                                      else not named) for m, _f in I.fact_numbers(facts))


def _true_figures(text: str, said: list[_Said], at: int, facts: list[Any]) -> tuple[str, list[_Said], str]:
    """text with every figure written as it is spoken nearest word `at`: (text, the spoken numbers, '' or why not)."""
    out, used, pos = "", [], 0
    for m in _FIGURE.finditer(text):
        fig = m.group().strip()
        v = _value(fig)
        hits = [s for s in said if abs(s.value - v) < 1e-6] or [s for s in said if abs(s.value + v) < 1e-6]
        head = text[pos:m.start()]
        if not hits:
            if not _cited(fig, text[m.end():], facts):
                return "", [], f"'{fig}' is not spoken in its sentences"
            out += head + m.group()
            pos = m.end()
            continue
        s = min(hits, key=lambda h: abs(h.lo - at))
        used.append(s)
        if "%" in fig and s.unit != "percent":
            return "", [], f"'{fig}' is no percentage in the words"
        if fig.lstrip("-\u2212")[:1] in _CURRENCY and s.unit != _CURRENCY[fig.lstrip("-\u2212")[:1]]:
            return "", [], f"'{fig}' is no money in the words"
        of = bool(re.search(r"\d\s+(?:of|in)\s*$", text[:m.start()]))
        body = fig.lstrip("-\u2212")
        if s.unit == "percent" and "%" not in body and not re.match(r"\s*percent", text[m.end():], re.I):
            body += "%"
        if s.unit == "dollars" and body[0] not in "$" and not re.match(r"\s*dollars", text[m.end():], re.I):
            body = "$" + body
        if not re.search(r"\b1[0-9]{3}$|\b20[0-9]{2}$", fig) or s.unit:
            head = _QUALIFIED.sub("", head)
        if s.below and "below" not in text.lower():
            if s.below != "zero":
                return "", [], f"'{fig}' loses 'below {s.below}'"
            body = "-" + body
        elif s.value < 0:
            body = "-" + body
        qualifier = s.before + " " if s.before and not of else ""
        out += head + qualifier + body + (" " if m.group().endswith(" ") else "")
        pos = m.end()
    rest = text[pos:]
    if used and rest[:1] == "+":
        rest = rest[1:]
    return out + rest, used, ""


_EQUAL = re.compile(r"\b(as \w+(?: \w+)? as|equals?|same|that's|that is|makes?|made|comes? out|came out|amounts?|"
                    r"matches|matched|times|covers?|about as)\b", re.I)
_PARTS = {"half": (1, 2), "third": (1, 3), "quarter": (1, 4), "fifth": (1, 5), "tenth": (1, 10)}
_PART = re.compile(r"\b(?:(a|one|two|three|four)[ -])?(half|third|quarter|fifth|tenth)s?\b", re.I)


def _part_in_figures(text: str, own: str) -> str:
    """'By boat: over two-thirds' as a share is drawn, '2 in 3'; '' when those words are not spoken."""
    m = _PART.search(text)
    if m is None or not re.search(r"\b" + re.sub(r"[ -]", "[ -]", m.group()) + r"\b(?! of a (?:hundred|thousand|million|billion))", own, re.I):
        return ""  # 'a quarter of a million' is a count
    n = {"two": 2, "three": 3, "four": 4}.get((m.group(1) or "").lower(), 1)
    return f"{text[:m.start()]}{n} in {_PARTS[m.group(2).lower()][1]}"


# ---------------------------------------------------------------- one label

def _tokens(text: str) -> list[str]:
    from ..mg.layouts.timing import tokens
    return tokens(text)


def _letters(text: str) -> str:
    """'R-A-F' as it is read: 'RAF'."""
    return re.sub(r"\b(?:[A-Z]-)+[A-Z]\b", lambda m: m.group().replace("-", ""), text)


_WHO = {"people", "men", "women", "children", "soldiers"}  # counted, not measured
_SHORT = {"st": "saint", "mt": "mount", "ft": "fort"}
_REPORTING = set("he she they it i we was were is are also said says saying wrote writes added adds that and then had".split())
# what the viewer or the world would believe: the script says it to deny it
_GUESS = re.compile(r"\b(?:you'd|you would|you might|you may|you probably|most people|many people|everyone|everybody|people)\s+(?:\w+\s+)?"
                    r"(?:swear|think|guess|expect|bet|assume|say|believe|imagine)\b", re.I)


def _quoted(text: str, own: str) -> bool:
    """The quote is spoken word for word, but for 'he said' and the like between its parts."""
    want, heard = I.norm_tokens(text), I.norm_tokens(own)
    for start in [k for k, w in enumerate(heard) if want and w == want[0]]:
        i, k = 0, start
        while i < len(want) and k < len(heard) and (heard[k] == want[i] or heard[k] in _REPORTING):
            i, k = i + (heard[k] == want[i]), k + 1
        if i == len(want):
            return True
    return False


def _other_unit(text: str, used: Sequence[_Said], said: Sequence[_Said]) -> str:
    """The thing another number counts, when a text names it beside this number and not what this one counts:
    'Dogs: 20' where twenty mushers and a hundred fifty dogs are spoken of."""
    from .placing import content_stems
    named = content_stems(_FIGURE.sub(" ", text))
    for u in used:
        if not u.unit or "%" in text and u.unit == "percent" or "$" in text and u.unit == "dollars" or content_stems(u.unit) & named:
            continue
        for s in said:
            if s.unit and s.unit != u.unit and content_stems(s.unit) & named:
                return s.unit
    return ""


class _Checker:
    def __init__(self, rd: G._Reader, script: Script, research: Optional[Research]) -> None:
        self.rd, self.script, self.ideas = rd, script, rd.ideas
        self.facts = {f.id: f for f in (research.facts if research else [])}
        self.beats = {b.id: b for b in script.beats()}
        self.of_word = [w.beat_id for w in rd.words]
        self.flat = [(t, k) for k, w in enumerate(rd.words) for t in _tokens(w.text)]
        self.span: dict[str, tuple[int, int]] = {}
        for k, b in enumerate(self.of_word):
            lo, _hi = self.span.get(b or "", (k, k))
            self.span[b or ""] = (lo, k)
        self.vocabulary = set(I.norm_tokens(_letters(" ".join(b.text for b in script.beats()))))
        self.vocabulary |= {short for short, full in _SHORT.items() if full in self.vocabulary}
        from .placing import content_stems
        self.stems = content_stems
        self.spoken = content_stems(" ".join(b.text for b in script.beats()))
        self.sentence = [s for s, (a, b) in enumerate(rd.sent) for _k in range(a, b + 1)]

    @cached_property
    def places(self) -> dict[str, Any]:
        """The towns and sights the script names, each where everybody would look for it."""
        from ..mg import geo
        named = {n[2] for ns in self.rd.names for n in ns}
        return {n: h for n in named if not geo.is_area(n) and (h := geo.best_known(n)) is not None}

    def find(self, anchor: str, beat: str, after: int) -> Optional[tuple[int, int]]:
        """(first, last) word of the anchor in its beat or the ones just after it, not before word `after`; else in the
        beat before."""
        want = _tokens(anchor)
        if not want or beat not in self.span:
            return None
        lo, hi = self.span[beat]
        for a, z in ((max(lo, after), hi + 80), (max(lo - 40, after), lo + 8)):
            toks = [(t, k) for t, k in self.flat if a <= k <= z]
            for i in range(len(toks) - len(want) + 1):
                if [t for t, _k in toks[i:i + len(want)]] == want:
                    return toks[i][1], toks[i + len(want) - 1][1]
        return None

    def elsewhere(self, text: str, own: str, beat: str) -> str:
        """A name in a label that neither its sentences nor its beat say: the script does not join them ('Bergen,
        Norway' is judged by Bergen)."""
        near = set(I.norm_tokens(own + " " + _letters(self.beats[beat].text)))
        for name in {n[2] for ns in self.rd.names for n in ns}:
            if re.search(rf"(?<![,\w] ){re.escape(name)}\b", text) and not set(I.norm_tokens(name)) & near:
                return name
        return ""

    def where(self, text: str, beat: str) -> Optional[tuple[int, int]]:
        """Where the beat, or the sentence before it, says the figure, else the name or the very words of a text: for
        an element without usable anchor words."""
        (lo, hi), m = self.span[beat], _FIGURE.search(text)
        s0, s1 = max(0, self.sentence[lo] - 1), self.sentence[hi]
        if m is not None:
            v = _value(m.group())
            said = next((s for s in reversed(_said(self.rd, s0, s1)) if s.value == v), None)
            return (said.lo, said.hi) if said else None
        toks = [(_SHORT.get(x, x), k) for x, k in self.flat if self.rd.sent[s0][0] <= k <= self.rd.sent[s1][1]]
        want = [_SHORT.get(x, x) for x in _tokens(text)]
        for i in reversed(range(len(toks) - len(want) + 1)):
            if want and [x for x, _k in toks[i:i + len(want)]] == want:
                return toks[i][1], toks[i + len(want) - 1][1]
        names = [n for s in range(s0, s1 + 1) for n in self.rd.names[s] if n[2] in text]
        return names[-1][:2] if names else None

    def label(self, text: str, own: str, quoted: bool = False) -> str:
        """'' when the words of a label may be shown, else why not. own: the sentences it belongs to."""
        if quoted:
            return "" if _quoted(text, own) else f"the quote '{text}' is not spoken"
        for part in [p.strip() for p in re.split(r"[|:]", text) if p.strip()]:
            ws = part.split()
            if len([w for w in ws if re.search(r"\w", w)]) > LABEL_WORDS + (2 if re.search(r"\d", part) else 0):
                return f"'{part}' has more than {LABEL_WORDS} words"
            verb = any(w.lower().strip(",.;") in I.CLAUSE_VERBS and (not w[:1].isupper() or not k and ws[1:] and ws[1][:1].islower())
                       for k, w in enumerate(ws))
            if verb and ws[0].lower() not in ("if", "when", "where", "as") or ws[0].lower() in ("he", "she", "they", "it", "we", "you", "i"):
                return f"'{part}' is a sentence"
        heard = I.norm_tokens(own)
        grams = {tuple(heard[i:i + n]) for n in (COPIED_WORDS + 1,) for i in range(len(heard) - n + 1)}
        toks = text.split()
        counted = {k for lo, hi, _v, _d in G._numbers(toks) for k in range(max(0, lo - 2), hi + 2)}
        plain = [t for k, w in enumerate(toks) if k not in counted and (not w[:1].isupper() or not k) for t in I.norm_tokens(w) if not re.search(r"\d", t)]
        if any(tuple(plain[i:i + COPIED_WORDS + 1]) in grams for i in range(len(plain) - COPIED_WORDS)):
            return f"'{text}' is a stretch of the narration"
        from ..mg import geo
        shown = {t for v in (self.script.shown or {}).values() for t in I.norm_tokens(v)}
        for k, w in enumerate(re.findall(r"[^\W\d_][\w'’.-]*", text)):
            toks = [t for t in I.norm_tokens(w) if not re.search(r"\d", t)]
            opens = k == 0 and " | " in text  # the left cell of a fact sheet may be a word of its own ('Length')
            if not w[:1].isupper() or not toks or all(t in self.vocabulary | shown | I.STOP for t in toks) or self.stems(w) & self.spoken:
                continue
            if not opens or toks[0] in G._MONTHS or w.lower() in geo.FIRST_NAMES or geo.is_country(w) or geo.region_name(w):
                return f"'{w}' is not in the script"
        what, cell, told = text.partition(" | ")
        # the left cell of a fact sheet may be a neutral word for what is told ('Length', 'Next stop')
        stems = self.stems(re.sub(r"\d[\d,.]*", " ", told if cell and len(what.split()) <= 2 else text))
        if stems and 2 * len(stems & (self.spoken | {x for t in shown for x in self.stems(t)})) < len(stems):
            return f"'{text}' uses words nobody says"
        names = [w for w in re.findall(r"[^\W\d_][\w'’.-]*", text) if w[:1].isupper() and G.bare(w) not in self.rd.lower
                 and G.bare(w) not in G._MONTHS and set(I.norm_tokens(w)) & self.vocabulary - set(I.norm_tokens(" ".join(self.script.shown or {})))]
        if names and not self.rd.spelled(" ".join(names)):
            return f"'{text}' is spelled for the voice"
        return ""


# ---------------------------------------------------------------- one proposal

def _joined(items: list[dict[str, Any]], beats: list[str]) -> list[dict[str, Any]]:
    """The seat often gives a comparison told over two beats as two halves under one heading: they are one graphic."""
    out: list[dict[str, Any]] = []
    for item in items:
        same = next((o for o in reversed(out) if item.get("heading") and all(o.get(k) == item.get(k) for k in ("kind", "heading"))
                     and {o.get("beat"), item.get("beat")} <= set(beats) and item.get("kind") in _BUILDS
                     and 0 < beats.index(item["beat"]) - beats.index(o["beat"]) <= 2), None)
        if same is None:
            out.append(dict(item))
        else:
            same["elements"] = [*(same.get("elements") or []), *(item.get("elements") or [])]
            same["worth"] = max(same.get("worth") or 0, item.get("worth") or 0)
    return out


def checked(raw: Proposed, rd: G._Reader, script: Script, research: Optional[Research],
            spans: dict[str, tuple[float, float]]) -> tuple[list[G.Graphic], list[str]]:
    """The proposals that are true and can be drawn, and what was dropped with the reason."""
    ck = _Checker(rd, script, research)
    out: list[G.Graphic] = []
    dropped: list[str] = []
    for item in _joined(raw.graphics, list(ck.beats)):
        notes: list[str] = []
        g = None
        try:
            g, why = _one(item, ck, rd, spans, notes)
        except (TypeError, ValueError, KeyError, AttributeError) as e:  # a malformed answer is one proposal less
            why = f"malformed ({type(e).__name__}: {str(e)[:80]})"
        name = f"{item.get('beat')} {item.get('kind')} \"{str(item.get('purpose') or '')[:60]}\""
        if g is None:
            dropped.append(f"{name}: {why}" + (f" ({'; '.join(notes)})" if notes else ""))
        else:
            dropped += [f"{name}, one element: {n}" for n in notes]
            out.append(g)
    asked = {g.beat_id for g in out if g.asks}
    answered = {g.answers for g in out if g.answers}
    for g in [g for g in out if g.asks and g.beat_id not in answered]:
        dropped.append(f"{g.beat_id} {g.spec.kind.value} \"{g.purpose}\": a question no graphic answers")
        out.remove(g)
    for g in out:
        g.answers = g.answers if g.answers in asked else ""
    return out, dropped


def _one(item: dict[str, Any], ck: _Checker, rd: G._Reader, spans: dict[str, tuple[float, float]],
         notes: list[str]) -> tuple[Optional[G.Graphic], str]:
    beat, kind = str(item.get("beat") or ""), str(item.get("kind") or "")
    if beat not in ck.beats or beat not in ck.span:
        return None, "no such beat"
    if I.CTA_RE.search(ck.beats[beat].text):
        return None, "a call to action"
    if kind not in KINDS:
        return None, "no such kind"
    layout, roles = KINDS[kind]
    if layout not in {k.value for k in LayoutKind}:
        return None, f"{layout} cannot be drawn yet"
    stars = int(item.get("worth") or 0)
    if stars not in WORTH:
        return None, f"worth {stars}"
    found: list[tuple[str, str, int, int]] = []
    for e in [e for e in item.get("elements") or [] if isinstance(e, dict)]:
        role, text = str(e.get("role") or ""), no_em_dash(str(e.get("text") or "")).strip().rstrip(".")
        for heard, written in (ck.script.shown or {}).items():  # respelled for the voice, written as it is read
            text = re.sub(rf"\b{re.escape(heard)}\b", written, text)
        if role not in roles or not text:
            notes.append(f"role '{role}' or no text")
            continue
        words = str(e.get("anchor") or "")
        at = ck.find(words, beat, found[-1][2] if found else 0) or ck.find(words, beat, 0) or ck.where(text, beat)
        if at is None and role in SIDE and found:  # what belongs to the element before it comes with it
            at = found[-1][2:]
        if at is None:
            notes.append(f"'{text}': '{e.get('anchor')}' is not spoken there")
            continue
        found.append((role, text, *at))
    if not found:
        return None, "no element is anchored"
    if [f[2] for f in found] != sorted(f[2] for f in found):
        if kind in ORDERED:
            return None, "its steps are not in spoken order"
        found.sort(key=lambda f: f[2])
    if layout == "route_map":
        return _place_graphic(item, found, ck, rd, spans, stars)
    # its own sentences: from the first anchor's to the last one's
    s0, s1 = ck.sentence[found[0][2]], ck.sentence[found[-1][3]]
    said = _said(rd, s0, s1)
    own = _letters(" ".join(w.text for w in rd.words[rd.sent[s0][0]:rd.sent[s1][1] + 1]))
    facts = [ck.facts[f] for f in ck.beats[beat].facts_used if f in ck.facts]
    a, z = max(0, s0 - 2), min(len(rd.sent) - 1, s1 + 2)
    around = _letters(" ".join(w.text for w in rd.words[rd.sent[a][0]:rd.sent[min(z, s1 + 1)][1] + 1]))
    wide = _said(rd, a, z)
    if any(_GUESS.search(" ".join(w.text for w in rd.words[rd.sent[ck.sentence[f[2]]][0]:rd.sent[ck.sentence[f[2]]][1] + 1]))
           and "?" not in f[1] for f in found):
        return None, "the words give it as a guess"
    parts, numbers = [], []
    for role, text, lo, hi in found:
        part = _part_in_figures(text, own) if role in ("group", "mark") and not re.search(r"\d", text) else ""
        true, used, why = (part, [], "") if part else _true_figures(text, said, lo, facts)
        if why and (near := _true_figures(text, wide, lo, facts))[1] and not near[2]:  # spoken a sentence away: shown there
            true, used, why = near
            lo, hi = used[-1].lo, used[-1].hi
        if used and (last := max(used, key=lambda u: u.lo)).lo - lo > ANCHOR_WORDS:
            lo, hi = last.lo, last.hi  # never on screen seconds before it is spoken
        true = _letters(true)
        mine = 0 if role == "group" else -1  # '7 of 10': the part; '1990: 50': the amount
        if not why and used and role in ("bar", "point", "group") and any(vs and vs[mine].lo == used[mine].lo for vs in numbers):
            why = f"'{text}' takes the figure of another element"  # 'more than all others together' gives them no number
        if not why and (counted := _other_unit(true, used, wide)):
            why = f"'{true}': that number does not count {counted}"
        why = why or ck.label(true, around if role == "quote" else own, quoted=role == "quote")
        if not why and (far := ck.elsewhere(true, around, beat)):
            why = f"'{far}' is not what these sentences speak of"
        if not why and G._WORDS_OF_PART.search(true) and not set(re.findall(r"half|quarter|third", true.lower())) <= set(
                re.findall(r"half|quarter|third", own.lower())):
            why = f"'{true}' names a part nobody says"
        if not why and role in ("bar", "point") and (":" not in true or not used):
            why = f"'{text}' has no spoken figure"
        if not why and role in ("group", "mark") and not re.search(r":.*(%|\d\s+(?:of|in)\s+(?:every\s+)?\d|\?\s*$)", true):
            why = f"'{text}' is no part of a whole"
        if not why and role == "rest" and re.search(r"\d", true) and not ck.stems(re.sub(r"\d", " ", _QUALIFIED.sub("", true))):
            why = f"'{true}' does not say what is left"
        if not why and role == "many" and not (used and 1 < used[0].value <= 20 and re.match(r"[\d.]+\s", _QUALIFIED.sub(
                "", true[:_FIGURE.search(true).start()]) + true[_FIGURE.search(true).start():])):
            why = f"'{text}' does not say how many times"
        if not why and role in ("event", "date") and not re.search(r"\d", true):
            why = f"'{text}' has no date"
        if why:
            notes.append(why)
            continue
        parts.append((role, true, lo, max(hi, *(u.hi for u in used if lo <= u.lo <= hi + 8), hi) if used else hi))
        numbers.append(used)
    if [p[2] for p in parts] != sorted(p[2] for p in parts):
        if kind in ORDERED:
            return None, "its steps are not in spoken order"
        both = sorted(zip(parts, numbers), key=lambda x: x[0][2])
        parts, numbers = [x[0] for x in both], [x[1] for x in both]
    if layout == "share" and [p[0] for p in parts] in (["group", "rest"], ["rest", "group"]) and all(numbers):
        # the part named first is what the sentence is about; the other is what is left, and is not counted again
        left = _QUALIFIED.sub("", re.split(r":[^:]*\d", parts[1][1])[0].strip()).strip()
        parts = [("group", *parts[0][1:]), ("rest", left, *parts[1][2:])]
    if len(parts) > MOST.get(layout, 9):
        return None, f"{len(parts)} elements are too many"
    main = [p for p in parts if p[0] == roles[0] or layout in ("equals_card", "size_grid", "split_comparison", "shape_compare")]
    title = no_em_dash(str(item.get("heading") or "")).strip().rstrip(".:")
    if title:
        fixed, _u, why = _true_figures(title, said, found[0][2], facts)
        title = "" if why or ck.label(fixed, own) else fixed
    if layout == "table" and len(main) == 1 and re.search(r"\|.*\d", main[0][1]):  # one fact is a tile, not a table
        lab, val = (x.strip() for x in main[0][1].split("|", 1))
        layout, main = "fact_tile", [("value", val, *main[0][2:])]
        parts = [*main, ("label", lab, *main[0][2:])]
    if kind == "bar_chart" and len(main) == 1 and ":" in main[0][1] and not re.search(r"\d", main[0][1].split(":")[0]):
        lab, val = (x.strip() for x in main[0][1].split(":", 1))
        layout, main, stars = "fact_tile", [("value", val, *main[0][2:])], max(2, stars - 2)
        parts, title = [*main, ("label", f"{lab}: {title[:1].lower()}{title[1:]}" if title else lab, *main[0][2:])], ""
    if len(main) < LEAST.get(layout, 1):
        return None, f"only {len(main)} of its elements hold"
    if layout in ("equals_card", "size_grid", "split_comparison") and {p[0] for p in main} != set(roles):
        return None, "one side is missing"
    if kind == "line_chart" and len(parts) == 2:  # two dates are two bars
        kind, parts = "bar_chart", [("bar", *p[1:]) for p in parts]
        main = parts
    if layout == "chart":
        if len({us[-1].change for us in numbers if us}) > 1:
            return None, "a change beside a size"
        units = {u.unit for us in numbers for u in us[-1:] if u.unit}
        if len(units) > 1:
            if kind != "bar_chart" or len(parts) > MOST["table"] or units & (set(G._MEASURES) | G._GROUPS):
                return None, f"different measures in one chart ({', '.join(sorted(units))})"
            layout = "table"  # counts of different things stand side by side, without bars
            parts = main = [("row", " | ".join(x.strip() for x in p[1].split(":", 1)), *p[2:]) for p in parts]
    if layout == "chart":
        if kind == "line_chart" and len(parts) < 3:
            return None, "a line needs three dates"
        unit = next(iter(units), "")
        shown = " ".join([title, *[p[1] for p in parts]]).lower()
        if unit not in ("", "percent", "dollars") and unit not in shown:
            title = f"{title}, {unit}" if title and len(title.split()) < 5 else unit.capitalize()
    if kind == "cause" and not _CAUSAL.search(" ".join(w.text for w in rd.words[rd.sent[s0][0]:found[-1][3] + 1])):
        return None, "the script states no cause"
    if layout == "table" and any(("|" in p[1]) != ("|" in parts[0][1]) for p in parts):
        return None, "rows of different forms"
    label = next((p for p in parts if p[0] == "label"), None)
    if layout in ("fact_tile", "number_over_footage", "chart") and (counted := _other_unit(
            " ".join([title, *[p[1] for p in parts]]), [v for us in numbers for v in us], wide)):
        return None, f"its number does not count {counted}"
    if layout == "fact_tile" and label and re.search(r"\d", label[1]) and not re.search(r"\d", main[0][1]):
        parts = [("value", *label[1:]), ("label", *main[0][1:])]  # the figure is what a tile shows large
        parts.sort(key=lambda p: p[2])
        main = [p for p in parts if p[0] == "value"]
        numbers = [[1]]
    if layout in ("fact_tile", "number_over_footage") and not label and re.search(r"\d", main[0][1]):
        counts = I.norm_tokens(re.sub(r"\d[\d,.]*", " ", _QUALIFIED.sub("", _FIGURE.sub(" ", main[0][1]))))[-1:]
        unit = next((v.unit for us in numbers for v in us if v.unit and v.lo <= main[0][3] and v.hi >= main[0][2]), "")
        if not counts and unit not in ("", "percent", "dollars"):  # the figure alone: with what it counts, as spoken
            counts, value = [unit], (main[0][0], f"{main[0][1]} {unit}", *main[0][2:])
            parts, main = [value if p is main[0] or p == main[0] else p for p in parts], [value]
        if title:
            label = ("label", title, *main[0][2:])
            parts, title = [*parts, label], ""
        elif not counts or counts[0] in {*G._MEASURES, *I.TIME_UNITS} - _WHO:  # '58 villages' says of what
            return None, f"'{main[0][1]}' does not say of what"
    if layout in ("fact_tile", "number_over_footage") and not label and re.fullmatch(
            r"[\d,.]+", _QUALIFIED.sub("", re.sub(r"[\d,.]+$", "", main[0][1])) + "0") and not re.fullmatch(r"\d{4}", main[0][1]):
        return None, f"'{main[0][1]}' does not say what it counts"
    if layout == "shape_compare":
        ends = {p[0]: p[1] for p in parts}
        if not (ends.get("base") and ends.get("over") and G.larger(ends["base"], ends["over"])):
            return None, "no outline of both"
        if G.larger(ends["base"], ends["over"]) == ends["over"]:
            parts = [({"base": "over", "over": "base"}.get(p[0], p[0]), *p[1:]) for p in parts]
    unequal = re.search(r"\b(more|fewer|less|\w+er)\b(?: \w+)? than (?!\d|half)", " ".join(I.spelled_to_digits(own).lower().split()))
    if layout == "equals_card" and unequal and not any(unequal.group(1) in p[1].lower().split() for p in main):
        return None, "the words say one is more than the other"
    than = next((p for p in main if re.match(r"(more|fewer|less|\w+er) than\b(?! \d)", p[1], re.I)), None)
    if layout == "equals_card" and than and len(main) == 2:  # more or less than a thing is no equation
        other = next(p for p in main if p is not than)
        layout, main = "fact_tile", [("value", *than[1:])]
        parts, label = sorted([*main, ("label", *other[1:])], key=lambda p: p[2]), ("label", *other[1:])
    if layout == "equals_card" and re.search(r"\b(twice|times)\b", own.lower()):
        return None, "the words say one is several times the other"
    ahead = {G.bare(w.text) for p in main[1:] for w in rd.words[max(0, p[2] - 3):p[2]]}
    if layout == "equals_card" and not _EQUAL.search(own) and not ahead & {"is", "are", "was", "were"}:
        return None, "the words do not say they are equal"
    if layout == "fact_tile" and len(main[0][1].split()) > TILE_WORDS:
        return None, f"'{main[0][1]}' is too long for a tile"
    if layout in ("fact_tile", "number_over_footage") and not label and re.match(r"(one|two|three|four|five|six|seven|eight|nine|ten)\b", main[0][1], re.I):
        return None, f"'{main[0][1]}' does not say of what"
    if layout == "fact_tile" and not numbers[0] and not set(I.norm_tokens(main[0][1])) <= set(I.norm_tokens(own)) | set(I.STOP):
        return None, "the term is not spoken"
    if layout == "name_card" and not any(set(I.norm_tokens(n[2])) & set(I.norm_tokens(main[0][1])) for s in range(a, z + 1)
                                         for n in rd.names[s]):
        return None, f"'{main[0][1]}' is no name"
    if layout == "name_card":
        name = I.norm_tokens(main[0][1])[-1:]
        if any(I.norm_tokens(w.text)[:1] == name for w in rd.words[:max(0, rd.sent[s0][0])]):
            return None, "the person was named before"
    if layout == "name_card" and not any(I.name_in(main[0][1], " ".join([i.intent, *i.must_show])) for i in ck.ideas if i.beat_id == beat):
        return None, "no picture of that person is planned"
    if layout == "document_focus":
        parts = [("document", "", *parts[0][2:]), *parts]
    return _graphic(LayoutKind(layout), parts, title, item, stars, rd), ""


def _graphic(kind: LayoutKind, parts: list[tuple[str, str, int, int]], title: str, item: dict[str, Any], stars: int,
             rd: G._Reader) -> G.Graphic:
    def capital(role: str, t: str) -> str:
        return t if role == "quote" else t[:1].upper() + t[1:]

    texts = [t.lower() for _r, t, _a, _b in parts if t]
    key = f"n:{texts[0]}" if kind in (LayoutKind.fact_tile, LayoutKind.number_over_footage) else f"{kind.value}:{'/'.join(texts)}"
    g = rd.graphic(kind, [(r, capital(r, t), a, b) for r, t, a, b in parts], WORTH[stars], key, title=capital("", title))
    if kind in PICTURED:
        g.spec.presentation = "full"
    if kind == LayoutKind.document_focus:
        g.spec.purpose = "evidence"
    return _marked(g, item, stars)


def _marked(g: G.Graphic, item: dict[str, Any], stars: int) -> G.Graphic:
    g.beat_id = str(item["beat"])
    g.stars, g.purpose = stars, str(item.get("purpose") or "")[:60]
    g.wish = str(item.get("presentation") or "")
    g.asks = any(e.text.rstrip().endswith("?") for e in g.spec.elements)
    g.answers, g.motif = str(item.get("answers_beat") or ""), str(item.get("motif") or "").strip().lower()
    return g


def _located(names: Sequence[str], inside: dict[str, str], ck: _Checker) -> dict[str, Any]:
    """Which place of its name each one is: the one in the state or country the script says after it, the one in the
    seat's "in" when the script bears that out, the well known one, or the one beside the map's other places. A name
    left open is not in the answer."""
    from ..mg import geo
    told = " ".join(b.text for b in ck.beats.values())
    spoken = f" {' '.join(I.norm_tokens(told))} "
    got: dict[str, Any] = {}
    for name in names:
        town, _comma, region = (x.strip() for x in name.partition(","))
        after = [" ".join(m.group(1).split()[:n]) for m in re.finditer(
            rf"\b{re.escape(town)},? (?:in )?((?:[A-Z][\w'-]*[ ]?){{1,3}})", told) for n in (3, 2, 1)]
        hit = next((h for r in (region, *after) if r and (h := geo.homonym(town, r)) is not None), None)
        region = inside.get(name, "")
        if hit is None and region and (h := geo.homonym(town, region)) is not None:
            box = geo.region_bbox(region) or geo.country_bbox(region)
            others = [p for n, p in ck.places.items() if n != town]
            if f" {' '.join(I.norm_tokens(region))} " in spoken or any(
                    box[0] - 3 <= p.lat <= box[2] + 3 and box[1] - 3 <= p.lon <= box[3] + 3 for p in others):
                hit = h
        hit = hit or geo.best_known(name)
        if hit is not None:
            got[name] = hit
    settled = list(got.values())
    for name in names:
        if name not in got and (hit := geo.beside(name, settled)) is not None:
            got[name] = hit
    return got


def _place_graphic(item: dict[str, Any], found: list[tuple[str, str, int, int]], ck: _Checker, rd: G._Reader,
                   spans: dict[str, tuple[float, float]], stars: int) -> tuple[Optional[G.Graphic], str]:
    """A map from the names the model gives: coordinates, routes and distances come from the checked geography."""
    from ..mg import geo
    from .seat import verify_map
    beat = str(item["beat"])
    places = [(t, lo) for r, t, lo, _hi in found if r == "place"]
    routes = []
    for _r, t, lo, _hi in [f for f in found if f[0] == "route"]:
        m = re.fullmatch(r"(.+?) to (.+?)(?: by (\w+))?", t)
        if m and all(set(I.norm_tokens(x)) <= {t for p, _l in places for t in I.norm_tokens(p)} for x in m.group(1, 2)):
            ends = [next(p for p, _l in places if set(I.norm_tokens(x)) <= set(I.norm_tokens(p))) for x in m.group(1, 2)
                    if any(set(I.norm_tokens(x)) <= set(I.norm_tokens(p)) for p, _l in places)]
            if len(ends) == 2:
                routes.append({"from_place": ends[0], "to_place": ends[1], "via": m.group(3) or ""})
    names = [p for p, _lo in places] + [r[k] for r in routes for k in ("from_place", "to_place")]
    unknown = [n for n in names if not set(I.norm_tokens(n)) <= ck.vocabulary]
    if unknown:
        return None, f"'{unknown[0]}' is not in the script"
    inside = {str(e.get("text") or "").strip(): str(e.get("in") or "") for e in item["elements"]}
    hits = _located(list(dict.fromkeys(names)), inside, ck)
    routes = [r for r in routes if r["from_place"] in hits and r["to_place"] in hits]
    spec = verify_map(MotionSpec(kind=MotionKind.map, duration=6.0, payload={
        "markers": [{"place": p, "label": p, "hit": hits[p]} for p, _lo in places if p in hits], "routes": routes[:1]}), ck.beats[beat].text)
    marks = spec.payload.get("markers") if spec is not None else []
    lost = [n for n in dict.fromkeys(names) if n.lower() not in {str(m.get("label") or "").lower() for m in marks}]
    if not marks or lost and len(marks) < 2:
        shared = [n for n in lost if len(geo.candidates(n)) > 1]
        if shared:
            return None, f"several places are called {shared[0]}: give the state or country of this one in \"in\""
        return None, f"not known on the map: {', '.join(lost)}"
    lo, hi = found[0][2], found[0][3]
    idea = VisualIdea(beat_id=beat, family="footage", intent="map", anchor=rd.say(lo, hi), overlay=spec)
    got = G.map_graphics(rd, [idea], spans)
    if not got:
        return None, "the map would leave out a place its words name"
    g = got[0]
    joined = any(e.role == "route" for e in g.spec.elements)
    g.worth = WORTH[stars] - 0.8 * (not joined) if len(marks) > 1 else min(WORTH[stars], 2.6)
    return _marked(g, item, stars), ""


def plain_form(g: G.Graphic) -> bool:
    """Turn a layout that needs a picture into the nearest panel that needs none, with the same texts and anchors
    (the contract's own list). False when it cannot say the same thing that way."""
    els = [e for e in g.spec.elements if e.text]
    kind = g.spec.kind
    if kind == LayoutKind.split_comparison and not all(re.search(r"\d", e.text) for e in els):
        return False
    if kind in (LayoutKind.split_comparison, LayoutKind.list_slideshow):
        new, els = LayoutKind.table, [LayoutElement(role="row", text=e.text, anchor=e.anchor) for e in els]
    else:
        if kind == LayoutKind.document_focus:
            els = sorted([e for e in els if e.role != "document"], key=lambda e: e.role != "quote")
            if len(els[0].text.split()) > 4:
                return False
        roles = ("value", "label")
        if len(els) == 2 and re.search(r"\d", els[1].text) and not re.search(r"\d", els[0].text):
            roles = ("label", "value")  # the figure is what a tile shows large
        new, els = LayoutKind.fact_tile, [LayoutElement(role=r, text=e.text, anchor=e.anchor) for r, e in zip(roles, els)]
    g.spec = LayoutSpec(kind=new, elements=els, title=g.spec.title if new == LayoutKind.table else "", presentation="panel")
    return True
