"""Graphics proposed by the director seat and the checks that keep them true (vidbush/shots/propose.py)."""
from __future__ import annotations

from vidbush.models import FactCard, LayoutKind
from vidbush.providers.base import ProviderError
from vidbush.shots import graphics as G
from vidbush.shots import propose as P
from vidbush.util import NullLogger
from test_shots_placing import film


def one(text: str, kind: str, *elements: tuple[str, str, str], **more):  # noqa: ANN003, ANN202
    """(graphic or None, reasons) for one proposal on a one-beat script."""
    script, nar, spans = film([text])
    beat = script.beats()[0].id
    item = {"beat": beat, "kind": kind, "purpose": "Shows it", "worth": 4,
            "elements": [{"role": r, "text": t, "anchor": a} for r, t, a in elements], **more}
    got, why = P.checked(P.Proposed(graphics=[item]), G._Reader(nar), script, None, spans)
    return (got[0] if got else None), " ".join(why)


def texts(g: G.Graphic) -> list[str]:
    return [e.text for e in g.spec.elements]


HIVE = "A summer hive holds about fifty thousand bees. By midwinter, ten thousand bees are left."


def test_a_figure_is_written_as_it_is_spoken() -> None:
    g, _why = one(HIVE, "bar_chart", ("bar", "Summer: 50,000", "about fifty thousand"), ("bar", "Midwinter: 10,000", "ten thousand"))
    assert texts(g) == ["Summer: about 50,000", "Midwinter: 10,000"] and "bees" in g.spec.title.lower()
    g, _why = one("The night fell to minus forty degrees. By noon it was ten degrees.", "bar_chart",
                  ("bar", "Night: 40 degrees", "minus forty degrees"), ("bar", "Noon: 10 degrees", "ten degrees"))
    assert texts(g)[0] == "Night: -40 degrees"


def test_a_figure_nobody_says_takes_its_element_away() -> None:
    g, why = one(HIVE, "bar_chart", ("bar", "Summer: 50,000 bees", "about fifty thousand"), ("bar", "Midwinter: 9,000 bees", "ten thousand"))
    assert "'9,000' is not spoken" in why and g.spec.kind.value == "fact_tile" and texts(g)[0] == "About 50,000 bees"
    g, why = one(HIVE, "fact_tile", ("value", "80% fewer bees", "ten thousand bees"))
    assert g is None and "not spoken" in why


def test_different_measures_are_never_one_chart() -> None:
    g, why = one("The dam is ninety feet high. It holds forty tons of silt.", "bar_chart",
                 ("bar", "Dam: 90 feet", "ninety feet"), ("bar", "Silt: 40 tons", "forty tons"))
    assert g is None and "different measures" in why


def test_labels_are_short_true_and_no_sentence() -> None:
    for text, reason in (("The hive was very quiet then", "sentence"), ("Hives of the Loire", "not in the script"),
                         ("Fear and silence", "not in the script")):
        g, why = one(HIVE, "fact_tile", ("value", "50,000 bees", "fifty thousand bees"), ("label", text, "fifty thousand bees"))
        assert reason in why and (g is None or text not in texts(g)), why


def test_an_anchor_is_spoken_words_and_elements_follow_the_voice() -> None:
    g, _why = one(HIVE, "bar_chart", ("bar", "Midwinter: 10,000", "ten thousand"), ("bar", "Summer: 50,000", "about fifty thousand"))
    assert texts(g) == ["Summer: about 50,000", "Midwinter: 10,000"]
    g, why = one(HIVE, "bar_chart", ("bar", "Midwinter: 10,000", "ten thousand"), ("bar", "Summer: 50,000", "in the long summer"))
    assert texts(g)[0] == "Summer: about 50,000"  # the figure itself says where it belongs
    g, why = one(HIVE, "bar_chart", ("bar", "Midwinter: 10,000", "ten thousand"), ("bar", "Summer: 70,000", "in the long summer"))
    assert "'in the long summer' is not spoken there" in why and g.spec.kind.value == "fact_tile"  # one bar left is a tile


def test_a_chain_needs_the_script_to_state_the_cause() -> None:
    parts = [("cause", "Dam silted up", "the dam silted up"), ("cause", "Fields dried out", "fields dried out"), ("cause", "Nothing to grind", "the mill had nothing")]
    g, _why = one("Because the dam silted up, the fields dried out, and so the mill had nothing to grind.", "cause", *parts)
    assert g.spec.kind == LayoutKind.step_chain and len(g.spec.elements) == 3
    g, why = one("One spring the dam silted up. The fields dried out. That year the mill had nothing to grind.", "cause", *parts)
    assert g is None and "cause" in why


def test_a_share_keeps_its_question_only_with_an_answer() -> None:
    g, why = one("How many of them came home by boat? Of every ten, seven came by boat.", "share", ("group", "By boat: ?", "came home by boat"))
    assert g is None and "no graphic answers" in why
    g, _why = one("Of every ten sailors, seven came by boat.", "share", ("group", "By boat: 7 of 10", "seven came by boat"))
    assert texts(g) == ["By boat: 7 of 10"]


def test_an_unknown_place_gets_no_map() -> None:
    g, why = one("The road runs from Bergen to Qualthorpe.", "route_map", ("place", "Bergen", "from Bergen"),
                 ("place", "Qualthorpe", "to Qualthorpe"), ("route", "Bergen to Qualthorpe by road", "to Qualthorpe"))
    assert g is None and "known" in why


class Seat:
    def __init__(self, reply) -> None:  # noqa: ANN001
        self.reply, self.asked = reply, 0

    def llm_json(self, role, task, system, user, stage):  # noqa: ANN001, ANN201
        if task != P.TASK:
            return {"summary": "Bees."}
        self.asked += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_answers_are_kept_and_asked_once(tmp_path) -> None:  # noqa: ANN001
    script, _nar, _spans = film([HIVE])
    seat = Seat({"graphics": [{"beat": "b001"}], "emotional_beats": []})
    assert len(P.propose(script, None, seat, NullLogger(), tmp_path).graphics) == 1
    assert len(P.propose(script, None, seat, NullLogger(), tmp_path).graphics) == 1 and seat.asked == 1
    assert len(P.stored(tmp_path).graphics) == 1


def test_a_dead_seat_or_a_useless_answer_changes_nothing(tmp_path) -> None:  # noqa: ANN001
    script, nar, spans = film([HIVE])
    today = G.plan_graphics(script, nar, spans, [])
    for reply in (RuntimeError("down"), None, {"ideas": []}, "no"):
        raw = P.propose(script, None, Seat(reply), NullLogger(), tmp_path)
        assert raw == P.Proposed() and G.plan_graphics(script, nar, spans, [], proposed=raw) == today
    assert P.propose(script, None, None, NullLogger()) == P.Proposed()
    broken = P.Proposed(graphics=[{"beat": "b001", "kind": "share", "worth": "x"}, {"elements": 3}, {"beat": "b001", "kind": "bar_chart", "worth": 4, "elements": "x"}])
    assert P.checked(broken, G._Reader(nar), script, None, spans)[0] == []


def test_a_quarter_of_a_million_is_no_share_and_a_battle_no_equation() -> None:
    g, _why = one("Of the men, over two-thirds, close to a quarter of a million, walked off.", "share",
                  ("group", "Walked off: over two-thirds", "over two-thirds"), ("group", "Walked off: close to a quarter", "close to a quarter"))
    assert texts(g) == ["Walked off: over 2 in 3"]
    g, why = one("Forty bakers held off seven inspectors.", "equals", ("left", "40 bakers", "Forty bakers"), ("right", "7 inspectors", "seven inspectors"))
    assert g is None and "equal" in why


def test_more_than_all_others_gives_them_no_bar() -> None:
    g, why = one("The river runs nine hundred miles, more than all other rivers of the land combined.", "bar_chart",
                 ("bar", "The river: 900 miles", "nine hundred miles"), ("bar", "All others: 900 miles", "all other rivers"))
    assert "takes the figure of another" in why and not any("other" in x for x in texts(g))


def test_a_share_fills_what_is_said_first_and_counts_the_rest_once() -> None:
    g, _why = one("About eighty percent of the farms have no well. That leaves fewer than one in five with one.", "share",
                  ("group", "With a well: fewer than 1 in 5", "fewer than one in five"),
                  ("rest", "No well: about 80%", "eighty percent"))
    assert [(e.role, e.text) for e in g.spec.elements] == [("group", "No well: about 80%"), ("rest", "With a well")]


def test_a_guess_the_words_deny_gets_no_card() -> None:
    g, why = one("That is the record you'd swear belongs to Bergen.", "fact_tile", ("value", "Bergen", "Bergen"))
    assert g is None and "guess" in why


def test_a_figure_a_sentence_away_is_shown_where_it_is_spoken() -> None:
    g, _why = one("The wall is ninety miles long. The canal beside it runs forty miles.", "bar_chart",
                  ("bar", "Wall: 90 miles", "The canal"), ("bar", "Canal: 40 miles", "forty miles"))
    assert texts(g) == ["Wall: 90 miles", "Canal: 40 miles"] and g.spec.elements[0].anchor.startswith("ninety")


def test_a_quote_may_be_told_with_he_said_between() -> None:
    assert P._quoted("Sorry the clock stopped. Sorry it rang.", "He was sorry the clock stopped. He was also sorry it rang.")
    assert not P._quoted("Sorry the clock rang", "He was sorry the clock stopped, and it rang.")


def test_a_bare_figure_takes_what_it_counts_from_its_words() -> None:
    g, _why = one("Three hundred and ten thousand men were home by June.", "fact_tile", ("value", "310,000", "Three hundred and ten thousand men"))
    assert texts(g) == ["310,000 men"]
    g, why = one("They walked about two hundred miles in the snow.", "fact_tile", ("value", "about 200 miles", "about two hundred miles"))
    assert g is None and "of what" in why


def test_two_halves_under_one_heading_are_one_graphic() -> None:
    half = [{"beat": b, "kind": "bar_chart", "heading": "Crop", "worth": w, "elements": [{"text": b}]} for b, w in (("b1", 3), ("b2", 4))]
    got = P._joined([*half, {**half[1], "kind": "list"}], ["b1", "b2"])
    assert [len(g["elements"]) for g in got] == [2, 1] and got[0]["worth"] == 4


def test_what_the_checks_refuse_goes_back_twice_at_most_with_the_reason(tmp_path) -> None:  # noqa: ANN001
    script, nar, spans = film([HIVE])
    wrong = {"beat": "b001", "kind": "cause", "worth": 4, "purpose": "Links them", "elements": [
        {"role": "cause", "text": "Summer hive", "anchor": "summer"}]}
    seat = Seat({"graphics": [wrong], "emotional_beats": [], "one_person_story": "true"})
    raw = P.propose(script, None, seat, NullLogger(), tmp_path)
    seat.reply = {"graphics": [{"beat": "b001", "kind": "fact_tile"}]}
    assert len(P.mend(raw, script, nar, None, [], spans, seat, NullLogger(), tmp_path).graphics) == 3
    P.mend(P.stored(tmp_path), script, nar, None, [], spans, seat, NullLogger(), tmp_path)  # a rerun asks nothing
    assert seat.asked == 3 and len(P.stored(tmp_path).graphics) == 3 and P.stored(tmp_path).person
    assert P.mend(raw, script, nar, None, [], spans, None, NullLogger(), tmp_path) == raw


def test_a_year_takes_no_unit_from_the_number_before_it() -> None:
    g, why = one("The mill sold for nine hundred dollars in 1925.", "fact_tile", ("value", "1925", "in 1925"), ("label", "Mill sold", "The mill sold"))
    assert texts(g) == ["Mill sold", "1925"], why
    g, _why = one("Ninety percent of the crop was lost in 1946.", "fact_tile", ("value", "1946", "in 1946"), ("label", "Crop lost", "the crop was lost"))
    assert "1946" in texts(g)


def test_no_more_than_is_at_most() -> None:
    for spoken, shown in (("no more than", "At most 50 men"), ("no fewer than", "At least 50 men"), ("more than", "More than 50 men")):
        text = f"The fort held {spoken} fifty men."
        g, _why = one(text, "fact_tile", ("value", "more than 50 men", "fifty men"))
        assert texts(g) == [shown]
        assert G.quantities(film([text])[1].words, 0, 6 + (spoken != "more than"))[0].text() == shown.replace("More than 50", "50+")


def test_a_number_stays_with_what_it_counts() -> None:
    text = "Twenty mushers and a hundred fifty dogs carried the mail."
    g, why = one(text, "fact_sheet", ("row", "Dogs | 20", "Twenty mushers"), ("row", "Mushers | 150", "a hundred fifty dogs"))
    assert g is None and "does not count dogs" in why and "does not count mushers" in why
    g, why = one(text, "fact_tile", ("value", "150", "a hundred fifty dogs"), ("label", "Mushers", "mushers"))
    assert g is None and "does not count mushers" in why
    g, _why = one(text, "fact_sheet", ("row", "Mushers | 20", "Twenty mushers"), ("row", "Dogs | 150", "a hundred fifty dogs"))
    assert texts(g) == ["Mushers | 20", "Dogs | 150"]


def test_below_zero_is_never_lost() -> None:
    for text, value, shown in (("That night it was sixty degrees below zero.", "-60 degrees", "-60 degrees"),
                               ("That night it was sixty degrees below zero.", "60 degrees", "-60 degrees"),
                               ("That night it was sixty below.", "60", "-60"),
                               ("That night it was sixty below.", "60 below", "60 below")):
        g, why = one(text, "fact_tile", ("value", value, "sixty"), ("label", "That night", "That night"))
        assert g is not None and shown in texts(g), why
    g, why = one("It was ten degrees below freezing.", "fact_tile", ("value", "10 degrees", "ten degrees"), ("label", "Freezing", "freezing"))
    assert g is None and "loses 'below freezing'" in why


def test_a_malformed_answer_never_stops_the_film() -> None:
    script, nar, spans = film([HIVE])
    good = {"beat": "b001", "kind": "fact_tile", "worth": "4", "purpose": 7, "heading": None, "elements": [
        {"role": "value", "text": "50,000 bees", "anchor": "fifty thousand bees"}, 5, {"role": ["value"], "text": {}, "anchor": None}]}
    bad = [{"beat": ["b001"], "kind": "bar_chart", "heading": "x", "worth": 3, "elements": 5},
           {"beat": "b001", "kind": {"a": 1}, "heading": "x", "worth": [4], "elements": {"role": "bar"}}, 3, "text"]
    raw = P.merged([{"graphics": [good, *bad], "emotional_beats": True, "one_person_story": []}, {"graphics": 5}, None])
    got, _why = P.checked(raw, G._Reader(nar), script, None, spans)
    assert [texts(g) for g in got] == [["About 50,000 bees"]] and got[0].stars == 4 and raw.emotional == []


def test_an_unknown_name_opens_no_label() -> None:
    text = "The army lost fifty tanks and ninety trucks in the desert."
    g, why = one(text, "bar_chart", ("bar", "Rommel tanks: 50", "fifty tanks"), ("bar", "Trucks: 90", "ninety trucks"))
    assert "'Rommel' is not in the script" in why and not (g and any("Rommel" in x for x in texts(g)))
    g, why = one("The wall is ninety miles long and built of stone.", "fact_sheet", ("row", "Length | 90 miles", "ninety miles long"),
                 ("row", "Material | stone", "built of stone"))
    assert texts(g) == ["Length | 90 miles", "Material | stone"], why


def test_a_cited_figure_is_exact_and_in_its_own_unit() -> None:
    facts = [FactCard(id="f1", claim="The wall is 1,250 miles long and 38% of it stands.")]
    for text, holds in (("Length: 1,250 miles", True), ("Length: 1,250 feet", False), ("Length: 1,255 miles", False),
                        ("Length: 1.25 miles", False), ("Standing: 38%", True), ("Standing: 38 miles", False), ("Cost: $38", False)):
        assert (P._true_figures(text, [], 0, facts)[2] == "") is holds, text


def test_a_figure_never_comes_before_it_is_spoken() -> None:
    g, _why = one("The old wall by the river that the farmers built in spring runs ninety miles.", "fact_tile",
                  ("value", "90 miles", "The old wall"), ("label", "The old wall", "The old wall"))
    value = next(e for e in g.spec.elements if e.role == "value")
    assert value.anchor.startswith("ninety")


def _drawn(text: str, *names: str, **inside: str):  # noqa: ANN202
    script, nar, spans = film([text])
    els = [{"role": "place", "text": n, "anchor": n, "in": inside.get(n.replace(" ", "_"), "")} for n in names]
    got, why = P.checked(P.Proposed(graphics=[{"beat": "b001", "kind": "route_map", "purpose": "Shows it", "worth": 4, "elements": els}]),
                         G._Reader(nar), script, None, spans)
    return {e.text: [round(x) for x in e.at] for g in got for e in g.spec.elements if e.role == "place"}, " ".join(why)


def test_a_place_that_shares_its_name_is_the_one_the_words_mean() -> None:
    at, why = _drawn("The boats went from Dunkirk to Dover.", "Dunkirk", "Dover")
    assert at.get("Dover") == [51, 1], why
    at, _why = _drawn("The boats went from Dunkirk to Dover.", "Dunkirk", "Dover", Dover="Delaware")  # nothing there bears it out
    assert at["Dover"] == [51, 1]
    at, _why = _drawn("The boats went from Dunkirk to Dover.", "Dunkirk", "Dover", Dover="UK")
    assert at["Dover"] == [51, 1]
    at, why = _drawn("The boats lay at Dover.", "Dover")
    assert at == {} and "several places are called Dover" in why
    at, _why = _drawn("The boats lay at Dover, Delaware, that night.", "Dover", Dover="UK")  # the script says which one
    assert at == {"Dover": [39, -76]}
    for name, where in (("Jacksonville", [30, -82]), ("Portland", [46, -123]), ("Paris", [49, 2])):
        assert _drawn(f"The mail left {name} at noon.", name)[0] == {name: where}


def test_a_useless_second_answer_is_not_paid_for_twice(tmp_path) -> None:  # noqa: ANN001
    script, nar, spans = film([HIVE])
    seat = Seat({"graphics": [{"beat": "b001", "kind": "cause", "worth": 4, "elements": []}]})
    raw = P.propose(script, None, seat, NullLogger(), tmp_path)

    def again() -> int:
        P.mend(P.stored(tmp_path), script, nar, None, [], spans, seat, NullLogger(), tmp_path)
        return seat.asked

    seat.reply = ProviderError("down")
    assert (again(), again()) == (2, 3)  # nobody answered: the next run asks
    seat.reply = {"sorry": "no"}
    assert (again(), again()) == (4, 4) and P.stored(tmp_path).graphics == raw.graphics
