"""Adam's on-screen rulings on the classic planner path: the final check of the selected shot list
(judge/classic_rulings.py), the judge-side rules in director_loop, the prompts and the video cover crop."""
from __future__ import annotations

from typing import Any, Optional

from test_judge_director import cand, ctx, img  # noqa: F401  fixtures
from vidbush.judge import ai_checks
from vidbush.judge import classic_rulings as R
from vidbush.judge import director_loop as dl
from vidbush.judge import judge as J
from vidbush.models import Candidate, Shot, ShotList, ShotType, SourceKind
from vidbush.render import ffmpeg_cmds as fc
from vidbush.render import segment
from vidbush.shots import ideas as I
from vidbush.shots import seat


class _Log:
    def __init__(self) -> None:
        self.warnings: list[str] = []

    def info(self, msg: str, **kw: Any) -> None:
        pass

    def warn(self, msg: str, **kw: Any) -> None:
        self.warnings.append(msg)


class _Ctx:
    def __init__(self) -> None:
        self.log = _Log()


def real(sid: str, n: int, image: int, score: float = 80.0, **kw: Any) -> Candidate:
    return cand(sid, n, image, score=score, judge_reason="fits", **kw)


def ai(sid: str, n: int, image: int, score: float = 85.0, **kw: Any) -> Candidate:
    return cand(sid, n, image, id=f"{sid}_ai_image_{n}", source=SourceKind.ai_image, licence="AI generated",
                score=score, **kw)


def shot(i: int, start: float, dur: float, cands: list[Candidate], typ: ShotType = ShotType.image,
         scene: str = "s1", beat: str = "b1") -> Shot:
    s = Shot(id=f"shot_{i:03d}", index=i, beat_id=beat, scene_id=scene, start=start, end=start + dur,
             duration=dur, type=typ, intent="A harbour at dawn", candidates=cands)
    s.selected = cands[0].id
    dl.sync_type(s)
    return s


def run(shots: list[Shot]) -> tuple[list[Shot], _Ctx, list[str]]:
    c = _Ctx()
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=shots)
    notes = R.enforce_rulings(sl, c)
    return sl.shots, c, notes


# ---------------------------------------------------------------- AI stills (ruling c)

def test_ai_still_in_the_opening_takes_the_shots_own_real_picture():
    s = shot(0, 0.0, 3.0, [ai("shot_000", 1, 1), real("shot_000", 2, 2, score=60.0)])
    out, _, _ = run([s])
    assert out[0].selected == "shot_000_local_2" and out[0].type == ShotType.image
    assert "ruling:ai_opening:real" in out[0].flags


def test_a_third_ai_still_in_a_row_is_covered_by_the_next_real_picture_started_early():
    shots = [shot(0, 30.0, 3.0, [ai("shot_000", 1, 1)]), shot(1, 33.0, 3.0, [ai("shot_001", 1, 2)]),
             shot(2, 36.0, 3.0, [ai("shot_002", 1, 3)]), shot(3, 39.0, 3.0, [real("shot_003", 1, 4)])]
    out, _, _ = run(shots)
    assert [s.id for s in out] == ["shot_000", "shot_001", "shot_003"]
    assert out[2].start == 36.0 and out[2].duration == 6.0 and "started_early_over:shot_002" in out[2].flags
    assert [s.index for s in out] == [0, 1, 2]


def test_an_ai_still_over_4_s_keeps_its_last_4_s_while_the_previous_picture_holds():
    prev = shot(0, 20.0, 3.0, [real("shot_000", 1, 1)])
    long_ai = shot(1, 23.0, 8.0, [ai("shot_001", 1, 2)])
    nxt = shot(2, 31.0, 3.0, [real("shot_002", 1, 3)], scene="s2")  # another scene never holds over
    out, _, _ = run([prev, long_ai, nxt])
    assert out[0].end == 27.0 and out[0].duration == 7.0
    assert out[1].start == 27.0 and out[1].duration == 4.0 and "ruling:ai_over_4s:trimmed" in out[1].flags


def test_an_ai_still_of_a_named_real_person_is_replaced_by_the_previous_picture_held():
    prev = shot(0, 40.0, 3.0, [real("shot_000", 1, 1)])
    person = shot(1, 43.0, 3.0, [ai("shot_001", 1, 2, brief={"people": ["Leonhard Seppala"]})])
    out, _, notes = run([prev, person])
    assert len(out) == 1 and out[0].end == 46.0 and "held_over:shot_001" in out[0].flags
    assert "shot_001: fill_order; shot_000 holds over it" in notes


def test_an_ai_still_or_a_weak_real_picture_gives_way_to_a_fitting_neighbour_inside_the_hold_limit():
    def film(second: Candidate, dur: float = 3.0, first: float = 80.0) -> list[Shot]:
        return run([shot(0, 40.0, 3.0, [real("shot_000", 1, 1, score=first)]), shot(1, 43.0, dur, [second])])[0]
    assert [s.id for s in film(ai("shot_001", 1, 2))] == ["shot_000"]
    assert [s.id for s in film(real("shot_001", 1, 2, score=54.0))] == ["shot_000"]
    assert len(film(real("shot_001", 1, 2, score=70.0))) == 2, "a fitting picture stays"
    assert len(film(ai("shot_001", 1, 2), dur=4.0, first=54.0)) == 2, "a loose neighbour is no better than the still"
    assert len(film(real("shot_001", 1, 2, score=54.0), dur=4.5)) == 2, "over 7 s in all: the loose picture stays"


def test_a_long_still_with_no_real_picture_shares_its_time_with_another_take():
    takes = [ai("shot_000", 1, 1), ai("shot_000", 2, 2, score=75.0)]
    out, _, notes = run([shot(0, 40.0, 6.0, takes)])
    assert [(s.selected, s.duration) for s in out] == [("shot_000_ai_image_1", 3.0), ("shot_000_ai_image_2", 3.0)]
    assert not any(R.ai_breaks(out, i) for i in range(2)) and "ruling:ai_over_4s:second_still" in out[1].flags
    out, _, _ = run([shot(0, 30.0, 3.0, [ai("shot_000", 1, 3)]), shot(1, 33.0, 6.0, takes)])
    assert len(out) == 2 and "ruling_kept:ai_over_4s" in out[1].flags, "never a third still in a row"


def test_a_document_subject_never_keeps_an_ai_still():
    s = shot(0, 40.0, 3.0, [ai("shot_000", 1, 1), real("shot_000", 2, 2, score=55.0)])
    s.intent = "The front page headline of the Nome Nugget newspaper"
    out, _, _ = run([s])
    assert out[0].selected == "shot_000_local_2"


def test_a_ruling_with_nothing_to_cover_the_shot_keeps_the_pick_flagged_never_blank():
    s = shot(0, 0.0, 3.0, [ai("shot_000", 1, 1)])
    out, c, _ = run([s])
    assert out[0].selected == "shot_000_ai_image_1" and "ruling_kept:ai_opening" in out[0].flags
    assert c.log.warnings


def test_a_third_ai_still_with_no_neighbour_takes_a_loosely_related_real_picture_never_a_captioned_one():
    shots = [shot(0, 30.0, 3.0, [ai("shot_000", 1, 1)]), shot(1, 33.0, 3.0, [ai("shot_001", 1, 2)]),
             shot(2, 36.0, 3.0, [ai("shot_002", 1, 3),
                                 real("shot_002", 2, 4, score=30.0, reject_reason="burned_in_captions"),
                                 real("shot_002", 3, 5, score=35.0, reject_reason="wrong_subject"),
                                 real("shot_002", 5, 7, score=8.0, reject_reason="wrong_subject"),
                                 real("shot_002", 4, 6, score=40.0, reject_reason="wrong_subject",
                                      flags=["anachronism"])])]
    out, c, _ = run(shots)
    assert out[2].selected == "shot_002_local_3" and "ruling:ai_run_over_two:loose_real" in out[2].flags
    assert not c.log.warnings
    out[2].candidates[2].score = 8.0  # nothing the judge saw any relation in: the AI still is kept, flagged
    out[2].selected = "shot_002_ai_image_1"
    out2, c2, _ = run(out)
    assert out2[2].selected == "shot_002_ai_image_1" and c2.log.warnings


def test_ai_still_named_person_is_refused_at_generation_and_not_retried(ctx, monkeypatch):
    from vidbush.visuals import ai_images
    takes: list[int] = []

    def gen(shot: Shot, c: Any, prompt: Optional[str] = None, problem: str = "", reuse: bool = True) -> Candidate:
        takes.append(1)
        return ai(shot.id, len(takes), 1, score=None, brief={"people": ["Leonhard Seppala"]})

    monkeypatch.setattr(ai_images, "generate_ai_candidate", gen)
    monkeypatch.setattr(dl, "_prefilter_and_score", lambda pairs, c, workers=1: [
        setattr(x, "score", 90.0) for _, x in pairs])
    monkeypatch.setattr(ai_checks, "check_still", lambda s, x, c: {})
    s = shot(0, 40.0, 3.0, [real("shot_000", 1, 2)])
    got = dl.add_ai(s, ctx)
    assert takes == [1] and dl.NAMED_PERSON_REJECT in (got.reject_reason or "")
    assert not dl._shippable(got, s)


def test_no_ai_still_is_generated_in_the_opening(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(dl, "add_ai", lambda s, c: calls.append(s.id))
    early = shot(0, 5.0, 3.0, [real("shot_000", 1, 1, score=20.0)])
    later = shot(1, 20.0, 3.0, [real("shot_001", 1, 2, score=20.0)])
    assert dl._try_ai(early, _Ctx()) is False and calls == []
    dl._try_ai(later, _Ctx())
    assert calls == ["shot_001"]


# ---------------------------------------------------------------- repeats (ruling e)

def test_a_third_consecutive_shot_of_one_asset_is_held_over_by_the_second():
    shots = [shot(i, 50.0 + 3 * i, 3.0, [real(f"shot_{i:03d}", 1, 1)]) for i in range(3)]
    out, _, notes = run(shots)
    assert len(out) == 2 and out[1].end == 59.0 and "repeat_run" in notes[0]


def test_an_asset_again_within_a_minute_takes_the_shots_other_picture():
    shots = [shot(0, 0.0, 5.0, [real("shot_000", 1, 1)]), shot(1, 5.0, 5.0, [real("shot_001", 1, 2)]),
             shot(2, 20.0, 5.0, [real("shot_002", 1, 1, score=90.0), real("shot_002", 2, 3, score=70.0)])]
    out, _, _ = run(shots)
    assert out[2].selected == "shot_002_local_2" and "ruling:repeat_within_60s:real" in out[2].flags


def test_a_repeat_is_not_repaired_into_a_run_of_ai_stills(monkeypatch):
    """AI, repeat, AI, AI: the shot's own AI take or a new still would make four in a row, checked before it is paid."""
    made: list[str] = []
    monkeypatch.setattr(dl, "add_ai", lambda s, c: made.append(s.id))
    shots = [shot(0, 30.0, 3.0, [real("shot_000", 1, 1)]), shot(1, 33.0, 3.0, [ai("shot_001", 1, 2)]),
             shot(2, 36.0, 3.0, [real("shot_002", 1, 1), ai("shot_002", 9, 5)]),
             shot(3, 39.0, 3.0, [ai("shot_003", 1, 3)]), shot(4, 42.0, 3.0, [ai("shot_004", 1, 4)])]
    assert R.repeat_break(shots, 2) and not any(R.ai_breaks(shots, i) for i in range(5))
    out, _, _ = run(shots)
    assert not any("ai_run_over_two" in R.ai_breaks(out, i) for i in range(len(out))) and made == []


def test_a_judge_outage_is_not_swallowed_by_the_repeat_repair(monkeypatch):
    def down(*a: Any, **k: Any) -> None:
        raise J.JudgeOutage("all providers failed for judge")

    monkeypatch.setattr(dl, "add_ai", down)
    with pytest.raises(J.JudgeOutage):
        R._new_still([shot(0, 30.0, 3.0, [real("shot_000", 1, 1)])], 0, "repeat_run", R.F.Film(), _Ctx())


def test_selection_never_picks_an_asset_shown_within_a_minute_or_a_third_time_in_a_row():
    u = dl._Usage()
    x = real("shot_000", 1, 1)
    u.add(x, 0.0, "s1", 0, 5.0)
    assert not u.repeats(x, shot(1, 5.0, 5.0, [x]))  # a second view in a row is allowed
    assert u.repeats(x, shot(2, 20.0, 5.0, [x]))  # again 15 s later
    assert not u.repeats(x, shot(9, 80.0, 5.0, [x]))  # a minute later
    u.add(x, 5.0, "s1", 1, 10.0)
    assert u.repeats(x, shot(2, 10.0, 5.0, [x]))  # a third in a row
    assert u.banned(x, "s1", shot(2, 10.0, 5.0, [x])) and not u.banned(x, "s1")


# ---------------------------------------------------------------- prompts (rulings c, d, f, g)

def test_classic_prompts_carry_fit_by_situation_season_and_the_opening():
    assert "Fit means the situation, not a shared noun" in J.JUDGE_SYSTEM
    assert "feature film" in J.JUDGE_SYSTEM and "scale model" in J.JUDGE_SYSTEM  # a dramatization is not history
    assert "season" not in J.JUDGE_SYSTEM.split("Fit means")[0]  # a wrong season is never waved through
    assert "season" in ai_checks.QUESTIONS["setting"]
    assert any("first 60 seconds" in r and "no AI still in the first 15 seconds" in r for r in seat.DIRECTOR_RULES)
    assert I.READ_MIN_S >= 3.0


# ---------------------------------------------------------------- video cover crop faces (ruling e)

def test_video_cover_crop_moves_to_keep_a_face_whole(monkeypatch):
    from vidbush.mg.layouts import placement
    c = cand("shot_000", 1, 1, media="video")
    monkeypatch.setattr(placement, "faces_of", lambda p: ((0.85, 0.3, 0.95, 0.5),))
    at = segment.video_cover_at(c, 2.4, 16 / 9)
    assert at is not None and at[0] > 0.5
    cw = (16 / 9) / 2.4
    x = at[0] * (1 - cw)
    assert x <= 0.85 and x + cw >= 0.95 - 1e-3  # the face box is inside the window
    assert f"(iw-ow)*{at[0]:.4f}" in fc.cover_scale(1920, 1080, at)


def test_video_cover_crop_is_centred_without_faces_and_none_when_faces_cannot_fit(monkeypatch):
    from vidbush.mg.layouts import placement
    c = cand("shot_000", 1, 1, media="video")
    monkeypatch.setattr(placement, "faces_of", lambda p: ())
    assert segment.video_cover_at(c, 2.4, 16 / 9) == (0.5, 0.5)
    assert fc.cover_scale(1920, 1080) == fc.cover_scale(1920, 1080, (0.5, 0.5))
    monkeypatch.setattr(placement, "faces_of", lambda p: ((0.0, 0.3, 0.1, 0.5), (0.9, 0.3, 1.0, 0.5)))
    assert segment.video_cover_at(c, 2.4, 16 / 9) is None


# ---------------------------------------------------------------- on-screen text (ruling A)

import pytest  # noqa: E402

from vidbush.mg import builders as B  # noqa: E402


@pytest.mark.parametrize("text,kind", [
    ("Shallow water, no deep berths", "clause"), ("Risk of bombing at the wall", "clause"),
    ("Time was the real cargo", "clause"), ("East Mole, nearly a mile long", "clause"),
    ("May 24, 1940", "number"), ("34,657 to 45,000 MEN", "number"), ("About 239,000 via the mole", "number"),
    ("Guns and vehicles left behind", "label"), ("Dover Castle, Kent", "name"),
    ("Vice-Admiral Bertram Ramsay", "name")])
def test_screen_text_kind(text: str, kind: str) -> None:
    assert I.screen_text_kind(text) == kind


def _texted(spec: Any, c: Candidate, typ: ShotType = ShotType.image_overlay) -> Shot:
    s = Shot(id="shot_001", beat_id="b1", scene_id="s1", start=0.0, end=5.0, duration=5.0, type=typ,
             intent="x", candidates=[c], overlay=spec, overlay_path="mg.mov")
    s.selected = c.id
    return s


@pytest.mark.parametrize("text", ["Shallow water, no deep berths", "Time was the real cargo"])
def test_clause_text_dropped_and_shot_plays_plain(text: str) -> None:
    s = _texted(B.callout_spec(text), real("shot_001", 0, 0, title="Soldiers wading out at Dunkirk"))
    notes = R.text_ruling(ShotList(project_id="t", duration=5.0, shots=[s]))
    assert notes and s.overlay is None and s.overlay_path == "" and s.type == ShotType.image
    assert "text_dropped:clause" in s.flags
    assert seat.validate_idea({"beat_id": "b1", "family": "footage", "intent": "x", "overlay": {
        "kind": "callout", "payload": {"title": text}}}, {"b1"}, None).overlay is None


@pytest.mark.parametrize("text", ["May 24, 1940", "Guns and vehicles left behind"])
def test_numbers_dates_and_short_labels_stay(text: str) -> None:
    s = _texted(B.callout_spec(text), real("shot_001", 0, 0, title="Abandoned guns and vehicles"))
    assert R.text_ruling(ShotList(project_id="t", duration=5.0, shots=[s])) == [] and s.overlay is not None


@pytest.mark.parametrize("text,title,why", [
    ("Largest US national park", "Geyser, old-faithful, yellowstone", "label_not_shown"),
    ("Real Manhattan: 1.6 million people", "Lighthouse on a rocky coast", "label_not_shown"),
    ("Largest US national park", "Wrangell St Elias National Park", ""),
    ("47,300 mi vs 24,900 mi", "Sunrise over a plain", "")])
def test_a_label_leaves_a_picture_that_shows_none_of_it(text: str, title: str, why: str) -> None:
    assert R.text_break(_texted(B.callout_spec(text), real("shot_001", 0, 0, title=title))) == why


def test_name_stays_only_when_the_picture_names_it() -> None:
    # a video's own title and description describe the whole video; the judge said Ramsay is not in the clip
    clip = cand("shot_001", 0, 0, score=80.0, media="video", title="Ramsay and the Dunkirk tunnels",
                description="Vice Admiral Bertram Ramsay in tunnels under Dover Castle",
                judge_reason="Beach scenes of troops, but none shows Ramsay, naval uniform, or desk maps.")
    s = _texted(B.lower_third_spec("Vice-Admiral Bertram Ramsay", "Flag Officer, Dover"), clip,
                ShotType.footage_overlay)
    assert R.text_break(s) == "name_not_shown"
    crowd = cand("shot_001", 0, 0, score=80.0, title="Crowd in a street", judge_reason="Crowd footage, no castle in view")
    assert R.text_break(_texted(B.callout_spec("Dover Castle, Kent"), crowd)) == "name_not_shown"
    castle = real("shot_001", 0, 0, title="Dover Castle from the harbour, 1940")
    assert R.text_break(_texted(B.callout_spec("Dover Castle, Kent"), castle)) == ""
    portrait = cand("shot_001", 0, 0, score=80.0, title="Portrait", judge_reason="A portrait of Admiral Ramsay at his desk")
    assert R.text_break(_texted(B.lower_third_spec("Vice-Admiral Bertram Ramsay", "Flag Officer, Dover"),
                                portrait)) == ""
    still = ai("shot_001", 0, 0, title="Dover Castle")  # an AI still shows no real place
    assert R.text_break(_texted(B.callout_spec("Dover Castle, Kent"), still, ShotType.ai_image)) == "name_not_shown"


def test_review_cases_names_negations_roles_and_the_qa_flag() -> None:
    assert I.screen_text_kind("Will Rogers") == "name" and I.screen_text_kind("Was this the end") == "clause"
    # the judge's negation ends at its comma: what it then says it sees still counts
    seen = cand("shot_001", 0, 0, score=80.0, title="Harbour", judge_reason="no captions, Dover Castle above the harbour")
    assert R.text_break(_texted(B.callout_spec("Dover Castle, Kent"), seen)) == ""
    # a lower third's subtitle is a role: a long role never drops the named person
    portrait = cand("shot_001", 0, 0, score=80.0, title="Portrait", judge_reason="A portrait of Admiral Ramsay")
    spec = B.lower_third_spec("Vice-Admiral Bertram Ramsay", "Flag Officer commanding the Dover naval station")
    assert R.text_break(_texted(spec, portrait)) == ""
    s = _texted(B.callout_spec("Time was the real cargo"), real("shot_001", 0, 0))
    R.text_ruling(ShotList(project_id="t", duration=5.0, shots=[s]))
    from vidbush.judge import qa
    assert "text_dropped" in qa._shot_flags(s, None, 70.0)
