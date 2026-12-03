"""Prompt set fable1 for the stills group: AI still brief, safety rewrite, house style, illustration, painted
map, motion prompt, map moments.

With the setting empty every text sent is the original (hashes taken from origin/v2/fix); under fable1 the
rewritten text is sent; the rewritten texts are general and free of the em dash; the parsers accept replies
with and without the new optional fields.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vidbush import prompt_set

# sha256[:16] of every text the group sends, computed by sent() on the tree of origin/v2/fix
# (scratch/fable_prompts_stills/hashes.py run on a git archive of that commit)
ORIGINAL = {
    "APPEAL_SYSTEM": "4f0673172b86d31a",
    "BASE_NEGATIVE": "8c7e5d6e32a87fdb",
    "BRIEF_SYSTEM": "871dc92726b49d07",
    "CLIP_MOTION": "a1e29f6a212c17bd",
    "CLIP_RULES": "e27e577e8f006ca4",
    "HOUSE_STYLE": "d0f58bb6ed1a70f0",
    "ILLUSTRATE_RULES": "fcbd69fdf5822438",
    "ILLUSTRATE_SYSTEM": "59c1f066969a253a",
    "MOMENTS_SYSTEM": "7e55da4376ccb235",
    "PAINT_SYSTEM": "9437b358a7a82cb4",
    "PROMPT_VERSION": "536c351ae15e5f5e",
    "SAFE_SYSTEM": "29d2f9c595ebe62b",
    "sent:appeal": "f3d44bed13d18c32",
    "sent:brief": "463180f8715a4b4f",
    "sent:brief_retry": "463180f8715a4b4f",
    "sent:illustrate": "abbf1d5b5b55de37",
    "sent:illustration_prompt": "909d46c159996c35",
    "sent:image": "7bc39a7f6de95a10",
    "sent:image_retry": "7bc39a7f6de95a10",
    "sent:map": "5941125ec867b373",
    "sent:moments": "e0d018bced7d6241",
    "sent:motion_ai": "45a570c2e1782858",
    "sent:motion_map": "7beed89d138368bd",
    "sent:motion_window": "53df8d0aa6d46ae6",
    "sent:safe": "8e1cb80ab3976126",
    "sent:safe_retry": "876499aebbd3c517",
}

NARRATION = "In the winter of 1955 a bus left the depot with rows of empty seats."
CHECK = "ai_check: framing: the head of the driver is cut by the top edge"


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class _Log:
    def info(self, *a: Any, **k: Any) -> None: ...
    warn = info


def _ctx(work: Path, sent: dict[str, str], reply: Any = None):
    """A context whose seats record what they are sent. reply(task) gives the model answer."""
    from vidbush.models import Beat, Scene, ScenePurpose, Script
    script = Script(title="The last bus", scenes=[Scene(id="s1", title="Depot", purpose=ScenePurpose.act,
                                                        beats=[Beat(id="b1", text=NARRATION)])])
    count: dict[str, int] = {}

    def record(task: str, text: str) -> None:
        count[task] = count.get(task, 0) + 1
        sent[task if count[task] == 1 else f"{task}#{count[task]}"] = text

    def llm_json(role, task, system, user, stage, temperature=0.6, timeout=0):
        record(task, f"{role}\n{system}\n{user}")
        return reply(task) if reply else None

    def vision_json(role, task, system, user, paths, stage, **kw):
        record(task, f"{role}\n{system}\n{user}")
        return {"_mock": True}

    def image(text, out, stage, negative_prompt="", note=""):
        record("image", f"{text}\n{negative_prompt}")
        return Path(out), True

    return SimpleNamespace(seats=SimpleNamespace(llm_json=llm_json, vision_json=vision_json, image=image),
                           maybe_load=lambda name, cls: script if name == "script" else None,
                           log=_Log(), stage="visuals", work=work, profile=None, brand=None)


def _shot(**kw: Any):
    from vidbush.models import Shot, ShotType
    base = dict(id="shot_020", index=20, beat_id="b1", scene_id="s1", start=40.0, end=46.0, duration=6.0,
                type=ShotType.ai_image, intent="A bus with rows of empty seats leaving a depot",
                must_show=["rows of empty seats"], ai_prompt="rows of empty seats in a bus; United States, 1955, winter")
    base.update(kw)
    return Shot(**base)


def _still_reply(task: str) -> Any:
    if task == "ai_scene_brief":
        return {"agent": "a bus (1)", "action": "leaving", "object": "a depot", "place": "Ohio, flat farmland",
                "era": "1950s", "people": [], "moment": "A bus with rows of empty seats leaves a depot."}
    return {"prompt": "A bus with rows of empty seats leaves a depot in flat farmland, clearly showing rows of "
                      "empty seats, in the 1950s.", "removed": []}


def sent(work: Path) -> dict[str, str]:
    """Every constant of the group and the text each builder sends for fixed inputs, under the active set.
    Uses names of origin/v2/fix only, so the same function gives the original hashes on that tree."""
    from vidbush.art import clips, illustrate, paint, prove
    from vidbush.models import MapLabel, MapPayload, ShotList
    from vidbush.visuals import ai_images
    out = {"BRIEF_SYSTEM": ai_images.BRIEF_SYSTEM, "SAFE_SYSTEM": ai_images.SAFE_SYSTEM,
           "HOUSE_STYLE": ai_images.HOUSE_STYLE + ai_images.house_style(None),
           "BASE_NEGATIVE": ", ".join(ai_images.BASE_NEGATIVE),
           "ILLUSTRATE_SYSTEM": illustrate.ILLUSTRATE_SYSTEM, "ILLUSTRATE_RULES": illustrate.RULES,
           "PAINT_SYSTEM": paint.PAINT_SYSTEM, "APPEAL_SYSTEM": paint.APPEAL_SYSTEM,
           "PROMPT_VERSION": paint.PROMPT_VERSION, "CLIP_RULES": clips.RULES,
           "CLIP_MOTION": json.dumps(clips.MOTION, sort_keys=True), "MOMENTS_SYSTEM": prove.MOMENTS_SYSTEM}
    # one still and its retry: brief, safety rewrite, the prompt and negative the image seat gets
    got: dict[str, str] = {}
    ctx = _ctx(work, got, _still_reply)
    shot = _shot()
    first = ai_images.generate_ai_candidate(shot, ctx)
    shot.candidates.append(first)
    ai_images.generate_ai_candidate(shot, ctx, problem=CHECK)
    out.update({"sent:brief": got["ai_scene_brief"], "sent:safe": got["ai_prompt_safety"], "sent:image": got["image"],
                "sent:brief_retry": got.get("ai_scene_brief#2", "(kept)"),
                "sent:safe_retry": got["ai_prompt_safety#2"], "sent:image_retry": got["image#2"]})
    # illustration: the pick request and the image prompt of a brief that names a place
    got = {}
    ctx = _ctx(work, got)
    from vidbush.models import ShotType
    shots = [_shot(id="shot_001", index=1, start=0.0, end=6.0),
             _shot(id="shot_002", index=2, start=6.0, end=7.0, duration=1.0, type=ShotType.motion_graphic)]
    illustrate.choose(ShotList(project_id="t", fps=30, width=1920, height=1080, duration=7.0, shots=shots), ctx, 2)
    out["sent:illustrate"] = got["art_illustrations"]
    out["sent:illustration_prompt"] = illustrate.prompt_for(
        "Manhattan island from high above at dawn, ferries crossing the harbour.", "Painted gouache, warm palette.")
    # painted map: the art director request, the appeal request, the version in file names
    got = {}
    ctx = _ctx(work, got)
    payload = MapPayload(center=[41.0, 29.0], zoom=5.0, labels=[MapLabel(text="Bosphorus", lat=41.1, lon=29.1)])
    paint.map_prompt(payload, "The strait divides the city.", ctx)
    paint._appeal(["a.png", "b.png"], "The strait divides the city.", ctx)
    out["sent:map"], out["sent:appeal"] = got["art_map_prompt"], got["art_map_appeal"]
    # motion prompt of a clip
    out["sent:motion_ai"] = clips.motion_prompt("ai_image", "A bus leaves a depot in Ohio", "the last bus left")
    out["sent:motion_map"] = clips.motion_prompt("illustrated_map", "", "")
    out["sent:motion_window"] = clips.motion_prompt("ai_image", "", "In 1955 the last bus left Ohio")
    # map moments of the proving run
    got = {}
    me = SimpleNamespace(ctx=_ctx(work, got), narr=SimpleNamespace(words=[
        SimpleNamespace(text=w, start=float(i), end=float(i + 1)) for i, w in enumerate("The strait is wide.".split())]))
    prove.Prove._moments(me, 2, ("Bosphorus",))
    out["sent:moments"] = got["art_map_moments"]
    return out


@pytest.fixture(autouse=True)
def _restore():
    prompt_set.use("")
    yield
    prompt_set.use("")


def _fable_texts() -> dict[str, str]:
    from vidbush.art import clips, illustrate, paint, prove
    from vidbush.visuals import ai_images
    return {"BRIEF_SYSTEM_FABLE1": ai_images.BRIEF_SYSTEM_FABLE1, "SAFE_SYSTEM_FABLE1": ai_images.SAFE_SYSTEM_FABLE1,
            "house_style_fable1": ai_images.house_style_fable1() + ai_images.house_style_fable1(None, "1920s")
            + ai_images.house_style_fable1(2.39, "1958") + ai_images._PEOPLE_FABLE1,
            "ILLUSTRATE_SYSTEM_FABLE1": illustrate.ILLUSTRATE_SYSTEM_FABLE1, "RULES_FABLE1": illustrate.RULES_FABLE1,
            "PAINT_SYSTEM_FABLE1": paint.PAINT_SYSTEM_FABLE1, "APPEAL_SYSTEM_FABLE1": paint.APPEAL_SYSTEM_FABLE1,
            "CLIP_RULES_FABLE1": clips.RULES_FABLE1, "CLIP_MOTION_FABLE1": " ".join(clips.MOTION_FABLE1.values()),
            "MOMENTS_SYSTEM_FABLE1": prove.MOMENTS_SYSTEM_FABLE1}


def test_empty_setting_sends_the_original_text(tmp_path):
    now = {k: _h(v) for k, v in sent(tmp_path).items()}
    assert now == ORIGINAL


def test_fable1_sends_the_new_text(tmp_path):
    from vidbush.art import clips, illustrate, paint, prove
    from vidbush.visuals import ai_images
    old = sent(tmp_path / "old")
    prompt_set.use("fable1")
    new = sent(tmp_path / "new")
    # the constants of the original set are untouched, every text sent is the new one
    assert {k: v for k, v in new.items() if not k.startswith("sent:")} == \
           {k: v for k, v in old.items() if not k.startswith("sent:")}
    assert all(new[k] != old[k] for k in new if k.startswith("sent:") and k != "sent:motion_map"), \
        [k for k in new if k.startswith("sent:") and new[k] == old[k]]
    assert new["sent:motion_map"].endswith(clips.RULES_FABLE1)
    assert ai_images.BRIEF_SYSTEM_FABLE1 in new["sent:brief"] and ai_images.SAFE_SYSTEM_FABLE1 in new["sent:safe"]
    assert illustrate.ILLUSTRATE_SYSTEM_FABLE1 in new["sent:illustrate"]
    assert paint.PAINT_SYSTEM_FABLE1 in new["sent:map"] and paint.APPEAL_SYSTEM_FABLE1 in new["sent:appeal"]
    assert prove.MOMENTS_SYSTEM_FABLE1 in new["sent:moments"] and "towns and coasts" not in new["sent:moments"]
    assert paint._version() == paint.PROMPT_VERSION + "f1"  # paintings of one set are never reused by the other


def test_fable1_still_carries_the_plan_setting_and_keeps_the_brief_on_a_framing_retry(tmp_path):
    from vidbush.visuals import ai_images
    prompt_set.use("fable1")
    got: dict[str, str] = {}
    ctx = _ctx(tmp_path, got, _still_reply)
    shot = _shot(flags=["setting:United States|1955|winter"])
    first = ai_images.generate_ai_candidate(shot, ctx)
    shot.candidates.append(first)
    # the plan's place, period and season reach the brief as facts, and code writes period and season back
    assert "Setting from the film plan: place United States; period 1955; season winter" in got["ai_scene_brief"]
    assert "Planned picture: rows of empty seats in a bus" in got["ai_scene_brief"]
    assert first.brief["era"] == "1955" and first.brief["season"] == "winter"
    assert "Season: winter. Period: 1955." in first.prompt
    # the style is fixed text after the rewrite, with the look of the period; none of it went to the editor
    style = ai_images.house_style_fable1(2.39, "1955")
    assert style in first.prompt and "muted colour of period film stock" in style
    assert "35mm" not in got["ai_prompt_safety"].split("What you get:")[0] + got["ai_prompt_safety"].split("Prompt:")[-1]
    assert "Clearly showing" not in first.prompt and "Must clearly show" not in first.prompt
    # a framing reject keeps the brief (no second brief call); a subject reject asks a new one
    second = ai_images.generate_ai_candidate(shot, ctx, problem=CHECK)
    assert "ai_scene_brief#2" not in got and second.brief == first.brief
    assert f"Problem: {CHECK}" in got["ai_prompt_safety#2"]
    shot.candidates.append(second)
    ai_images.generate_ai_candidate(shot, ctx, problem="ai_check: subject: a train, not a bus")
    assert "Problem with the last picture: ai_check: subject" in got["ai_scene_brief#2"]


def test_fable1_never_asks_the_image_model_for_a_document_or_an_absent_thing(tmp_path):
    from vidbush.visuals import ai_images
    prompt_set.use("fable1")

    def reply(task: str) -> Any:
        if task == "ai_scene_brief":
            return {"agent": "a clerk", "action": "sorting", "object": "papers", "place": "an office, no trees or "
                    "buildings", "era": "unspecified", "people": [], "moment": "A clerk sorts papers at a desk.",
                    "not_a_still": "a wall map was asked for"}
        return {"prompt": "A clerk sorts papers at a desk beside a tall window.", "removed": []}

    got: dict[str, str] = {}
    shot = _shot(must_show=["a labelled map of the route", "a tall window"], ai_prompt="")
    cand = ai_images.generate_ai_candidate(shot, _ctx(tmp_path, got, reply))
    assert cand.brief["not_a_still"] == "a wall map was asked for"
    assert "map" not in cand.prompt.lower() and "Must keep: a tall window" in got["ai_prompt_safety"]
    assert cand.brief["place"] == "an office" and "no trees" not in cand.prompt
    assert cand.brief["era"] == "" and "Period:" not in cand.prompt  # "unspecified" is no period


def test_brief_parser_takes_replies_with_and_without_the_new_field():
    from vidbush.visuals import ai_images
    base = {"agent": "a bus", "action": "leaving", "object": "a depot", "place": "", "era": "",
            "people": ["Jane Doe"], "moment": "A bus leaves a depot."}
    plain = ai_images._valid_brief(base)
    assert plain is not None and "not_a_still" not in plain and plain["people"] == ["Jane Doe"]
    assert ai_images._valid_brief({**base, "not_a_still": " a poster "})["not_a_still"] == "a poster"
    assert "not_a_still" not in ai_images._valid_brief({**base, "not_a_still": None})
    assert ai_images._valid_brief({**base, "moment": ""}) is None
    # the safety rewrite reply keeps its two shapes
    assert ai_images._answer({"prompt": "x", "removed": ["A"]}) == ("x", ["A"])
    assert ai_images._answer({"prompt": "x"}) == ("x", None) and ai_images._answer("x") == ("x", None)


def test_illustration_parser_takes_places_and_the_prompt_keeps_them(tmp_path):
    from vidbush.art import illustrate
    by_id = {"shot_001": _shot(id="shot_001")}
    pick = {"shot_id": "shot_001", "category": "scale",
            "brief": "A view of Manhattan island from above, Jane Doe on a ferry."}
    assert "places" not in illustrate._validate({"picks": [pick]}, by_id)[0]
    assert illustrate._validate({"picks": [{**pick, "places": ["Manhattan", " "]}]}, by_id)[0]["places"] == ["Manhattan"]
    assert illustrate._validate({"picks": [{**pick, "places": "Manhattan"}]}, by_id)[0].get("places") is None
    old = illustrate.prompt_for(pick["brief"], "Gouache.", None, ["Manhattan"])
    assert "Manhattan" not in old and old.endswith(illustrate.RULES)  # the original set ignores places
    prompt_set.use("fable1")
    new = illustrate.prompt_for(pick["brief"], "Gouache.", None, ["Manhattan"])
    assert "Manhattan island" in new and "Jane Doe" not in new and new.endswith(illustrate.RULES_FABLE1)
    # only shots that can take an illustration are offered
    got: dict[str, str] = {}
    from vidbush.models import ShotList, ShotType
    shots = [_shot(id="shot_001", index=1), _shot(id="shot_002", index=2, type=ShotType.motion_graphic)]
    illustrate.choose(ShotList(project_id="t", fps=30, width=1920, height=1080, duration=7.0, shots=shots),
                      _ctx(tmp_path, got), 1)
    assert '"shot_001"' in got["art_illustrations"] and '"shot_002"' not in got["art_illustrations"]


def test_fable1_motion_prompt_has_one_camera_rule_and_describes_only_the_still():
    from vidbush.art import clips
    prompt_set.use("fable1")
    text = clips.motion_prompt("ai_image", "", "In 1955 the last bus left Ohio")
    assert "The picture shows" not in text and "drift" not in text and "locked off" in text
    assert "The picture shows: A bus leaves a depot" in clips.motion_prompt("ai_image", "A bus leaves a depot")


def test_fable1_review_fixes(tmp_path):
    """Independent check: a century is a period, "no man's land" is a place, a clip is described only by the
    brief of its own still, and no director call is paid for when no shot can take an illustration."""
    from vidbush.art import clips, illustrate
    from vidbush.models import Candidate, ShotList, ShotType, SourceKind
    from vidbush.visuals import ai_images
    assert ai_images._look("early 19th century").startswith("Black and white")
    assert ai_images._look("20th century") == ai_images._look("present day") == "Documentary photograph"
    assert ai_images._ABSENT.sub("", "a muddy no man's land, shell craters, no trees") == \
        "a muddy no man's land, shell craters"
    for text in (ai_images._BAND_FABLE1, ai_images._FULL_FABLE1):
        assert "sky" not in text  # the frame rule holds for a room as well as for open land
    prompt_set.use("fable1")
    sent_video: list[str] = []
    ctx = _ctx(tmp_path, {})

    def video(prompt, still, out, duration, stage):
        sent_video.append(prompt)
        raise RuntimeError("no video seat in a test")

    ctx.seats.video = video
    own, other = tmp_path / "own.png", tmp_path / "map.png"
    own.write_bytes(b"a")
    other.write_bytes(b"b")
    shot = _shot()
    shot.candidates.append(Candidate(id="c1", source=SourceKind.ai_image, media="image", local_path=str(own),
                                     brief={"moment": "A bus leaves a depot."}))
    shot.selected = "c1"
    assert clips.generate(shot, own, "ai_image", ctx, tmp_path / "clips") is None
    assert clips.generate(shot, other, "illustrated_map", ctx, tmp_path / "clips") is None
    assert "The picture shows: A bus leaves a depot." in sent_video[0] and "The picture shows" not in sent_video[1]
    got: dict[str, str] = {}
    shots = [_shot(id="shot_002", index=2, type=ShotType.motion_graphic)]
    illustrate.choose(ShotList(project_id="t", fps=30, width=1920, height=1080, duration=7.0, shots=shots),
                      _ctx(tmp_path, got), 1)
    assert "art_illustrations" not in got


def test_fable1_texts_are_general_and_have_no_em_dash():
    dash = chr(0x2014)
    for name, text in _fable_texts().items():
        assert dash not in text, name
        assert not re.search(r"alaska|dunkirk", text, re.I), name
        assert not re.search(r"\b(CRITICAL|IMPORTANT|NEVER|ALWAYS|MUST)\b", text), name
    from vidbush.art import illustrate, paint
    from vidbush.visuals import ai_images
    for text in (ai_images.BRIEF_SYSTEM_FABLE1, illustrate.ILLUSTRATE_SYSTEM_FABLE1, paint.PAINT_SYSTEM_FABLE1):
        assert len(re.findall(r"\bExample \(", text)) >= 2  # labelled, two subjects, so neither is copied
