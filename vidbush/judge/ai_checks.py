"""Fixed-question check of an AI still, after the judge's overall score.

One overall score passed stills with the wrong subject, a split-panel collage, the wrong place or a fabricated
face of a named person. check_still asks one vision call a fixed set of yes/no questions about the band the
viewer sees (the still center-cropped to the letterbox ratio); any question answered not ok fails the still,
and its reasons become the next take's problem (context for the prompt rewrite, never prompt text).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from PIL import Image

from .. import prompt_set
from ..models import Candidate, Shot, SourceKind
from .judge import JUDGE_MOCK_FLAG, narration_by_beat

FAIL_FLAG = "ai_check_failed"
# Every question is phrased so yes (ok true) is good.
QUESTIONS = {
    "subject": "Is the acting subject the one the narration names, doing that action?",
    "count": "Is the number of the main subjects right, as the narration and must show state? "
             "(yes when no count is stated)",
    "setting": "Does the setting (terrain, vegetation, buildings, light, clothing, vehicles) fit the place, "
               "season and period of the narration and brief, with nothing that contradicts them?",
    "one_image": "Is it one continuous photograph, with no split panels, collage, grid, diptych or inset frames?",
    "no_text": "Is it free of readable text, letters, numbers, logos and watermarks?",
    "no_named_face": "Is it free of a recognisable face presented as a named real person (the brief's people, "
                     "or anyone the narration names)?",
    "framing": "Is every head and the main subject fully inside this frame, with no obvious artifact (extra "
               "limbs, floating objects)?",
}
SYSTEM = ("You check one AI generated documentary still against its narration and scene brief. Answer every "
          "question with ok true (yes, the still passes) or ok false (no), and a one-line reason saying what "
          "you see. Return strict JSON "
          '{"answers": {' + ", ".join(f'"{q}": {{"ok": true, "reason": "..."}}' for q in QUESTIONS) + "}}.")

# ---- fable1 prompt set (docs/FABLE_PROMPTS.md): the same seven keys, chosen with prompt_set at call time.
QUESTIONS_FABLE1 = {
    "subject": "Does the still show the action or scene the narration describes, with the right kind of actor "
               "(people, animals, machines)? A real person the narration names counts as shown when a figure in "
               "that role is seen from behind, in silhouette, far off or with the face hidden: that is how such "
               "a person has to be shown.",
    "count": "Is the number of the main subjects right? Yes when no number is stated. A stated number up to "
             "about six must be exact. For a larger number, yes when the still reads as that scale (a few, "
             "dozens, a crowd): nobody counts a crowd.",
    "setting": "Does the setting (terrain, vegetation, buildings, light, weather, clothing, vehicles) fit the "
               "place, period and season of the brief and the narration, with nothing that contradicts them?",
    "one_image": "Is it one continuous photograph, with no split panels, collage, grid, diptych or inset frames?",
    "no_text": "Is it free of text a viewer would try to read: a caption, headline, sign, page, poster or "
               "document (generated lettering is usually garbled), a watermark, or a logo that takes up part of "
               "the frame? Small marks that belong to the scene (a number on a shirt, a gauge dial, a far off "
               "shop sign, a badge) are fine unless they are garbled enough to notice.",
    "no_named_face": "Does the still avoid giving a face to a real person the brief or the narration names? No "
                     "when one clear face, seen from the front or three quarters, stands in for that person. "
                     "Yes when that person is absent, seen from behind, in silhouette or too small to make out, "
                     "and yes for people nobody names.",
    "framing": "Is the main subject inside this frame, is no prominent face (one the viewer looks at) cut by "
               "the frame edge, and is the main subject free of obvious artifacts (extra or missing limbs, "
               "melted hands or faces, floating objects)? Background figures, crowd heads at the edges, a hat "
               "tip or an animal's ears touching the edge are fine.",
}
SYSTEM_FABLE1 = (
    "You check one AI generated still before a documentary uses it. The still stands in where no real picture "
    "was found, and the viewer sees exactly the wide band you are shown. Each question you answer no sends the "
    "still back: the image model draws a new take from your reason, which costs money and time. So answer no "
    "only for something a viewer would notice or that breaks a house rule, and make the reason say what to "
    "change. The house rules for a generated still: never the face of a real person the film names, never a "
    "generated document, poster or page of text.\n"
    "You get the narration during the shot, the beat it belongs to, the scene brief the still was drawn from "
    "(agent, action, object, place, era, and the named real people who must not appear as a face), any must show "
    "items, and the questions. Answer every question: ok true means yes, the still passes. Give a reason only "
    "when ok is false, one line saying what you see and what should change.\n"
    "When the brief itself asks for something a generated still must not show (a document, poster, newspaper, "
    "title card or other readable lettering, or a recognisable portrait of a named real person), no new take "
    "can pass: set unfixable to one line saying what the shot needs instead (a real photograph, a panel, a "
    "map). Otherwise leave it \"\".\n"
    "Return one JSON object with every one of these keys in answers: " + ", ".join(QUESTIONS_FABLE1) + ".\n"
    '{"answers": {"<key>": {"ok": true}, "<a key that fails>": {"ok": false, "reason": "..."}}, '
    '"unfixable": ""}'
)


def check_prompt(shot: Shot, cand: Candidate, window: str, beat: str) -> str:
    b = cand.brief or {}
    lines = [f"Narration during this shot: {window or '(none)'}", f"Beat narration: {beat or '(none)'}"]
    lines += [f"Brief {k}: {b[k]}" for k in ("agent", "action", "object", "place", "era") if b.get(k)]
    if b.get("people"):
        lines.append(f"Brief people (named real persons, must not appear as a face): {', '.join(b['people'])}")
    if shot.must_show:
        lines.append(f"Must show: {'; '.join(shot.must_show)}")
    questions = prompt_set.choose(QUESTIONS, fable1=QUESTIONS_FABLE1)
    lines += ["Questions:"] + [f"{q}: {text}" for q, text in questions.items()]
    return "\n".join(lines)


def band_image(path: str, ratio: Optional[float]) -> str:
    """The still center-cropped to the letterbox band (what the viewer sees) as <stem>_band.jpg next to it;
    the still itself when there is no letterbox."""
    if not ratio:
        return path
    out = Path(path).with_name(f"{Path(path).stem}_band.jpg")
    with Image.open(path) as im:
        w, h = im.size
        bh = min(h, round(w / ratio))
        top = (h - bh) // 2
        im.convert("RGB").crop((0, top, w, top + bh)).save(out, quality=90)
    return str(out)


def _ok(v: Any) -> Optional[bool]:
    """ok as a bool from true/false or a yes/no word ('Yes.', 'no, the sled is missing'); None when unreadable."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        words = v.strip().lower().replace(",", " ").replace(".", " ").replace("!", " ").split()
        if words and words[0] in ("yes", "true", "no", "false"):
            return words[0] in ("yes", "true")
    return None


def check_still(shot: Shot, cand: Candidate, ctx: Any) -> dict[str, Any]:
    """Ask the fixed questions about an AI still; a not ok answer sets reject_reason and the ai_check_failed
    flag. Skipped ({}) for other sources and mock replies. Unanswered questions never fail nor pass the still:
    they are recorded under "unanswered". A seat error keeps the judge's verdict."""
    if cand.source != SourceKind.ai_image or JUDGE_MOCK_FLAG in cand.flags or not cand.local_path:
        return {}
    from ..visuals.ai_images import letterbox_ratio, shot_window_text
    try:
        image = band_image(cand.local_path, letterbox_ratio(ctx))
        window, beat = shot_window_text(shot, ctx), narration_by_beat(ctx).get(shot.beat_id, "")
        raw = ctx.seats.vision_json("judge", "ai_check", prompt_set.choose(SYSTEM, fable1=SYSTEM_FABLE1),
                                    check_prompt(shot, cand, window, beat), [image],
                                    ctx.stage or "judge", intent=shot.intent, details=["high"])
    except Exception as e:  # noqa: BLE001  the still keeps the judge's verdict
        ctx.log.warn("ai still check failed", shot=shot.id, candidate=cand.id, error=str(e)[:200])
        return {}
    if not isinstance(raw, dict) or raw.get("_mock"):
        return {}
    # some models answer flat ({"subject": "no", ...}) instead of {"answers": {"subject": {"ok": ..}}}: both count
    given = raw.get("answers") if isinstance(raw.get("answers"), dict) else raw
    answers: dict[str, dict[str, Any]] = {}
    unanswered: list[str] = []
    for q in QUESTIONS:
        a = given.get(q)
        ok = _ok(a.get("ok")) if isinstance(a, dict) else _ok(a)
        if ok is None:
            unanswered.append(q)
            continue
        reason = a.get("reason") if isinstance(a, dict) else ""
        answers[q] = {"ok": ok, "reason": " ".join(str(reason or "").split())[:200]}
    if not answers:  # an empty or wrongly shaped reply says nothing about the still
        ctx.log.warn("ai still check reply unusable", shot=shot.id, candidate=cand.id)
        return {}
    if unanswered:
        ctx.log.warn("ai still check left questions unanswered", shot=shot.id, candidate=cand.id,
                     unanswered=unanswered)
    failed = [q for q, a in answers.items() if not a["ok"]]
    cand.checks = {"answers": answers, "failed": failed, "unanswered": unanswered}
    # only the fable1 prompt asks for it: the brief wants what no generated still may show, a retake cannot pass
    asked = prompt_set.active() == "fable1" and isinstance(raw.get("unfixable"), str)  # the default parse is unchanged
    unfixable = " ".join(raw["unfixable"].split())[:200] if asked else ""
    if unfixable:
        cand.checks["unfixable"] = unfixable
    if failed:
        why = "ai_check: " + "; ".join(f"{q}: {answers[q]['reason'] or 'no'}" for q in failed)
        if unfixable:
            why += f"; unfixable: {unfixable}"
        cand.reject_reason = f"{cand.reject_reason}; {why}" if cand.reject_reason else why
        if FAIL_FLAG not in cand.flags:
            cand.flags.append(FAIL_FLAG)
        if "no_named_face" in failed:  # never the best take: a fake likeness must lose to any other still
            cand.score = 0.0
        ctx.log.info("ai still failed the fixed-question check", shot=shot.id, candidate=cand.id, failed=failed)
    return cand.checks
