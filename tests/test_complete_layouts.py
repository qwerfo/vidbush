"""Layouts planned without pictures get them after the judge, or become a panel that needs none."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from test_classic_rulings import _Log, ai, real, shot
from vidbush.judge import classic_rulings as R
from vidbush.judge import complete_layouts as C
from vidbush.judge import judge as J
from vidbush.judge import ruling_fill as F
from vidbush.models import LayoutElement as El
from vidbush.models import LayoutKind as K
from vidbush.models import LayoutSpec, Shot, ShotList, Word
from vidbush.source.attribution import attribution_lines

FACE = (0.4, 0.2, 0.6, 0.6)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No face anywhere unless a picture's title says so; no word times."""
    monkeypatch.setattr(C, "_faces", lambda c: [([FACE] * c.title.count("face"), 1600, 900)])
    monkeypatch.setattr(J, "narration_words", lambda ctx: [])


def ctx() -> Any:
    return SimpleNamespace(log=_Log(), settings=SimpleNamespace(judge=SimpleNamespace(threshold=70.0)))


def pic(sid: str, n: int, title: str, **kw: Any) -> Any:
    kw.setdefault("url", f"http://x/{sid}/{n}")
    return real(sid, n, n, title=title, **kw)


def laid(s: Shot, kind: K, *els: El, **kw: Any) -> Shot:
    s.layout = LayoutSpec(kind=kind, elements=list(els), **kw)
    return s


def complete(*shots: Shot) -> dict[str, str]:
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=list(shots))
    said = C.complete_layouts(sl, ctx())
    before = sl.model_dump_json()
    assert C.complete_layouts(sl, ctx()) == {} and sl.model_dump_json() == before  # twice changes nothing
    return said


NUMBER = [El(role="number", text="800 ships", anchor="eight hundred ships"), El(role="label", text="In one night", anchor="one night")]


def test_a_number_lies_over_the_shots_own_real_pick():
    s = laid(shot(0, 30.0, 5.0, [pic("shot_000", 1, "Ships at sea")]), K.number_over_footage, *NUMBER)
    assert complete(s) == {}
    assert [(e.role, e.picture) for e in s.layout.elements] == [("background", s.selected), ("number", None), ("label", None)]


@pytest.mark.parametrize("cand", [pic("shot_000", 1, "A face"), ai("shot_000", 1, 1)])
def test_a_number_never_covers_a_face_nor_a_made_picture(cand):
    s = laid(shot(0, 30.0, 5.0, [cand]), K.number_over_footage, *NUMBER)
    assert "fact_tile" in complete(s)[s.id] and "fact_tile" in s.judge_notes
    assert (s.layout.kind, s.layout.presentation) == (K.fact_tile, "panel") and s.selected == cand.id
    assert [(e.role, e.text, e.anchor) for e in s.layout.elements] == [
        ("value", "800 ships", "eight hundred ships"), ("label", "In one night", "one night")]


def test_a_face_is_measured_as_it_fills_the_frame(monkeypatch):
    c = pic("shot_000", 1, "x")
    for box, w, h, large in (((0, 0.4, 0.1, 0.45), 1600, 900, False), ((0, 0.4, 0.1, 0.45), 600, 1200, True), (FACE, 1600, 900, True)):
        monkeypatch.setattr(C, "_faces", lambda c: [([box], w, h)])
        assert C.shows_large_face(c) is large
    monkeypatch.setattr(C, "_faces", lambda c: [])
    assert C.shows_large_face(c)  # nothing could be read: nobody can say that it is clear


SIDES = [El(role="left", text="Tea: 40 cups", anchor="tea"), El(role="right", text="Coffee: 70 cups", anchor="coffee")]


def split_film(*neighbours: Any) -> tuple[Shot, Shot]:
    s = laid(shot(0, 30.0, 6.0, [pic("shot_000", 1, "Tea poured in a cup")]), K.split_comparison, *[e.model_copy() for e in SIDES])
    return s, shot(1, 36.0, 4.0, [pic("shot_001", 9, "A street"), *neighbours])


def test_a_comparison_takes_a_judged_picture_of_each_side_from_the_scene_and_credits_it():
    s, nxt = split_film(pic("shot_001", 2, "Coffee beans", score=60.0), pic("shot_001", 3, "Coffee in a pot"),
                        pic("shot_001", 4, "Coffee and tea", score=95.0))
    assert complete(s, nxt) == {}
    assert [e.picture for e in s.layout.elements] == ["shot_000_local_1", "shot_001_local_3"]  # passed, and only coffee
    credits = "\n".join(attribution_lines(ShotList(project_id="t", duration=40.0, shots=[s, nxt])))
    assert "Coffee in a pot" in credits and "Coffee beans" not in credits


@pytest.mark.parametrize("bad", [dict(score=60.0), dict(reject_reason="watermark"), dict(title="Coffee, AI generated")])
def test_a_comparison_without_a_picture_becomes_two_rows_only_when_both_sides_hold_a_figure(bad):
    s, nxt = split_film(pic("shot_001", 2, bad.pop("title", "Coffee"), **bad))
    complete(s, nxt)
    assert s.layout.kind == K.table and [e.text for e in s.layout.elements] == ["Tea | 40 cups", "Coffee | 70 cups"]
    s, nxt = split_film()
    s.layout.elements[1].text = "Coffee"
    assert "not shown" in complete(s, nxt)[s.id]
    assert s.layout is None and s.selected == "shot_000_local_1" and any(f.startswith(C.REPLACED) for f in s.flags)


def test_a_changed_word_is_a_comparison_and_two_things_are_not():
    assert C._comparable("Blown by hand", "Blown by machine")
    assert not C._comparable("A harbour", "A mountain") and not C._comparable("1900", "2000")


def test_a_portrait_shows_the_named_person_alone_and_large():
    def card(title: str, **kw: Any) -> LayoutSpec:
        s = laid(shot(0, 30.0, 5.0, [pic("shot_000", 1, title, **kw)]), K.name_card,
                 El(role="name", text="Ann Reed", anchor="Ann Reed"), El(role="role", text="Pilot", anchor="pilot"))
        complete(s)
        return s.layout
    full = card("Ann Reed, a face")
    assert [(e.role, e.picture) for e in full.elements][0] == ("portrait", "shot_000_local_1")
    assert card("A face") is None  # the name would stand under somebody else
    for title in ("Ann Reed", "Ann Reed statue, face", "Ann Reed and a friend, face face"):
        panel = card(title)
        assert panel.presentation == "panel" and [e.role for e in panel.elements] == ["name", "role"], title


def test_a_document_needs_a_page_and_a_list_needs_every_picture(monkeypatch):
    def doc(lines: int) -> Shot:
        monkeypatch.setattr("vidbush.mg.layouts.document.ocr_lines", lambda path: [None] * lines)
        s = laid(shot(0, 30.0, 6.0, [pic("shot_000", 1, "A letter")]), K.document_focus, El(role="source", text="The letter", anchor="letter"))
        complete(s)
        return s
    assert doc(20).layout.elements[0].picture == "shot_000_local_1" and doc(2).layout is None
    s, nxt = split_film()
    s.layout = LayoutSpec(kind=K.list_slideshow, elements=[El(role="item", text="Tea"), El(role="item", text="Coffee")])
    assert s.id in complete(s, nxt) and s.layout is None


def test_a_graphic_over_several_shots_is_settled_once_for_all_of_them(monkeypatch):
    monkeypatch.setattr(C, "is_page", lambda c, lay: c.title == "A letter")
    shots = [laid(shot(i, 30.0 + 4 * i, 4.0, [pic(f"shot_00{i}", 1 + i, t)]), K.document_focus, El(role="source", text="Note", anchor="note"),
                  presentation="panel", run="r1") for i, t in enumerate(("A street", "A letter"))]
    complete(*shots)
    assert shots[0].layout is None and shots[1].layout is None


@pytest.mark.parametrize("bare", [False, True])
def test_a_number_over_several_shots_is_a_panel_on_all_of_them_or_on_none(bare):
    shots = [laid(shot(i, 30.0 + 4 * i, 4.0, [pic(f"shot_00{i}", 1 + i, "Ships")]), K.number_over_footage, *NUMBER, run="r1")
             for i in range(2)]
    if bare:
        shots[1].selected, shots[1].candidates = None, []
    complete(*shots)
    assert [s.layout and (s.layout.kind, s.layout.presentation, s.layout.run) for s in shots] == [None if bare else (K.fact_tile, "panel", "r1")] * 2


@pytest.mark.parametrize("title, kept", [("A face: Gunnar Kaasen", False), ("A face: Leonhard Seppala", True), ("A dog sled", True)])
@pytest.mark.parametrize("run", ["", "r1"])
def test_a_name_never_lies_over_the_face_of_somebody_else(title, kept, run):
    card = [El(role="name", text="Leonhard Seppala", anchor="Seppala")]
    shots = [laid(shot(i, 30.0 + 4 * i, 4.0, [pic(f"shot_00{i}", 1 + i, t)]), K.name_card, *card, run=run, presentation=p)
             for i, (t, p) in enumerate((("A dog sled", "panel" if run else "full"), (title, "panel" if run else "full")))]
    complete(*shots)
    assert (shots[1].layout is not None) is kept and (shots[0].layout is not None) is (kept or not run)
    if kept:  # a repair puts somebody else's portrait under the panel
        shots[1].candidates[0].title = "A face: Gunnar Kaasen"
        assert "somebody else" in complete(*shots)[shots[1].id] and shots[1].layout is None


def test_a_page_over_several_shots_is_a_panel_on_all_of_them(monkeypatch):
    monkeypatch.setattr(C, "is_page", lambda c, lay: c.title == "A letter")
    shots = [laid(shot(i, 30.0 + 4 * i, 4.0, [pic(f"shot_00{i}", 1 + i, t)]), K.document_focus, El(role="quote", text="x", anchor="x"),
                  run="r1") for i, t in enumerate(("A letter", "A street", "A field"))]
    complete(*shots)
    assert [(s.layout.presentation, s.layout.elements[0].picture) for s in shots] == [("panel", "shot_000_local_1")] * 3


def words(text: str, start: float, end: float) -> list[Word]:
    toks, n = text.split(), len(text.split())
    return [Word(text=t, start=start + k * (end - start) / n, end=start + (k + 1) * (end - start) / n) for k, t in enumerate(toks)]


def test_an_ai_still_under_a_full_layout_is_not_shown_and_under_a_panel_it_is():
    s = shot(0, 0.0, 6.0, [ai("shot_000", 1, 1)])
    assert "ai_opening" in R.ai_breaks([s], 0)
    laid(s, K.split_comparison, *SIDES)
    assert R.ai_breaks([s], 0) == [] and F.on_screen([s]) == {}
    s.layout = LayoutSpec(kind=K.table, presentation="panel", elements=[El(role="row", text="Tea")])
    assert "ai_opening" in R.ai_breaks([s], 0)


def test_shots_of_one_graphic_are_never_cut_and_show_different_pictures(monkeypatch):
    said = words("the tea and then the coffee came in", 30.0, 38.0)
    monkeypatch.setattr(J, "narration_words", lambda ctx: said)
    table = LayoutSpec(kind=K.table, presentation="panel", run="r1", elements=[El(role="row", text="Tea", anchor="tea"),
                                                                             El(role="row", text="Coffee", anchor="coffee")])
    a, b = (shot(i, 30.0 + 6 * i, 6.0, [pic(f"shot_00{i}", 1, "Harbour", url="http://x/same"),
                                        pic(f"shot_00{i}", 2 + i, f"Pier {i}", score=60.0)]) for i in (0, 1))
    c = shot(2, 42.0, 6.0, [ai("shot_002", 1, 4), pic("shot_002", 5, "Boat", score=46.0)])
    for s in (a, b, c):
        s.layout = table.model_copy(deep=True)
    sl = ShotList(project_id="t", duration=48.0, shots=[a, b, c])
    R.enforce_rulings(sl, ctx())
    assert [(s.start, s.end, s.layout.run) for s in sl.shots] == [(30.0, 36.0, "r1"), (36.0, 42.0, "r1"), (42.0, 48.0, "r1")]
    assert (a.selected, b.selected) == ("shot_000_local_1", "shot_001_local_3")


def test_a_still_is_never_cut_inside_its_graphic():
    said = words("the tea and then the coffee came in", 30.0, 38.0)
    s = laid(shot(0, 30.0, 8.0, [ai("shot_000", 1, 1)]), K.table, El(role="row", text="Coffee", anchor="coffee"), presentation="panel")
    assert not R._overlay_fits(s, 30.0, 34.0, said) and not R._overlay_fits(s, 36.0, 38.0, said)
    s.layout.elements[0].anchor = "tea"
    assert R._overlay_fits(s, 30.0, 34.1, said) and not R._overlay_fits(s, 34.0, 38.0, said)


def test_the_rulings_complete_the_layouts_and_follow_a_changed_pick(monkeypatch):
    """The pick under the number is a repeat: the ruling changes it, and the number lies over the new one."""
    first = shot(0, 30.0, 4.0, [pic("shot_000", 1, "Harbour", url="http://x/same")])
    mid = shot(1, 34.0, 4.0, [pic("shot_001", 2, "Boat")])
    s = laid(shot(2, 38.0, 5.0, [pic("shot_002", 1, "Harbour", url="http://x/same"), pic("shot_002", 3, "Pier", score=75.0)]),
             K.number_over_footage, *NUMBER)
    sl = ShotList(project_id="t", duration=43.0, shots=[first, mid, s])
    R.enforce_rulings(sl, ctx())
    assert s.selected == "shot_002_local_3" and s.layout.elements[0].picture == s.selected
