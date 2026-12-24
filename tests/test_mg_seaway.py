"""A sea route goes round the land, and through a canal only when it was open."""
from __future__ import annotations

import pytest

from vidbush.mg import seaway as W
from vidbush.mg.layouts import comp_class
from vidbush.mg.layouts.base import FrameProfile, LayoutJob
from vidbush.mg.layouts.timing import Cue
from vidbush.mg.routes import great_circle, path_miles, route_points
from vidbush.models import LayoutElement, LayoutSpec

ADEN, AMSTERDAM = (12.8, 45.0), (52.37, 4.9)


def _near(path, lat, lon, deg=3.0):
    return any(abs(p[0] - lat) < deg and abs(p[1] - lon) < deg for p in path)


def test_the_canal_is_used_only_when_it_was_open_and_no_line_is_guessed():
    suez, cape = (30.5, 32.4), (-35.0, 19.0)
    modern = route_points(ADEN, AMSTERDAM, "sea", "The coffee trade, 1950")
    early = route_points(ADEN, AMSTERDAM, "sea", "Mocha beans, 1616")
    assert _near(modern, *suez) and not _near(modern, *cape)
    assert _near(early, *cape, 5.0) and not _near(early, *suez)
    assert path_miles(early) > 1.8 * path_miles(modern)
    assert route_points(ADEN, AMSTERDAM, "sea") is None  # nothing says which


@pytest.mark.parametrize("a,b", [((51.5, -0.1), (40.7, -74.0)), ((47.6, -122.3), (64.5, -165.4)), ((45.4, 12.3), (41.0, 28.95))])
def test_a_voyage_stays_at_sea_and_ends_at_its_ports(a, b):
    way = W.sea_path(a, b)
    assert tuple(way[0]) == a and tuple(way[-1]) == b
    lat, lon = [p[0] for p in way], [p[1] for p in way]
    sea = W._Sea((min(lat) - 2, min(lon) - 2, max(lat) + 2, max(lon) + 2), frozenset())
    assert W.ashore(way, a, b, sea) < 0.05  # on a finer grid it brushes islets and the sides of a strait
    assert W.crosses_land(great_circle(a, b), a, b)


def test_open_ocean_keeps_the_great_circle_across_the_date_line():
    way = W.sea_path((35.4, 139.6), (37.77, -122.4))
    assert max(p[0] for p in way) > 45 and way[-1][1] == pytest.approx(237.6, abs=0.1)
    assert W.sea_path((51.5, -0.1), (55.75, 37.6)) is None  # Moscow has no sea
    assert all(-180 <= p[1] <= 180 for p in route_points((35.4, 139.6), (37.77, -122.4), "sea"))


def test_a_map_whose_way_is_not_known_shows_its_places_without_a_line():
    spec = LayoutSpec(kind="route_map", elements=[LayoutElement(role="route", text="Aden to Amsterdam by sea", anchor="a")])
    job = LayoutJob(spec=spec, duration=8.0, width=480, height=270, cues=[Cue(0, 0.1, 0.2, 1.5, True)], frame=FrameProfile(letterbox=False))
    comp_class(spec.kind)(job, 480, 270, False)
    assert not job.missing and any("without a line" in n for n in job.notes)


def test_a_canal_that_saves_little_is_not_taken():
    way = W.sea_path((40.7, -74.0), (-55.98, -67.27))  # New York to Cape Horn: a cape is rounded, never cut off
    assert _near(way, -7.0, -34.0, 6.0) and not _near(way, 9.0, -79.6, 2.0)
