"""Search query builders: the archive situation form with the classic forms as fallback, the query of a shot
with no queries, and the queries of a code-built idea (ported from the fable1 prompt set, now the default)."""
from __future__ import annotations

from types import SimpleNamespace

from vidbush.models import Beat, Scene, ScenePurpose
from vidbush.shots import ideas as I
from vidbush.source import base, registry, replay

QUERIES = ["empty New York City streets Manhattan deserted", "National Atlas of the United States map",
           "German infantry advance France May 1940", "49-star American flag archival photo",
           "Texas No Longer Largest headline 1958 statehood", "Interstate 10 traffic aerial",
           "dog sled team on snow", "people film", "Historic photograph of a harbour", ""]


def test_archive_query_keeps_the_name_whole_and_one_situation_word():
    q = lambda text: base.archive_query(text, 3)  # noqa: E731
    assert q("empty New York City streets Manhattan deserted") == "empty New York City Manhattan"
    assert q("National Atlas of the United States map") == "National Atlas of the United States map"
    assert q("German infantry advance France May 1940") == "German infantry advance France 1940"  # May is no name
    assert q("49-star American flag archival photo") == "49-star American flag"
    assert q("Interstate 10 traffic aerial") == "Interstate 10 traffic"
    assert q("Texas No Longer Largest headline 1958 statehood") == "Texas No Longer Largest headline 1958"
    assert q("Historic photograph of a harbour") == "harbour"  # a sentence start is not a name
    assert q("") == ""
    # a second name is kept (it is often the place), a longer one by its first two words, never cut at a joiner
    assert q("Russian tanker Renda Nome 2012") == "Russian tanker Renda Nome 2012"
    assert q("Manhattan aerial Central Park to Battery") == "Manhattan Central Park"
    assert q("Winston Churchill addressing House of Commons June 1940") == "Winston Churchill addressing 1940"
    assert q("snowmobile towing sled across tundra") == "snowmobile towing sled tundra"  # a link word is no situation
    # two situations at one place stay two searches
    assert q("British soldiers digging positions Calais 1940") != q("British soldiers resting Calais dunes 1940")


def test_archive_queries_fall_back_to_the_classic_forms_in_order():
    assert base.archive_queries("German infantry advance France May 1940", 3) == [
        "German infantry advance France 1940", "German France May 1940", "German France May"]
    assert base.archive_queries("empty New York City streets Manhattan deserted", 3) == [
        "empty New York City Manhattan", "New York City"]
    assert base.archive_queries("people film", 3) == ["people"]  # the same form is sent once
    assert base.archive_queries("", 3) == [""]
    for q in QUERIES:
        classic = base.archive_query_classic(q, 3)
        plain = " ".join(base.YEAR_RE.sub("", classic).split())
        old = list(dict.fromkeys([classic] + ([plain] if plain else [])))
        new = base.archive_queries(q, 3)
        assert new[0] == base.archive_query(q, 3)
        assert [x for x in new if x in old] == old  # nothing the classic forms found is lost, same order
        assert len(set(new)) == len(new) <= 3


def test_cache_key_is_the_first_form_sent_live_and_in_replay():
    adapter = SimpleNamespace(keyword_words=3)
    for q in QUERIES[:5]:
        assert registry.sent_query(adapter, q) == base.archive_queries(q, 3)[0]
    assert registry.sent_query(SimpleNamespace(keyword_words=0), QUERIES[0]) == QUERIES[0]
    assert replay.registry.sent_query is registry.sent_query  # replay reads the cache under the same key


def test_intent_queries_search_the_subject_not_the_shot_size():
    intent = "Wide shot of crowds on Market Street watching the fire in 1906, the date on screen"
    assert base.intent_queries(intent, ["Market Street", "burning buildings"]) == [
        "crowds Market Street watching fire 1906", "Market Street burning buildings 1906"]
    assert base.intent_queries("Archival footage of people.", ["people"]) == []  # under two specific words
    assert base.intent_queries("", []) == []


def _idea_queries(text: str, era: int | None = 1931, topic: str = "Zebra Topic is long") -> list[list[str]]:
    beat = Beat(id="b1", text=text)
    scene = Scene(id="s1", title="Chapter", purpose=ScenePurpose.act, beats=[beat])
    bc = I.BeatContext(beat=beat, scene=scene, era=era, topic=topic)
    ent = I.beat_entities(bc)
    return [i.queries for i in I.footage_ideas(bc, ent) + I.still_ideas(bc, ent)]


def test_beat_name_does_not_join_two_sentences():
    assert I._beat_name("Dynamo. When Ramsay's staff ran the numbers, the port looked lost.", ["port"], []) == ""
    text = "Country that size changes the mail. Your mail carrier brings bills. In rural Alaska, mail comes by plane."
    assert I._beat_name(text, ["town"], []) == "Alaska"


def test_idea_queries_ask_by_situation():
    flat = lambda text, **kw: [q for qs in _idea_queries(text, **kw) for q in qs]  # noqa: E731
    truck = flat("Past the truck stop at Coldfoot, the next services are far away.", era=None)
    assert truck and all("Coldfoot" in q for q in truck)  # the name beside the noun, no decade label
    assert not any(w in q.split() for q in truck for w in ("2020s", "1930s"))
    ship = flat("Crowds were cheering as the ship left the harbor in 1912.")
    assert "crowds ship cheering 1912" in ship  # noun, action, the year the beat gives
    river = flat("The steam locomotive crossed the wooden trestle above the frozen river at dawn.")
    assert any("frozen" in q and "1930s" in q for q in river)  # season word and the era's decade for a past beat
    for q in truck + ship + river:
        specific = [w for w in q.split() if w.lower() not in base.GENERIC_WORDS]
        assert len(specific) >= 2, q  # never a noun and a medium word alone
    assert not any("zebra" in q.lower() for q in truck + ship + river)  # the topic is not appended
    assert _idea_queries("And then it all changed.")  # a beat with no subject still gets its ideas and queries
    assert not any("Zebra Topic is long" in q for q in flat("And then it all changed."))
