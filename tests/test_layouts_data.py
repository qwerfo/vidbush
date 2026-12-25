"""Data layouts (chart, table, timeline): timing, panels, history, emphasis. Small frames, no ffmpeg."""
import numpy as np

from vidbush.mg.layouts import comp_class
from vidbush.mg.layouts.base import LayoutJob
from vidbush.mg.layouts.data import Table, chart_emphasis, parse_event, parse_value, timeline_history
from vidbush.mg.layouts.panel import PanelComp, PanelPlan, change_time, large_rect
from vidbush.mg.layouts.timing import Cue
from vidbush.models import LayoutElement as E, LayoutKind, LayoutSpec

W, H, FPS = 480, 270, 10


def _job(spec, appears, dur=6.0, extra=None):
    cues = [Cue(i, a, a + 0.25, a + 0.8, True, e.stage) for i, (e, a) in enumerate(zip(spec.elements, appears))]
    return LayoutJob(spec=spec, cues=cues, duration=dur, width=W, height=H, fps=FPS, extra=extra or {})


CHART = LayoutSpec(kind="chart", title="Communities", elements=[
    E(role="bar", text="No road: 82%"), E(role="bar", text="Road: 18%")])
LINE = LayoutSpec(kind="chart", title="Fuel", elements=[E(role="point", text=f"{y}: {v}") for y, v in
                                                        ((2000, 1), (2001, 2), (2002, 3), (2003, 9), (2004, 10))])
TABLE = LayoutSpec(kind="table", title="Coast", elements=[
    E(role="header", text="Measure | Miles"), E(role="row", text="Coastline, point to point | 6,640 mi"),
    E(role="row", text="Shoreline, every inlet | 47,300 mi", stage=2),
    E(role="row", text="Earth, around | 24,900 mi", stage=2)])
TL = LayoutSpec(kind="timeline", id="nome", title="Nome", elements=[E(role="event", text="2011: Fuel barge iced out")])


def _blank(spec, appears, extra=None):
    job = _job(spec, appears, extra=extra)
    c = comp_class(spec.kind)(job, W, H, False)
    return c, c.render(0), c._ground


def test_nothing_drawn_before_first_cue():
    for spec, ap in ((CHART, [1.0, 2.0]), (LINE, [1, 1.5, 2, 2.5, 3]), (TABLE, [1.0, 1.5, 2.0, 2.5]), (TL, [1.0])):
        c, f0, g = _blank(spec, ap)
        assert np.array_equal(f0, g), spec.kind
        assert not np.array_equal(c.render(int(4 * FPS)), g), spec.kind


def test_timeline_history_shown_from_frame_zero():
    _, f0, g = _blank(TL, [3.0], extra={"history": ["1925: Diphtheria in Nome"]})
    assert not np.array_equal(f0, g)


def test_timeline_history_helper():
    a = LayoutSpec(kind="timeline", id="nome", elements=[E(role="event", text="1925: Serum run")])
    other = LayoutSpec(kind="timeline", id="x", elements=[E(role="event", text="1900: Gold")])
    b = LayoutSpec(kind="timeline", id="nome", elements=[E(role="event", text="2011: Barge"),
                                                         E(role="event", text="1925: Serum run")])
    c = LayoutSpec(kind="timeline", id="nome", elements=[E(role="event", text="2012: Tanker")])
    assert timeline_history([a, other, b], c) == ["1925: Serum run", "2011: Barge"]
    assert timeline_history([a], b) == []  # its own events are not history
    assert timeline_history([a], LayoutSpec(kind="timeline", elements=[])) == []  # no id, no history


def test_chart_emphasis_index():
    assert chart_emphasis([82, 18], False) == 0
    assert chart_emphasis([1, 2, 3, 9, 10], True) == 2  # the knee: the slope changes most at 3
    assert chart_emphasis([1, 2, 3], True) == 2  # straight line: the peak
    assert chart_emphasis([], False) == -1
    assert parse_value("Communities with no road: 82%") == ("Communities with no road", "82%", 82.0)
    assert parse_value("Shoreline: 47,300 mi")[2] == 47300.0
    assert parse_event("1925: Diphtheria in Nome") == ("1925", "Diphtheria in Nome", 1925)


def test_stage2_hidden_while_panel_then_shown_after_expand():
    spec = TABLE.model_copy(update={"presentation": "panel_then_expand"})
    job = _job(spec, [0.2, 0.4, 3.0, 4.0], dur=6.0)
    small = (20.0, 20.0, 200.0, 120.0)
    plan = PanelPlan("panel_then_expand", small, large_rect(job, True), change_time(job, "panel_then_expand"))
    pc = PanelComp(job, lambda j, w, h, p: Table(j, w, h, p), plan)
    assert [r[1].appear for r in pc.small.rows] == [0.4]  # the small panel never lays out stage 2 rows
    assert plan.change_at < 3.0
    assert len(pc.large.rows) == 3
    assert all(c.appear >= plan.change_at + 0.8 for c in (r[1] for r in pc.large.rows[1:]))


def test_panel_share_fits_at_floors():
    for spec in (CHART, LINE, TABLE, TL):
        cls = comp_class(spec.kind)
        w, h = cls.panel_share(spec)
        assert 0.2 < w <= 0.62 and 0.2 < h <= 0.62
        job = _job(spec, [0.0] * len(spec.elements))
        job.width, job.height = 1920, 1080
        c = cls(job, int(1920 * w) // 2 * 2, int(1080 * h) // 2 * 2, True)
        assert c.fits(), (spec.kind, c.need, c.bw, c.bh)
    wide = TL.model_copy(update={"elements": [E(role="event", text=f"{1900 + 10 * i}: Harbour closed by the ice again {i}")
                                              for i in range(5)]})
    assert comp_class(LayoutKind.timeline).panel_share(wide)[0] > comp_class(LayoutKind.timeline).panel_share(TL)[0]


def test_values_with_size_words_and_short_forms():
    from vidbush.mg.layouts.data import compact_value, without_unit
    assert parse_value("Profit: 1.2 million")[2] == 1_200_000 and parse_value("Debt: $3bn")[2] == 3e9
    assert parse_value("Height: 828 m")[2] == 828 and parse_value("Cost: $5m")[2] == 5e6 and parse_value("Temp: -3%")[2] == -3
    assert compact_value("3,400,000 people") == "3.4M people" and compact_value("$1.25 million") == "$1.25M"
    assert compact_value("480,000") == "480K" and compact_value("1,480") == "1,480"
    assert without_unit("158,000 men") == "158,000" and without_unit("82%") == "82%" and without_unit("2 million") == "2 million"


def _comp(kind: str, role: str, texts: list[str], W: int, H: int, panel: bool = False):
    spec = LayoutSpec(kind=kind, elements=[E(role=role, text=t) for t in texts], title="Trade")
    job = _job(spec, [0.0] * len(texts))
    job.width, job.height = 1920, 1080
    return comp_class(spec.kind)(job, W, H, panel)


def test_negative_bars_grow_left_of_zero_and_a_bar_without_a_number_is_never_drawn():
    c = _comp("chart", "bar", ["North: -14%", "Capital: 9%", "South: 27%"], 1920, 1080)
    f = c.render(150)
    assert c.x0 > c.box[0] + 0.3 * c.bw  # 14 of 41 points lie left of zero
    y = int(c.items[0]["by"] + c.dy + c.bt / 2)
    left, right = f[y, int(c.x0 + c.dx - 60)].astype(int), f[y, int(c.x0 + c.dx + 60)].astype(int)
    assert left.sum() > right.sum() + 100
    assert _comp("chart", "bar", ["North: 4", "South: unknown"], 1920, 1080).job.missing


def test_line_values_never_overlap_and_years_keep_their_distance():
    pts = ["1890: 125000", "1900: 480000", "1910: 1250000", "1920: 990000", "1930: 2150000", "1940: 1875000", "1950: 3400000"]
    for W, H, panel in ((1920, 1080, False), (900, 560, True)):
        c = _comp("chart", "point", pts, W, H, panel)
        boxes = [(it["vat"][0], it["vat"][1], it["vat"][0] + it["vs"].w, it["vat"][1] + it["vs"].h) for it in c.items if it["vat"]]
        assert len(boxes) == 7 or panel
        assert all(b[0] >= c.box[0] - 1 and b[2] <= c.box[2] + 1 for b in boxes)
        assert not any(a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1] for i, a in enumerate(boxes) for b in boxes[:i])
    x = [it["x"] for it in _comp("chart", "point", ["1998: 20", "2008: 140", "2009: 44", "2020: 110"], 1920, 1080).items]
    assert x[1] - x[0] > 2 * (x[2] - x[1])


def test_a_timeline_reaches_the_margin_and_runs_downward_in_a_narrow_panel():
    texts = [f"{1900 + 10 * i}: Harbour closed by the ice for the winter {i}" for i in range(4)]
    c = _comp("timeline", "event", texts, 1920, 1080)
    assert not c.down and c._extent(9.0) == c.box[2]
    w, h = comp_class(LayoutKind.timeline).panel_share(c.spec)
    p = _comp("timeline", "event", texts, int(1920 * w), int(1080 * h), True)
    assert p.down and p.fits() and w < 0.45


def test_a_value_never_lies_on_its_line_while_smaller_type_clears_it():
    """A deep valley drawn larger than the size its panel was measured at printed "$44" across the line."""
    spec = LayoutSpec(kind="chart", title="Price of a barrel", elements=[
        E(role="point", text=f"{y}: {v}") for y, v in ((1998, "$20"), (2008, "$140"), (2009, "$44"), (2011, "$110"))])
    cls = comp_class(spec.kind)
    w, h = cls.panel_share(spec)
    job = _job(spec, [0.5, 1, 1.5, 2])
    job.width, job.height = 1920, 1080
    c = cls(job, int(1920 * w), int(1080 * h), True)
    assert c.ok and not c.tight and c._place_values()[0] < 10


def test_a_small_table_fills_the_opening_size_of_a_docking_panel():
    spec = LayoutSpec(kind="table", elements=[E(role="row", text="Gold | 79"), E(role="row", text="Iron | 26")])
    job = _job(spec, [0.5, 1])
    job.width, job.height = 1920, 1080
    small, opening = Table(job, 700, 420, True), Table(job, 1440, 760, True)
    assert opening.used_h > 1.4 * small.used_h


def test_a_bar_value_rolls_unreadably_and_lands_with_its_bar():
    c = _comp("chart", "bar", ["North: 480", "South: 270"], 1920, 1080)
    it = c.items[0]
    it["cue"].appear, it["cue"].word = 1.0, 1.25  # the bar is full at 1.6 s
    x, y = int(c.x0 + c.L * it["v"] / c.vmax + c.vgap + c.dx), int(it["by"] + (c.bt - it["vs"].h) / 2 + c.dy)
    box = (slice(y, y + it["vs"].h), slice(x, x + it["vs"].w))
    solid = lambda t: (np.abs(c.render(int(t * FPS))[box].astype(int) - c.c_accent).max(-1) < 14).mean()  # noqa: E731
    assert solid(1.4) < 0.01 < 0.1 < solid(2.2)
    assert not np.array_equal(c.render(14)[box], c.canvas(14)[box])  # the roll is there
