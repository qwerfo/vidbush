"""AI image candidates through the image seat.

generate_ai_candidate(shot, ctx, prompt=None) -> Candidate writes
work/ai/<shot_id>_<n>.png and returns Candidate(source=ai_image). The seat
handles the sticky provider and the per image cost ceiling. Prompts are
positive only (diffusion models have no negation); unwanted content travels
as a separate negative prompt.
"""
from __future__ import annotations

import inspect
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from .. import prompt_set
from ..models import Candidate, Shot, SourceKind
from ..util import no_em_dash, stable_hash, write_json

_STYLE = ("Photographic documentary still, natural light, realistic detail, era-correct clothing, vehicles "
          "and architecture, 35mm lens. One single continuous photograph of one moment, one unbroken frame from "
          "edge to edge. {frame} People appear only as anonymous figures, never as the likeness of a named real "
          "person.")
# The image seat may return 3:2 or square, which is cropped to 16:9 and then letterboxed, so the safe band is
# stated for the worst canvas: the middle half of the picture height.
_BAND = ("Composed for a wide cinematic {ratio}:1 frame: every head and the main subject sit inside the middle half "
         "of the picture height with headroom, nothing important in the top or bottom quarter.")
_FULL = "Wide 16:9 composition with every head and the main subject inside the frame with headroom."
DEFAULT_LETTERBOX = 2.39


def house_style(ratio: Optional[float] = DEFAULT_LETTERBOX) -> str:
    """House style for a film letterboxed to ratio (None: no letterbox, the full 16:9 frame shows)."""
    return _STYLE.format(frame=_BAND.format(ratio=f"{ratio:g}") if ratio else _FULL)


HOUSE_STYLE = house_style()

# ---- fable1 prompt set (docs/FABLE_PROMPTS.md). The style is added after the safety rewrite, so it
# reaches the image model word for word; it names no object (the old "vehicles and architecture" drew them
# into empty land) and states the frame for all four edges, the wording that passed on retries.
_STYLE_FABLE1 = ("{look}, available light, realistic detail, everything in the picture true to its period, 35mm "
                 "lens. One single continuous photograph of one moment, one unbroken picture from edge to edge. "
                 "{frame} People appear only as anonymous figures, never as the likeness of a named real person.")
_BAND_FABLE1 = ("Composed for a wide cinematic {ratio}:1 frame that shows only the middle of the picture height: "
                "every head and the main subject from top to bottom sit inside the middle half of the picture "
                "height, with open space above the highest point. Every figure is wholly inside the picture with "
                "clear margin at the left and right edges; a crowd is seen from far enough back that every figure "
                "in it is whole. A tall subject is complete, with open space above its top.")
_FULL_FABLE1 = ("Wide 16:9 composition: every head and the main subject from top to bottom are inside the picture "
                "with open space above the highest point. Every figure is wholly inside the picture with clear "
                "margin at the left and right edges; a crowd is seen from far enough back that every figure in it "
                "is whole. A tall subject is complete, with open space above its top.")
_PEOPLE_FABLE1 = "Every person is small in the picture, far off or seen from behind."


def _look(era: str) -> str:
    """The photographic look of the period, the rule of shots.assembler.ai_prompt (which never reached the
    image model): black and white before 1935, period colour before 1975. An era given only as a century
    ("early 19th century") counts when it is the 19th or earlier."""
    m = re.search(r"\b(?:1[5-9]|20)\d\d", era or "")
    year = int(m.group(0)) if m else 0
    c = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)[- ]century", era or "", re.I)
    if not year and c and int(c.group(1)) <= 19:
        year = max(1, (int(c.group(1)) - 1) * 100)
    if year and year < 1935:
        return "Black and white documentary photograph"
    if year and year < 1975:
        return "Documentary photograph in the muted colour of period film stock"
    return "Documentary photograph"


def house_style_fable1(ratio: Optional[float] = DEFAULT_LETTERBOX, era: str = "") -> str:
    return _STYLE_FABLE1.format(look=_look(era),
                                frame=_BAND_FABLE1.format(ratio=f"{ratio:g}") if ratio else _FULL_FABLE1)


BASE_NEGATIVE = ["text", "captions", "watermark", "logos", "letters", "signature", "newspaper headlines",
                 "news chyrons or TV station branding", "the likeness of a named real person", "split panels",
                 "collage", "diptych", "grid", "multiple frames", "border"]
_LEADING = re.compile(r"^(archival footage|footage|stock footage|historical photograph|photograph|photo|image|"
                      r"documentary photograph|wide establishing (archival )?footage|close detail photograph)"
                      r"\s+of\s+", re.I)
# negations inside a positive prompt: "no text, no captions", "Do not include ...", "without logos"
_NEGATION = re.compile(r"(?:,\s*|\.\s*|^)(?:no|without|do not include|avoid)\s+[^.]*", re.I)
_FILM_WORDS = re.compile(r"\b(footage|film|filmed|video|clip|reel)\b", re.I)


def build_prompt(shot: Shot, prompt: Optional[str] = None) -> str:
    """Positive image prompt: subject, era, setting, light and lens only. Unwanted things go to negative_prompt."""
    base = (prompt or shot.ai_prompt or "").strip()
    if not base:
        subject = _LEADING.sub("", shot.intent.strip().rstrip("."))
        base = subject[:1].upper() + subject[1:] + "." if subject else "Documentary scene."
        if shot.must_show:
            base += f" Clearly showing {', '.join(shot.must_show)}."
    base = _NEGATION.sub(".", base)
    base = re.sub(r"(\.\s*){2,}", ". ", base).strip(" .") + "."
    if "natural light" not in base.lower():
        base = f"{base} {HOUSE_STYLE}"
    return no_em_dash(" ".join(base.split()))


def negative_prompt(shot: Shot, prompt: Optional[str] = None) -> str:
    """Negative prompt for diffusion models: house negatives, negations found in the prompt and must_avoid.

    must_avoid entries that talk about footage or film make no sense for a still and are left out.
    """
    terms = list(BASE_NEGATIVE)
    for m in _NEGATION.finditer(prompt or shot.ai_prompt or ""):
        body = re.sub(r"^[,.\s]*(no|without|do not include|avoid)\s+", "", m.group(0), flags=re.I)
        terms += [t for t in re.split(r",\s*(?:no\s+)?|\s+or\s+|\s+and\s+", body) if t]
    terms += [t for t in shot.must_avoid if not _FILM_WORDS.search(t)]
    out: list[str] = []
    for t in terms:
        t = " ".join(t.strip(" .").split()).lower()
        if t and t not in out:
            out.append(t)
    return no_em_dash(", ".join(out))


def next_ai_index(shot: Shot, work: Path) -> int:
    """First n not used by an existing ai candidate id or file for this shot."""
    used = {c.id for c in shot.candidates}
    n = 1
    while f"{shot.id}_ai_image_{n}" in used or (work / "ai" / f"{shot.id}_{n}.png").exists():
        n += 1
    return n


def _earlier_still(shot: Shot, work: Path, asked: str) -> Optional[tuple[int, Path]]:
    """(n, file) of a still an earlier run made for this shot from the same prompt, not yet a candidate here. A
    stopped judge stage resumes from the shot list of sourcing, which holds none of its stills."""
    used = {c.id for c in shot.candidates}
    found = []
    for note in (work / "ai").glob(f"{shot.id}_*.json"):
        n = note.stem[len(shot.id) + 1:]
        if not n.isdigit() or f"{shot.id}_ai_image_{n}" in used:
            continue
        try:
            same = json.loads(note.read_text(encoding="utf-8")).get("asked") == asked
        except (OSError, ValueError, AttributeError):
            continue
        if same and _size(note.with_suffix(".png"))[0]:
            found.append((int(n), note.with_suffix(".png")))
    return min(found, default=None)


SAFE_SYSTEM = ("You rewrite prompts for a photographic image model used in documentaries. Change wording, never "
               "content: keep every subject with its count, every action and every relationship (who pulls, rides, "
               "carries or holds what), every Must keep item, and the scene, place, era, mood and composition. "
               "Remove every named real person (describe an anonymous person of the right age and role instead), "
               "every brand, company, channel or station name, and anything that asks for readable text: "
               "headlines, signs, captions, labels, numbers, charts, maps with words. The narration is context: "
               "use it to keep the subject true to what is said, never copy its names or text. A Problem line says "
               "what the last image got wrong: write the prompt so the picture shows the Must keep items instead, "
               "and never describe the wrong picture. Return JSON "
               '{"prompt": "<one paragraph, under 90 words>", "removed": ["<every person name, brand, company, '
               'channel or station name and readable text you removed, as written in the prompt>"]}.')
# fable1: only the scene goes through the rewrite (style, framing and the place and period lines are added by
# code afterwards), so the editor has nothing fixed to re-word and the length limit fits the input.
SAFE_SYSTEM_FABLE1 = (
    "You make one scene description safe for a photographic image model. The scene is a generated still in a "
    "documentary film. Your text is sent to the image model word for word, in front of style and framing "
    "sentences that code adds, and the model draws every word it reads. So write only what the picture shows, "
    "in plain whole sentences: no labels, no instructions, no style or camera words.\n"
    "What you get:\n"
    "- Prompt: the scene as planned.\n"
    "- Must keep: things that have to stay visible. Work them into the sentences.\n"
    "- Narration: what the viewer hears during the still. It keeps the subject true; take no names or wording "
    "from it.\n"
    "- Problem (retries only): what a checker saw wrong in the last picture. Write the scene so the picture comes "
    "out right by saying what is there (for a cut head: the whole figure with space around it). Do not "
    "describe the wrong picture, the model would draw it again.\n"
    "- Must keep these words, Remove what the last rewrite still named (second ask only): your last answer lost "
    "or kept these, so fix exactly that.\n"
    "Change only this:\n"
    "1. A named real person becomes an anonymous person of the same role, age and dress, because the model "
    "would invent a face for the name.\n"
    "2. A brand, company, channel or station name becomes the plain thing it is on.\n"
    "3. Anything to be read (a headline, sign, caption, label, written number, chart, screen, lettered map) becomes the "
    "plain object or is left out, because the model garbles lettering.\n"
    "Keep everything else: every subject with its count, every action and who does what to what (who pulls, "
    "rides, carries or holds what), the place and its name, the period, season, light and mood. When nothing "
    "needs changing, return the scene as it is, and add nothing of your own.\n"
    'Return JSON {"prompt": "<the scene, one paragraph>", "removed": ["<each person name, brand, company, '
    'channel or station name and each piece of readable text you took out, as written in the Prompt>"]}.')
# Text artifacts as noun phrases, never single words: 'a letter home', 'document the war' or 'a record label' are
# scenes, while 'a newspaper headline' or 'a map of the trail' are text an image model would invent.
TEXT_SUBJECT_RE = re.compile(
    r"\b(?:headlines?|front pages?|newspaper (?:pages?|articles?|clippings?|columns?)|"
    r"(?:labell?ed|annotated|lettered|printed|road|street|survey|wall|world|US|U\.S\.|atlas) maps?|maps? (?:of|showing|with|marking|labell?ed)|"
    r"(?:text|wording|words|pages?) of (?:an? |the )?(?:letter|telegram|document|report|diary|treaty|law|song|book)|"
    r"document pages?|web ?pages?|websites?|sheet music|musical scores?|(?:bar|line|pie|data) (?:charts?|graphs?)|"
    r"(?:charts?|graphs?) (?:of|showing))\b", re.I)
_WORD = re.compile(r"[\w'-]+")  # unicode words; hyphens split later, so 'sea-ice' meets 'sea ice'
_NAME_WORD = re.compile(r"[^\W\d_][\w'-]*")  # a word that starts with a letter of any alphabet
# Stems of what the rewrite removes on purpose (text bearing objects), so dropping them is not lost content.
_TEXT_OBJECT_STEMS = {"sign", "poster", "banner", "plaque", "placard", "billboard", "label", "headline", "caption",
                      "ticket", "text", "lettering", "wording", "word", "read", "say", "written"}
# Counts are content although STOP lists some of them as filler.
_COUNT_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                "twenty", "dozen", "dozens", "pair", "team", "both", "single", "lone", "hundreds", "thousands"}
# Words that say the same count: 'single' rewritten 'one' and 'three' rewritten '3' keep the count.
_SAME_COUNT = [{w, str(i + 1)} for i, w in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight",
                                                       "nine", "ten", "eleven", "twelve"])]
_SAME_COUNT[0] |= {"single", "lone", "sole"}
_SAME_COUNT[1] |= {"pair", "both", "couple", "twin"}
# Pronouns, auxiliaries and generic verbs carry no subject, count, action or relationship of their own.
_FILLER = {"him", "himself", "herself", "themselves", "we", "us", "our", "you", "your", "me", "my", "someone",
           "something", "am", "being", "do", "does", "did", "doing", "done", "get", "gets", "getting", "got",
           "make", "makes", "making", "made", "take", "takes", "taking", "taken", "took", "set", "sets", "setting",
           "show", "shows", "showing", "shown", "seen", "appear", "appears"}
_APOS = str.maketrans("’‘", "''")
_POSSESSIVE = re.compile(r"'s$|(?<=s)'$")  # "musher's", "sleds'"


def needs_readable_text(shot: Shot) -> bool:
    """True when the shot's subject is text to be read (a labelled map, a headline, a document, sheet music)."""
    return bool(TEXT_SUBJECT_RE.search(" ".join([shot.intent, *shot.must_show])))


def _stem(word: str) -> str:
    """Plain form for a prefix match: possessive, plural, -ing and -ed go, and a doubled last consonant is
    undoubled ('hitting' meets 'hit', 'flipping' meets 'flips', 'tiled' meets 'tile', "musher's" meets 'musher')."""
    word = _POSSESSIVE.sub("", word.translate(_APOS))
    if (len(word) > 5 and word.endswith("ing")) or (len(word) > 4 and word.endswith("ed")):
        word = word[:-3] if word.endswith("ing") else word[:-2]
        return word[:-1] if len(word) > 2 and word[-1] == word[-2] and word[-1] not in "aeiouslz" else word
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _keep_words(keep: list[str], names: Any = ()) -> list[str]:
    """Content words and counts of the keep items. Words of names (what the editor says it removed) never
    count, nor do codes ('I-80'), short acronyms ('US', 'TV'), pronouns, auxiliaries, generic verbs and text
    bearing objects. No capital letter rule: the editor that removes names is the one that names them."""
    from ..shots.ideas import STOP
    named = {_POSSESSIVE.sub("", w).casefold() for n in names for raw in _WORD.findall(n.translate(_APOS))
             for w in raw.split("-") if w}
    words: list[str] = []
    for raw in _WORD.findall(" ".join(keep).translate(_APOS)):
        if re.search(r"\d", raw) and not raw.isdigit():
            continue  # a code such as 'I-80' or 'B-29' names a thing, it is not a count
        for w in filter(None, raw.split("-")):
            base = _POSSESSIVE.sub("", w).strip("'")
            low = base.casefold()
            if (not base or low in named or (base.isupper() and 2 <= len(base) <= 3)
                    or (len(base) < 2 and not base.isdigit())):
                continue
            if (low in STOP and low not in _COUNT_WORDS) or low in _FILLER or _stem(low) in _TEXT_OBJECT_STEMS:
                continue
            words.append(base)
    return words


def lost_keep_words(old: str, new: str, keep: list[str], names: Any = ()) -> list[str]:
    """Content words and counts of keep items that the old prompt had and the new one lost; a count matches
    its synonyms and digits, and a word its reworded forms."""
    old, new = old.translate(_APOS), new.translate(_APOS)

    def has(text: str, w: str) -> bool:
        low = w.casefold()
        forms = next((g for g in _SAME_COUNT if low in g), {low})
        return any(re.search(rf"\b{re.escape(_stem(f))}" + (r"\b" if f.isdigit() else ""), text, re.I)
                   for f in forms)

    return list(dict.fromkeys(w for w in _keep_words(keep, names) if has(old, w) and not has(new, w)))


def _contains(text: str, item: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(item.translate(_APOS))}(?!\w)", text.translate(_APOS)) is not None


def _name_forms(names: list[str]) -> list[str]:
    """names plus the surname of each two or three word personal name ('Leonhard Seppala' adds 'Seppala'),
    because a prompt that names someone in full often names them again by surname ("Seppala's sled")."""
    out = list(names)
    for n in names:
        ws = n.split()
        if 2 <= len(ws) <= 3 and all(w[0].isupper() and any(c.islower() for c in w) for w in ws):
            out.append(ws[-1])
    return list(dict.fromkeys(out))


def guess_names(text: str, keep: Optional[list[str]] = None) -> list[str]:
    """Heuristic names, only for when the editor names none (no usable answer, or the old answer shape).
    A run of capitalised words is a name, except one word opening a sentence that has no inner capital
    ('McDonald', "O'Brien") and is neither capitalised mid-sentence elsewhere nor a name in a keep item; all caps words of 4+ letters are names; 2 and 3 letter
    acronyms ('US', 'TV') stay."""
    text = text.translate(_APOS)
    toks = list(_NAME_WORD.finditer(text))

    def base(w: str) -> str:
        return _POSSESSIVE.sub("", w)

    def opens(m: re.Match) -> bool:
        before = text[:m.start()].rstrip(" \"'(")
        return not before or before[-1] in ".!?:;"

    mid = {base(m.group(0)) for m in toks if m.group(0)[0].isupper() and not opens(m)}
    kept: set[str] = set()
    for item in keep or []:
        ws = _NAME_WORD.findall(item.translate(_APOS))
        kept |= {base(w) for i, w in enumerate(ws)
                 if w[0].isupper() and (i > 0 or len(ws) == 1 or ws[1][0].isupper())}
    names: list[str] = []

    def flush(run: list[re.Match]) -> None:
        words = [m.group(0) for m in run]
        if not words:
            return
        if (opens(run[0]) and len(words) == 1 and base(words[0]) not in mid | kept
                and not any(c.isupper() for c in words[0][1:])):
            return  # an opening capital is a sentence start, not a name
        if len(words) == 1 and words[0].isupper() and len(words[0]) <= 3:
            return  # a short acronym
        names.append(" ".join(words))

    run: list[re.Match] = []
    for m in toks:
        if m.group(0)[0].isupper():
            if run and not text[run[-1].end():m.start()].isspace():
                flush(run)
                run = []
            run.append(m)
        else:
            flush(run)
            run = []
    flush(run)
    names += [m.group(0) for m in toks if m.group(0).isupper() and len(m.group(0)) >= 4]
    return list(dict.fromkeys(base(n) for n in names))


# Only nouns that rarely follow a surname: "Yup'ik woman" is a people, "Kennedy family" is a name.
_PEOPLE_NOUN = r"(?:wom[ae]n|m[ae]n|people|elders?|villagers?|hunters?|fishermen|settlers?|schoolchildren)"


_RANK = (r"(?:general|marshal|colonel|major|captain|lieutenant|sergeant|private|admiral|commander|lord|lady|sir|king|queen|"
         r"prince|princess|president|governor|senator|judge|doctor|professor|gen|col|capt|lt|sgt|dr|mr|mrs|miss|ms)")

_SITE = (r"(?:streets?|quays?|harbou?rs?|ports?|docks?|beach(?:es)?|coast|cliffs?|islands?|castle|town|city|village|station|"
         r"airport|airfield|waterfront|skyline|outskirts|suburbs?|railway|out)")


def _gone_to(name: str, text: str, story: str) -> bool:
    """A town of one word is often a surname too (Montgomery, Wellington, Jackson): it is the town only where the text
    or the story is at, in or from it or names its street, port or cliffs, and nobody of that name has a rank."""
    n, both = re.escape(name), f"{text}. {story}".translate(_APOS)
    return bool(re.search(rf"\b(?:at|in|into|from|off|outside|near|over|above|occupied|{_SITE} of) {n}\b(?!')|\b{n} {_SITE}\b", both, re.I)) \
        and not re.search(rf"\b{_RANK}\.? {n}\b", both, re.I)


def places_named(text: str, story: str = "") -> list[str]:
    """Place names in text as the text writes them; a name the text or the story gives a person or an animal
    (a dog called Togo) is no place."""
    from ..mg import geo
    plain = re.sub(r"'s\b", "", text.translate(_APOS))  # "Minnesota's lake country"
    creatures = geo.creature_names(f"{plain}. {story}")
    hits = [n for n, _, _ in geo.find_places(plain, creatures)]
    hits += [n for n in guess_names(plain) if geo.region_name(n)  # states and provinces the gazetteer lacks
             and n.lower() not in geo.AMBIGUOUS and geo.norm(n) not in creatures]
    # Togo, Chad and Jordan are also given names: a country counts only where the text goes to it or is in it
    where = "|".join(sorted(geo.LOCATIVE - {"of", "and", "between"}) + ["over", "across", "northern", "southern"])
    town = [n for n in hits if " " not in n and not geo.is_country(n)
            and (n.lower() in geo.AMBIGUOUS or not geo.region_name(n))]
    here = [n for n in dict.fromkeys(hits) if _contains(plain, n) and (n not in town or _gone_to(n, text, story)) and (
        not geo.is_country(n) or re.search(rf"\b(?:{where}) (?:the )?{re.escape(n)}\b", plain, re.I))]
    # "Dover 1940": the narration that says "at Dover" settles what the shot's own words leave open
    return here or ([n for n in places_named(story) if _contains(plain, n)] if story else [])


_SERVICE = {"navy", "army", "admiralty", "infantry", "cavalry", "marines", "corps", "guard", "force", "forces", "fleet",
            "ensign", "luftwaffe", "wehrmacht"}


def _side(word: str, after: str) -> bool:
    """word says which people or side ("German tanks", "British and French soldiers"), not who."""
    from ..shots.ideas import STOP
    from ..source.firstlook import DEMONYMS, _demonym
    w = word.lower()
    if w in DEMONYMS or w.rstrip("s") == "german":
        return True
    noun = re.match(r"\s+([a-z]+)", after)  # "Siberian dogs" is a kind, "Brian at a table" is a man, and so is Sherman
    return not w.endswith("rman") and _demonym(w) and noun is not None and noun.group(1) not in STOP


def main_place(story: str) -> str:
    """The place the narration names most, three times or more: where the film is unless a shot says otherwise."""
    said = Counter({n: len(re.findall(rf"(?<!\w){re.escape(n)}(?!\w)", story)) for n in places_named(story)})
    return next((n for n, k in said.most_common(1) if k >= 3), "")


def guess_private_names(text: str, keep: Optional[list[str]] = None, story: str = "") -> list[str]:
    """guess_names less the places, peoples, sides and services in it: those are facts the picture needs (without
    them a Yup'ik woman was drawn as any woman and German tanks of 1940 as American ones), not likenesses."""
    plain = text.translate(_APOS)
    places = {p.casefold() for p in places_named(text, story) + places_named(story)}
    names = []
    for n in guess_names(text, keep):
        ws = n.split()
        after = plain[plain.find(n) + len(n):]
        while ws and (ws[0] in ("A", "An", "The") or _side(ws[0], after if len(ws) == 1 else "")):
            ws = ws[1:]  # "German Heinkel" leaves "Heinkel"
        if ws and ws[-1].casefold() not in _SERVICE:
            names.append(" ".join(ws))
    return [n for n in names if n.casefold() not in places
            and not ((len(n.split()) == 1 or n.split()[0].casefold() in places) and re.search(rf"(?<!\w){re.escape(n)} {_PEOPLE_NOUN}\b", plain))]


_DANGLING = r"(?:and|or|with|of|by|beside|from|to|for|as|near)"


def without_names(text: str, names: Any) -> str:
    """text with every name (and its possessive) deleted, then whitespace and punctuation tidied, so a prompt
    kept as it was never sends a name to the image model."""
    if not names:
        return text
    out = text.translate(_APOS)
    for n in sorted(names, key=len, reverse=True):
        out = re.sub(rf"(?<!\w){re.escape(n.translate(_APOS))}(?:'s|')?(?!\w)", " ", out, flags=re.I)  # the editor may list a name in other casing
    for _ in range(3):
        out = re.sub(r"\s+([,.;:!?])", r"\1", out)
        out = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", out)
        out = re.sub(rf"\b{_DANGLING}\s*(?=[,.;:!?]|$)", "", out, flags=re.I)
        out = re.sub(rf"(^|[.!?]\s*)\s*(?:{_DANGLING}\b|[,;:.])\s*", r"\1", out, flags=re.I)
    out = " ".join(out.split())
    return re.sub(r"(^|[.!?]\s+)(\w)", lambda m: m.group(1) + m.group(2).upper(), out)


def _content_count(text: str) -> int:
    from ..shots.ideas import STOP
    return sum(1 for w in re.findall(r"[^\W\d_]{3,}", text) if w.lower() not in STOP)


def _answer(raw: Any) -> tuple[Optional[str], Optional[list[str]]]:
    """(prompt, removed). A bare string or {"prompt"} without "removed" is the old answer shape: removed None."""
    if isinstance(raw, str):
        return raw, None
    if not isinstance(raw, dict):
        return None, None
    removed = raw.get("removed")
    return raw.get("prompt"), ([str(r) for r in removed if str(r).strip()] if isinstance(removed, list) else None)


_SEASONS = ("winter", "spring", "summer", "autumn", "fall")


def setting_words(brief: str) -> list[str]:
    """The season and year or decade of the clause's setting, which the prompt rewrite must keep: a still
    without them showed deep snow under a line set in summer (night 3)."""
    low = brief.lower()
    return ([w for w in _SEASONS if re.search(rf"\b{w}\b", low)]
            + re.findall(r"\b(?:1[5-9]|20)\d0s\b|\b(?:1[5-9]|20)\d\d\b", brief))


def _story(ctx: Any) -> str:
    from ..judge.judge import narration_by_beat
    return " ".join(narration_by_beat(ctx).values())


def safe_prompt(text: str, ctx: Any, keep: Optional[list[str]] = None, narration: str = "",
                problem: str = "", names: Optional[list[str]] = None) -> str:
    """The prompt with named people, brands and readable text rewritten out by the editor seat. Image models
    render names as fake likenesses and text as invented, often wrong, facts. The editor lists what it removed;
    those are names to the keep check (never lost content) and must not appear in the rewrite. A rewrite that
    lost keep words or kept a removed item is asked once more with them named; after that the original prompt
    goes out with the removed items deleted (the rewrite instead when too little is left), so no fallback ever
    sends a name. Names are guessed by a heuristic only when the editor names none.
    problem (the judge's reason on a retry) is context only: it describes the wrong picture, so its words never
    go to the image model as prompt text. names are known names to remove (people the scene brief lists)."""
    keep = keep or []
    seed = list(names or [])
    user = "\n".join([f"Prompt: {text}"] + ([f"Must keep: {'; '.join(keep)}"] if keep else [])
                     + ([f"Narration: {narration}"] if narration else [])
                     + ([f"Problem: {problem}"] if problem else []))
    names = _name_forms(seed)
    lost: list[str] = []
    leaked: list[str] = []
    clean: Optional[str] = None  # last rewrite with no name in it
    new = ""
    for _ in range(2):
        ask = "\n".join([user] + ([f"Must keep these words the last rewrite lost: {', '.join(lost)}"] if lost else [])
                        + ([f"Remove what the last rewrite still named: {', '.join(leaked)}"] if leaked else []))
        try:
            raw = ctx.seats.llm_json("editor", "ai_prompt_safety",
                                     prompt_set.choose(SAFE_SYSTEM, fable1=SAFE_SYSTEM_FABLE1), ask,
                                     ctx.stage or "judge", temperature=0.2)
        except Exception as e:  # noqa: BLE001 - the original prompt still goes out without names
            ctx.log.warn("ai prompt rewrite failed", error=str(e)[:200])
            break
        answer, removed = _answer(raw)
        if not (isinstance(answer, str) and len(answer) > 20):
            break
        new = no_em_dash(" ".join(answer.split()))
        if removed is None:
            removed = guess_names(text, keep)
            ctx.log.warn("ai prompt rewrite named no removals, names guessed by heuristic", names=removed)
        names = _name_forms(names + removed)
        leaked = [n for n in names if _contains(new, n)]
        lost = lost_keep_words(text, new, keep, names)
        if not leaked and not lost:
            return new
        if not leaked:
            clean = new
    if not new:
        names = _name_forms(seed + guess_private_names(text, keep, _story(ctx)))
        ctx.log.warn("ai prompt rewrite gave no answer, names guessed by heuristic", names=names)
    out = no_em_dash(without_names(text, names))
    if clean and _content_count(out) < 3:
        ctx.log.warn("ai prompt kept without names was too short, rewrite used", lost=lost, rewrite=clean[:300])
        return clean
    if new:
        ctx.log.warn("ai prompt rewrite dropped content or kept a name, original prompt kept without names",
                     lost=lost, leaked=leaked, rewrite=new[:300])
    return out


# ---------------------------------------------------------------- scene brief: what the still shows

_YEARS = re.compile(r"(?<!\w)'?\d{2,4}s?(?!\w)")
_MEDIA_WORDS = {"archival", "footage", "stock", "photograph", "photo", "image", "picture", "film", "video", "clip",
                "reel"}
# "X, then Y" style connectors at a clause boundary: everything after the first one is a second moment (run 2:
# split-panel collages). A bare 'then' ('back then', 'by then', 'then 21') or 'followed by' inside one clause
# ('a dog team followed by children') is one moment and stays whole.
_THEN = re.compile(r"\s*(?:[,;]\s*(?:and\s+)?then\b(?!\s+\d)|\band\s+then\b|[,;]\s*followed\s+by\b|"
                   r"\bbefore\s+cutting\s+to\b)", re.I)
_FIRST_LATER = re.compile(r"^\s*first\s+(.+?),?\s+later\b", re.I | re.S)


def one_moment(text: str) -> str:
    """Only the first moment of a multi-moment description ("X, then Y", "X followed by Y", "first X, later Y").
    One moment is one continuous photograph; a second moment makes the image model draw panels."""
    m = _FIRST_LATER.match(text)
    head = (m.group(1) if m else _THEN.split(text, 1)[0]).strip(" ,;")
    return head if len(head.split()) >= 2 and head != text.strip(" ,;") else text.strip()


def _content_words(text: str) -> list[str]:
    from ..shots.ideas import STOP
    text = _YEARS.sub(" ", _LEADING.sub("", text.strip()))
    return [w for w in re.findall(r"[^\W\d_]{2,}", text.casefold()) if w not in STOP and w not in _MEDIA_WORDS]


def is_stub(shot: Shot, title: str = "") -> bool:
    """True when the intent names no subject: under 3 content words once the media phrase, years and stop words
    go ('Archival footage of a sea, 1920s'), or only words of the video title (the title pasted in)."""
    words = _content_words(shot.intent)
    titled = set(_content_words(title))
    return len(words) < 3 or (bool(titled) and all(w in titled for w in words))


def _shown(shot: Shot, stub: bool, title: str = "") -> list[str]:
    """must_show items for the prompt; with a stub intent, items that only repeat the stub or the title go."""
    if not stub:
        return list(shot.must_show)
    known = set(_content_words(shot.intent)) | set(_content_words(title))
    return [m for m in shot.must_show if not all(w in known for w in _content_words(m))]


def shot_window_text(shot: Shot, ctx: Any) -> str:
    """Narration words spoken during the shot; under 6 words widens the window up to 3 s each side."""
    from ..models import Narration
    try:
        nar = ctx.maybe_load("narration", Narration)
    except Exception:  # noqa: BLE001  no narration yet (or a test context)
        nar = None
    words = nar.words if nar else []
    got: list[str] = []
    for pad in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0):
        got = [w.text for w in words if w.end > shot.start - pad and w.start < shot.end + pad]
        if len(got) >= 6:
            break
    return " ".join(got)


def _title(ctx: Any) -> str:
    from ..models import Script
    try:
        script = ctx.maybe_load("script", Script)
    except Exception:  # noqa: BLE001
        return ""
    return script.title if script else ""


def letterbox_ratio(ctx: Any) -> Optional[float]:
    """The film's letterbox ratio (only the middle band shows); None when letterbox is off."""
    lb = getattr(getattr(ctx, "profile", None), "letterbox", None)
    if lb is None:
        return DEFAULT_LETTERBOX
    return float(lb.ratio) if lb.enabled and lb.ratio else None


BRIEF_SYSTEM = (
    "You plan one documentary still for a photographic image model. The narration spoken during the shot is "
    "what the picture must show; the beat narration and the video title are context (use the title for the "
    "place); the director intent and must show are secondary. Decide who or what acts (with the count), the "
    "action, the object acted on, the real place by name plus its physical look (terrain, vegetation, "
    "buildings), the period (a year or a decade, with the season when the narration gives or implies one), "
    "and ONE moment: one sentence for one continuous photograph, never a sequence. When the moment is about a "
    "named real person, describe the context instead (the place, the object, the event, figures seen from behind or at a distance, no face) and list the person in people. "
    'Return JSON {"agent": "<who or what acts, with count>", "action": "...", "object": "...", '
    '"place": "<name, terrain, vegetation, buildings>", "era": "<year or decade, and season>", '
    '"people": ["<named real persons the picture would show>"], "moment": "<one sentence>"}.')
BRIEF_TEXT_KEYS = ("agent", "action", "object", "place", "era", "moment")
# fable1: same reply keys plus an optional not_a_still. The film plan's place, period and season arrive as
# facts (the old prompt had the editor decide them again from the title), and code writes the period back.
BRIEF_SYSTEM_FABLE1 = (
    "You write the brief for one generated still in a documentary film. The still stands in where no real "
    "picture was found. Code turns your brief into the prompt of a photographic image model, which draws "
    "exactly what the words say and nothing they only imply, and a checker then compares the picture with the "
    "narration. The stills of one film must agree with each other, so a fact you are given is kept, never "
    "decided again.\n"
    "What you get:\n"
    "- Narration during this shot: the words heard while the still is on screen. The still shows what these "
    "words are about.\n"
    "- Narration around it: the neighbouring sentences, to understand the shot. What they mention belongs to "
    "other shots.\n"
    "- Film title: the subject of the film. It is the place of this shot only when this shot's narration is "
    "set there.\n"
    "- Planned picture: what the film plan wants in this shot.\n"
    "- Setting from the film plan: the place, period and season fixed for this shot. These are facts: copy the "
    "period into era and build place on the plan's place.\n"
    "- Must show: things that have to be visible.\n"
    "- Problem with the last picture (retries only): what a checker saw wrong. Change what it names and keep "
    "the rest.\n"
    "How to decide:\n"
    "1. moment: one sentence on what a camera sees at one instant: who or what, doing what, where. Only visible "
    "things: an idea, a cause, a comparison or a statistic cannot be photographed, so choose the visible thing "
    "the narration points at. One instant, not a sequence. Open with the subject itself.\n"
    "2. Counts: give a number only when it can be counted in a picture (one to about five). For more, give a "
    "scale (a few, a dozen or so, a crowd). A statistic in the narration is not a head count.\n"
    "3. place: what surrounds the subject in this shot, which may be a room, a table top or the inside of a "
    "vehicle, with a few words on what is there (ground, plants, buildings, weather, and the season when the "
    "plan or the narration gives one). Write only what is present; a thing you call absent gets drawn. Leave "
    "place empty for a close-up whose surroundings are out of view.\n"
    "4. era: the plan's period when there is one. Otherwise a year or decade only when the narration states or "
    "clearly implies it, \"present day\" when it speaks of now, and empty when you cannot tell.\n"
    "5. Nothing to read: the film's renderer adds dates, names and labels, and an image model garbles lettering. "
    "Ask for no text, caption, number or screen content.\n"
    "6. No generated document: a generated map, chart, page, letter, poster, newspaper or screen would be a "
    "fake. When one of these is the subject, brief the real scene it is about (the people, place or event) and "
    "say so in not_a_still.\n"
    "7. Named real people: the model must not draw their face. Brief the place, the object, the event, or a "
    "figure in that role seen from behind or far off, and list the name in people. people holds names of real "
    "individuals only; a role or a nationality is not a name.\n"
    "Example (a film about a canal), narration \"Twenty thousand workers died digging it\", setting from the "
    "film plan \"period 1880s\": "
    '{"agent": "a crowd of labourers", "action": "digging with picks and shovels", "object": "a deep earth '
    'cutting", "place": "a jungle cutting, red mud, heavy rain", "era": "1880s", "people": [], "moment": '
    '"A crowd of labourers with picks and shovels digs at the bottom of a deep muddy cutting in heavy rain."}\n'
    "Example (a film about a chess champion), narration \"Vera Menchik studied the board for forty minutes\", "
    'planned picture "her scoresheet": {"agent": "one woman", "action": "leaning over", "object": "a chessboard", '
    '"place": "a tournament hall, rows of tables", "era": "", "people": ["Vera Menchik"], "moment": "A woman '
    'seen from behind leans over a chessboard in a quiet tournament hall.", "not_a_still": "a scoresheet is a '
    'document"}\n'
    'Return JSON {"agent": "<who or what acts>", "action": "...", "object": "...", "place": "...", '
    '"era": "...", "people": ["<name>"], "moment": "<one sentence>", "not_a_still": "<only when rule 6 '
    'applied: which document was asked for>"}.')
_UNKNOWN = {"", "unspecified", "unknown", "none", "n/a", "not specified", "undated"}
# "..., no trees or buildings" goes; "no man's land" is a place and stays
_ABSENT = re.compile(r",?\s*\b(?:with |and )?(?:no(?![- ]man)|without)\b[^,.;:]*", re.I)
_DOCUMENT = re.compile(r"\b(?:maps?|atlas|charts?|graphs?|diagrams?|posters?|documents?|newspapers?|headlines?|"
                       r"folders?|leaflets?|certificates?|title cards?)\b", re.I)
_ERA_LABEL = re.compile(r",\s*((?:1[5-9]|20)\d0s)\.")  # the era label shots.assembler.ai_prompt writes
_REBRIEF = re.compile(r"\b(?:subject|setting|unfixable)\s*:", re.I)  # ai_checks answers about the brief's choice


def plan_setting(shot: Shot) -> dict[str, str]:
    """What the film plan already fixed for this shot: place, period and season from the clause planner's
    setting flag, with its picture text (plan/emit.py), else the era label of the classic planner's prompt."""
    tag = next((f for f in shot.flags if f.startswith("setting:")), "")
    if tag:
        place, period, season = (tag[len("setting:"):].split("|") + ["", "", ""])[:3]
        return {"place": place, "period": period, "season": "" if season == "any" else season,
                "picture": shot.ai_prompt or ""}
    m = _ERA_LABEL.search(shot.ai_prompt or "")
    return {"period": m.group(1)} if m else {}


def _scalar(v: Any) -> Optional[str]:
    """A brief field as text: strings as they are, numbers (an era of 1925) as digits, nothing as ''; None for
    lists and objects, which are not a field value."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:g}"
    return None


def _valid_brief(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    vals = {k: _scalar(raw.get(k)) for k in BRIEF_TEXT_KEYS}
    if any(v is None for v in vals.values()) or not vals["moment"].strip():
        return None
    people = raw.get("people") or []
    people = people if isinstance(people, list) else [people]
    names = [p.get("name") if isinstance(p, dict) else p for p in people]
    out: dict[str, Any] = {k: no_em_dash(" ".join(v.split())) for k, v in vals.items()}
    out["people"] = [n.strip() for n in names if isinstance(n, str) and n.strip()]
    doc = raw.get("not_a_still")  # optional (the fable1 prompt): the subject asked for was a document
    if isinstance(doc, str) and doc.strip():
        out["not_a_still"] = no_em_dash(" ".join(doc.split()))
    return out


def scene_brief(shot: Shot, ctx: Any, problem: str = "") -> dict[str, Any]:
    """agent, action, object, place, era, people, moment and stub for the shot, from one editor call grounded
    in the narration spoken during the shot. A stub intent never reaches the prompt: its moment comes from the
    narration. An unusable answer falls back to must_show, the de-stubbed intent or the narration.
    The film plan's place, period and season always go in as fact and its season is written back by code; the
    fable1 prompt set writes the period back too, and problem (a retry whose last picture had the wrong subject or setting) goes in as well."""
    from ..judge.judge import narration_by_beat
    window = shot_window_text(shot, ctx)
    beat = narration_by_beat(ctx).get(shot.beat_id, "")
    title = _title(ctx)
    stub = is_stub(shot, title)
    shown = _shown(shot, stub, title)
    fable = prompt_set.active() == "fable1"
    plan = plan_setting(shot)
    facts = "; ".join(f"{k} {plan[k]}" for k in ("place", "period", "season") if plan.get(k))
    if fable:
        planned = "" if stub else (plan.get("picture") or shot.intent)
        user = "\n".join(
            [f"Narration during this shot: {window or beat or '(none)'}"]
            + ([f"Narration around it: {beat}"] if beat else [])
            + ([f"Film title: {title}"] if title else [])
            + ([f"Planned picture: {planned}"] if planned else [])
            + ([f"Setting from the film plan: {facts}"] if facts else [])
            + ([f"Must show: {'; '.join(shown)}"] if shown else [])
            + ([f"Problem with the last picture: {problem}"] if problem else []))
    else:
        user = "\n".join(
            [f"Narration during this shot (primary): {window or beat or '(none)'}"]
            + ([f"Beat narration (context): {beat}"] if beat else [])
            + ([f"Video title (context for the place): {title}"] if title else [])
            + ([] if stub else [f"Director intent (secondary): {shot.intent}"]
               + ([f"Must show (secondary): {'; '.join(shown)}"] if shown else []))
            + ([f"Planned picture: {plan['picture']}"] if plan.get("picture") else [])
            + ([f"Planned setting (binding: the place, period and season the picture is in): {facts}"]
               if facts else []))
    try:
        raw = ctx.seats.llm_json("editor", "ai_scene_brief",
                                 prompt_set.choose(BRIEF_SYSTEM, fable1=BRIEF_SYSTEM_FABLE1), user,
                                 ctx.stage or "judge", temperature=0.2)
    except Exception as e:  # noqa: BLE001  the fallback brief still gives a picture
        ctx.log.warn("ai scene brief failed", shot=shot.id, error=str(e)[:200])
        raw = None
    brief = _valid_brief(raw)
    if brief is None:
        ctx.log.warn("ai scene brief unusable, built from must_show and the narration", shot=shot.id)
        intent = _LEADING.sub("", shot.intent.strip().rstrip("."))
        brief = {"agent": shown[0] if shown else "", "action": "", "object": ", ".join(shown[1:]),
                 "place": "", "era": "", "people": [],
                 "moment": no_em_dash(window or beat or intent if stub else intent)}
        said = " ".join([intent, *shown])
        texts = [] if stub else [said, window, beat]
        near = next(filter(None, (places_named(t, _story(ctx)) for t in texts[:2] + ([title] if texts else []))), []) \
            or [main_place(_story(ctx))]
        years = next(filter(None, (list(dict.fromkeys(re.findall(r"\b(?:1[5-9]|20)\d\ds?\b", t))) for t in texts)), [])
        brief["place"] = plan.get("place") or ", ".join(near[:2])
        brief["era"] = plan.get("period") or (years[0] if len(years) == 1 else "")  # two years: no guess
    brief["moment"] = one_moment(brief["moment"])
    brief["stub"] = stub
    if fable:
        # the plan's period and season are facts, not the editor's choice; an absent thing named in the place
        # gets drawn, and "unspecified" is no period
        brief["place"] = _ABSENT.sub("", brief["place"]).strip(" ,;")
        brief["era"] = plan.get("period") or ("" if brief["era"].strip().lower() in _UNKNOWN else brief["era"])
    if plan.get("season"):  # locked into the prompt after the name removal, under every prompt set
        brief["season"] = plan["season"]
    return brief


def _brief_prompt(brief: dict[str, Any], shown: list[str]) -> str:
    """Moment and must_show items; place and period are added after the name removal (_lock)."""
    moment = brief["moment"].strip().rstrip(".")
    parts = [(moment[:1].upper() + moment[1:] + ".") if moment else "Documentary scene."]
    if shown:
        parts.append(f"Clearly showing: {', '.join(one_moment(m) for m in shown)}.")
    return " ".join(parts)


def _lock(brief: dict[str, Any]) -> str:
    """'Place: ... Period: ...' from the brief. It is added after safe_prompt, because a heuristic name guess
    (when the editor gives no answer) deletes capitalised words and would take the place names with it."""
    labels = (("Place", "place"), ("Season", "season"), ("Period", "era"))
    skip = _UNKNOWN if prompt_set.active() == "fable1" else set()  # "unspecified" is not a period
    return " ".join(f"{label}: {brief[k].strip().rstrip('.')}." for label, k in labels
                    if brief.get(k, "").strip() and brief[k].strip().lower() not in skip)


def _kept_brief(shot: Shot, problem: str) -> Optional[dict[str, Any]]:
    """fable1: the brief of the shot's last still serves its retry, so a take rejected for a cut head keeps
    its subject, place and period (asked again, the editor gave a new place or decade). A problem with the
    subject or the setting is the brief's own fault and asks a new one, and so does a judge's free reason."""
    if "ai_check:" not in problem or _REBRIEF.search(problem):
        return None
    return next((dict(c.brief) for c in reversed(shot.candidates)
                 if c.source == SourceKind.ai_image and c.brief.get("moment")), None)


def _prompt_fable1(shot: Shot, ctx: Any, prompt: Optional[str], problem: str) -> tuple[str, dict[str, Any]]:
    """(image prompt, brief) of the fable1 prompt set: only the scene goes through the safety rewrite; the
    house style with the period look, the people sentence and the place, season and period lines are fixed
    text added after it."""
    from ..judge.judge import narration_by_beat
    brief = _kept_brief(shot, problem) or scene_brief(shot, ctx, problem)
    wanted = _shown(shot, brief["stub"], _title(ctx))
    # a generated map, poster or page is a fake (ruling B): it is never asked of the image model
    shown = [m for m in wanted if not _DOCUMENT.search(m)]
    if len(shown) < len(wanted) or brief.get("not_a_still"):
        ctx.log.info("ai still asked for a document, the real scene is drawn instead", shot=shot.id,
                     dropped=[m for m in wanted if m not in shown], why=brief.get("not_a_still", ""))
    scene = prompt
    if not scene:
        scene = _brief_prompt(brief, [])
        extra = [one_moment(m) for m in shown if not _contains(scene, m)]
        if extra:  # a plain sentence: the "Clearly showing:" label came back as words of the picture prompt
            scene += f" The picture also shows {', '.join(extra)}."
    scene = re.sub(r"(\.\s*){2,}", ". ", _NEGATION.sub(".", scene)).strip(" .") + "."
    narration = " ".join(dict.fromkeys(x for x in (shot_window_text(shot, ctx),
                                                    narration_by_beat(ctx).get(shot.beat_id, "")) if x))
    scene = safe_prompt(" ".join(scene.split()), ctx, keep=shown, narration=narration, problem=problem,
                        names=brief["people"])
    parts = [scene.rstrip(), house_style_fable1(letterbox_ratio(ctx), brief.get("era", ""))]
    if brief["people"]:
        parts.append(_PEOPLE_FABLE1)
        if "real_person_photo_wanted" not in shot.flags:
            shot.flags.append("real_person_photo_wanted")
    return no_em_dash(" ".join(p for p in parts + [_lock(brief)] if p)), brief


def generate_ai_candidate(shot: Shot, ctx: Any, prompt: Optional[str] = None, problem: str = "",
                          reuse: bool = True) -> Candidate:
    """Generate one still for the shot and return it as an ai_image candidate (not appended). The prompt comes
    from the scene brief (one moment, must_show, place, period, house style); an explicit prompt (operator
    regenerate) wins over the brief and still keeps one moment and the house style. The rewrite is grounded in
    the shot's and the beat's narration; every still after a shot's first is a retry in the cost report.
    A retry's problem (the judge's reason) adds a positive "Must clearly show" line and goes to the rewrite as
    context only. The negative prompt comes from the base prompt alone, so a reason such as 'no sled' never
    turns the sled into a negative. People the brief names never reach the image model; the shot is flagged
    so a real photo of them can be preferred.
    A still an earlier run made from the same prompt is taken instead of a new one, unless reuse is False."""
    from ..judge.judge import narration_by_beat
    if prompt_set.active() == "fable1":
        text, brief = _prompt_fable1(shot, ctx, prompt, problem)
    else:
        brief = scene_brief(shot, ctx)
        shown = _shown(shot, brief["stub"], _title(ctx))
        # An operator's explicit prompt is kept whole (it carries their prompt delta); without one, the brief
        # writes the prompt. shot.ai_prompt is not used: the shot planner writes it from the intent, which is
        # where stub prompts came from.
        base = prompt if prompt else _brief_prompt(brief, shown)
        text = build_prompt(shot, f"{base.strip().rstrip('.')}. {house_style(letterbox_ratio(ctx))}")
        if problem:
            text = build_prompt(shot, f"{text} Must clearly show: {', '.join(shown) or brief['moment']}.")
        if brief["people"]:
            # the named person's context, never their likeness: run 2 drew a named spectator's face in close-up
            text = f"{text} Every person is small in the frame or seen from behind; no face fills the frame."
            if "real_person_photo_wanted" not in shot.flags:
                shot.flags.append("real_person_photo_wanted")
        narration = " ".join(dict.fromkeys(x for x in (shot_window_text(shot, ctx),
                                                        narration_by_beat(ctx).get(shot.beat_id, "")) if x))
        text = safe_prompt(text, ctx, keep=list(shot.must_show) + setting_words(shot.ai_prompt or ""),
                           narration=narration, problem=problem, names=brief["people"])
        lock = _lock(brief)
        if lock and lock not in text:
            text = f"{text.rstrip()} {lock}"
    negative = negative_prompt(shot, prompt)
    asked = stable_hash(text, negative)
    earlier = _earlier_still(shot, ctx.work, asked) if reuse else None
    if earlier:
        (n, path), is_mock = earlier, False
        ctx.log.info("ai image kept from an earlier run", shot=shot.id, path=str(path))
    else:
        n = next_ai_index(shot, ctx.work)
        out = ctx.work / "ai" / f"{shot.id}_{n}.png"
        path, is_mock = _call_image(ctx, text, negative, out, "image" if n == 1 else "image retry")
        if not is_mock:
            write_json(out.with_suffix(".json"), {"asked": asked})  # after the image: a half made one has no note
        ctx.log.info("ai image generated", shot=shot.id, mock=is_mock, path=str(path), prompt=text[:300])
    width, height = _size(path)
    return Candidate(id=f"{shot.id}_ai_image_{n}", source=SourceKind.ai_image, local_path=str(path), media="image",
                     width=width, height=height, licence="AI generated", attribution="AI generated image",
                     title="AI generated still", keyframes=[str(path)], flags=["mock"] if is_mock else [],
                     brief=brief, prompt=text)


def _call_image(ctx: Any, text: str, negative: str, out: Path, note: str = "image") -> tuple[Path, bool]:
    """Image seat call; the negative prompt (fal and Runware use it) and the cost note go when the seat takes them."""
    try:
        params = inspect.signature(ctx.seats.image).parameters
    except (TypeError, ValueError):
        params = {}
    extra = {k: v for k, v in (("negative_prompt", negative), ("note", note)) if k in params}
    return ctx.seats.image(text, out, ctx.stage or "judge", **extra)


def _size(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as im:
            return im.size
    except (OSError, ValueError):
        return 0, 0
