"""route_map and document_focus: phrase finding on a page, what makes them incomplete, route cue timing."""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from vidbush.mg.layouts.base import LayoutJob, PictureRef
from vidbush.mg.layouts.document import DocumentFocus, find_phrase, mark_form, ocr_lines, read_progress
from vidbush.mg.layouts.routemap import RouteMap, parse_route, route_window, split_place
from vidbush.mg.layouts.timing import Cue
from vidbush.mg.textdraw import font
from vidbush.models import LayoutElement, LayoutSpec

PAGE_LINES = ["THE DAILY RECORD", "Congress voted today that the", "territory shall become a state",
              "after years of patient waiting.", "Dated August 2nd, 1939"]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    img = Image.new("RGB", (1400, 900), (236, 230, 214))
    d = ImageDraw.Draw(img)
    f = font("Medium", 54)
    for k, line in enumerate(PAGE_LINES):
        d.text((90, 80 + k * 140), line, fill=(30, 26, 22), font=f)
    path = tmp_path_factory.mktemp("doc") / "page.png"
    img.save(path)
    try:
        if not ocr_lines(str(path)):
            pytest.skip("OCR engine read nothing")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"OCR engine unavailable: {e}")
    return str(path)


def test_phrase_found_across_two_lines(page):
    hit = find_phrase(ocr_lines(page), "voted today that the territory shall become a state")
    assert hit is not None and hit["ratio"] > 0.85
    assert len(hit["lines"]) == 2
    assert len(hit["words"]) >= 8
    xs = [b[0] for b in hit["words"]]
    assert xs[0] < xs[3]  # words run left to right on the first line


def test_phrase_absent_is_none(page):
    assert find_phrase(ocr_lines(page), "Texas no longer largest") is None


def _doc_job(path: str, source: str, quote: str) -> LayoutJob:
    spec = LayoutSpec(kind="document_focus", elements=[
        LayoutElement(role="document", picture="p"), LayoutElement(role="quote", text=quote, anchor=quote),
        LayoutElement(role="source", text="The Daily Record")])
    cues = [Cue(0, 0.0, 0.0, 0.0, False), Cue(1, 1.75, 2.0, 3.5, True), Cue(2, 0.0, 0.0, 0.0, False)]
    job = LayoutJob(spec=spec, cues=cues, duration=5.0, width=640, height=360)
    job.pictures[0] = PictureRef(path, "image", source=source)
    return job


def test_a_quote_that_is_not_on_the_page_is_never_marked(page):
    for quote in ("Texas no longer largest", "territory shall not become a state", "Dated August 3rd, 1939"):
        job = _doc_job(page, "wikimedia", quote)
        comp = DocumentFocus(job, 640, 360)
        assert job.missing == [] and comp.targets == [] and comp.colour  # the page for its look, nothing highlighted
        assert any("not legible" in n for n in job.notes)
        comp.render(60)


def test_a_quoted_passage_is_lifted_out_readable_and_highlighted_on_its_own_lines(page):
    from vidbush.mg.house import MIN_LABEL_PX
    job = _doc_job(page, "wikimedia", "voted today that the territory shall become a state after years")
    job.width, job.height = 1920, 1080
    comp = DocumentFocus(job, 1920, 1080)
    tg = comp.targets[0]
    card = tg.card
    assert card.lh >= MIN_LABEL_PX and card.w <= 0.9 * 1920 and card.h <= 0.65 * 1080  # readable, the page round it
    assert tg.t0 >= 0.4 and tg.t1 <= tg.start  # the page is seen first, the view is there as the words come
    x, y = int(card.at[0] - card.w / 2), int(card.at[1] - card.h / 2)
    before, done = comp.render(int(tg.t1 * 30)).astype(int), comp.render(int((tg.end + 0.5) * 30)).astype(int)
    lit = (before[..., 2] - done[..., 2] > 40)[y:y + card.h, x:x + card.w]  # the highlighter takes the blue out
    rows = [card.quads[k][:, 1].mean() for k in (0, 5, 10)]
    assert all(lit[int(r)].mean() > 0.1 for r in rows)
    assert not lit[:, :int(card.quads[0][0, 0]) - 8][: int(rows[0]) + 10].any()  # "Congress" before the quote stays plain


def test_focus_when_phrase_present(page):
    job = _doc_job(page, "wikimedia", "territory shall become a state")
    comp = DocumentFocus(job, 1280, 720)
    assert job.missing == []
    assert [t.form for t in comp.targets] == ["highlight"]
    comp.render(10), comp.render(100)


def test_no_document_is_incomplete(page):
    job = _doc_job(page, "wikimedia", "territory shall become a state")
    job.pictures.clear()  # a generated picture never reaches job.pictures (make_job refuses it)
    DocumentFocus(job, 640, 360)
    assert any("no real document" in m for m in job.missing)  # never the quotation alone


def test_read_progress_follows_words():
    times = [(1.0, 1.4), (1.5, 1.9), (2.0, 2.4), (2.5, 2.9)]
    assert read_progress(0.5, times) == 0
    assert read_progress(1.95, times) == pytest.approx(0.5)
    assert read_progress(2.2, times) == pytest.approx(0.625)
    assert read_progress(9.0, times) == 1


def test_parse_route_and_place():
    assert parse_route("Nenana to Nome by trail") == ("Nenana", "Nome", "trail")
    assert parse_route("Santa Monica to Jacksonville") == ("Santa Monica", "Jacksonville", "")
    assert parse_route("Nome") is None
    assert split_place("Santa Monica, California") == ("Santa Monica", "California")


def test_route_window_between_place_words():
    a, b = Cue(0, 0.75, 1.0, 1.4, True), Cue(1, 3.75, 4.0, 4.4, True)
    own = Cue(2, 0.75, 1.0, 4.4, True)
    assert route_window(a, b, own) == (1.0, 4.0)
    assert route_window(None, None, own) == (1.0, 4.4)  # places not separate elements: the route's own span
    assert route_window(a, Cue(1, 0.8, 1.05, 1.2, True), own) == (1.0, 1.5)  # at least 0.5 s


def test_route_map_cues_and_trail_fallback():
    spec = LayoutSpec(kind="route_map", elements=[
        LayoutElement(role="place", text="Nenana", anchor="Nenana"),
        LayoutElement(role="place", text="Nome", anchor="Nome"),
        LayoutElement(role="route", text="Nenana to Nome by trail", anchor="Nenana"),
        LayoutElement(role="distance", text="674 miles", anchor="six hundred seventy-four miles")])
    cues = [Cue(0, 1.75, 2.0, 2.5, True), Cue(1, 5.75, 6.0, 6.3, True), Cue(2, 1.75, 2.0, 2.5, True),
            Cue(3, 4.0, 4.25, 5.5, True)]
    job = LayoutJob(spec=spec, cues=cues, duration=7.0)
    comp = RouteMap(job, 652, 432, True)
    m = {mk.label: mk for mk in comp.map.p.markers}
    assert m["Nenana"].appear_at == 1.75 and m["Nome"].appear_at == 5.75
    r = comp.map.p.routes[0]
    assert (r.reveal_start, r.reveal_end) == (2.0, 6.0)
    assert r.dashed and r.label == "674 miles"
    assert any("great circle" in n for n in job.notes)
    assert comp.route_chip_cues[0] is cues[3]
    assert RouteMap.panel_share(spec) == (0.42, 0.49)
    # chips are at the type floor even in a small panel
    assert all(s.h >= 34 for s in comp.map.marker_pills if s is not None)
    frame = comp.render(0)
    assert frame.shape == (432, 652, 3)


def test_unresolved_place_dropped():
    spec = LayoutSpec(kind="route_map", elements=[
        LayoutElement(role="place", text="Nome", anchor="Nome"),
        LayoutElement(role="place", text="Qwxzyville", anchor="Qwxzyville")])
    job = LayoutJob(spec=spec, cues=[Cue(0, 0.5, 0.75, 1.0, True), Cue(1, 1.5, 1.75, 2.0, True)], duration=3.0)
    comp = RouteMap(job, 640, 360, True)
    assert [mk.label for mk in comp.map.p.markers] == ["Nome"]
    assert any("Qwxzyville" in m and "did not resolve" in m for m in job.missing)  # the stage drops the map


def _marks_job(path: str, purpose=None, presentation=None) -> LayoutJob:
    spec = LayoutSpec(kind="document_focus", purpose=purpose, presentation=presentation, elements=[
        LayoutElement(role="document", picture="p"),
        LayoutElement(role="mark", text="August 2nd, 1939", anchor="in August"),
        LayoutElement(role="mark", text="territory shall become a state", anchor="become a state"),
        LayoutElement(role="source", text="The Daily Record, 1939")])
    cues = [Cue(0, 0.0, 0.0, 0.0, False), Cue(1, 1.0, 1.25, 1.7, True), Cue(2, 3.25, 3.5, 4.4, True),
            Cue(3, 1.0, 1.0, 1.0, False)]
    job = LayoutJob(spec=spec, cues=cues, duration=6.0)
    job.pictures[0] = PictureRef(path, "image", source="wikimedia")
    return job


def test_mark_forms():
    assert mark_form("August 2nd, 1939", 3, 1) == "ring"
    assert mark_form("signature Albert Einstein", 2, 1) == "ring"
    assert mark_form("64-20", 2, 1) == "ring"
    assert mark_form("Texas", 1, 1) == "underline"
    assert mark_form("extremely powerful bombs of a new type", 7, 1) == "highlight"
    assert mark_form("a long passage over three lines of type", 8, 3) == "block"


def test_two_marks_in_spoken_order(page):
    comp = DocumentFocus(_marks_job(page), 1920, 1080)
    a, b = comp.targets
    assert (a.form, b.form) == ("ring", "highlight")
    assert a.start == 1.25 and b.start == 3.5  # each mark starts on its own first word
    assert a.t1 <= a.start and b.t0 >= a.t1 and b.t1 <= b.start  # the camera is there as each word comes
    drawn = []
    for f in ("_ring", "_highlight", "_underline", "_block"):
        setattr(comp, f, lambda *args, _f=f: drawn.append(_f))
    for t, want in ((1.2, []), (2.0, ["_ring"]), (3.45, ["_ring"]), (3.8, ["_ring", "_highlight"])):
        drawn.clear()
        comp.render(int(round(t * comp.fps)))
        assert drawn == want, (t, drawn)


def test_camera_never_still(page):
    comp = DocumentFocus(_marks_job(page), 1920, 1080)
    views = [comp.camera(t) for t in (0.0, 0.2, 2.5, 2.7, 5.5, 5.9)]
    for (s1, c1), (s2, c2) in zip(views[::2], views[1::2]):
        assert s1 != s2 or (c1 != c2).any()


def test_period_has_no_marks(page):
    job = _marks_job(page, purpose="period")
    comp = DocumentFocus(job, 1920, 1080)
    assert comp.targets == [] and job.missing == []
    assert any("period" in n for n in job.notes)


def test_a_page_cut_to_its_panel_shows_its_head(page):
    comp = DocumentFocus(_marks_job(page, purpose="period"), 700, 480, True)
    assert comp.s0 * comp.img.shape[0] > comp.vh + 5  # the page is taller than the panel
    assert comp.camera(0.0)[1][1] == pytest.approx(comp.vh / 2 / comp.s0)


def test_small_panel_is_look_only(page):
    job = _marks_job(page, presentation="panel")
    comp = DocumentFocus(job, 240, 160, True)
    assert comp.targets == [] and not comp.fits()
    assert any("look only" in n for n in job.notes)
    w, h = DocumentFocus.panel_share(LayoutSpec(kind="document_focus", elements=[
        LayoutElement(role="document", picture=page), LayoutElement(role="mark", text="territory shall become a state")]))
    assert 0.29 <= w <= 0.5 and 0.35 <= h <= 0.6
    big = DocumentFocus(_marks_job(page, presentation="panel"), int(w * 1920), int(h * 1080), True)
    assert big.fits() and len(big.targets) == 2
    assert all(t.lh * t.s >= 34 for t in big.targets)  # marked type at the floor on screen


def test_a_state_postal_code_qualifies_a_place():
    from vidbush.mg.layouts.routemap import split_place
    assert split_place("Santa Monica, CA") == ("Santa Monica", "California")
    assert split_place("Paris, France") == ("Paris", "France")


def test_a_homonym_resolves_to_the_one_near_the_maps_other_places():
    from vidbush.mg import geo
    from vidbush.mg.layouts.routemap import resolve
    d = geo.lookup("Dunkirk")
    hit = resolve("Dover", near=[(d.lat, d.lon)])
    assert hit.country == "United Kingdom"  # not Dover, Delaware, on a Dunkirk map


def test_a_place_on_a_map_resolves_near_the_maps_other_places():
    spec = LayoutSpec(kind="route_map", elements=[
        LayoutElement(role="place", text="Dunkirk", anchor="Dunkirk"),
        LayoutElement(role="place", text="Dover", anchor="Dover")])
    job = LayoutJob(spec=spec, cues=[Cue(0, 0.5, 0.75, 1.0, True), Cue(1, 1.5, 1.75, 2.0, True)], duration=3.0)
    comp = RouteMap(job, 640, 360, True)
    dover = next(mk for mk in comp.map.p.markers if mk.label == "Dover")
    assert 50 < dover.lat < 52 and 0 < dover.lon < 2  # Dover, Kent, not Dover, Delaware


def test_a_place_outside_its_named_state_is_unresolved_and_an_area_is_shaded_and_framed():
    """'Barrow, Alaska' has no Alaska entry: the Illinois homonym is a wrong dot, so the map is incomplete (the
    stage drops it). 'Texas' is an area: it is shaded and framed whole, never one dot on blank land."""
    from vidbush.mg.layouts.routemap import resolve
    assert resolve("Barrow", "Alaska") is None
    assert resolve("Barrow").state == "Illinois"  # unqualified, the homonym stays
    spec = LayoutSpec(kind="route_map", elements=[LayoutElement(role="place", text="Barrow, Alaska", anchor="Barrow")])
    job = LayoutJob(spec=spec, cues=[Cue(0, 0.5, 0.75, 1.0, True)], duration=3.0)
    RouteMap(job, 640, 360, False)
    assert any("Barrow, Alaska" in m and "did not resolve" in m for m in job.missing)
    spec = LayoutSpec(kind="route_map", elements=[LayoutElement(role="place", text="Texas", anchor="Texas")])
    job = LayoutJob(spec=spec, cues=[Cue(0, 0.5, 0.75, 1.0, True)], duration=3.0)
    comp = RouteMap(job, 640, 360, False)
    assert not job.missing and comp.map.p.shaded_regions == ["Texas"]
    assert comp.map.p.zoom_end < 6  # the whole state in view, not the 0.8 degree point zoom
    # a classic map inset is checked the same way before it renders
    from vidbush.mg.renderer import unresolved_map
    from vidbush.models import MotionSpec
    ok = MotionSpec(kind="map", duration=4.0, payload={"center": [40, -100], "shaded_regions": ["Texas", "Alaska"]})
    assert unresolved_map(ok) == ""
    assert "Atlantis" in unresolved_map(ok.model_copy(update={"payload": {"center": [0, 0], "shaded_regions": ["Atlantis"]}}))
    assert unresolved_map(ok.model_copy(update={"payload": {"center": [0, 0], "title": "Nowhere"}})) != ""


def test_the_source_label_never_covers_the_page_it_names(page):
    job = _marks_job(page)
    job.width, job.height = 1920, 1080
    comp = DocumentFocus(job, 1920, 1080)
    assert comp.targets and comp.src is not None
    _, _, _, y, _ = comp.src
    assert comp.foot <= y  # the page ends above the label's strip, however far the view goes in


def test_a_docking_page_opens_in_its_own_shape():
    from types import SimpleNamespace
    from vidbush.mg.layouts.base import FrameProfile
    from vidbush.mg.layouts.panel import large_rect
    job = SimpleNamespace(frame=FrameProfile(letterbox=False), width=1920, height=1080)
    _, _, w, h = large_rect(job, False, (400, 600))
    assert abs(w / h - 400 / 600) < 0.01 and large_rect(job, False)[2] > 1.5 * w
