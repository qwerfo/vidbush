"""Prompt set fable1, describer group: the describer, the thumbnail judge, text and AI background, and the
style learner's shot classifier. With the setting empty every text is the original, byte for byte (hashes
taken from origin/v2/fix); under fable1 the rewritten text is sent and the parsers read both reply shapes."""
import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from vidbush import prompt_set
from vidbush.judge import describe as D
from vidbush.learn import style_learner as S
from vidbush.models import Candidate, SourceKind
from vidbush.render import thumbnails as T

# sha256 of each text as origin/v2/fix sends it (scratch/fable_prompts_describer/hashes.py on a git archive)
ORIGINAL = {
    "describe_system": "301940ae508880b5b8fc635d853e886e02c987ac161186ad4b0002b7d30eaad4",
    "describe_video": "625e679480acaf5feafeb169e7bbf6313c678c4f47f24fbed6f9f11272b713dd",
    "describe_still": "2cc131f8d645c46cee249f3b7f8f160d1809be162c8147881b3d4aedb9b5d56b",
    "thumb_judge": "95db2202f8309c9cc962ce2b8f5bc9dd9fa0486c789493d41559483940167cfc",
    "thumb_text_system": "58d9c613042dc2cb0dbaa6753b820c4b41468d5e5b0347c7835e601752c3d3ad",
    "thumb_ai_background": "e0572758c6432b591583fead4ae1d8c76af25e0b45fd16866b809b3e7dcf88a7",
    "classify": "52039e6fe452303846003c6f1c1a7c14ceb0923ca5d92f2ad95292930310aba7",
}
FRAMES = [(1.2, "a"), (3.2, "b"), (5.2, "c")]
TITLE = "The Canal That Cost a Fortune"


@pytest.fixture
def fable1():
    prompt_set.use("fable1")
    try:
        yield
    finally:
        prompt_set.use("")


@pytest.fixture(autouse=True)
def back_to_default():
    yield
    prompt_set.use("")


def video():
    return Candidate(id="v", source=SourceKind.youtube, url="https://x/v", media="video", in_point=0.2,
                     out_point=6.2)


def still():
    return Candidate(id="s", source=SourceKind.wikimedia, url="https://x/s.jpg")


class Seats:
    """Records every text sent; never reaches a provider."""

    def __init__(self, reply=None):
        self.sent, self.reply = [], reply or {"type": "image"}

    def image(self, prompt, path, stage=""):
        self.sent.append(prompt)
        return str(path), True

    def vision_json(self, role, task, system, prompt, images, stage="", intent="", **kw):
        self.sent.append(system + "\n" + prompt)
        return self.reply

    def llm_json(self, role, task, system, user, stage=""):
        self.sent.append(system)
        return {"texts": ["CANAL OF DEBT", "THE COSTLY SHORTCUT", "A VERY LONG TEXT THAT IS DROPPED"]}


def ctx_with(seats):
    return NS(seats=seats, work=Path("."), brand=NS(language="en"), project=NS(title=TITLE))


def texts():
    """Every text of the group as the active set sends it."""
    seats = Seats()
    ctx = ctx_with(seats)
    T._ai_background(TITLE, ctx, None)
    S.classify_shots([["a.jpg", "b.jpg"]], seats)
    return {"describe_system": D.SYSTEM, "describe_video": D._prompt(video(), FRAMES),
            "describe_still": D._prompt(still(), [(0.0, "a")]),
            "thumb_judge": T.JUDGE_SYSTEM + "\n" + prompt_set.choose(
                T.JUDGE_PROMPT, fable1=T.JUDGE_PROMPT_FABLE1).format(intent="a lone lighthouse", title=TITLE),
            "thumb_text_system": T._system(ctx), "thumb_ai_background": seats.sent[0], "classify": seats.sent[1]}


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- the default set is untouched


def test_default_set_sends_the_original_texts():
    assert prompt_set.active() == ""
    assert {k: sha(v) for k, v in texts().items()} == ORIGINAL


def test_default_thumbnail_judge_call_is_the_original(make_ctx):
    from test_render_helpers import build_shotlist
    ctx = make_ctx(mode="brief")
    shotlist = build_shotlist(ctx.work / "media")
    for s in shotlist.shots:
        s.judge_score = None
        for c in s.candidates:
            c.score = None
    sent = []
    ctx.seats.vision_json = lambda role, task, system, prompt, images, stage, intent="": (
        sent.append((prompt, intent)) or {"score": 50})
    T.best_frames(shotlist, ctx, 3)
    assert sent and all(p == T.JUDGE_PROMPT.format(intent=i or "documentary") for p, i in sent)
    prompt_set.use("fable1")
    sent.clear()
    T.best_frames(shotlist, ctx, 3)
    assert sent and all(p == T.JUDGE_PROMPT_FABLE1.format(title=ctx.project.title or "a documentary")
                        for p, _ in sent)
    sent.clear()
    T.best_frames(shotlist, ctx, 3, TITLE)  # the packaged title when there is one
    assert sent and all(f"titled: {TITLE}." in p for p, _ in sent)


# ---------------------------------------------------------------- fable1 sends the rewritten texts


def test_fable1_texts_are_used(fable1):
    new = texts()
    changed = set(ORIGINAL) - {"describe_system"}  # D1 is sound and shared by both sets
    assert {k for k in ORIGINAL if sha(new[k]) != ORIGINAL[k]} == changed
    body = json.loads(new["describe_video"])
    assert body["rules"] == D.RULES_FABLE1 and body["used_for"] == D.USED_FOR_FABLE1
    assert "frame times given" not in new["describe_video"] and "overlaid_text" in new["describe_video"]
    assert f"titled: {TITLE}" in new["thumb_judge"] and "a lone lighthouse" not in new["thumb_judge"]
    assert "24 characters" in new["thumb_text_system"] and new["thumb_text_system"].endswith("in English.")
    assert "recognisable real person" in new["thumb_ai_background"] and "a map" in new["thumb_ai_background"]
    assert '"score"' not in new["classify"] and '{"type": "<label>"}' in new["classify"]


def test_fable1_video_offers_the_whole_clip_as_the_default_range(fable1):
    body = json.loads(D._prompt(video(), FRAMES))
    assert body["output"]["usable"] == [{"from": 0.2, "to": 6.2, "note": ""}]
    assert "from 0.2 s to 6.2 s" in body["asset"] and "1.2 s, 3.2 s, 5.2 s" in body["asset"]
    assert json.loads(D._prompt(still(), [(0.0, "a")]))["output"]["usable"] == []
    assert D.OUTPUT_FABLE1["usable"] == []  # the per-asset range never leaks into the shared shape


def test_fable1_texts_are_general_and_carry_no_em_dash(fable1):
    for name, text in texts().items():
        assert chr(8212) not in text, name
        assert not re.search(r"alaska|dunkirk", text, re.I), name
    rules = " ".join(D.RULES_FABLE1)
    # an example is labelled as one, and there are two from different subjects wherever there is one
    for field in ("place:", "period:"):
        rule = next(r for r in D.RULES_FABLE1 if r.startswith(field))
        assert rule.count("Example (invented):") == 2, field
    assert rules.count("Example") == 4
    for label in D.QUALITY_FABLE1 + D.LOOKS + D.KINDS:
        assert label in rules, label


def test_fable1_period_examples_are_readable_by_the_period_check(fable1):
    from vidbush.plan.live import period_agrees
    rule = next(r for r in D.RULES_FABLE1 if r.startswith("period:"))
    old, now = re.findall(r"Example \(invented\): '([^']+)'", rule)
    assert period_agrees("summer 1928", old) and not period_agrees("summer 1958", old)
    assert period_agrees("present day", now) and not period_agrees("1928", now)
    assert not period_agrees("1928", "undated: bare rock and surf")
    # only the years written are compared, which is why the rule asks for every decade of a wide span
    assert "every decade" in rule and not period_agrees("1920", "1900s to 1940s: x")
    assert period_agrees("1920", "1900s, 1910s, 1920s, 1930s, 1940s: x")


def test_thumbnail_judge_reads_the_project_only_under_fable1(monkeypatch):
    monkeypatch.setattr(T, "_frame_for", lambda shot, c, ctx, grab_dir: Path("frame.png"))
    cand = NS(id="c1", score=None, source=SourceKind.youtube, flags=[])
    shot = NS(id="s1", intent="a lone lighthouse", judge_score=None, selected_candidate=lambda: cand)
    seats = Seats({"score": 50})
    T.best_frames(NS(shots=[shot]), NS(seats=seats, work=Path(".")), 1)  # no ctx.project: the original read none
    assert seats.sent == [T.JUDGE_SYSTEM + "\n" + T.JUDGE_PROMPT.format(intent="a lone lighthouse")]
    prompt_set.use("fable1")
    T.best_frames(NS(shots=[shot]), ctx_with(seats), 1)
    assert f"titled: {TITLE}." in seats.sent[-1] and "a lone lighthouse" not in seats.sent[-1]
    assert "screen is a computer or phone screen" in next(r for r in D.RULES_FABLE1 if r.startswith("kind:"))


# ---------------------------------------------------------------- the parsers read both reply shapes

OLD_REPLY = {"shows": "A wall map of a country with each region tinted a different colour.",
             "people": {"count": 0, "doing": "", "facing_camera": False}, "place": "A pale wall.",
             "period": "Modern printed map.", "look": "modern_digital", "text_in_frame": "",
             "quality": ["low_resolution", "overlaid_text", "not_a_label"],
             "usable": [{"from": 0.0, "to": 9.0, "note": "the whole clip"}]}
NEW_REPLY = dict(OLD_REPLY, kind="Map", quality=["overlaid_text", "watermark"],
                 people={"count": 2, "doing": "talking", "facing_camera": True, "face": "large",
                         "head_at_edge": True})


def test_clean_without_the_new_keys_gives_the_record_it_gave_before():
    for c in (still(), video()):
        for active in ("", "fable1"):
            prompt_set.use(active)
            out = D._clean(dict(OLD_REPLY, quality=["low_resolution", "not_a_label"]), c)
            assert set(out) == {"shows", "people", "place", "period", "look", "text_in_frame", "quality", "usable"}
            assert set(out["people"]) == {"count", "doing", "facing_camera"}
            assert out["look"] == "modern_digital" and out["quality"] == ["low_resolution"]
            assert out["usable"] == ([{"from": 0.2, "to": 6.2, "note": "the whole clip"}] if c.media == "video"
                                     else [])
            assert D._clean(out, c) == out  # a stored record cleans to itself


def test_clean_keeps_the_new_label_only_under_fable1():
    assert D._clean(OLD_REPLY, still())["quality"] == ["low_resolution"]
    prompt_set.use("fable1")
    out = D._clean(OLD_REPLY, still())
    assert out["quality"] == ["low_resolution", "overlaid_text"]
    assert D.blocked({"visual": out}) == ["overlaid_text"]


def test_clean_reads_the_new_keys_and_files_a_map_as_a_document(fable1):
    out = D._clean(NEW_REPLY, still())
    assert out["kind"] == "map" and out["look"] == "document"  # the stand-in checks read look
    assert out["people"] == {"count": 2, "doing": "talking", "facing_camera": True, "face": "large",
                             "head_at_edge": True}
    assert D._clean(dict(NEW_REPLY, kind="artwork"), still())["look"] == "illustration"
    assert D._clean(dict(NEW_REPLY, kind="real_scene"), still())["look"] == "modern_digital"
    bad = D._clean(dict(NEW_REPLY, kind="hologram", people={"count": 1, "face": "huge", "head_at_edge": "no"}),
                   still())
    assert "kind" not in bad and set(bad["people"]) == {"count", "doing", "facing_camera"}
    assert D.answered(NEW_REPLY) and D.answered(OLD_REPLY)
    prompt_set.use("")  # a fable1 reply read by the original set: the extra keys are dropped
    plain = D._clean(NEW_REPLY, still())
    assert "kind" not in plain and plain["look"] == "modern_digital" and "face" not in plain["people"]
    assert plain["quality"] == ["watermark"]


def test_fable1_records_are_kept_apart_from_the_original_ones(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "ocr_words", lambda path: "")
    from PIL import Image
    p = tmp_path / "a.jpg"
    Image.new("RGB", (64, 48), (90, 120, 150)).save(p)
    c = Candidate(id="a", source=SourceKind.wikimedia, url="https://x/a.jpg", local_path=str(p))
    root = tmp_path / "describe"
    seats = Seats({"shows": "a blue card", "quality": [], "kind": "artwork"})
    seats.vision_json = lambda *a, **k: (seats.sent.append(a[3]) or seats.reply)
    key = D.record_key(c)
    assert D.describe_one(seats, c, root)["cached"] is False and (root / f"{key}.json").exists()
    assert D.describe_one(seats, c, root)["cached"] is True and len(seats.sent) == 1
    prompt_set.use("fable1")
    new = D.describe_one(seats, c, root)  # the original record is not served to the new set
    assert new["cached"] is False and len(seats.sent) == 2 and "used_for" in seats.sent[1]
    assert (root / "fable1" / f"{key}.json").exists() and new["visual"]["look"] == "illustration"
    assert D.describe_one(seats, c, root)["cached"] is True
    prompt_set.use("")
    assert D.describe_one(seats, c, root)["visual"]["look"] == "unknown" and len(seats.sent) == 2


def test_classifier_and_thumbnail_parsers_accept_the_fable1_reply_shapes(fable1):
    assert S.classify_shots([["a.jpg", "b.jpg"]], Seats({"type": "Footage Overlay"})) == ["footage_overlay"]
    assert S.classify_shots([["a.jpg", "b.jpg"]], Seats({"type": "image", "score": 80, "reason": "x"})) == ["image"]
    out = T.thumbnail_texts([TITLE], ctx_with(Seats()))
    assert out[:2] == ["CANAL OF DEBT", "THE COSTLY SHORTCUT"] and all(len(t) <= T.MAX_CHARS for t in out)


def test_the_judge_only_set_reads_the_original_records(tmp_path, monkeypatch):
    """Under fit the describer asks the original question, so a stored original record serves: no second paid call."""
    still, frame = tmp_path / "a.jpg", tmp_path / "f.jpg"
    for p in (still, frame):
        p.write_bytes(b"x")
    monkeypatch.setattr(D, "record_key", lambda c: "k")
    (tmp_path / "k.json").write_text(json.dumps({"version": D.VERSION, "shows": "a lock",
                                                 "frames": [{"t": 0.0, "path": str(frame)}]}), encoding="utf-8")
    prompt_set.use("fit")
    try:
        got = D.describe_one(None, Candidate(id="c", source=SourceKind.local, local_path=str(still)), tmp_path)
    finally:
        prompt_set.use("")
    assert got["shows"] == "a lock"
