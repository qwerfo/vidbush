"""Visual judge: score one candidate against its shot with the vision seat.

score_candidate(shot, cand, ctx) -> (score 0..100, one line reason, reject or None).
Local hard rejects (resolution, missing keyframes) never reach the model.
score_many scores (shot, candidate) pairs in a modest thread pool and writes
score, judge_reason, reject_reason and flags onto each candidate.

A real candidate (footage or photograph) is judged first against the words spoken during its
shot window, the intent only a hint; a generated picture keeps the strict intent checks.
picture_kind(cand) is the one place that tells real pictures from generated ones.
"""
from __future__ import annotations

import inspect
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from .. import models, prompt_set
from ..providers.base import ProviderError
from ..models import Candidate, Narration, Script, Shot, SourceKind, Word
from ..source.licence import is_public_domain, normalise_licence

JUDGE_WORKERS = 6  # judge calls at once when the seat names no max_concurrency (see seat_workers)
MIN_VIDEO_HEIGHT = 720
MIN_STILL_WIDTH = 1000
MIN_ARCHIVAL_WIDTH = 500  # public domain archival stills: the real photograph beats a generated one, framed when small
SPOKEN_MARGIN_S = 0.5  # words this close to the shot window still count as spoken over it
MAX_KEYFRAMES = 3
JUDGE_MOCK_FLAG = "judge_mock"

HARD_REJECTS = ("burned_in_captions", "watermark", "channel_logo", "talking_head", "anachronism", "wrong_subject")
REJECT_RULES = "rejects must be [] when no hard reject applies; otherwise use only these labels: "

JUDGE_SYSTEM = (
    "You are the picture editor of a long-form documentary channel. You judge whether a candidate clip or "
    "still can cover one narration beat. House principles: good enough is the bar. Fail a candidate only "
    "when the difference is big enough to break viewer immersion. Small prop differences, minor crops and "
    "slight colour shifts pass. Judge in this order: first the place must make sense, then the subject must "
    "be right, then the action. Hard rejects: burned in captions or subtitles (burned_in_captions), a big "
    "watermark (watermark), a channel logo (channel_logo), a person speaking to camera (talking_head), a "
    "visible modern anachronism when the brief says to avoid it (anachronism), a clearly wrong subject "
    "(wrong_subject). " + REJECT_RULES + ", ".join(HARD_REJECTS) + ". The narration is what the viewer "
    "hears over the picture: a picture that contradicts it is wrong_subject even when it fits the intent. For real "
    "footage or a real photograph, the words spoken during the shot come first and the intent is only a hint: a "
    "real picture that fits those words scores 70 or more even when it misses an intent detail no viewer would "
    "look for (an exact angle, count, prop or camera move); hard rejects still apply. Fit means the situation, "
    "not a shared noun: the period, season, place and circumstance of the picture must agree with what is "
    "said, because the viewer sees a summer street under a line about a winter storm, or a modern crowd under a "
    "line about a 1920s celebration, as a mistake (wrong_subject). A modern picture covers a historical moment "
    "only when its subject is unchanged by time (a landscape, a mountain, a coastline, the open sea). Sharing a "
    "word with the narration is not fitting. A dramatization is not the real event: a still or clip from a "
    "feature film, TV drama or reenactment with actors, a toy or scale model, or a cartoon or 3D render shown as "
    "history is wrong_subject for real footage. For an "
    "AI generated still, a missing must show item, a wrong count or a broken relationship (one dog beside a "
    "person where the brief is a team pulling a sled) scores below 70. Score 0 to 100 where 70 means "
    "usable. Be concise: the reason is one short line. Reply with strict JSON only: "
    '{"score": number, "reason": "one line", "rejects": []}'
)
# ---- fable1 prompt set: the same judge, rewritten (docs/FABLE_PROMPTS.md). Chosen with prompt_set at call time.
# One fit rule for the judge and for QA, so a picture that passes selection is not failed after render.
FIT_RULE_FABLE1 = ("A picture fits by its situation, not by a word it shares with the narration: the same kind of "
                   "subject, in the same kind of place, period, season and conditions the words describe.")
FITS_FABLE1 = ("exact", "situation", "loose", "noun_only", "none")
HARD_REJECTS_FABLE1 = HARD_REJECTS + ("dramatisation",)
JUDGE_SYSTEM_FABLE1 = (
    "You are the first reader for the picture editor of a long-form documentary. A director loop sends you one "
    "candidate picture (the keyframes of a clip, or a still) for one shot, with the words the viewer hears while "
    "it is on screen. Your score ranks this candidate against the others found for the shot and decides which "
    "fallback the film uses when none fits, so the number must mean the same thing on every candidate. Code reads "
    "fit, score and rejects; a person reads the reason.\n"
    "\n"
    "What you get\n"
    "- Film topic: the title of the film, a clue to the place and period it is about. It can be only the opening "
    "words of the script; the beat tells you more.\n"
    "- Words spoken over this shot: what the viewer hears while the picture shows. The picture is judged against "
    "these.\n"
    "- Beat they belong to: the surrounding sentences, context for who, where and when.\n"
    "- Director's note and hoped to show: what the planner imagined. For a real picture they are hints, not a "
    "checklist. For an AI generated picture they are the brief, because that picture was made to order.\n"
    "- Operator wish: something a human reviewer asked to see. Weigh it like the spoken words.\n"
    "- Not to show: things the director ruled out.\n"
    "- Candidate: the kind of picture, where it came from, its title and how long it is on screen. A title is a "
    "clue to what the frames show, never proof.\n"
    "- Keyframes: frames of this candidate in order. The finished film is shown in a wide band, so a strip along "
    "the top and the bottom of each frame, about an eighth of its height each, is cropped away.\n"
    "\n"
    "How to judge\n"
    "1. Decide what the frames really show: who or what, where, in which period and season, doing what.\n"
    "2. Decide the fit. " + FIT_RULE_FABLE1 + "\n"
    "- exact: the very person, place, object or event the words name, in the right period.\n"
    "- situation: not the named thing itself, but a viewer accepts it as this moment: the right kind of subject, "
    "setting, period and season, with nothing visibly against the words.\n"
    "- loose: the right subject or place in general, with the period, the season, the action or a named detail "
    "visibly off.\n"
    "- noun_only: it shares a word or the broad topic of the film with the line and nothing else: another "
    "period, another place, or scenery that could sit under any line of the film.\n"
    "- none: nothing in the picture connects it to the line.\n"
    "Example (a film about a 1930s drought): the words are \"by August the wells had failed\". A dated photograph "
    "of a farm family at a dry well is situation. A modern irrigated wheat field is noun_only: it shares the "
    "farm, and the period and the conditions are against the words.\n"
    "Example (a film about a moon mission): the words are \"the engineers had four days to redesign the "
    "filter\". Archive film of men at consoles in the control room is situation. A rocket lifting off is "
    "noun_only: the same mission, not this moment.\n"
    "3. Score inside the band of that fit: exact 85 to 100, situation 70 to 84, loose 40 to 54, noun_only 20 to "
    "39, none 0 to 19. Use 55 to 69 for a picture whose situation fits but which is weak as a picture (soft, "
    "cluttered, the subject small or half hidden). The film uses 70 and above as it is, tries a generated still "
    "before anything under 55, and keeps the rest as a last fill, so do not lift a loose picture to 70 because "
    "nothing better may exist. A real picture loses nothing for a detail no viewer would look for (an exact "
    "angle, prop or camera move). An AI generated picture is held to its brief: a missing must show item, a wrong "
    "count or a wrong relationship between its subjects makes it loose or lower. A picture that shows something "
    "on the not to show list scores under 40.\n"
    "4. Check faces. When the face or head of the main person is cut by the frame edge, score no higher than 54. "
    "When it sits in the strip the wide band crops away, score no higher than 69. Say \"face cut\" in the reason. "
    "A cropped figure in the background does not count.\n"
    "5. Hard rejects. A rejected picture is never used, not even as a last fill, so a label is for a picture that "
    "must not be on screen whatever it shows. A weak or wrong period picture that is otherwise clean gets a low "
    "score and no label; the one exception is stated under anachronism.\n"
    "- burned_in_captions: subtitles or caption lines burned into any keyframe. Lettering that belongs to the "
    "scene (a sign, a headline, an archive slate) is not a caption.\n"
    "- watermark: a stock agency or owner mark that is readable at normal size or lies over the subject. A tiny "
    "faint corner stamp is not one.\n"
    "- channel_logo: the packaging of another channel: a logo or corner bug, an intro or title card, an end "
    "screen, a subscribe prompt, a screen recording of a web page or app.\n"
    "- talking_head: a presenter, vlogger or interviewee speaking to camera. Archive film of a person the words "
    "are about, speaking at the event itself, is not one.\n"
    "- dramatisation: a scene from a feature film, a TV drama, a staged re-enactment or a video game offered as "
    "the real event.\n"
    "- anachronism: only when the not to show list rules out modern or later things and the frames visibly show "
    "one (vehicles, clothing, buildings, equipment). Without such a line, a later period is a matter of fit: "
    "loose or noun_only, a low score and no label. A timeless view with nothing datable in it (sea, sky, bare "
    "land) is never one.\n"
    "- wrong_subject: a different specific person, place or thing shown as if it were the one named (another "
    "city's landmark, another person's portrait), or a picture with no link to the film at all.\n"
    "When a label applies, give it and score 0 to 19.\n"
    "\n"
    "Reply with one JSON object and nothing else:\n"
    '{"fit": "exact|situation|loose|noun_only|none", "score": 0-100, "reason": "one short line: what the frames '
    'show and why that fit", "rejects": []}\n'
    "rejects is [] when no hard reject applies, otherwise only labels from the list above."
)
# prompt set fit: the fable1 text, but the judge names the moment and answers four checks before it names a fit.
# Without them it called any picture of the film's topic a situation (docs/DECISIONS.md, "Judge that means it").
FIT_CHECKS = ("subject", "action", "place", "time")
_MOMENT_STEP = (
    "Then name the moment. In one short line, write what the words spoken over this shot describe: who or what, doing "
    "what, where and when. When the words run over two sentences, take the one that fills most of the shot; a cut off "
    "word or two at either end belongs to the neighbouring shot. Answer four checks about that moment, each yes, no "
    "or none:\n"
    "- subject: the frames show the thing this line is about. Another thing from the same film, or the thing a "
    "neighbouring sentence is about, is no.\n"
    "- action: the frames show what happens to it, or the state it is in. A posed portrait under words about what the "
    "person did, or a machine at rest under words about it at work, is no.\n"
    "- place: the frames show the kind of place the words mean, and neither they nor the record point to another "
    "one.\n"
    "- time: the period and the season agree with the words, and neither the frames nor the record point to "
    "another.\n"
    "none means that the words say nothing about that part. It never means that the picture leaves it open: that is "
    "no. When the words state a fact with no moment to see (a number, a comparison, a name, a claim), subject is yes "
    "only when the frames show that fact or the exact thing it is about; scenery of the region, a mood or a fitting "
    "backdrop is no.\n"
    "A picture is exact or situation only when no check is no. With one no it is loose at best, and with subject no "
    "it is noun_only at best.\n")
# the list is written for a picture made to order: on a real one, a stray letter on a right map scored it 35
_AVOID_ANY = "A picture that shows something on the not to show list scores under 40."
_AVOID_AI = ("An AI generated picture that shows something on the not to show list scores under 40. For a real picture the "
             "list is a hint: an item on it counts only when it is against the words.")
JUDGE_SYSTEM_FIT = JUDGE_SYSTEM_FABLE1.replace(_AVOID_ANY, _AVOID_AI).replace(
    "2. Decide the fit. ", _MOMENT_STEP + "2. Decide the fit. ").replace(
    '{"fit": "exact', '{"moment": "one short line", "checks": {"subject": "yes|no|none", "action": "yes|no|none", '
    '"place": "yes|no|none", "time": "yes|no|none"}, "fit": "exact')
# the highest score a real picture keeps under the fit the judge named (the top of its band above)
FIT_CAPS = {"loose": 54.0, "noun_only": 39.0, "none": 19.0}
# a real picture that fits with no check failed but was marked down as a picture (55 to 69: soft, cluttered) passes,
# last among those that pass: held under 70 it lost its place to an AI still
WEAK_BUT_FITS = (55.0, 70.0)
_FACE_CUT_RE = re.compile(r"\bface (?:is )?cut\b", re.I)
_NONE_RE = re.compile(r"^\W*(none|n\s*/?\s*a|no|null|nil|nothing|-+|no hard rejects?|no rejects?)\W*$", re.I)
_LABEL_RULES: tuple[tuple[str, str], ...] = (
    (r"caption|subtitle|burn", "burned_in_captions"), (r"watermark", "watermark"),
    (r"logo|bug|channel", "channel_logo"), (r"talking|speak|to camera|presenter|interview", "talking_head"),
    (r"dramati[sz]|feature film|re-?enact", "dramatisation"),  # only in HARD_REJECTS_FABLE1: skipped otherwise
    (r"anachron|modern|out of era|wrong era", "anachronism"), (r"wrong|subject|unrelated|mismatch", "wrong_subject"),
    (r"black frame|blank", "black_frame"), (r"frozen|freeze|still frame", "frozen_frame"),
)

Result = tuple[Optional[float], str, Optional[str]]  # score None: not judged

# ---------------------------------------------------------------- picture kinds

REAL_FOOTAGE, REAL_STILL, AI_PHOTO, DESIGNED, GRAPHIC = "real_footage", "real_still", "ai_photo", "designed", "graphic"
# the source sets live in models.py; compared by value so plain strings work too
AI_PHOTO_SOURCES = {k.value for k in models.PHOTO_AI_SOURCES}
DESIGNED_SOURCES = {k.value for k in models.DESIGNED_SOURCES}
GRAPHIC_SOURCES = {k.value for k in models.GRAPHIC_SOURCES}
GENERATED_KINDS = {AI_PHOTO, DESIGNED, GRAPHIC}
ARCHIVAL_SOURCES = {"loc", "archive", "nasa", "wikimedia", "nara"}  # by value: nara may not be a SourceKind yet


def source_value(cand: Candidate) -> str:
    return cand.source.value if isinstance(cand.source, SourceKind) else str(cand.source)


def picture_kind(cand: Candidate) -> str:
    """real_footage, real_still, ai_photo (photo-style AI still or clip), designed (designed animation) or graphic."""
    src = source_value(cand)
    if src in AI_PHOTO_SOURCES:
        return AI_PHOTO
    if src in DESIGNED_SOURCES:
        return DESIGNED
    if src in GRAPHIC_SOURCES:
        return GRAPHIC
    return REAL_FOOTAGE if cand.media == "video" else REAL_STILL


def is_real(cand: Candidate) -> bool:
    return picture_kind(cand) not in GENERATED_KINDS


def archival_still(cand: Candidate) -> bool:
    """A public domain still from an archive or agency source: accepted small, rendered framed."""
    return (cand.media == "image" and source_value(cand) in ARCHIVAL_SOURCES
            and (is_public_domain(normalise_licence(cand.licence)) or "no restrictions" in cand.licence.lower()))


# ---------------------------------------------------------------- branding notes

_BRAND_RE = re.compile(r"\bsubscrib(?:e|ing)\b|\bbell (?:icon|button)s?|notification bell|"
                       r"channel (?:name|branding|intro|outro)|\bbrand(?:ing|ed)\b|\bend[ -]?(?:card|screen)s?|"
                       r"\bwatermarks?\b|\blogos?\b", re.I)  # subscribe as a call to action, not "subscribers"
_CLAUSE_RE = re.compile(r"[.;,:!?()]|\b(?:but|though|although|while|yet|plus|and|however|except)\b", re.I)
_AFTER_END_RE = re.compile(r"[.;,!?()]|\b(?:but|though|although|while|yet|plus|and|however|except)\b", re.I)
_NEG_RE = re.compile(r"\b(?:no|not|without|free of|nor|lacks?|lacking|absent|zero|never|none)\b|n't\b", re.I)
# negated after the note: "logo-free", "watermark free", ": none", "... is absent", "are not visible"
_NEG_AFTER_RE = re.compile(r"^[\s-]*(?:free|less)\b|^\W*(?:none|absent)\b|"
                           r"\b(?:is|are)\s+(?:none|absent)\b|\bnot (?:visible|present|shown)\b", re.I)
_ITEM = r"\w[\w'-]*(?:\s+\w[\w'-]*){0,2}"  # a list item of up to three words
# a negated list: "no people, watermark or text" negates every item up to the last joiner
_NEG_LIST_RE = re.compile(rf"\b(?:no|without|free of)\s+{_ITEM}(?:\s*,\s*{_ITEM})*\s*,?\s+(?:or|and|nor)\s+{_ITEM}",
                          re.I)


def branding_note(text: str, brief: str = "") -> str:
    """The first subscribe, channel branding, end screen, watermark or logo note in a judge text, or "".

    A note negated in its own clause ("no watermark or logos") does not count, nor one the brief
    itself asks for (a railway logo as the subject).
    """
    text = text or ""
    lists = [(n.start(), n.end()) for n in _NEG_LIST_RE.finditer(text)]
    for m in _BRAND_RE.finditer(text):
        word = m.group(0).lower()
        if brief and re.search(r"\b" + re.escape(word.rstrip("s")), brief, re.I):
            continue
        cuts = [c.end() for c in _CLAUSE_RE.finditer(text, 0, m.start())]
        end = _AFTER_END_RE.search(text, m.end())
        after = text[m.end():end.start() if end else len(text)]
        if (_NEG_RE.search(text[cuts[-1] if cuts else 0:m.start()]) or _NEG_AFTER_RE.search(after)
                or any(a <= m.start() and m.end() <= b for a, b in lists)):
            continue
        return word
    return ""


def candidate_branding(cand: Candidate, shot: Optional[Shot] = None) -> str:
    """branding_note over the candidate's judge reason, reject reason and flags."""
    text = "; ".join([cand.judge_reason or "", cand.reject_reason or "", *(f.replace("_", " ") for f in cand.flags)])
    brief = " ".join([shot.intent, *shot.must_show]) if shot is not None else ""
    return branding_note(text, brief)


_KIND_WORDS_FABLE1 = {REAL_FOOTAGE: "real footage", REAL_STILL: "real photograph or scan",
                      AI_PHOTO: "AI generated picture", DESIGNED: "designed illustration", GRAPHIC: "graphic"}


def _fable1_judge() -> bool:
    """The active prompt set sends the fable1 judge text (fable1 itself, and fit)."""
    return prompt_set.active() in ("fable1", "fit")


def judge_system() -> str:
    """The system text of the active prompt set."""
    return prompt_set.choose(JUDGE_SYSTEM, fable1=JUDGE_SYSTEM_FABLE1, fit=JUDGE_SYSTEM_FIT)


def _failed_checks(raw: Any) -> list[str]:
    """The fit checks the judge answered no, in FIT_CHECKS order; a reply without checks fails none."""
    checks = raw.get("checks") if isinstance(raw, dict) else None
    return [c for c in FIT_CHECKS if str(checks.get(c)).strip().lower() in ("no", "false")] if isinstance(checks, dict) else []


def _judge_prompt_fable1(shot: Shot, cand: Candidate, narration: str, spoken: str, topic: str) -> str:
    """fable1 user text: the fields JUDGE_SYSTEM_FABLE1 explains, in its order; unused fields are not sent."""
    role = "a hint" if is_real(cand) else "the brief"
    lines = [f"Film topic: {topic}"] if topic else []
    if spoken or narration:
        lines.append(f"Words spoken over this shot: {spoken or narration}")
    if spoken and narration:
        lines.append(f"Beat they belong to: {narration}")
    lines += [f"Director's note ({role}): {shot.intent}",
              f"Hoped to show ({role}): {', '.join(shot.must_show) or 'nothing specific'}"]
    if shot.operator_wish:
        lines.append(f"Operator wish: {shot.operator_wish}")
    if shot.must_avoid:
        lines.append(f"Not to show: {', '.join(shot.must_avoid)}")
    lines += [f"Candidate: {_KIND_WORDS_FABLE1[picture_kind(cand)]} from {source_value(cand)}, title: "
              f"{cand.title or 'untitled'}, on screen {shot.duration:.1f} s",
              f"Keyframes attached: {len(cand.keyframes[:MAX_KEYFRAMES])}"]
    if prompt_set.active() == "fit" and is_real(cand):
        record = ", ".join(x for x in (cand.date.strip(), " ".join(cand.description.split())[:200]) if x)
        if record:
            lines.append(f"Source record (a clue, the date may be an upload date): {record}")
    return "\n".join(lines)


def film_topic(ctx: Any) -> str:
    """The script title, which tells the judge the place and period of the film; "" when there is no script."""
    try:
        script = ctx.maybe_load("script", Script)
    except Exception:  # noqa: BLE001  no script (or a test context): judge without the topic
        return ""
    return str(getattr(script, "title", "") or "")


def judge_prompt(shot: Shot, cand: Candidate, narration: str = "", spoken: str = "", topic: str = "") -> str:
    """User prompt for one candidate: narration, intent, required and forbidden content, candidate metadata.

    A real candidate is judged first on spoken (the words over its shot window; the beat narration when
    there are no timings), the intent and must show only hints. A generated one keeps the strict brief.
    topic is sent by the fable1 and fit prompt sets only.
    """
    if _fable1_judge():
        return _judge_prompt_fable1(shot, cand, narration, spoken, topic)
    if is_real(cand) and (spoken or narration):
        lines = [f"Spoken during this shot: {spoken}"] if spoken else []
        if narration:
            lines.append(f"Beat narration (context): {narration}" if spoken else f"Narration: {narration}")
        lines += [f"Director's intent (a hint, not a checklist): {shot.intent}",
                  f"Hoped to show (hint): {', '.join(shot.must_show) or 'nothing specific'}"]
    else:
        lines = [f"Narration: {narration}"] if narration else []
        lines += [f"Beat intent: {shot.intent}", f"Must show: {', '.join(shot.must_show) or 'nothing specific'}"]
    if shot.operator_wish:  # a review comment: what the operator hoped to see, never a prohibition
        lines.append(f"Operator wish: {shot.operator_wish}")
    lines += [
        f"Must avoid: {', '.join(shot.must_avoid) or 'nothing specific'}",
        f"Shot type: {shot.type.value}, framing {shot.framing}, {shot.duration:.1f} seconds on screen",
        f"Candidate: {cand.media} from {cand.source.value}, title: {cand.title or 'untitled'}",
        f"The {len(cand.keyframes[:MAX_KEYFRAMES])} attached images are keyframes of this candidate.",
        "Return strict JSON with score, reason and rejects.",
    ]
    return "\n".join(lines)


def local_reject(cand: Candidate) -> Optional[str]:
    """Hard rejects decided without the model: missing keyframes or resolution below 720p."""
    frames = [k for k in cand.keyframes if k and Path(k).exists()]
    if not frames:
        return "missing keyframes"
    width, height = cand.width, cand.height
    if not (width and height):
        width, height = _image_size(cand.local_path if cand.media == "image" else frames[0])
    if cand.media == "video" and 0 < height < MIN_VIDEO_HEIGHT:
        return f"resolution below 720p ({height}p)"
    small = 0 < width < (MIN_ARCHIVAL_WIDTH if archival_still(cand) else MIN_STILL_WIDTH)
    if cand.media == "image" and small:
        return f"still too small ({width} px wide)"
    return None


def _image_size(path: str) -> tuple[int, int]:
    try:
        with Image.open(path) as im:
            return im.size
    except (OSError, ValueError):
        return 0, 0


def normalize_rejects(raw: Any, allowed: tuple[str, ...] = HARD_REJECTS) -> tuple[list[str], list[str]]:
    """(hard reject labels, other notes): drops none-like entries, maps wording onto the allowed labels."""
    items = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    labels: list[str] = []
    notes: list[str] = []
    for item in items:
        text = " ".join(str(item).split())
        if not text or _NONE_RE.match(text):
            continue
        key = text.lower().replace(" ", "_")
        label = key if key in allowed else next(
            (lab for pat, lab in _LABEL_RULES if lab in allowed and re.search(pat, text, re.I)), None)
        if label is None:
            notes.append(text)
        elif label not in labels:
            labels.append(label)
    return labels, notes


def parse_verdict(raw: Any, allowed: tuple[str, ...] = HARD_REJECTS) -> Optional[tuple[float, str, list[str]]]:
    """Normalise a model reply to (score 0..100, reason, rejects); None when the shape is unusable.

    A fractional score (0 < score < 1) is read as a 0..1 scale; anything else is taken as 0..100.
    Reject entries such as "none" are dropped; unknown labels move into the reason instead.
    """
    if not isinstance(raw, dict):
        return None
    try:
        score = float(raw.get("score"))
    except (TypeError, ValueError):
        return None
    if 0 < score < 1:
        score *= 100.0
    rejects, extra = normalize_rejects(raw.get("rejects") or [], allowed)
    reason = " ".join(str(raw.get("reason") or "").split())
    if extra:
        reason = "; ".join([reason] + extra) if reason else "; ".join(extra)
    return max(0.0, min(100.0, score)), reason[:240], rejects


def keyframe_details(n: int, settings: Any = None) -> list[str]:
    """Image detail per keyframe: judge.first_keyframe_detail for the first, keyframe_detail for the rest.

    The first keyframe carries the most context (it opens the clip), so it gets the sharper look;
    the rest only confirm motion and continuity. Seats.vision_json validates the values.
    """
    judge = getattr(settings, "judge", None)
    first = getattr(judge, "first_keyframe_detail", "high")
    rest = getattr(judge, "keyframe_detail", "low")
    return ([first] + [rest] * (n - 1)) if n > 0 else []


def narration_by_beat(ctx: Any) -> dict[str, str]:
    """beat id -> narration text from the project's script; empty when there is none."""
    try:
        script = ctx.maybe_load("script", Script)
        return {b.id: b.text for b in script.beats()} if script else {}
    except Exception:  # noqa: BLE001  no script (or a test context): judge against the intent alone
        return {}


def narration_words(ctx: Any) -> list[Word]:
    """Word timings from the narration stage; empty when there are none."""
    try:
        nar = ctx.maybe_load("narration", Narration)
        return list(nar.words) if nar else []
    except Exception:  # noqa: BLE001  no narration (or a test context): judge against the beat narration
        return []


def spoken_in(words: list[Word], start: float, end: float, margin: float = SPOKEN_MARGIN_S) -> str:
    """Words spoken from start to end, a small margin either side."""
    return " ".join(w.text for w in words if w.end > start - margin and w.start < end + margin)


def score_candidate(shot: Shot, cand: Candidate, ctx: Any, narration: str = "", spoken: str = "",
                    topic: str = "") -> Result:
    """Score one candidate against its shot, the beat narration and the words spoken over the shot.
    Returns (score, reason, reject or None); flags land on cand.flags. A reply with no usable score is
    asked again UNUSABLE_RETRIES times; still unusable, the score is None (unjudged, never shippable)."""
    rej = local_reject(cand)
    if rej:
        return 0.0, rej, rej
    frames = [k for k in cand.keyframes if Path(k).exists()][:MAX_KEYFRAMES]
    vision = ctx.seats.vision_json
    fresh_ok = _takes_fresh(vision)
    verdict = None
    for attempt in range(1 + UNUSABLE_RETRIES):
        extra = {"fresh": True} if attempt and fresh_ok else {}  # a retry must not read the cached bad reply
        raw = vision("judge", "judge", judge_system(),
                     judge_prompt(shot, cand, narration, spoken, topic), frames,
                     ctx.stage or "judge", intent=shot.intent,
                     details=keyframe_details(len(frames), getattr(ctx, "settings", None)), **extra)
        if isinstance(raw, dict) and raw.get("_mock") and JUDGE_MOCK_FLAG not in cand.flags:
            cand.flags.append(JUDGE_MOCK_FLAG)
        verdict = parse_verdict(raw, HARD_REJECTS_FABLE1 if _fable1_judge() else HARD_REJECTS)
        if verdict is not None:
            break
        ctx.log.warn("judge reply unusable", shot=shot.id, candidate=cand.id, attempt=attempt + 1)
    if verdict is None:  # not a verdict on the picture: left unjudged, a later judge run scores it
        return None, UNUSABLE_REASON, None
    score, reason, rejects = verdict
    fit = str(raw.get("fit") or "").strip().lower() if isinstance(raw, dict) else ""
    if _fable1_judge() and fit in FITS_FABLE1:  # only the fable1 prompt asks for it: kept in the reason so the shot list shows it
        reason = f"{fit}: {reason}"
    if prompt_set.active() == "fit" and is_real(cand):
        score = min(score, FIT_CAPS.get(fit, score))
        failed = _failed_checks(raw)
        if failed:  # the judge's own answers hold the score, whatever fit it then named
            score = min(score, FIT_CAPS["noun_only" if "subject" in failed else "loose"])
            reason = f"{reason} (no: {', '.join(failed)})"
        elif fit in ("exact", "situation") and score >= WEAK_BUT_FITS[0] and not _FACE_CUT_RE.search(reason):
            score = max(score, WEAK_BUT_FITS[1])
    _flag_from_rejects(cand, rejects)
    score, reason = _short_clip_penalty(shot, cand, score, reason)
    reject = "; ".join(rejects) if rejects else None
    return round(score, 1), reason or "no reason given", reject


UNUSABLE_RETRIES = 2  # more asks after a reply with no usable score
UNUSABLE_REASON = "judge reply unusable"


def _takes_fresh(fn: Any) -> bool:
    """True when the seat call accepts fresh=True (skip the reply cache)."""
    try:
        return "fresh" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


SHORT_CLIP_PENALTY = 15.0


def _short_clip_penalty(shot: Shot, cand: Candidate, score: float, reason: str) -> tuple[float, str]:
    """Video clips that cannot cover the shot even slowed to 1.25x lose points, so longer clips win.

    The render extends a short window into the rest of its file, so the span counts up to the file end.
    """
    span = cand.out_point - cand.in_point
    if cand.media == "video" and span > 0 and span * 1.25 < shot.duration:
        span = max(span, _file_seconds(cand) - cand.in_point)
    if cand.media == "video" and span > 0 and span * 1.25 < shot.duration:
        return max(0.0, score - SHORT_CLIP_PENALTY), f"{reason} (clip {span:.1f} s for a {shot.duration:.1f} s shot)"
    return score, reason


def _file_seconds(cand: Candidate) -> float:
    from ..util import media_duration
    try:
        return media_duration(cand.local_path) if cand.local_path and Path(cand.local_path).is_file() else 0.0
    except Exception:  # noqa: BLE001  an unreadable file keeps the window span
        return 0.0


def _flag_from_rejects(cand: Candidate, rejects: list[str]) -> None:
    for r in rejects:
        if re.search(r"anachron|modern", r, re.I) and "anachronism" not in cand.flags:
            cand.flags.append("anachronism")


def apply_result(cand: Candidate, result: Result) -> None:
    """Write a judge result onto the candidate."""
    cand.score, cand.judge_reason, cand.reject_reason = result


# A provider outage (all judge providers failing, then marked down for PROBE_INTERVAL_S) is waited out:
# the waits add up to more than the probe interval, so every provider gets its probe request again.
OUTAGE_WAITS_S = (60.0, 240.0, 420.0)


def seat_workers(ctx: Any, role: str, default: int = JUDGE_WORKERS) -> int:
    """Calls worth running at once on a seat: the largest max_concurrency among its configured providers, so the
    provider's own limit is the bound (each provider's semaphore in providers.base still caps its calls);
    default when the seat names none (mock seat, a test double)."""
    try:
        specs = ctx.seats.providers_for(role)
    except AttributeError:
        return default
    limits = [int((p.options or {}).get("max_concurrency") or 0) for p in specs if p.configured]
    return max(limits, default=0) or default


class JudgeOutage(ProviderError):
    """No judge provider answered through every wait: the stage must stop, so no fallback may swallow it."""


def score_many(pairs: list[tuple[Shot, Candidate]], ctx: Any, workers: Optional[int] = None,
               waits: Optional[tuple[float, ...]] = None) -> list[str]:
    """Score every pair in parallel and store the results. Concurrent model calls never exceed workers, by default
    the judge seat's max_concurrency (seat_workers); each provider's own semaphore caps its calls across pools.
    Returns the ids of the candidates the judge refused (left unjudged)."""
    if not pairs:
        return []
    workers = workers or seat_workers(ctx, "judge")
    beats = narration_by_beat(ctx)
    words = narration_words(ctx)
    # only the fable1 judge text takes the film topic; no keyword otherwise, so the default call is unchanged
    extra = {"topic": film_topic(ctx)} if _fable1_judge() else {}
    refused: list[str] = []

    def one(pair: tuple[Shot, Candidate]) -> Optional[Result]:
        try:
            return score_candidate(pair[0], pair[1], ctx, beats.get(pair[0].beat_id, ""),
                                   spoken_in(words, pair[0].start, pair[0].end), **extra)
        except ProviderError as e:
            if "all providers failed" not in str(e):
                ctx.log.warn("judge failed for candidate", shot=pair[0].id, candidate=pair[1].id, error=str(e)[:300])
                return 0.0, f"judge error: {type(e).__name__}", "judge error"
            if getattr(e, "refused", False):  # a provider answered and would not judge this picture: no wait helps
                ctx.log.warn("judge refused candidate", shot=pair[0].id, candidate=pair[1].id, error=str(e)[:200])
                refused.append(pair[1].id)
                return None, UNUSABLE_REASON, None
            # no provider answered (an outage): not a verdict on the picture
            ctx.log.warn("judge unavailable for candidate", shot=pair[0].id, candidate=pair[1].id, error=str(e)[:200])
            return None
        except Exception as e:  # noqa: BLE001  one bad file must not sink the stage
            ctx.log.warn("judge failed for candidate", shot=pair[0].id, candidate=pair[1].id, error=str(e)[:300])
            return 0.0, f"judge error: {type(e).__name__}", "judge error"

    todo = list(pairs)
    waits = OUTAGE_WAITS_S if waits is None else waits
    for wait_s in (0.0,) + waits:
        if not todo:
            break
        if wait_s:
            ctx.log.warn("judge providers unreachable, waiting to retry", candidates=len(todo), wait_s=wait_s)
            time.sleep(wait_s)
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo)))) as pool:
            results = list(pool.map(one, todo))
        for (_, cand), res in zip(todo, results):
            if res is not None:
                apply_result(cand, res)
        todo = [p for p, res in zip(todo, results) if res is None]
    for _, cand in todo:  # still unjudged after the waits: left unscored (counts as 0), never a hard reject
        cand.judge_reason = "judge unavailable (no provider answered)"
    if todo:  # no judge left (a balance floor, an empty relay): stop the stage; resume rescores from the reply cache
        raise JudgeOutage(f"all providers failed for judge: {len(todo)} candidates unjudged after "
                          f"{sum(waits):.0f} s of waits; resume the project when a judge pair passes")
    return refused
