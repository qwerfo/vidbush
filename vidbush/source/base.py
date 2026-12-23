"""Source adapter contract and shared helpers.

An adapter has a name, the media kinds it supports, an availability check,
search(query, media, n, settings, shot=None) -> list[RawResult] and
fetch(raw, out_dir, shot, settings) -> list[Candidate]. fetch may return
several candidates for one asset (a long video cut into clips). Candidate
ids returned by fetch are provisional: the registry renumbers them to
f"{shot.id}_{source}_{n}" and extracts keyframes.

All network access goes through http_get_json / http_download /
ffmpeg_section in this module so tests can monkeypatch one place. Every
request is rate limited per host and concurrency capped (source/throttle.py);
a 429 backs off using Retry-After, is retried, and cools the host down.
Downloads stream to disk with a size cap and land in a shared cache
(settings.source_cache_folder, keyed by URL hash); videos too big for a full
download are read as a section with ffmpeg (cached_video). Files are
hardlinked or copied into the project, each with a <file>.json sidecar.
configure(settings) sets the User-Agent contact (VIDBUSH_CONTACT) and the
throttle overrides; the registry calls it once per sourcing run.
"""
from __future__ import annotations

import re

import hashlib
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Literal, Optional, Protocol, runtime_checkable
from urllib.parse import parse_qsl, unquote, urlencode, urlparse

from pydantic import Field

from ..config import Settings
from ..models import Candidate, Model, Shot, SourceKind
from ..providers import http as provider_http
from ..providers.base import RateLimitError, TransportError, http_error_to_exc
from ..util import ToolError, clamp, run, write_json
from . import throttle
from .licence import licence_flags, normalise_licence

Media = Literal["video", "image"]
DEFAULT_USER_AGENT = "Vidbush/1.0 (self-hosted documentary tool; +https://github.com/qwerfo/vidbush)"
USER_AGENT = DEFAULT_USER_AGENT
MAX_DOWNLOAD_BYTES = 400_000_000  # hard cap for any streamed download
# videos above this are read as a section, never downloaded whole. 2026-12 production runs: archive.org files
# averaged 42 MB and NASA 57 MB of the 20 GB a film fetched, while a shot plays a few seconds of one
SECTION_OVER_BYTES = 40_000_000
MAX_IMAGE_BYTES = 60_000_000
# whole transfer limit, scaled by the size cap up to MAX_TRANSFER_S at MAX_DOWNLOAD_BYTES: the request timeout
# covers one read, so a host trickling bytes would hold its slot for hours
MIN_TRANSFER_S = 600.0
MAX_TRANSFER_S = 1800.0
RATE_LIMIT_RETRIES = 2
RATE_LIMIT_MAX_WAIT_S = 60.0
SOURCE_LABELS: dict[str, str] = {
    "youtube": "YouTube", "wikimedia": "Wikimedia Commons", "archive": "Internet Archive",
    "loc": "Library of Congress", "nara": "US National Archives", "nasa": "NASA", "pexels": "Pexels", "pixabay": "Pixabay",
    "local": "footage library", "webimage": "web image search", "openverse": "Openverse",
    "chronam": "Chronicling America (Library of Congress)",
}
# Source classes a shot's queries arrive in (Shot.source_queries); each adapter serves some of them.
SOURCE_CLASSES = ("archive", "encyclopedic", "newspaper", "web_image", "web_video", "stock")
CLASS_ALIASES = {"web": "web_image", "video": "web_video", "image": "web_image", "images": "web_image",
                 "newspapers": "newspaper", "commons": "encyclopedic", "wikimedia": "encyclopedic"}


class RawResult(Model):
    """One search hit before download."""

    source: str
    url: str  # canonical asset URL (dedupe and diversity key)
    title: str = ""
    author: str = ""
    licence: str = "unknown"
    media: Media = "image"
    width: int = 0
    height: int = 0
    duration: float = 0.0
    download_url: str = ""
    page_url: str = ""
    score: float = 1.0  # relevance in 0..1; 0 means filler (no keyword match)
    note: str = ""
    extra: dict[str, Any] = Field(default_factory=dict)


class Rejected(Exception):
    """fetch() looked at an asset and refused it (too small, no usable file); the message is the reason."""


@runtime_checkable
class SourceAdapter(Protocol):
    name: str
    media: set[str]

    def available(self, settings: Settings) -> bool: ...

    def search(self, query: str, media: Media, n: int, settings: Settings,
               shot: Optional[Shot] = None) -> list[RawResult]: ...

    def fetch(self, raw: RawResult, out_dir: Path, shot: Shot, settings: Settings) -> list[Candidate]: ...


# ---------------------------------------------------------------- relevance

GENERIC_WORDS = {
    "footage", "archival", "archive", "film", "films", "video", "videos", "photo", "photos", "photograph",
    "photographs", "image", "images", "picture", "historic", "historical", "history", "old", "vintage",
    "black", "white", "aerial", "view", "shot", "scene", "documentary", "newsreel", "public", "domain",
    "color", "colour", "early", "rare", "real", "original", "the", "and", "with", "from", "for", "into",
    "close", "closeup", "wide", "recreation", "reenactment", "stock", "clip", "clips", "cinematic",
}
# English function words of 3+ letters: queries taken from narration carry them ("when they were building
# the pipeline"), and an engine that needs every word finds nothing for them, nor does a title share them
# by meaning.
FUNCTION_WORDS = set("""
about above after again all also any are been before being both but can could did does doing down during each
few had has have having her here hers him his how its itself just more most nor not now off once only other
our ours out over own same she should some such than that their theirs them then there these they this those
through too under until upon very was were what when where which while who whom why with would you your
yours""".split())
SKIP_WORDS = GENERIC_WORDS | FUNCTION_WORDS


VOWELS = set("aeiou")


def _stem(word: str) -> str:
    """Singular and plain form, so 'dogs'/'dog', 'planes'/'plane' and 'Alaskan'/'Alaska' match. No rule
    maps a word onto another common word: an e after one vowel and one consonant ('plane', 'mine',
    'here') stays, because dropping it gives 'plan', 'min', 'her'."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and w.endswith(("xes", "ches", "shes", "sses", "zzes")):
        w = w[:-2]  # 'boxes', 'churches', 'bushes', 'glasses'
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    if len(w) > 3 and w.endswith("ie"):
        w = w[:-2] + "y"  # 'movie' meets 'movies' at 'movy'
    if len(w) > 3 and w.endswith("e") and not (w[-2] not in VOWELS and w[-3] in VOWELS):
        w = w[:-1]  # 'dance' meets 'dancing', 'carve' meets 'carving'
    for suf in ("ing", "ion"):
        if len(w) > 5 and w.endswith(suf):
            w = w[: -len(suf)]
            if suf == "ing" and len(w) == 3 and w[0] not in VOWELS and w[1] in VOWELS and w[2] not in VOWELS | set("wxy"):
                w += "e"  # 'mining' to 'mine', 'hiking' to 'hike'
            return w
    if len(w) > 4 and w.endswith("an"):
        w = w[:-1]  # adjective of a place in -a: 'Alaskan', 'African', 'Korean'
    return w


def content_tokens(text: str) -> set[str]:
    """Stemmed words of 3+ letters that are neither generic footage words nor function words."""
    return {_stem(w) for w in re.findall(r"[A-Za-z]{3,}", text or "") if w.lower() not in SKIP_WORDS}


def keyword_query(query: str, words: int) -> str:
    """The first `words` specific words of a query, in their own spelling (generic footage and function words, years
    and short words left out), for a search engine that requires every word to match. Such archives
    answer long descriptive queries with nothing: in run 2, Commons and Internet Archive found results
    for 75 and 90 percent of 2 word queries and 9 and 14 percent of 6 word ones. The relevance screen
    still ranks the results against the whole query. The query is kept when it has no specific word."""
    seen: list[str] = []
    for w in re.findall(r"[A-Za-z][A-Za-z'\-]*[A-Za-z]|[A-Za-z]", query or ""):
        if len(w) >= 3 and w.lower() not in SKIP_WORDS and w.lower() not in (s.lower() for s in seen):
            seen.append(w)
        if len(seen) == words:
            break
    return " ".join(seen) if seen else query


YEAR_RE = re.compile(r"\b(1[5-9]\d\d|20\d\d)s?\b")


def archive_query_classic(query: str, words: int) -> str:
    """The older archive form, now the fallback of archive_queries: the subject (proper names first, then other
    specific words, at most `words`, in the query's order) plus the first year or decade it names. Run 3
    evidence: the first-three-words form dropped the year and often the name, and 67 to 97 percent of
    those cached searches were empty. The query is kept when it has no specific word."""
    year = YEAR_RE.search(query or "")
    tokens: list[str] = []
    for w in re.findall(r"[A-Za-z][A-Za-z'\-]*[A-Za-z]|[A-Za-z]", query or ""):
        if len(w) >= 3 and w.lower() not in SKIP_WORDS and w.lower() not in (t.lower() for t in tokens):
            tokens.append(w)
    proper = [w for w in tokens if w[0].isupper()][:words]
    rest = [w for w in tokens if w not in proper][: max(0, words - len(proper))]
    keep = set(proper) | set(rest)
    subject = " ".join(w for w in tokens if w in keep)
    if not subject:
        return query
    return f"{subject} {year.group(0)}" if year else subject


def archive_queries(query: str, words: int) -> list[str]:
    """The forms an adapter that needs every word tries in turn, each only when the one before it finds
    nothing: the situation form (archive_query), the classic form, then the classic form without its year
    (a year in the text is a strong filter on such engines). Repeats are dropped."""
    first = archive_query_classic(query, words)
    plain = " ".join(YEAR_RE.sub("", first).split())
    return list(dict.fromkeys([archive_query(query, words), first, *([plain] if plain else [])]))


# The situation form of an archive query. What changed and why: the classic form fills its three slots with
# capitalised words first, so "empty New York City streets" is sent as "New York City" and four different
# situations at one place become one search. Here a name is kept whole, a month or a lone capitalised common
# word is not a name, a token with a digit stays ("49-star", "Interstate 10"), and at least one word that is
# not a name (the action or the setting) is sent with the name and the year. The classic forms stay as the
# fallback (archive_queries), so an empty answer costs one more request and nothing found before is lost.
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:['\-][A-Za-z0-9]+)*")
MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"}
NAME_JOINERS = {"of", "the", "de", "la", "del", "du", "von", "van", "and", "for", "in", "on", "to", "no"}
LINK_WORDS = {"across", "along", "around", "behind", "beside", "between", "near", "toward", "towards", "onto",
              "against", "among", "back", "away", "seen", "showing", "shown", "next"}  # never the situation word


def archive_query(query: str, words: int) -> str:
    """The query an archive engine that needs every word gets first, and the search cache key
    (registry.sent_query): names (the first whole, always; later ones while the names fit in `words` + 1, a
    longer one cut to its head), then the next specific words in the query's order until `words` + 1 are
    kept, never fewer than one of them, then the first year. The query is kept when it has no specific word."""
    year = YEAR_RE.search(query or "")
    toks = _TOKEN_RE.findall(query or "")

    def dated(i: int) -> bool:  # a year, or a month next to a year or day ("May 1940", "4 June")
        if YEAR_RE.fullmatch(toks[i]):
            return True
        near = [toks[j] for j in (i - 1, i + 1) if 0 <= j < len(toks)]
        return toks[i].lower() in MONTHS and any(t.isdigit() or YEAR_RE.fullmatch(t) for t in near)

    def starts_name(t: str) -> bool:
        return t[0].isupper() and (len(t) >= 3 or t.isupper() and len(t) >= 2 or any(c.isdigit() for c in t))

    def specific(t: str) -> bool:
        if any(c.isdigit() for c in t):
            return len(t) >= 2
        return len(t) >= 3 and t.lower() not in SKIP_WORDS

    names: list[tuple[int, list[str]]] = []
    plain: list[tuple[int, list[str]]] = []
    i = 0
    while i < len(toks):
        if dated(i):
            i += 1
            continue
        if starts_name(toks[i]):
            j = i + 1
            while j < len(toks) and not dated(j):
                if toks[j][0].isupper() or (toks[j].isdigit() and len(toks[j]) <= 3):
                    j += 1  # "Texas No Longer Largest", "Interstate 10"
                    continue
                k = j
                while k < len(toks) and k - j < 2 and toks[k].lower() in NAME_JOINERS:
                    k += 1
                if j < k < len(toks) and toks[k][0].isupper() and not dated(k):
                    j = k + 1  # "National Atlas of the United States"
                    continue
                break
            run = toks[i:j]
            while run and run[0].lower() in ("the", "a", "an"):
                run = run[1:]
            if len(run) == 1 and run[0].lower() in SKIP_WORDS:
                run = []  # a sentence start, not a name: "Historic", "Wide", "Aerial"
            if run:
                names.append((i, run))
            i = j
            continue
        if specific(toks[i]):
            plain.append((i, [toks[i]]))
        i += 1
    kept = names[:1]
    for at, run in names[1:]:
        left = words + 1 - sum(len(r) for _, r in kept)
        if len(run) > left:  # too long to keep whole: its first two words, unless that cuts at a joiner
            run = [] if any(w.lower() in NAME_JOINERS for w in run[:2]) else run[:2]
        if run and len(run) <= left:  # the second name is often the place ("Churchill ... House of Commons")
            kept.append((at, run))
    room = max(1, words + 1 - sum(len(r) for _, r in kept))
    seen = {w.lower() for _, r in kept for w in r}
    for item in plain:
        if room > 0 and item[1][0].lower() not in seen and item[1][0].lower() not in LINK_WORDS:
            seen.add(item[1][0].lower())
            kept.append(item)
            room -= 1
    subject = " ".join(w for _, r in sorted(kept) for w in r)
    if not subject:
        return query
    return f"{subject} {year.group(0)}" if year else subject


SHOT_SIZE_WORDS = {"medium", "establishing", "detail", "extreme", "tight", "overhead", "angle", "tracking",
                   "static", "slow", "panning", "drone", "portrait", "montage", "sequence"}
INTENT_QUERY_WORDS = 6


def intent_queries(intent: str, must_show: list[str]) -> list[str]:
    """Queries for a shot that has none: the specific words of the intent's first clause (shot-size words
    left out), then of must_show, each with the year the intent names. The first eight raw words of the
    intent ("Wide shot of highway traffic on a long") let the shot size lead and cut the subject off.
    [] when neither gives two specific words (the caller then keeps the raw-word form)."""
    year = YEAR_RE.search(intent or "")

    def words_of(text: str) -> str:
        seen: list[str] = []
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", YEAR_RE.sub(" ", text or "")):
            keep = ((len(w) >= 3 or any(c.isdigit() for c in w) or (len(w) == 2 and w[0].isupper() and seen))
                    and w.lower() not in SKIP_WORDS | SHOT_SIZE_WORDS)  # "No" inside a headline stays
            if keep and w.lower() not in (s.lower() for s in seen):
                seen.append(w)
        if len(seen) < 2:
            return ""
        return " ".join(seen[:INTENT_QUERY_WORDS] + ([year.group(0)] if year else []))

    first_clause = re.split(r"[,;.]\s|\bthen\b", intent or "", maxsplit=1)[0]
    return [q for q in dict.fromkeys([words_of(first_clause), words_of(" ".join(must_show or []))]) if q]


def relevance(query: str, raw: "RawResult") -> float:
    """Share of the query's specific words found in the result title, description and tags (0..1)."""
    want = content_tokens(query)
    if not want:
        return 1.0
    extra = raw.extra or {}
    have = content_tokens(" ".join([raw.title, str(extra.get("description", "")), " ".join(map(str, extra.get("tags", []) or []))]))
    return len(want & have) / len(want)


# ---------------------------------------------------------------- network seams

def user_agent_for(contact: str) -> str:
    """User-Agent with the operator contact (Wikimedia's policy asks for one)."""
    contact = (contact or "").strip()
    return f"Vidbush/1.0 (self-hosted documentary tool; {contact})" if contact else DEFAULT_USER_AGENT


CONTACT_USER_AGENT = DEFAULT_USER_AGENT
# The operator contact goes only to hosts whose policy asks for it, never to every source.
CONTACT_HOSTS = ("wikimedia.org", "wikipedia.org", "wikidata.org", "loc.gov", "openverse.org")
HTTP_PROXY = ""  # ffmpeg does not read proxy env vars; passed explicitly when set


def configure(settings: Settings) -> None:
    """Set the User-Agent contact and the throttle overrides for this process."""
    global CONTACT_USER_AGENT, HTTP_PROXY
    CONTACT_USER_AGENT = user_agent_for(settings.key("VIDBUSH_CONTACT"))
    HTTP_PROXY = settings.key("HTTPS_PROXY") or settings.key("HTTP_PROXY")

    throttle.configure(settings.sources)


def _rate_limited(call: Any, url: str, max_wait: float = throttle.MAX_WAIT_S) -> Any:
    """Run call() in a throttle slot for url's host (waited for at most max_wait); 429 waits Retry-After,
    retries, then cools the host."""
    host = throttle.host_of(url)
    for n in range(RATE_LIMIT_RETRIES + 1):
        try:
            with throttle.slot(host, max_wait=max_wait):
                return call()
        except throttle.Throttled as e:
            e.sent = n  # the n attempts before this one reached the host (each answered 429)
            raise
        except RateLimitError as e:
            wait = e.retry_after if e.retry_after is not None else 5.0 * (2 ** n)
            throttle.cool_down(host, max(wait, 5.0))
            if n == RATE_LIMIT_RETRIES or wait > RATE_LIMIT_MAX_WAIT_S:
                raise
        except Exception as e:
            if is_challenge(e):  # pause this host only; its next request waits out the cool-down
                throttle.cool_down(host, throttle.challenge_cooldown(host))
            raise
    raise AssertionError("unreachable")


_CHALLENGE_MARKS = ("just a moment", "cf-chl", "challenge-platform", "attention required", "captcha")


def is_challenge(err: Exception) -> bool:
    """True when a source answered with a bot check page (Cloudflare and the like). Vidbush never tries to
    get past one: the host is paused for throttle.challenge_cooldown(host), then asked once more."""
    low = str(err).lower()
    return ("403" in low or "503" in low or "429" in low) and any(m in low for m in _CHALLENGE_MARKS)


def user_agent_to(url: str) -> str:
    """The contact User-Agent for hosts in CONTACT_HOSTS, the plain one for everything else."""
    host = (urlparse(url).hostname or "").lower()
    return CONTACT_USER_AGENT if any(host == h or host.endswith("." + h) for h in CONTACT_HOSTS) else USER_AGENT


def http_get_json(url: str, params: Optional[dict[str, Any]] = None, headers: Optional[dict[str, str]] = None,
                  timeout: float = 20.0) -> Any:
    hdrs = {"User-Agent": user_agent_to(url), **(headers or {})}
    return _rate_limited(lambda: provider_http.get_json(url, params=params, headers=hdrs, timeout=timeout), url)


def http_post_json(url: str, payload: dict[str, Any], headers: Optional[dict[str, str]] = None,
                   timeout: float = 20.0) -> Any:
    """POST JSON through the same per-host throttle and 429 handling as http_get_json."""
    hdrs = {"User-Agent": user_agent_to(url), **(headers or {})}
    return _rate_limited(lambda: provider_http.post_json(url, payload, headers=hdrs, timeout=timeout), url)


def http_get_bytes(url: str, headers: Optional[dict[str, str]] = None, timeout: float = 60.0) -> bytes:
    """Small downloads held in memory (kept for callers outside sourcing; sourcing streams to disk)."""
    hdrs = {"User-Agent": user_agent_to(url), **(headers or {})}
    return _rate_limited(lambda: provider_http.get_bytes(url, headers=hdrs, timeout=max(timeout, 60.0)), url)


class DownloadTooLarge(TransportError):
    """The asset is over the size cap; size is the Content-Length or the bytes read so far."""

    def __init__(self, size: int) -> None:
        super().__init__(f"download too large ({size} bytes)")
        self.size = size


NET_BYTES: dict[str, int] = {}  # bytes this process received for asset files, per source host (count_bytes)
_net_lock = threading.Lock()


def count_bytes(url: str, n: int) -> None:
    """Add n downloaded bytes to NET_BYTES under url's host (sourcing logs the total per run)."""
    if n > 0:
        host = (urlparse(url).hostname or "local").lower()
        with _net_lock:
            NET_BYTES[host] = NET_BYTES.get(host, 0) + int(n)


def net_bytes() -> int:
    with _net_lock:
        return sum(NET_BYTES.values())


def http_download(url: str, dest: Path, headers: Optional[dict[str, str]] = None, timeout: float = 60.0,
                  max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
    """Stream url into dest. Raises DownloadTooLarge (dest removed) when over max_bytes."""
    hdrs = {"User-Agent": user_agent_to(url), **(headers or {})}
    return _rate_limited(lambda: _stream(url, dest, hdrs, max(timeout, 60.0), max_bytes), url,
                         max_wait=RATE_LIMIT_MAX_WAIT_S)


def _stream(url: str, dest: Path, headers: dict[str, str], timeout: float, max_bytes: int) -> Path:
    import requests
    limit = max(MIN_TRANSFER_S, MAX_TRANSFER_S * max_bytes / MAX_DOWNLOAD_BYTES)
    deadline = time.monotonic() + limit
    try:
        with requests.get(url, headers=headers, timeout=timeout, stream=True) as r:
            if r.status_code >= 400:
                raise http_error_to_exc(r.status_code, r.text[:300], r.headers.get("Retry-After"))
            length = int(r.headers.get("Content-Length") or 0)
            if length > max_bytes:
                raise DownloadTooLarge(length)
            got = 0
            try:
                with open(dest, "wb") as fh:
                    for chunk in r.iter_content(1 << 13):  # small: a chunk arrives only when full, and so does the check
                        got += len(chunk)
                        if time.monotonic() > deadline:
                            raise TransportError(f"download not finished after {limit:.0f} s ({got} bytes)")
                        if got > max_bytes:
                            raise DownloadTooLarge(got)
                        fh.write(chunk)
            finally:
                count_bytes(url, got)
        return dest
    except requests.RequestException as e:
        dest.unlink(missing_ok=True)
        raise TransportError(str(e)[:300]) from e
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def ffmpeg_section(url: str, start: float, length: float, out: Path) -> Path:
    """Copy one section of a remote (or local) video without downloading the rest."""
    remote = "://" in url  # ffmpeg refuses http options on a local file
    http = ["-user_agent", USER_AGENT, *(["-http_proxy", HTTP_PROXY] if HTTP_PROXY else [])] if remote else []
    def call() -> Path:
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{length:.2f}",
             *http, "-i", url, "-map", "0:v:0", "-c", "copy", "-avoid_negative_ts",
             "make_zero", str(out)], timeout=600)
        return out
    if not remote:
        return call()
    with throttle.slot(throttle.host_of(url), max_wait=RATE_LIMIT_MAX_WAIT_S):
        call()
    count_bytes(url, out.stat().st_size if out.exists() else 0)
    return out


# ---------------------------------------------------------------- cache and files

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def url_hash(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]


def ext_from_url(url: str, default: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    return suffix if suffix and len(suffix) <= 5 and suffix[1:].isalnum() else default


def cache_dir(settings: Settings) -> Path:
    d = settings.path(settings.source_cache_folder)
    d.mkdir(parents=True, exist_ok=True)
    return d


def cached_download(url: str, ext: str, settings: Settings, headers: Optional[dict[str, str]] = None,
                    max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
    """Stream url once into the shared cache; later calls reuse the file. DownloadTooLarge over max_bytes."""
    dest = cache_dir(settings) / f"{url_hash(url)}{ext}"
    with _lock_for(str(dest)):
        if dest.exists() and dest.stat().st_size > 0:
            return dest
        tmp = dest.with_suffix(dest.suffix + ".part")
        http_download(url, tmp, headers=headers, timeout=settings.sources.timeout_s, max_bytes=max_bytes)
        if ext.lower() in STILL_EXTS:
            repair_still(tmp)
        tmp.replace(dest)
    return dest


STILL_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}


def repair_still(path: Path) -> None:
    """Re-encode a still that decodes only leniently (archival scans often end in padding instead of the
    JPEG end marker), so every later reader opens it; a file that does not decode at all is left as is."""
    from PIL import Image, ImageFile
    # The lenient switch is process wide: one lock around the strict check and the repair, so no other
    # repair's check passes leniently and no repair has the switch turned off under it.
    with _repair_lock:
        try:
            with Image.open(path) as im:
                im.load()
            return
        except Image.DecompressionBombError:
            return  # too many pixels to check here; kept as downloaded, as before this check existed
        except OSError:
            pass
        before = ImageFile.LOAD_TRUNCATED_IMAGES
        ImageFile.LOAD_TRUNCATED_IMAGES = True  # shortcut: process wide, use a per-file option if PIL adds one
        try:
            with Image.open(path) as im:
                im.load()
                fmt = im.format or "JPEG"
                clean = im.convert("RGB") if fmt == "JPEG" and im.mode not in ("RGB", "L") else im.copy()
            clean.save(path, fmt, **({"quality": 95} if fmt == "JPEG" else {}))
        except OSError:
            pass
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = before


_repair_lock = threading.Lock()


def cached_section(url: str, start: float, length: float, settings: Settings, ext: str = ".mp4") -> Path:
    """ffmpeg_section through the shared cache, keyed by url and range."""
    dest = cache_dir(settings) / f"{url_hash(f'{url}#{start:.1f}+{length:.1f}')}{ext}"
    with _lock_for(str(dest)):
        if dest.exists() and dest.stat().st_size > 0:
            return dest
        tmp = dest.with_name(dest.stem + ".part" + ext)
        try:
            ffmpeg_section(url, start, length, tmp)
        except ToolError:
            if "://" not in url:
                raise
            whole = cached_download(url, ext, settings, max_bytes=MAX_DOWNLOAD_BYTES)
            ffmpeg_section(str(whole), start, length, tmp)
        tmp.replace(dest)
    return dest


def section_window(duration: float, shot_duration: float) -> tuple[float, float]:
    """(start, length) of the part of a long video read as a section when no frame choice is possible
    (segment.py): skips the opening tenth."""
    length = clamp(shot_duration * 4, 40.0, 90.0)
    if duration <= 0:
        return 20.0, length
    return clamp(duration * 0.1, 0.0, max(0.0, duration - length)), min(length, duration)


def cached_video(url: str, ext: str, settings: Settings, shot_duration: float, duration: float = 0.0,
                 size: float = 0.0, shot: Optional[Shot] = None, title: str = "") -> Path:
    """A video in the cache: whole when small, else (size known, or found while streaming) a section.
    With shot, the section is centred where sampled frames show the shot's subject (segment.py; the
    length is read from the file header when unknown), else section_window's fixed offset."""
    if size <= SECTION_OVER_BYTES:
        try:
            return cached_download(url, ext, settings, max_bytes=SECTION_OVER_BYTES)
        except DownloadTooLarge:
            pass
    start, length = section_window(duration, shot_duration)
    if shot is not None:
        from . import segment
        if segment.available():
            total = duration if duration > 0 else segment.remote_duration(url)
            t = segment.choose_time(url, lambda: segment.sampled_frames(url, total), shot, settings, title) \
                if total > length else None
            if t is not None:
                start, end = segment.centred(t, length, total)
                length = end - start
    return cached_section(url, start, length, settings, ext=ext)


def focused_scenes(path: Path, shot: Shot, settings: Settings, key: str, title: str = "") -> list[tuple[float, float]]:
    """Scene spans of a local video; for a long one, only those inside the window where sampled frames
    show the shot's subject (segment.focus_window), so its clips come from there and not from wherever
    the even spread of cut_clips lands. All scenes when no window is chosen."""
    scenes = detect_scenes(path)
    total = scenes[-1][1] if scenes else 0.0
    from . import segment
    win = segment.focus_window(path, total, shot, settings, key, title, clamp(shot.duration * 4, 40.0, 90.0)) \
        if segment.available() else None
    if not win:
        return scenes
    a, b = win
    inside = [(max(s, a), min(e, b)) for s, e in scenes if e > a and s < b]
    return inside or scenes


def link_into(src: Path, out_dir: Path, name: str) -> Path:
    """Hardlink (or copy when linking fails) src into out_dir/name."""
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / name
    if dst.exists():
        return dst
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)
    return dst


def attribution_for(source: str, title: str, author: str) -> str:
    label = SOURCE_LABELS.get(source, source)
    title = title or "Untitled"
    return f"{title} by {author} ({label})" if author else f"{title} ({label})"


def write_sidecar(path: Path, raw: RawResult, attribution: str, flags: list[str]) -> Path:
    """<file>.json next to a project asset with provenance and licence."""
    data = {"source": raw.source, "source_url": raw.download_url or raw.url, "page_url": raw.page_url or raw.url,
            "title": raw.title, "author": raw.author, "licence": normalise_licence(raw.licence),
            "attribution": attribution, "downloaded_at": round(time.time(), 3), "flags": flags}
    if raw.note:
        data["note"] = raw.note
    data.update({k: v for k, v in provenance(raw).items() if v})
    return write_json(path.with_name(path.name + ".json"), data)


def provenance(raw: RawResult) -> dict[str, Any]:
    """What found a result and what is known about it, as Candidate fields (the registry stores the query,
    rank and class in raw.extra; adapters store description or snippet and date)."""
    ex = raw.extra or {}
    desc = str(ex.get("description") or ex.get("snippet") or "")
    try:
        rank = int(ex.get("rank") or 0)
    except (TypeError, ValueError):
        rank = 0
    cls = str(ex.get("query_class") or "")
    return {"query": str(ex.get("query") or ""), "rank": rank, "description": " ".join(desc.split())[:600],
            "date": str(ex.get("date") or "")[:40], "page_url": raw.page_url or "",
            "found_by": f"{raw.source}:{cls}" if cls else raw.source}


def make_candidates(raw: RawResult, path: Path, shot: Shot, settings: Settings,
                    spans: Optional[list[tuple[float, float]]] = None, media: Optional[Media] = None) -> list[Candidate]:
    """Candidates for one stored asset plus its sidecar. spans are (in, out) clip points."""
    licence = normalise_licence(raw.licence)
    attribution = raw.extra.get("attribution") or attribution_for(raw.source, raw.title, raw.author)
    flags = licence_flags(licence, settings)
    if raw.note == "fixture rotation":
        flags.append("fixture_rotation")
    flags += [f for f in raw.extra.get("flags") or [] if f not in flags]  # an adapter's own flags
    write_sidecar(path, raw, attribution, flags)
    media = media or raw.media
    spans = spans or [(0.0, raw.duration if media == "video" else 0.0)]
    url = str(raw.extra.get("asset_key") or "") or raw.page_url or raw.url  # the asset, as registry.raw_key
    return [Candidate(id=f"{shot.id}_{raw.source}_{i}", source=SourceKind(raw.source), url=url,
                      local_path=str(path), media=media, in_point=round(a, 3), out_point=round(b, 3),
                      width=raw.width, height=raw.height, licence=licence, author=raw.author,
                      attribution=attribution, title=raw.title, flags=list(flags), **provenance(raw))
            for i, (a, b) in enumerate(spans)]


# ---------------------------------------------------------------- clip cutting

def detect_scenes(path: Path) -> list[tuple[float, float]]:
    """Scene spans in seconds via PySceneDetect ContentDetector; whole file on failure."""
    from ..util import video_duration
    total = video_duration(path)
    try:
        from scenedetect import ContentDetector, detect
        scenes = detect(str(path), ContentDetector(threshold=27.0))
        spans = [(s.get_seconds(), e.get_seconds()) for s, e in scenes]
    except Exception:  # noqa: BLE001 - scene detection is best effort
        spans = []
    return spans or [(0.0, total)]


def cut_clips(scenes: list[tuple[float, float]], shot_duration: float, max_clips: int = 4,
              min_len: float = 3.0, max_len: float = 12.0) -> list[tuple[float, float]]:
    """Turn scene spans into 3 to 12 s clips, spread over the video, best fits first."""
    target = clamp(max(shot_duration + 1.0, 6.0), min_len, max_len)
    clips: list[tuple[float, float]] = []
    for a, b in scenes:
        a, b = a + 0.2, b - 0.2  # stay clear of the cut itself
        if b - a < min_len:
            continue
        if b - a <= max_len:
            clips.append((a, b))
            continue
        t = a
        while b - t >= min_len:
            clips.append((t, min(b, t + target)))
            t += target
    fits = [c for c in clips if c[1] - c[0] >= shot_duration] or clips
    if len(fits) <= max_clips:
        return fits
    step = len(fits) / max_clips
    return [fits[int(i * step)] for i in range(max_clips)]


class BaseAdapter:
    """Common availability rule: no network in offline mode, keys when required."""

    name: str = ""
    media: set[str] = {"video", "image"}
    key_name: str = ""
    keyword_words: int = 0  # > 0: the engine matches every word, so searches send archive_query(query, n)
    classes: frozenset[str] = frozenset(SOURCE_CLASSES)  # the query classes this adapter serves
    # True when the engine matches descriptions too: its results are never demoted on title words alone
    matches_description: bool = False

    def available(self, settings: Settings) -> bool:
        if settings.offline:
            return False
        return not self.key_name or bool(settings.key(self.key_name))

    def timeout(self, settings: Settings) -> float:
        return settings.sources.timeout_s


_TRACKING = re.compile(r"^(utm_[a-z]+|fbclid|gclid|ref|ref_src)$", re.I)
_WM_THUMB = re.compile(r"/wikipedia/commons/thumb/[0-9a-f]/[0-9a-f]{2}/([^/]+)/[^/]+$")
_WM_FILE = re.compile(r"/wikipedia/commons/[0-9a-f]/[0-9a-f]{2}/([^/]+)$")


def canonical_url(url: str) -> str:
    """One key per picture whatever link found it: tracking parameters dropped, host lowercased, a Wikimedia
    upload (original or thumbnail) keyed by its file name (Dunkirk 2026-12-04: one Commons photo reached two
    shots 3 s apart through links that differed only in utm_source)."""
    u = (url or "").strip()
    if "://" not in u:
        return u
    p = urlparse(u)
    host = p.netloc.lower()
    if host == "upload.wikimedia.org":
        m = _WM_THUMB.search(p.path) or _WM_FILE.search(p.path)
        if m:
            return "wikimedia:" + unquote(m.group(1)).replace(" ", "_")
    q = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)])
    return p._replace(netloc=host, query=q, fragment="").geturl()
