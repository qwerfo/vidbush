"""The graphics a script asks for, as designed layouts over the shots' own pictures.

plan_graphics() reads the narration and the plan's own map ideas and writes LayoutSpecs (vidbush/mg/layouts):
a number with its unit, two counts side by side, a comparison as bars, a date on the film's timeline, a list, a
map with its route. All of them are panels over the picture: they need nothing sourced, so they are complete at
planning time. Kinds built from chosen pictures (split comparison, name card, slideshow, number over darkened
footage) belong to the stages that choose the pictures.

Every number on screen is spoken: it is read from the words by quantities(), or proposed by the director seat and
checked against them (propose.py). Every element is anchored on the exact words it belongs to.

choose() keeps the set of graphics that serves the film best: how much is shown follows how much data each passage
holds, a long silence in a passage rich in facts costs, and so do crowding and repeated kinds.
A short graphic is a stretch of time no cut may enter (placing.place_pictures holds) and lives on the shot that covers
it; a long one goes on over the cuts (LayoutSpec.run), which then only keep clear of its entrances.
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional, Sequence

from pydantic import BaseModel, Field

from ..models import (LayoutElement, LayoutKind, LayoutSpec, MotionKind, MotionSpec, Narration,
                      Research, Script, Shot, ShotType, VisualIdea, Word)
from ..plan import numbers as N
from . import ideas as I
from .rules import PLAIN

LEAD_S = 0.3  # a graphic enters this long before its first word
WHOLE_S = 3.7  # Adam: whole for at least 3 s. The last part needs about 0.5 s from its words to be drawn
ROUTE_S = 1.7  # a route is drawn for about a second, so its words last at least this long: whole for 3 s after it
AFTER_S = 2.5  # it leaves this long after its last words (the renderer's own hold)
MOVE_S = 5.8  # a panel that changes size stays at least this long
GAP_S = 3.0  # seconds of plain picture between two graphics, at the least
AIR_S = 5.0  # and what it should be: less costs
FULL_GAP_S = 4.0  # after one that filled the frame
SPAN_MAX_S = 6.5  # first to last word of one graphic held by one shot
ONE_SHOT_S = 7.0  # a panel on screen longer than this may go on over the cuts
RUN_STEP_S = 5.0  # what one shot under it lasts
RUN_MAX_S, RUN_SHOTS = 24.0, 4  # the longest stretch and the most shots one graphic goes on over
STEP_MAX_S = 14.0  # between two entrances of one graphic: later the viewer has left it
KEEP_BEFORE_S, KEEP_AFTER_S = 0.45, 0.95  # no cut this close to an entrance (placing may enter a hold by 0.15 s)
KNOWN_S = 40.0  # a place named this long ago is still known
MAP_NEAR_S = 10.0  # the names of one map lie this close together
SAME_MAP_S = 180.0  # the same map may come back after this
PANEL_ROWS = 3  # a table over the picture holds this many, readable on a phone
SMALL = 100  # a count below this says nothing on screen unless a label says what it is

_EDGE = "\"'“”‘’()[]"
_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_PARTS = {"half": 0.5, "quarter": 0.25}
_MONTHS = ("january february march april may june july august september october november december").split()
_SEASONS = {"spring", "summer", "autumn", "fall", "winter"}
_ORDINALS = {w: i + 1 for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
    "sixteenth seventeenth eighteenth nineteenth twentieth".split())}
_ORDINALS |= {f"twenty-{w}": 20 + _ORDINALS[w] for w in "first second third fourth fifth sixth seventh eighth ninth".split()}
_ORDINALS |= {"thirtieth": 30, "thirty-first": 31}
_MEASURES = {"miles": 1.2, "mile": 1.2, "kilometers": 1.2, "kilometres": 1.2, "feet": 1.1, "meters": 1.1, "metres": 1.1,
             "yards": 1.1, "acres": 1.2, "tons": 1.2, "tonnes": 1.2, "pounds": 1.0, "gallons": 1.2, "barrels": 1.2,
             "inches": 0.8, "degrees": 1.0, "dollars": 1.4, "percent": 1.4, "people": 1.2, "men": 1.1, "women": 1.1,
             "children": 1.1, "soldiers": 1.2}
_IRREGULAR = {"people", "men", "women", "children", "feet", "aircraft", "percent", "fish", "sheep", "troops", "crew"}
_NOT_NOUNS = {"times", "others", "ones", "this", "is", "was", "has", "does", "always", "across", "less", "unless",
              "perhaps", "as", "us", "its", "his", "various", "previous", "famous", "enormous", "besides", "towards"}
_MODIFIER_SKIP = {"more", "other", "whole", "straight", "or", "so", "different", "own", "full", "solid", "long"}
_HEDGE_UP = {"over", "least"}  # "more than" is read as a pair
_HEDGES = {"about", "around", "nearly", "almost", "roughly", "some", "perhaps", "just", "only", "maybe", "approximately",
           "close", "up", "at", "than", "more", "fewer", "less", "under", "over", "least", "to", "of", "nearby"}
_ROUGHLY = {"about", "around", "nearly", "almost", "roughly", "perhaps", "approximately"}  # said before a number, shown with it
_DIMENSIONS = {"high", "tall", "long", "wide", "deep", "thick", "apart", "across", "away", "around"}
_THINGS = {"road", "ice", "ridge", "wall", "hose", "trail", "route", "park", "ship", "highway", "track", "field"}
_AFTER = {"off", "over", "out", "into", "to", "for", "at", "across", "inside", "from", "under", "apiece", "each", "aboard"}
_GROUPS = {"divisions", "battalions", "companies", "regiments", "brigades", "squadrons", "fleets", "teams", "crews",
           "families", "armies", "units", "groups", "corps"}  # many in one: never set against a count of single things
_FATES = {"lost", "killed", "captured", "destroyed", "saved", "rescued", "raised", "sank", "sunk", "wounded"}
_CHANGED = {"shrunk", "shrank", "fell", "fallen", "dropped", "cut", "reduced", "declined", "plunged", "sank", "slid",  # past
            "grew", "grown", "rose", "risen", "climbed", "jumped", "soared", "swelled", "increased"}  # only: 'grows from 2 to 4' is a range
_RATES = {"day", "week", "month", "year", "hour", "minute", "night"}
_DETERMINERS = {"a", "an", "the", "its", "his", "her", "their", "one", "this", "that"}
_LIST_OPENS = {"with", "from", "of", "between", "like", "into", "for", "grow", "sell", "make"}  # a list of things follows
_BE_VERBS = I.CLAUSE_VERBS | I._VERBS
_VIAS = (("rail", ("train", "railroad", "railway", "rail")), ("trail", ("sled", "trail", "mushers", "foot", "horseback")),
         ("air", ("flown", "fly", "flew", "plane", "planes", "flight", "airlift")),
         ("sea", ("ship", "ships", "sail", "sailed", "barge", "tanker", "ferry", "destroyers", "channel", "convoy")),
         ("river", ("river", "steamboat", "upriver", "downriver")),
         ("road", ("road", "highway", "truck", "trucked", "drive", "drove", "bus")))


class Quantity(BaseModel):
    """A number spoken with what it counts: words[lo..hi] cover the number and its unit."""

    lo: int
    hi: int  # last word, the unit included
    num_hi: int  # last word of the number alone
    value: float
    unit: str = ""  # "miles", "French soldiers", "percent"; "" when nothing counted follows
    more: str = ""  # "+" for "more than", "under " for "fewer than", "up to "
    tail: str = ""  # "high", "apart"
    named: bool = False  # part of a name ('Land of Ten Thousand Lakes'): compared, never shown alone

    @property
    def number(self) -> str:
        v = abs(self.value)
        if self.value < 0:
            return "-" + self.model_copy(update={"value": v}).number
        if v >= 1e6 and v / 1e6 == round(v / 1e6, 2):
            big = f"{v / 1e9:g} billion" if v >= 1e9 else f"{v / 1e6:g} million"
            return big + ("" if self.more != "+" else "+")
        return (f"{v:,.0f}" if v == int(v) else f"{v:,.2f}".rstrip("0")) + ("+" if self.more == "+" else "")

    def text(self) -> str:
        if self.unit == "percent":
            body = f"{self.number}%"
        elif self.unit == "dollars":
            body = f"${self.number}"
        else:
            body = f"{self.number} {self.unit} {self.tail}".strip()
        return (self.more.capitalize() if self.more != "+" else "") + body


class Graphic(BaseModel):
    """One designed layout and when it is on screen."""

    spec: LayoutSpec
    first: float  # its first word starts
    last: float  # its last words start
    last_end: float
    worth: float
    key: str = ""  # what it says: the same thing is said once
    beat_id: str = ""
    move: bool = False  # it changes size on screen
    until: float = 1e9  # it must be gone by then (a scene cut)
    cues: list[float] = Field(default_factory=list)  # when each element's words start
    # what the proposing seat says of it (propose.py); a graphic read by code has none of these
    stars: int = 0  # its worth, 1 to 5
    purpose: str = ""
    wish: str = ""  # the presentation asked for
    asks: bool = False  # it puts a question a later one answers
    answers: str = ""  # the beat whose question it answers
    motif: str = ""  # a construction that returns keeps its form

    @property
    def on(self) -> float:
        return self.first - LEAD_S

    @property
    def off(self) -> float:
        need = max(self.last + WHOLE_S, self.last_end + AFTER_S, self.on + MOVE_S if self.move else 0.0)
        return min(need, self.until)


# ---------------------------------------------------------------- reading the words

def bare(word: str) -> str:
    return re.sub(r"['’]s$", "", word.strip().strip(_EDGE).rstrip(".,;:!?").strip(_EDGE)).lower()


def _stops(word: str) -> bool:
    """A pause after this word ends the phrase."""
    return bool(re.search(r"[.,;:!?][\"'”’)]*$", word.strip()))


def sentence_spans(words: Sequence[Word]) -> list[tuple[int, int]]:
    """(first, last) word index of every sentence; a beat change ends one too."""
    out, a = [], 0
    for k, w in enumerate(words):
        if k + 1 == len(words) or re.search(r"[.!?][\"'”’)]*$", w.text) or words[k + 1].beat_id != w.beat_id:
            out.append((a, k))
            a = k + 1
    return out


def _numbers(toks: list[str]) -> list[tuple[int, int, float, str]]:
    """plan.numbers.spoken_numbers with the forms a count is also said in: 'a hundred seventy' (170), 'one point
    three million', 'two and a half', 'half a million'. (first, last, value, digits as read)."""
    low = [bare(t) for t in toks]
    read = [("one" + t[1:] if low[i] == "a" and i + 1 < len(low) and low[i + 1].split("-")[0] in _SCALES else t)
            for i, t in enumerate(toks)]
    out: list[tuple[int, int, float, str]] = []
    for a, b, digits in N.spoken_numbers(read):
        v = float(digits)
        if b + 1 < len(low) and low[b + 1] in _SCALES and "." in digits and not _stops(toks[b]):
            v, b = v * _SCALES[low[b + 1]], b + 1
        if low[b + 1:b + 4] == ["and", "a", "half"] and not _stops(toks[b]):
            v, b = v + 0.5, b + 3
        k = a - 1  # 'half a million', 'a quarter of a million': the part multiplies
        while k >= 0 and low[k] in ("of", "a") and a - k <= 2:
            k -= 1
        if k >= 0 and low[a] == "a" and low[k] in _PARTS and not _stops(toks[k]):
            v, a = v * _PARTS[low[k]], k - (1 if k and low[k - 1] == "a" else 0)
        elif k >= 0 and low[a] == "a" and k < a - 1 and low[k] not in _HEDGES:
            continue  # 'a third of a million': the count itself is never said
        if a and low[a - 1] in ("minus", "negative") or toks[a].lstrip(_EDGE)[:1] in "-\u2212":
            v = -v  # 'minus sixty degrees'
        out.append((a, b, v, digits))
    return out


def _is_year(toks: list[str], a: int, b: int, value: float) -> bool:
    before = bare(toks[a - 1]) if a else ""
    return 1000 <= value <= 2099 and value == int(value) and (
        before in {"in", "of", "since", "by", "until", "from", "late", "early", *_MONTHS, *_SEASONS}
        or bool(re.fullmatch(r"\d{4}", bare(toks[a]))) or (b > a and _said_as_pairs(toks[a:b + 1])))


def _said_as_pairs(toks: list[str]) -> bool:
    return not any(p in _SCALES for t in toks for p in bare(t).split("-"))


def _unit(toks: list[str], k: int) -> tuple[str, int]:
    """(unit, its last index) from the words after a number: at most two describing words and a plural noun."""
    got: list[str] = []
    for j in range(k, min(len(toks), k + 4)):
        w = bare(toks[j])
        if not w or w in I.STOP or w in _BE_VERBS or w in _MODIFIER_SKIP or w in _NOT_NOUNS or w in _HEDGES:
            if w in _MODIFIER_SKIP and not got:
                continue  # "seventy more men"
            break
        got.append(toks[j].strip(_EDGE).rstrip(".,;:!?"))
        if w in _IRREGULAR or w in _MEASURES or (w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3
                                                 and "'" not in toks[j] and "’" not in toks[j]):
            return " ".join(got), j
        if _stops(toks[j]):
            break
    return "", k - 1


def quantities(words: Sequence[Word], a: int, b: int) -> list[Quantity]:
    """The counted things of the sentence words[a..b], in spoken order. Years, clock times, ages, numbers inside
    a name ('Interstate Ten') and fractions ('one in five') are not counts."""
    toks = [w.text for w in words[a:b + 1]]
    out = []
    for lo, hi, value, _digits in _numbers(toks):
        named = lo > 0 and toks[lo - 1].strip(_EDGE)[:1].isupper() and lo > 1 and not _stops(toks[lo - 1])
        if named and bare(toks[lo - 1]) not in I.STOP:
            continue
        unit, end = _unit(toks, hi + 1) if not _stops(toks[hi]) else ("", hi)
        if _is_year(toks, lo, hi, value) and not unit:
            continue
        if unit and end + 1 < len(toks) and bare(toks[end + 1]) in ("old", "in"):
            unit = "" if bare(toks[end + 1]) == "old" else unit
            if not unit:
                continue
        if end + 1 < len(toks) and bare(toks[end + 1]) == "in" and value == 1:
            continue
        near = [bare(t) for t in toks[max(0, lo - 3):lo]]
        no = near[-3:-2] in (["no"], ["not"], ["never"])  # 'no more than fifty': at most
        if "by" in near and near[near.index("by") + 1:] in ([], ["about"], ["around"], ["nearly"]):
            continue  # 'the longest by two hundred miles': a difference, not a size
        more = ""
        if near[-1:] and near[-1] in _HEDGE_UP or near[-2:] == ["more", "than"]:
            more = "at most " if no and near[-1] == "than" else "+"
        elif near[-1:] == ["under"] or near[-2:] in (["fewer", "than"], ["less", "than"]):
            more = "at least " if no and near[-1] == "than" else "under "
        elif near[-2:] == ["up", "to"]:
            more = "up to "
        end, tail = max(end, hi), ""
        if unit.lower() in _MEASURES and end + 1 < len(toks) and bare(toks[end + 1]) in _DIMENSIONS and not _stops(toks[end]):
            end, tail = end + 1, bare(toks[end + 1])
        if (unit and unit.lower() not in _MEASURES and end + 2 < len(toks) and bare(toks[end + 1]) == "and" and not tail
                and not _stops(toks[end]) and (second := _unit(toks, end + 2))[1] == end + 2):
            unit, end = f"{unit} and {second[0]}", end + 2  # 'four hundred bottles and jars'
        out.append(Quantity(lo=a + lo, hi=a + end, num_hi=a + hi, value=value, unit=unit, more=more, tail=tail,
                            named=lo > 0 and not _stops(toks[lo - 1]) and toks[lo].strip(_EDGE)[:1].isupper()))
    return out


def names(words: Sequence[Word], a: int, b: int) -> list[tuple[int, int, str]]:
    """(first, last, name) of the capitalised names in words[a..b]; the first word of a sentence counts when it
    is no everyday word."""
    out, k = [], a
    while k <= b:
        t = words[k].text.strip(_EDGE)
        low = bare(t)
        opens = k == a or bool(re.search(r"[.!?][\"'”’)]*$", words[k - 1].text))
        if t[:1].isupper() and low not in I.STOP | _BE_VERBS | _HEDGES and low not in _MONTHS and not (
                opens and (low in I.CONCRETE or low.endswith(("ing", "ly", "ed")) or not _known(low, words, k))):
            e = k
            while e < b and not _stops(words[e].text) and not words[e].text.endswith(("'s", "’s")) and (
                    words[e + 1].text.strip(_EDGE)[:1].isupper()):
                e += 1
            name = " ".join(w.text.strip(_EDGE).rstrip(".,;:!?") for w in words[k:e + 1])
            name = re.sub(r"\b(?:[A-Z]-)+[A-Z]\b", lambda m: m.group().replace("-", ""), name)  # R-A-F is said, RAF is read
            out.append((k, e, re.sub(r"['’]s$", "", name)))
            k = e
        k += 1
    return out


def _known(low: str, words: Sequence[Word], k: int) -> bool:
    """A sentence's first word is a name when a place carries it, or the script writes it with a capital inside a
    sentence too."""
    from ..mg import geo
    if low not in I.CONCRETE and (geo.lookup(low.capitalize()) or geo.region_name(low.capitalize())):
        return True
    return any(bare(w.text) == low and w.text.strip(_EDGE)[:1].isupper() and j and not re.search(r"[.!?]", words[j - 1].text)
               for j, w in enumerate(words) if j != k)


def phrase_before(words: Sequence[Word], a: int, k: int) -> str:
    """The thing measured just before word k: 'an ice road three hundred miles' gives 'Ice road', 'its shoreline
    at about' gives 'Shoreline'; '' when a verb or nothing concrete stands there."""
    j = k - 1
    while j >= a and bare(words[j].text) in _HEDGES:
        j -= 1
    got: list[str] = []
    while j >= a and len(got) < 5:
        w = words[j].text
        low = bare(w)
        if got and _stops(w):
            break
        if low == "of" and got:
            got.insert(0, "of")
        elif low in _DETERMINERS or w.strip(_EDGE).endswith(("'s", "’s")):
            got.insert(0, w.strip(_EDGE)) if low not in _DETERMINERS else None
            j = a - 1  # the phrase is complete
            break
        elif low in I.STOP | _BE_VERBS | _HEDGES or low.endswith(("ed", "ly")) or re.split(r"['’]", low)[0] in I.STOP:
            return ""  # 'they sit on islands about seventy miles apart': the islands are not what is measured
        else:
            got.insert(0, w.strip(_EDGE).rstrip(".,;:!?"))
        j -= 1

    def thing(w: str) -> bool:
        return w.lower() in I.CONCRETE or w.lower().endswith("line") or w.lower() in _THINGS

    if len(got) > 1 and not thing(got[-1]) and thing(got[-2]):
        got.pop()  # 'coastline runs'
    if not got or not thing(got[-1]) or got[0] == "of":
        return ""
    return _label(" ".join(got))


def phrase_after(words: Sequence[Word], k: int, b: int) -> str:
    """What a measure is of: 'three hundred miles of sea ice' gives 'Sea ice', 'eighty-two percent of the
    state's communities' gives 'The state's communities'."""
    if k + 1 > b or bare(words[k + 1].text) != "of" or _stops(words[k].text):
        return ""
    got: list[str] = []
    for w in words[k + 2:min(b + 1, k + 7)]:
        low = bare(w.text)
        if low in _BE_VERBS or low.endswith("n't") or (low in I.STOP and got[1:]) or (low in I.STOP and got and low not in ("the", "a", "an")):
            break
        got.append(w.text.strip(_EDGE).rstrip(".,;:!?"))
        if _stops(w.text):
            break
    while got and got[-1].lower() in I.STOP:
        got.pop()
    return _label(" ".join(got)) if len(got) <= 4 else ""


def share_of(words: Sequence[Word], k: int, b: int) -> tuple[str, int]:
    """What a percentage says of its whole: 'eighty-two percent of the state's communities aren't served by
    roads' gives 'Not served by roads', with its last word; ('', k) when nothing that short follows."""
    for j in range(k + 1, min(b, k + 8)):
        low = bare(words[j].text)
        if low in ("are", "is", "were", "was") or low.endswith("n't"):
            rest, end = [], j
            for w in words[j + 1:b + 1]:
                end += 1
                rest.append(w.text.strip(_EDGE).rstrip(".,;:!?"))
                if _stops(w.text):
                    break
            if 1 <= len(rest) <= 4:
                return _label(("not " if low.endswith("n't") else "") + " ".join(rest)), end
            return "", k
    return "", k


def count_of(words: Sequence[Word], k: int, b: int) -> tuple[str, int]:
    """What a count says of its things, in the words right after it: 'men were back in England' gives 'Back in
    England', 'aircraft over Dunkirk' gives 'Over Dunkirk', with its last word; ('', k) when nothing that short
    ends there."""
    if k + 1 > b or _stops(words[k].text):
        return "", k
    if bare(words[k + 1].text) in ("are", "were"):
        return share_of(words, k, b)
    if bare(words[k + 1].text) not in _AFTER:
        return "", k
    for j in range(k + 1, min(b, k + 5) + 1):
        if j > k + 1 and bare(words[j].text) in _BE_VERBS:
            break
        if _stops(words[j].text):
            return _label(" ".join(w.text.strip(_EDGE).rstrip(".,;:!?") for w in words[k + 1:j + 1])), j
    return "", k


def fate_of(words: Sequence[Word], a: int, lo: int) -> str:
    """'lost' for 'The air force lost around a hundred aircraft': without it the number says the opposite. Only what
    happened: 'might rescue', 'never lost' and 'had not saved' give ''."""
    j = lo - 1
    while j >= a and bare(words[j].text) in _HEDGES:
        j -= 1
    w = bare(words[j].text) if j >= a else ""
    before = {bare(x.text) for x in words[max(a, j - 3):j]}
    if w not in _FATES or before & {"never", "not", "nearly", "almost"} or any(x.endswith("n't") for x in before):
        return ""
    return "sunk" if w == "sank" else w


def rate_of(words: Sequence[Word], k: int, b: int) -> str:
    """'a day' when the words within reach after k say 'in a single day', 'every day' or 'a day'."""
    low = [bare(w.text) for w in words[k + 1:min(b, k + 7) + 1]]
    for j, w in enumerate(low):
        if w in _RATES and j and (low[j - 1] in ("a", "an", "each", "every", "per") or low[j - 2:j] in (["a", "single"], ["one", "single"])):
            return f"{'an' if w == 'hour' else 'a'} {w}"
    return ""


def _label(text: str) -> str:
    """A short label with a capital; '' for anything longer or anything that reads as a clause."""
    t = re.sub(r"^(?:the|a|an|its|his|her|their)\s+", "", text.strip(), flags=re.I)
    if not t or I.screen_text_kind(t) in ("clause", "number"):
        return ""
    return t[:1].upper() + t[1:]


# ---------------------------------------------------------------- one builder per kind

class _Reader:
    """The narration as sentences with their numbers and names, and helpers to anchor an element on its words."""

    def __init__(self, narration: Narration, ideas: Sequence[VisualIdea] = ()) -> None:
        """ideas: what the plan wrote; a name is shown only as the plan or the gazetteer spells it, since a script
        for a voice may respell one ('Leel' for Lille)."""
        self.words, self.ideas = narration.words, list(ideas)
        self.sent = sentence_spans(self.words)
        self.quant = [quantities(self.words, a, b) for a, b in self.sent]
        self.names = [names(self.words, a, b) for a, b in self.sent]
        self.lower = I.STOP | {bare(w.text) for w in self.words if w.text.strip(_EDGE)[:1].islower()}
        self.places = {str(m.get("label") or "").lower() for i in ideas for sp in (i.overlay, i.motion) if sp is not None
                       for m in sp.payload.get("markers") or []}
        self.plan_text = " " + " ".join(I.norm_tokens(" ".join(
            [x for i in ideas for x in (i.intent, *i.must_show)]
            + [str(m.get("label") or "") for i in ideas for sp in (i.overlay, i.motion) if sp is not None
               for m in sp.payload.get("markers") or []]))) + " "

    def spelled(self, text: str) -> str:
        """text, or '' when it holds a capitalised word nobody but the voice script writes that way."""
        from ..mg import geo
        if text.lower() in self.places or geo.lookup(text) is not None:
            return text
        caps = [re.sub(r"['’]s$", "", w) for w in re.findall(r"[^\W\d_][\w'’-]*", text)]
        caps = [w for k, w in enumerate(caps) if w[:1].isupper() and (k or w.lower() not in I.CONCRETE | _THINGS)]
        odd = [w for w in caps if f" {' '.join(I.norm_tokens(w))} " not in self.plan_text and geo.lookup(w) is None
               and w.lower() not in self.lower]
        return "" if 2 * len(odd) > len(caps) else text

    def say(self, lo: int, hi: int) -> str:
        """The exact words lo..hi, lengthened until nobody could take them for other words near them."""
        def text(a: int, b: int) -> str:
            return " ".join(w.text for w in self.words[a:b + 1])

        def count(a: int, b: int) -> int:
            want = I.norm_tokens(text(a, b))
            seq = [t for w in self.words[max(0, lo - 60):hi + 60] for t in I.norm_tokens(w.text)]
            return sum(seq[k:k + len(want)] == want for k in range(len(seq) - len(want) + 1))

        while count(lo, hi) > 1 and hi + 1 < len(self.words) and not _stops(self.words[hi].text) and hi - lo < 8:
            hi += 1
        return text(lo, hi)

    def graphic(self, kind: LayoutKind, parts: list[tuple[str, str, int, int]], worth: float, key: str,
                title: str = "") -> Graphic:
        """parts: (role, text, first word, last word) in spoken order."""
        els = [LayoutElement(role=r, text=t, anchor=self.say(a, b)) for r, t, a, b in parts]
        at = [(self.words[a].start, self.words[b].end) for _r, _t, a, b in parts]
        spec = LayoutSpec(kind=kind, elements=els, title=title, presentation="panel")
        return Graphic(spec=spec, first=min(x[0] for x in at), last=max(x[0] for x in at), last_end=max(x[1] for x in at),
                       worth=worth, key=key, beat_id=self.words[parts[0][2]].beat_id or "", cues=[x[0] for x in at])


def number_graphics(rd: _Reader) -> list[Graphic]:
    """One measured thing: its number and unit large, what it is under it when the words name that shortly."""
    out = []
    for (a, b), qs, ns in zip(rd.sent, rd.quant, rd.names):
        for q in qs:
            head = q.unit.lower().split()[-1:] or [""]
            if not q.unit or q.named or (abs(q.value) < 10 and q.value == int(q.value)) or head[0] in I.TIME_UNITS:
                continue
            end = q.hi
            if q.unit == "percent":  # up until the words that say what the share is of have been said
                label, end = share_of(rd.words, q.hi, b)
            else:
                label = phrase_after(rd.words, q.hi, b) or phrase_before(rd.words, a, q.lo)
                if not label:
                    label, end = count_of(rd.words, q.hi, b)
            if not label and q.unit != "percent":
                before = [n for n in ns if n[1] < q.lo]
                if before and (len({n[2] for n in before}) == 1 or q.lo - before[-1][1] <= 4) and len(before[-1][2].split()) <= 3:
                    label = before[-1][2]
            if label == "Aboard" and (ship := [n for n in ns if n[1] < q.lo]) and rd.spelled(ship[-1][2]):
                label = f"Aboard {'the ' if bare(rd.words[ship[-1][0] - 1].text) == 'the' else ''}{ship[-1][2]}"
            label = rd.spelled(label)
            if not label and abs(q.value) < SMALL and not q.tail:
                continue
            size = min(1.0, 0.15 * math.log10(max(1.0, abs(q.value))))
            text = q.text()
            if q.unit == "percent" and label and (whole := phrase_after(rd.words, q.hi, b)):
                text += " of " + re.sub(r"^.*['’]s\s+", "", whole).lower()  # '82% of communities'
            elif rate := rate_of(rd.words, q.hi, b):
                text += f" {rate}"
            elif fate := fate_of(rd.words, a, q.lo):
                text += f" {fate}"
            hedge = bare(rd.words[q.lo - 1].text) if q.lo > a else ""
            if hedge in _ROUGHLY and not q.more:
                text = f"{hedge.capitalize()} {text}"
            parts = [("value", text, q.lo, q.hi)] + ([("label", label, q.lo, end)] if label else [])
            out.append(rd.graphic(LayoutKind.fact_tile, parts, _MEASURES.get(head[0], 0.9) * 0.8 + size
                                  + (0.25 if label else 0.0), f"n:{text.lower()}"))
    return out


def pair_graphics(rd: _Reader) -> list[Graphic]:
    """Two or three counts of different things in one breath, side by side: 'Mushers 20, Dogs 150'."""
    out = []
    for qs in rd.quant:
        got = [q for q in qs if q.unit and q.unit.lower() not in _MEASURES and q.unit.lower().split()[-1] not in I.TIME_UNITS]
        got = [q for k, q in enumerate(got) if q.unit.lower() not in {p.unit.lower() for p in got[:k]}]
        if not 2 <= len(got) <= PANEL_ROWS or max(q.value for q in got) < 10 or got[1].value < 2:
            continue
        if len({q.unit.lower().split()[-1] in _GROUPS for q in got}) > 1:
            continue  # forty thousand soldiers against seven divisions reads the wrong way round
        rows = [("row", f"{_label(q.unit) or q.unit} | {q.number}", q.lo, q.hi) for q in got]
        out.append(rd.graphic(LayoutKind.table, rows, 2.0 + 0.2 * len(got), "p:" + "/".join(r[1].lower() for r in rows)))
    return out


def _subject(rd: _Reader, s: int, q: Quantity) -> tuple[str, int]:
    """(who the number belongs to, the word to show it on): the name before it in its sentence, the name the
    sentence before is about when this one opens with a pronoun, else the thing measured."""
    a, _b = rd.sent[s]
    before = [n for n in rd.names[s] if n[1] < q.lo - (2 if q.named else 0)]
    if before:
        return before[0][2], before[0][0]
    if bare(rd.words[a].text) in {"it", "they", "he", "she"} and s and rd.names[s - 1]:
        return rd.names[s - 1][0][2], q.lo
    thing = phrase_before(rd.words, a, q.lo)
    own = {n[2] for n in rd.names[s] + (rd.names[s - 1] if s else [])}
    at = next((k for k in range(q.lo - 1, a, -1) if thing and bare(rd.words[k].text) == thing.split()[0].lower()), a)
    if len(own) == 1 and bare(rd.words[at - 1].text) in ("its", "their"):
        thing = f"{own.copy().pop()}'s {thing[:1].lower()}{thing[1:]}"
    return thing, q.lo


def _parallel(rd: _Reader, s1: int, p: Quantity, s2: int, q: Quantity) -> tuple[str, str]:
    """The words that differ when two things are measured in the same sentence frame: 'A cup of arabica carries
    ninety-five milligrams. A cup of robusta carries two hundred' gives (Arabica, Robusta); ('', '') otherwise."""
    def frame(lo: int, hi: int) -> list[str]:
        ws = [w.text.strip(_EDGE).rstrip(".,;:!?") for w in rd.words[lo:hi]]
        while ws and ws[0].lower() in ("and", "but", "while", "yet"):
            ws.pop(0)
        return ws

    x, y = frame(rd.sent[s1][0], p.lo), frame(rd.sent[s2][0] if s2 != s1 else p.hi + 1, q.lo)
    while x and y and x[0].lower() == y[0].lower():
        x, y = x[1:], y[1:]
    same = 0
    while x and y and x[-1].lower() == y[-1].lower():
        x, y, same = x[:-1], y[:-1], same + 1
    if not same or not all(1 <= len(z) <= 2 and not any(w.lower() in I.STOP | _BE_VERBS | _HEDGES for w in z) for z in (x, y)):
        return "", ""
    return _label(" ".join(x)), _label(" ".join(y))


def _changed(rd: _Reader, s: int, p: Quantity, q: Quantity) -> bool:
    """One measure before and after, in one sentence: 'a voyage of 13,000 miles had shrunk to 5,200', 'rose from 40
    dollars to 300'. 'Rose 40 dollars to 300' is no pair: there the first number is the step."""
    low = [bare(w.text) for w in rd.words]
    k = q.lo - 1
    while low[k] in _HEDGES - {"to"}:
        k -= 1
    if low[k] != "to" or any(_stops(w.text) for w in rd.words[p.hi:q.lo]):
        return False
    j = p.lo - 1
    while low[j] in _HEDGES:
        j -= 1
    if low[j] == "from" and j >= rd.sent[s][0]:
        return bool(_CHANGED & set(low[max(rd.sent[s][0], j - 6):j]))
    return low[k - 2 if low[k - 1].endswith("ly") else k - 1] in _CHANGED


def larger(a: str, b: str) -> str:
    """The larger of two countries or states; '' when one of them has no outline."""
    from ..mg import geo
    size = []
    for name in (a, b):
        rings = geo.outline_km(name)
        if rings is None:
            return ""
        size.append(sum(abs(float((r[:-1, 0] * r[1:, 1] - r[1:, 0] * r[:-1, 1]).sum())) for r in rings))
    return a if size[0] >= size[1] else b


def comparison_graphics(rd: _Reader) -> list[Graphic]:
    """The same measure of two different things, said close together: two bars. Also 'two and a half times the
    size of Texas': the two sizes, the smaller as one."""
    out = []
    flat = [(s, q) for s, qs in enumerate(rd.quant) for q in qs]
    for (s1, p), (s2, q) in zip(flat, flat[1:]):
        if s2 - s1 not in (0, 1) or p.value == q.value or min(p.value, q.value) <= 0:
            continue
        units = {p.unit.lower(), q.unit.lower()} - {""}
        if s1 == s2 and len(units) == 1 and _changed(rd, s1, p, q):
            unit = units.pop()
            thing = phrase_before(rd.words, rd.sent[s1][0], p.lo)
            bars = [("bar", f"{lab}: {v.value:,.10g}", v.lo, v.hi) for lab, v in (("Before", p), ("After", q))]
            title = f"{thing}, {unit}" if thing and len(thing.split()) <= 2 else _label(unit) or unit
            out.append(rd.graphic(LayoutKind.chart, bars, 3.0, f"c:{thing}/{unit}/change".lower(), title=title))
            continue
        unit = p.unit.lower()
        said = q.unit.lower() or (unit if s2 != s1 and q.num_hi == rd.sent[s2][1] else "")  # 'has more than three million.'
        if not unit or unit != said or unit.split()[-1] in I.TIME_UNITS or p.more not in ("", "+") or q.more not in ("", "+"):
            continue
        x, y = _parallel(rd, s1, p, s2, q)
        if not x or not y:
            (x, _i), (y, _j) = _subject(rd, s1, p), _subject(rd, s2, q)
        x, y = rd.spelled(x), rd.spelled(y)
        if not x or not y or x.lower() == y.lower():
            continue
        x, y = (f"Around {z}" if v.tail == "around" else z for z, v in ((x, p), (y, q)))
        full = [("bar", f"{lab}: {v.value:,.10g}{'+' if v.more == '+' else ''}", v.lo, v.hi) for lab, v in ((x, p), (y, q))]
        of = phrase_after(rd.words, p.hi, rd.sent[s1][1]) or phrase_after(rd.words, q.hi, rd.sent[s2][1])
        title = f"{_label(unit) or unit} of {of[:1].lower()}{of[1:]}" if of and len(of.split()) == 1 else _label(unit) or unit
        out.append(rd.graphic(LayoutKind.chart, full, 3.0, f"c:{x}/{y}/{unit}".lower(), title=title))
    for (a, b), ns in zip(rd.sent, rd.names):
        toks = [w.text for w in rd.words[a:b + 1]]
        for lo, hi, v, _d in _numbers(toks):
            rest = [bare(t) for t in toks[hi + 1:hi + 6]]
            if v <= 1 or rest[:2] != ["times", "the"] or rest[3:4] != ["of"]:
                continue
            after = next((n for n in ns if n[0] > a + hi), None)
            mine = [n for n in ns if n[1] < a + lo]
            if after is None or len({n[2] for n in mine}) != 1:
                continue
            if rest[2] == "size" and larger(mine[0][2], after[2]):  # two outlines on one scale
                said = next((h for h in ("nearly", "almost", "about", "over") if h in [bare(t) for t in toks[max(0, lo - 2):lo]]), "")
                out.append(rd.graphic(LayoutKind.shape_compare, [
                    ("base", mine[0][2], a + lo, a + hi + 1), ("label", f"{said} {v:g} times the size".strip().capitalize(), a + lo, a + hi + 1),
                    ("over", after[2], after[0], after[1])], 4.6, f"c:{mine[0][2]}/{after[2]}".lower()))
                continue
            bars = [("bar", f"{mine[0][2]}: {v:g}x", a + lo, a + hi + 1), ("bar", f"{after[2]}: 1x", after[0], after[1])]
            out.append(rd.graphic(LayoutKind.chart, bars, 3.0, f"c:{mine[0][2]}/{after[2]}".lower(), title=rest[2].capitalize()))
    return out


def dates(rd: _Reader) -> list[tuple[int, int, int, str]]:
    """(sentence, first word, last word, date) of every full date: a year, with the month, day or season said
    with it, or a day of a month."""
    out = []
    for s, (a, b) in enumerate(rd.sent):
        low = [bare(w.text) for w in rd.words[a:b + 1]]
        toks = [w.text for w in rd.words[a:b + 1]]
        years = {lo: (hi, int(v)) for lo, hi, v, _d in _numbers(toks) if _is_year(toks, lo, hi, v)
                 and not (_unit(toks, hi + 1)[0] and not _stops(toks[hi]))}
        used: set[int] = set()
        for k, w in enumerate(low):
            if w not in _MONTHS and w not in _SEASONS:
                continue
            if w == "may" and toks[k][:1] != "M":
                continue
            y = k + 2 if low[k + 1:k + 2] == ["of"] else k + 1
            lo, hi, text = k, k, w.capitalize()
            if k >= 2 and low[k - 1] == "of" and low[k - 2] in _ORDINALS:
                lo, text = k - 2, f"{text} {_ORDINALS[low[k - 2]]}"
            elif low[k + 1:k + 2] and low[k + 1] in _ORDINALS:
                hi, text = k + 1, f"{text} {_ORDINALS[low[k + 1]]}"
                y = k + 2
            if y in years:
                hi = years[y][0]
                text = f"{text}{',' if any(c.isdigit() for c in text) else ''} {years[y][1]}"
                used.add(y)
            elif not any(c.isdigit() for c in text):
                continue
            out.append((s, a + lo, a + hi, text))
        out += [(s, a + lo, a + hi, str(v)) for lo, (hi, v) in years.items() if lo not in used]
    return sorted(out, key=lambda d: d[1])


def date_graphics(rd: _Reader) -> list[Graphic]:
    """Each date said with its place: when and where, in one small card. A date alone is a text over the picture
    (the seat's own overlay). No timeline: it can say what happened only in words the script does not give."""
    from ..mg import geo
    got = dates(rd)
    out = []
    for s, lo, hi, text in got:
        place = next((n[2] for n in rd.names[s] if n[2].lower() in rd.places
                      or (hit := geo.lookup(n[2])) is not None and hit.kind != "country"), "")
        if place:
            out.append(rd.graphic(LayoutKind.fact_tile, [("value", text, lo, hi), ("label", place, lo, hi)], 1.5,
                                  f"d:{text}".lower()))
    return out


def _one_word(w: str) -> bool:
    return " " not in w and w not in I.STOP | _BE_VERBS | _HEDGES and w not in _ORDINALS and not w.endswith(
        ("ly", "ed", "ing", "ness")) and not N.spoken_numbers([w])


def list_graphics(rd: _Reader) -> list[Graphic]:
    """Three things named one after the other: each on its word."""
    from ..mg import geo
    out = []
    for (a, b), ns in zip(rd.sent, rd.names):
        items: list[tuple[str, int, int]] = []
        runs: list[list[tuple[str, int, int]]] = [items]
        k = a
        while k <= b:
            e = k
            while e < b and not _stops(rd.words[e].text) and bare(rd.words[e + 1].text) != "and":
                e += 1
            lo = k + 1 if bare(rd.words[k].text) in ("and", "or") else k
            ws = [bare(w.text) for w in rd.words[lo:e + 1]]
            named = [n for n in ns if lo <= n[0] and n[1] <= e]
            text = " ".join(w.text.strip(_EDGE).rstrip(".,;:!?") for w in rd.words[lo:e + 1])
            plain = 1 <= len(ws) <= 3 and not named and not N.spoken_numbers(ws) and not any(
                w in I.STOP or w in _BE_VERBS or w.endswith(("ly", "ed")) or w in _ORDINALS for w in ws)
            if plain:
                items.append((_label(text), lo, e))
            elif not named and not items and len(ws) > 1 and ws[-2] in _LIST_OPENS and _one_word(ws[-1]):
                items.append((_label(rd.words[e].text.strip(_EDGE).rstrip(".,;:!?")), e, e))
            elif named and named[-1][1] == e and (not items or len(named) == 1 and len(ws) <= 7
                                                  and not any(w in _BE_VERBS for w in ws)):
                items.append((named[-1][2], named[-1][0], named[-1][1]))
            else:
                items = []
                runs.append(items)
            k = e + 1
        called = {n[2] for n in ns}
        for run in runs:
            if len(run) != PANEL_ROWS or len({x[0].lower() for x in run}) < len(run) or not all(rd.spelled(x[0]) for x in run):
                continue
            known = [x[0] in called for x in run]
            same = (all(geo.lookup(x[0]) is not None for x in run) if all(known) else not any(known) and all(
                bare(x[0].split()[-1]) in I.CONCRETE | {"food"} or x[0].endswith("s") for x in run))
            joined = bare(rd.words[run[-1][1] - 1].text) in ("and", "or")
            opened = run[0][1] > a and bare(rd.words[run[0][1] - 1].text) in _LIST_OPENS
            if bare(rd.words[min(run[-1][2] + 1, b)].text) in ("combined", "together") or bare(
                    rd.words[run[-1][2]].text) in ("combined", "together"):
                continue  # a sum ('bigger than Yosemite and Switzerland combined'), and three names show no size
            same = same or joined and opened and not any(known) and all(_one_word(x[0].lower()) for x in run)
            if same:  # places, or things: a person, a town and a state in one breath are no list
                out.append(rd.graphic(LayoutKind.table, [("row", t, lo, hi) for t, lo, hi in run], 1.8,
                                      "l:" + "/".join(x[0].lower() for x in run)))
    return out


def map_graphics(rd: _Reader, ideas: Sequence[VisualIdea], spans: dict[str, tuple[float, float]]) -> list[Graphic]:
    """The plan's own maps (their coordinates are checked) as word-timed panels: every place on its own words,
    the route between two places when the plan traced one, the distance when the words that call the map say it."""
    from ..mg import geo
    out = []
    for idea in ideas:
        for spec in (idea.overlay, idea.motion):
            if spec is None or spec.kind != MotionKind.map or idea.beat_id not in spans:
                continue
            marks = [m for m in spec.payload.get("markers") or [] if m.get("label")]
            if not marks:
                continue
            g = _map(rd, idea, spec, marks, spans[idea.beat_id], geo)
            if g is not None:
                out.append(g)
    return out


def _spoken_name(rd: _Reader, name: str, a: int, b: int) -> Optional[tuple[int, int]]:
    want = I.norm_tokens(name)
    for k in range(a, b + 1):
        n = 0
        got: list[str] = []
        while k + n <= b and len(got) < len(want):
            got += I.norm_tokens(re.sub(r"['’]s\b", "", rd.words[k + n].text))
            n += 1
        if want and got == want:
            return k, k + n - 1
    return None


def _distance(q: Quantity) -> str:
    """The distance as the map checks it: 'Over 600 miles', since '600+ miles' is no distance it can read."""
    return ("Over " if q.more == "+" else "") + q.model_copy(update={"more": "" if q.more == "+" else q.more, "tail": ""}).text()


def _fits(q: Quantity, ends: list[dict], routes: list[dict]) -> bool:
    """The distance said can be the length of this route (the renderer's own test): 25 percent around a traced
    line, or between the straight line and two and a half times it."""
    from ..mg import routes as R
    from .seat import checked_distance, distance_claim
    if routes and routes[0].get("points") and routes[0].get("via") not in ("trail", "line"):
        return bool(checked_distance(_distance(q), R.path_miles([tuple(p[:2]) for p in routes[0]["points"]])))
    straight = R.miles(*[(m["lat"], m["lon"]) for m in ends])
    claim = distance_claim(_distance(q))
    return claim is not None and straight * 0.95 <= claim[0] <= straight * 2.5


def _left_out(rd: _Reader, s: int, marks: list[dict], geo: Any) -> bool:
    """The sentence names a place the map does not show, and that does not hold them all: 'Yellowstone, Yosemite
    and Switzerland' on a map of two parks tells half of it."""
    shown = {m["label"].lower() for m in marks}
    for _a, _b, name in rd.names[s]:
        if name.lower() in shown or (geo.lookup(name) is None and geo.region_name(name) is None):
            continue
        box = geo.country_bbox(name) or geo.region_bbox(name)
        if box is None or not all(box[0] <= m["lat"] <= box[2] and box[1] <= m["lon"] <= box[3] for m in marks):
            return True
    return False


def _over_land(points: list, geo: Any) -> bool:
    """More than a fifth of the line, its ends left out, lies on land."""
    import cv2
    import numpy as np
    inner = points[len(points) // 10:len(points) - len(points) // 10]
    if len(inner) < 3:
        return False
    on = [False] * len(inner)
    for f in geo._country_features():
        g = f["geometry"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            ring = np.array([q[:2] for q in poly[0]], np.float32).reshape(-1, 1, 2)
            on = [a or cv2.pointPolygonTest(ring, (float(p[1]), float(p[0])), False) > 0 for a, p in zip(on, inner)]
    return sum(on) > 0.2 * len(on)


def _map(rd: _Reader, idea: VisualIdea, spec: MotionSpec, marks: list[dict], span: tuple[float, float],
         geo: Any) -> Optional[Graphic]:
    inside = [k for k, w in enumerate(rd.words) if span[0] - 1e-6 <= w.start <= span[1] + 1e-6]
    if not inside:
        return None
    a, b = inside[0], inside[-1]
    cue = I.anchor_time(getattr(spec, "anchor", "") or idea.anchor, rd.words, *span) if (
        getattr(spec, "anchor", "") or idea.anchor) else None
    at = next((k for k in inside if cue is not None and abs(rd.words[k].start - cue) < 1e-3), None)
    said = {m["label"]: _spoken_name(rd, m["label"], a, b) for m in marks}
    starts = [v[0] for v in said.values() if v] + ([at] if at is not None else [])
    if not starts:
        return None
    centre = at if at is not None else min(starts)
    for n, v in said.items():  # said twice: the time nearest the map's own moment
        again = _spoken_name(rd, n, centre, b)
        if v and again and abs(again[0] - centre) < abs(v[0] - centre):
            said[n] = again
    near = {n: v for n, v in said.items() if v and abs(rd.words[v[0]].start - rd.words[centre].start) <= MAP_NEAR_S}
    heard = [k for k, w in enumerate(rd.words) if rd.words[centre].start - KNOWN_S <= w.start <= rd.words[centre].start]
    if len(marks) == 1 and not near:
        return None
    if any(n not in near and (not heard or _spoken_name(rd, n, heard[0], heard[-1]) is None) for n in said):
        return None  # a place nobody has named yet
    s = next(k for k, (x, y) in enumerate(rd.sent) if x <= centre <= y)
    parts: list[tuple[str, str, int, int]] = []
    for m in marks:
        v = near.get(m["label"])
        parts.append(("place", m["label"], *(v or (centre, min(centre + 1, rd.sent[s][1])))))
    text = " ".join(w.text for w in rd.words[rd.sent[s][0]:rd.sent[s][1] + 1])
    miles = [q for q in rd.quant[s] if q.unit.lower() in ("miles", "kilometers", "kilometres")]
    routes = [r for r in spec.payload.get("routes") or [] if r.get("from_place") and r.get("to_place")]
    if not routes and len(near) < 2 and _left_out(rd, s, marks, geo):
        return None
    joined = len(marks) == 2 and (routes or (miles and at is not None and miles[0].lo <= at <= miles[0].hi))
    if routes and routes[0].get("via") == "sea" and _over_land([p[:2] for p in routes[0].get("points") or []], geo):
        joined = False  # an arc across a continent is no voyage: the two places stand without a line
    if joined:
        ends = [marks[0], marks[1]]
        if routes and routes[0].get("points"):  # the route's own direction, the places as the map labels them
            p = routes[0]["points"][0]
            ends.sort(key=lambda m: abs(m["lat"] - p[0]) + abs(m["lon"] - p[1]))
        x, y = ends[0]["label"], ends[1]["label"]
        low = {bare(w) for w in text.split()}
        via = (routes[0].get("via") if routes else "") or next((v for v, ws in _VIAS if low & set(ws)), "")
        end = near.get(y) or near.get(x) or (centre, min(centre + 1, rd.sent[s][1]))
        while end[1] < b and rd.words[end[1]].end < rd.words[end[0]].start + ROUTE_S:
            end = (end[0], end[1] + 1)
        parts.append(("route", f"{x} to {y}" + (f" by {via}" if via and via not in ("line", "arc") else ""), *end))
        if miles and _fits(miles[0], ends, routes):
            parts.append(("distance", _distance(miles[0]), miles[0].lo, miles[0].hi))
    parts.sort(key=lambda p: (p[2], {"place": 0, "route": 1, "distance": 2}[p[0]]))
    key = "m:" + "/".join(sorted(m["label"].lower() for m in marks))
    g = rd.graphic(LayoutKind.route_map, parts, (3.2 if joined else 1.9 if len(marks) > 1 else 1.6) + 0.2 * idea.priority, key)
    where = {m["label"]: [m["lat"], m["lon"]] for m in marks}
    for e in g.spec.elements:
        if e.role == "place":
            e.at = where[e.text]
    return g


# ---------------------------------------------------------------- which ones, and when

def plan_graphics(script: Script, narration: Narration, spans: dict[str, tuple[float, float]], ideas: Sequence[VisualIdea],
                  busy: Sequence[tuple[float, float]] = (), hard: Sequence[float] = (), proposed: Any = None,
                  research: Optional[Research] = None, dropped: Optional[list[str]] = None) -> list[Graphic]:
    """The film's graphics, spaced, each with its presentation. busy: stretches taken by structural cards; hard:
    cuts nothing may cross (scene starts); proposed: what the director seat proposes (propose.Proposed); dropped
    collects why a proposal is not shown."""
    from . import propose as P
    if not narration.words:
        return []
    rd = _Reader(narration, ideas)
    dropped = [] if dropped is None else dropped
    cta = {b.id for b in script.beats() if I.CTA_RE.search(b.text)}
    seat, why = P.checked(proposed, rd, script, research, spans) if proposed is not None else ([], [])
    dropped += why
    opens = {sc.beats[0].id for sc in script.scenes if sc.beats}
    found = (map_graphics(rd, ideas, spans) + comparison_graphics(rd) + pair_graphics(rd) + list_graphics(rd)
             + [g for g in date_graphics(rd) if g.beat_id in opens] + number_graphics(rd))
    for g in seat:
        twin = g.model_copy(deep=True)
        if g.spec.kind not in P.PICTURED:
            found.append(g)
        elif g.stars == 5:  # a full frame is for the few moments that deserve it
            found.append(g)
        if g.spec.kind in P.PICTURED and P.plain_form(twin):
            twin.worth -= 0.3
            found.append(twin)
        elif g.spec.kind in P.PICTURED and g.stars < 5:
            dropped.append(f"{_named(g)}: needs a full frame, and is not worth one")
    end = narration.duration + 1.0
    fit: list[Graphic] = []
    for g in found:
        g.until = min([h for h in [*hard, *[x for x, _y in busy], end] if h > g.first] or [end])
        steps = sorted(g.cues)
        whole = g.spec.presentation == "full"
        bad = ("a call to action" if g.beat_id in cta else
               "its words lie too far apart" if g.last - g.first > (SPAN_MAX_S if whole else RUN_MAX_S - WHOLE_S - LEAD_S)
               or any(y - x > STEP_MAX_S for x, y in zip(steps, steps[1:])) else
               "the chapter ends too soon after it" if g.until - g.last < WHOLE_S - 0.2 else
               "a title card is on screen" if any(x < g.off and y > g.on for x, y in busy) else "")
        if not bad:
            fit.append(g)
        elif g.stars:
            dropped.append(f"{_named(g)}: {bad}")
    film = Film.of(rd, narration.duration, proposed)
    kept = choose(fit, film)
    on = {id(g) for g in kept}
    dropped += [f"{_named(g)}: {_beaten(g, kept)}" for g in fit if g.stars and id(g) not in on
                and not any(k.stars and k.purpose == g.purpose and k.beat_id == g.beat_id for k in kept)]
    _present(kept, narration.duration)
    return kept


def _named(g: Graphic) -> str:
    return f'{g.beat_id} {g.spec.kind.value} "{g.purpose}"'


def _beaten(g: Graphic, kept: Sequence[Graphic]) -> str:
    near = next((k for k in kept if k.on - GAP_S < g.off and k.off + GAP_S > g.on), None)
    return f"another graphic has its moment ({near.spec.kind.value} {near.key[:50]})" if near else "not needed: enough is shown, or it repeats"


RICH, MIDDLE = 0.3, 0.12  # share of sentences with data from which a script is rich in facts, or half so
BANDS = ((RICH, 30.0, 45.0), (MIDDLE, 15.0, 30.0), (0.0, 0.0, 10.0))  # percent of the time with something designed
SILENCE_S = 25.0  # the longest a passage rich in facts goes without
SHOWS = 1.4  # what a graphic must be worth before it earns its place on its own
_OPEN_S, _MINUTE = 10.0, 60.0
# a form that shows a relation beats one that repeats a figure, and that beats a name
_FORMS = {LayoutKind.name_card: -0.4} | dict.fromkeys((LayoutKind.chart, LayoutKind.share, LayoutKind.equals_card, LayoutKind.size_grid,
                                                       LayoutKind.shape_compare, LayoutKind.step_chain, LayoutKind.timeline), 0.8)
_TILES = (LayoutKind.fact_tile, LayoutKind.table)
TILE_SHARE = 0.42  # of all graphics: figures and fact sheets, the forms that only repeat what is said


class Film(BaseModel):
    """What the script asks for: where its data are, and how much may be designed."""

    duration: float
    low: float = 0.0
    high: float = 10.0
    rich: bool = False
    data: list[float] = Field(default_factory=list)  # when each sentence with data starts
    sentences: list[float] = Field(default_factory=list)
    emotional: list[str] = Field(default_factory=list)
    person: bool = False  # it follows one person: only names, dates and maps

    @classmethod
    def of(cls, rd: _Reader, duration: float, proposed: Any = None) -> "Film":
        """Data: a counted thing, a year, a share or part of a whole, N times another, or two places on one route; no
        ages and no hours. A person's story stays clear."""
        from ..mg import geo
        starts = [rd.words[a].start for a, _b in rd.sent]
        data = []
        dated = {d[0] for d in dates(rd)}
        for s, ((a, b), qs, ns, t) in enumerate(zip(rd.sent, rd.quant, rd.names, starts)):
            low = [bare(w.text) for w in rd.words[a:b + 1]]
            counted = any((q.unit and q.unit.split()[-1].lower() not in I.TIME_UNITS) or q.value >= SMALL for q in qs)
            times = "times" in low and bool(_numbers([w.text for w in rd.words[a:b + 1]]))
            places = sum(geo.lookup(n[2]) is not None for n in ns)
            text = " ".join(low)
            part = re.search(r"\b(half|third|thirds|quarter|quarters) (of|as|the)\b|\bone \w+ in \w+\b|\bone in \w+\b", text)
            if counted or s in dated or times or part or places >= 2 and {"to", "from"} & set(low):
                data.append(t)
        share = len(data) / max(1, len(starts))
        person = bool(getattr(proposed, "person", False)) and share < RICH
        _d, lo, hi = BANDS[-1] if person else next(x for x in BANDS if share >= x[0])
        text = {}
        for w in rd.words:
            text[w.beat_id] = f"{text.get(w.beat_id, '')} {w.text}"
        # a feeling is somebody's: a beat with nobody in it is told, however grave
        moved = [b for b in getattr(proposed, "emotional", []) if re.search(r"\b(he|she|him|her|his|hers)\b", text.get(b, ""), re.I)
                 or I.capitalised_names(text.get(b, ""))]
        return cls(duration=duration, low=lo, high=hi, rich=hi == BANDS[0][2], data=data, sentences=starts, person=person,
                   emotional=moved)


def _figures(g: Graphic) -> frozenset[str]:
    """The figures a graphic shows, years and small counts apart."""
    text = " ".join([g.spec.title, *[e.text for e in g.spec.elements]])
    got = {x.replace(",", "") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    return frozenset(x for x in got if float(x) >= 10 and not re.fullmatch(r"1[0-9]{3}|20[0-9]{2}", x))


class _Score:
    """How well a set of graphics serves the film (see the constants above)."""

    def __init__(self, gs: list[Graphic], film: Film) -> None:
        self.gs, self.film = gs, film
        self.figures = [_figures(g) for g in gs]
        self.places = [set(g.key[2:].split("/")) if g.key[:2] == "m:" else set() for g in gs]
        self.full = [g.spec.presentation == "full" for g in gs]
        self.soft = [g.beat_id in film.emotional for g in gs]

    def allowed(self, k: int) -> bool:
        """An emotional passage stays clear but for a name, a date or a map."""
        g = self.gs[k]
        return not (self.soft[k] or self.film.person) or g.key[:2] in ("m:", "d:") or g.spec.kind in (LayoutKind.name_card, LayoutKind.date_title)

    def clash(self, i: int, k: int) -> bool:
        """Both cannot be shown: no room between them, or they say the same."""
        a, b = (self.gs[i], self.gs[k]) if self.gs[i].on <= self.gs[k].on else (self.gs[k], self.gs[i])
        full = self.full[i] if a is self.gs[i] else self.full[k]
        if a.off + (FULL_GAP_S if full else GAP_S) > b.on:
            return True
        if self.soft[i] and self.soft[k] and b.on - a.off < _MINUTE / 2:
            return True
        if _repeats(a, b):
            return True
        x, y = self.figures[i], self.figures[k]
        same = bool(x and y) and (x <= y or y <= x)
        return same and not (b.answers or a.motif and a.motif == b.motif)

    def of(self, picked: list[int]) -> float:
        film, gs = self.film, sorted((self.gs[k] for k in picked), key=lambda g: g.on)
        total = sum(g.worth + _FORMS.get(g.spec.kind, 0.0) - SHOWS for g in gs)
        share = 100.0 * sum(g.off - g.on for g in gs) / film.duration
        total -= 2.0 * max(0.0, film.low - share) + 2.5 * max(0.0, share - film.high)
        kinds: dict[LayoutKind, int] = {}
        for g in gs:
            kinds[g.spec.kind] = kinds.get(g.spec.kind, 0) + (not g.motif)
        n = len(gs)
        total -= 1.2 * sum(max(0.0, c - max(2.0, n / 4)) for c in kinds.values())
        total -= 2.0 * max(0.0, sum(kinds.get(k, 0) for k in _TILES) - max(2.0, TILE_SHARE * n))
        total -= 2.5 * max(0.0, kinds.get(LayoutKind.fact_tile, 0) - max(1.0, film.duration / _MINUTE))
        if film.high > BANDS[-1][2]:  # per sentence, so one more graphic in a long silence never costs
            total -= 1.2 * sum(all(t < g.on - SILENCE_S / 2 or t > g.off + SILENCE_S / 2 for g in gs) for t in film.data)
        for a, b in zip(gs, gs[1:]):
            total -= 0.3 * max(0.0, AIR_S - (b.on - a.off))
            total -= 5.0 * (a.spec.presentation == b.spec.presentation == "full")
            if a.spec.kind == b.spec.kind and not (a.motif and a.motif == b.motif or a.asks and b.answers == a.beat_id):
                total -= 5.0 if b.on - a.off < SILENCE_S else 1.0
        if film.rich:
            total -= 0.5 * min(12.0, max(0.0, (gs[0].on if gs else 99.0) - _OPEN_S))
            total -= 1.6 * max(0, 3 - len({g.spec.kind for g in gs if g.on < _MINUTE}))
        seen: set[str] = set()
        for g in gs:
            here = set(g.key[2:].split("/")) if g.key[:2] == "m:" else set()
            total -= 0.6 * len(here & seen)
            seen |= here
        asked = {g.beat_id for g in gs if g.asks}
        total -= 4.0 * len(asked - {g.answers for g in gs})
        return total + 1.0 * len(asked & {g.answers for g in gs})


def choose(found: list[Graphic], film: Optional[Film] = None) -> list[Graphic]:
    """The set that serves the film best, found by adding, removing and swapping one graphic (or a question with its
    answer) at a time until nothing gets better."""
    gs = sorted(found, key=lambda g: (g.on, g.off, g.key))
    film = film or Film(duration=max([g.off for g in gs], default=1.0), high=100.0)
    score = _Score(gs, film)
    usable = [k for k in range(len(gs)) if score.allowed(k)]
    clash = {k: {i for i in usable if i != k and score.clash(i, k)} for k in usable}
    pairs = [(i, k) for i in usable for k in usable if gs[i].asks and gs[k].answers and gs[k].answers == gs[i].beat_id
             and gs[i].spec.kind == gs[k].spec.kind and k not in clash[i]]
    moves = [(k,) for k in usable] + pairs
    have: set[int] = set()
    now = score.of([])
    for _round in range(400):
        best, step = now + 1e-9, None
        for m in moves:
            if set(m) <= have:
                continue
            new = (have - set().union(*[clash[k] for k in m])) | set(m)
            v = score.of(list(new))
            if v > best:
                best, step = v, new
        for k in sorted(have):
            v = score.of(list(have - {k}))
            if v > best:
                best, step = v, have - {k}
        if step is None:  # one for another that is not in its way: a tile where it is quiet for one where it is crowded
            for i in usable:
                for k in have if i not in have else ():
                    new = have - clash[i] - {k} | {i}
                    v = score.of(list(new))
                    if v > best:
                        best, step = v, new
        if step is None:
            break
        now, have = best, step
    return [gs[k] for k in sorted(have)]


def _repeats(a: Graphic, b: Graphic) -> bool:
    if a.key[:2] == b.key[:2] == "m:":
        x, y = set(a.key[2:].split("/")), set(b.key[2:].split("/"))
        return y <= x and (len(y) == 1 or abs(a.first - b.first) < SAME_MAP_S)
    return a.key == b.key


_MOVES = {LayoutKind.chart, LayoutKind.route_map, LayoutKind.share, LayoutKind.step_chain, LayoutKind.size_grid,
          LayoutKind.shape_compare, LayoutKind.timeline}  # the kinds with something to see at full size
FULL_SHARE = 0.15  # of the film


def _runs(g: Graphic) -> bool:
    """It goes on over the cuts: a still panel on screen longer than one shot should last."""
    return g.spec.presentation == "panel" and g.off - g.on > ONE_SHOT_S


def _present(kept: list[Graphic], duration: float = 1e9) -> None:
    """A plain panel is the rule. One worth most may fill the frame; a map, a comparison or anything that builds up
    may open large and settle into a corner, or start in a corner and grow for its second part. Never two moving or
    full ones in a row, and only where the next graphic leaves the time."""
    moved = True  # the first graphic stays still
    turn = 0
    full = sum(g.off - g.on for g in kept if g.spec.presentation == "full")
    for k, g in enumerate(kept):
        if g.spec.presentation == "full":
            moved = True
            continue
        if moved or k + 1 < len(kept) and kept[k + 1].spec.presentation == "full":
            moved = False
            continue
        gap = kept[k + 1].on - g.off if k + 1 < len(kept) else 1e9
        room = min(g.until, kept[k + 1].on - 2.0 if k + 1 < len(kept) else 1e9) - g.on
        els = g.spec.elements
        small = g.spec.kind == LayoutKind.share and not any("%" in e.text for e in els)
        big = g.spec.kind in _MOVES and not small and len(els) >= 2 and g.last - g.first <= SPAN_MAX_S and (
            g.stars >= 4 or g.wish.startswith(("large", "corner")) or not g.stars)
        if not big or room < MOVE_S + 0.2:
            continue
        if g.stars == 5 and g.wish == "full" and gap >= FULL_GAP_S and full + g.off - g.on <= FULL_SHARE * duration:
            g.spec.presentation, moved = "full", True
            full += g.off - g.on
            continue
        late = [e for e in els if e.role in ("route", "distance")] or els[-1:] if g.last - g.first >= 2.3 else []
        grow = g.wish == "corner_to_large" if g.wish in ("corner_to_large", "large_to_corner") else turn % 2
        if late and grow and g.last + WHOLE_S - g.on <= room:
            g.spec.presentation = "panel_then_expand"
            for e in late:
                e.stage = 2
        else:
            g.spec.presentation = "full_then_dock"
        g.move, moved, turn = True, True, turn + 1


def _run_cuts(g: Graphic, words: Sequence[Word]) -> list[float]:
    """Where the picture may change under a graphic that goes on: in even steps of about RUN_STEP_S, after a pause
    when one is near, away from its entrances, so it never lies on more than RUN_SHOTS shots."""
    a, z = g.on, min(g.off, g.last + WHOLE_S)
    n = min(RUN_SHOTS - 1, round((z - a) / RUN_STEP_S) - 1)
    free = [(w.start - 0.05, _stops(v.text)) for v, w in zip(words, words[1:]) if a < w.start < z and not any(
        c - KEEP_BEFORE_S + 0.15 < w.start - 0.05 < c + KEEP_AFTER_S - 0.15 for c in g.cues)]
    out: list[float] = []
    for k in range(1, n + 1):
        want = a + (z - a) * k / (n + 1)
        near = [(abs(t - want) - 1.2 * pause, t) for t, pause in free if t - (out[-1] if out else a) >= 2.5 and z - t >= 2.0]
        if near and min(near)[0] < RUN_STEP_S / 2:
            out.append(round(min(near)[1], 3))
    return out


def holds(kept: Sequence[Graphic], words: Sequence[Word] = ()) -> list[tuple[float, float]]:
    """The stretches of time no cut may enter: a graphic on one shot from just before its first word until it has
    been whole for 3 s, one that goes on over the cuts only between the few places where the picture may change."""
    out = []
    for g in kept:
        if _runs(g):
            edges = [g.on, *_run_cuts(g, words), min(g.off, g.last + WHOLE_S)]
            out += zip(edges, edges[1:])
        else:
            out.append((g.on, min(g.until, max(g.last + WHOLE_S, g.on + MOVE_S if g.move else 0.0))))
    joined: list[tuple[float, float]] = []
    for a, b in sorted(out):  # the edge of one must not offer a cut inside its neighbour
        if joined and a < joined[-1][1]:
            joined[-1] = (joined[-1][0], max(b, joined[-1][1]))
        else:
            joined.append((a, b))
    return joined


def cuts_between(kept: Sequence[Graphic], words: Sequence[Word], scenes: Sequence[float] = ()) -> list[float]:
    """A cut in the plain picture between two graphics close together, since one shot carries one graphic: after a
    pause when there is one."""
    out = []
    for a, b in zip(kept, kept[1:]):
        if b.on - a.off > 3 * AIR_S or any(a.first < c <= b.first + LEAD_S for c in scenes):
            continue
        inside = [k for k in range(1, len(words)) if a.off - 0.3 <= words[k].start - 0.05 <= b.on]
        best = [k for k in inside if _stops(words[k - 1].text)] or inside
        t = words[best[len(best) // 2]].start - 0.05 if best else b.on
        if all(abs(t - c) >= 2.0 for c in scenes):
            out.append(round(t, 3))
    return out


def attach(shots: list[Shot], kept: Sequence[Graphic], locked: frozenset[str] = frozenset(),
           words: Sequence[Word] = ()) -> list[str]:
    """Each graphic on the shot that shows all of it, or on the consecutive shots it goes on over (the same whole spec
    with one run id); text overlays on those shots, and any overlay close to it, give way. One that opens large
    stays small when the words then name what the picture shows: it would hide the cliffs of Dover while they are
    spoken of. Returns what found no shot, with the reason."""
    from .placing import content_stems
    lost = []
    for n, g in enumerate(kept):
        need = min(g.off, g.last + WHOLE_S) - 0.25
        mine = [s for s in shots if s.start < need and s.end > g.first + 0.05]
        why = ""
        if not mine or mine[0].start - 0.05 > g.first:
            why = "no shot shows it"
        elif any(s.id in locked or s.type == ShotType.motion_graphic or s.layout is not None for s in mine):
            why = "its shot is taken"
        elif len(mine) > 1 and (not _runs(g) or len(mine) > RUN_SHOTS or need - g.on > RUN_MAX_S):
            why = "a cut falls inside it"
        elif any(c - KEEP_BEFORE_S + 0.15 < s.start < c + KEEP_AFTER_S - 0.15 for s in mine[1:] for c in g.cues):
            why = "a cut falls on one of its entrances"
        if why:
            lost.append(f"{g.key} at {g.first:.1f} s: {why}")
            continue
        s = mine[0]
        heard = content_stems(" ".join(w.text for w in words if s.start <= w.start < g.last + 0.6))
        if g.spec.presentation == "full_then_dock" and heard & content_stems(" ".join([s.intent, *s.must_show])):
            g.spec.presentation = "panel"
        for x in mine:
            x.layout = g.spec if len(mine) == 1 else g.spec.model_copy(update={"run": f"run{n + 1:02d}"}, deep=True)
            x.layout_at = round(max(0.0, g.on - x.start), 3)
            x.type = PLAIN.get(x.type, x.type)
        for t in shots:
            at = t.start + t.overlay.start_at if t.overlay is not None else None
            if at is not None and t.id not in locked and (t in mine or (at < g.off + GAP_S and t.end > g.on - GAP_S)):
                t.overlay, t.type = None, PLAIN.get(t.type, t.type)
    return lost


# ---------------------------------------------------------------- numbers nobody said

_WORDS_OF_PART = re.compile(r"\b(half|quarter|third|quarters|thirds)\b", re.I)


def spoken_values(words: Sequence[Word]) -> set[float]:
    """Every number the narration says, years and days of a month included."""
    toks = [w.text for w in words]
    out = {v for _a, _b, v, _d in _numbers(toks)}
    for w in toks:
        if bare(w) in _ORDINALS:
            out.add(float(_ORDINALS[bare(w)]))
        out |= {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", w) if x.strip(",")}
    return out


def unproven_number(spec: Optional[MotionSpec], said: set[float], research: Optional[Research]) -> str:
    """The first number an overlay shows that the script never says and no fact card states ('' when all are
    proven): a model writes a converted or remembered number as easily as a true one."""
    if spec is None or spec.kind == MotionKind.map:
        return ""
    texts = I.overlay_texts(spec) + [str(spec.payload.get(k) or "") for k in ("value", "label", "sublabel")]
    values = [(str(v), float(v)) for s in spec.payload.get("series") or [] for v in s.get("values", [])]
    for t in texts:
        toks = t.split()
        values += [(t, v) for _a, _b, v, _d in _numbers(toks)]
        values += [(t, float(x.replace(",", ""))) for x in re.findall(r"(?:(?<!\w)-)?\d[\d,]*(?:\.\d+)?", t) if x.strip(",")]
        if _WORDS_OF_PART.search(t) and not values:
            return t
    facts = research.facts if research is not None else []
    return next((t for t, v in values if v not in said and I.number_is_cited(v, facts) is None), "")
