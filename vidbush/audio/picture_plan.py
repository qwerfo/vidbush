"""Plan the sounds the pictures call for (profile.sound.picture_sounds): when each plays, and why.

Beds follow the scene, not the cut: the sound that the longest run of neighbouring shots can share is chosen, it
holds through a short shot that shows nothing to hear, and different beds meet in a crossfade. Every choice passes
the same guards: a sound may not contradict the picture's season, hour or side of the door, may not name a thing
younger than the picture's period, and at a moment of loss only neutral air may play.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Callable, Collection, Optional

from ..judge.ruling_fill import _COLD, _MADE, _PEOPLE, _middle, shot_years
from ..models import Narration, ShotList
from ..shots.ideas import extract_years, norm_tokens
from . import sound_plan as sp
from . import elevenlabs_sfx
from .library import BED_GEN_SECONDS, BED_LOOP, Sound, review_rank
from .picture_sound import Fit, View, evidence, fits, sound_text, stem, subjects, things, view_of

LOSS_NEAR_S = 6.0  # words of loss this close to a shot are said over its picture
PRESENT = 1990  # a picture older than this is a period picture (ruling_fill draws the same line)
UNDATED_PERIOD = 1900  # an old picture with no year: nothing younger than this is assumed to fit

_LOSS = re.compile(
    r"\b(dead|dies?|died|dying|deaths?|deadly|kill(?:s|ed|ing)?|bur(?:y|ied|ial)|funerals?|graves?|graveyard|"
    r"cemeter\w+|coffins?|corpses?|mourn\w*|grie(?:f|v\w+)|widows?|orphans?|perish\w*|lost their lives|drown\w*|sank|"
    r"sinking|shipwreck\w*|wreck\w*|victims?|casualt\w+|wounded|massacre\w*|genocide|atrocit\w+|execut(?:ed|ion)\w*|"
    r"murder\w*|slaughter\w*|disasters?|catastroph\w+|traged\w+|tragic\w*|earthquakes?|famines?|starv\w+|epidemics?|"
    r"outbreaks?|plague|bomb\w*|torpedo\w*|explosions?|battles?|attack\w*|invasion|memorials?|suffer\w*|refugees?|"
    r"devastat\w+|destroyed|"
    # generous on purpose: a false hit costs a sound, a miss puts a cheering crowd under a hanging
    r"crash\w*|collaps\w*|hanged|hangings?|gallows|lynch\w*|burn(?:s|ed|t|ing)?|fires?|flames?|ablaze|inferno|flood\w*|"
    r"avalanches?|landslides?|hurricanes?|tornado\w*|cyclones?|tsunamis?|capsiz\w*|sinks?|sunk|lost at sea|missing|"
    r"slave\w*|enslave\w*|gassed|gassing|poison\w*|assassinat\w*|strangl\w*|stabb\w*|suicides?|tortur\w*|"
    r"bod(?:y|ies) (?:of|were|was|lay)|lifeless|fatal\w*|injur\w+|trapped|deport\w*|holocaust|"
    r"concentration camps?|terror\w*|riots?|ambush\w*|shelled|shelling|shrapnel|"
    r"(?:was|were|been|being|got|is|are) shot|shot (?:dead|down|at|him|her|them|himself|herself|and killed)|"
    r"shoot(?:s|ings?)?)\b", re.I)
# not neutral: a voice, a crowd, a machine or a blow; under a loss it would comment or make a show of it
_LIVELY = re.compile(r"\b(murmur\w*|chatter\w*|talking|voices?|cheer\w*|applau\w*|clap\w*|laugh\w*|footsteps?|footfall|"
                     r"music|engines?|motors?|machine\w*|guns?|shots?|bells?|storm\w*|thunder\w*|crash\w*|roar\w*|"
                     r"blast\w*|explo\w+|traffic)\b", re.I)
# when a thing became a common sound. A sound whose own record names one plays only over pictures at least that young.
_SINCE: list[tuple[int, "re.Pattern[str]"]] = [(year, re.compile(rf"\b(?:{words})\b", re.I)) for year, words in (
    (1830, r"trains?|locomotives?|railroads?|railways?|steamers?|steamships?"),
    (1880, r"typewriters?|telephones?|electric\w*"),
    (1910, r"cars?|motors?|motor\w+|trucks?|tractors?|tyres?|tires|tarmac|asphalt|highways?|diesel|aircraft|"
           r"a(?:ir|ero)planes?|propellers?|sirens?|traffic"),
    (1925, r"radios?|loudspeakers?|refrigerators?"),
    (1950, r"jets?|helicopters?|televisions?|chainsaws?|air condition\w*|vents?"),
    (1965, r"snowmobiles?|computers?|keyboards?"),
    (PRESENT, r"modern|present[- ]day|contemporary|phones?|drones?"))]
# states a picture and a sound cannot share: (in the picture's record, in the sound's)
_APART = [(re.compile(rf"\b(?:{a})\b", re.I) if isinstance(a, str) else a, re.compile(rf"\b(?:{b})\b", re.I), why)
          for a, b, why in (
    (_COLD, r"insects?|birds?|bird\w+|leaves|grass|grasses|flowing|lapping|rain|rivers?|streams?|rapids|waterfall",
     "a frozen picture"),
    (r"night|midnight|after dark|moonlit", r"daytime|by day|midday|daylight|birds?|birdsong", "a night picture"),
    (r"interior|indoors|inside|room|office|kitchen|classroom", r"outdoors|open air|wide sky|open country|wind",
     "a picture of an interior"),
    (r"exterior|outside|facade|aerial|from above", r"from inside|inside|indoors|footsteps|footfall|chatter|chattering",
     "a picture from outside or above"),
    (r"empty|deserted|abandoned", r"murmur|crowds?|chatter|people|footsteps|footfall|cheer\w*", "a deserted picture"))]


def _year(view: View) -> int:
    """The earliest year the picture's record, the planner or the words over it name; an undated old picture counts
    as UNDATED_PERIOD. The earliest one, because a sound must suit both the picture and the story."""
    c = view.shot.selected_candidate()
    thing = view.shot.real_thing
    own = extract_years(" . ".join([view.record, (c.date if c else ""), thing.date if thing else "", view.spoken]))
    years = [y for y in [*own, _middle(shot_years(view.shot)) or 0] if y >= 1400]  # below: a pixel count, a height
    old = any(w in f"{view.record} {view.shot.intent}".lower() for w in sp.PERIOD_WORDS)
    return min(years) if years else UNDATED_PERIOD if old else 0


def scene_views(shotlist: ShotList, narration: Narration) -> list[View]:
    out = []
    for s in shotlist.shots:
        v = view_of(s, narration.words)
        v.year = _year(v)
        near = " ".join(w.text for w in narration.words
                        if w.start < s.end + LOSS_NEAR_S and w.end > s.start - LOSS_NEAR_S)
        hit = _LOSS.search(" . ".join([near, s.intent, v.record]))
        v.loss = hit.group(0).lower() if hit else ""
        out.append(v)
    return out


def refused(sound: Sound, view: View) -> str:
    """Why this sound must not play over this shot, or ""."""
    text = sound_text(sound)
    if view.loss:
        lively = _LIVELY.search(text) or _PEOPLE.search(text) or _MADE.search(text)
        if lively:
            return f"a moment of loss ('{view.loss}'): only neutral air may play, not '{lively.group(0).lower()}'"
    if view.year:
        young = next(((y, m) for y, rx in _SINCE for m in [rx.search(text)] if m and view.year < y), None)
        if young:
            return f"'{young[1].group(0).lower()}' was not heard in {view.year}"
        dated = extract_years(text)
        if dated and view.year < min(dated) - 10:
            return f"a sound of {min(dated)} over a picture of {view.year}"
        if sound.key in sp.HUMAN_PLACES and view.year < PRESENT and not dated:
            return f"today's {sound.key.replace('_', ' ')} over a picture of {view.year}"
    for state, clash, why in _APART:
        hit = clash.search(text)
        if hit and state.search(view.record):
            return f"{why} has no '{hit.group(0).lower()}'"
    return ""


@dataclass
class PictureSound:
    kind: str  # bed | event | own
    start: float
    end: float
    sound: Sound
    shots: list[str]
    reason: str

    @property
    def cost_usd(self) -> float:
        """Estimated price of a sound that has to be made; 0 for one that exists."""
        s = self.sound
        seconds = BED_GEN_SECONDS if s.category == "bed" else max(1.0, s.seconds * 1.5)
        return round(seconds * elevenlabs_sfx.CREDITS_PER_SECOND * elevenlabs_sfx.USD_PER_CREDIT, 4) \
            if is_new(s) else 0.0


# ---------------------------------------------------------------- sounds the library does not hold

MAX_NEW = 3  # sounds one film may have made, the ones heard longest first
NEW = "new/"  # id of a sound that is only planned
MOMENT_SECONDS = 2.0
# Is there anything to hear at all? Only asked when no library sound fits, before money is planned: it never chooses
# a sound, the picture's own words do.
_STEADY = re.compile(
    r"\b(?:steam|war|battle|motor|sail|row|snow)?(ships?|boats?|steamers?|ferry|tugs?|trains?|locomotives?|engines?|"
    r"machinery|factory|sawmill|trucks?|cars?|traffic|aircraft|crowds?|cheering|applause|parade|waves|surf|sea|ocean|"
    r"waterfall|river|stream|rapids|rain|storms?|blizzard|wind|horses?|sleds?|cattle|sheep|herd|gulls?|birds?|"
    r"campfire|bonfire|fireworks)\b", re.I)
_DOES = r"ring\w*|toll\w*|chim\w*|blow\w*|sound(?:s|ing)|fir(?:es|ing)|strik\w+|slam\w*"
_THING = r"bells?|horns?|whistles?|cannons?|gavel|hammer|doors?|anvil"
_MOMENT = re.compile(rf"\b(?:(?:{_DOES})\b[^.;,]{{0,30}}\b({_THING})|({_THING})\b[^.;,]{{0,30}}\b(?:{_DOES}))\b", re.I)
_LEAD = re.compile(r"^\W*(?:(?:an?|the|authentic|genuine|real|archival|archive|historic\w*|black|and|white|colou?r|"
                   r"vintage|period|wide|close|aerial|clear|old)\s+)*(?:footage|photo\w*|film|shot|view|image|clip|picture)\s+"
                   r"(?:of|showing|shows)\s+", re.I)
_NAMES = re.compile(r"(?:\s+(?:in|at|of|near|on|from|to|off|the))*(?:\s+[A-Z][a-z]{2,})+")  # a sound has no address


def is_new(sound: Sound) -> bool:
    return sound.id.startswith(NEW)


def _for_this(sound: Sound) -> Sound:
    """A planned sound under a key of this very scene: another film's ship in a gale is no ship at a pier."""
    if not is_new(sound):
        return sound
    key = f"{sound.key}_{hashlib.sha1(sound.prompt.encode()).hexdigest()[:6]}"
    return sound.model_copy(update={"id": NEW + key, "place" if sound.category == "bed" else "effect": key})


def _made_for(view: View, found: "re.Match[str]", category: str) -> Sound:
    """The record of a sound to be made for what the picture shows, in the picture's own words. It is stored under
    this record, so the next film finds it by its description."""
    word = next(g for g in found.groups() if g).lower()
    word = word[:-1] if word.endswith("s") and not word.endswith("ss") else word
    said = next((p for p in re.split(r"[.;]", view.direct) if found.group(0) in p), found.group(0))
    scene = " ".join(_NAMES.sub("", _LEAD.sub("", said)).split())[:140].strip(" ,")
    era = f" in the {view.year // 10 * 10}s" if 0 < view.year < PRESENT else ""
    key = f"picture_{word}" + (f"_{view.year // 10 * 10}s" if era else "")
    if category == "bed":
        return Sound(id=NEW + key, file="", category="bed", place=key, name=f"{word.capitalize()}, steady",
                     depicts=f"the steady sound of a {word}{era}: {scene}", suits=f"pictures of a {word}",
                     seconds=BED_GEN_SECONDS, prompt=f"{scene}{era}, heard from close by. The steady natural sound of "
                     f"the {word} itself and the air around it. {BED_LOOP}")
    return Sound(id=NEW + key, file="", category="effect", effect=key, family="picture",
                 name=f"{word.capitalize()}, once", depicts=f"{scene}{era}, once", suits=f"pictures of a {word}", seconds=MOMENT_SECONDS,
                 prompt=f"{scene}{era}, heard from a short way off. The {word} sounding once and dying away, "
                        "the whole recording.")


# ---------------------------------------------------------------- beds

def _run(vs: list[View], ok: list[dict[str, Fit]], i: int, sound: Sound) -> list[int]:
    """The shots from i on that share this sound: a shot that shows nothing to hear is bridged up to BRIDGE_S, one the
    sound would contradict ends the run."""
    got = [i]
    for j in range(i + 1, len(vs)):
        if vs[j].shot.start - vs[got[-1]].shot.end > sp.BRIDGE_S or refused(sound, vs[j]):
            break
        if sound.id in ok[j]:
            got.append(j)
    return got


def plan_beds(vs: list[View], sounds: list[Sound], usable: Callable[[Sound], bool] = lambda s: True,
              made: Collection[str] = ()) -> tuple[list[PictureSound], list[dict[str, Any]]]:
    """(beds, what was left out and why). A shot no library sound fits, but whose picture shows something with a steady
    sound, asks for one to be made; at most MAX_NEW of those are planned, the ones earlier mixes of the film had made
    (made: their keys) included. None is made for a thing whose
    library sound was refused: a new one would contradict the picture in the same way."""
    weights = subjects(sounds)
    skipped: list[dict[str, Any]] = []
    ok: list[dict[str, Fit]] = []
    for v in vs:
        found = [(f, refused(f.sound, v)) for f in fits(v, sounds, weights)]
        ok.append({f.sound.id: f for f, why in found if not why})
        if found and not ok[-1]:
            skipped.append(_skip(v, found[0][0].sound, found[0][1]))
        steady = None if ok[-1] or v.why_not or v.loss else _STEADY.search(v.direct)
        if steady and not things(steady.group(0)) & {h for f, _ in found for h in f.hits}:
            new = _made_for(v, steady, "bed")
            if not refused(new, v):
                ok[-1][new.id] = Fit(new, 1.0, list(things(steady.group(0))))
    beds: list[PictureSound] = []
    i = 0
    while i < len(vs):
        runs = [(f, _run(vs, ok, i, f.sound)) for f in ok[i].values()]
        length = lambda run: float(vs[run[-1]].shot.end) - float(vs[i].shot.start)  # noqa: E731
        # the sound most of the scene can share, then the best match, a reviewed take before an unheard one
        runs.sort(key=lambda r: (-round(length(r[1]), 1), -(r[0].score - 0.2 * review_rank(r[0].sound.review_status))))
        best = next((r for r in runs if usable(r[0].sound)), None)
        if best is None or length(best[1]) < sp.MIN_PLACE_S:
            if best is not None:
                skipped.append(_skip(vs[i], best[0].sound, f"its setting holds {length(best[1]):.1f} s, under "
                                     f"{sp.MIN_PLACE_S:.0f} s: a bed would flicker"))
            i += 1
            continue
        fit, run = best
        beds.append(PictureSound("bed", float(vs[i].shot.start), float(vs[run[-1]].shot.end), _for_this(fit.sound),
                                 [vs[j].shot.id for j in run], f"the picture shows {evidence(vs[i], fit.hits)}"
                                 + (f"; {len(run)} shots share the setting" if len(run) > 1 else "")))
        i = run[-1] + 1
    heard: dict[str, float] = {}
    for b in beds:
        if is_new(b.sound):
            heard[b.sound.id] = heard.get(b.sound.id, 0.0) + b.end - b.start
    had = {NEW + key for key in made}
    longest = sorted(heard.keys() - had, key=lambda i: (-heard[i], i))
    kept = had | set(longest[:max(0, MAX_NEW - len(had))])
    for b in [b for b in beds if is_new(b.sound) and b.sound.id not in kept]:
        beds.remove(b)
        skipped.append({"t": b.start, "shot_id": b.shots[0], "sound_id": b.sound.id, "depicts": b.sound.depicts,
                        "why": f"a film may have at most {MAX_NEW} new sounds made"})
    sp.meet(beds)
    return beds, skipped


def _skip(v: View, sound: Optional[Sound], why: str) -> dict[str, Any]:
    return {"t": round(float(v.shot.start), 3), "shot_id": v.shot.id, "sound_id": sound.id if sound else "",
            "depicts": sound.depicts if sound else "", "why": why}


# ---------------------------------------------------------------- event effects

EVENT_SPACING_S = 60.0  # a single effect is rare: at most one a minute
EVENT_LEAD_S = 0.2  # after the cut, so the picture is seen before it is heard
EVENT_PAUSE_S = 0.4  # a pause between words this long can take the effect


def _landing(shot: Any, words: list[Any]) -> float:
    """Where in the shot an event effect starts: its longest pause between words, else just after the cut."""
    t0 = float(shot.start) + EVENT_LEAD_S
    inside = [w for w in words if w.end > t0 and w.start < shot.end]
    edges = [t0] + [w.end for w in inside]
    gaps = [(w.start - e, e) for e, w in zip(edges, inside)]
    length, at = max(gaps, default=(0.0, t0))
    return round(at if length >= EVENT_PAUSE_S else t0, 3)


def _acts(text: str) -> set[str]:
    """Stems of the words that say something happens (ringing, passing, tolls)."""
    return {stem(w) for w in norm_tokens(text) if (w.endswith(("ing", "ed")) and len(w) > 5) or re.fullmatch(_DOES, w)}


def _happens(sound: Sound, view: View, hits: list[str]) -> bool:
    """The picture shows the thing and what it does: a church with a tower does not ring."""
    acts = _acts(f"{sound.name} {sound.depicts}")
    return bool(acts & {stem(w) for w in norm_tokens(view.direct)}) and any(h not in acts for h in hits)


def plan_events(vs: list[View], sounds: list[Sound], words: list[Any], quiets: list[sp.QuietSpan],
                scenes: list[sp.SceneInfo], taken: list[float],
                usable: Callable[[Sound], bool] = lambda s: True, new_left: int = MAX_NEW, made: Collection[str] = ()
                ) -> tuple[list[PictureSound], list[dict[str, Any]]]:
    """Single effects for events a picture clearly shows. Clearly is the thing and what it does, both in what
    the picture itself is known to show, never in a video's title. None near a quiet clause, at a loss or in a scene
    about one; each sound plays once in a film. taken: the times of the graphic effects. new_left: how many sounds
    may still be made besides those of earlier mixes (made, their keys)."""
    weights = subjects(sounds)
    purpose = {s.id: s.purpose for s in scenes}
    out: list[PictureSound] = []
    skipped: list[dict[str, Any]] = []
    for v in vs:
        seen = View(v.shot, v.direct, v.direct, v.spoken, {w: x for w, x in v.words.items() if x == 1.0})
        found = [f for f in fits(seen, sounds, weights) if _happens(f.sound, v, f.hits)]
        moment = _MOMENT.search(v.direct) if not found and not v.why_not else None
        if moment:
            new = _for_this(_made_for(v, moment, "effect"))
            if new.key in made or sum(is_new(e.sound) and e.sound.key not in made for e in out) < new_left:
                found = [Fit(new, 1.0, list(things(moment.group(0))))]
        if not found:
            continue
        t = _landing(v.shot, words)
        loss = v.loss or ((m := _LOSS.search(purpose.get(v.shot.scene_id, ""))) and m.group(0).lower())
        why = (f"a moment of loss ('{loss}') gets no effect" if loss else
               "its moment is quiet" if any(q.start - sp.QUIET_GUARD_S - sp.QUIET_FADE_S <= t <= q.end + sp.LAND_S
                                            for q in quiets) else
               f"within {EVENT_SPACING_S:.0f} s of the previous one" if out and t - out[-1].start < EVENT_SPACING_S else
               "a graphic effect plays there" if any(abs(t - x) < sp.EFFECT_SPACING_S for x in taken) else "")
        fit = None
        if not why:
            free = [(f, refused(f.sound, v)) for f in found if f.sound.id not in {e.sound.id for e in out}]
            fit = next((f for f, no in free if not no and usable(f.sound)), None)
            why = next((no for _, no in free if no), "its sound has played or cannot be used")
        if fit is None:
            skipped.append(_skip(v, found[0].sound, why))
            continue
        out.append(PictureSound("event", t, round(t + fit.sound.seconds, 3), fit.sound, [v.shot.id],
                                f"the picture shows {evidence(v, fit.hits)}"))
    return out, skipped
