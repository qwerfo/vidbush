"""Which picture belongs to which words, and where the cuts go: decided together.

The narration is cut into clauses (plan/clauses.py). Every picture idea claims the clauses it illustrates
(Claims): its anchor words fully, clauses that speak its content words nearly so, the rest of its sentence a
little less. A clause nobody claims takes a subject of its own words when they hold a real one (own_subject),
else the picture before it runs on.

place_pictures() then finds the cheapest way to cover a stretch of time with shots (dynamic programming over the
clause cuts): the cost is the seconds in which the words on screen are not the picture's, plus how far each shot
is from the profile's pacing. So a cut lands where the subject changes, and a slot can no longer take the idea of
the sentence next to it because its midpoint fell there.
"""
from __future__ import annotations

import random
import re
from typing import Optional, Sequence

from pydantic import BaseModel

from ..models import Narration, Script, ShotType, StyleProfile, VisualIdea, Word
from ..plan.clauses import Clause, segment
from . import ideas as I
from .pacing import EPS, Anchor, Slot, _close, _place_anchors, _Planner, _thin, bounds, mix_targets

FIT_ANCHOR, FIT_CONTENT, FIT_SENTENCE = 1.0, 0.9, 0.7  # how much a clause is an idea's own
FIT_SHARED = 0.4  # another idea's clause in the same sentence
FIT_RUN_ON, FIT_EARLY = 0.35, 0.0  # an unclaimed clause after, or before, the idea's words in its beat
FIT_NAME, FIT_PHRASE, FIT_PLACE = 0.8, 0.65, 0.5  # a subject from the clause's own words: a name, a thing
# described, or only the place it happens in
NEEDS_OWN = 0.5  # a clause no idea suits better than this gets a subject of its own words, when it has one
PICTURE_FAMILIES = ("footage", "still")

W_CONTENT = 1.0  # cost per second of words that are not the picture's
W_LENGTH = 1.1  # cost of a shot as far from its target length as the target itself
W_OUTSIDE = 2.5  # cost per second outside the pacing bounds
W_AGAIN = 1.3  # the same idea in the next shot (a closer view of it)
W_BACK = 2.0  # the same idea two shots later
W_ORDER = 1.0  # a picture whose own words were spoken before those of the picture it follows
W_MID_CLAUSE = 0.6  # a cut inside a clause (only offered in clauses too long for one shot)
W_PRIORITY = 0.4
W_HOOK = 3.5  # the opening keeps its own, faster length more strictly
W_CALM_OPENING = 0.3  # footage without activity in the first hook_seconds (the opening is the strongest stretch)
MIN_S = 1.5
HOLD_BRISK = 0.8
HOLD_EDGE_S = 0.15  # a cut may touch a graphic's first or last moment


def stem(word: str) -> str:
    w = word.lower()
    for suf in ("ings", "ing", "ies", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    return w


def content_stems(text: str) -> set[str]:
    """Stems of the words that carry meaning: no stop words, no camera or style words."""
    skip = I.STOP | I._STYLE_WORDS
    return {stem(w) for w in re.findall(r"[^\W\d_][\w'-]*", re.sub(r"['’]s\b", "", text))
            if len(w) > 2 and w.lower() not in skip}


class Placed(BaseModel):
    """One picture shot: its time range and the idea it shows."""

    start: float
    end: float
    idea: int


class Claims:
    """How well each idea's picture suits each clause (0 to 1)."""

    def __init__(self, script: Script, narration: Narration, spans: dict[str, tuple[float, float]],
                 ideas: list[VisualIdea], seat: int = 0, contexts: Sequence[I.BeatContext] = ()) -> None:
        """seat: how many of the ideas, from the first, the director seat wrote; the code-built ones speak only
        for beats the seat left empty, and never as an empty template."""
        self.words, self.spans, self.ideas = narration.words, spans, ideas
        self.clauses: list[Clause] = segment(script, narration)
        self.sentence: list[int] = self._sentences()
        self.by_beat: dict[str, list[int]] = {}
        for k, c in enumerate(self.clauses):  # a short clause may hold the end of one beat and the start of the next
            for b in dict.fromkeys([c.beat, *[b for b, (x, y) in spans.items() if min(y, c.end) - max(x, c.start) > 0.2]]):
                self.by_beat.setdefault(b, []).append(k)
        self.stems = [content_stems(c.text) for c in self.clauses]
        spoken: dict[str, int] = {}
        for st in self.stems:
            for w in st:
                spoken[w] = spoken.get(w, 0) + 1
        # a word the film says all the time (its own subject) claims nothing
        self.common = {w for w, n in spoken.items() if n > max(3, 0.05 * len(self.clauses))}
        self.fit: dict[int, dict[int, float]] = {}
        self.home: dict[int, int] = {}
        self.when: dict[int, float] = {}  # seconds each placed idea's anchor words are spoken
        written = {i.beat_id for i in ideas[:seat] if i.family in PICTURE_FAMILIES}
        for i, idea in enumerate(ideas):
            if i < seat or (idea.beat_id not in written and not is_template(idea.intent)):
                self._home(i)
        for i in list(self.home):
            self._claim(i)
        self._run_on()
        self._own_words({bc.beat.id: bc for bc in contexts})

    def _sentences(self) -> list[int]:
        out, n = [], 0
        for k, c in enumerate(self.clauses):
            if k and (re.search(r"[.!?][\"')\]]*$", self.clauses[k - 1].text) or c.beat != self.clauses[k - 1].beat):
                n += 1
            out.append(n)
        return out

    def _home(self, i: int) -> None:
        idea = self.ideas[i]
        if idea.family not in PICTURE_FAMILIES or idea.beat_id not in self.by_beat:
            return
        t = I.idea_anchor_time(idea, self.words, self.spans.get(idea.beat_id, (0.0, 0.0)))
        k = next((k for k in self.by_beat[idea.beat_id] if t is not None
                  and self.clauses[k].start - EPS <= t < self.clauses[k].end), None)
        if k is not None:
            self.home[i], self.when[i] = k, t

    def best(self, k: int) -> float:
        """How well the best idea suits clause k."""
        return max((f.get(k, 0.0) for f in self.fit.values()), default=0.0)

    def _run_on(self) -> None:
        """The last picture of a beat may run on into the next beat's opening words when no idea claims them
        ("They were not carried home by fishing boats" still belongs to the ships before it)."""
        for k in range(1, len(self.clauses)):
            c, prev = self.clauses[k], self.clauses[k - 1]
            if c.scene != prev.scene or self.best(k) >= FIT_RUN_ON:
                continue
            for f in self.fit.values():
                if f.get(k - 1, 0.0) >= FIT_RUN_ON:
                    f[k] = max(f.get(k, 0.0), FIT_RUN_ON)

    def _own_words(self, contexts: dict[str, I.BeatContext]) -> None:
        for k, c in enumerate(self.clauses):
            bc = contexts.get(c.beat)
            if bc is None or self.best(k) >= NEEDS_OWN or I.CTA_RE.search(bc.beat.text):
                continue
            made = own_subject(c.text, bc, self.common)
            if made is not None:
                idea, fit = made
                self.ideas.append(idea)
                i = len(self.ideas) - 1
                self.home[i], self.fit[i] = k, {k: fit}

    def _claim(self, i: int) -> None:
        idea, home = self.ideas[i], self.home.get(i)
        if home is None:
            return
        taken = set(self.home.values())
        said = content_stems(" ".join([idea.intent, *idea.must_show])) - self.common
        out: dict[int, float] = {}
        for k in self.by_beat[idea.beat_id]:
            same = self.sentence[k] == self.sentence[home]
            shared = len(said & self.stems[k])
            if k == home:
                f = FIT_ANCHOR
            elif shared >= 2 or (shared and same):
                f = FIT_CONTENT
            elif same:
                f = FIT_SHARED if k in taken else FIT_SENTENCE
            elif shared:
                f = FIT_SENTENCE
            elif k in taken:
                f = 0.0
            else:
                f = FIT_RUN_ON if k > home else FIT_EARLY
            out[k] = f
        self.fit[i] = out

    def suits(self, i: int, start: float, end: float) -> float:
        """Share of [start, end] whose words are the idea's own, 0 to 1 (weighted by how much they are)."""
        got = span = 0.0
        for k in self.between(start, end):
            c = self.clauses[k]
            s = max(0.0, min(end, c.end) - max(start, c.start))
            span += s
            got += s * self.fit.get(i, {}).get(k, 0.0)
        return got / span if span else 0.0

    def between(self, start: float, end: float) -> list[int]:
        return [k for k, c in enumerate(self.clauses) if c.end > start + EPS and c.start < end - EPS]


# ---------------------------------------------------------------- a subject from the words themselves

_TEMPLATE_RE = re.compile(r"^(?:wide establishing |close detail |historical |documentary |archival )*"
                          r"(?:footage|photograph|painting) of (.+?)(?:, \d{4}s)?\.$", re.I)
_LINK = {"of", "around", "in", "on", "at", "across", "between", "under"}


def is_template(intent: str) -> bool:
    """A code-built subject that names nothing: bare common nouns with no name, no detail and no setting
    ("Archival footage of people, 1950s", "Historical photograph of a crew and a river, 1920s")."""
    m = _TEMPLATE_RE.match(intent.strip())
    if m is None or any(w[:1].isupper() for w in re.findall(r"[^\W\d_][\w'-]*", m.group(1))):
        return False
    return all(len(content_stems(part)) < 2 for part in re.split(r",| and ", m.group(1)))


def described_thing(text: str) -> str:
    """The longest phrase of the text around a concrete noun that says more than the noun alone: 'fishing
    boats', 'fifty-eight villages around Bethel', 'three hundred miles of frozen sea'; '' when none does."""
    best = ""
    for part in re.split(r"[,.;:!?]", text):
        ws = part.split()
        low = [w.lower().strip("\"'") for w in ws]

        def plain(j: int) -> bool:
            return 0 <= j < len(ws) and low[j] not in I.STOP | I._VERBS and not low[j].endswith("ly")

        for k, w in enumerate(low):
            if w not in I.CONCRETE:
                continue
            a = k
            while k - a < 3 and plain(a - 1):
                a -= 1
            z = k
            if k + 2 <= len(ws) and low[k + 1:k + 2] and low[k + 1] in _LINK:
                j = k + 2 + (low[k + 2:k + 3] in (["the"], ["a"], ["an"]))
                if plain(j):
                    z = j
                    while z - j < 2 and plain(z + 1) and (ws[z + 1][:1].isupper() or low[z + 1] in I.CONCRETE):
                        z += 1
            phrase = " ".join(ws[a:z + 1])
            if len(content_stems(phrase)) >= 2 and len(phrase) > len(best):
                best = phrase
    return best


def own_subject(text: str, bc: I.BeatContext, common: set[str]) -> Optional[tuple[VisualIdea, float]]:
    """(idea, fit) for a clause no idea illustrates, from its own words: the place, person or thing it names,
    else a thing it describes. None when the words hold no real subject (the picture before them runs on)."""
    ent = I.beat_entities(bc)
    place = next((p[0] for p in ent.places if p[0] not in ent.areas), "")
    name = I._beat_name(text, [], [])
    from ..mg import geo
    known = geo.lookup(re.sub(r"['’]s\b", "", name)) if name else None
    if name and (content_stems(name) <= common or (known is not None and geo.is_area(known.name))
                 or (known is None and len(name.split()) < 2)):
        name = ""  # the film's own subject, a whole country, or a lone capitalised word (Texan, Allied)
    thing = described_thing(text)
    if not name and not thing:
        return None
    subject = thing if thing and (not name or name in thing) else name
    if name and thing and name not in thing:
        subject = f"{thing}, {name}"
    old = bool(bc.era and bc.era < 1990)
    when = I.era_label(bc.era) if old else ""
    said = re.sub(r"['’]s\b", "", text)
    where = place if place and place not in said and known is None and not geo.find_place_hits(said, set()) else ""  # words that say where say it themselves
    kind = "Archival footage" if old else "Footage"
    intent = f"{kind} of {subject}" + (f" {I._prep(where)} {where}" if where else "") + (f", {when}" if when else "") + "."
    queries = [" ".join(x for x in q if x) for q in ([subject, where, when], [name or thing, where or when],
                                                     [subject, "archive" if old else "documentary"])]
    idea = VisualIdea(beat_id=bc.beat.id, family="footage", intent=I.no_em_dash(intent), must_show=[name or thing],
                      must_avoid=I.BASE_AVOID + I.era_avoid(bc.era), queries=list(dict.fromkeys(queries)),
                      priority=0.5, opening_safe=False, anchor=text)
    return idea, FIT_PHRASE if not name else FIT_PLACE if known is not None and not thing else FIT_NAME


# ---------------------------------------------------------------- cuts and pictures together

_PHRASE_START = {"with", "for", "in", "on", "at", "by", "from", "into", "onto", "over", "under", "through", "across",
                 "around", "between", "against", "without", "that", "which", "who", "whose", "when", "where", "while",
                 "because", "after", "before", "until", "than", "as", "if", "and", "but", "or"}


def cut_points(claims: Claims, a: float, b: float, hi: float,
               holds: Sequence[tuple[float, float]] = ()) -> dict[float, float]:
    """Times a cut may fall in [a, b] with the cost of cutting there: every clause cut, and inside a clause
    longer than hi the start of a phrase (_PHRASE_START; any word when it has none). No cut falls inside a hold:
    a graphic is on screen there."""
    pts = {a: 0.0, b: 0.0}
    for k in claims.between(a, b):
        c = claims.clauses[k]
        if a + MIN_S <= c.start <= b - MIN_S:
            pts.setdefault(round(c.start, 3), 0.0)
        if c.end - c.start > hi:
            inner = [w for w in claims.words[c.words[0] + 1:c.words[1] + 1]
                     if max(a, c.start) + MIN_S <= w.start - 0.05 <= min(b, c.end) - MIN_S]
            for w in [w for w in inner if w.text.lower().strip(",.") in _PHRASE_START] or inner:
                pts.setdefault(round(w.start - 0.05, 3), W_MID_CLAUSE)
    pts = {t: c for t, c in pts.items() if t in (a, b) or not any(x + HOLD_EDGE_S < t < y - HOLD_EDGE_S for x, y in holds)}
    for x, y in holds:  # a shot kept whole for its graphic may start on it and end after it, inside a clause too
        after = next((w.start - 0.05 for w in claims.words if w.start >= y), None)
        for t in (x, after):
            if t is not None and a + MIN_S <= t <= b - MIN_S and not any(abs(t - p) < MIN_S for p in pts):
                pts[round(t, 3)] = W_MID_CLAUSE
    return pts


def place_pictures(claims: Claims, a: float, b: float, profile: StyleProfile, rng: random.Random,
                   before: Sequence[int] = (), holds: Sequence[tuple[float, float]] = ()) -> list[Placed]:
    """Shots covering [a, b], each with its idea. before: ideas of the shots just before a (latest last); holds:
    stretches one shot covers whole, for the graphic over it."""
    types = [t for t in mix_targets(profile) if t != ShotType.motion_graphic] or [ShotType.footage]
    weight = {t: v for t, v in mix_targets(profile).items() if t in types} or {ShotType.footage: 1.0}

    def pacing(at: float) -> tuple[float, float, float]:
        each = [(bounds(profile, t, at), weight.get(t, 0.0)) for t in types]
        total = sum(w for _b, w in each) or 1.0
        return (min(x[0] for x, _w in each), max(x[1] for x, _w in each), sum(x[2] * w for x, w in each) / total)

    points = cut_points(claims, a, b, pacing(a)[1], holds)
    times = sorted(points)
    j = profile.pacing.jitter
    held = sum(max(0.0, min(y, b) - max(x, a)) for x, y in holds) / max(b - a, 1e-6)
    brisk = 1.0 - HOLD_BRISK * min(0.4, held)  # shots with a graphic run long: the others keep the film's pace
    target = {t: pacing(t)[2] * brisk * (1.0 + rng.uniform(-j, j) * 0.5) for t in times}
    picture = [i for i in claims.fit if claims.ideas[i].family in PICTURE_FAMILIES]
    hook = profile.pacing.hook_seconds
    start_key = tuple(before[-2:])
    # state: (time, last two ideas) -> (cost, shots so far)
    best: dict[float, dict[tuple[int, ...], tuple[float, tuple[Placed, ...]]]] = {a: {start_key: (0.0, ())}}
    for n, t0 in enumerate(times[:-1]):
        states = best.get(t0)
        if not states:
            continue
        lo, hi, _mean = pacing(t0)
        for t1 in times[n + 1:]:
            d = t1 - t0
            if d < MIN_S - EPS and t1 != b:
                continue
            if d > hi * 1.6 and t1 != times[n + 1]:
                break
            size = W_LENGTH * (W_HOOK if t0 < hook else 1.0) * ((d - target[t0]) / target[t0]) ** 2 + W_OUTSIDE * max(0.0, lo - d, d - hi)
            ks = claims.between(t0, t1)
            offers = []
            for i in picture:
                if not any(k in claims.fit[i] for k in ks):
                    continue
                idea = claims.ideas[i]
                cost = W_CONTENT * d * (1.0 - claims.suits(i, t0, t1)) - W_PRIORITY * idea.priority
                cost += W_CALM_OPENING if t0 < hook and not idea.opening_safe else 0.0
                offers.append((cost, i))
            offers = sorted(offers)[:6] or [(W_CONTENT * d * 1.5, -1)]
            for key, (cost0, shots) in states.items():
                for cost, i in offers:
                    if i < 0 and key:  # words nobody claims: the last picture runs on into them
                        i = key[-1]
                    c = cost0 + cost + size + points[t1]
                    c += W_AGAIN if key and key[-1] == i else W_BACK if len(key) > 1 and key[0] == i else 0.0
                    if key and claims.when.get(i, t0) < claims.when.get(key[-1], 0.0) - EPS:
                        c += W_ORDER
                    if len(key) > 1 and key[0] == key[1] == i:
                        c += 4 * W_AGAIN  # never a third view in a row
                    new = (*key, i)[-2:]
                    slot = best.setdefault(t1, {})
                    if new not in slot or c < slot[new][0]:
                        slot[new] = (c, (*shots, Placed(start=t0, end=t1, idea=i)))
    return list(min(best[b].values(), key=lambda v: v[0])[1])


def word_slots(total: float, profile: StyleProfile, rng: random.Random, claims: Claims,
               hard_times: Sequence[float] = (), anchors: Sequence[Anchor] = (),
               holds: Sequence[tuple[float, float]] = ()) -> list[Slot]:
    """Slots covering [0, total]: the structural anchors where they belong, and between them shots cut on the
    clauses, each carrying the idea of its words. The medium mix still picks each shot's type."""
    fixed = _place_anchors(anchors, total)
    planner = _Planner(profile, rng, [])
    cuts = _thin(sorted({0.0, total, *[h for h in hard_times if 0 < h < total]}), 2.0, keep={0.0, total})
    shown: list[int] = []

    def fill(a: float, b: float) -> None:
        if b - a < MIN_S and planner.slots:
            planner.slots[-1].end = round(b, 3)
            return
        edges = [a, *[c for c in cuts if a + MIN_S < c < b - MIN_S], b]
        for x, y in zip(edges, edges[1:]):
            for p in place_pictures(claims, x, y, profile, rng, shown, holds):
                shown.append(p.idea)
                family = claims.ideas[p.idea].family if p.idea >= 0 else "footage"
                planner.add(Slot(start=round(p.start, 3), end=round(p.end, 3), idea=p.idea if p.idea >= 0 else None,
                                 type=planner.choose_picture(p.start, p.end - p.start, family)))

    t = 0.0
    for anc in fixed:
        if anc.start - t > EPS:
            fill(t, anc.start)
        planner.add(Slot(start=round(anc.start, 3), end=round(anc.start + anc.duration, 3), type=anc.type,
                         tag=anc.tag, fixed=True, motion=anc.motion, overlay=anc.overlay))
        t = anc.start + anc.duration
    if total - t > EPS:
        fill(t, total)
    return _close(planner.slots, total)
