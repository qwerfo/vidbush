"""Prompt set fable1 for the judge group: classic judge, QA, AI still check, auditor, writer, editor.

With the setting empty every seat gets the original text (hashes taken from origin/v2/fix); under fable1 the
rewritten text is sent; the rewritten texts are general and free of the em dash; the parsers accept the reply
shapes the rewritten prompts ask for, with and without the new optional fields.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from test_editor_helpers import PID, build_edit_project
from vidbush import prompt_set
from vidbush.audit import auditor
from vidbush.config import REPO_ROOT
from vidbush.editor import ops as ops_mod
from vidbush.editor import revise
from vidbush.judge import ai_checks, judge, qa
from vidbush.models import (Beat, Brand, Brief, Candidate, Research, Scene, ScenePurpose, Script, Shot, ShotList,
                            ShotType, SourceKind, VideoFormat)
from vidbush.providers.seats import Seats
from vidbush.script import prompts as script_prompts
from vidbush.script.outline import heuristic_outline
from vidbush.script.writer import write_script
from vidbush.util import NullLogger, read_model

# sha256[:16] of each original constant, computed from the tree of origin/v2/fix
# (scratch/fable_prompts_judge/hashes.py run on a git archive of that commit)
ORIGINAL = {
    "JUDGE_SYSTEM": "6714f73c7a195d25",
    "QA_SYSTEM": "24c58f962b7a6162",
    "AI_SYSTEM": "8b76fdcf5d55371c",
    "AI_QUESTIONS": "2675791d01925b3a",
    "AUDIT_SYSTEM": "12c16d9108070168",
    "SCRIPT_SYSTEM": "a7499c1d5f2fb7f0",
    "REWRITE_SYSTEM": "207cd06f3b5f474f",
    "REVISE_SYSTEM": "f3f495f62964545c",
    "REVISE_VOCABULARY": "84f096951ac65b1e",
}
ORIGINAL_AUDIT_PROMPT_HASH = "9940924ef798"

FABLE1 = {
    "JUDGE_SYSTEM": judge.JUDGE_SYSTEM_FABLE1, "QA_SYSTEM": qa.QA_SYSTEM_FABLE1, "AI_SYSTEM": ai_checks.SYSTEM_FABLE1,
    "AI_QUESTIONS": "\n".join(f"{k}: {v}" for k, v in ai_checks.QUESTIONS_FABLE1.items()),
    "AUDIT_SYSTEM": auditor.SYSTEM_FABLE1, "SCRIPT_SYSTEM": script_prompts.SCRIPT_SYSTEM_FABLE1,
    "REWRITE_SYSTEM": ops_mod.REWRITE_SYSTEM_FABLE1, "REVISE_SYSTEM": revise.SYSTEM_FABLE1,
    "REVISE_VOCABULARY": revise.VOCABULARY_FABLE1,
}


def _now() -> dict[str, str]:
    return {
        "JUDGE_SYSTEM": judge.JUDGE_SYSTEM, "QA_SYSTEM": qa.QA_SYSTEM, "AI_SYSTEM": ai_checks.SYSTEM,
        "AI_QUESTIONS": "\n".join(f"{k}: {v}" for k, v in ai_checks.QUESTIONS.items()),
        "AUDIT_SYSTEM": auditor.SYSTEM, "SCRIPT_SYSTEM": script_prompts.SCRIPT_SYSTEM,
        "REWRITE_SYSTEM": ops_mod.REWRITE_SYSTEM, "REVISE_SYSTEM": revise.SYSTEM,
        "REVISE_VOCABULARY": revise.VOCABULARY,
    }


@pytest.fixture(autouse=True)
def _original_set():
    prompt_set.use("")
    yield
    prompt_set.use("")


def _shot(**kw: Any) -> Shot:
    base = dict(id="shot_001", index=0, beat_id="b1", scene_id="s1", start=0.0, end=4.0, duration=4.0,
                type=ShotType.footage, intent="Wide view of the canal locks", must_show=["lock gates"],
                must_avoid=["cruise ships"])
    base.update(kw)
    return Shot(**base)


def _frame(tmp_path: Path, name: str = "k0.jpg") -> str:
    p = tmp_path / name
    Image.new("RGB", (1280, 720), (60, 90, 120)).save(p)
    return str(p)


def _real(tmp_path: Path) -> Candidate:
    return Candidate(id="c0", source=SourceKind.pexels, media="video", local_path="x.mp4", title="Canal locks",
                     keyframes=[_frame(tmp_path)], width=1920, height=1080)


def _script(title: str = "The Suez Crisis") -> Script:
    return Script(title=title, scenes=[Scene(id="s1", title="One", purpose=ScenePurpose.act, beats=[
        Beat(id="b1", text="The ship entered the first lock at dawn."), Beat(id="b2", text="It took nine hours."),
        Beat(id="b3", text="Then the gates opened.")])])


# ---------------------------------------------------------------- the original text is untouched

def test_the_original_constants_are_the_text_of_origin_v2_fix():
    got = {k: hashlib.sha256(v.encode("utf-8")).hexdigest()[:16] for k, v in _now().items()}
    assert got == ORIGINAL
    assert auditor.PROMPT_HASH == ORIGINAL_AUDIT_PROMPT_HASH == auditor.prompt_hash()


def test_default_user_texts_are_the_original_ones(tmp_path):
    s, c = _shot(), _real(tmp_path)
    assert judge.judge_prompt(s, c, "The whole beat.", "words over the shot", topic="ignored") == (
        "Spoken during this shot: words over the shot\n"
        "Beat narration (context): The whole beat.\n"
        "Director's intent (a hint, not a checklist): Wide view of the canal locks\n"
        "Hoped to show (hint): lock gates\n"
        "Must avoid: cruise ships\n"
        "Shot type: footage, framing full, 4.0 seconds on screen\n"
        "Candidate: video from pexels, title: Canal locks\n"
        "The 1 attached images are keyframes of this candidate.\n"
        "Return strict JSON with score, reason and rejects.")
    ai = Candidate(id="a0", source=SourceKind.ai_image, media="image", keyframes=[c.keyframes[0]],
                   brief={"agent": "one ship", "era": "1956", "people": ["Anthony Eden"]})
    assert judge.judge_prompt(s, ai, "The whole beat.").startswith(
        "Narration: The whole beat.\nBeat intent: Wide view of the canal locks\nMust show: lock gates\n")
    assert ai_checks.check_prompt(s, ai, "words", "beat") == (
        "Narration during this shot: words\nBeat narration: beat\nBrief agent: one ship\nBrief era: 1956\n"
        "Brief people (named real persons, must not appear as a face): Anthony Eden\nMust show: lock gates\n"
        "Questions:\n" + "\n".join(f"{q}: {t}" for q, t in ai_checks.QUESTIONS.items()))
    assert ops_mod.rewrite_user("shorter", "", "It took nine hours.", "Then the gates opened.") == (
        "Instruction: shorter\nPrevious beat: \nBeat to rewrite: It took nine hours.\n"
        "Next beat: Then the gates opened.\nReturn concise JSON.")


def test_qa_user_text_is_the_same_under_both_sets():
    s = _shot()
    old = qa.qa_prompt(s, "the ship entered", "The ship entered the first lock at dawn.", [], "The Suez Crisis")
    prompt_set.use("fable1")
    assert qa.qa_prompt(s, "the ship entered", "The ship entered the first lock at dawn.", [],
                        "The Suez Crisis") == old


# ---------------------------------------------------------------- what each call site sends

def _judge_call(tmp_path) -> tuple[str, str, Candidate, tuple]:
    sent: dict[str, str] = {}

    def vision(role, task, system, prompt, images, stage, intent="", details=None):
        sent.update(system=system, user=prompt)
        return {"fit": "loose", "score": 48, "reason": "summer view for a winter line", "rejects": []}

    ctx = SimpleNamespace(seats=SimpleNamespace(vision_json=vision), stage="judge", settings=None, log=NullLogger(),
                          maybe_load=lambda name, model: _script() if name == "script" else None)
    cand = _real(tmp_path)
    judge.score_many([(_shot(), cand)], ctx, workers=1)
    return sent["system"], sent["user"], cand, (cand.score, cand.judge_reason, cand.reject_reason)


def test_judge_call_site(tmp_path):
    system, user, _c, result = _judge_call(tmp_path)
    assert system == judge.JUDGE_SYSTEM and user.startswith("Narration: The ship entered the first lock at dawn.")
    assert "Film topic" not in user and user.endswith("Return strict JSON with score, reason and rejects.")
    prompt_set.use("fable1")
    system, user, _c, result = _judge_call(tmp_path)
    assert system == judge.JUDGE_SYSTEM_FABLE1
    assert user == ("Film topic: The Suez Crisis\n"
                    "Words spoken over this shot: The ship entered the first lock at dawn.\n"
                    "Director's note (a hint): Wide view of the canal locks\n"
                    "Hoped to show (a hint): lock gates\n"
                    "Not to show: cruise ships\n"
                    "Candidate: real footage from pexels, title: Canal locks, on screen 4.0 s\n"
                    "Keyframes attached: 1")
    assert result == (48.0, "loose: summer view for a winter line", None)  # the fit is kept in the reason


def _qa_call() -> str:
    sent: dict[str, str] = {}

    def vision(role, task, system, prompt, images, stage, **k):
        sent["system"] = system
        return {"seen": "a lock", "checks": {"matches_words": True}, "fails": {}, "score": 80, "reason": "fits"}

    ctx = SimpleNamespace(seats=SimpleNamespace(vision_json=vision), stage="packaging", log=NullLogger(),
                          settings=SimpleNamespace(judge=SimpleNamespace(threshold=70)),
                          maybe_load=lambda name, model: None)
    shots = ShotList(project_id="p", duration=4, shots=[_shot()])
    out = qa.judge_rendered(shots, {"shot_001": ["missing.jpg"]}, ctx, words=[])
    assert out["shot_001"]["fail"] is False and out["shot_001"]["rejects"] == []  # a reply without rejects parses
    return sent["system"]


def test_qa_call_site():
    assert _qa_call() == qa.QA_SYSTEM
    prompt_set.use("fable1")
    assert _qa_call() == qa.QA_SYSTEM_FABLE1


def _ai_call(make_ctx, monkeypatch, tmp_path, reply: dict[str, Any], fable: bool) -> tuple[str, str, Candidate]:
    ctx = make_ctx()  # load_settings resets the prompt set, so it is chosen after the context exists
    prompt_set.use("fable1" if fable else "")
    sent: dict[str, str] = {}

    def vision(role, task, system, prompt, images, stage, intent="", details=None):
        sent.update(system=system, user=prompt)
        return reply

    monkeypatch.setattr(ctx.seats, "vision_json", vision)
    still = tmp_path / "still.png"
    Image.new("RGB", (1536, 1024), (90, 100, 110)).save(still)
    cand = Candidate(id="shot_001_ai_image_1", source=SourceKind.ai_image, local_path=str(still), media="image",
                     keyframes=[str(still)], brief={"agent": "one ship", "era": "1956", "people": []})
    ai_checks.check_still(_shot(type=ShotType.ai_image), cand, ctx)
    return sent["system"], sent["user"], cand


def test_ai_check_call_site_and_reply_shapes(make_ctx, monkeypatch, tmp_path):
    full = {"answers": {q: {"ok": True, "reason": "fine"} for q in ai_checks.QUESTIONS}}
    system, user, cand = _ai_call(make_ctx, monkeypatch, tmp_path, full, fable=False)
    assert system == ai_checks.SYSTEM and ai_checks.QUESTIONS["framing"] in user
    assert cand.checks["failed"] == [] and "unfixable" not in cand.checks
    # the fable1 shape: no reason on a passed question, a reason on a failed one, the optional unfixable line
    short = {"answers": {**{q: {"ok": True} for q in ai_checks.QUESTIONS},
                         "subject": {"ok": False, "reason": "soldiers on a beach, not a poster"}},
             "unfixable": "the brief asks for a poster: use a real scan or a panel"}
    system, user, cand = _ai_call(make_ctx, monkeypatch, tmp_path, short, fable=True)
    assert system == ai_checks.SYSTEM_FABLE1
    assert ai_checks.QUESTIONS_FABLE1["framing"] in user and ai_checks.QUESTIONS["framing"] not in user
    assert cand.checks["failed"] == ["subject"] and cand.checks["unanswered"] == []
    assert cand.checks["unfixable"].startswith("the brief asks for a poster")
    assert cand.reject_reason.endswith("; unfixable: the brief asks for a poster: use a real scan or a panel")
    # and without the optional field
    _s, _u, cand = _ai_call(make_ctx, monkeypatch, tmp_path, {"answers": short["answers"]}, fable=True)
    assert cand.checks["failed"] == ["subject"] and "unfixable" not in cand.checks
    assert list(ai_checks.QUESTIONS_FABLE1) == list(ai_checks.QUESTIONS)  # check_still iterates the original keys
    # the original prompt never asks for unfixable: with the setting empty the field is not read
    _s, _u, cand = _ai_call(make_ctx, monkeypatch, tmp_path, short, fable=False)
    assert "unfixable" not in cand.checks and cand.reject_reason == "ai_check: subject: soldiers on a beach, not a poster"


def test_fable1_judge_gives_one_rule_for_a_wrong_period():
    """A later period is a matter of fit; the anachronism label needs the not to show list (as in the original)."""
    j = judge.JUDGE_SYSTEM_FABLE1
    assert "anachronism: only when the not to show list rules out" in j
    assert "something visibly from a later time than the line is about" not in j  # contradicted the noun_only example


def _audit_call() -> tuple[str, dict[str, Any]]:
    sent: dict[str, str] = {}

    def vision(system, user, image):
        sent["system"] = system
        return {"kind": "real_footage", "shows": "a harbour", "overlay": "For three days, the tanks that",
                "overlay_true": False, "match": "related", "defect": "narration typed on screen", "noticeable": True}

    tile = {"t": 76, "frame_t": 77, "words": "For three days, the tanks that could have", "before": "b", "after": "a"}
    return sent, auditor.audit_tile(vision, tile, Path("frame.jpg"))


def test_auditor_call_site_and_row_key():
    tile = {"words": "w", "before": "b", "after": "a"}
    sent, row = _audit_call()
    old_key = auditor.row_key(tile, "m", "v")
    assert sent["system"] == auditor.SYSTEM and row["prompt"] == auditor.PROMPT_HASH
    prompt_set.use("fable1")
    sent, row = _audit_call()
    assert sent["system"] == auditor.SYSTEM_FABLE1
    assert row["prompt"] == auditor.prompt_hash() != auditor.PROMPT_HASH  # a stored row of the other set is not reused
    assert auditor.row_key(tile, "m", "v") != old_key
    assert row["overlay_true"] is False and row["noticeable"] is True and row["match"] == "related"


class _WriterSeats:
    def __init__(self) -> None:
        self.systems: list[str] = []

    def is_real(self, role: str) -> bool:
        return False

    def llm_json(self, role: str, task: str, system: str, user: str, stage: str, temperature: float = 0.6) -> Any:
        self.systems.append(system)
        return None


def test_writer_call_site():
    research = read_model(Path(REPO_ROOT) / "fixtures" / "llm" / "the_panama_canal" / "research.json", Research)
    brief = Brief(topic="The Panama Canal", target_minutes=4, format=VideoFormat.documentary)
    outline = heuristic_outline(brief, research)
    for name, want in (("", script_prompts.SCRIPT_SYSTEM), ("fable1", script_prompts.SCRIPT_SYSTEM_FABLE1)):
        prompt_set.use(name)
        seats = _WriterSeats()
        write_script(outline, research, brief, Brand(id="b"), seats)
        assert seats.systems and set(seats.systems) == {want}


def test_revise_call_site(settings, monkeypatch):
    work = build_edit_project(settings)
    seen: dict[str, str] = {}

    def llm_json(self, role, task, system, user, stage, temperature=0.6):
        seen.update(system=system, user=user)
        return {"ops": [{"op": "remove_overlay", "args": {"shot_id": 2}}]}

    monkeypatch.setattr(Seats, "llm_json", llm_json)
    shotlist = read_model(work / "shotlist.json", ShotList)
    script = read_model(work / "script.json", Script)
    assert [o.op.value for o in revise.map_message(settings, PID, "drop the label on shot 2")] == ["remove_overlay"]
    assert seen["system"] == revise.SYSTEM
    head = (f"Request: drop the label on shot 2\n\n{revise.VOCABULARY}\n\n"
            f"Shots (number | id | type | start-end s | intent | overlay):\n{revise.shot_summary(shotlist)}\n\n"
            f"Scenes:\n{revise.scene_summary(script, shotlist)}\n\nMusic tracks: ")
    assert seen["user"].startswith(head) and seen["user"].endswith("\nReturn concise JSON.")
    prompt_set.use("fable1")
    assert [o.op.value for o in revise.map_message(settings, PID, "drop the label on shot 2")] == ["remove_overlay"]
    assert seen["system"] == revise.SYSTEM_FABLE1 and revise.VOCABULARY_FABLE1 in seen["user"]
    first = script.beats()[0]
    assert f"{first.id} | {' '.join(first.text.split())[:160]}" in seen["user"]  # the words of each beat are sent
    assert f"| {shotlist.shots[0].beat_id} |" in seen["user"] and "Return concise JSON" not in seen["user"]


def test_rewrite_call_site():
    seen: dict[str, str] = {}

    def llm_json(role, task, system, user, stage):
        seen.update(system=system, user=user)
        return {"text": "It took nine long hours."}

    sess = SimpleNamespace(script=_script, ctx=lambda: SimpleNamespace(seats=SimpleNamespace(llm_json=llm_json)))
    assert ops_mod.rewrite_text(sess, "b2", "punchier") == "It took nine long hours."
    assert seen["system"] == ops_mod.REWRITE_SYSTEM and seen["user"].endswith("Return concise JSON.")
    prompt_set.use("fable1")
    assert ops_mod.rewrite_text(sess, "b2", "punchier") == "It took nine long hours."  # same reply shape
    assert seen["system"] == ops_mod.REWRITE_SYSTEM_FABLE1
    assert seen["user"] == ("Instruction: punchier\nPrevious beat: The ship entered the first lock at dawn.\n"
                            "Beat to rewrite (4 words): It took nine hours.\nNext beat: Then the gates opened.")


# ---------------------------------------------------------------- the rewritten texts

@pytest.mark.parametrize("name", sorted(FABLE1))
def test_fable1_texts_are_general_and_differ_from_the_original(name):
    text = FABLE1[name]
    assert text != _now()[name]
    assert chr(0x2014) not in text and chr(0x2013) not in text
    low = text.lower()
    assert "alaska" not in low and "dunkirk" not in low  # not even inside an example
    assert text.count("Example") != 1  # an example never stands alone: none, or at least two
    assert "CRITICAL" not in text and "IMPORTANT" not in text


def test_fable1_user_texts_have_no_em_dash_and_name_no_test_film(tmp_path):
    prompt_set.use("fable1")
    s = _shot()
    rc = revise.RuleContext(shotlist=ShotList(project_id="p", duration=4, shots=[s]), script=_script())
    texts = [judge.judge_prompt(s, _real(tmp_path), "The whole beat.", "words", topic="The Suez Crisis"),
             ops_mod.rewrite_user("shorter", "", "It took nine hours.", ""), revise.revise_user("faster", rc)]
    for text in texts:
        assert chr(0x2014) not in text and "alaska" not in text.lower() and "dunkirk" not in text.lower()
    assert "Previous beat: (none)" in texts[1] and "Next beat: (none)" in texts[1]


def test_fable1_keeps_the_rulings_in_words():
    j, q, a = judge.JUDGE_SYSTEM_FABLE1, qa.QA_SYSTEM_FABLE1, auditor.SYSTEM_FABLE1
    assert judge.FIT_RULE_FABLE1 in j and judge.FIT_RULE_FABLE1 in q  # ruling C, one standard for both
    assert "face cut" in j and "cut by the frame edge" in q and "cut by the frame edge" in a  # ruling F
    allowed = "a number with its unit"
    assert allowed in q and allowed in a and allowed in revise.VOCABULARY_FABLE1  # ruling A
    assert "narration typed on screen" in a and "half built" in a and "half drawn" in q  # rulings A and E
    assert "is not a split" in q and "is an overlay, not the kind" in a  # ruling D
    assert "frozen" not in q  # frozen footage cannot be judged from still frames
    for label in judge.HARD_REJECTS_FABLE1:
        assert label in j
    for label in qa.QA_REJECTS_FABLE1:
        assert label in q
    assert "first 60 seconds" in script_prompts.SCRIPT_SYSTEM_FABLE1  # ruling H
    assert "older US" not in script_prompts.SCRIPT_SYSTEM_FABLE1 and "English" not in ops_mod.REWRITE_SYSTEM_FABLE1


# ---------------------------------------------------------------- parsers

def test_judge_parser_takes_the_reply_with_and_without_the_new_parts():
    with_fit = {"fit": "noun_only", "score": 30, "reason": "shares the farm only", "rejects": []}
    without = {"score": 30, "reason": "shares the farm only", "rejects": []}
    assert judge.parse_verdict(with_fit) == judge.parse_verdict(without) == (30.0, "shares the farm only", [])
    film = {"fit": "none", "score": 5, "reason": "a feature film scene", "rejects": ["dramatisation"]}
    assert judge.parse_verdict(film, judge.HARD_REJECTS_FABLE1)[2] == ["dramatisation"]
    assert judge.parse_verdict({**film, "rejects": ["staged re-enactment"]}, judge.HARD_REJECTS_FABLE1)[2] == [
        "dramatisation"]
    # the original label set does not know the new label: it becomes a note in the reason, never a hard reject
    assert judge.parse_verdict(film) == (5.0, "a feature film scene; dramatisation", [])
    assert set(judge.HARD_REJECTS) < set(judge.HARD_REJECTS_FABLE1)


def test_qa_parser_takes_the_fable1_reply():
    reply = {"seen": "a modern tram", "checks": {"matches_words": False, "text_true": True, "clean": True,
                                                 "one_image": True, "no_fake_face": True, "quality": True},
             "fails": {"matches_words": "modern tram for a 1901 line"}, "score": 45, "reason": "period is off",
             "rejects": []}
    assert qa.parse_checks(reply) == (["matches_words"], {"matches_words": "modern tram for a 1901 line"})
    assert judge.parse_verdict(reply, qa.QA_REJECTS) == (45.0, "period is off", [])
    assert set(qa.QA_REJECTS_FABLE1) < set(qa.QA_REJECTS)


def test_auditor_parser_takes_the_fable1_reply():
    reply = {"kind": "real_footage", "shows": "a castle from the air", "overlay": "The room gave the operation its",
             "overlay_true": False, "match": "related", "defect": "narration typed on screen", "noticeable": True}
    got = auditor.normalize(reply)
    assert got["overlay_true"] is False and got["noticeable"] is True and got["kind"] == "real_footage"
    quiet = auditor.normalize({**reply, "overlay": "", "overlay_true": None, "defect": "", "noticeable": False})
    assert quiet["overlay_true"] is None and quiet["noticeable"] is False and quiet["defect"] == ""


# ---------------------------------------------------------------- the judge-only set "fit"

def _judged(tmp_path, reply: dict[str, Any], **kw: Any) -> tuple[str, str, Candidate]:
    sent: dict[str, str] = {}

    def vision(role, task, system, prompt, images, stage, intent="", details=None):
        sent.update(system=system, user=prompt)
        return reply

    ctx = SimpleNamespace(seats=SimpleNamespace(vision_json=vision), stage="judge", settings=None, log=NullLogger(),
                          maybe_load=lambda name, model: _script() if name == "script" else None)
    cand = _real(tmp_path).model_copy(update=kw)
    judge.score_many([(_shot(), cand)], ctx, workers=1)
    return sent["system"], sent["user"], cand


def test_fit_sends_the_fable1_judge_text_with_the_source_record_of_a_real_picture(tmp_path):
    record = {"date": "2019-05-01", "description": "tourists on\n the beach " + "x" * 300}
    reply = {"fit": "situation", "score": 75, "reason": "ok", "rejects": ["dramatisation"]}
    prompt_set.use("fable1")
    _s, plain, _c = _judged(tmp_path, reply, **record)
    assert "Source record" not in plain
    prompt_set.use("fit")
    system, user, cand = _judged(tmp_path, reply, **record)
    assert system == judge.JUDGE_SYSTEM_FIT and cand.reject_reason == "dramatisation"
    line = user[len(plain):]
    assert user.startswith(plain) and line == (
        "\nSource record (a clue, the date may be an upload date): 2019-05-01, "
        + ("tourists on the beach " + "x" * 300)[:200])
    assert _judged(tmp_path, reply)[1] == plain  # nothing known, no line
    assert "Source record" not in _judged(tmp_path, reply, source=SourceKind.ai_image, **record)[1]


@pytest.mark.parametrize("fit, score", [("exact", 90.0), ("situation", 90.0), ("loose", 54.0), ("noun_only", 39.0),
                                        ("none", 19.0), ("", 90.0), ("perfect", 90.0)])
def test_fit_holds_a_real_picture_inside_the_band_of_its_fit(tmp_path, fit, score):
    reply = {"fit": fit, "score": 90, "reason": "r", "rejects": []}
    prompt_set.use("fit")
    assert _judged(tmp_path, reply)[2].score == score
    assert _judged(tmp_path, {**reply, "score": 10})[2].score == 10.0  # a cap, never a lift
    assert _judged(tmp_path, reply, source=SourceKind.ai_image, media="image")[2].score == 90.0


def test_the_other_sets_neither_clamp_nor_send_the_source_record(tmp_path):
    """An unfinished film's stored replies depend on it: same request, same score as before the fit set existed."""
    reply = {"fit": "loose", "score": 90, "reason": "r", "rejects": []}
    record = {"date": "2019-05-01", "description": "tourists"}
    system, user, cand = _judged(tmp_path, reply, **record)
    assert (system, user, cand.score, cand.judge_reason) == (
        judge.JUDGE_SYSTEM, "Narration: The ship entered the first lock at dawn.\n"
        "Director's intent (a hint, not a checklist): Wide view of the canal locks\nHoped to show (hint): lock gates\n"
        "Must avoid: cruise ships\nShot type: footage, framing full, 4.0 seconds on screen\n"
        "Candidate: video from pexels, title: Canal locks\nThe 1 attached images are keyframes of this candidate.\n"
        "Return strict JSON with score, reason and rejects.", 90.0, "r")
    prompt_set.use("fable1")
    system, user, cand = _judged(tmp_path, reply, **record)
    assert user.endswith("Keyframes attached: 1") and (cand.score, cand.judge_reason) == (90.0, "loose: r")
    assert hashlib.sha256(system.encode("utf-8")).hexdigest()[:16] == "431648c257518c67"


@pytest.mark.parametrize("checks, score, note", [
    ({"subject": "yes", "action": "no", "place": "yes", "time": "none"}, 54.0, " (no: action)"),
    ({"subject": "no", "action": "none", "place": "No", "time": "yes"}, 39.0, " (no: subject, place)"),
    ({"subject": "yes", "action": "none", "place": "yes", "time": "yes"}, 90.0, ""), (None, 90.0, "")])
def test_a_failed_check_holds_the_score_whatever_fit_was_named(tmp_path, checks, score, note):
    prompt_set.use("fit")
    reply = {"checks": checks, "fit": "exact", "score": 90, "reason": "r", "rejects": []}
    ctx = SimpleNamespace(seats=SimpleNamespace(vision_json=lambda *a, **k: reply), stage="judge", settings=None,
                          log=NullLogger())
    assert judge.score_candidate(_shot(), _real(tmp_path), ctx) == (score, "exact: r" + note, None)


@pytest.mark.parametrize("fit, score, reason, action, want", [
    ("exact", 60, "soft frame", "yes", 70.0), ("situation", 55, "cluttered", "none", 70.0),
    ("exact", 60, "face cut by the crop", "yes", 60.0), ("exact", 54, "weak", "yes", 54.0),
    ("exact", 60, "soft frame", "no", 54.0), ("loose", 60, "soft frame", "yes", 54.0), ("exact", 88, "r", "yes", 88.0)])
def test_a_fitting_picture_marked_down_as_a_picture_passes_last(tmp_path, fit, score, reason, action, want):
    prompt_set.use("fit")
    reply = {"checks": {"subject": "yes", "action": action}, "fit": fit, "score": score, "reason": reason, "rejects": []}
    ctx = SimpleNamespace(seats=SimpleNamespace(vision_json=lambda *a, **k: reply), stage="judge", settings=None,
                          log=NullLogger())
    assert judge.score_candidate(_shot(), _real(tmp_path), ctx)[0] == want


def test_the_fit_text_adds_the_moment_step_and_its_reply_fields_to_the_fable1_text():
    f = judge.JUDGE_SYSTEM_FIT
    assert f.index("name the moment") < f.index("2. Decide the fit.") and '"checks": {"subject"' in f
    assert chr(0x2014) not in f and judge._MOMENT_STEP not in judge.JUDGE_SYSTEM_FABLE1
    assert judge._AVOID_AI in f and judge._AVOID_ANY not in f and judge._AVOID_ANY in judge.JUDGE_SYSTEM_FABLE1
