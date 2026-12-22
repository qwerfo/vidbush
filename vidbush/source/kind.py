"""Flag the wrong kind of material from what a source says before download.

A pure text check on title, description, author, source and tags. It never drops a candidate: sourcing
ranks flagged candidates below unflagged ones. Flags:

- ``other_edit``: a finished edit by another creator (explainer, documentary episode, list, compilation,
  reaction, tribute, music track, a channel's branded series, podcast, lecture, interview, ambient loop).
- ``feature_film``: a feature film or television drama (trailer, movie clip, scene, featurette, episode marker).
- ``vlog``: a personal travel or life vlog.

``thumbnail_collage`` cannot be read from text and is left to a later visual check.

Precision beats recall: a false flag demotes a good picture. Archive sources describe holdings, so their
catalogue words ("newsreel", "documentary film", "interview", "Part 1", "drama film" made in the period) are
primary material, not a modern edit; only unambiguous modern-format markers apply to them. Hook-style title
rules (questions, "How ...", big exact numbers, second person) and channel-kind rules apply only to upload
platforms, where the title is the uploader's pitch; stock libraries get only the format markers.
"""

from __future__ import annotations

import re

# Sources whose titles are catalogue records or page titles, not an uploader's pitch.
CATALOGUE_SOURCES = {"archive", "nara", "nasa", "wikimedia", "loc", "chronam", "webimage"}
# Stock libraries: descriptive captions and keyword lists ("Road, cargo, trailer").
STOCK_SOURCES = {"pexels", "pixabay", "openverse"}


def _rx(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), re.IGNORECASE)


# Modern finished-edit formats; safe on any source.
_EDIT_ANY = _rx(
    r"\bexplain(ed|er|s)\b",
    r"\btop\s?\d+\b",
    r"#shorts?\b",
    r"\bin \d+ (minutes|mins|seconds)\b",
    r"\breact(s|ion|ing)?\b",
    r"\b(official )?(music|lyrics?) video\b",
    r"\bofficial audio\b",
    r"\bpodcast\b",
    r"\bfull documentary\b",
    r"\b(for|to) sleep\b",
    r"\basmr\b",
    r"\baudiobook\b",
    r"\blo-?fi\b",
    r"\bscreensaver\b",
    r"\b(gameplay|playthrough|let'?s play)\b",
    r"\bsimulator\b",
)

# Edit formats that are catalogue words on an archive ("documentary film", "interview", "episode").
_EDIT_UPLOAD = _rx(
    r"\bdocumentar(y|ies)\b",
    r"\bdocuseries\b",
    r"\bcompilation\b",
    r"\btribute\b",
    r"\blecture\b",
    r"\binterview(s|ed)?\b",
    r"\bwebinar\b",
    r"\b(council|committee|board|annual|commission|public) meeting\b",
    r"\b(full )?episode\b",
    r"\bep\.? ?\d+\b",
    r"\bwhat happened\b",
    r"\b(real|true|untold|whole|full|entire) (story|history)\b",
    r"\btruth\b",
    r"\buncensored\b",
    r"\bhistory of\b",
    r"\b\d+ (best|worst|most|greatest|things|facts|reasons|places|incredible|amazing|extreme|ways|causes|signs|mistakes|secrets|lessons)\b",
    r"\b(tutorial|how to|tips|unboxing|review(ed|ing)?|facts)\b",
    r"\banimated\b",
    r"\bsoundtrack\b",
    r"\bsoundscape\b",
    r"\baudio\b",
    r"\b(best|hq|hd|high quality) sound\b",
)
# An uploader's own format hashtags in the description.
_EDIT_DESC_UPLOAD = _rx(r"#(documentary|explained|explainer|shorts|podcast|reaction|vlog)\b")

# Uploader pitch: a question, a "How/Why/What" hook at the start of a title segment, a big exact number,
# second person, or a POV hook.
_HOOK = _rx(
    r"\?",
    r"(^|[:|\-\u2013\u2014]\s*)(how|why|what|who|when|where|could|would|did|can) \w",
    r"\b\d{1,3}(,\d{3})+\b",
    r"\byou(r|'re|'ll)?\b",
    r"^pov\b",
)

# Channel kinds that publish edits, read from the author name. An archive, footage, film or museum channel
# holds primary material and is exempt.
_EDIT_AUTHOR = _rx(
    r"histor(y|ies|ic|ical)",
    r"\bdocumentar(y|ies)\b",
    r"explain",
    r"\bstories\b",
    r"\btales\b",
    r"\brecaps?\b",
    r"\breacts\b",
    r"\breaction",
    r"\basmr\b",
    r"\blo-?fi\b",
    r"\bsleep",
    r"\bpodcast\b",
    r"\batlas\b",
    r"\bfacts\b",
    r"\bspeeches\b",
)
_PRIMARY_WORDS = _rx(r"archive", r"footage", r"\bfilms?\b", r"newsreel", r"museum", r"library", r"path[e\u00e9]")

_FILM_ANY = _rx(
    r"\b(official|teaser|theatrical|final|first|movie|film) trailer\b",
    r"[-|]\s*trailer\b",
    r"\btrailer\s*[|(\[]",
    r"\bteaser\b",
    r"\bmovie ?clips?\b",
    r"\bfilm clips?\b",
    r"\bofficial clip\b",
    r"\bfull movie\b",
    r"\(\d{4} (film|movie)\)",
    r"\bfeaturette\b",
    r"\bbehind the scenes\b",
    r"\bbloopers?\b",
    r"\bvfx\b",
    r"\bdeleted scenes?\b",
    r"\bs\d{1,2} ?e\d{1,3}\b",
    r"\(s\d{1,2}, ?e\d{1,3}\)",
    r"\bseason \d+,? episode\b",
    r"\bimax\b",
    r"\b(c|k)-?drama\b",
    r"\beng sub\b",
)

# A scene named at the end of a title segment ("... Bombing Scene (2/10)", "| Dunkirk Scene").
_FILM_SCENE = re.compile(r"\bscenes?\s*($|[|(\[\-\u2013])", re.IGNORECASE)

# Description markers of a modern film or television drama; safe on catalogue records too.
_FILM_DESC = _rx(
    r"\(\d{4} (film|movie)\)",
    r"\b(comedy|action|adventure|horror|thriller|family|animated) (film|movie)\b",
    r"\bgenre:",
    r"\bcopyrights? .{0,40}\bowned by\b",
    r"\b(movie|film|official) clip\b",
    r"\bin theaters\b",
    r"\bblu-?ray\b",
)
# Description markers that a catalogue also uses for period films ("starring" newsreaders, "drama film" 1942).
_FILM_DESC_UPLOAD = _rx(r"\bstarring\b", r"\b(drama|war|feature) (film|movie)\b")

# A catalogue's opening sentence for an acted film of any age: "is a 1926 American silent film featuring ...".
# A film of record ("is a 1941 German propaganda film") is primary material.
_FILM_RECORD = re.compile(r"\bis an? (18|19|20)\d\d ((?:[\w'-]+,? ){0,7}?)(film|movie|cartoon|serial|melodrama|comedy)\b",
                          re.IGNORECASE)
_RECORD_KIND = _rx(r"documentar", r"propaganda", r"newsreel", r"training", r"educational", r"industrial",
                   r"instructional", r"travelogue", r"actuality", r"\bnews\b", r"\bamateur\b", r"\bhome\b")
_FILM_CREDITS = _rx(r"\bscreenplay( by)?\s*:", r"\bsilent (drama|comedy|melodrama|western|romance|feature)\b")

# Clip channel kinds, read from the author name.
_FILM_AUTHOR = _rx(r"\bmovie ?clips?\b", r"\bcinema\b", r"\bfilm ?clips?\b", r"\bscenes\b")

_VLOG = _rx(
    r"\bvlogs?\b",
    r"\bmy (trip|journey|first|life)\b",
    r"\bour (trip|journey|road trip|first)\b",
    r"\bday in the life\b",
    r"\b(i|we) (went|visited|tried|spent|drove|flew|stayed|found|boarded|explored|moved|tested)\b",
    r"\btravel guide\b",
    r"\bthings to do\b",
    r"\bwith me\b",
    r"\bcamping\b",
    r"\b(spending|spent) \d+ (days|nights|hours)\b",
    r"\b\d+ days (in|on|at|across|camping)\b",
)


MODERN_UPLOAD_YEAR = 2005  # user videos start here; a public archive's older dates are the record's own
# An uploader talking about a channel or today's episode: never a catalogue record.
_CHANNEL_TALK = _rx(
    r"\bpatreon\.com\b", r"\bbuymeacoffee\b", r"\b(my|our) (2nd |second )?channel\b",
    r"\bsubscribe (to|for|now|and)\b", r"\bcheck out (my|our|\w+( \w+)?'s) (video|channel)",
    r"\btoday,? (we|i|i'm|we're) (\w+ )?(look|investigat|explor|showcas|discuss|cover|tell)",
    r"\bviewer discretion\b", r"\bmade by me\b",
)


def _year(date: str) -> int:
    m = re.match(r"\s*(\d{4})\b", date or "")
    return int(m.group(1)) if m else 0


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\u2019", "'")).strip()


def kind_flags(
    title: str,
    description: str = "",
    author: str = "",
    source: str = "",
    duration: float = 0.0,
    tags: list[str] | None = None,
    date: str = "",
) -> list[str]:
    """Return the wrong-kind flags ("other_edit", "feature_film", "vlog") the free metadata shows.

    ``duration`` is accepted for callers that have it; no text rule needs it yet (a short clip is not by
    itself the wrong kind). ``date`` is the record's own date: a video a public archive dates in the upload age
    is an upload like any other, so the upload platforms' edit rules apply to it.
    """
    title, description, author = _norm(title), _norm(description), _norm(author)
    src = (source or "").lower()
    upload = src not in CATALOGUE_SOURCES and src not in STOCK_SOURCES
    head = " ".join([title, *(tags or [])])
    primary = bool(_PRIMARY_WORDS.search(f"{title} {author}"))
    flags: list[str] = []

    edit = bool(_EDIT_ANY.search(head)) or author.lower().endswith(" - topic")
    if upload:
        edit = edit or bool(_EDIT_UPLOAD.search(head) or _HOOK.search(title) or _EDIT_DESC_UPLOAD.search(description))
        edit = edit or (not primary and bool(_EDIT_AUTHOR.search(author)))
    elif src == "archive" and not primary:
        edit = edit or bool(_CHANNEL_TALK.search(description))
        if _year(date) >= MODERN_UPLOAD_YEAR:
            edit = edit or bool(_EDIT_UPLOAD.search(head) or _EDIT_AUTHOR.search(author)
                                or _EDIT_DESC_UPLOAD.search(description) or re.search(r"\?|\byou(r|'re)?\b", title, re.I))
    if edit:
        flags.append("other_edit")

    film = bool(_FILM_ANY.search(head) or _FILM_DESC.search(description) or _FILM_CREDITS.search(description))
    record = _FILM_RECORD.search(description)
    film = film or bool(record and not _RECORD_KIND.search(record.group(2)))
    if upload:
        film = film or bool(_FILM_SCENE.search(title) or _FILM_AUTHOR.search(author))
        film = film or bool(_FILM_DESC_UPLOAD.search(description))
    if film:
        flags.append("feature_film")

    if upload and _VLOG.search(head):
        flags.append("vlog")
    return flags
