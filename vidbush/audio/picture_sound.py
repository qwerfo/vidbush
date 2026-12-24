"""Which sound belongs to a picture: the picture's own record matched against what each library sound depicts.

Off by default (profile.sound.picture_sounds). The picture carries the evidence, in two strengths: a photograph's
title and description and what the judge saw count in full, a video's title and description count half, because
they describe the whole video and not the clip. The words spoken over the shot lift that half and choose between
sounds that already match; they never bring in a sound the picture does not show. A refused picture, a made picture
(an AI still, an illustration) and a view of a document or map show nothing that could be heard.

A sound's subject is what its record says again and again (key, name, depicts, suits, prompt), weighed by how rare
the word is among the library's kinds of sound. No table ties a picture subject to a sound.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Iterable

from ..judge.classic_rulings import picture_evidence
from ..judge.judge import is_real
from ..judge.ruling_fill import _NAMED, _NOT_SHOWN, _UNREAL, _VERDICT
from ..models import PANEL_LAYOUT_KINDS, Shot, Word
from ..shots.ideas import _STYLE_WORDS, STOP, norm_tokens
from . import sound_plan as sp
from .library import Sound

FIT = 0.6  # a match carries at least this share of the weight of the sound's leading subject word
WEAK = 0.5  # a word only a video's title or description says
WEAK_SPOKEN = 0.8  # the same word when the narration says it over the shot too
RECORD_CHARS = 300  # of a video's description: what follows is links and channel text

# words that say how, where or when something is, never what it is: they match anything
_PLAIN = set("""air alone ambience ambient audible background bed beside beyond bright broad busy calm central clean
cold coming continuous day daytime deep dense different distance distant dry early empty evening face facing faint far
few first foreground front full gentle going good great half heard heavy high hour huge inside large last late left
level light listener little local long loop loopable low main massed midday middle morning move movement near nearby
new next night noon normal occasional old open other outdoor outdoors outside passing past people person place present
private quiet ready right round same seamless seen set show side sit slow small soft somewhere sound stand state
steady still strong surround tall thin throughout time two unhurried vast view visible warm way wide young""".split())


def stem(word: str) -> str:
    """The word without its ending (crowds, cheering, harbour and harbor meet), short words kept whole."""
    w = word.replace("our", "or")
    w = w[:-3] + "y" if w.endswith("ies") and len(w) > 5 else w
    for end in ("ing", "ed", "es", "s", "y", "e"):
        if w.endswith(end) and not w.endswith("ss") and len(w) - len(end) >= (4 if end in ("ing", "ed", "y") else 3):
            return w[: -len(end)]
    return w


_PLAIN_STEMS = {stem(w) for w in _PLAIN}


def things(text: str) -> set[str]:
    """Stems of the words of a text that name things or actions."""
    return {stem(w) for w in norm_tokens(text)
            if len(w) > 2 and w.isalpha() and w not in STOP and w not in _STYLE_WORDS and w[:5] not in _VERDICT
            and stem(w) not in _PLAIN_STEMS}


def same(a: str, b: str) -> bool:
    """One word, or a compound that starts with it (snowfield is snow, riverbank is river; window is not wind)."""
    a, b = sorted((a, b), key=len)
    return a == b or (len(a) >= 4 and len(b) - len(a) >= 4 and b.startswith(a))


# ---------------------------------------------------------------- the picture

@dataclass
class View:
    """What one shot shows and says, as far as sound is concerned."""
    shot: Shot
    direct: str = ""  # what the picture itself is known to show
    record: str = ""  # direct plus a video's own title and description
    spoken: str = ""  # the words over the shot
    words: dict[str, float] = field(default_factory=dict)  # stem of a shown thing -> strength of the evidence
    why_not: str = ""  # why the picture gives no evidence
    year: int = 0  # the earliest year its record or its moment names, 0 when none
    loss: str = ""  # the word of death or disaster said, shown or meant around it


def _full_frame(shot: Shot) -> bool:
    lay = shot.layout
    return shot.type.value not in sp.PLACE_TYPES or (
        lay is not None and (lay.kind not in PANEL_LAYOUT_KINDS or lay.presentation in (None, "full")))


def view_of(shot: Shot, words: Iterable[Word]) -> View:
    v = View(shot, spoken=" ".join(w.text for w in words if w.start < shot.end and w.end > shot.start))
    c = shot.selected_candidate()
    if _full_frame(shot) or c is None:
        v.why_not = "a full frame graphic" if _full_frame(shot) else "no picture chosen"
        return v
    if c.reject_reason or "anachronism" in c.flags:
        v.why_not = f"the judge refused the picture ({c.reject_reason or 'anachronism'})"
        return v
    if not is_real(c):
        v.why_not = "a made picture: a sound would sell it as a recording"
        return v
    v.direct = picture_evidence(c).strip()
    title = " ".join([c.title, c.description[:RECORD_CHARS]]) if c.media == "video" else ""
    v.record = f"{v.direct} . {title}".strip(" .")
    if not v.record:
        v.why_not = "the picture's record says nothing"
    elif _UNREAL.search(v.record):
        v.why_not = "a drawing, a film scene or a screen, not a record of the real thing"
    elif any(sp._word_re(n).search(part[:40].lower()) for part in (c.title, c.judge_reason) for n in sp.NOT_A_PLACE):
        v.why_not = "a view of an object, document, map or portrait"
    if v.why_not:
        return v
    said = things(v.spoken)
    v.words = {w: WEAK_SPOKEN if any(same(w, s) for s in said) else WEAK for w in things(title)}
    v.words.update(dict.fromkeys(things(v.direct), 1.0))
    return v


# ---------------------------------------------------------------- the sounds

def sound_text(s: Sound) -> str:
    """What a sound's record says it is, without what it says is not in it ('no music, no speech')."""
    return " . ".join(_NOT_SHOWN.sub(" ", t) for t in (s.name, s.depicts, s.suits) if t)


def subjects(sounds: Iterable[Sound]) -> dict[str, dict[str, float]]:
    """Per sound id, the weight of every thing its record names: how many of its fields say it, times how rare the
    word is among the kinds of sound (takes of one kind count once)."""
    sounds = list(sounds)
    said: dict[str, dict[str, int]] = {}
    kinds: dict[str, set[str]] = {}
    for s in sounds:
        prompt = s.prompt if s.prompt != s.depicts else ""
        texts = [s.key.replace("_", " "), s.name, s.depicts, s.suits, prompt]
        count: dict[str, int] = {}
        for t in texts:
            for w in things(_NAMED.sub(" ", _NOT_SHOWN.sub(" ", t))):
                count[w] = count.get(w, 0) + 1
        said[s.id] = count
        for w in count:
            kinds.setdefault(w, set()).add(s.key)
    n = len({s.key for s in sounds})
    return {i: {w: c * math.log(1 + n / len(kinds[w])) for w, c in count.items()} for i, count in said.items()}


@dataclass
class Fit:
    sound: Sound
    score: float  # 1.0 is the whole weight of the sound's leading subject
    hits: list[str]  # the picture's words that matched, strongest first


def fits(view: View, sounds: Iterable[Sound], weights: dict[str, dict[str, float]]) -> list[Fit]:
    """The sounds the picture shows, best first. The narration only orders them."""
    said, out = things(view.spoken), []
    for s in sounds:
        w = weights[s.id]
        if not w:
            continue
        got: dict[str, float] = {}  # picture word -> weight; one picture word counts once per sound
        for mine, strength in view.words.items():
            best = max((x for theirs, x in w.items() if same(mine, theirs)), default=0.0)
            if best:
                got[mine] = strength * best
        score = sum(got.values()) / max(w.values())
        if score >= FIT:
            spoken = 0.1 * sum(any(same(t, x) for x in said) for t in w)
            out.append(Fit(s, round(score + min(spoken, 0.3), 2), sorted(got, key=got.get, reverse=True)))
    return sorted(out, key=lambda f: -f.score)


def evidence(view: View, hits: Iterable[str]) -> str:
    """The matched words as the picture's record writes them, for the reason line."""
    out: list[str] = []
    for w in norm_tokens(view.record):
        if stem(w) in set(hits) and w not in out:
            out.append(w)
    return ", ".join(out[:4])

