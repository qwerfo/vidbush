"""Cuts on clauses and each stretch of words with the picture that belongs to it (vidbush/shots/placing.py)."""
from __future__ import annotations

import random

from vidbush.models import Beat, Narration, Scene, ScenePurpose, Script, VisualIdea, Word
from vidbush.shots import ideas as I
from vidbush.shots import placing as P
from vidbush.shots.report import measure, pace, shares
from test_shots_helpers import brand, profile, project

BEATS = ["The harbour froze in January, and the ferries stopped running. A baker on Quay Street sold bread through "
         "her kitchen window.",
         "Nobody complained about the price. By March the ice was gone, and the first ferry came home with "
         "flour for every shop in the town."]


def film(texts: list[str] = BEATS, step: float = 0.42) -> tuple[Script, Narration, dict]:
    words, spans, t = [], {}, 0.0
    beats = [Beat(id=f"b{k + 1:03d}", text=x) for k, x in enumerate(texts)]
    for bt in beats:
        a = t
        for w in bt.text.split():
            words.append(Word(text=w, start=round(t, 3), end=round(t + step - 0.04, 3), beat_id=bt.id))
            t += step
        spans[bt.id] = (a, t - 0.04)
    script = Script(title="The winter bread", scenes=[Scene(id="s01", title="Ice", purpose=ScenePurpose.act, beats=beats)])
    return script, Narration(audio_path="n.wav", duration=round(t, 3), words=words, beat_spans=spans), spans


def seat() -> list[VisualIdea]:
    def idea(beat: str, family: str, intent: str, anchor: str) -> VisualIdea:
        return VisualIdea(beat_id=beat, family=family, intent=intent, anchor=anchor, must_show=[], queries=[intent])
    return [idea("b001", "footage", "Ferries locked in harbour ice", "the ferries stopped running"),
            idea("b001", "still", "Woman handing a loaf through a window", "sold bread through her kitchen window"),
            idea("b002", "footage", "Ferry docking with sacks on deck", "the first ferry came home")]


def claims(ideas: list[VisualIdea], texts: list[str] = BEATS) -> tuple[P.Claims, Narration]:
    script, nar, spans = film(texts)
    return P.Claims(script, nar, spans, ideas, len(ideas), I.beat_contexts(script.scenes, None, "bread")), nar


def test_every_cut_is_a_clause_cut_and_every_picture_plays_on_its_words() -> None:
    ideas = seat()
    c, nar = claims(ideas)
    placed = P.place_pictures(c, 0.0, nar.duration + 1.0, profile(), random.Random(1))
    starts = {round(x.start, 3) for x in c.clauses} | {round(w.start - 0.05, 3) for w in nar.words if w.text == "with"}
    assert placed[0].start == 0.0 and placed[-1].end == nar.duration + 1.0
    assert all(a.end == b.start for a, b in zip(placed, placed[1:]))
    assert all(round(p.start, 3) in starts for p in placed)
    for i, anchor in ((0, "stopped"), (1, "bread"), (2, "ferry")):
        said = [w.start for w in nar.words if w.text.strip(".,") == anchor][-1 if i == 2 else 0]
        assert any(p.idea == i and p.start <= said < p.end for p in placed), ideas[i].intent


def test_words_with_no_subject_let_the_picture_before_them_run_on() -> None:
    c, nar = claims(seat())
    k = next(k for k, x in enumerate(c.clauses) if x.text.startswith("Nobody complained"))
    t = c.clauses[k].start + 0.5
    shown = next(p for p in P.place_pictures(c, 0.0, nar.duration + 1.0, profile(), random.Random(1)) if p.start <= t < p.end)
    assert shown.idea == 1  # the baker, across the beat change: no picture is made up for "nobody complained"


def test_a_clause_no_idea_illustrates_takes_a_subject_from_its_own_words() -> None:
    script, _nar, _spans = film()
    bc = I.beat_contexts(script.scenes, None, "bread")[0]
    idea, _fit = P.own_subject("They crossed the harbour in fishing boats.", bc, set())
    assert "fishing boats" in idea.intent and not P.is_template(idea.intent)
    assert P.own_subject("Nobody knew why it had taken so long.", bc, set()) is None
    assert P.own_subject("He was sorry the Texan got hurt.", bc, set()) is None  # a lone capitalised word is no name


def test_empty_templates_never_claim_words() -> None:
    blank = VisualIdea(beat_id="b001", family="footage", intent="Archival footage of people, 1950s.", must_show=["people"])
    script, nar, spans = film()
    c = P.Claims(script, nar, spans, [blank], 0, [])
    assert not c.home


def test_replanning_is_repeatable_and_keeps_the_pace(monkeypatch) -> None:
    """The whole planner on a longer invented story: same seed, same shots; the subjects stay on their words."""
    from types import SimpleNamespace
    texts = BEATS * 6
    script, nar, _spans = film(texts)
    ideas = [i.model_copy(update={"beat_id": f"b{2 * n + int(i.beat_id[-1]):03d}", "intent": f"{i.intent}, view {n}"})
             for n in range(6) for i in seat()]
    f = SimpleNamespace(script=script, narration=nar, ideas=ideas, project=project(), profile=profile(), brand=brand())
    (sl, table), (again, _t) = measure(f, True), measure(f, True)
    assert [(s.start, s.intent) for s in sl.shots] == [(s.start, s.intent) for s in again.shots]
    assert shares(table).get("right", 0) >= 85 and pace(sl) >= 10
    assert abs(sl.shots[-1].end - (nar.duration + 1.0)) < 0.01


def test_a_clause_too_long_for_one_shot_is_cut_at_a_phrase() -> None:
    long = ["The old ferry carried the whole winter supply of flour and lamp oil past the last buoy"
            " into a harbour that had not seen a single ship since the first week of a very cold November."]
    ideas = [VisualIdea(beat_id="b001", family="footage", intent="Ferry entering a harbour", anchor="The old ferry")]
    c, nar = claims(ideas, long)
    cuts = [p.start for p in P.place_pictures(c, 0.0, nar.duration + 1.0, profile(), random.Random(1))][1:]
    clause_cuts = {round(x.start, 3) for x in c.clauses}
    first = {round(w.start - 0.05, 3): w.text.lower() for w in nar.words}
    assert cuts and all(round(t, 3) in clause_cuts or first[round(t, 3)] in P._PHRASE_START for t in cuts)


def test_words_that_name_their_place_get_no_second_place() -> None:
    script, _nar, _spans = film(["They flew the serum to Anchorage first. But Nome's port was iced in until summer."])
    bc = I.beat_contexts(script.scenes, None, "Alaska")[0]
    idea, _fit = P.own_subject("But Nome's port was iced in until summer.", bc, set())
    assert "Nome" in idea.intent and "Anchorage" not in idea.intent


def test_two_pictures_of_one_long_clause_keep_the_order_of_their_words() -> None:
    long = ["The keeper reckoned the new lamp bought enough time to save at least a hundred more boats off the rocks."]
    ideas = [VisualIdea(beat_id="b001", family="still", intent="Boats close to the rocks", anchor="off the rocks", priority=1.2),
             VisualIdea(beat_id="b001", family="footage", intent="The lamp turning at night", anchor="the new lamp")]
    c, nar = claims(ideas, long)
    shown = [p.idea for p in P.place_pictures(c, 0.0, nar.duration + 1.0, profile(), random.Random(1))]
    assert shown.index(1) < shown.index(0)


def test_a_picture_for_words_inside_a_clause_of_two_beats_still_has_a_place() -> None:
    texts = ["Every cup on this long street starts with arabica, robusta, or liberica.",
             "They hit hard. A small cup of the first one carries less than the second one ever did."]
    ideas = [VisualIdea(beat_id="b001", family="footage", intent="Beans pouring", anchor="Every cup"),
             VisualIdea(beat_id="b002", family="still", intent="Barista at a counter", anchor="They hit hard")]
    c, _nar = claims(ideas, texts)
    assert all(i in c.home for i in range(2))
