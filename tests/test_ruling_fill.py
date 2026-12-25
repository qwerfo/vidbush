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


# ---------------------------------------------------------------- one asset at most twice, never the same view

def clip(sid: str, n: int, url: str, start: float = 0.0, **kw: Any):
    c = real(sid, n, 2, media="video", url=url, **kw)
    c.local_path, c.in_point, c.out_point = "clip.mp4", start, start + 4.0
    return c


@pytest.fixture
def ten_seconds(monkeypatch):
    monkeypatch.setattr("vidbush.plan.live._file_s", lambda c: 10.0)


def test_a_clip_shown_again_shows_other_seconds(ten_seconds, monkeypatch):
    out = run([shot(0, 30.0, 4.0, [clip("shot_000", 1, "http://x/a")]),
               shot(1, 200.0, 4.0, [clip("shot_001", 1, "http://x/a")], scene="s2")], [], monkeypatch)
    assert [s.selected_candidate().in_point for s in out] == [0.0, 4.0]
    assert not any(f.startswith(R.GAVE_WAY) for s in out for f in s.flags)


def test_a_still_shown_again_takes_another_framing_and_one_that_has_none_is_refused(monkeypatch):
    def film(width: int):
        a, b = (real(f"shot_00{i}", 1, 1, url="http://x/a", width=width, height=width * 9 // 16) for i in (0, 1))
        spare = real("shot_001", 2, 3, score=60.0, url="http://x/b")
        return run([shot(0, 30.0, 4.0, [a]), shot(1, 200.0, 4.0, [b, spare], scene="s2")], [], monkeypatch)[1]
    wide = film(2400)
    assert wide.selected == "shot_001_local_1" and wide.framing != "full" and wide.selected_candidate().crop
    assert film(900).selected == "shot_001_local_2"  # too small to crop: the same view again is refused


def test_an_asset_is_shown_twice_and_a_third_time_only_when_nothing_else_fits(ten_seconds, monkeypatch):
    def film(*spare: Any):
        shots = [shot(i, 30.0 + 100 * i, 3.0, [clip(f"shot_00{i}", 1, "http://x/a")], scene=f"s{i}", beat=f"b{i}")
                 for i in range(3)]
        shots[2].candidates += spare
        shots.insert(2, shot(7, 150.0, 3.0, [real("shot_007", 1, 4, url="http://x/between")], scene="s7", beat="b7"))
        return run(shots, [], monkeypatch)[3]
    other = film(real("shot_002", 2, 3, score=60.0, url="http://x/b"))
    assert other.selected == "shot_002_local_2"
    alone = film()
    assert alone.selected == "shot_002_local_1" and alone.selected_candidate().in_point == 6.0
    assert f"{R.GAVE_WAY}:repeat_too_often" in alone.flags and "gave way" in alone.judge_notes


@pytest.mark.parametrize("shown_before, takes", [(False, "from the film"), (True, "second still")])
def test_a_still_that_is_too_long_takes_a_new_picture_then_a_second_still_then_a_repeat(shown_before, takes, monkeypatch):
    s = shot(1, 100.0, 7.0, [ai("shot_001", 1, 1, url="http://x/1"), ai("shot_001", 2, 3, url="http://x/2")])
    s.intent, s.must_show = "Fishing boats leaving a harbour at dawn", ["fishing boats", "harbour"]
    boats = far_shot("Fishing boats in a harbour", start=400.0, url="http://x/boats")
    if not shown_before:  # judged, but the film shows another picture there
        boats.candidates.append(real("shot_009", 5, 2, url="http://x/c"))
        boats.selected = boats.candidates[1].id
    out = run([s, boats], say("the boats left the harbour", 100, 107), monkeypatch)
    second = [x for x in out if x.id == "shot_001b"][0].selected_candidate()
    assert ("from_film" in second.flags) == (takes == "from the film") and R.is_ai(second) == (takes == "second still")


def test_a_repeat_planned_in_another_framing_gets_its_window(monkeypatch):
    monkeypatch.setattr(F, "_crop", lambda path, w, h, framing: (0.1, 0.1, 0.68, 0.68) if framing == "tight" else None)
    shots = [shot(0, 30.0, 4.0, [real("shot_000", 1, 1, url="http://x/a")]), shot(1, 130.0, 4.0, [real("shot_001", 1, 1, url="http://x/a")])]
    shots[1].framing = "tight"
    assert F.apply_view(shots, shots[1]) and shots[1].framing == "tight"
    assert shots[1].selected_candidate().crop == [0.1, 0.1, 0.68, 0.68]


def test_a_repair_asks_for_one_new_still_at_most(monkeypatch):
    from vidbush.judge import director_loop as D
    calls = []

    def bad(s, ctx, *a, **k):
        calls.append(s.id)
        s.candidates.append(ai(s.id, 5 + len(calls), 5 + len(calls), score=20.0, reject_reason="wrong_subject"))
        return s.candidates[-1]
    monkeypatch.setattr(D, "add_ai", bad)
    for rules in (["ai_over_4s"], ["repeat_too_often"]):
        calls.clear()
        shots = [shot(1, 100.0, 7.0, [ai("shot_001", 1, 1)])]
        assert "kept" in R.fix(shots, 0, rules, _Ctx(), F.film_of(shots, [])) or rules == ["repeat_too_often"]
        assert len(calls) <= 1 and (calls or rules == ["repeat_too_often"])


def test_a_third_still_in_a_row_that_nothing_replaces_is_broken_up_before_it(monkeypatch):
    stills = [shot(k, 100.0 + 4 * k, 4.0, [ai(f"shot_00{k}", 1, 1 + k, url=f"http://x/{k}")]) for k in range(3)]
    stills[1].candidates.append(real("shot_001", 5, 9))  # only the middle one has a real picture of its own
    monkeypatch.setattr(R, "_borrowed", lambda shots, i, film: None)
    R.fix(stills, 2, R.ai_breaks(stills, 2), _Ctx(), F.film_of(stills, []))
    assert [R.is_ai(s.selected_candidate()) for s in stills] == [True, False, True] and not R.ai_breaks(stills, 2)


def test_a_picture_inside_a_layout_counts_as_shown():
    from vidbush.models import LayoutElement, LayoutSpec
    a = shot(0, 30.0, 4.0, [real("shot_000", 1, 1, url="http://x/own")])
    a.layout = LayoutSpec(kind=LayoutKind.split_comparison, elements=[LayoutElement(role="left", picture="shot_001_local_2")])
    b = shot(1, 60.0, 4.0, [real("shot_001", 1, 3, url="http://x/b"), real("shot_001", 2, 4, url="http://x/left")])
    from vidbush.judge.director_loop import asset_key
    between = shot(2, 34.0, 26.0, [real("shot_002", 1, 2, url="http://x/c")])
    assert R.repeat_break([a, between, b], 2, asset_key(b.candidates[1])) == "repeat_within_60s"


def test_a_repair_that_cuts_and_joins_the_same_shot_comes_to_an_end(monkeypatch):
    shots = [shot(0, 30.0, 6.0, [real("shot_000", 1, 1)]), shot(1, 36.0, 4.0, [real("shot_001", 1, 2)])]
    calls = []

    def fix(shots, i, rules, ctx, film):
        calls.append(i)
        shots.insert(i, shots[i].model_copy()) if len(calls) % 2 else shots.pop(i)
        return "again"
    monkeypatch.setattr(R, "fix", fix)
    monkeypatch.setattr(R, "ai_breaks", lambda shots, i: [])
    monkeypatch.setattr(R, "repeat_rules", lambda shots, i: ["repeat_too_often"] if i == 0 else [])
    assert R._repairs(shots, _Ctx(), F.Film()) and len(calls) < 10
