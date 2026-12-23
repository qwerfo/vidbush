"""First look before download: names, homonyms, order, fetch cap, re-search queries (vidbush/source/firstlook.py)."""
from __future__ import annotations

from types import SimpleNamespace

from vidbush.models import RealThing, Shot, ShotType, Word
from vidbush.source import firstlook, registry
from vidbush.source.base import RawResult


def _raw(title: str, score: float = 1.0, source: str = "youtube", **extra) -> RawResult:
    return RawResult(source=source, url=f"https://x.test/{title}", page_url=f"https://x.test/{title}", title=title,
                     media="video", score=score, extra={"id": title.replace(" ", "")[:11], **extra})


def _shot(**kw) -> Shot:
    base = dict(id="s1", beat_id="b", start=0.0, end=4.0, duration=4.0, type=ShotType.footage, intent="a dog team")
    return Shot(**{**base, **kw})


def test_spoken_names_skip_sentence_openers_and_months() -> None:
    text = "The worst miles went to Leonhard Seppala and his lead dog, Togo. In January the serum left Nenana."
    assert firstlook.spoken_names(text) == ["Leonhard Seppala", "Togo", "Nenana"]


def test_names_heard_everywhere_are_the_setting() -> None:
    per = {f"s{i}": ["Dunkirk"] for i in range(10)}
    per["s3"] = ["Dunkirk", "Ramsay"]
    out = firstlook.specific_names(per)
    assert out["s3"] == ["Ramsay"] and out["s0"] == []


def test_homonym_needs_a_word_of_the_film_beyond_the_name() -> None:
    terms = {"dog", "sled", "serum", "nome", "alaska"}
    country = RawResult(source="archive", url="u1", title="Togo", extra={"description": "West African republic, Lome"})
    dog = RawResult(source="wikimedia", url="u2", title="Leonhard Seppala with dogs", extra={})
    assert firstlook.homonym(country, "Togo", terms)
    assert not firstlook.homonym(dog, "Togo", terms)
    assert not firstlook.homonym(country, "Togo", set())  # no film words: nothing is judged a homonym


def test_text_kind_flags_go_on_the_result() -> None:
    r = firstlook.text_kind(_raw("Dunkirk (2017) - The First Bombing Scene (2/10)"))
    assert "feature_film" in firstlook.flags_of(r) and firstlook.wrong_kind(r)
    assert not firstlook.wrong_kind(firstlook.text_kind(_raw("British troops on the beach, newsreel 1940")))


def test_order_puts_fitting_first_and_wrong_kind_last(monkeypatch) -> None:
    plan = [_raw("a"), _raw("b"), _raw("c"), _raw("d"), _raw("filler", score=0.0)]
    looks = {0: {"fit": 0, "kind": []}, 1: {"fit": 2, "kind": ["titled"]}, 2: {"fit": 2, "kind": []}}
    monkeypatch.setattr(firstlook, "look", lambda *a, **k: looks)
    settings = SimpleNamespace(sources=SimpleNamespace(first_look=True))
    out = firstlook.order(_shot(), plan, settings)
    assert [r.title for r in out] == ["c", "d", "a", "b", "filler"]  # fit 2, unseen, fit 0, flagged, filler
    assert "other_edit" in firstlook.flags_of(out[3])  # a titled thumbnail is another creator's edit
    assert firstlook.survivors(out) == 2 and firstlook.fitting(out)


def test_fetch_cap_video_only_and_shrinks_when_nothing_survives() -> None:
    seen = [_raw(t) for t in "abcdef"]
    assert firstlook.fetch_cap("image", 8, seen) == 8
    assert firstlook.fetch_cap("video", 8, seen) == firstlook.VIDEO_FETCH_CAP
    failed = [r.model_copy(update={"extra": {**r.extra, "first_look": {"fit": 0, "kind": []}}}) for r in seen]
    assert firstlook.fetch_cap("video", 8, failed) == 1
    assert not firstlook.fitting(failed)
    own = [r.model_copy(update={"source": "local"}) for r in seen[:3]] + seen[3:]
    assert firstlook.fetch_cap("video", 8, own) == 7  # the 3 own files do not count against the 4 downloads


def test_parse_ignores_out_of_range_tiles() -> None:
    out = firstlook.parse({"tiles": [{"n": 1, "fit": 2, "kind": ["drama", "nonsense"]}, {"n": 9, "fit": 1},
                                     {"n": "x"}]}, [4, 7])
    assert out == {4: {"fit": 2, "kind": ["drama"]}}


def test_name_query_leads_on_archives_not_on_stock() -> None:
    plan = registry.QueryPlan(["sled dogs racing snow", "musher team 1925"], {}, None, names=("Togo",), year="1925")
    archive = SimpleNamespace(name="archive", classes=frozenset({"archive"}))
    stock = SimpleNamespace(name="pexels", classes=frozenset({"stock"}))
    assert registry.adapter_queries(plan, archive)[0] == "Togo 1925"
    assert registry.query_class(plan, archive, "Togo 1925") == "name"
    assert "Togo 1925" not in registry.adapter_queries(plan, stock)
    rt = plan._replace(real_thing=RealThing(name="Togo (dog)", kind="animal", date="1925"))
    assert registry.adapter_queries(rt, archive)[0] == "Togo (dog) 1925"  # a real thing wins over a spoken name


def test_screen_demotes_homonyms_of_a_name_query() -> None:
    words = [Word(text=w, start=i * 0.3, end=i * 0.3 + 0.2) for i, w in enumerate("his lead dog Togo".split())]
    ctx = SimpleNamespace(extra={"_film_context": {"words": words, "terms": {"dog", "sled", "serum"}, "title": ""}},
                          log=SimpleNamespace(info=lambda *a, **k: None))
    res = [RawResult(source="archive", url="u1", title="Togo", extra={"description": "republic in West Africa"}),
           RawResult(source="archive", url="u2", title="Togo the sled dog", extra={})]
    out = registry._screen("archive", "Togo 1925", res, _shot(), ctx, "name")
    by = {r.url: r for r in out}
    assert by["u1"].score == 0 and "homonym" in firstlook.flags_of(by["u1"])
    assert by["u2"].score > 0


def test_research_queries_never_one_bare_noun() -> None:
    words = [Word(text=w, start=i * 0.3, end=i * 0.3 + 0.2)
             for i, w in enumerate("The map came from the National Atlas.".split())]
    ctx = SimpleNamespace(extra={"_film_context": {"words": words, "terms": set(), "title": ""}},
                          maybe_load=lambda *a: None)
    shot = _shot(queries=["finger on wall map 1959"], must_show=["map"])
    qs = registry.research_queries(shot, ctx)
    assert qs[0] == "National Atlas 1959" and "map 1959" not in qs


def _hit(title: str, description: str = "") -> RawResult:
    return RawResult(source="nasa", url="u", title=title, media="video", score=0.7, extra={"description": description})


def test_a_ship_named_after_the_place_is_a_homonym_unless_the_query_names_the_ship() -> None:
    ship = _hit("Capsule recovery test", "Navy divers and USS Anchorage (LPD 23) recover a capsule")
    assert firstlook.vessel_namesake(ship, "Anchorage 1950s")
    assert not firstlook.vessel_namesake(ship, "USS Anchorage at sea")
    town = _hit("Anchorage harbour", "USS Anchorage visits the city of Anchorage")
    assert not firstlook.vessel_namesake(town, "Anchorage 1950s")


def test_every_search_is_checked_for_another_thing_of_the_name() -> None:
    terms = {"army", "retreat", "beach"}
    storm = _hit("Hurricane Jeanne", "Footage of trees falling in Tampa, Florida")
    q = "damaged Hurricane fighter"
    assert firstlook.other_subject(storm, q, terms)
    assert not firstlook.other_subject(_hit("Hurricane", "a fighter pilot, his ground crew and a field in France"), q, terms)
    assert not firstlook.other_subject(_hit("Hurricane"), q, terms)  # says too little to tell
    assert not firstlook.other_subject(_hit("Hurricane, 1940", "Trees, a hangar, ground crew, sheep"), q + " 1940", terms)
    assert not firstlook.other_subject(storm, q, set())


def test_cached_look_follows_the_pictures_when_other_results_join(tmp_path, monkeypatch) -> None:
    from PIL import Image
    calls = []

    def vision_json(*a, **k):
        calls.append(a)
        return {"tiles": [{"n": 1, "fit": 2, "kind": []}, {"n": 2, "fit": 0, "kind": ["drama"]}]}

    monkeypatch.setattr(firstlook, "available", lambda: True)
    monkeypatch.setattr(firstlook, "cache_dir", lambda s: tmp_path)
    monkeypatch.setattr(firstlook, "thumb_url", lambda r: "" if r.source == "webimage" else r.url)
    monkeypatch.setattr(firstlook, "_thumb", lambda url: Image.new("RGB", (32, 18)))
    monkeypatch.setitem(firstlook._state, "seats", SimpleNamespace(vision_json=vision_json))
    a, b, web = _raw("a"), _raw("b"), _raw("web", source="webimage")
    first = firstlook.look(_shot(), [web, a, b], None)
    assert {i: v["fit"] for i, v in first.items()} == {1: 2, 2: 0}
    again = firstlook.look(_shot(), [a, web, b], None)
    assert {i: v["fit"] for i, v in again.items()} == {0: 2, 2: 0} and len(calls) == 1
