"""The script's numbers, dates, lists, comparisons and maps as designed layouts (vidbush/shots/graphics.py)."""
from __future__ import annotations

from types import SimpleNamespace

from vidbush.mg.layouts.jobs import make_job
from vidbush.mg.layouts.stage import incomplete
from vidbush.models import LayoutElement, LayoutKind, LayoutSpec, MotionKind, MotionSpec, Shot, ShotType, VisualIdea, Word
from vidbush.shots import graphics as G
from vidbush.shots import ideas as I
from vidbush.shots.report import designed, measure, pace
from vidbush.shots.report import shown as on_screen
from test_shots_helpers import brand, profile, project
from test_shots_placing import film

STORY = [
    "In March of nineteen twelve, a baker named Ada Quill opened a shop in Bergen. The street smelled of rye all morning, "
    "and the harbour was full of herring boats.",
    "Forty bakers and about three hundred fifty sailors shared one small oven. Nobody slept much that winter, and the "
    "stove was never cold for long.",
    "The flour came by ship from Bergen to Hull, more than six hundred miles of open sea. The crossing was rough, and "
    "the crew lost sacks of it over the side on most nights.",
    "Norway ate two hundred thousand loaves that year. Denmark ate nine hundred thousand loaves. The bakers read the "
    "numbers twice and went back to work without a word.",
    "Rye loaves, barley cakes, oat biscuits. She tried them all, one after the other, until the whole street had an opinion about it.",
    "In June of nineteen fourteen, the shop in Bergen closed its doors. She was sixty-one years old, and she had one "
    "cousin in five who still baked.",
]


def words(text: str) -> list[Word]:
    return [Word(text=w, start=k * 0.4, end=k * 0.4 + 0.36, beat_id="b001") for k, w in enumerate(text.split())]


def said(text: str) -> list[str]:
    ws = words(text)
    return [q.text() for a, b in G.sentence_spans(ws) for q in G.quantities(ws, a, b)]


def map_idea(beat: str) -> VisualIdea:
    spec = MotionSpec(kind=MotionKind.map, duration=5.0, payload={"markers": [
        {"lat": 60.39, "lon": 5.32, "label": "Bergen"}, {"lat": 53.74, "lon": -0.33, "label": "Hull"}],
        "routes": [{"points": [[60.39, 5.32], [53.74, -0.33]], "from_place": "Bergen", "to_place": "Hull", "via": "trail"}]})
    return VisualIdea(beat_id=beat, family="footage", intent="Ship at sea", anchor="from Bergen to Hull", overlay=spec)


def planned(texts: list[str] = STORY):  # noqa: ANN202
    script, nar, spans = film(texts)
    ideas = [map_idea("b003")] if len(texts) > 2 else []
    return G.plan_graphics(script, nar, spans, ideas), nar


def test_numbers_are_read_as_they_are_said() -> None:
    assert said("They ran a hundred seventy miles.") == ["170 miles"]
    assert said("It cost seventy-seven million dollars.") == ["$77 million"]
    assert said("She raised more than half a million dollars.") == ["$500,000+"]
    assert said("It held one point three million gallons.") == ["1.3 million gallons"]
    assert said("A ridge twenty-five feet high stood there.") == ["25 feet high"]
    assert said("They lost around a hundred and forty-five aircraft.") == ["145 aircraft"]
    assert said("Pallets of up to a thousand pounds flew.") == ["Up to 1,000 pounds"]


def test_what_is_no_count_is_never_shown_as_one() -> None:
    for text in ("He was twelve years old.", "It runs along Interstate Ten for days.", "She won by two hundred miles.",
                 "A third of a million went home.", "It began in nineteen twelve.", "They left at five thirty."):
        assert not [t for t in said(text) if " " in t and not t.endswith("days")], text


def test_every_kind_of_graphic_comes_from_the_words() -> None:
    script, nar, spans = film(STORY)
    rd = G._Reader(nar, [map_idea("b003")])
    assert [[e.text for e in g.spec.elements] for g in G.pair_graphics(rd)] == [["Bakers | 40", "Sailors | 350"]]
    assert [[e.text for e in g.spec.elements] for g in G.comparison_graphics(rd)] == [["Norway: 200,000", "Denmark: 900,000"]]
    assert [[e.text for e in g.spec.elements] for g in G.list_graphics(rd)] == [["Rye loaves", "Barley cakes", "Oat biscuits"]]
    assert [[e.text for e in g.spec.elements] for g in G.date_graphics(rd)] == [["March 1912", "Bergen"], ["June 1914", "Bergen"]]
    (route,) = G.map_graphics(rd, [map_idea("b003")], spans)
    assert {e.role: e.text for e in route.spec.elements if e.role != "place"} == {
        "route": "Bergen to Hull by trail", "distance": "Over 600 miles"}


def test_graphics_are_spaced_whole_and_complete_for_the_renderer() -> None:
    kept, nar = planned()
    assert len(kept) >= 4
    for a, b in zip(kept, kept[1:]):
        assert b.on - a.off >= G.GAP_S - 1e-6
        assert not (a.move and b.move)
    for g in kept:
        assert g.off - g.last >= 3.0
        job = make_job(g.spec, nar.words, g.on, g.off - g.on + 0.5, {})
        assert not incomplete(job, job.duration), g.key


def test_no_graphic_types_out_the_narration() -> None:
    kept, _nar = planned()
    for g in kept:
        for text in [g.spec.title, *[e.text for e in g.spec.elements if e.role not in ("route", "event")]]:
            assert all(I.screen_text_kind(part) != "clause" for part in text.split("|") if part.strip()), text


def test_a_name_respelled_for_the_voice_is_not_shown() -> None:
    _script, nar, _spans = film(["At the town of Vairsigh, some forty thousand bakers struck. It was quiet."])
    (g,) = G.number_graphics(G._Reader(nar))
    assert [e.text for e in g.spec.elements] == ["40,000 bakers"]


def test_a_number_nobody_says_is_not_shown() -> None:
    values = G.spoken_values(words("The wall stood twenty-five feet high on the fourth of June."))
    overlay = lambda t: MotionSpec(kind=MotionKind.callout, duration=5.0, payload={"title": t})  # noqa: E731
    assert G.unproven_number(overlay("About 7.6 meters tall"), values, None)
    assert G.unproven_number(overlay("Half a ton each"), values, None)
    assert not G.unproven_number(overlay("25 feet"), values, None)
    assert not G.unproven_number(overlay("June 4"), values, None)
    assert not G.unproven_number(overlay("The East Wall"), values, None)


def test_the_whole_planner_shows_every_graphic_over_a_picture_in_one_shot() -> None:
    script, nar, _spans = film(STORY)
    seat = [map_idea("b003")] + [VisualIdea(beat_id=b.id, family="footage", intent=f"Baker number {k} at an oven",
                                            anchor=" ".join(b.text.split()[:4])) for k, b in enumerate(script.beats())]
    f = SimpleNamespace(script=script, narration=nar, ideas=seat, project=project(), profile=profile(), brand=brand())
    sl, _table = measure(f, True)
    shown = [s for s in sl.shots if s.layout is not None]
    assert len(shown) >= 4 and pace(sl) >= 9
    for s in shown:
        assert s.type.value in ("footage", "image") and s.overlay is None and s.layout.presentation != "full"
        if not s.layout.run:
            assert not incomplete(make_job(s.layout, nar.words, s.start, s.duration, {}), s.duration)
    assert all(off - on >= 3.0 for on, off, _kind, _spec in on_screen(sl, nar.words))
    assert designed(sl, nar.words)["designed"] > 10


def test_a_story_with_no_numbers_gets_no_graphics() -> None:
    kept, _nar = planned(["The baker rose before the sun and lit the oven. Her hands knew the dough by heart."])
    assert kept == []


def test_planning_twice_gives_the_same_graphics() -> None:
    assert [g.model_dump() for g in planned()[0]] == [g.model_dump() for g in planned()[0]]


def reader(text: str) -> G._Reader:
    return G._Reader(SimpleNamespace(words=words(text)))


def test_two_things_measured_in_the_same_sentence_frame_are_compared_without_names() -> None:
    got = G.comparison_graphics(reader("A cup of arabica carries ninety-five milligrams of caffeine. "
                                       "A cup of robusta carries two hundred milligrams."))
    assert [e.text for e in got[0].spec.elements] == ["Arabica: 95", "Robusta: 200"]
    assert got[0].spec.title == "Milligrams of caffeine"
    assert not G.comparison_graphics(reader("He ran forty miles that day. The storm took the other sixty miles."))


def test_a_list_may_start_inside_its_sentence_but_a_description_is_no_list() -> None:
    got = G.list_graphics(reader("Nearly every cup on earth starts with arabica, robusta, or liberica."))
    assert [e.text for e in got[0].spec.elements] == ["Arabica", "Robusta", "Liberica"]
    assert not G.list_graphics(reader("The night was cold, dark, and silent."))
    assert not G.list_graphics(reader("They fell back in long, hard, and bitter fighting."))


def test_the_label_of_a_share_stays_until_its_words_are_said() -> None:
    rd = reader("The state says about eighty-two percent of its many small towns aren't served by roads.")
    g = G.number_graphics(rd)[0]
    assert [e.text for e in g.spec.elements] == ["About 82%", "Not served by roads"]
    assert g.last_end == rd.words[-1].end


def test_a_date_with_no_place_is_no_panel() -> None:
    rd = reader("It began in May of nineteen forty. By June of nineteen forty it was over in Dover.")
    assert [[e.text for e in g.spec.elements] for g in G.date_graphics(rd)] == [["June 1940", "Dover"]]


def label(text: str) -> tuple[str, str]:
    g = G.number_graphics(reader(text))[0]
    return tuple(e.text for e in g.spec.elements)


def test_a_number_says_what_it_counts_or_stays_off() -> None:
    assert label("Three hundred men were back in Hull.") == ("300 men", "Back in Hull")
    assert label("They counted about a hundred forty boats off the coast.") == ("About 140 boats", "Off the coast")
    assert label("A good picker brings in two hundred pounds of cherries in a single day.") == ("200 pounds a day", "Cherries")
    assert label("About forty percent of the state's villages aren't served by roads.") == ("About 40% of villages", "Not served by roads")
    assert not G.number_graphics(reader("The whole island would hold about twenty-nine people."))


def test_single_things_are_not_set_against_groups_of_them() -> None:
    assert not G.pair_graphics(reader("Some forty thousand soldiers held off seven divisions."))
    assert G.pair_graphics(reader("Twenty mushers and a hundred fifty dogs carried it."))


def shot(intent: str, end: float) -> Shot:
    return Shot(id="s1", beat_id="b001", start=0.0, end=end, duration=end, type=ShotType.footage, intent=intent)


def test_a_graphic_that_opens_large_never_hides_what_the_words_name() -> None:
    ws = words("Across the water, under the white cliffs of Dover, was a warren of tunnels dug for the men.")
    for intent, want in (("White cliffs of Dover above the sea", "panel"), ("Ships at anchor", "full_then_dock")):
        g = reader("Norway ate two hundred loaves. Denmark ate nine hundred loaves.")
        g = G.comparison_graphics(g)[0]
        g.spec.presentation = "full_then_dock"
        s = shot(intent, 12.0)
        assert not G.attach([s], [g], words=ws) and s.layout.presentation == want


def test_a_map_never_shows_half_of_a_list_or_a_voyage_over_land() -> None:
    from vidbush.mg import geo
    parks = [{"label": "Yellowstone", "lat": 44.6, "lon": -110.5}, {"label": "Yosemite", "lat": 37.8, "lon": -119.5}]
    assert G._left_out(reader("That is Yellowstone, Yosemite and Switzerland combined."), 0, parks, geo)
    assert not G._left_out(reader("That is Yellowstone and Yosemite combined."), 0, parks, geo)

    def line(a, b):  # noqa: ANN001, ANN202
        return [[a[0] + (b[0] - a[0]) * k / 20, a[1] + (b[1] - a[1]) * k / 20] for k in range(21)]
    assert G._over_land(line((12.8, 45.0), (52.4, 4.9)), geo)  # Aden to Amsterdam
    assert not G._over_land(line((51.1, 1.4), (51.05, 2.3)), geo)  # Dover to Dunkirk


def test_a_loss_is_called_a_loss_and_a_hope_is_not_called_a_fact() -> None:
    assert label("The air force lost around a hundred and forty-five aircraft over Dunkirk.") == ("Around 145 aircraft lost", "Over Dunkirk")
    assert label("They never lost two hundred boats off the coast.") == ("200 boats", "Off the coast")
    assert label("They hoped to rescue two hundred men off the coast.") == ("200 men", "Off the coast")


def test_a_sum_is_no_list() -> None:
    assert not G.list_graphics(reader("That is Yellowstone, Yosemite and Switzerland combined."))


def test_a_measure_that_changed_is_shown_before_and_after() -> None:
    def bars(text: str) -> list[list[str]]:
        return [[e.text for e in g.spec.elements] for g in G.comparison_graphics(reader(text))]

    assert bars("A voyage of about thirteen thousand miles had suddenly shrunk to roughly five thousand two hundred.") == [
        ["Before: 13,000", "After: 5,200"]]
    assert bars("The price of a sack rose from forty dollars to three hundred dollars in one winter.") == [["Before: 40", "After: 300"]]
    assert bars("The price rose forty dollars to three hundred dollars in one winter.") == []  # forty is the step
    assert bars("They walked forty miles to a camp of three hundred men.") == []
    assert bars("The plant grows from two feet to nine feet.") == []  # a range, nothing changed


def test_a_minus_is_never_lost() -> None:
    assert said("The winter air reaches minus sixty degrees at night.") == ["-60 degrees"]
    assert said("The account stood at negative forty dollars.") in (["$-40"], ["-$40"])
    assert label("The winter air reaches minus sixty degrees at night.")[0] == "-60 degrees"
    values = G.spoken_values(words("The winter air reaches minus sixty degrees at night."))
    overlay = lambda t: MotionSpec(kind=MotionKind.callout, duration=5.0, payload={"title": t})  # noqa: E731
    assert G.unproven_number(overlay("60 degrees"), values, None)
    assert not G.unproven_number(overlay("-60 degrees"), values, None)


def built(on: float, worth: float, kind: LayoutKind = LayoutKind.chart, last: float = 1.0, cues: tuple = (), **more) -> G.Graphic:  # noqa: ANN003
    return G.Graphic(spec=LayoutSpec(kind=kind, presentation="panel"), first=on, last=on + last, last_end=on + last + 0.5,
                     worth=worth, key=f"{kind.value}:{on}", beat_id=f"b{on:03.0f}", cues=list(cues) or [on, on + last], **more)


def test_how_much_is_shown_follows_the_data() -> None:
    kinds = [LayoutKind.chart, LayoutKind.share, LayoutKind.route_map, LayoutKind.step_chain, LayoutKind.timeline]
    gs = [built(5.0 + 8 * k, 3.0, kinds[k % 5]) for k in range(36)]
    every = [float(t) for t in range(0, 300, 5)]

    def share(film: G.Film) -> float:
        return 100 * sum(g.off - g.on for g in G.choose(gs, film)) / 300

    rich = share(G.Film(duration=300, low=30, high=45, rich=True, data=every, sentences=every))
    story = share(G.Film(duration=300, low=0, high=10, sentences=every))
    assert 30 <= rich <= 46 and story <= 11


def test_neighbours_differ_and_a_feeling_is_left_alone() -> None:
    film = G.Film(duration=120, low=15, high=45, sentences=[1.0], emotional=["b040"])
    kept = G.choose([built(5, 3.0), built(20, 3.0), built(21, 2.9, LayoutKind.share), built(40, 5.0)], film)
    assert [g.spec.kind.value for g in kept] == ["chart", "share"]


def test_a_question_is_asked_only_when_its_answer_is_shown() -> None:
    film = G.Film(duration=120, low=0, high=45, sentences=[1.0])
    ask = built(5, 2.0, LayoutKind.share, asks=True)
    answer = built(60, 3.6, LayoutKind.share, answers=ask.beat_id)
    assert G.choose([ask, answer], film) == [ask, answer]
    assert G.choose([ask], film) == []


def test_a_long_graphic_goes_on_over_the_cuts_whole() -> None:
    g = built(10, 3.6, last=9.0, cues=(10.0, 14.0, 19.0))
    g.spec.elements = [LayoutElement(role="bar", text=f"{x}: {x}0 miles", anchor=str(x)) for x in (1, 2, 3)]
    spoken = [Word(text=f"w{k}.", start=8 + k * 0.5, end=8.4 + k * 0.5) for k in range(40)]
    held = G.holds([g], spoken)
    assert 2 <= len(held) <= G.RUN_SHOTS and held[0][0] == g.on
    assert not any(c - 0.3 < a < c + 0.8 for a, _b in held[1:] for c in g.cues)
    shots = [Shot(id=f"s{k}", beat_id="b", start=a, end=b, duration=b - a, type=ShotType.footage, intent="Sea")
             for k, (a, b) in enumerate([(0, 9), (9, 12.5), (12.5, 17), (17, 26)])]
    assert not G.attach(shots, [g])
    assert shots[0].layout is None and {s.layout.run for s in shots[1:]} == {"run01"}
    assert all(len(s.layout.elements) == 3 for s in shots[1:])
    bad = [Shot(id=f"s{k}", beat_id="b", start=a, end=b, duration=b - a, type=ShotType.footage, intent="Sea")
           for k, (a, b) in enumerate([(9, 14.2), (14.2, 26)])]
    assert "entrances" in G.attach(bad, [g])[0] and all(s.layout is None for s in bad)
