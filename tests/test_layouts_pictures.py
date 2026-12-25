"""Picture layout kinds: nothing before its cue, split sides fill on their own word, missing pictures drop them."""
import numpy as np
import pytest
from PIL import Image

from vidbush.mg.layouts import comp_class
from vidbush.mg.layouts.base import FrameProfile, LayoutJob, PictureRef
from vidbush.mg.layouts.pictures import NameCard
from vidbush.mg.layouts.timing import Cue
from vidbush.models import LayoutElement, LayoutKind, LayoutSpec

W, H = 480, 270
PROFILES = [FrameProfile(letterbox=True, captions=True), FrameProfile(letterbox=False, captions=False)]


def _pic(tmp_path, name, color):
    p = tmp_path / f"{name}.png"
    img = np.zeros((300, 450, 3), np.uint8)
    img[:] = color
    img[100:200, 150:300] = 255 - np.array(color, np.uint8)
    Image.fromarray(img).save(p)
    return PictureRef(str(p), "image", source="wikimedia")


def _job(kind, elements, appears, pictures, frame, dur=3.0):
    spec = LayoutSpec(kind=kind, elements=[LayoutElement(**e) for e in elements])
    cues = [Cue(i, a, a + 0.25, a + 0.6, True) for i, a in enumerate(appears)]
    return LayoutJob(spec=spec, cues=cues, duration=dur, width=W, height=H, fps=10, frame=frame, pictures=pictures)


def _cases(tmp_path):
    a, b, c = _pic(tmp_path, "a", (200, 40, 40)), _pic(tmp_path, "b", (40, 200, 40)), _pic(tmp_path, "c", (40, 40, 200))
    return {
        LayoutKind.split_comparison: ([dict(role="left", text="Alaska"), dict(role="right", text="Fort Worth")],
                                      [1.0, 2.0], {0: a, 1: b}),
        LayoutKind.name_card: ([dict(role="portrait"), dict(role="name", text="Leonhard Seppala"),
                                dict(role="role", text="Musher, Nome")], [1.0, 1.0, 1.4], {0: a}),
        LayoutKind.list_slideshow: ([dict(role="item", text="Bush plane"), dict(role="item", text="Snowmobile"),
                                     dict(role="item", text="Dog sled")], [1.0, 1.5, 2.0], {0: a, 1: b, 2: c}),
        LayoutKind.date_title: ([dict(role="background"), dict(role="date", text="January 2020"),
                                 dict(role="label", text="Toksook Bay")], [1.0, 1.0, 1.8], {0: a}),
        LayoutKind.size_grid: ([dict(role="one", text="1 box"), dict(role="many", text="9 boxes")], [1.0, 2.0], {}),
        LayoutKind.equals_card: ([dict(role="left", text="240 miles"), dict(role="right", text="about 1 inch")],
                                 [1.0, 2.0], {}),
    }


@pytest.mark.parametrize("frame", PROFILES)
def test_nothing_drawn_before_first_cue(tmp_path, frame):
    for kind, (els, appears, pics) in _cases(tmp_path).items():
        comp = comp_class(kind)(_job(kind, els, appears, pics, frame), W, H, False)
        before = comp.render(9)  # t = 0.9 s, first cue appears at 1.0 s
        assert np.array_equal(before, comp.canvas(9)), kind
        assert not np.array_equal(comp.render(25), comp.canvas(25)), kind  # and something shows later
        comp.close()


@pytest.mark.parametrize("frame", PROFILES)
def test_split_right_half_empty_until_its_cue(tmp_path, frame):
    els, appears, pics = _cases(tmp_path)[LayoutKind.split_comparison]
    comp = comp_class(LayoutKind.split_comparison)(_job(LayoutKind.split_comparison, els, appears, pics, frame), W, H)
    right = slice(W // 2 + 4, W)
    f = comp.render(19)  # t = 1.9: left shown, right not yet (appears at 2.0)
    assert not np.array_equal(f[:, : W // 2], comp.canvas(19)[:, : W // 2])
    assert np.array_equal(f[:, right], comp.canvas(19)[:, right])
    assert not np.array_equal(comp.render(28)[:, right], comp.canvas(28)[:, right])


def test_name_card_without_real_portrait_is_incomplete(tmp_path):
    """A name goes on screen only beside a real picture of that person: no card, no lower third."""
    els = [dict(role="portrait", picture="x"), dict(role="name", text="Lizzie"), dict(role="role", text="Elder")]
    real = _pic(tmp_path, "p", (90, 90, 90))
    generated = PictureRef(real.path, "image", source="ai_image")
    frame = PROFILES[0]
    for pics in ({}, {0: generated}):
        job = _job(LayoutKind.name_card, els, [1, 1, 1], pics, frame)
        NameCard(job, W, H, False).close()
        assert job.missing and "portrait" in job.missing[0]
    job = _job(LayoutKind.name_card, els, [1, 1, 1], {0: real}, frame)
    NameCard(job, W, H, False).close()
    assert job.missing == []


@pytest.mark.parametrize("kind,els", [
    (LayoutKind.split_comparison, [dict(role="left", text="Alaska"), dict(role="right", text="Fort Worth")]),
    (LayoutKind.list_slideshow, [dict(role="item", text="Bush plane"), dict(role="item", text="Snowmobile")]),
])
def test_missing_picture_makes_the_layout_incomplete_never_a_card(tmp_path, kind, els):
    a = _pic(tmp_path, "a", (200, 40, 40))
    job = _job(kind, els, [1.0, 2.0], {0: a}, PROFILES[1])
    comp_class(kind)(job, W, H, False).close()
    assert any("element 1" in m and "no real picture" in m for m in job.missing)


def _panel(kind, elements, title=""):
    spec = LayoutSpec(kind=kind, title=title, elements=[LayoutElement(**e) for e in elements])
    cues = [Cue(i, 0.5 + i, 0.75 + i, 1.2 + i, True) for i in range(len(elements))]
    job = LayoutJob(spec=spec, cues=cues, duration=len(elements) + 4.0, width=1920, height=1080, fps=10)
    cls = comp_class(spec.kind)
    w, h = cls.panel_share(spec)
    return cls(job, int(1920 * w) // 2 * 2, int(1080 * h) // 2 * 2, True)


@pytest.mark.parametrize("kind,els", [
    ("equals_card", [dict(role="left", text="1 barge"), dict(role="right", text="60 trucks")]),
    ("equals_card", [dict(role="left", text="1 lb of glass")] + [dict(role="right", text=t) for t in ("Sand", "Soda", "Lime")]),
    ("size_grid", [dict(role="one", text="Texas"), dict(role="many", text="2.5 times")]),
    ("name_card", [dict(role="name", text="Wilhelmina Featherstonehaugh Montgomery"),
                   dict(role="role", text="First deputy commissioner for inland waterways and harbour defences")]),
    ("name_card", [dict(role="name", text="Ada Lin"), dict(role="role", text="Surveyor"), dict(role="name", text="Edwin Marsh")]),
])
def test_a_panel_holds_its_content_and_every_part_waits_for_its_words(kind, els):
    c = _panel(kind, els)
    assert not c.job.missing and c.fits()  # a name needs no portrait as a lower third
    assert np.array_equal(c.render(0), c.canvas(0))
    seen = [c.render(int(10 * (0.4 + i))).astype(int) for i in range(len(els) + 1)]
    assert all(np.abs(a - b).max() > 40 for a, b in zip(seen, seen[1:]))


def test_a_fraction_draws_the_last_tile_in_part():
    c = _panel("size_grid", [dict(role="one", text="Texas"), dict(role="many", text="2.5 times")])
    assert len(c.parts[1][2]) == 3 and c.last == pytest.approx(0.5)
    f = c.render(int(c.dur * 10) - 5)
    x, y = c.parts[1][2][-1]
    ox, oy = c.off(c.dur - 0.5)
    row = f[int(y + oy + c.side / 2), :, :3].astype(int)
    teal = np.array(c.house.rgb("accent2"))
    assert np.abs(row[int(x + ox + 0.25 * c.side)] - teal).max() < 8 < np.abs(row[int(x + ox + 0.75 * c.side)] - teal).max()


def test_a_sum_is_drawn_whole_as_a_full_frame_and_a_full_card_carries_one_name():
    frame = PROFILES[1]
    job = _job("equals_card", [dict(role="left", text="Glass"), dict(role="right", text="Sand"), dict(role="right", text="Soda")],
               [0.1, 0.5, 1.0], {}, frame)
    c = comp_class(LayoutKind.equals_card)(job, W, H, False)
    assert [p[0] for p in c.parts] == [None, "=", "+"]
    job = _job("name_card", [dict(role="name", text="Ada"), dict(role="name", text="Edwin")], [0.1, 0.5], {}, frame)
    NameCard(job, W, H, False)
    assert job.missing


def test_a_name_card_widens_to_900_px_before_a_name_wraps_and_has_a_narrow_form():
    c = _panel("name_card", [dict(role="name", text="Margaret Holloway"), dict(role="role", text="Chief surveyor")])
    assert c.fits() and c.W <= 900 and c.people[0]["np"].h < 1.2 * c.people[0]["np"].f.size
    long = LayoutSpec(kind="name_card", elements=[LayoutElement(role="name", text="Margaret Anne Holloway")])
    wide, narrow = NameCard.panel_share(long), NameCard.wrapped_share(long)
    assert narrow[0] < wide[0] and int(1920 * wide[0]) // 2 * 2 <= 900 and narrow[1] > wide[1]


def test_a_name_card_takes_its_narrow_form_where_the_picture_has_no_room_for_the_wide_one(monkeypatch):
    from types import SimpleNamespace

    from vidbush.mg.layouts import placement, stage
    monkeypatch.setattr(stage, "_frames_beneath", lambda *a: [np.zeros((90, 160, 3), np.uint8)])
    monkeypatch.setattr(stage, "_framed_rect", lambda *a: None)
    monkeypatch.setattr(placement, "analyse", lambda f: None)
    for room in (1920, 720):
        monkeypatch.setattr(placement, "choose", lambda s, size, *a, room=room, **k: placement.Placement(
            *(("lower_left", (0, 0, *size)) if size[0] <= room else (None, None)), "", {}))
        spec = LayoutSpec(kind="name_card", presentation="panel", elements=[LayoutElement(role="name", text="Margaret Anne Holloway")])
        job = LayoutJob(spec=spec, cues=[Cue(0, 0.2, 0.4, 1.0, True)], duration=7.0, width=1920, height=1080, fps=10)
        plan, why = stage._plan_panel([SimpleNamespace(duration=7.0, start=0.0, end=7.0)], job, "panel", "", None)
        assert plan is not None, why
        assert (plan.small[2] > 720) == (room == 1920)


def test_a_long_label_under_the_full_grid_stays_in_the_visible_frame():
    spec = LayoutSpec(kind="size_grid", elements=[LayoutElement(role="one", text="Alaska's printed map box"),
                                                  LayoutElement(role="many", text="9 times that box")])
    job = LayoutJob(spec=spec, cues=[Cue(i, 0.5 + i, 0.75 + i, 1.2 + i, True) for i in range(2)], duration=5.0,
                    width=1920, height=1080, fps=10, frame=PROFILES[0])
    c = comp_class(spec.kind)(job, 1920, 1080, False)
    assert max(p[5] + p[3].h for p in c.parts) <= PROFILES[0].visible(1920, 1080)[3]
    assert c.parts[0][3].h > 150  # three lines: no word is cut to make room
