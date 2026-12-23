"""A word spelled for the voice is never drawn: {Leel|Lille} is spoken 'Leel' and shown 'Lille'."""
from types import SimpleNamespace

from vidbush.mg.spelling import shown_of, written, written_layout, written_motion
from vidbush.models import LayoutElement, LayoutSpec, MotionSpec, Script

SHOWN = {"Leel": "Lille", "Eeper": "Ypres"}


def test_drawn_texts_are_written_and_anchors_stay_spoken():
    spec = LayoutSpec(kind="route_map", title="The road to Leel", elements=[
        LayoutElement(role="place", text="Leel, France", anchor="Leel"),
        LayoutElement(role="route", text="Leel to Eeper by road", anchor="Eeper")])
    got = written_layout(spec, SHOWN)
    assert got.title == "The road to Lille"
    assert [e.text for e in got.elements] == ["Lille, France", "Lille to Ypres by road"]
    assert [e.anchor for e in got.elements] == ["Leel", "Eeper"]
    assert spec.elements[0].text == "Leel, France"  # the plan itself is not changed


def test_a_pair_left_in_a_label_and_only_whole_words():
    assert written("{Leel|Lille} by night", {}) == "Lille by night"
    assert written("Leelands and LEEL's walls", SHOWN) == "Leelands and Lille's walls"


def test_a_plain_map_payload_is_written_too():
    spec = MotionSpec(kind="map", duration=4, payload={"center": [50, 3], "title": "Leel",
                                                       "markers": [{"lat": 50.6, "lon": 3.1, "label": "Leel"}],
                                                       "art_base": "C:/art/Leel_base.png"})
    p = written_motion(spec, SHOWN).payload
    assert p["markers"][0] == {"lat": 50.6, "lon": 3.1, "label": "Lille"} and p["title"] == "Lille"
    assert p["art_base"] == "C:/art/Leel_base.png"


def test_the_stage_draws_the_written_spelling(tmp_path, monkeypatch):
    from vidbush.mg.layouts import stage
    from vidbush.models import Narration, Shot, ShotList, Word
    seen = []
    monkeypatch.setattr(stage, "make_job", lambda spec, *a, **k: seen.append(spec) or (_ for _ in ()).throw(StopIteration))
    nar = Narration(audio_path="", duration=5, words=[Word(text="Leel", start=0.2, end=0.6)])
    script = Script(title="t", scenes=[], shown=SHOWN)
    from test_layouts_whole import _ctx
    ctx = _ctx(tmp_path, nar)
    ctx.maybe_load = lambda key, model: script if model is Script else nar
    assert shown_of(ctx) == SHOWN and shown_of(SimpleNamespace(maybe_load=lambda *a: None)) == {}
    shot = Shot(id="s1", beat_id="b", start=0, end=5, type="image", intent="x", duration=5,
                layout=LayoutSpec(kind="route_map", elements=[LayoutElement(role="place", text="Leel", anchor="Leel")]))
    try:
        stage.render_shot_layouts(ShotList(project_id="p", duration=5, shots=[shot]), ctx)
    except (StopIteration, RuntimeError):
        pass
    assert seen[0].elements[0].text == "Lille" and seen[0].elements[0].anchor == "Leel"
