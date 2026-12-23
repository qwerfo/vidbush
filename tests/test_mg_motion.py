"""House rules for every graphic: nothing overshoots, and no text is smaller than a phone shows readably."""
from pathlib import Path

import pytest

import vidbush.mg
from vidbush.mg import builders as b
from vidbush.mg import reel, textdraw
from vidbush.mg.house import MIN_LABEL_PX


def test_no_graphic_bounces():
    here = Path(vidbush.mg.__file__).parent
    users = [f.name for f in here.rglob("*.py") if f.name != "easing.py" and "ease_out_back" in f.read_text(encoding="utf-8")]
    assert users == []


@pytest.fixture(scope="module")
def pics(tmp_path_factory):
    return reel.make_pictures(tmp_path_factory.mktemp("pics"))


@pytest.fixture
def sizes(monkeypatch):
    """{font size: a text drawn at it} of everything drawn in the test."""
    got: dict[int, str] = {}
    real = textdraw.text_mask
    monkeypatch.setattr(textdraw, "text_mask", lambda text, f, *a, **k: (got.setdefault(f.size, text), real(text, f, *a, **k))[1])
    return got


@pytest.mark.parametrize("case,pres", [("chart", "panel"), ("line_chart", "panel"), ("table", "full"), ("timeline", "panel"),
                                       ("route_map", "panel"), ("route_map", "full"), ("list_slideshow", "full"),
                                       ("name_card", "full"), ("split_comparison", "full"), ("date_title", "full"),
                                       ("number_over_footage", "full"), ("equals_card", "full")])
def test_no_layout_draws_text_under_the_floor(case, pres, sizes, pics, tmp_path):
    rec = reel.run_case(case, pres, "long", "dark", pics, tmp_path, 1920, 1080)
    assert rec["shown"] in ("full", "panel") and sizes
    assert min(sizes) >= MIN_LABEL_PX, sizes[min(sizes)]


def test_no_older_card_draws_text_under_the_floor(sizes):
    from vidbush.render.mg_python import build_comp
    for spec in (b.map_spec([("Colon", 9.35, -79.9), ("Panama City", 8.98, -79.52)], route=True, shaded=["Panama"]),
                 b.bar_chart_spec([f"Northern harbour district {i}" for i in range(6)], [10, 60, 133, 4, 5, 6], units="ships",
                                  title="Transits", highlight_index=2),
                 b.line_chart_spec(["1914", "1950", "1980", "2020"], [1.1, 5.4, 13.2, 13.3], units="%", title="Share")):
        build_comp(spec.model_copy(update={"width": 1920, "height": 1080, "source_note": "Source: port records"}), False).render(100)
    assert min(sizes) >= MIN_LABEL_PX, sizes[min(sizes)]
