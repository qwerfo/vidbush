"""What an AI still that breaks a ruling becomes (judge/ruling_fill.py), on the classic planner path."""
from __future__ import annotations

from typing import Any

import pytest

from test_classic_rulings import _Ctx, ai, real, shot
from test_judge_director import img
from vidbush.judge import classic_rulings as R
from vidbush.judge import judge as J
from vidbush.judge import ruling_fill as F
from vidbush.models import LayoutKind, MotionKind, MotionSpec, Shot, ShotList, ShotType, SourceKind, Word


def say(text: str, start: float, end: float) -> list[Word]:
    toks = text.split()
    step = (end - start) / len(toks)
    return [Word(text=t, start=start + k * step, end=start + (k + 1) * step) for k, t in enumerate(toks)]


def run(shots: list[Shot], words: list[Word], monkeypatch) -> list[Shot]:
    monkeypatch.setattr(J, "narration_words", lambda ctx: words)
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=shots)
    R.enforce_rulings(sl, _Ctx())
    assert all(s.type == ShotType.motion_graphic or s.selected_candidate() is not None for s in sl.shots)  # no empty shot
    return sl.shots


def picture(sid: str, n: int, title: str, **kw: Any):
    c = real(sid, n, n, title=title, **kw)
    return c


def far_shot(title: str, reason: str = "", start: float = 200.0, **kw: Any) -> Shot:
    """A shot of another scene, over a minute away, whose picture the film may use again."""
    c = picture("shot_009", 4, title, **kw)
    c.judge_reason = reason or title
    return shot(9, start, 4.0, [c], scene="s9", beat="b9")


def test_a_long_still_is_split_and_the_other_real_candidate_of_the_shot_takes_the_rest(monkeypatch):
    own = real("shot_000", 2, 2, score=50.0)
    own.reject_reason = "wrong_subject"
    out = run([shot(0, 30.0, 7.0, [ai("shot_000", 1, 1), own])], [], monkeypatch)
    assert [s.id for s in out] == ["shot_000", "shot_000b"]
    assert out[0].duration == 4.0 and out[1].selected == own.id and out[1].end == 37.0


def test_a_named_person_still_takes_a_film_picture_of_the_same_subject(monkeypatch):
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1, brief={"people": ["Ann Reed"]})])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    out = run([s, far_shot("Fishing boats in a harbour")], say("the boats left the harbour", 30, 34), monkeypatch)
    assert out[0].selected_candidate().title == "Fishing boats in a harbour" and "from_film" in out[0].selected_candidate().flags


@pytest.mark.parametrize("title, kw", [
    ("Ai generated, fishing boats, harbour", {}),  # a generated picture filed as stock
    ("Fishing boats in a harbour", {"score": 20.0}),  # junk by its verdict
    ("Fishing boats in a harbour", {"reject_reason": "watermark"}),
    ("Portrait of John Smith, fishing boats, harbour", {}),  # a portrait stands only for the person it names
    ("Driving on empty: how far can you drive with low fuel, boats and a harbour", {}),  # chance words of a long title
])
def test_pictures_that_never_stand_in(title, kw, monkeypatch):
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1, brief={"people": ["Ann Reed"]})])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    out = run([s, far_shot(title, **kw)], say("the boats left the harbour", 30, 34), monkeypatch)
    assert R.is_ai(out[0].selected_candidate()) and any(f.startswith(R.KEPT_FLAG) for f in out[0].flags)


def test_a_picture_shown_within_a_minute_is_not_used_again(monkeypatch):
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1, brief={"people": ["Ann Reed"]})])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    out = run([s, far_shot("Fishing boats in a harbour", start=60.0)], say("the boats left", 30, 34), monkeypatch)
    assert R.is_ai(out[0].selected_candidate())


def test_summer_pictures_never_stand_in_a_winter_scene():
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = "A river valley under snow", ["river", "valley"]
    film = F.film_of([far_shot("River valley", "A lush green river valley in summer")], say("deep snow lay there", 30, 34))
    assert F.fit(film, s, next(iter(film.assets.values())), 30.0, 34.0) == 0.0


def test_a_colour_clip_of_people_from_a_video_site_never_stands_for_1940():
    c = picture("shot_009", 4, "Soldiers on a beach", source=SourceKind.youtube, description="1940")
    a = F.Asset(c, shot(9, 0, 4, [c]), set(), 1940, False, text="Soldiers on a beach", staged=None)
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1)])
    s.intent = "Soldiers on a beach, 1940"
    assert F._colourful(c) and not F.period_ok(s, a)
    a2 = F.Asset(c.model_copy(update={"source": SourceKind.archive}), a.donor, set(), 1940, False, text=a.text)
    assert F.period_ok(s, a2)


def test_a_counted_number_becomes_a_number_over_a_film_picture_never_the_sentence(monkeypatch):
    s = shot(0, 30.0, 6.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    words = say("Around eight hundred small vessels took part that day in the end", 30, 36)
    out = run([s, far_shot("Fishing boats in a harbour")], words, monkeypatch)
    assert out[0].layout.kind == LayoutKind.number_over_footage
    assert [e.text for e in out[0].layout.elements if e.text] == ["800 SMALL VESSELS"]
    assert out[0].layout.elements[0].picture == out[0].selected


def test_words_with_nothing_to_lay_out_make_no_layout(monkeypatch):
    s = shot(0, 30.0, 6.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    out = run([s, far_shot("Fishing boats in a harbour")], say("It was an astonishing thing to see", 30, 36), monkeypatch)
    assert all(x.layout is None for x in out)


@pytest.mark.parametrize("start_at, dur, kept", [(3.4, 6.0, True), (4.5, 6.0, False)])
def test_an_overlay_is_shown_whole_for_3_s_or_not_at_all(start_at, dur, kept, monkeypatch):
    s = shot(0, 30.0, dur, [real("shot_000", 1, 1)], typ=ShotType.image_overlay)
    s.overlay = MotionSpec(kind=MotionKind.callout, duration=dur, background="transparent", start_at=start_at,
                           payload={"title": "11,800 lakes"})
    out = run([s], [], monkeypatch)[0]
    assert (out.overlay is not None) == kept
    if kept:
        assert out.duration - out.overlay.start_at == pytest.approx(3.0)


def test_a_far_place_takes_a_picture_of_the_subject_before_one_of_nothing(monkeypatch):
    """The words are in a far city: a dog team from the film's own country serves a shot about a dog; a still life
    that shares only a word of the furniture never does."""
    from vidbush.judge import ruling_fill as F
    dogs = real("shot_001", 1, 1)
    dogs.title, dogs.judge_reason = "Sled dogs in Lapland", "A team of dogs runs across snow."
    glass = real("shot_002", 2, 2)
    glass.title, glass.judge_reason = "Glass bottles", "Empty bottles on a table."
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 0)])
    s.intent = "The dog in a glass case in a museum gallery"
    donors = [shot(1, 200.0, 4.0, [dogs]), shot(2, 300.0, 4.0, [glass])]
    film = F.film_of([s, *donors])
    monkeypatch.setattr(F, "far_places", lambda film, said: {"cleveland"})
    a = {x.cand.title: x for x in film.assets.values()}
    assert F.fit(film, s, a["Sled dogs in Lapland"], 30.0, 34.0, last=True) > 0
    assert F.fit(film, s, a["Glass bottles"], 30.0, 34.0, last=True) == 0
    monkeypatch.setattr(F, "far_places", lambda film, said: set())
    assert F.fit(film, s, a["Sled dogs in Lapland"], 30.0, 34.0, last=True) == 0  # at home the usual checks stand


def test_a_weak_picture_of_its_own_gives_way_to_a_usable_one_of_the_film(monkeypatch):
    weak = real("shot_000", 2, 2, score=38.0)
    weak.reject_reason = "wrong_subject"
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1, brief={"people": ["Ann Reed"]}), weak])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    said = say("the boats left the harbour", 30, 34)
    out = run([s.model_copy(deep=True), far_shot("Fishing boats in a harbour")], said, monkeypatch)
    assert out[0].selected_candidate().title == "Fishing boats in a harbour"
    assert run([s], said, monkeypatch)[0].selected == weak.id  # nothing better in the film


@pytest.mark.parametrize("title, reason, score, taken", [
    ("Mountain range and glacier", "a wide landscape", 35.0, True),  # the setting, not the moment: a low score
    ("Mountain range and glacier", "a wide landscape", 25.0, False),  # junk stays junk
    ("Mountain valley", "a lush green valley in summer", 60.0, False),  # another season
    ("Portrait of John Smith", "a portrait", 60.0, False)])
def test_a_still_that_would_break_a_ruling_ends_on_a_picture_of_the_setting(title, reason, score, taken, monkeypatch):
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1, brief={"people": ["Ann Reed"]})])
    s.intent, s.must_show = "Ann Reed reads the telegram", ["telegram"]
    out = run([s, far_shot(title, reason, score=score)], say("the telegram came through deep snow", 30, 34), monkeypatch)
    assert R.is_ai(out[0].selected_candidate()) is not taken


@pytest.mark.parametrize("title, intent, ok", [
    ("The 2020 census just started in Snow Bay", "A mountain rescue in 1925", False),
    ("Snow Bay and its mountains", "A mountain rescue in 1925", True),
    ("The 2020 census just started in Snow Bay", "Snow Bay today", True),
])
def test_a_landscape_whose_record_names_a_later_year_never_stands_in_an_old_scene(title, intent, ok):
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = intent, []
    film = F.film_of([far_shot(title, "Aerial view of a snowy mountain coast")], [])
    a = next(iter(film.assets.values()))
    assert a.timeless and F.period_ok(s, a) is ok


def test_a_number_takes_no_unit_from_another_count_in_its_sentence():
    from vidbush.shots.ideas import extract_numbers
    got = [(m.value, m.unit) for m in extract_numbers("20 mushers and 150 dogs set out at about 50 below.")]
    assert got == [(20.0, "mushers"), (150.0, "dogs"), (50.0, "")]


@pytest.mark.parametrize("score, title", [(5.0, "Fishing boats in a harbour"), (35.0, "own")])
def test_a_real_picture_judged_as_junk_gives_way_to_a_fitting_one_of_the_film(score, title, monkeypatch):
    s = shot(0, 30.0, 4.0, [real("shot_000", 1, 1, score=score, title="own")])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    out = run([s, far_shot("Fishing boats in a harbour")], say("the boats left the harbour", 30, 34), monkeypatch)
    assert out[0].selected_candidate().title == title


def test_a_green_picture_never_stands_in_winter_nor_a_black_one_anywhere(tmp_path):
    from PIL import Image
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = "A river valley under snow", ["river", "valley"]
    for name, rgb, winter, summer in (("green", (70, 120, 50), False, True), ("black", (8, 4, 6), False, False),
                                      ("white", (225, 230, 240), True, True)):
        Image.new("RGB", (64, 36), rgb).save(tmp_path / f"{name}.png")
        c = far_shot("River valley", "A wide river valley")
        c.candidates[0].local_path = str(tmp_path / f"{name}.png")
        for words, ok in (("deep snow lay in the river valley", winter), ("they walked the river valley", summer)):
            s.intent = words
            film = F.film_of([c], say(words, 30, 34))
            assert (F.film_pick(film, [s], s, 30.0, 34.0) is not None) is ok, (name, words)


def test_a_picture_that_names_another_state_is_known_to_be_there():
    film = F.film_of([far_shot("Visit Maine: rocky coast at sunrise", "A rocky coast")], say("the river froze", 30, 34))
    assert "maine" in next(iter(film.assets.values())).places


@pytest.mark.parametrize("score, kept", [(38.0, False), (60.0, True)])
def test_an_ai_still_that_failed_the_judge_gives_way_to_a_picture_of_the_film(score, kept, monkeypatch):
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1, score=score)])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    out = run([s, far_shot("Fishing boats in a harbour")], say("the boats left the harbour", 30, 34), monkeypatch)
    assert R.is_ai(out[0].selected_candidate()) is kept


def test_one_word_of_a_name_is_no_place():
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = "Photo of a fullback at the Pro Football Hall of Fame", ["fullback"]
    film = F.film_of([far_shot("Stuffed dog, Visitor Hall Display", "A stuffed dog in a museum hall")], say("he ran the ball", 30, 34))
    assert F.fit(film, s, next(iter(film.assets.values())), 30.0, 34.0) == 0.0


def test_an_undated_picture_of_people_or_things_never_stands_in_an_old_scene():
    s = shot(0, 30.0, 4.0, [ai("shot_000", 1, 1)])
    s.intent, s.must_show = "A crowd waits", []
    for title, ok in (("Football field in the snow", False), ("Snowy mountain range", True)):
        a = next(iter(F.film_of([far_shot(title, title)], []).assets.values()))
        assert F.period_ok(s, a, [1925]) is ok, title


@pytest.mark.parametrize("text, grid", [
    ("Blow its box up to match the rest and you'd need nine of those boxes as", True),
    ("Then the men came back and nine of those men were never seen again there", False),  # a part, not a ratio
    ("Alaska is large and in the end you'd need nine of those boxes to cover it", False),  # the box was never named
])
def test_a_spoken_size_ratio_is_drawn_as_tiles_and_stays_3_s(text, grid, monkeypatch):
    s = shot(0, 30.0, 5.0, [real("shot_000", 1, 1, score=10.0)])
    nxt = shot(1, 35.0, 6.0, [real("shot_001", 2, 2, score=80.0)])
    words = say(text, 30, 35)
    out = run([s, nxt], words, monkeypatch)
    assert (out[0].layout is not None and out[0].layout.kind == LayoutKind.size_grid) == grid
    if grid:
        said = next(w.start for w in words if w.text == "nine")
        assert [e.text for e in out[0].layout.elements] == ["1 box", "9 boxes"]
        assert out[0].layout.elements[0].anchor == "Blow its box"  # on screen from the first word, else the stage drops it
        assert out[0].end == pytest.approx(said + 3.0, abs=0.01) and out[1].start == out[0].end
