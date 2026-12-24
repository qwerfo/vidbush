"""Which place a name on a map means, decided from its context, or nothing.

"Santa Monica" is a town in California and one in Texas. A name is settled by the first of these that decides:
  1. its own qualifier ("Santa Monica, California"), or only one place in the world having it;
  2. the other places on the same map: the homonym clearly nearest to them;
  3. the film's region: the homonym in a state or country the narration names, or near the places it names;
  4. the larger place, when it is larger by a wide margin.
A famous city (Paris, France) gives way to a namesake only on strong evidence. Anything less certain is None with
the reason, and the map is then dropped and flagged: a dot in the wrong region is worse than no map.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Sequence

from . import geo
from .geo import GeoHit, distance_deg, norm

NEAR_DEG = 10.0  # places of one map, or of one film, this close belong together (about 1100 km)
FAR_DEG = 25.0  # a place this far from everything else needs more than its name
CLEARLY = 2.5  # the runner up must be this many times farther away
SAME_SPOT_DEG = 0.35  # two entries this close are one place
FAMOUS_POP, FAMOUS_TIMES = 500_000, 20  # a city everyone means by its bare name
LARGER_TIMES = 5  # the larger place wins on size alone from this ratio
QUALIFIER_SLACK_DEG = 3.0  # a place may sit this far outside its state's main outline (islands, coasts)


@dataclass(frozen=True)
class Film:
    """What the whole narration says about where the film is: named states and countries, and named places."""

    regions: frozenset[str] = frozenset()  # normalised
    points: tuple[tuple[str, float, float], ...] = ()  # normalised name, lat, lon


@lru_cache(maxsize=8)
def film_of(text: str) -> Film:
    regions, points = set(), []
    for _, words, _ in geo.cap_runs(geo.tokens(text)):
        for size in range(1, min(4, len(words)) + 1):
            for i in range(len(words) - size + 1):
                n = norm(" ".join(words[i:i + size]))
                if n in geo.admin1():
                    regions.add(norm(geo.admin1()[n]["properties"]["name"]))
                if len(n) > 3 and geo.is_country(n):
                    regions.add(norm(geo.countries()[n].country))
    for h in geo.find_place_hits(text):
        if h.kind != "country":
            points.append((norm(h.name), h.lat, h.lon))
    return Film(frozenset(regions), tuple(points))


def region_of(h: GeoHit) -> set[str]:
    """Normalised state and country names a place lies in (a gazetteer town's state comes from the state boxes)."""
    out = {norm(h.country), norm(geo.countries()[norm(h.country)].name) if norm(h.country) in geo.countries() else ""}
    if h.state:
        out.add(norm(h.state))
    elif h.kind == "place":
        out.add(_state_of(h.name, round(h.lat, 2), round(h.lon, 2)))
    return out - {""}


@lru_cache(maxsize=1)
def _gazetteer_states() -> dict[tuple[str, float, float], str]:
    return {(r[0], round(r[1], 2), round(r[2], 2)): norm(str(r[5] or "")) for r in geo.gazetteer()}


def _state_of(name: str, lat: float, lon: float) -> str:
    return _gazetteer_states().get((name, lat, lon), "")


def candidates(name: str) -> list[GeoHit]:
    """Every place the name may mean, one entry per spot; a state or country of that name hides small towns of it."""
    forms = [name] + [f for a, b in (("saint ", "st. "), ("st. ", "saint "), ("st ", "saint "))
                      if name.lower().startswith(a) for f in (b + name[len(a):],)]
    found = [h for f in forms for h in geo.candidates(f)]
    state = geo.admin1().get(norm(name))
    if state is not None:
        p = state["properties"]
        box = geo.region_bbox(geo.admin1_key(p))
        found.insert(0, GeoHit(name=p["name"], lat=(box[0] + box[2]) / 2, lon=(box[1] + box[3]) / 2, kind="landmark",
                               country=p.get("admin", "")))
    if any(h.kind != "place" for h in found):
        found = [h for h in found if not h.state]
    out: list[GeoHit] = []
    for h in found:
        if not any(distance_deg((h.lat, h.lon), (o.lat, o.lon)) < SAME_SPOT_DEG for o in out) \
                and not (state is not None and h.kind == "landmark" and out and h.country == out[0].country):
            out.append(h)
    return out


def qualified(name: str, qual: str) -> list[GeoHit]:
    """The candidates that lie in the named state or country."""
    want = {norm(qual), norm(geo.country_name(qual) or "")} - {""}
    cands = candidates(name) + [h for h in geo.candidates(name) if h.state]
    got = [h for h in cands if region_of(h) & want]
    if not got:
        box = geo.region_bbox(geo.region_name(qual) or "")
        s = QUALIFIER_SLACK_DEG
        got = [h for h in cands if box is not None and not h.state and box[0] - s <= h.lat <= box[2] + s
               and box[1] - s <= h.lon <= box[3] + s]
    return got


def _where(h: GeoHit) -> str:
    return h.state or h.country or h.name


def _famous(cands: Sequence[GeoHit]) -> Optional[GeoHit]:
    ranked = sorted(cands, key=lambda h: -h.pop)
    if ranked and ranked[0].pop >= FAMOUS_POP and (len(ranked) < 2 or ranked[0].pop >= FAMOUS_TIMES * ranked[1].pop):
        return ranked[0]
    return None


def _nearest(cands: Sequence[GeoHit], pts: Sequence[tuple[float, float]]) -> Optional[GeoHit]:
    """The candidate clearly nearest to its closest point, within NEAR_DEG; None when two are about as near."""
    if not pts:
        return None
    d = sorted(((min(distance_deg((h.lat, h.lon), p) for p in pts), k) for k, h in enumerate(cands)))
    if d[0][0] > NEAR_DEG or (len(d) > 1 and d[1][0] < CLEARLY * d[0][0] + 1.0):
        return None
    return cands[d[0][1]]


def _by_map(cands: Sequence[GeoHit], others: Sequence[tuple[float, float]], film: Film) -> Optional[GeoHit]:
    best, star = _nearest(cands, others), _famous(cands)
    if best is None or star is None or best is star:
        return best
    # a namesake beats the famous city only when the map or the film is really set around it
    near = lambda h, r: sum(distance_deg((h.lat, h.lon), p) <= r for p in others)  # noqa: E731
    around = len(others) >= 2 and near(best, NEAR_DEG) == len(others) and not near(star, 1.5 * NEAR_DEG)
    named = (region_of(best) - region_of(star)) & film.regions
    return best if around or named else star


def _by_film(cands: Sequence[GeoHit], name: str, film: Film) -> Optional[GeoHit]:
    star = _famous(cands)
    inside = [h for h in cands if region_of(h) & film.regions]
    # the most local region decides: 'Texas' says more than 'United States'
    local = [h for h in inside if (region_of(h) - {norm(h.country)}) & film.regions]
    for group in (local, inside):
        if len(group) == 1 and (star is None or group[0] is star or group is local):
            return group[0]
    if star is not None:
        return None
    return _nearest(cands, [(la, lo) for n, la, lo in film.points if n != norm(name)])


def _by_size(cands: Sequence[GeoHit]) -> Optional[GeoHit]:
    ranked = sorted(cands, key=lambda h: (h.kind == "place", -h.pop))
    a, b = ranked[0], ranked[1] if len(ranked) > 1 else None
    if a.kind != "place" and (b is None or b.kind == "place" or a.kind == "country"):
        return a
    return a if a.pop and (b is None or a.pop >= LARGER_TIMES * max(1, b.pop)) else None


def _off_the_map(h: GeoHit, cands: Sequence[GeoHit], others: Sequence[tuple[float, float]], film: Film) -> bool:
    """A hit nothing in the context supports: far from every other place while a namesake is near them, or a
    small town (known only by its name) far from the map and outside the film's countries."""
    pts = list(others) or [(la, lo) for n, la, lo in film.points if n != norm(h.name)]
    if not pts or h.kind != "place" or _famous(cands) is h:
        return False
    if min(distance_deg((h.lat, h.lon), p) for p in pts) <= FAR_DEG or region_of(h) & film.regions:
        return False
    small = bool(h.state)
    return small or any(min(distance_deg((o.lat, o.lon), p) for p in pts) <= NEAR_DEG for o in cands if o is not h)


def resolve_places(names: Sequence[tuple[str, str]], film: Film = Film(),
                   fixed: Sequence[tuple[float, float]] = ()) -> list[tuple[Optional[GeoHit], str]]:
    """(hit or None, how it was decided or why not) for each (name, qualifier) of one map, settled together.
    fixed: coordinates of places on the map that are already known."""
    pools = [qualified(n, q) if q else candidates(n) for n, q in names]
    out: list[Optional[tuple[Optional[GeoHit], str]]] = [None] * len(names)
    for k, ((n, q), pool) in enumerate(zip(names, pools)):
        if not pool:
            out[k] = (None, f"no place called '{n}'" + (f" in {q}" if q else "") + " is known")
        elif q:
            out[k] = (max(pool, key=lambda h: h.pop), f"in {q}")
        elif len(pool) == 1 and not pool[0].state:
            out[k] = (pool[0], "the only place of that name")

    def others(k: int) -> list[tuple[float, float]]:
        return list(fixed) + [(r[0].lat, r[0].lon) for j, r in enumerate(out) if j != k and r and r[0] is not None]

    steps = ((lambda k: _by_map(pools[k], others(k), film), "nearest the map's other places"),
             (lambda k: _by_film(pools[k], names[k][0], film), "in the film's region"),
             (lambda k: _by_size(pools[k]), "the larger place"))
    moved = True
    while moved:  # each settled name is context for the rest, so start again from the strongest evidence
        moved = False
        for step, how in steps:
            for k, pool in enumerate(pools):
                if out[k] is None and (hit := step(k)) is not None:
                    out[k], moved = (hit, how), True
            if moved:
                break
    for k, pool in enumerate(pools):
        n = names[k][0]
        if out[k] is None and len(pool) == 1:
            out[k] = (pool[0], "the only place of that name")
        if out[k] is None:
            seen = list(dict.fromkeys(_where(h) for h in pool))
            out[k] = (None, f"'{n}' could be in {', '.join(seen[:4])}" + (" or elsewhere" if len(seen) > 4 else "")
                      + ", and nothing on the map or in the film decides")
    for k, pool in enumerate(pools):  # checked last, against everything that was settled
        hit = out[k][0]
        if hit is not None and not names[k][1] and _off_the_map(hit, pool, others(k), film):
            out[k] = (None, f"the only likely '{names[k][0]}' is in {_where(hit)}, far from the rest of the film")
    return out  # type: ignore[return-value]


__all__ = ["Film", "film_of", "candidates", "resolve_places"]
