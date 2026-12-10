"""Prompt set fable1, director and planner group (plan/prompts.py, plan/direct.py, plan/edit.py, shots/seat.py).

With the setting empty every builder sends exactly the text of origin/v2/fix (hashes pinned from that
commit); under fable1 the rewritten text is sent, it is clean, and the parsers read the reply shapes it
asks for. No model calls.
"""
import hashlib
import json

import pytest

from vidbush import prompt_set
from vidbush.plan import direct as D
from vidbush.plan import edit as E
from vidbush.plan import prompts as P
from vidbush.plan.clauses import segment
from vidbush.shots import seat as S

from test_plan_edit import AFTER_OPENING, jpg, picks, pool, recs, shots  # noqa: F401  (fixtures)
from test_plan_helpers import FakeSeats, build, seq
from test_shots_helpers import brand, doc_script, narrate, profile, research


@pytest.fixture(autouse=True)
def _original_set_after_each_test():
    prompt_set.use("")
    yield
    prompt_set.use("")


def fable1():
    prompt_set.use("fable1")


def sha(x) -> str:
    text = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- fixtures


def v2_scene():
    """Three clauses: c001 0 to 2.9 s, c002 2.9 to 5.9 s, c003 5.9 s to the end (about 3.6 s)."""
    script, nar = build([[seq("The ship sailed north from Seattle.", 0) + seq("It carried forty men to Norway.", 3.0)
                          + seq("In nineteen fifty-nine the port became a city.", 6.0)]])
    return script, nar, segment(script, nar)


SETTING = {"period": "1959", "season": "winter", "place": "the gulf", "circumstance": "a ship at sea"}
ANCHORS = {"c001": "ship", "c002": "forty men", "c003": "became a city"}


def reply() -> dict:
    return {"scene_purpose": "the voyage north",
            "clauses": [{"id": cid, "treatment": "picture", "subject": f"subject {cid}", "anchor": a,
                         "setting": dict(SETTING), "queries": {"stock": ["ship at sea"]}}
                        for cid, a in ANCHORS.items()]}


def by_id(r: dict, cid: str) -> dict:
    return next(p for p in r["clauses"] if p["id"] == cid)


EARLIER_PLANS = [{"scene": "s00", "scene_purpose": "the start", "clauses": [
    {"id": "c001", "treatment": "picture", "subject": "a harbour at dawn", "grammar": []},
    {"id": "c002", "treatment": "hold", "reason": "same harbour"},
    {"id": "c003", "treatment": "route_map", "subject": "the coast road", "grammar": ["hero"]},
    {"id": "c004", "treatment": "picture", "subject": "the mill gate", "grammar": [],
     "real_thing": {"name": "Harlan Mill", "kind": "place"}}]}]


def classic_inputs():
    script = doc_script(n_scenes=1, beats_per_scene=3)
    nar = narrate(script)
    spans = {k: tuple(v) for k, v in nar.beat_spans.items()}
    return script, spans


def classic_prompt() -> str:
    script, spans = classic_inputs()
    return S.director_prompt(script, spans, research(), profile(), brand(), S.chunk_beats(script)[0])


def open_clause_error(pool, recs) -> str:  # noqa: F811
    _, errors = E.check(picks({"pick": None}), shots([6.0], None, AFTER_OPENING), pool, recs, {}, 0)
    return errors[0]


def null_element_errors(pool, recs) -> list[str]:  # noqa: F811
    sh = shots([3.0])
    sh[0]["plan"].update(treatment="split_comparison", layout={"elements": [{"text": "x"}]})
    raw = picks({"pick": None, "loose": 1, "element_picks": [{"element": 0, "pick": None, "start": None}]})
    return E.check(raw, sh, pool, recs, {}, 0)[1]


def clip_time_error(pool, recs) -> str:  # noqa: F811
    _, errors = E.check(picks({"pick": 6, "start": 27.0}), shots([5.0]), pool, recs, {}, 0)
    return errors[0]


def default_hashes() -> dict[str, str]:
    """Every text this group sends with the setting empty. Runs unchanged on origin/v2/fix, which is where
    PINNED was taken (scratch/fable_prompts_director/pin.py)."""
    script, nar, cl = v2_scene()
    user = P.director_user(script, script.scenes[0], cl, D.earlier_summary(EARLIER_PLANS), 1, ["t1"])
    return {
        "v2_system": sha(P.DIRECTOR_SYSTEM), "v2_rules": sha(P.DIRECTOR_RULES), "v2_output": sha(P.OUTPUT_SHAPE),
        "v2_roles": sha(P.ELEMENT_ROLES), "v2_user": sha(user),
        "v2_retry": sha(P.director_retry(user, reply(), ["c001: subject is empty."])),
        "v2_earlier": sha(D.earlier_summary(EARLIER_PLANS)),
        "classic_system": sha(S.SYSTEM), "classic_summary": sha(S.SUMMARY_SYSTEM),
        "classic_rules": sha(S.DIRECTOR_RULES), "classic_schema": sha(S.MOTION_SCHEMA),
        "classic_user": sha(classic_prompt()),
    }


PINNED = {
    "v2_system": "d3d98ae020fd8044", "v2_rules": "d1af8dd566f62d7b", "v2_output": "3bc753125e460fa1", "v2_roles": "d5a92061992e76ae", "v2_user": "d3dadfde0694734c",
    "v2_retry": "560434287814d5aa", "v2_earlier": "5dacd626cb51f542", "classic_system": "58c9cc9d89a25af2", "classic_summary": "64eac64bb430d95e",
    "classic_rules": "cd0c2d5582668dcc", "classic_schema": "9f914b0b5ed9b594", "classic_user": "30d5e322242f37c0",
}

OPEN_ORIGINAL = ("c001: no pick, fitting, hold or loose, and no AI still may fill it; name the loose real asset "
                 "that best keeps the viewer in the story (its place, its people, its subject), unless every "
                 "asset would show the viewer something false.")
NULL_ELEMENT_ORIGINAL = ("c001: element pick {'element': 0, 'pick': None, 'start': None} names no element of "
                         "this layout or no asset.")
CLIP_ORIGINAL = ("c001: asset 6: start 27.0 s plus 5.0 s is outside the clip (10.0 to 30.0 s); give a start "
                 "inside the clip or pick another asset.")


# ---------------------------------------------------------------- the setting empty: the original text


def test_default_sends_the_original_text():
    assert default_hashes() == PINNED


def test_default_director_scene_request_and_retry_are_the_original():
    script, nar, cl = v2_scene()
    bad = reply()
    by_id(bad, "c002")["subject"] = ""
    seats = FakeSeats(llm=[bad, reply()])
    out = D.direct_scene(seats, script, script.scenes[0], cl, nar, [], 0, [])
    user = P.director_user(script, script.scenes[0], cl, [], 0, [])
    assert [c["user"] for c in seats.llm_calls] == [user, P.director_retry(user, bad, ["c002: subject is empty."])]
    assert "timing" not in user and out["unresolved"] == []


def test_default_picker_feedback_is_the_original(pool, recs):  # noqa: F811
    assert open_clause_error(pool, recs) == OPEN_ORIGINAL
    assert null_element_errors(pool, recs) == [NULL_ELEMENT_ORIGINAL]
    assert clip_time_error(pool, recs) == CLIP_ORIGINAL


# ---------------------------------------------------------------- fable1: the new text is sent


def test_fable1_v2_director_request_carries_the_new_text_and_word_timing():
    script, nar, cl = v2_scene()
    fable1()
    body = json.loads(P.director_user(script, script.scenes[0], cl, [], 0, [], nar))
    assert body["rules"] == P.DIRECTOR_RULES_FABLE1 and body["output"] == P.OUTPUT_SHAPE_FABLE1
    assert body["element_roles"] == P.ELEMENT_ROLES_FABLE1
    assert list(body) == list(json.loads(P.director_user(script, script.scenes[0], cl, [], 0, [])))
    # c001 runs to 2.9 s: 'The' is spoken at 0.0, 'Seattle.' at 2.5
    assert body["clauses"][0]["timing"] == "The=2.9 ship=2.4 sailed=1.9 north=1.4 from=0.9 Seattle=0.4"
    assert [set(c) for c in body["clauses"]] == [{"id", "start", "seconds", "text", "timing"}] * 3
    assert {k: v for k, v in P.ELEMENT_ROLES.items() if k != "formats"} == \
           {k: v for k, v in P.ELEMENT_ROLES_FABLE1.items() if k != "formats"}


def test_fable1_classic_director_request_carries_the_new_text():
    fable1()
    brief = json.loads(classic_prompt())
    assert brief["rules"] == S.DIRECTOR_RULES_FABLE1 and brief["motion_spec_schema"] == S.MOTION_SCHEMA_FABLE1
    assert brief["output"] == S.OUTPUT_EXAMPLE_FABLE1
    assert set(S.MOTION_SCHEMA_FABLE1["kinds"]) == set(S.MOTION_SCHEMA["kinds"])
    for kind, shape in S.MOTION_SCHEMA["kinds"].items():  # same payload keys, the map's view included
        assert set(S.MOTION_SCHEMA_FABLE1["kinds"][kind]) == set(shape), kind
    assert set(S.OUTPUT_EXAMPLE_FABLE1["ideas"][0]) == {"beat_id", "family", "intent", "must_show", "must_avoid",
                                                        "queries", "anchor", "overlay", "motion", "priority",
                                                        "opening_safe"}


def test_fable1_earlier_scenes_list_only_layouts_heroes_and_named_things():
    assert D.earlier_summary_fable1(EARLIER_PLANS) == [{"scene": "s00", "purpose": "the start", "showed": [
        {"id": "c003", "treatment": "route_map", "subject": "the coast road", "hero": True},
        {"id": "c004", "treatment": "picture", "subject": "Harlan Mill"}]}]
    assert len(json.dumps(D.earlier_summary_fable1(EARLIER_PLANS))) < len(json.dumps(D.earlier_summary(EARLIER_PLANS)))


def test_fable1_picker_feedback(pool, recs):  # noqa: F811
    fable1()
    msg = open_clause_error(pool, recs)
    assert "no AI still may fill" not in msg and "last resort" in msg and "loose" in msg
    assert null_element_errors(pool, recs) == []  # 'no asset for this element' is an answer
    assert clip_time_error(pool, recs) == CLIP_ORIGINAL.replace(
        "; give a start", "; a start from 10.0 to 25.0 s fits; give a start")
    sh = shots([3.0])
    sh[0]["plan"].update(treatment="split_comparison", layout={"elements": [{"text": "x"}]})
    _, errors = E.check(picks({"pick": None, "loose": 1, "element_picks": [{"element": 5, "pick": 1}]}),
                        sh, pool, recs, {}, 0)
    assert len(errors) == 1 and "names no element" in errors[0] and "{" not in errors[0]


# ---------------------------------------------------------------- fable1: the text is clean


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _strings(v)


def route_reply(anchor: str = "The ship", hold: bool = True) -> dict:
    r = reply()
    r["clauses"][0] = {"id": "c001", "treatment": "route_map", "presentation": "panel", "subject": "a ship at sea",
                       "anchor": "ship", "setting": dict(SETTING),
                       "layout": {"elements": [{"role": "route", "anchor": anchor,
                                                "text": "Port Hardy, British Columbia to Seattle, Washington by sea"}]}}
    if hold:
        r["clauses"][1] = {"id": "c002", "treatment": "hold", "reason": "the route stays up"}
    return r


def late_route() -> dict:
    """A route_map whose first word is spoken 1.9 s before the end of the 2.9 s shot."""
    r = route_reply(anchor="sailed north", hold=False)
    r["clauses"][0]["layout"]["elements"][0]["text"] = "Port Hardy to Seattle"
    return r


def fable1_texts(pool, recs) -> list[str]:  # noqa: F811
    """Every text the fable1 set adds: prompts, the retry message and the feedback sentences."""
    fable1()
    out = list(_strings([P.DIRECTOR_RULES_FABLE1, P.OUTPUT_SHAPE_FABLE1, P.ELEMENT_ROLES_FABLE1,
                         S.DIRECTOR_RULES_FABLE1, S.MOTION_SCHEMA_FABLE1, S.OUTPUT_EXAMPLE_FABLE1]))
    out.append(P.director_retry_fable1("", {}, []))
    out += [open_clause_error(pool, recs), clip_time_error(pool, recs)]
    sh = shots([3.0])
    sh[0]["plan"].update(treatment="split_comparison", layout={"elements": [{"text": "x"}]})
    out += E.check(picks({"pick": None, "loose": 1, "element_picks": [{"element": 5, "pick": 1}]}),
                   sh, pool, recs, {}, 0)[1]
    script, nar, cl = v2_scene()
    out += D.validate(late_route(), cl, nar)[1]
    return out


def test_fable1_text_has_no_em_dash_and_names_no_test_film(pool, recs):  # noqa: F811
    texts = fable1_texts(pool, recs)
    assert len(texts) > 60
    for t in texts:
        assert chr(0x2014) not in t, t
        for word in ("alaska", "dunkirk", "panama", "colon", "musher", "sled"):
            assert word not in t.lower().replace("colons", ""), (word, t[:80])


def test_fable1_examples_are_labelled_and_come_in_pairs():
    for rules in (P.DIRECTOR_RULES_FABLE1, P.ELEMENT_ROLES_FABLE1["formats"], S.DIRECTOR_RULES_FABLE1):
        for rule in rules:
            n = rule.lower().count("example")
            assert n == 0 or n >= 2, rule[:80]
            assert "e.g." not in rule


def test_fable1_rules_carry_the_rulings_that_belong_to_the_director():
    v2 = " ".join(P.DIRECTOR_RULES_FABLE1)
    for words in ("Never a stretch of the narration typed out",  # A
                  "a neighbouring picture held on, up to 7 s", "at most 2 in a row and at most 4 s each",  # B
                  "period, season, setting or circumstance disagrees",  # C
                  "Panel is the default",  # D
                  "shown whole or not at all", "3 s or more left",  # E
                  "a cut face is refused",  # F
                  "at most two shots in a row", "never within a minute",  # G
                  "first 60 seconds"):  # H
        assert words in v2, words
    classic = " ".join(S.DIRECTOR_RULES_FABLE1)
    for words in ("never the narration's point in its own or in other words",  # A
                  "not by a shared noun",  # C
                  "that is the default",  # D
                  "at least 3 seconds or not at all",  # E
                  "never so close that the frame cuts the face",  # F
                  "at most two shots in a row and is not shown again within a minute",  # G
                  "first 60 seconds are the strongest stretch"):  # H
        assert words in classic, words
    assert "in different words" not in classic and "exactly 1 footage idea" in classic


# ---------------------------------------------------------------- the parsers read the reply shapes


def lean_reply() -> dict:
    """The shape fable1 asks for: only the fields that apply; a hold is id, treatment and reason."""
    r = reply()
    by_id(r, "c002").clear()
    by_id(r, "c001").update(id="c001")
    r["clauses"][1].update(id="c002", treatment="hold", reason="same ship")
    return r


@pytest.mark.parametrize("name", ["", "fable1"])
def test_validate_reads_a_reply_with_and_without_the_optional_fields(name):
    script, nar, cl = v2_scene()
    prompt_set.use(name)
    plans, errors = D.validate(lean_reply(), cl, nar)
    assert errors == [] and [p["treatment"] for p in plans] == ["picture", "hold", "picture"]
    full = reply()
    for p in full["clauses"]:
        p.update(reason="", presentation="", presentation_reason="", medium="either", real_thing=None,
                 layout=None, grammar=[], grammar_note="", callback_to="")
    plans, errors = D.validate(full, cl, nar)
    assert errors == [] and all(p["real_thing"] is None and p["grammar"] == [] for p in plans)


def name_card_reply() -> dict:
    r = reply()
    by_id(r, "c001").update(treatment="hold", reason="x")  # replaced below: c001 stays the head
    r["clauses"][0] = {"id": "c001", "treatment": "name_card", "subject": "portrait of the captain",
                       "anchor": "ship", "setting": dict(SETTING), "reason": "introduced by name",
                       "real_thing": {"name": "Marie Okafor", "kind": "person"},
                       "layout": {"elements": [
                           {"role": "portrait", "text": "Marie Okafor", "anchor": "The ship",
                            "picture_subject": "Marie Okafor, head and shoulders, whole face"},
                           {"role": "name", "text": "Marie Okafor", "anchor": "The ship"},
                           {"role": "role", "text": "Captain", "anchor": "sailed north"}]}}
    r["clauses"][1] = {"id": "c002", "treatment": "hold", "reason": "still the captain"}
    return r


def test_name_card_portrait_text_as_the_format_line_asks_validates():
    script, nar, cl = v2_scene()
    assert "portrait: picture_subject asks for the portrait and text is the person's name" in \
        " ".join(P.ELEMENT_ROLES_FABLE1["formats"])
    fable1()
    assert D.validate(name_card_reply(), cl, nar)[1] == []


def test_a_route_line_is_machine_text_under_fable1_only():
    script, nar, cl = v2_scene()
    assert any("is over 6 words" in e for e in D.validate(route_reply(), cl, nar)[1])
    fable1()
    assert D.validate(route_reply(), cl, nar)[1] == []
    r = route_reply()
    r["clauses"][0]["layout"]["elements"][0]["role"] = "place"  # typed text keeps the limit
    assert any("is over 6 words" in e for e in D.validate(r, cl, nar)[1])


def test_a_layout_with_under_3_s_from_its_first_word_is_sent_back_under_fable1_only():
    script, nar, cl = v2_scene()
    assert D.validate(late_route(), cl, nar)[1] == []  # 'sailed' at 1.0 s, the shot ends at 2.9 s
    fable1()
    errors = D.validate(late_route(), cl, nar)[1]
    assert len(errors) == 1 and errors[0].startswith("c001: the route_map is on screen 2.")  # 0.25 s lead
    held = route_reply(anchor="sailed north")  # the hold extends the shot to 5.9 s
    assert D.validate(held, cl, nar)[1] == []


def test_merge_retry_keeps_unchanged_clauses_and_reads_a_whole_reply_too():
    ids = ["c001", "c002", "c003"]
    prev = reply()
    fix = {"scene_purpose": "the voyage north", "clauses": [dict(by_id(reply(), "c002"), subject="forty men on deck")]}
    out = D.merge_retry(prev, fix, ids)
    assert [c["id"] for c in out["clauses"]] == ids and by_id(out, "c002")["subject"] == "forty men on deck"
    assert by_id(out, "c001") == by_id(prev, "c001")
    whole = reply()
    by_id(whole, "c003")["subject"] = "changed"
    assert D.merge_retry(prev, whole, ids) == whole
    assert D.merge_retry("not json", whole, ids) == whole and D.merge_retry(prev, None, ids) is None
    extra = {"clauses": [{"id": "c009", "treatment": "picture"}]}
    assert [c["id"] for c in D.merge_retry(prev, extra, ids)["clauses"]] == ids
    timed = reply()  # an element time from the earlier validate pass is not carried into the merged reply
    by_id(timed, "c001")["layout"] = {"elements": [{"role": "place", "text": "Seattle", "anchor": "Seattle", "at": 2.5}]}
    assert "at" not in by_id(D.merge_retry(timed, fix, ids), "c001")["layout"]["elements"][0]


def test_fable1_retry_asks_for_the_changed_clauses_and_the_scene_is_merged():
    script, nar, cl = v2_scene()
    fable1()
    bad = reply()
    by_id(bad, "c002")["subject"] = ""
    fix = {"scene_purpose": "the voyage north", "clauses": [dict(by_id(reply(), "c002"))]}
    seats = FakeSeats(llm=[bad, fix])
    out = D.direct_scene(seats, script, script.scenes[0], cl, nar, [], 0, [])
    assert out["unresolved"] == [] and [p["id"] for p in out["clauses"]] == ["c001", "c002", "c003"]
    assert out["clauses"][1]["subject"] == "subject c002" and out["clauses"][0]["subject"] == "subject c001"
    retry = seats.llm_calls[1]["user"]
    assert "only the clauses you change" in retry and "every clause again" not in retry
    assert "timing" in seats.llm_calls[0]["user"]
    # a reply that did not parse cannot be patched: the original whole-reply retry is sent
    seats = FakeSeats(llm=["not json", reply()])
    assert D.direct_scene(seats, script, script.scenes[0], cl, nar, [], 0, [])["unresolved"] == []
    assert "every clause again" in seats.llm_calls[1]["user"]


def test_classic_parser_reads_a_map_without_centre_or_zoom_and_a_plain_idea():
    script, spans = classic_inputs()
    beat = script.scenes[0].beats[0]
    plain = {"beat_id": beat.id, "family": "footage", "intent": "a wide view of a harbour at dawn",
             "must_show": ["harbour"], "must_avoid": [], "queries": ["harbour dawn 1950s", "harbour"],
             "anchor": "", "overlay": None, "motion": None, "priority": 1.0, "opening_safe": True}
    idea = S.validate_idea(plain, {beat.id}, None, {beat.id: 6.0}, {beat.id: beat.text})
    assert idea is not None and idea.overlay is None
    # the output example's description strings, copied by mistake, are never read as a spec
    copied = dict(plain, overlay=S.OUTPUT_EXAMPLE_FABLE1["ideas"][0]["overlay"])
    assert S.validate_idea(copied, {beat.id}, None, {beat.id: 6.0}, {}).overlay is None
    payload = {"markers": [{"place": "Seattle", "label": "Seattle"}, {"place": "Portland", "label": "Portland"}],
               "routes": [], "shaded_regions": []}
    assert set(payload) <= set(S.MOTION_SCHEMA_FABLE1["kinds"]["map"])
    mapped = S.validate_idea(dict(plain, family="motion", motion={"kind": "map", "payload": payload}),
                             {beat.id}, None, {beat.id: 6.0}, {})
    assert mapped is not None and len(mapped.motion.payload["markers"]) == 2  # the code frames the map itself
    assert -90 <= mapped.motion.payload["center"][0] <= 90
    # the schema's view placeholders, copied as they stand, read as no view and never lose the idea
    copied_view = dict(payload, center=S.MOTION_SCHEMA_FABLE1["kinds"]["map"]["center"],
                       zoom=S.MOTION_SCHEMA_FABLE1["kinds"]["map"]["zoom"])
    assert S.validate_idea(dict(plain, family="motion", motion={"kind": "map", "payload": copied_view}),
                           {beat.id}, None, {beat.id: 6.0}, {}) is not None


def test_the_map_view_is_asked_for_because_it_tells_towns_of_one_name_apart():
    """Why the fable1 schema keeps center and zoom: without the view the best known homonym is drawn."""
    script, spans = classic_inputs()
    beat = script.scenes[0].beats[0]

    def wellington(**view):
        payload = {"markers": [{"place": "Wellington", "label": "Wellington"},
                               {"place": "Wichita", "label": "Wichita"}], "routes": [], "shaded_regions": [], **view}
        idea = S.validate_idea({"beat_id": beat.id, "family": "motion", "intent": "a map of the plains",
                                "must_show": [], "must_avoid": [], "queries": [], "anchor": "", "overlay": None,
                                "motion": {"kind": "map", "payload": payload}, "priority": 1.0, "opening_safe": False},
                               {beat.id}, None, {beat.id: 6.0}, {})
        return next(m["lat"] for m in idea.motion.payload["markers"] if m["label"] == "Wellington")

    assert wellington(center=[37.5, -97.3], zoom=7) > 30  # the Kansas town beside Wichita
    assert wellington() < 0  # no view: the capital of New Zealand
    assert "center" in S.MOTION_SCHEMA_FABLE1["kinds"]["map"] and "same name" in " ".join(S.DIRECTOR_RULES_FABLE1)
