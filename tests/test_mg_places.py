"""A place name is settled by its map, then its film, then size; an uncertain one is never guessed."""
from __future__ import annotations

import pytest

from vidbush.mg.places import film_of, resolve_places


def where(names: list[str], film: str = "") -> list:
    """(rounded lat, lon) or None per name; 'Name, Qualifier' is split as the route map does."""
    from vidbush.mg.layouts.routemap import split_place
    got = resolve_places([split_place(n) for n in names], film_of(film))
    return [None if h is None else (round(h.lat), round(h.lon)) for h, _ in got]


def test_a_name_the_rest_of_the_map_settles():
    assert where(["Santa Monica", "San Bernardino", "Barstow"])[0] == (34, -118)
    assert where(["Santa Monica", "Los Angeles"])[0] == (34, -118)
    assert where(["Dover", "Dunkirk"])[0] == (51, 1)  # not Dover, Delaware


def test_a_name_the_film_settles():
    assert where(["Santa Monica"], "The road began in California and never left it.") == [(34, -118)]
    assert where(["Springfield"], "He practised law in Illinois for twenty years.") == [(40, -90)]
    assert where(["Paris"], "Cotton built this corner of Texas, and Texas never forgot it.") == [(34, -96)]


def test_the_larger_place_settles_it_last():
    assert where(["Moscow"]) == [(56, 38)] and where(["Lille"]) == [(51, 3)] and where(["Barstow"]) == [(35, -117)]


def test_an_uncertain_name_is_not_guessed_and_says_why():
    assert where(["Santa Monica"]) == [None]
    assert where(["Springfield"]) == [None]
    (hit, why), = resolve_places([("Santa Monica", "")])
    assert hit is None and "California" in why and "Texas" in why


@pytest.mark.parametrize("names", [["London", "New York", "Paris"], ["New York", "Paris"], ["Paris", "Lille"]])
def test_a_famous_city_is_not_traded_for_a_namesake_near_the_map(names):
    assert where(names)[names.index("Paris")] == (49, 2)


def test_a_small_namesake_in_another_country_is_no_answer():
    """The gazetteer only knows small towns in the United States: one that shares a name with a village elsewhere
    must not put a French film's map in Ohio."""
    got = where(["Lille", "Calais", "Ohio City"], "The British army fell back through France and Belgium.")
    assert got[0] == (51, 3) and got[2] is None


def test_a_qualifier_reaches_towns_of_the_main_gazetteer():
    assert where(["Springfield, Illinois"]) == [(40, -90)] and where(["Portland, Maine"]) == [(44, -70)]
    assert where(["Santa Monica, CA"]) == [(34, -118)] and where(["Barrow, Alaska"]) == [None]


def test_a_state_is_the_state():
    assert where(["Ohio"])[0] == where(["Ohio", "Cleveland"])[0]
    lat, lon = where(["Ohio"])[0]
    assert 38 <= lat <= 42 and -85 <= lon <= -80


def test_a_route_map_is_drawn_from_its_context_or_dropped_with_the_reason():
    from vidbush.mg.layouts.base import LayoutJob
    from vidbush.mg.layouts.routemap import RouteMap
    from vidbush.mg.layouts.timing import Cue
    from vidbush.models import LayoutElement, LayoutSpec

    def draw(text: str) -> LayoutJob:
        film = film_of(text)
        spec = LayoutSpec(kind="route_map", elements=[LayoutElement(role="place", text="Santa Monica", anchor="x")])
        job = LayoutJob(spec=spec, cues=[Cue(0, 0.5, 0.75, 1.0, True)], duration=3.0,
                        extra={"film": [sorted(film.regions), [list(p) for p in film.points]]})
        job.comp = RouteMap(job, 640, 360, True)
        return job

    job = draw("The road ended in California.")
    m, = job.comp.map.p.markers
    assert not job.missing and m.label == "Santa Monica" and (round(m.lat), round(m.lon)) == (34, -118)
    assert any("in the film's region" in n for n in job.notes)
    assert "could be in" in draw("").missing[0]


def test_a_map_of_one_place_shows_its_state_or_country():
    from vidbush.mg import geo
    from vidbush.mg.layouts.routemap import surroundings
    a, b = surroundings(geo.lookup("Reykjavik"))
    assert a[0] < 63.5 and b[0] > 66 and a[1] < -24 and b[1] > -14  # all of Iceland
    a, b = surroundings(geo.lookup("Denver"))
    assert 36 < a[0] < 38 and 40 < b[0] < 42  # Colorado
    a, b = surroundings(geo.lookup("Irkutsk"))
    assert 8 < b[0] - a[0] < 13  # the land around it, not all of Russia
