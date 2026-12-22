"""Prompt set fable1, search group: query builders, the requery prompt and the frame chooser prompt.

With the setting empty every builder gives exactly what origin/v2/fix gives (GOLDEN was produced by running
_cases() on that tree: scratch script fable_prompts_search/golden.py); under fable1 the new forms are used.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vidbush import prompt_set
from vidbush.judge import director_loop as dl
from vidbush.models import Beat, Candidate, RealThing, Scene, ScenePurpose, Script, Shot, ShotType, SourceKind
from vidbush.shots import ideas as I
from vidbush.source import base, registry, segment

QUERIES = ["empty New York City streets Manhattan deserted", "National Atlas of the United States map",
           "German infantry advance France May 1940", "49-star American flag archival photo",
           "Texas No Longer Largest headline 1958 statehood", "Interstate 10 traffic aerial",
           "dog sled team on snow", "people film", "Historic photograph of a harbour", ""]
BEATS = ["The steam locomotive crossed the wooden trestle above the frozen river at dawn.",
         "Past the truck stop at Coldfoot, the next services are far away.",
         "Crowds were cheering as the ship left the harbor in 1912.",
         "And then it all changed."]


@pytest.fixture(autouse=True)
def _original_set_after_each_test():
    prompt_set.use("")
    yield
    prompt_set.use("")


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _cand(n: int, title: str, reason: str, source: SourceKind = SourceKind.local) -> Candidate:
    return Candidate(id=f"shot_001_c{n}", source=source, local_path=f"c{n}.jpg", media="image", width=1920,
                     height=1080, title=title, reject_reason=reason, score=10.0)


def _shot(**kw: Any) -> Shot:
    d: dict[str, Any] = dict(
        id="shot_001", index=0, beat_id="b1", scene_id="s1", start=0.0, end=4.0, duration=4.0, type=ShotType.footage,
        intent="Wide shot of crowds on Market Street watching the fire in 1906, the date on screen",
        must_show=["Market Street", "burning buildings"], must_avoid=["modern cars"],
        queries=["San Francisco fire 1906 archival footage", "fire film"],
        candidates=[_cand(1, "Forest wildfire at night", "wrong_subject"),
                    _cand(2, "Market Street 1906 newsreel", "watermark")])
    d.update(kw)
    return Shot(**d)


def _script() -> Script:
    beat = Beat(id="b1", text="By noon the fire had reached Market Street.")
    return Script(title="The 1906 earthquake", scenes=[Scene(id="s1", title="The fire", purpose=ScenePurpose.act,
                                                              beats=[beat])])


class _Seats:
    def __init__(self, reply: Any):
        self.reply, self.calls = reply, []

    def llm_json(self, seat, task, system, user, stage, **kw):
        self.calls.append((seat, task, system, user))
        return self.reply

    def vision_json(self, seat, task, system, prompt, images, stage, **kw):
        self.calls.append((seat, task, system, prompt))
        return self.reply


def _ctx(seats: _Seats) -> SimpleNamespace:
    log = SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None)
    return SimpleNamespace(seats=seats, stage="judge", log=log, maybe_load=lambda *a: _script())


def _segment_call(shot: Shot, reply: Any) -> tuple[str, str, Any]:
    """(system, prompt, raw reply) of one frame chooser call, without drawing a contact sheet."""
    seats = _Seats(reply)
    old = (segment._state["seats"], segment.contact_sheet)
    segment._state["seats"], segment.contact_sheet = seats, lambda frames, out: out
    try:
        frames = [(12.0 * i, Path(f"f{i}.jpg")) for i in range(6)]
        if prompt_set.active() == "fable1":
            raw = segment.ask(frames, segment.subject_of(shot), "Old newsreel", 4.0)
        else:
            raw = segment.ask(frames, segment.subject_of(shot), "Old newsreel")
    finally:
        segment._state["seats"], segment.contact_sheet = old
    return seats.calls[0][2], seats.calls[0][3], raw


def _idea_queries(text: str, era: int | None = 1931, topic: str = "Zebra Topic is long") -> list[list[str]]:
    beat = Beat(id="b1", text=text)
    scene = Scene(id="s1", title="Chapter", purpose=ScenePurpose.act, beats=[beat])
    bc = I.BeatContext(beat=beat, scene=scene, era=era, topic=topic)
    ent = I.beat_entities(bc)
    return [i.queries for i in I.footage_ideas(bc, ent) + I.still_ideas(bc, ent)]


def _cases() -> dict[str, Any]:
    """Everything this group sends, built with the active prompt set. Long texts are stored as a hash."""
    out: dict[str, Any] = {}
    out["archive_query"] = [base.archive_query(q, 3) for q in QUERIES]
    out["archive_queries"] = [base.archive_queries(q, 3) for q in QUERIES]
    out["sent_query"] = [registry.sent_query(SimpleNamespace(keyword_words=3), q) for q in QUERIES[:3]]
    out["shot_queries"] = [registry.shot_queries(_shot(queries=[])), registry.shot_queries(_shot())]
    out["heuristic"] = dl.heuristic_queries(_shot(), "The fire")
    seats = _Seats({"queries": ["Market Street San Francisco fire April 1906", "fire film", "a", "b", "c", "d", "e"]})
    out["requery_reply"] = dl.requery_queries(_shot(), _ctx(seats), ["wrong_subject", "watermark"])
    out["requery_system"], out["requery_user"] = _h(seats.calls[0][2]), _h(seats.calls[0][3])
    system, prompt, _raw = _segment_call(_shot(), {"frames": [2], "best": 2})
    out["segment_subject"] = segment.subject_of(_shot())
    out["segment_system"], out["segment_prompt"] = _h(system), _h(prompt)
    out["ideas"] = [_idea_queries(t) for t in BEATS] + [_idea_queries(BEATS[1], era=None)]
    return out


GOLDEN = json.loads(r"""
{
 "archive_query": [
  "New York City",
  "National Atlas United",
  "German France May 1940",
  "star American flag",
  "Texas Longer Largest 1958",
  "Interstate traffic",
  "dog sled team",
  "people",
  "harbour",
  ""
 ],
 "archive_queries": [
  [
   "New York City"
  ],
  [
   "National Atlas United"
  ],
  [
   "German France May 1940",
   "German France May"
  ],
  [
   "star American flag"
  ],
  [
   "Texas Longer Largest 1958",
   "Texas Longer Largest"
  ],
  [
   "Interstate traffic"
  ],
  [
   "dog sled team"
  ],
  [
   "people"
  ],
  [
   "harbour"
  ],
  [
   ""
  ]
 ],
 "sent_query": [
  "New York City",
  "National Atlas United",
  "German France May 1940"
 ],
 "shot_queries": [
  [
   "Wide shot of crowds on Market Street watching"
  ],
  [
   "San Francisco fire 1906 archival footage",
   "fire film"
  ]
 ],
 "heuristic": [
  "San Francisco fire",
  "San Francisco",
  "Market Street",
  "burning buildings",
  "crowds Market Street watching",
  "fire"
 ],
 "requery_reply": [
  "Market Street San Francisco fire April 1906",
  "a",
  "b",
  "c",
  "d"
 ],
 "requery_system": "2c58ba3d557ea200",
 "requery_user": "8ebd18b276014c2c",
 "segment_subject": "Market Street, burning buildings; Wide shot of crowds on Market Street watching the fire in 1906, the date on screen",
 "segment_system": "4a4db6b8dac4e8a0",
 "segment_prompt": "e1c3e9cf9ff33b98",
 "ideas": [
  [
   [
    "steam locomotive river 1930s archival footage",
    "steam locomotive",
    "steam locomotive film",
    "steam locomotive river historical"
   ],
   [
    "river wide view 1930s archival footage",
    "river wide view film",
    "river wide view"
   ],
   [
    "steam locomotive river 1930s photograph",
    "steam locomotive photograph",
    "steam locomotive river historical"
   ],
   [
    "river photograph",
    "river 1930s",
    "river close up"
   ]
  ],
  [
   [
    "truck 1930s archival footage",
    "truck film",
    "truck historical"
   ],
   [
    "truck wide view 1930s archival footage",
    "truck wide view film",
    "truck wide view"
   ],
   [
    "truck 1930s photograph",
    "truck photograph",
    "truck historical"
   ],
   [
    "truck photograph",
    "truck 1930s",
    "truck close up"
   ]
  ],
  [
   [
    "crowds ship 1930s archival footage",
    "crowds film",
    "crowds ship historical"
   ],
   [
    "harbor 1930s archival footage",
    "harbor film",
    "harbor historical"
   ],
   [
    "crowds ship 1930s photograph",
    "crowds photograph",
    "crowds ship historical"
   ],
   [
    "ship photograph",
    "ship 1930s",
    "ship close up"
   ]
  ],
  [
   [
    "zebra topic 1930s archival footage",
    "zebra film",
    "zebra topic historical"
   ],
   [
    "topic wide view 1930s archival footage",
    "topic wide view film",
    "topic wide view"
   ],
   [
    "zebra topic 1930s photograph",
    "zebra photograph",
    "zebra topic historical"
   ],
   [
    "topic photograph",
    "topic 1930s",
    "topic close up"
   ]
  ],
  [
   [
    "truck footage",
    "truck documentary"
   ],
   [
    "truck wide view footage",
    "truck wide view"
   ],
   [
    "truck photograph",
    "truck documentary"
   ],
   [
    "truck photograph",
    "truck close up"
   ]
  ]
 ]
}
""")


# The search query builders are the default under every prompt set (docs/DECISIONS.md, Sourcing): with the
# setting empty they send the situation forms too, and GOLDEN keeps their original text only as the
# fallback evidence below.
SEARCH_DEFAULT = ("archive_query", "archive_queries", "sent_query", "shot_queries", "ideas")


def test_setting_empty_sends_exactly_the_original_text():
    assert prompt_set.active() == ""
    got = _cases()
    assert set(got) == set(GOLDEN)
    for name in GOLDEN:
        if name not in SEARCH_DEFAULT:
            assert got[name] == GOLDEN[name], name
    prompt_set.use("fable1")
    fable = _cases()
    for name in SEARCH_DEFAULT:
        assert got[name] == fable[name] != GOLDEN[name], name


def test_fable1_changes_every_rewritten_site():
    prompt_set.use("fable1")
    got = _cases()
    for name in ("archive_query", "archive_queries", "sent_query", "shot_queries", "heuristic", "requery_system",
                 "requery_user", "segment_subject", "segment_system", "segment_prompt", "ideas"):
        assert got[name] != GOLDEN[name], name


# ---------------------------------------------------------------- S3 archive query

def test_fable1_archive_query_keeps_the_name_whole_and_one_situation_word():
    prompt_set.use("fable1")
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


def test_fable1_archive_queries_fall_back_to_the_classic_forms():
    classic = dict(zip(QUERIES, GOLDEN["archive_queries"]))
    prompt_set.use("fable1")
    for q, old in classic.items():
        new = base.archive_queries(q, 3)
        assert new[0] == base.archive_query(q, 3)
        assert [x for x in new if x in old] == old  # nothing found today is lost, same order
        assert len(new) <= len(old) + 1 and len(set(new)) == len(new)


def test_fable1_cache_key_follows_the_sent_form():
    prompt_set.use("fable1")
    adapter = SimpleNamespace(keyword_words=3)
    assert registry.sent_query(adapter, QUERIES[0]) == "empty New York City Manhattan"
    assert registry.sent_query(SimpleNamespace(keyword_words=0), QUERIES[0]) == QUERIES[0]


# ---------------------------------------------------------------- S5 shot without queries

def test_fable1_shot_without_queries_searches_its_subject_not_the_shot_size():
    prompt_set.use("fable1")
    qs = registry.shot_queries(_shot(queries=[]))
    assert qs == ["crowds Market Street watching fire 1906", "Market Street burning buildings 1906"]
    assert registry.shot_queries(_shot()) == _shot().queries  # a shot with queries keeps them
    bare = _shot(queries=[], intent="Archival footage of people.", must_show=["people"])
    assert registry.shot_queries(bare) == ["Archival footage of people"]  # under two specific words: classic form


# ---------------------------------------------------------------- S1 requery prompt, S2 fallback

def test_fable1_requery_sends_the_new_system_and_the_fields_it_explains():
    prompt_set.use("fable1")
    shot = _shot(real_thing=RealThing(name="Market Street fire", kind="event", date="1906", place="San Francisco"))
    shot.candidates.append(_cand(3, "AI generated still", "ai_check: framing", SourceKind.ai_image))
    seats = _Seats({"queries": ["Market Street San Francisco fire April 1906", "San Francisco 1906 crowd street"]})
    assert dl.requery_queries(shot, _ctx(seats), []) == seats.reply["queries"]
    _seat, task, system, user = seats.calls[0]
    assert task == "requery" and system == dl.REQUERY_SYSTEM_FABLE1
    for line in ("Film: The 1906 earthquake", "Scene: The fire", "Narration: By noon the fire had reached Market Street.",
                 "Wanted as: film", "Real thing: Market Street fire (event, 1906, San Francisco)",
                 "Queries tried: San Francisco fire 1906 archival footage; fire film",
                 "- Forest wildfire at night (local: wrong_subject)", "- Market Street 1906 newsreel (local: watermark)"):
        assert line in user, line
    assert "AI generated still" not in user  # a generated picture is not a search result
    for field in ("Film:", "Scene:", "Narration:", "Shot:", "Wanted as:", "Real thing:", "Must show", "Must avoid",
                  "Queries tried:", "Found and rejected:"):
        assert field.rstrip(":") in system, field  # every field sent is explained


def test_fable1_requery_user_text_without_a_script_or_candidates():
    prompt_set.use("fable1")
    ctx = SimpleNamespace(maybe_load=lambda *a: None)
    user = dl.requery_user_fable1(_shot(candidates=[], type=ShotType.image), ctx)
    assert "Film:" not in user and "Narration:" not in user
    assert "Wanted as: still" in user and user.endswith("Found and rejected: nothing was found")


@pytest.mark.parametrize("name", ["", "fable1"])
def test_requery_reply_shape_is_read_the_same_under_both_sets(name):
    prompt_set.use(name)
    tried = _shot().queries[0]
    reply = {"queries": ["one new query here", tried, "", 7, "second new query"], "note": "ignored"}
    assert dl.requery_queries(_shot(), _ctx(_Seats(reply)), []) == ["one new query here", "second new query"]
    fallback = dl.requery_queries(_shot(), _ctx(_Seats({"queries": []})), [])
    assert fallback == dl.heuristic_queries(_shot(), "The fire")


def test_fable1_heuristic_queries_keep_the_year_and_never_send_a_bare_noun():
    prompt_set.use("fable1")
    qs = dl.heuristic_queries(_shot(), "The fire")
    assert qs and all("1906" in q for q in qs)
    assert all(len([w for w in q.split() if w.lower() not in base.GENERIC_WORDS and not w.isdigit()]) >= 2 for q in qs)
    bare = _shot(intent="Archival footage of people, 1950s.", must_show=["people"],
                 queries=["people 1950s archival footage", "people film", "people historical"])
    assert dl.heuristic_queries(bare, "") == []


# ---------------------------------------------------------------- S13 frame chooser

def test_fable1_segment_prompt_and_subject():
    prompt_set.use("fable1")
    shot = _shot(must_show=[], intent="A frozen shoreline in January, the date on screen, hinting at the long winter")
    assert segment.subject_of(shot) == "A frozen shoreline in January"
    two = _shot(must_show=[], intent="Wide shot of a house on a snowy lane, then a medium shot of a key handed over")
    assert segment.subject_of(two) == "Wide shot of a house on a snowy lane"
    thing = _shot(real_thing=RealThing(name="Troops on the beach", kind="event", date="1940", place="Calais"))
    assert segment.subject_of(thing) == "Troops on the beach (event, 1940, Calais)"  # the real thing form is kept
    system, prompt, raw = _segment_call(shot, {"frames": [2], "best": 2})
    assert system == segment.SYSTEM_FABLE1 and raw == {"frames": [2], "best": 2}
    assert prompt.startswith('6 numbered frames from one video titled "Old newsreel", in time order, about 12 seconds')
    assert "The shot is 4 seconds long." in prompt and "The shot needs: A frozen shoreline in January.\n" in prompt
    assert '"best": the best frame number (the setting frame when none counts), or 0 when no frame is from' in prompt
    assert "0 when none counts" not in prompt  # the reply line agrees with the setting rule above it


def test_segment_reply_parser_accepts_the_stored_shapes():
    assert segment.pick({"frames": [3, 1], "best": 3}, 6) == 2
    assert segment.pick({"frames": ["1"], "best": "1"}, 6) == 0  # numbers as strings (stored reply 0435f819)
    assert segment.pick({"frames": [], "best": 0}, 6) is None
    assert segment.pick({"frames": [0], "best": 0}, 6) is None
    assert segment.pick({"frames": [4, 5, 1, 2, 3, 6], "best": 9}, 6) == 3  # an invalid best falls to frames
    assert segment.pick({"best": 2}, 6) == 1 and segment.pick({}, 6) is None


def test_segment_answers_of_the_two_sets_are_stored_apart(tmp_path):
    settings = SimpleNamespace(source_cache_folder="cache", path=lambda folder: tmp_path / folder)
    old = segment._cache_path(settings, "youtube:abc", "Troops on the beach (event, 1940, Calais)")
    assert old.name == hashlib.sha1(b"youtube:abc|troops on the beach (event, 1940, calais)").hexdigest()[:24] + ".json"
    prompt_set.use("fable1")
    assert segment._cache_path(settings, "youtube:abc", "Troops on the beach (event, 1940, Calais)").name != old.name


# ---------------------------------------------------------------- S7 code-built ideas

def test_fable1_beat_name_does_not_join_two_sentences():
    assert I._beat_name("Dynamo. When Ramsay's staff ran the numbers, the port looked lost.", ["port"], []) == ""
    text = "Country that size changes the mail. Your mail carrier brings bills. In rural Alaska, mail comes by plane."
    assert I._beat_name(text, ["town"], []) == "Alaska"


def test_fable1_idea_queries_ask_by_situation():
    prompt_set.use("fable1")
    flat = lambda text, **kw: [q for qs in _idea_queries(text, **kw) for q in qs]  # noqa: E731
    truck = flat(BEATS[1], era=None)
    assert truck and all("Coldfoot" in q for q in truck)  # the name beside the noun, no decade label
    assert not any(w in q.split() for q in truck for w in ("2020s", "1930s"))
    ship = flat(BEATS[2])
    assert "crowds ship cheering 1912" in ship  # noun, action, the year the beat gives
    river = flat(BEATS[0])
    assert any("frozen" in q and "1930s" in q for q in river)  # season word and the era's decade for a past beat
    for q in truck + ship + river:
        specific = [w for w in q.split() if w.lower() not in base.GENERIC_WORDS]
        assert len(specific) >= 2, q  # never a noun and a medium word alone
    assert not any("zebra" in q.lower() for q in truck + ship + river)  # the topic is not appended
    assert _idea_queries(BEATS[3])  # a beat with no subject still gets its ideas and queries
    assert not any("Zebra Topic is long" in q for q in flat(BEATS[3]))  # the topic sentence is never the query


# ---------------------------------------------------------------- text rules

def _fable1_texts() -> dict[str, str]:
    prompt_set.use("fable1")
    seats = _Seats({"queries": ["x y z"]})
    dl.requery_queries(_shot(), _ctx(seats), [])
    system, prompt, _raw = _segment_call(_shot(), {"frames": [], "best": 0})
    return {"REQUERY_SYSTEM_FABLE1": dl.REQUERY_SYSTEM_FABLE1, "requery user": seats.calls[0][3],
            "SYSTEM_FABLE1": system, "segment prompt": prompt}


def test_fable1_texts_have_no_em_dash_and_name_no_test_film():
    for name, text in _fable1_texts().items():
        assert chr(0x2014) not in text and chr(0x2013) not in text, name
        assert "alaska" not in text.lower() and "dunkirk" not in text.lower(), name
        assert "CRITICAL" not in text and "IMPORTANT" not in text, name


def test_fable1_requery_examples_are_labelled_and_from_two_subjects():
    text = dl.REQUERY_SYSTEM_FABLE1
    assert text.count("Example (film: ") == 2
    first, second = text.split("Example (film: ")[1:]
    assert "San Francisco" in first and "trawler" in second and "San Francisco" not in second
    for ex in (first, second):  # each example reply is the shape the parser reads
        reply = json.loads(ex[ex.index("{"):ex.index("}") + 1])
        assert isinstance(reply["queries"], list) and len(reply["queries"]) == 3
    assert text.rstrip().endswith("best first.")  # the output format comes last


def test_fable1_texts_are_chosen_at_call_time_not_at_import():
    assert dl.REQUERY_SYSTEM != dl.REQUERY_SYSTEM_FABLE1 and segment.SYSTEM != segment.SYSTEM_FABLE1
    seats = _Seats({"queries": ["x y z"]})
    dl.requery_queries(_shot(), _ctx(seats), [])
    assert seats.calls[0][2] == dl.REQUERY_SYSTEM
    with pytest.raises(ValueError):
        prompt_set.use("fable2")
