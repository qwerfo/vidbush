"""Prompt set fable1 for the picker group: the picker prompt and the ladder's restate prompt.

With the setting empty every builder returns the original text (hashes taken from origin/v2/fix); under
fable1 the rewritten text is sent; the rewritten texts are general and free of the em dash; the parsers
(plan/edit.check and Ladder._apply_restate) accept the reply shapes the rewritten prompts show.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from vidbush import prompt_set
from vidbush.judge import ladder as L
from vidbush.judge import pick_prompts as PP
from vidbush.plan import edit as E
from vidbush.plan import vocab as V

from test_picker import named, narration, restated, run_ladder
from test_plan_edit import jpg, picks, pool, recs, shots  # noqa: F401  (fixtures)

EM_DASH = chr(0x2014)
FILMS = ("alaska", "dunkirk")  # the two test films: no prompt may lean on either

# sha256[:16] of each original text, computed from origin/v2/fix:vidbush/judge/pick_prompts.py
# (scratch/fable_prompts_picker/rw/hashes.py); a list or dict is hashed as json.dumps(x, ensure_ascii=False)
ORIGINAL = {
    "PICK_SYSTEM": "be92ee83e2fcc881", "PICK_RULES": "5c9262201417b239", "PICK_OUTPUT": "cba00722d0920042",
    "RESTATE_SYSTEM": "a9c2df4f8bb16ba1", "RESTATE_KINDS": "f656b178f332843f",
    "RESTATE_RULES": "1242d2bf1800b23b", "RESTATE_OUTPUT": "bba741ecfa26f945",
    "pick_prompt": "24a72ce6647ce8ac", "pick_retry": "7849987b03558e02", "restate_prompt": "1b574c0369d31d76",
}
CLAUSES = [{"clause": "c001", "words": "the mill closed"}]
ASSETS = [{"n": 1, "shows": "a mill", "facts": {"title": "Mill", "size": "1x1"}}]
PREVIOUS = [{"words": "before", "picture": "a river"}]


def h(x) -> str:
    text = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@pytest.fixture(autouse=True)
def original_set_after():
    prompt_set.use("")
    yield
    prompt_set.use("")


def built() -> dict[str, str]:
    p = PP.pick_prompt("purpose", CLAUSES, ASSETS, PREVIOUS, "1 image")
    return {"pick_prompt": p, "pick_retry": PP.pick_retry(p, {"picks": []}, ["c001: x"]),
            "restate_prompt": PP.restate_prompt("purpose", CLAUSES, [{"n": 1, "used": False}])}


# ---------------------------------------------------------------- the setting empty: the original text


def test_setting_empty_sends_the_original_text():
    now = {k: h(getattr(PP, k)) for k in ORIGINAL if k.isupper()}
    now.update({k: h(v) for k, v in built().items()})
    assert now == ORIGINAL


def test_setting_empty_ladder_sends_the_original_restate_call(pool, recs):
    sh = shots([3.0])
    used = {E.asset_key(pool[0]): "c000"}
    bad = restated(3)  # an AI still beneath: one problem, so the repair message is built
    e, seats, _ = run_ladder(sh, pool, recs, picks(None), llm=[bad, bad], used_before=used)
    row = dict(E.clause_row(sh[0], narration(sh)), why_nothing="")
    rows = [{"n": n, "media": c.media, "shows": "", "title": c.title[:100], "used": n == 1}
            for n, c in enumerate(pool, 1) if not E.is_ai(c)]
    base = json.dumps({"scene_purpose": "a river", "clauses_with_nothing": [row], "pool": rows,
                       "kinds": PP.RESTATE_KINDS, "rules": PP.RESTATE_RULES, "output": PP.RESTATE_OUTPUT},
                      ensure_ascii=False)
    first, second = seats.llm_calls
    assert first["system"] == second["system"] == PP.RESTATE_SYSTEM
    assert first["user"] == base and "temperature" not in first
    assert second["user"] == (base + "\n\nYour previous reply and the problems found in it:\n" + str(bad)
                              + "\n\nProblems:\n- c001: beneath must be a real asset number from the pool.")


def test_setting_empty_keeps_a_one_place_route_map(pool, recs, monkeypatch):
    monkeypatch.setattr(L, "place_resolves", lambda name: True)
    reply = {"restated": [{"clause": "c001", "kind": "route_map", "places": ["Lisbon, Portugal"], "reason": "r"}]}
    e, _, _ = run_ladder(shots([3.0]), pool, recs, picks(None), llm=[reply])
    assert e["picks"][0]["filled_by"] == "restate"


# ---------------------------------------------------------------- fable1: the new text is sent


def fable1_texts() -> dict[str, str]:
    prompt_set.use("fable1")
    try:
        out = built()
    finally:
        prompt_set.use("")
    out.update(PICK_BRIEF=PP.PICK_BRIEF_FABLE1, PICK_RULES=json.dumps(PP.PICK_RULES_FABLE1, ensure_ascii=False),
               PICK_OUTPUT=json.dumps(PP.PICK_OUTPUT_FABLE1, ensure_ascii=False),
               RESTATE_SYSTEM=PP.RESTATE_SYSTEM_FABLE1, RESTATE_BRIEF=PP.RESTATE_BRIEF_FABLE1,
               RESTATE_KINDS=json.dumps(PP.RESTATE_KINDS_FABLE1, ensure_ascii=False),
               RESTATE_RULES=json.dumps(PP.RESTATE_RULES_FABLE1, ensure_ascii=False),
               RESTATE_OUTPUT=json.dumps(PP.RESTATE_OUTPUT_FABLE1, ensure_ascii=False))
    return out


def test_fable1_pick_prompt_puts_rules_before_data_and_the_format_last():
    p = fable1_texts()["pick_prompt"]
    assert p.startswith(PP.PICK_BRIEF_FABLE1) and h(p) != ORIGINAL["pick_prompt"]
    assert all(r in p for r in PP.PICK_RULES_FABLE1)
    assert p.index("How to decide.") < p.index("\nclauses:\n") < p.index("\nassets:\n") < p.index("Reply format.")
    assert p.endswith('reply {"picks": []} and nothing else.')
    assert json.dumps(CLAUSES[0], ensure_ascii=False, separators=(",", ":")) in p


def test_fable1_an_empty_pool_is_said_in_words_and_still_asks_for_every_row():
    prompt_set.use("fable1")
    p = PP.pick_prompt("purpose", CLAUSES, [], [], "0 images")
    assert "assets:\n(none: no asset was found for this scene." in p and "search_again.)" in p
    assert "previous_scene_last_picks:\n(none)\n" in p
    # the sentence for a request cut at the front names the clauses only, so an empty pool does not trigger it
    assert "without its clauses, reply" in p and "or its assets" not in p
    assert "pool:\n(none)\n" in PP.restate_prompt("purpose", CLAUSES, [])


def test_fable1_states_what_code_refuses_beyond_the_limits():
    rules = " ".join(PP.PICK_RULES_FABLE1)
    assert f"refuses any pick on a clause longer than {V.HOLD_MAX_S:g} s" in rules
    assert "low_resolution" in rules and "can only be a pick" in rules and "plain picture clause" in rules
    for field in ("medium", "grammar", "element_pictures", "needs_document_pick", "passages"):
        assert field in PP.PICK_BRIEF_FABLE1


def test_fable1_asset_rows_drop_only_what_the_picker_cannot_use():
    rec = {"n": 1, "shows": "x", "facts": {"title": "T", "size": "1x1", "licence": "CC BY",
                                           "page_url": "https://youtu.be/abc", "date": "1931"}}
    web = {"n": 2, "facts": {"page_url": "https://archive.example/harlan-mill-flood"}}
    assert PP._lean(rec) == {"n": 1, "shows": "x", "facts": {"title": "T", "date": "1931"}}
    assert PP._lean(web) == web  # a page address with words in it may be quoted as identity
    assert "size" in rec["facts"]  # the caller's record is not changed


def test_fable1_retry_keeps_the_format_and_carries_the_new_prompt():
    t = fable1_texts()
    assert t["pick_retry"].startswith(t["pick_prompt"]) and "Problems:\n- c001: x" in t["pick_retry"]


def test_fable1_restate_prompt_has_the_current_kinds_only():
    p = fable1_texts()["restate_prompt"]
    assert p.startswith(PP.RESTATE_BRIEF_FABLE1) and "text_over_footage" not in p
    assert set(PP.RESTATE_KINDS_FABLE1) == set(PP.RESTATE_KINDS)  # _apply_restate checks against the original
    assert all(f"- {k}: " in p for k in PP.RESTATE_KINDS)
    assert p.endswith('reply {"restated": []} and nothing else.')


@pytest.mark.parametrize("name", sorted(fable1_texts()))
def test_fable1_texts_are_general_and_have_no_em_dash(name):
    text = fable1_texts()[name]
    assert EM_DASH not in text
    assert not any(f in text.lower() for f in FILMS)


def test_fable1_examples_are_labelled_and_come_in_pairs():
    for rule in PP.PICK_RULES_FABLE1 + PP.RESTATE_RULES_FABLE1:
        n = rule.count("Example (invented)")
        assert n in (0, 2), rule[:60]
        assert rule.lower().count("example") == n  # no unlabelled example
    p = fable1_texts()
    assert p["pick_prompt"].count("Example row") == 2 and p["restate_prompt"].count("Example row") == 3
    assert {r["kind"] for r in PP.RESTATE_OUTPUT_FABLE1["restated"]} <= set(PP.RESTATE_KINDS) | {None}


def test_fable1_states_the_limits_code_applies():
    rules = " ".join(PP.PICK_RULES_FABLE1)
    for limit in (V.HOLD_FILL_MAX_S, V.AI_OPENING_S, V.AI_HOLD_MAX_S, V.REPEAT_GAP_S, V.HOLD_MAX_S):
        assert f"{limit:g} s" in rules or f"under {limit:g}" in rules
    assert "at_s under 60" in rules and "A date alone is not identity" in rules


# ---------------------------------------------------------------- the parsers read the shapes shown


def test_pick_example_rows_have_the_fields_the_parser_reads(pool, recs):
    old_keys = set(PP.PICK_OUTPUT["picks"][0])
    rows = PP.PICK_OUTPUT_FABLE1["picks"]
    assert all(set(r) == old_keys and set(r) <= set(E.PICK_KEYS) | {"clause"} for r in rows)
    raw = {"picks": [dict(rows[0], clause="c001", pick=1, start=None, label=""),
                     dict(rows[1], clause="c002", fitting=2)]}
    out, errors = E.check(raw, shots([3.0, 3.0]), pool, recs, {}, 0)
    assert errors == [] and out[0]["_cand"].id == "real1" and out[1]["pick"] is None and out[1]["fitting"] == 2


@pytest.mark.parametrize("setting", ["", "fable1"])
def test_the_reply_for_a_request_without_its_data_is_read_without_error(pool, recs, setting):
    prompt_set.use(setting)
    out, errors = E.check({"picks": []}, shots([3.0]), pool, recs, {}, 0)
    assert len(out) == 1 and out[0]["pick"] is None and errors
    e, _, _ = run_ladder(shots([3.0]), pool, recs, picks(None), llm=[{"restated": []}])
    assert e["restate_attempts"] == [{"attempt": 0, "errors": []}] and e["picks"][0]["filled_by"] != "restate"


@pytest.mark.parametrize("setting", ["", "fable1"])
def test_restate_example_rows_are_read_with_and_without_the_empty_fields(pool, recs, setting, monkeypatch):
    monkeypatch.setattr(L, "place_resolves", lambda name: True)
    prompt_set.use(setting)
    number, route, null = PP.RESTATE_OUTPUT_FABLE1["restated"]
    e, _, _ = run_ladder(shots([3.0]), pool, recs, picks(None), llm=[{"restated": [dict(null, clause="c001")]}])
    assert e["restate_attempts"][0]["errors"] == [] and e["picks"][0]["filled_by"] != "restate"
    e, _, _ = run_ladder(shots([3.0]), pool, recs, picks(None), llm=[{"restated": [dict(route, clause="c001")]}])
    assert e["picks"][0]["filled_by"] == "restate" and e["shots"][0]["plan"]["treatment"] == "route_map"
    e, _, _ = run_ladder(shots([3.0]), pool, recs, picks(None),
                         llm=[{"restated": [dict(number, clause="c001", beneath=6, anchor="river")]}])
    assert e["picks"][0]["filled_by"] == "restate" and e["picks"][0]["_cand"].id == "vid6"


# ---------------------------------------------------------------- fable1 in the ladder


def test_fable1_restate_call_carries_the_facts_code_checks(pool, recs):
    prompt_set.use("fable1")
    recs["vid6"]["source_facts"]["title"] = "Juneau Harbour river"
    recs["vid6"]["visual"].update(place="a harbour", period="1930s", look="archival film")
    used = {E.asset_key(pool[0]): "c000"}
    bad = restated(2)  # a real photograph whose record does not name the real thing
    e, seats, _ = run_ladder(named(shots([3.0])), pool, recs, picks(None), llm=[bad, restated(6)], used_before=used)
    first, second = seats.llm_calls
    assert first["system"] == PP.RESTATE_SYSTEM_FABLE1 and first["temperature"] == 0.1
    user = first["user"]
    assert user.startswith(PP.RESTATE_BRIEF_FABLE1) and '"names_it":[6]' in user
    assert '{"n":1,' not in user and '"used"' not in user  # a used asset is not offered at all
    assert '"place":"a harbour","period":"1930s","look":"archival film"' in user and '"clip_s":20.0' in user
    assert EM_DASH not in user + second["user"]
    assert "Previous reply:\n" + json.dumps(bad, ensure_ascii=False) in second["user"]  # JSON, not a Python repr
    assert "names_it assets, or a route_map, or set kind null" in second["user"]
    assert e["picks"][0]["filled_by"] == "restate" and e["picks"][0]["_cand"].id == "vid6"


def test_fable1_asks_for_no_layout_under_3_s(pool, recs):
    prompt_set.use("fable1")
    e, seats, _ = run_ladder(shots([V.LAYOUT_MIN_S - 0.5]), pool, recs, picks(None), llm=[])
    assert seats.llm_calls == [] and e["picks"][0]["filled_by"] != "restate"


def test_fable1_refuses_a_route_map_with_one_place(pool, recs, monkeypatch):
    monkeypatch.setattr(L, "place_resolves", lambda name: True)
    prompt_set.use("fable1")
    reply = {"restated": [{"clause": "c001", "kind": "route_map", "places": ["Lisbon, Portugal"], "reason": "r"}]}
    e, _, _ = run_ladder(shots([3.0]), pool, recs, picks(None), llm=[reply, reply])
    assert any("two or more places" in x for x in e["restate_attempts"][0]["errors"])
    assert e["picks"][0]["filled_by"] != "restate"
