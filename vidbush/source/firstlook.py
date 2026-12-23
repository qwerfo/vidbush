"""First look: judge a shot's search results on what costs nothing to read, before any download.

Evidence (2026-12, production runs): a film downloaded 20 to 23 GB, because every shot fetched its first 8
distinct assets in search order, and the pictures the judge picked came from anywhere in that order (in
dunkirk_prod1 the 35 real picks sat at fetch positions 0 to 16, evenly). Volume, not parallelism, set the
sourcing time. So the order is decided first, on free evidence, and only the head of it is downloaded:

1. Text: the wrong kind of material by its own title, description and channel (kind.kind_flags: another
   creator's finished edit, a feature film or television drama, a vlog); a result found by a proper name
   whose own text shares nothing with the film's subject is a homonym (registry, on the search screen).
2. Thumbnails: one numbered contact sheet of the results' preview images (YouTube and archive.org give one
   for free, Pexels and Pixabay with the search) and one cheap_classifier call per shot: does each tile show
   the subject, and does it look like an edited thumbnail (big title text, a collage or inset, a presenter
   to camera, a staged drama). Cached on disk by the tiles and the subject.

order() puts the plan in download order: fitting unflagged results first, then results the look could not
see, then flagged ones and ones the look found not fitting. A flagged asset is never dropped: its flags go
onto the candidate (make_candidates copies extra["flags"]), and its place in the order is all it loses.
fetch_cap() is how many distinct assets of a shot are downloaded.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

from ..models import Shot
from . import kind
from .base import RawResult, YEAR_RE, cache_dir, content_tokens

SEAT, TASK, STAGE = "cheap_classifier", "first_look", "sourcing"
MAX_TILES = 15
THUMB_WORKERS = 6
THUMB_TIMEOUT_S = 15.0
WRONG_KIND = ("other_edit", "feature_film", "vlog", "thumbnail_collage", "homonym")
# what the look reports per tile, as the flag it becomes
VISUAL_FLAGS = {"titled": "other_edit", "presenter": "other_edit", "collage": "thumbnail_collage",
                "drama": "feature_film"}
OWN_SOURCES = {"local", "upload"}
VIDEO_FETCH_CAP = 4  # distinct video assets downloaded per shot (stills keep sources.max_candidates)
SYSTEM = ("You help the picture researcher of a documentary choose which search results are worth "
          "downloading. You see one sheet of numbered preview images. Reply with JSON only.")

_state: dict[str, Any] = {"seats": None, "log": None}
_lock = threading.Lock()


def configure(seats: Any, log: Any = None) -> None:
    with _lock:
        _state["seats"], _state["log"] = seats, log


def available() -> bool:
    seats = _state["seats"]
    try:
        return bool(seats is not None and seats.is_real(SEAT))
    except Exception:  # noqa: BLE001 - a seats object without the role means text only
        return False


# ---------------------------------------------------------------- film context

def film_context(ctx: Any) -> dict[str, Any]:
    """{"words": narration word list, "terms": content tokens said at least twice in the script (the film's
    subject), "title": script title}; cached on ctx.extra. Empty values when the stage has no script."""
    extra = getattr(ctx, "extra", None)
    if isinstance(extra, dict) and "_film_context" in extra:
        return extra["_film_context"]
    out: dict[str, Any] = {"words": [], "terms": set(), "title": "", "text": ""}
    from ..models import Narration, Script
    try:
        script = ctx.maybe_load("script", Script)
        nar = ctx.maybe_load("narration", Narration)
    except Exception:  # noqa: BLE001 - a replay or test context: no film words
        script, nar = None, None
    script = script if isinstance(script, Script) else None
    nar = nar if isinstance(nar, Narration) else None
    if script is not None:
        text = " ".join(b.text for sc in script.scenes for b in getattr(sc, "beats", []) or [])
        counts: dict[str, int] = {}
        for w in re.findall(r"[A-Za-z]{3,}", text):
            for t in content_tokens(w):
                counts[t] = counts.get(t, 0) + 1
        out["terms"] = {t for t, n in counts.items() if n >= 2} | content_tokens(script.title)
        out["title"] = script.title
        out["text"] = text
    if nar is not None:
        out["words"] = list(nar.words)
    if isinstance(extra, dict):
        extra["_film_context"] = out
    return out


def spoken(ctx: Any, shot: Shot, margin: float = 0.3) -> str:
    """The words spoken over the shot."""
    words = film_context(ctx)["words"]
    return " ".join(w.text for w in words if w.end > shot.start - margin and w.start < shot.end + margin)


MONTHS = set("january february march april may june july august september october november december "
             "monday tuesday wednesday thursday friday saturday sunday".split())
NAME_JOINERS = {"of", "the", "de", "von", "van", "du", "la", "le"}
# a people or side, not a thing a picture can show by name (demonyms without a regular ending, see _demonym)
DEMONYMS = {"french", "dutch", "greek", "thai", "swiss", "allied", "allies", "axis", "nazi", "soviet", "welsh",
            "irish", "scots", "british", "english", "danish", "polish", "finnish", "turkish", "spanish"}
NAME_RUN = re.compile(r"[A-Z][a-zA-Z'\-]+(?:\s+(?:(?:of|the|de|von|van|du|la|le)\s+)?[A-Z][a-zA-Z'\-]+)*")


def spoken_names(text: str) -> list[str]:
    """Proper-name runs in spoken words, in order: capitalised words not opening a sentence (a sentence's
    first word counts only when it is capitalised again later in the text), months and weekdays out."""
    later_caps = {w for i, w in enumerate(re.findall(r"[A-Za-z'\-]+", text or "")) if w[:1].isupper()}
    names: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text or ""):
        for m in NAME_RUN.finditer(sent):
            words = m.group(0).split()
            if m.start() == 0 or sent[:m.start()].strip() in ('"', "'"):
                # a sentence opener is a name only when the same word is capitalised elsewhere mid-sentence
                if sum(1 for x in re.findall(r"[A-Za-z'\-]+", text) if x == words[0]) < 2:
                    words = words[1:]
            words = [re.sub(r"'s$", "", w) for w in words if w.lower() not in MONTHS]
            if len(words) == 1 and _demonym(words[0]):
                continue
            while words and words[-1].lower() in NAME_JOINERS:
                words.pop()
            name = " ".join(words)
            if len(name) >= 3 and content_tokens(name) and name not in names and words[0] in later_caps:
                names.append(name)
    return names


def _demonym(word: str) -> bool:
    """A people's name used as a word for a side ("German", "British", "Texan"): never searched alone."""
    w = word.lower()
    w = w[:-1] if w.endswith("s") and len(w) > 4 else w  # "Germans", "Texans"
    return w in DEMONYMS or (len(w) > 4 and w.endswith(("ian", "ean", "ese", "ish", "ican", "kan", "xan", "rman")))


SETTING_MENTIONS = 4  # a name said this often in the script is the film's setting, not one shot's thing


def specific_names(per_shot: dict[str, list[str]], share: float = 0.15, text: str = "") -> dict[str, list[str]]:
    """Each shot's names that are not the film's setting: heard under at most share of the shots and, when
    the script text is given, said fewer than SETTING_MENTIONS times in it (the town, the country, the
    state the whole film is about)."""
    n = max(1, len(per_shot))
    counts: dict[str, int] = {}
    for names in per_shot.values():
        for x in set(names):
            counts[x] = counts.get(x, 0) + 1
    said = {x: len(re.findall(r"\b" + re.escape(x) + r"\b", text)) for x in counts} if text else {}
    return {sid: [x for x in names if counts[x] <= max(1, share * n) and said.get(x, 0) < SETTING_MENTIONS]
            for sid, names in per_shot.items()}


def shot_year(shot: Shot) -> str:
    """The first year the shot's own queries or intent give ("" when none)."""
    for text in [*shot.queries, shot.intent]:
        m = YEAR_RE.search(text or "")
        if m:
            return m.group(0)
    return ""


def homonym(raw: RawResult, name: str, terms: set[str]) -> bool:
    """A result found by a name whose own title, description and tags share no word of the film's subject
    other than the name itself: another thing of the same name (a country for a dog, a missile for an atlas)."""
    if not terms:
        return False
    ex = raw.extra or {}
    have = content_tokens(" ".join([raw.title, str(ex.get("description") or ex.get("snippet") or ""),
                                    " ".join(map(str, ex.get("tags") or []))]))
    return not ((have - content_tokens(name)) & terms)


VESSEL = r"(?:USS|USNS|USCGC|USAT|HMS|HMCS|HMAS|HMNZS|HMT|RMS|SS|MV|MS|RV|INS|FS|U\.S\.S\.|H\.M\.S\.|S\.S\.|M\.V\.)"
HOMONYM_MIN_WORDS = 4  # a shorter text says too little to be about something else


def vessel_namesake(raw: RawResult, query: str) -> bool:
    """A ship that carries a name the query uses for something else: "USS Anchorage" for "Anchorage 1950s". The
    name stands in the result only as a ship's name. A query that names the ship itself is served."""
    ex = raw.extra or {}
    text = f"{raw.title}. {ex.get('description') or ex.get('snippet') or ''}"
    for name in query_names(query):
        n = re.escape(name)
        if re.search(rf"\b{VESSEL}\s+{n}\b", query):
            continue
        ship = rf"\b{VESSEL}\s+(?:\w+ )?{n}\b|\b{n}[- ]class\b|\b{n} \((?:[A-Z]{{1,4}}[- ]?)\d+\)"
        if re.search(ship, text) and not re.search(rf"\b{n}\b", re.sub(ship, " ", text)):
            return True
    return False


def query_names(query: str) -> list[str]:
    """Capitalised words of a query that name a place, person or thing; months, peoples and years are not names."""
    return [w for w in re.findall(r"\b[A-Z][A-Za-z'\-]{2,}\b", query or "")
            if not w.isupper() and w.lower() not in MONTHS and not _demonym(w)]


def other_subject(raw: RawResult, query: str, terms: set[str]) -> bool:
    """The homonym test for a descriptive query: the result has the query's name, says enough to tell what it is
    about, and shares neither another word of the query nor a word of the film's subject."""
    names = " ".join(query_names(query))
    name_tokens = content_tokens(names)
    ex = raw.extra or {}
    have = content_tokens(" ".join([raw.title, str(ex.get("description") or ex.get("snippet") or ""),
                                    " ".join(map(str, ex.get("tags") or []))]))
    year = YEAR_RE.search(query or "")
    if (not terms or len(have & name_tokens) != 1  # two words of the name ("Royal Navy") are the thing itself
            or len(have - name_tokens) < HOMONYM_MIN_WORDS
            or (year and year.group(0) in f"{raw.title} {ex.get('description') or ''}")):
        return False
    return homonym(raw, names, terms | content_tokens(query))


# ---------------------------------------------------------------- flags on a raw result

def flags_of(raw: RawResult) -> list[str]:
    return [str(f) for f in (raw.extra or {}).get("flags") or []]


def with_flags(raw: RawResult, flags: list[str]) -> RawResult:
    new = [f for f in flags if f not in flags_of(raw)]
    if not new:
        return raw
    return raw.model_copy(update={"extra": {**raw.extra, "flags": flags_of(raw) + new}})


def text_kind(raw: RawResult) -> RawResult:
    """The result with the wrong-kind flags its own text shows."""
    ex = raw.extra or {}
    return with_flags(raw, kind.kind_flags(raw.title, str(ex.get("description") or ex.get("snippet") or ""),
                                           raw.author, raw.source, raw.duration, list(ex.get("tags") or []),
                                           str(ex.get("date") or "")))


def wrong_kind(raw: RawResult) -> bool:
    return any(f in WRONG_KIND for f in flags_of(raw))


# ---------------------------------------------------------------- thumbnails

def thumb_url(raw: RawResult) -> str:
    """A free preview image of the result, "" when the source gives none."""
    ex = raw.extra or {}
    if ex.get("thumbnail"):
        return str(ex["thumbnail"])
    if raw.source == "youtube" and ex.get("id"):
        return f"https://i.ytimg.com/vi/{ex['id']}/mqdefault.jpg"
    if raw.source == "archive" and ex.get("identifier"):
        return f"https://archive.org/services/img/{ex['identifier']}"
    return ""


def _thumb(url: str) -> Optional[Any]:
    from PIL import Image
    from .base import http_get_bytes
    try:
        data = http_get_bytes(url, timeout=THUMB_TIMEOUT_S)
        with Image.open(io.BytesIO(data)) as im:
            return im.convert("RGB").copy()
    except Exception:  # noqa: BLE001 - a missing preview means the text decides for this result
        return None


def subject(shot: Shot, words: str = "") -> str:
    rt = shot.real_thing
    parts = [f"{rt.name} ({', '.join(x for x in (rt.kind, rt.date, rt.place) if x)})" if rt else "",
             ", ".join(shot.must_show), shot.intent]
    s = "; ".join(p for p in parts if p).strip()
    return f"{s}\nNarration over the shot: {words}" if words else s


def prompt(n: int, subj: str) -> str:
    return (f"{n} numbered preview images of search results for one documentary shot. The shot needs: "
            f"{subj[:500]}\n"
            "For every image say:\n"
            "fit: 2 when it shows that subject in its period and setting; 1 when it shows the same place, "
            "period or kind of thing at another moment; 0 when it shows something else.\n"
            "kind: any of these that apply, else an empty list: \"titled\" (big title words or graphics an "
            "editor put on the picture), \"collage\" (several pictures combined, an inset, arrows or circles), "
            "\"presenter\" (a person talking to the camera, a vlogger or a host), \"drama\" (a staged scene "
            "from a feature film or television drama, actors in costume).\n"
            'Reply {"tiles": [{"n": 1, "fit": 0, "kind": []}, ...]} with one entry per image.')


def _cache_path(settings: Any, urls: list[str], subj: str) -> Path:
    h = hashlib.sha1(("v2|" + "|".join(urls) + "|" + " ".join(subj.lower().split())).encode("utf-8")).hexdigest()[:24]
    return cache_dir(settings) / "first_look" / f"{h}.json"


def look(shot: Shot, raws: list[RawResult], settings: Any, words: str = "") -> dict[int, dict[str, Any]]:
    """{index in raws: {"fit": 0..2, "kind": [...]}} for the results with a readable preview; {} when no
    real cheap_classifier seat is set or the call fails (the text order then stands)."""
    if not available():
        return {}
    idx = [i for i, r in enumerate(raws) if thumb_url(r)][:MAX_TILES]
    if not idx:
        return {}
    urls = [thumb_url(raws[i]) for i in idx]
    subj = subject(shot, words)
    path = _cache_path(settings, urls, subj)
    try:
        hit = json.loads(path.read_text(encoding="utf-8"))
        return {idx[int(k)]: v for k, v in hit["tiles"].items() if int(k) < len(idx)}
    except (OSError, ValueError, TypeError, KeyError):
        pass
    with ThreadPoolExecutor(THUMB_WORKERS) as pool:
        ims = list(pool.map(_thumb, urls))
    shown = [(i, im) for i, im in zip(idx, ims) if im is not None]
    if not shown:
        return {}
    from .segment import contact_sheet
    seats = _state["seats"]
    with tempfile.TemporaryDirectory(prefix="vidbush_look_") as tmp:
        sheet = contact_sheet([(0.0, im) for _, im in shown], Path(tmp) / "sheet.jpg")
        try:
            reply = seats.vision_json(SEAT, TASK, SYSTEM, prompt(len(shown), subj), [str(sheet)], STAGE,
                                      intent=subj[:300], details=["high"])
        except Exception as e:  # noqa: BLE001 - the look is an improvement, never a failure
            log = _state["log"]
            if log is not None:
                log.warn("first look call failed", shot=shot.id, error=str(e)[:200])
            return {}
    if not isinstance(reply, dict) or reply.get("_mock"):
        return {}
    out = parse(reply, [i for i, _ in shown])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"shot": shot.id, "subject": subj, "urls": urls,
                                    # by place in urls: raws can hold other results without a preview next time
                                    "tiles": {str(idx.index(k)): v for k, v in out.items()}}), encoding="utf-8")
    except OSError:
        pass
    return out


def parse(reply: dict[str, Any], index: list[int]) -> dict[int, dict[str, Any]]:
    """Tile answers by result index; tiles out of range or unreadable are left out."""
    out: dict[int, dict[str, Any]] = {}
    for t in reply.get("tiles") or []:
        try:
            n, fit = int(t.get("n")), int(t.get("fit"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 1 <= n <= len(index):
            kinds = [str(k) for k in (t.get("kind") or []) if str(k) in VISUAL_FLAGS]
            out[index[n - 1]] = {"fit": max(0, min(2, fit)), "kind": kinds}
    return out


# ---------------------------------------------------------------- download order

def order(shot: Shot, plan: list[RawResult], settings: Any, words: str = "") -> list[RawResult]:
    """The plan's matches in download order (see module doc), each with its look in extra["first_look"] and
    the look's kind flags in extra["flags"]; off-topic fillers (score 0) keep their place after them."""
    matches = [r for r in plan if r.score > 0]
    fillers = [r for r in plan if r.score <= 0]
    seen = look(shot, matches, settings, words) if getattr(settings.sources, "first_look", True) else {}
    ranked: list[tuple[int, int, RawResult]] = []
    for i, r in enumerate(matches):
        v = seen.get(i)
        if v is not None:
            r = with_flags(r, [VISUAL_FLAGS[k] for k in v["kind"]])
            r = r.model_copy(update={"extra": {**r.extra, "first_look": v}})
        fit = None if v is None else v["fit"]
        tier = 0 if fit == 2 else 1 if fit == 1 else 2 if fit is None else 3
        if wrong_kind(r):
            tier = 4
        ranked.append((tier, i, r))
    ranked.sort(key=lambda x: (x[0], x[1]))
    return [r for _, _, r in ranked] + fillers


def survivors(plan: list[RawResult]) -> int:
    """Matches that passed the first look: unflagged, and fitting or not seen."""
    return sum(1 for r in plan if r.score > 0 and not wrong_kind(r)
               and (r.extra or {}).get("first_look", {}).get("fit", 1) >= 1)


def fitting(plan: list[RawResult]) -> bool:
    """True when the look saw at least one unflagged result that shows the subject or its setting, or saw
    none at all (no look: the text order is all there is)."""
    looked = [r for r in plan if "first_look" in (r.extra or {})]
    return not looked or any(r.extra["first_look"].get("fit", 0) >= 1 and not wrong_kind(r) for r in looked)


def fetch_cap(media: str, cap: int, plan: list[RawResult]) -> int:
    """Distinct assets to download for a shot: stills keep cap (small files, and a still shot's picks came
    from deep in the order); video shots VIDEO_FETCH_CAP, and when fewer results survived the look, the
    survivors plus one, so a shot whose results all failed the look downloads little."""
    if media != "video":
        return cap
    own = sum(1 for r in plan if r.source in OWN_SOURCES)  # the operator's own library costs no download
    return max(1, min(cap, own + min(VIDEO_FETCH_CAP, survivors(plan) - own + 1)))
