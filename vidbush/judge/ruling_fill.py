"""What an AI still that breaks a ruling becomes when the shot has no fitting real picture of its own
(judge/classic_rulings.py calls this; the clause planner has its own fill in plan/live.py).

Everything comes from what the film already holds: the narration words and the judged candidates of every shot.
No search and no judge call.
- layout: only when the words of the shot hold something to lay out. A counted number with its unit or a date goes
  over a real picture of the film, two or more named places go on a map. The text is the figure, the date or the
  place names, never the sentence.
- film_pick: a real picture from the whole film. A picture the judge scored as junk (under LOOSE_MIN), or refused for
  anything but its subject, is never used, nor one of another period, nor one shown within a minute before or after.
  It shares the shot's subject (two weighty words or more), else it shows the setting: the same scene of the
  narration or the place the film is about. A portrait stands only for the person it names, and a picture of another
  place or season stands for nothing.
- repeats: an asset is on screen in at most ASSET_SHOWN_MAX shots, and a repeat shows other seconds of the clip or
  another framing of the still (view). Film.most and Film.same_view hold what is allowed while one shot is repaired:
  classic_rulings.fix loosens them step by step when nothing else serves.
- split: a long still keeps at most AI_HOLD_MAX_S, cut on a spoken word, and a real picture takes the rest.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Optional, Sequence

from ..models import Candidate, LayoutElement, LayoutKind, LayoutSpec, MotionKind, Shot, ShotType, SourceKind
from ..plan import vocab as V
from ..plan.live import can_cover, timeless
from ..plan.numbers import spoken_numbers
from ..shots import ideas as I
from .judge import candidate_branding, is_real

LOOSE_MIN = 30.0  # under this the judge saw no relation at all: junk, never used
FILM_MIN = 45.0  # a picture borrowed from another part of the film was at least usable where it was judged
PIECE_MIN_S = 2.0  # neither part of a split is shorter
SMALL_STILL_S = 4.0  # render/holds.SMALL_STILL_MAX_S: a small still is on screen no longer
LAYOUT_GAP_S = 30.0  # graphics made here keep this distance from any other graphic
PERIOD_YEARS = 10
COLOUR_YEAR = 1950  # before this colour film of people was rare outside archives
JUNK_MAX = 15.0  # at or under this the judge named another subject outright: any setting picture serves better
DARK_MAX = 28.0  # mean brightness (0 to 255) under which a picture reads as a black screen
GREEN_MIN = 0.18  # share of leaf green in a frame that says summer
COLOUR_MIN = 6.0  # mean colour difference (0 to 255) left after the overall tint is removed
MIN_FIT = 0.12  # share of the shot's subject words a borrowed picture must carry
SETTING_DEG = 12.0  # a place this near the setting belongs to it
GRID_MAX = 24  # more tiles than this are too small to count
SEASON_S = 30.0  # narration either side that tells the season
SUBJECT_WORDS = 2  # one shared noun ('school') is not a shared subject
TITLE_SHARE = 0.4  # of its title's words: two words of a long title are chance ('... with the Low Fuel Light')
MAIN_PLACE_SAID = 3  # a place the narration names this often is the film's setting everywhere

_NOT_SHOWN = re.compile(r"\b(?:no|not|none|nor|neither|never|without|lacks?|lacking|missing|miss(?:es)?|avoids?|"
                        r"avoiding|free of|rather than|instead of|fails?)\b.*?(?:[.;,]|\bbut\b|$)", re.I)
_UNREAL = re.compile(r"\b(cartoon|animat\w+|illustrat\w+|styli[sz]ed|drawing|drawn|painting|artwork|re-?enact\w*|"
                     r"recreat\w+|feature film|movie|scale model|toy|ai[- ]generated|artificial intelligence|midjourney|video game|cgi|render(?:ed)?|screenshot|index card)\b", re.I)
_MODERN = re.compile(r"\b(modern|contemporary|present[- ]day|smartphones?|drone|holiday|vlog)\b", re.I)
_PORTRAIT = re.compile(r"\b(portrait|headshot|mugshot|poses|posing)\b", re.I)
_MADE = re.compile(r"\b(ships?|cutters?|tankers?|USCGC|coast guard|escort\w*|icebreakers?|boats?|vessels?|planes?|aircraft|cars?|trucks?|roads?|streets?|"
                   r"buildings?|houses|lighthouses?|stadiums?|football|bridges?|trains?|ferry|ferries|barges?|soldiers?|crowds?)\b", re.I)
_PEOPLE = re.compile(r"\b(man|men|woman|women|people|person|soldiers?|troops|officers?|crew\w*|sailors?|crowds?|child|"
                     r"children|figures?|faces?|actors?)\b", re.I)
_COLD = re.compile(r"\b(snow\w*|ice|icy|frozen|freez\w+|frost\w*|winter\w*|blizzard|below zero|fifty below|sub-?zero)\b", re.I)
_WARM = re.compile(r"\b(green|summer\w*|lush|sunny|wildflowers?|tropical)\b", re.I)
_NAMED = re.compile(r"(?<![.!?] )(?<!^)\b[A-Z][a-z]{2,}")
_WW1 = re.compile(r"\b(WWI|WW1|World War I|World War One|First World War|Great War)\b", re.I)
# words of the judge's own language: they say how good a picture is, not what it shows
_VERDICT = {w[:5] for w in ("authentic archival archive footage photo photograph picture image period correct matches "
                            "matching fits suits supports narration subject brief spoken mention scene shot clip clear "
                            "wide close view aerial strong direct directly black white historic genuine modern text "
                            "showing visible frame keyframes real world war").split()}
_MODIFIED = {"fewer", "less", "under", "over", "than", "least", "most", "to", "nearly", "almost", "every", "per"}
_PLURAL_UNITS = {"men", "women", "people", "children", "feet", "percent", "aircraft"}
_FILLS = {"need", "needs", "take", "takes", "fit", "fits", "fill", "fills", "equal", "equals", "hold", "holds"}
_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"}


def _stems(text: str) -> set[str]:
    return {w[:5] for w in I.norm_tokens(text) if w not in I.STOP and len(w) > 2 and w not in I._STYLE_WORDS}


def shown_text(c: Candidate) -> str:
    """What the judge and the record say the picture shows, without what the judge says it does not show. The
    title of a video describes the whole video, but its words still place it (Dunkirk 1940)."""
    own = c.description if c.media == "image" else ""
    return " ".join([c.title, own, _NOT_SHOWN.sub(" ", c.judge_reason)])


def shot_years(s: Shot) -> list[int]:
    """Years the planner wrote for the moment: the still prompt's period, the brief and the searches."""
    return I.extract_years(" . ".join([s.ai_prompt[-160:], s.intent, *s.must_show, *s.queries]))


def _middle(years: Sequence[int]) -> Optional[int]:
    return sorted(years)[len(years) // 2] if years else None


@dataclass
class Asset:
    cand: Candidate
    donor: Shot
    words: set[str]
    year: Optional[int]
    timeless: bool
    title: set[str] = field(default_factory=set)  # stems of its own record: what it is, not what it was judged for
    places: set[str] = field(default_factory=set)  # places its own record names
    portrait: bool = False
    text: str = ""
    staged: Optional[bool] = None  # read from a frame when first needed
    look: Optional[tuple[float, float]] = None  # (mean brightness, share of green), read when first needed
    dated: Optional[int] = None  # the year its own record gives, not the year of the shot it was found for


@dataclass
class Film:
    """The film's own usable real pictures, each once with its best verdict, and the narration words."""
    assets: dict[str, Asset] = field(default_factory=dict)
    scenery: dict[str, Asset] = field(default_factory=dict)  # assets, and those from LOOSE_MIN up: the setting step only
    words: Sequence[Any] = ()
    weight: dict[str, float] = field(default_factory=dict)
    creatures: frozenset[str] = frozenset()  # people and animals named like places
    centre: list[tuple[float, float]] = field(default_factory=list)
    setting: set[str] = field(default_factory=set)  # the place the narration names most
    most: float = V.ASSET_SHOWN_MAX  # shots an asset may be on screen in, the one being filled included
    worth: dict[tuple, float] = field(default_factory=dict)  # _worth, asked again at every step a limit loosens
    same_view: bool = False  # a repeat may show the very same seconds or framing
    may_make: bool = True  # classic_rulings.fix has not asked for a new AI still for its shot yet


def usable(c: Candidate, donor: Shot, least: float = LOOSE_MIN) -> bool:
    """A real file the judge scored `least` or more and refused for nothing but its subject."""
    return (is_real(c) and bool(c.local_path) and (c.score or 0.0) >= least
            and (c.reject_reason or "wrong_subject").strip() == "wrong_subject" and "anachronism" not in c.flags
            and not candidate_branding(c, donor))


def _flat(text: str) -> str:
    return f" {' '.join(I.norm_tokens(text))} "


def _hits(text: str, not_places: frozenset[str] = frozenset()) -> list[Any]:
    from ..mg import geo
    try:
        return geo.find_place_hits(text, not_places)
    except Exception:  # noqa: BLE001  the bundled places could not be read: no place is known
        return []


def places_in(text: str, not_places: frozenset[str] = frozenset()) -> set[str]:
    """The places the text names, normalised."""
    return {" ".join(I.norm_tokens(h.name)) for h in _hits(text, not_places)}


def far_places(film: "Film", text: str) -> set[str]:
    """The places the text names that lie outside the film's own setting (Nome is in Alaska, Hawaii is not)."""
    from ..mg.geo import distance_deg
    return {" ".join(I.norm_tokens(h.name)) for h in _hits(text, film.creatures)
            if film.centre and all(distance_deg((h.lat, h.lon), c) > SETTING_DEG for c in film.centre)}


def unreal(c: Candidate) -> bool:
    """Its own record or the judge calls it generated, drawn, staged or a screenshot: no real picture, whatever
    source it came from."""
    return bool(_UNREAL.search(_NOT_SHOWN.sub(" ", c.judge_reason) + " " + c.title))


def film_of(shots: Sequence[Shot], words: Sequence[Any] = ()) -> Film:
    from .director_loop import asset_key
    film = Film(words=words)
    from ..mg.geo import creature_names
    from ..visuals.ai_images import places_named
    text = narration = " ".join(w.text for w in words)
    said = _flat(text)
    film.creatures = frozenset(creature_names(text))
    hits = {" ".join(I.norm_tokens(h.name)): h for h in _hits(text, film.creatures)}
    counts = {p: said.count(f" {p}") for p in hits}
    film.setting = {p for p, n in counts.items() if n >= MAIN_PLACE_SAID and n == max(counts.values())}
    film.centre = [(hits[p].lat, hits[p].lon) for p in film.setting]
    for s in shots:
        for c in s.candidates:
            if not usable(c, s, LOOSE_MIN) or unreal(c):
                continue
            k = asset_key(c)
            if k in film.scenery and (film.scenery[k].cand.score or 0.0) >= (c.score or 0.0):
                continue
            text = shown_text(c)
            own = c.title + " . " + (c.description if c.media == "image" else "")
            named = [1916] if _WW1.search(text) else [y for y in I.extract_years(own) if y >= 1800]
            still = timeless({"shows": text, "people": {"count": 0}}) and not _MADE.search(text)
            film.scenery[k] = Asset(c, s, _stems(text), _middle(named) or _middle(shot_years(s)), still,
                                   _stems(own), places_in(own), bool(_PORTRAIT.search(text)), text)
            film.scenery[k].dated = _middle(named)
            film.scenery[k].places |= {_flat(n).strip() for t in (c.title, c.title[:1].lower() + c.title[1:])
                                       for n in places_named(t, narration)}  # 'Visit Maine': the first word is no name
    for a in film.scenery.values():
        a.places |= {p for p in film.setting if f" {p} " in _flat(a.cand.title)}  # 'river alaska drone'
    film.assets = {k: a for k, a in film.scenery.items() if (a.cand.score or 0.0) >= FILM_MIN}
    n = len(film.assets)
    for w in {w for a in film.assets.values() for w in a.words}:
        film.weight[w] = math.log((n + 1) / (1 + sum(w in a.words for a in film.assets.values()))) + 0.2
    return film


def spoken(film: Film, start: float, end: float) -> list[Any]:
    return [w for w in film.words if w.start >= start - 0.05 and w.start < end - 0.05]


def _proper(s: Shot) -> set[str]:
    """Names the planner wrote for the shot (its setting): capitalised words that do not open a sentence."""
    text = " . ".join([s.intent, *s.must_show, *s.queries])
    return {w[:5].lower() for w in re.findall(r"(?<![.!?] )(?<!^)\b([A-Z][a-z]{3,})", text)}


def staged(a: Asset) -> bool:
    """A colour clip of people from a video site standing for the years before colour film was common: a feature
    film or a re-enactment. Archive sources keep their colour footage."""
    if a.staged is None:
        a.staged = (a.cand.source in (SourceKind.youtube, SourceKind.webimage) and _PEOPLE.search(a.text) is not None
                    and _colourful(a.cand))
    return a.staged


def _pixels(c: Candidate) -> Any:
    """The picture, or a clip's middle keyframe, small, as an RGB array; None when it cannot be read."""
    import numpy as np
    from PIL import Image
    try:
        im = Image.open(c.local_path if c.media == "image" else c.keyframes[len(c.keyframes) // 2])
        return np.asarray(im.convert("RGB").resize((96, 54)), dtype=float)
    except Exception:  # noqa: BLE001  no readable keyframe: the other checks decide
        return None


def look(a: Asset) -> tuple[float, float]:
    """(mean brightness, share of leaf green) of the picture; an unreadable one is neither dark nor green."""
    if a.look is None:
        px = _pixels(a.cand)
        if px is None:
            a.look = (255.0, 0.0)
        else:
            r, g, b = px[..., 0], px[..., 1], px[..., 2]
            a.look = (float(px.mean()), float(((g > b * 1.25) & (g >= r * 0.95) & (g > 35)).mean()))
    return a.look


def _colourful(c: Candidate) -> bool:
    """The picture, or a clip's middle keyframe, has more colour than a tinted or toned black and white picture."""
    import numpy as np
    px = _pixels(c)
    if px is None:
        return False
    # a single tint has the same hue everywhere: measure colour after the mean tint is taken off
    chroma = px - px.mean(axis=2, keepdims=True)
    return float(np.abs(chroma - chroma.mean(axis=(0, 1))).mean()) > COLOUR_MIN


def period_ok(s: Shot, a: Asset, scene_years: Sequence[int] = ()) -> bool:
    """The picture is of the shot's period: years within PERIOD_YEARS, or a landscape time does not change. A
    shot with no period is the present: a dated historical picture never stands for it."""
    want = _middle(shot_years(s))
    if a.timeless:
        old = want or _middle(scene_years)
        # a landscape does not age, but a record that gives today's year is news of today ('The 2020 census in ...')
        return not (old and old < 1990 and a.dated and a.dated - old > PERIOD_YEARS)
    if want is None and scene_years and (_MADE.search(a.text) or _middle(scene_years) < 1990):
        want = _middle(scene_years)  # an old scene shows nothing of today but a landscape
    if want is None or want >= 1990:
        return a.year is None or a.year >= 1990
    if _MODERN.search(_NOT_SHOWN.sub(" ", a.cand.judge_reason)):
        return False
    return a.year is not None and abs(a.year - want) <= PERIOD_YEARS and not (want < COLOUR_YEAR and staged(a))


Showing = tuple[Shot, Candidate, bool]  # (shot, picture, plain: not inside or under a full layout)


def on_screen(shots: Sequence[Shot], skip: Sequence[Shot] = ()) -> dict[str, list[Showing]]:
    """Every showing of every asset, in the order of the shots: a shot's pick, and the pictures inside its layout."""
    from .classic_rulings import _pick
    from .director_loop import asset_key
    out: dict[str, list[Showing]] = {}
    pool: dict[str, Candidate] = {}
    for t in shots:
        if any(t is x for x in skip):
            continue
        pick = _pick(t)
        found = {asset_key(pick): (t, pick, not full_layout(t))} if pick is not None else {}
        for e in t.layout.elements if t.layout is not None else ():
            if e.picture and (pick is None or e.picture != pick.id):
                pool = pool or {c.id: c for x in shots for c in x.candidates}
                if e.picture in pool:
                    found.setdefault(asset_key(pool[e.picture]), (t, pool[e.picture], False))
        for k, showing in found.items():
            out.setdefault(k, []).append(showing)
    return out


def _near(showings: Sequence[Showing], start: float, end: float) -> bool:
    return any(t.start < end + V.REPEAT_GAP_S and t.end > start - V.REPEAT_GAP_S for t, _, _ in showings)


def shown_near(shots: Sequence[Shot], key: str, start: float, end: float, skip: Sequence[Shot] = ()) -> bool:
    """The asset is on screen less than REPEAT_GAP_S before start or after end."""
    return _near(on_screen(shots, skip).get(key, ()), start, end)


@lru_cache(maxsize=512)
def _crop(path: str, w: int, h: int, framing: str) -> Optional[tuple[float, ...]]:
    """The window visuals/derive.py will show for this framing; None for the whole picture, also when it is too small
    to crop or every window would cut a face."""
    import cv2

    from ..visuals.derive import framing_crop
    try:
        got = framing_crop(path, w, h, framing)
    except (ValueError, cv2.error):  # unreadable
        return None
    return tuple(got) if got else None


def _framed(c: Candidate, framing: str) -> str:
    """The framing the viewer sees when c is shown in this one."""
    from ..visuals.derive import SCALES, _dims
    return framing if framing in SCALES and _crop(c.local_path, *_dims(c), framing) else "full"


def view(showings: Sequence[Showing], s: Shot, c: Candidate, length: float) -> Optional[tuple[float, str]]:
    """(in point, framing) that shows c for length seconds in s unlike every other showing of it: other seconds of the
    clip, another framing of the still. Its own when nothing clashes, None when there is no other view."""
    from .director_loop import _timeline
    others = [(t, o) for t, o, plain in showings if plain and o.media == c.media]
    if not others or full_layout(s):
        return c.in_point, s.framing
    if c.media == "image":
        used = {_framed(o, t.framing) for t, o in others}
        for f in (s.framing, "full", "tight", "detail"):
            if f not in used and _framed(c, f) == f:
                return c.in_point, f
        return None
    family, offset = _timeline(c)
    taken = []
    for t, o in others:
        f, by = _timeline(o)
        if f != family:  # another file of the same address: its seconds cannot be told apart
            return None
        taken.append((o.in_point + by - offset, o.in_point + by - offset + t.duration))
    free = lambda at: all(at >= b - 0.05 or at + length <= a + 0.05 for a, b in taken)  # noqa: E731
    if free(c.in_point):
        return c.in_point, s.framing
    from ..plan.live import _file_s
    last = _file_s(c) - length
    for at in [b for _, b in taken] + [a - length for a, _ in taken]:
        if -0.05 <= at <= last + 0.05 and free(at):
            return round(max(0.0, at), 3), s.framing
    return None


def apply_view(shots: Sequence[Shot], s: Shot, earlier: bool = False) -> bool:
    """s shows its pick unlike the other showings of it (earlier: only those before s). False, and nothing changed,
    when it has no other view."""
    from .classic_rulings import _key, _pick
    c = _pick(s)
    if c is None:
        return True
    others = [x for x in on_screen(shots, skip=(s,)).get(_key(s), ()) if not earlier or x[0].start < s.start]
    got = view(others, s, c, s.duration)
    if got is None:
        return False
    at, framing = got
    if at != c.in_point:
        c.in_point, c.out_point = at, round(at + s.duration, 3)
    if c.media == "image":  # also when the framing stays: a shot planned tight has no window yet
        from ..visuals.derive import _dims
        s.framing = framing  # type: ignore[assignment]
        crop = _crop(c.local_path, *_dims(c), framing)
        c.crop = list(crop) if crop else None  # the visuals stage sets the same one; a later fill relies on this
    return True


def allowed(film: Film, shots: Sequence[Shot], s: Shot, c: Candidate, start: float, end: float) -> bool:
    """c may be shown over [start, end) of s: not within a minute, not too often, and unlike its other showings."""
    from .director_loop import asset_key
    shown = on_screen(shots, skip=(s,)).get(asset_key(c), [])
    return not shown or (len(shown) < film.most and not _near(shown, start, end)
                         and (film.same_view or view(shown, s, c, end - start) is not None))


def holds(c: Candidate, start: float, end: float, earlier: float = 0.0) -> bool:
    """c may stay on screen over [start, end): at most HOLD_FILL_MAX_S, a small still SMALL_STILL_S, and a video
    has the frames."""
    from ..render.segment import small_still
    limit = V.HOLD_FILL_MAX_S
    if c.media == "image" and c.width and c.height and small_still(c.width, c.height, 1920, 1080):
        limit = SMALL_STILL_S
    return end - start <= limit + 1e-6 and can_cover(c, start, end, earlier=earlier)


def _around(film: Film, s: Shot, start: float, end: float) -> str:
    """The words that tell the season of [start, end): the narration around it and the shot's own brief."""
    return " ".join([w.text for w in spoken(film, start - SEASON_S, end + SEASON_S)]
                    + [w.text for w in spoken(film, start - 1.0, end + 1.0)] + [s.intent, *s.must_show, s.ai_prompt, *s.queries])


def _season_clash(around: str, a: Asset) -> bool:
    return bool(_COLD.search(around)) and (look(a)[1] >= GREEN_MIN or bool(
        _WARM.search(_NOT_SHOWN.sub(" ", a.cand.title + " . " + a.cand.judge_reason))))


def _setting(film: Film, s: Shot, a: Asset, start: float, end: float) -> float:
    """The last fill of all: a landscape, or a picture whose own record names the film's setting, of the right
    season (period_ok checked the period). Under any value fit gives."""
    if a.portrait or _season_clash(_around(film, s, start, end), a) or (a.places and not a.places & film.setting):
        return 0.0
    return (a.cand.score or 0.0) / 1e5 if a.timeless or a.places & film.setting else 0.0


def fit(film: Film, s: Shot, a: Asset, start: float, end: float, last: bool = False) -> float:
    """How well a film picture serves the words spoken over [start, end) of shot s: over 1 when it shares their
    subject, over 0 when it only shows the setting, 0 when it does neither. last: the words are in a far place the film
    has no picture of, so one that shows a word of the subject serves wherever it was taken (a dog team for a dog)."""
    said = " ".join(w.text for w in spoken(film, start - 1.0, end + 1.0))
    brief = " ".join([said, s.intent, *s.must_show])
    want = _stems(brief) - _VERDICT
    brief_words = _stems(" ".join([s.intent, *s.must_show]))
    names = {w[:5] for w in I.norm_tokens(said)}
    if a.portrait and not names & {w[:5].lower() for w in re.findall(r"\b[A-Z][a-z]{3,}", a.cand.title)}:
        return 0.0
    far = far_places(film, said)
    if a.places and film.words and not last:
        # words that name a place far off take a picture of that place; otherwise one of the scene's or the film's own
        scene = _flat(" ".join([brief, *s.queries]))
        if not (a.places & far if far else any(p in film.setting or f" {p} " in scene for p in a.places)):
            return 0.0
    around = _around(film, s, start, end)
    if _season_clash(around, a):
        return 0.0
    here = {w[:5] for p in film.setting for w in p.split()} | _proper(s)
    total = sum(film.weight.get(w, 0.0) for w in want)
    shared = want & a.words
    share = sum(film.weight[w] for w in shared) / total if total else 0.0
    # its own title says where it is; the judge's words name the place it was wanted for
    # ('Visitor Hall Display' is not in the Pro Football Hall of Fame: a name counts only as a whole place)
    named = places_in(" . ".join([s.intent, *s.must_show, *s.queries]), film.creatures)
    place = bool({w[:5] for p in film.setting | named for w in p.split()} & _stems(a.cand.title)) or bool(
        _proper(s) & _stems(a.cand.title) and a.donor.scene_id == s.scene_id)
    near = 0.15 if a.donor.beat_id == s.beat_id else 0.08 if a.donor.scene_id == s.scene_id else 0.0
    value = share + near + (0.1 if place else 0.0) + (a.cand.score or 0.0) / 400
    common = (shared - here) & a.title & brief_words
    if last:
        one = lambda ws: {w.rstrip("s") for w in ws}  # noqa: E731  dog, dogs
        seen = one(_stems(_NOT_SHOWN.sub(" ", a.cand.judge_reason)))  # a title says much that is not on screen
        common = one(want - here) & one(a.title) & one(brief_words) & seen
        return value if far and common and not a.portrait else 0.0
    if share >= MIN_FIT and len(common) >= max(SUBJECT_WORDS, TITLE_SHARE * len(a.title - here)):
        return 1.0 + value
    if far and not a.places & far:
        # the words are elsewhere: only a landscape that names no place and has not the setting's cold
        plain = a.timeless and not _NAMED.search(a.cand.title + " " + a.cand.judge_reason) and not _COLD.search(a.text)
        if plain:
            return value
        if a.places:
            return 0.0
        # last choice, below any other: a picture of the film's place that carries one word of the shot's subject
        return 0.5 * value if common and place and not a.portrait else 0.0
    if a.portrait or not (place or (near and a.timeless)):
        return 0.0
    cold = bool(_COLD.search(around)) and bool(_COLD.search(a.text))
    return value + (0.1 if a.timeless else 0.0) + (0.15 if cold else 0.0)


def full_layout(s: Shot) -> bool:
    """The shot's layout fills the frame: what lies under it is hidden, or darkened as its ground."""
    from ..plan.emit import _full_layout
    return _full_layout(s) and not s.layout.run  # one that goes on over several shots is always a panel


def _beside(shots: Sequence[Shot], s: Shot, key: str, c: Candidate, length: float) -> Optional[float]:
    """In point for a second shot in a row of the footage the previous shot plays: it runs on where that one
    stops. None when it is not that footage, is already the second, or has no frames left."""
    from .classic_rulings import _key, _one_graphic
    i = next((k for k, t in enumerate(shots) if t is s), 0)
    prev = shots[i - 1] if i else None
    if prev is None or c.media != "video" or _key(prev) != key or prev.type == ShotType.motion_graphic \
            or _one_graphic(prev, s):
        return None
    if i > 1 and _key(shots[i - 2]) == key or shown_near(shots, key, s.start, s.end, skip=(s, prev)):
        return None
    pc = prev.selected_candidate()
    at = (pc.in_point or 0.0) + prev.duration
    return at if can_cover(c.model_copy(update={"in_point": at}), 0.0, length) else None


def film_pick(film: Film, shots: Sequence[Shot], s: Shot, start: float, end: float,
              setting: bool = False) -> Optional[Candidate]:
    """The film's best real picture for [start, end) of s, as a copy for that span, or None. A second pass, only
    when the first finds nothing, looks past places for a picture of the shot's subject; with setting a third
    takes one that only shows the film's setting (_setting), for a shot that would otherwise break a ruling."""
    return (_film_pick(film, shots, s, start, end) or _film_pick(film, shots, s, start, end, last=True)
            or (_film_pick(film, shots, s, start, end, setting=True) if setting else None))


def _worth(film: Film, s: Shot, a: Asset, start: float, end: float, last: bool, setting: bool, years: Sequence[int]) -> float:
    """How well a serves [start, end) of s, 0 when it cannot stand there at all; where it was shown is not asked."""
    if look(a)[0] < DARK_MAX:
        return 0.0
    undated = last and a.year is None and not _MADE.search(a.text) and not staged(a)
    if not (undated or period_ok(s, a, years)) or not holds(a.cand, start, end):
        return 0.0
    return _setting(film, s, a, start, end) if setting else fit(film, s, a, start, end, last)


def _film_pick(film: Film, shots: Sequence[Shot], s: Shot, start: float, end: float,
               last: bool = False, setting: bool = False) -> Optional[Candidate]:
    best, top, best_at = None, 0.0, None
    seen = on_screen(shots, skip=(s,))
    years = [y for t in shots if t.scene_id == s.scene_id for y in shot_years(t)]
    for k, a in (film.scenery if setting else film.assets).items():
        at, shown = None, seen.get(k, [])
        if len(shown) >= film.most:
            continue
        if _near(shown, start, end):
            at = _beside(shots, s, k, a.cand, end - start) if start <= s.start + 1e-6 else None
            if at is None:
                continue
        ask = (k, s.id, start, end, last, setting)
        if ask not in film.worth:
            film.worth[ask] = _worth(film, s, a, start, end, last, setting, years)
        v = film.worth[ask]
        if v <= 0:
            continue
        # a picture the film has not shown yet comes first, inside its tier
        v = max(v - 0.08 * len(shown), 1.0 if v > 1 else min(v, 0.001))
        if v > top and (not shown or film.same_view or view(
                shown, s, a.cand if at is None else a.cand.model_copy(update={"in_point": at}), end - start) is not None):
            best, top, best_at = a, v, at
    if best is None:
        return None
    c = best.cand.model_copy(deep=True, update={"id": f"{s.id}_film_{len(s.candidates)}",
                                                "flags": sorted({*best.cand.flags, "from_film"})})
    if c.media == "video":
        if best_at is not None:
            c.in_point = round(best_at, 3)
        c.out_point = round(c.in_point + end - start, 3)
    return c


# ---------------------------------------------------------------- split

def cut_near(film: Film, lo: float, hi: float, want: float) -> float:
    """A cut inside [lo, hi] on a spoken word: one that opens a clause first, else the nearest to want."""
    starts = []
    prev = None
    for w in film.words:
        if lo - 1e-6 <= w.start <= hi + 1e-6:
            opens = prev is not None and prev.text.rstrip("\"'")[-1:] in ".,;:!?"
            starts.append((not opens, abs(w.start - want), w.start))
        prev = w
    return round(min(starts)[2] if starts else min(max(want, lo), hi), 3)


def part(s: Shot, start: float, end: float, c: Candidate) -> Shot:
    """A new shot of s's beat over [start, end) that shows c."""
    p = s.model_copy(deep=True, update={"id": f"{s.id}b", "start": start, "end": end,
                                        "duration": round(end - start, 3), "candidates": [c], "selected": c.id,
                                        "judge_score": c.score, "judge_notes": c.judge_reason, "overlay": None,
                                        "overlay_path": "", "motion": None, "layout": None, "layout_at": 0.0, "flags": [], "kenburns": None,
                                        "transition_in": "cut", "type": ShotType.image})
    return p


def split(film: Film, shots: list[Shot], i: int, ahead: bool, setting: bool = False) -> Optional[tuple[Shot, bool]]:
    """The real part of a too long still and whether it comes first; None when no picture serves. ahead: the
    real part must come first (it also ends a run of stills). The still keeps its overlay whole."""
    from .classic_rulings import _overlay_fits
    s = shots[i]
    real_s = max(PIECE_MIN_S, s.duration - V.AI_HOLD_MAX_S)
    most = s.duration - PIECE_MIN_S
    for first in ((True,) if ahead else (False, True)):
        at = s.start + real_s if first else s.end - real_s
        far = min(most, real_s + 1.0)
        lo, hi = (at, s.start + far) if first else (s.end - far, at)
        for cut in dict.fromkeys((cut_near(film, lo, hi, at), round(at, 3))):  # on a clause, else the shortest
            a, b, keep = (s.start, cut, (cut, s.end)) if first else (cut, s.end, (s.start, cut))
            if not _overlay_fits(s, *keep, film.words):
                continue
            c = _own_loose(film, shots, s, a, b) or film_pick(film, shots, s, a, b, setting)
            if c is not None:
                return part(s, a, b, c), first
    return None


def _own_loose(film: Film, shots: Sequence[Shot], s: Shot, start: float, end: float) -> Optional[Candidate]:
    """Another real candidate of the shot itself, judged for these very words."""
    pool = [c for c in s.candidates if usable(c, s, FILM_MIN) and holds(c, start, end)
            and not unreal(c) and allowed(film, shots, s, c, start, end)]
    best = max(pool, key=lambda c: c.score or 0.0, default=None)
    return best.model_copy(deep=True) if best is not None else None


def cover(film: Film, shots: Sequence[Shot], s: Shot, setting: bool = False) -> list[Shot]:
    """s covered whole by one picture of the film, else by two in a row when it is too long for one; [] when none
    serves. The first part carries s's own overlay, so a shot with one is never cut."""
    from .director_loop import sync_type
    c = film_pick(film, shots, s, s.start, s.end, setting)
    if c is not None:
        out = [part(s, s.start, s.end, c)]
    elif s.overlay is None and s.layout is None and s.duration >= 2 * PIECE_MIN_S:
        mid = (s.start + s.end) / 2
        cut = cut_near(film, max(s.start + PIECE_MIN_S, mid - 1.0), min(s.end - PIECE_MIN_S, mid + 1.0), mid)
        a = film_pick(film, shots, s, s.start, cut, setting)
        first = part(s, s.start, cut, a) if a is not None else None
        b = film_pick(film, [t for t in shots if t is not s] + [first], s, cut, s.end, setting) if first is not None else None
        out = [first, part(s, cut, s.end, b)] if b is not None else []
    else:
        out = []
    for p in out:
        sync_type(p)
    return out


def fill_empty(shots: Sequence[Shot], words: Sequence[Any] = ()) -> list[str]:
    """Shots without a picture (their graphic was dropped before the render) in the same fill order: a fitting real
    candidate of the shot, the previous picture held on, an AI still of the shot the rulings allow, a loose real
    candidate, a picture of the film. The cuts stay where they are, so a hold is the same asset once more."""
    from .classic_rulings import ai_breaks, repeat_break
    from .director_loop import asset_key
    from .judge import AI_PHOTO, picture_kind
    film, notes = None, []
    for i, s in enumerate(shots):
        if s.selected_candidate() is not None:
            continue
        film = film or film_of(shots, words)
        found = _own_loose(film, shots, s, s.start, s.end)
        how = "own real picture"
        prev = shots[i - 1] if i else None
        pc = prev.selected_candidate() if prev is not None else None  # a filled graphic shot counts too
        if found is None and pc is not None and is_real(pc) and holds(pc, prev.start, s.end) \
                and not repeat_break(list(shots), i, asset_key(pc)):
            found, how = pc.model_copy(deep=True, update={"id": f"{s.id}_held"}), f"{prev.id} holds on"
            if found.media == "video":
                found.in_point = round((pc.in_point or 0.0) + prev.duration, 3)
                found.out_point = round(found.in_point + s.duration, 3)
        if found is None:
            for c in sorted((c for c in s.candidates if picture_kind(c) == AI_PHOTO and c.local_path
                             and not c.reject_reason), key=lambda c: c.score or 0.0, reverse=True):
                kind, s.selected, s.type = s.type, c.id, ShotType.ai_image
                fine = not ai_breaks(list(shots), i) and not repeat_break(list(shots), i)
                s.selected, s.type = None, kind
                if fine:
                    found, how = c, "own AI still"
                    break
        if found is None:
            own = [c for c in s.candidates if usable(c, s) and not unreal(c) and holds(c, s.start, s.end)
                   and allowed(film, shots, s, c, s.start, s.end)]
            found, how = max(own, key=lambda c: c.score or 0.0, default=None), "own loose picture"
        if found is None:
            found, how = film_pick(film, shots, s, s.start, s.end), "film picture"
        if found is None:
            notes.append(f"{s.id}: no picture in the film can cover it")
            continue
        if all(c.id != found.id for c in s.candidates):
            s.candidates.append(found)
        s.selected = found.id
        apply_view(shots, s)
        s.flags = [f for f in s.flags if f != "no_picture"] + ["ruling:no_picture:filled"]
        notes.append(f"{s.id}: {how} {found.id}")
    return notes


# ---------------------------------------------------------------- layout

def _clean(w: str) -> str:
    return w.strip(".,;:!?\"'()").lower()


def _counted(ws: list[Any]) -> Optional[tuple[str, str]]:
    """(text, anchor words) of the first counted number: '800 SMALL VESSELS' for 'eight hundred small vessels'.
    A number with a comparison before it ('fewer than'), inside a name ('Interstate Ten') or with nothing
    counted after it is left alone: the figure alone would be wrong or say nothing."""
    toks = [w.text for w in ws]
    for a, b, digits in spoken_numbers(toks):
        value = float(digits)
        before = _clean(toks[a - 1]) if a else ""
        if value < 10 or before in _MODIFIED or (a > 1 and toks[a - 1][:1].isupper()):
            continue
        if 1100 <= value <= 2099 and "." not in digits and not any(_clean(t).startswith(("hundred", "thousand"))
                                                                    for t in toks[a:b + 1]):
            continue  # a year
        unit: list[str] = []
        if toks[b][-1:] not in ".,;:!?":
            for t in toks[b + 1:b + 4]:
                unit.append(_clean(t))
                w = unit[-1]
                if w in _PLURAL_UNITS or (len(w) > 3 and w.endswith("s") and not w.endswith("ss") and w not in I.STOP):
                    text = f"{int(value):,}" if value == int(value) else digits
                    return f"{text} {' '.join(unit).upper()}", " ".join(toks[a:b + 1])
                if t[-1:] in ".,;:!?" or w in I.STOP:
                    break
    return None


def _date(ws: list[Any]) -> Optional[tuple[str, str]]:
    toks = [w.text for w in ws]
    for a, b, digits in spoken_numbers(toks):
        if re.fullmatch(r"1[1-9]\d\d|20\d\d", digits) and not any(
                _clean(t).startswith(("hundred", "thousand")) for t in toks[a:b + 1]):
            k = a - 2 if a > 1 and _clean(toks[a - 1]) == "of" else a - 1
            month = toks[k] if k >= 0 and _clean(toks[k]) in _MONTHS else ""
            lo = k if month else a
            return f"{_clean(month).capitalize()} {digits}".strip(), " ".join(toks[lo:b + 1])
    return None


def _places(ws: list[Any], not_places: frozenset[str] = frozenset()) -> list[str]:
    from ..mg import geo
    names: list[str] = []
    try:
        for h in geo.find_place_hits(" ".join(w.text for w in ws), not_places):
            if h.name not in names and h.name.lower() in " ".join(w.text for w in ws).lower():
                names.append(h.name)
    except Exception:  # noqa: BLE001  the bundled places could not be read: no map
        return []
    from .ladder import place_resolves
    return names if len(names) >= 2 and all(place_resolves(n) for n in names) else []


def _graphic_near(shots: Sequence[Shot], s: Shot) -> bool:
    return any((t.overlay is not None or t.layout is not None or t.type == ShotType.motion_graphic)
               and t.start < s.end + LAYOUT_GAP_S and t.end > s.start - LAYOUT_GAP_S for t in shots if t is not s)


def _said_before(shots: Sequence[Shot], text: str) -> bool:
    """The figure or date is already written somewhere in the film."""
    head = text.split(" ")[0]
    for t in shots:
        texts = [e.text for e in t.layout.elements] if t.layout is not None else []
        if t.overlay is not None and t.overlay.kind != MotionKind.map:
            texts += [I.spelled_to_digits(str(v)) for v in t.overlay.payload.values() if isinstance(v, str)]
        if any(head in x.split() for x in texts):
            return True
    return False


def size_grid(film: Film, shots: Sequence[Shot], s: Shot) -> Optional[tuple[LayoutSpec, float]]:
    """(one tile against many, when the many are said) for a spoken size ratio: 'blow its box up and you'd need nine
    of those boxes'. The thing must be named on its own first, else 'nine of those boxes' only counts a part."""
    if s.overlay is not None or s.layout is not None or _graphic_near(shots, s):
        return None
    ws = spoken(film, s.start, s.end)
    toks = [w.text for w in ws]
    for a, b, digits in spoken_numbers(toks):
        rest = [_clean(t) for t in toks[b + 1:b + 4]]
        if len(rest) < 3 or rest[0] != "of" or rest[1] not in ("those", "these") or not digits.isdigit() \
                or not 2 <= int(digits) <= GRID_MAX or not _FILLS & {_clean(t) for t in toks[max(0, a - 3):a]}:
            continue
        one = next((k for k in range(a) if len(_clean(toks[k])) > 2 and rest[2] in (_clean(toks[k]) + "s", _clean(toks[k]) + "es")), None)
        if one is not None:  # the one stands from the shot's first word: a graphic may not enter late
            return LayoutSpec(kind=LayoutKind.size_grid, elements=[
                LayoutElement(role="one", text=f"1 {_clean(toks[one])}", anchor=" ".join(toks[:one + 1])),
                LayoutElement(role="many", text=f"{digits} {rest[2]}", anchor=" ".join(toks[a:b + 1]))]), ws[a].start
    return None


def layout(film: Film, shots: Sequence[Shot], s: Shot) -> Optional[tuple[LayoutSpec, Optional[Candidate]]]:
    """(layout, the real picture beneath) for a shot whose words hold a number, a date or places; else None. It
    stays whole for LAYOUT_MIN_S after its first word."""
    if (s.overlay is not None or s.layout is not None or not V.LAYOUT_MIN_S <= s.duration <= V.HOLD_FILL_MAX_S or _graphic_near(shots, s)):
        return None
    ws = spoken(film, s.start, s.end - V.LAYOUT_MIN_S)
    for found, kind, role in ((_counted(ws), LayoutKind.number_over_footage, "number"),
                              (_date(ws), LayoutKind.date_title, "date")):
        if found is None or _said_before(shots, found[0]):
            continue
        c = film_pick(film, shots, s, s.start, s.end)
        if c is None:
            return None
        text, anchor = found
        return LayoutSpec(kind=kind, elements=[LayoutElement(role="background", anchor=anchor, picture=c.id),
                                               LayoutElement(role=role, text=text, anchor=anchor)]), c
    names = _places(ws, film.creatures)
    if names:
        return LayoutSpec(kind=LayoutKind.route_map, presentation="full",
                          elements=[LayoutElement(role="place", text=n, anchor=n) for n in names[:4]]), None
    return None
