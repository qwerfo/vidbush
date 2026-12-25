"""Fact graphics (fact_tile, share, step_chain): what is read from the text, when it shows, and that panels hold it."""
import numpy as np
import pytest

from vidbush.mg.layouts import comp_class
from vidbush.mg.layouts.base import LayoutJob
from vidbush.mg.layouts.infographics import landing, parse_share, split_figure
from vidbush.mg.layouts.timing import Cue
from vidbush.models import LayoutElement as E, LayoutSpec

FPS = 20


def _comp(kind, rows, W=1920, H=1080, panel=False, appears=None, title="", size=None):
    spec = LayoutSpec(kind=kind, title=title, elements=[E(role=r, text=t) for r, t in rows])
    appears = appears or [0.5 + i for i in range(len(rows))]
    cues = [Cue(i, a, a + 0.25, a + 0.8, True) for i, a in enumerate(appears)]
    job = LayoutJob(spec=spec, cues=cues, duration=max(appears) + 4, width=W, height=H, fps=FPS)
    cls = comp_class(spec.kind)
    if panel:
        w, h = cls.panel_share(spec)
        size = int(W * w) // 2 * 2, int(H * h) // 2 * 2
    return cls(job, *(size or (W, H)), panel)


TILE = [("value", "about 1.3 million gallons"), ("label", "through one hose"), ("source", "Harbour board")]
STEPS = [("step", "Sort"), ("step", "Crush"), ("step", "Melt"), ("tag", "1,500 degrees"), ("step", "Blow")]
SHARE = [("group", "Sand: 45%"), ("group", "Glass: about 38%"), ("rest", "Lime"), ("mark", "Goal: 50%")]


def test_a_value_is_split_into_qualifier_figure_and_unit():
    assert split_figure("about 1.3 million gallons") == ("about", "1.3 million", "gallons")
    assert split_figure("$77 million") == ("", "$77 million", "")
    assert split_figure("fewer than 1 in 5") == ("fewer than", "1 in 5", "")
    assert split_figure("70% cullet") == ("", "70%", "cullet")
    for term in ("Thermal shock", "9 March 1902", "1931"):
        assert split_figure(term) is None


def test_a_share_is_read_with_words_round_it():
    assert parse_share("Glass: about 82%")[1:3] == ("about 82%", 0.82)
    assert parse_share("Back: fewer than 1 in 5")[2:] == (0.2, 5)
    assert parse_share("Back: 7 of 10") == ("Back", "7 of 10", 0.7, 10)
    assert parse_share("Back: ?")[2] is None


@pytest.mark.parametrize("kind,rows", [("fact_tile", TILE), ("share", SHARE), ("step_chain", STEPS)])
@pytest.mark.parametrize("panel", [False, True])
def test_each_element_waits_for_its_words(kind, rows, panel):
    c = _comp(kind, rows, panel=panel)
    assert not c.job.missing and (not panel or c.fits())
    assert np.array_equal(c.render(0), c.canvas(0))
    seen = [c.render(int((0.45 + i) * FPS)).astype(int) for i in range(len(rows) + 1)]
    for a, b in zip(seen, seen[1:]):
        assert np.abs(a - b).max() > 40


def test_a_rolling_figure_never_stands_readable_before_its_last_word():
    c = _comp("fact_tile", [("value", "480")], size=(1920, 1080))
    end, col = landing(c.cue_v), np.array(c.house.rgb("paper"))
    x, y = int(c.x0 + c.off(end)[0]), int(c.y0 + c.off(end)[1])
    box = (slice(y, y + c.val.h), slice(x, x + c.val.w))  # form 0 or 1: the figure stands first
    solid = lambda t: (np.abs(c.render(int(t * FPS))[box][..., :3].astype(int) - col).max(-1) < 12).mean()  # noqa: E731
    assert max(solid(end - s) for s in (0.1, 0.2, 0.3)) < 0.01 < 0.2 < solid(end + 0.3)


def test_tiles_vary_and_one_text_always_looks_the_same():
    forms = [_comp("fact_tile", [("value", f"{n}%"), ("label", "of the load")]).form for n in range(20, 50)]
    assert set(forms) == {0, 1, 2}
    assert forms == [_comp("fact_tile", [("value", f"{n}%"), ("label", "of the load")]).form for n in range(20, 50)]


def test_shares_over_the_whole_are_bars_apart_on_one_scale():
    c = _comp("share", [("group", "Oslo: 91%"), ("group", "Houston: 18%")], panel=True)
    assert c.sep and c.vmax == 1.0
    assert not _comp("share", [("group", "Sand: 45%"), ("group", "Glass: 55%")]).sep
    assert _comp("share", [("group", "Oslo: 91%"), ("group", "Houston: 18%"), ("rest", "Lost")]).job.missing


def test_the_form_of_a_share_follows_its_text_and_room():
    assert _comp("share", [("group", "Back: 7 of 10")], panel=True).cells == 10
    assert _comp("share", [("group", "Back: 700 of 1,000")], panel=True).cells == 1
    assert _comp("share", [("group", "Back: 70%")]).cells == 100
    assert _comp("share", [("group", "Back: 70%")], panel=True).cells == 1


def test_the_column_beside_a_grid_stays_within_it():
    c = _comp("share", [("group", "Clear bottles and jars: 55%"), ("group", "Green bottles: 25%"), ("group", "Amber apothecary bottles: 12%"),
                        ("rest", "Thrown away"), ("mark", "Legal minimum: 50%")], 1920, 1080, title="What the furnace is fed")
    assert c.grid and c.ok and c.rest["y"] + c.rest["p"].h <= c.cy + c.side + 1
    at = [c.cy + it["y"] for it in c.items] + [c.rest["y"]]
    assert at == sorted(at) and c._cell(0)[1] == c.cy  # from the top, in spoken order, the rest last


def test_a_part_without_a_size_is_refused_but_a_question_stays_an_outline():
    assert _comp("share", [("group", "Back: many")]).job.missing
    c = _comp("share", [("group", "Back: ?")], panel=True)
    f = c.render(int(3 * FPS))
    ox, oy = c.off(3)
    x, y = int(c.x0 + ox), round(c.cy + oy)
    edge = f[y + 1, x + 2:x + int(c.L) - 2, 0].astype(int)
    assert not c.job.missing and f[int(y + c.ch / 2), int(x + c.L / 2), :3].max() < 60
    assert 0.35 < (edge > 120).mean() < 0.65 and (np.diff((edge > 120).astype(int)) > 0).sum() > 5  # dashes, not a line


def test_a_chain_runs_across_when_short_and_down_when_long():
    assert not _comp("step_chain", STEPS[:3], panel=True).down
    long = [("step", f"The gravel under the rail sinks {i}") for i in range(5)]
    c = _comp("step_chain", long, 1920, 1080, True)
    assert c.down and c.fits()
    assert _comp("step_chain", [("tag", "9%"), ("step", "Sort")]).job.missing


def test_causes_in_a_panel_are_a_stack_of_single_lines_and_run_across_only_full_frame():
    rows = [("cause", "Early ice"), ("cause", "The barge turns back"), ("cause", "Fuel is flown in"), ("tag", "$18 a gallon")]
    c = _comp("step_chain", rows, panel=True)
    assert c.down and c.fits() and not _comp("step_chain", rows).down
    assert all(nd["p"].h < 1.2 * nd["p"].f.size for nd in c.nodes)  # one line each


@pytest.mark.parametrize("panel", [False, True])
@pytest.mark.parametrize("role", ["step", "cause"])
def test_a_figure_on_the_lit_node_is_paper_white(role, panel):
    c = _comp("step_chain", [(role, "Sort"), (role, "Crush"), (role, "Melt"), ("tag", "1,500 degrees")], panel=panel)
    t = c.dur - 0.5
    f, (ox, oy) = c.render(int(t * FPS)).astype(int), c.off(t)
    (tag, _cue), (x, y) = c.nodes[-1]["t"][0], c.nodes[-1]["at"][0]
    box = f[int(y + oy):int(y + oy + tag.h), int(x + ox):int(x + ox + tag.w), :3]
    near = lambda col: (np.abs(box - np.array(c.house.rgb(col))).max(-1) < 12).mean()  # noqa: E731
    assert near("paper") > 0.1 and near("accent") == 0


def test_no_type_under_the_phone_sizes_in_a_panel():
    for kind, rows in (("share", SHARE), ("step_chain", STEPS), ("fact_tile", TILE)):
        c = _comp(kind, rows, 1920, 1080, True)
        assert c.fits() and c.W <= 0.46 * 1920
        if kind == "share":
            assert all(it["p"].f.size >= 64 and it["l"].f.size >= 44 for it in c.items) and c.mark["p"].f.size >= 44
        elif kind == "step_chain":
            assert all(nd["p"].f.size >= 44 for nd in c.nodes)
        else:
            texts = [p for p, *_ in c.at if p != "rule"]
            assert c.val.f.size >= 64 and all(p.f.size >= 44 for p in texts)
            assert len({round(y) for p, _x, y, _w in c.at if p != "rule"}) <= 3 and c.job.notes  # no source line, and it is noted


def test_five_steps_with_long_labels_are_a_panel_and_a_finished_chain_stays_lit():
    rows = [("step", f"The gravel under rail {k} settles") for k in range(5)]
    rows[2] = ("step", "Optical sorters split colours up")
    assert max(len(x) for _r, x in rows) == 32
    c = _comp("step_chain", rows, 1920, 1080, True, title="From kerb to shelf")
    assert c.down and c.fits()
    f = c.render(int((c.dur - 0.5) * FPS)).astype(int)
    white = np.array(c.house.rgb("paper"))
    ox, oy = c.off(c.dur - 0.5)
    for nd in c.nodes:
        x, y = int(nd["tx"] + ox), int(nd["ty"] + oy)
        assert (np.abs(f[y:y + nd["p"].h, x:x + nd["p"].w, :3] - white).max(-1) < 10).mean() > 0.08

