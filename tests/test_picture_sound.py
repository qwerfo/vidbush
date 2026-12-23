"""Sound matched to the picture: the matcher, the beds, the event effects, the guards and the planned mix."""
from __future__ import annotations

from typing import Any

from vidbush.audio import picture_plan as pp, picture_sound as ps, sound_plan as sp
from vidbush.audio.library import Sound
from vidbush.models import Candidate, Narration, Shot, ShotList, Word


def snd(sid: str, key: str, name: str, depicts: str, suits: str = "", category: str = "bed", **kw: Any) -> Sound:
    where = {"place": key} if category == "bed" else {"effect": key}
    return Sound(id=sid, file=f"{sid}.wav", category=category, name=name, depicts=depicts, suits=suits, seconds=30,
                 loudness_lufs=-30.0, **where, **kw)


WIND = snd("wind", "snow_wind", "Snow and ice, cold wind", "cold steady wind over snow and ice", "snow wind scenes",
           prompt="A wide snowfield in winter. A cold steady wind moving over snow and ice.")
SHIP = snd("ship", "ship_engine", "Ship engine under way", "Heard from the deck of a steamship. The low engine of the "
           "ship and water along the hull. No music, no speech.", "ships and steamers under way at sea")
CROWD = snd("crowd", "crowd", "Crowd cheering outdoors", "A large crowd cheering and clapping in a square",
            "celebrations and parades with a crowd")
ROAD = snd("road", "road", "Cars passing on a distant highway", "Heard outdoors. Cars passing on a highway. Set in the "
           "present day, small-town America.", "roadsides beside a highway")
OFFICE = snd("office", "interior_quiet", "Private office, chair creak", "Heard inside an office. A chair creaking.",
             "private offices with the door closed")
BEDS = [WIND, SHIP, CROWD, ROAD, OFFICE]


def cand(shows: str = "", title: str = "", media: str = "video", source: str = "archive", **kw: Any) -> Candidate:
    """shows is what the judge said it saw."""
    return Candidate(id="c", source=source, media=media, title=title, judge_reason=shows, score=80, **kw)


def shot(i: int, start: float, end: float, c: Candidate | None, scene: str = "s1", kind: str = "footage",
         **kw: Any) -> Shot:
    return Shot(id=f"shot_{i:03d}", beat_id="b1", scene_id=scene, start=start, end=end, duration=end - start,
                type=kind, intent=kw.pop("intent", "a picture"), candidates=[c] if c else [],
                selected=c.id if c else None, **kw)


def said(text: str, start: float, end: float) -> list[Word]:
    ws = text.split()
    step = (end - start) / len(ws)
    return [Word(text=w, start=start + i * step, end=start + (i + 0.8) * step) for i, w in enumerate(ws)]


def heard(c: Candidate, spoken: str = "") -> list[str]:
    v = ps.view_of(shot(1, 0, 10, c), said(spoken, 0, 10) if spoken else [])
    return [f.sound.id for f in ps.fits(v, BEDS, ps.subjects(BEDS))]


# ---------------------------------------------------------------- the matcher


def test_the_picture_is_matched_with_what_a_sound_depicts() -> None:
    assert heard(cand("A dog team crosses a snowfield")) == ["wind"]
    assert heard(cand("Large steamer, engines running, under way")) == ["ship"]
    assert heard(cand("Crowds cheering on the quay")) == ["crowd"]
    assert heard(cand("Windows of an empty building")) == []  # window is not wind
    assert heard(cand("A man at a door")) == []  # the door is only a detail of the office sound
    assert heard(cand("The parade, no crowd in view")) == []  # what the judge says is missing is not shown


def test_spoken_words_never_bring_in_a_sound_the_picture_does_not_show() -> None:
    assert heard(cand("A hospital nurse holds a vial"), "the crowd cheering as the ship came in") == []


def test_a_video_title_is_weaker_than_what_the_judge_saw() -> None:
    title = cand("", title="Life in Alaska: snow")
    assert heard(title) == [] and heard(title, "then came the snow") == ["wind"]  # the voice supports it
    assert heard(cand("A street with cars on the highway", title="Alaska snow and ice")) == ["road", "wind"]
    assert heard(cand("", title="Sailors in the snow", media="image")) == ["wind"]  # a photograph's own title


def test_refused_made_and_paper_pictures_show_nothing_to_hear() -> None:
    assert heard(cand("A snowfield", reject_reason="wrong_subject")) == []
    assert heard(cand("A snowfield", source="ai_image", media="image")) == []
    assert heard(cand("Newspaper front page about snow and ice")) == []
    assert heard(cand("Painting of a ship in the snow")) == []
    card = shot(1, 0, 5, cand("A snowfield"), kind="motion_graphic")
    assert ps.view_of(card, []).why_not == "a full frame graphic"


def test_a_word_said_by_every_sound_counts_for_little() -> None:
    w = ps.subjects(BEDS + [snd("x", "gale", "Gale", "wind"), snd("y", "field", "Field", "wind over a field")])
    assert w["wind"]["snow"] > 1.5 * w["wind"]["wind"]


# ---------------------------------------------------------------- beds and guards


def plan(shots: list[Shot], words: list[Word] = [], sounds: list[Sound] = BEDS) -> tuple[list[Any], list[Any]]:
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=shots)
    nar = Narration(audio_path="x", duration=sl.duration, words=words)
    return pp.plan_beds(pp.scene_views(sl, nar), sounds)


def spans(beds: list[Any]) -> list[tuple[str, float, float]]:
    return [(b.sound.id, b.start, b.end) for b in beds]


def test_a_snowfield_scene_shares_one_bed_across_its_cuts_and_meets_the_next() -> None:
    beds, _ = plan([shot(1, 0, 4, cand("A dog team crosses a snowfield")),
                    shot(2, 4, 7, cand("Portrait of a musher")),  # nothing to hear: the setting holds through it
                    shot(3, 7, 11, cand("Snow drifts against a cabin")), shot(4, 11, 15, cand("Sea ice to the horizon")),
                    shot(5, 15, 25, cand("A ship under way"))])
    assert spans(beds) == [("wind", 0.0, 15.0), ("ship", 15.0, 25.0)]
    assert beds[0].shots == ["shot_001", "shot_003", "shot_004"] and "snowfield" in beds[0].reason


def test_a_setting_shown_for_a_moment_gets_no_bed() -> None:
    beds, skipped = plan([shot(1, 0, 4, cand("A snowfield")), shot(2, 4, 20, cand("A clerk writes in a ledger"))])
    assert beds == [] and "flicker" in skipped[0]["why"]


def test_a_quiet_scene_gets_nothing() -> None:
    assert plan([shot(1, 0, 9, cand("A clerk writes in a ledger")), shot(2, 9, 20, cand("A child looks up"))]) == ([], [])


def test_a_sound_younger_than_the_picture_is_refused() -> None:
    street = "A road with carriages beside the highway"
    assert spans(plan([shot(1, 0, 10, cand(street, date="2015"))])[0]) == [("road", 0.0, 10.0)]
    for old in (cand(street, date="1890"), cand(street, title="Archival view")):
        beds, skipped = plan([shot(1, 0, 10, old)])
        assert beds == [] and "was not heard in" in skipped[0]["why"]
    told, _ = plan([shot(1, 0, 10, cand(street))], said("in eighteen ninety the road was mud", 0, 9))
    assert told == []  # the story's year counts as well


def test_at_a_loss_only_neutral_air_may_play() -> None:
    words = said("they buried forty men that winter", 0, 9)
    assert plan([shot(1, 0, 10, cand("Crowds cheering on the quay"))], words)[0] == []
    assert plan([shot(1, 0, 10, cand("A ship under way"))], words)[0] == []
    assert spans(plan([shot(1, 0, 10, cand("A snowfield"))], words)[0]) == [("wind", 0.0, 10.0)]
    # a crowd's bed never reaches into the shot where the loss is told
    beds, _ = plan([shot(1, 0, 10, cand("Crowds cheering")), shot(2, 10, 12, cand("A letter lies open")),
                    shot(3, 12, 30, cand("Crowds cheering"))], said("then the telegram: every man had drowned", 26, 30))
    assert spans(beds) == [("crowd", 0.0, 10.0)]


def test_a_sound_never_contradicts_the_season_hour_or_side_of_the_door() -> None:
    river = snd("river", "river", "River with insects", "A river flowing past. Insects by day.", "riverbanks")
    for shows, heard_ in (("A river between hills", True), ("A frozen river", False), ("The river at night", False)):
        assert bool(plan([shot(1, 0, 10, cand(shows))], sounds=[river, SHIP])[0]) is heard_
    assert plan([shot(1, 0, 10, cand("Interior of an ice storage room"))])[0] == []
    assert plan([shot(1, 0, 10, cand("Exterior of an office"))])[0] == []


# ---------------------------------------------------------------- single effects

BELL = snd("bell", "bell", "Church bell ringing once", "A church bell ringing, one stroke", "church towers", "effect")
JET = snd("jet", "jet", "Jet passing", "A jet passing low", "airfields with a jet passing", "effect")


def events(shots: list[Shot], words: list[Word] = [], purpose: str = "", **kw: Any) -> tuple[list[Any], list[Any]]:
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=shots)
    nar = Narration(audio_path="x", duration=sl.duration, words=words)
    scenes = [sp.SceneInfo("s1", 0, sl.duration, purpose, "act")]
    return pp.plan_events(pp.scene_views(sl, nar), [BELL, JET], words, kw.get("quiets", []), scenes, kw.get("taken", []))


def test_an_event_effect_needs_the_event_in_the_picture_and_is_rare() -> None:
    ring = cand("The church bell is ringing over the square")
    words = said("and on that morning the whole town woke", 0, 4) + said("to the news", 5, 9)
    got, skipped = events([shot(1, 0, 10, ring), shot(2, 10, 20, cand("A church with a white tower")),
                           shot(3, 20, 30, ring), shot(4, 100, 110, ring)], words)
    assert [(e.sound.id, e.shots) for e in got] == [("bell", ["shot_001"])]
    assert got[0].start == words[7].end  # in the pause between the two phrases, not on a word
    assert [s["shot_id"] for s in skipped] == ["shot_003", "shot_004"]  # too soon, then already played
    assert events([shot(1, 0, 10, cand("", title="Church bell ringing"))])[0] == []  # a title only


def test_no_event_effect_at_a_loss_in_a_quiet_beside_a_graphic_or_before_its_time() -> None:
    ring = [shot(1, 0, 10, cand("The church bell is ringing"))]
    assert events(ring)[0]
    assert "loss" in events(ring, said("the dead were carried home", 0, 9))[1][0]["why"]
    assert "loss" in events(ring, purpose="Mourn the crew")[1][0]["why"]
    assert "quiet" in events(ring, quiets=[sp.QuietSpan(1.0, 4.0, "s1")])[1][0]["why"]
    assert "graphic" in events(ring, taken=[1.0])[1][0]["why"]
    jet = events([shot(1, 0, 10, cand("A jet passing over the field", date="1925"))])[1]
    assert jet and "not heard in 1925" in jet[0]["why"]
