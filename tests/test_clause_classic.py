"""planner: clause_classic: the clause plan filled by the classic judge (judge/clause_classic.py)."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional

from test_judge_director import cand, ctx, fake_vision, img, registry  # noqa: F401  fixtures
from vidbush.judge import classic_rulings
from vidbush.judge import director_loop as dl
from vidbush.judge import clause_classic as H
from vidbush.models import (LayoutElement, LayoutKind, LayoutSpec, Narration, RealThing, Shot, ShotList, ShotType,
                            StyleProfile, Word)
from vidbush.plan import live as L


def clause(i: int, start: float, dur: float, intent: str, cands: Optional[list] = None, thing: str = "",
           setting: str = "Nome|1925|winter", **kw: Any) -> Shot:
    return Shot(id=f"shot_{i:03d}", index=i, beat_id="b1", scene_id="s1", start=start, end=start + dur, duration=dur,
                type=kw.pop("type", ShotType.image), intent=intent, candidates=cands or [], flags=[f"setting:{setting}"],
                real_thing=RealThing(name=thing) if thing else None, **kw)


def listed(*shots: Shot) -> ShotList:
    return ShotList(project_id="t", duration=shots[-1].end, shots=list(shots))


def web(sid: str, n: int, image: int, title: str = "", **kw: Any) -> Any:
    return cand(sid, n, image, title=title, url=f"http://x/{sid}/{n}", **kw)


def test_short_neighbours_that_want_the_same_picture_become_one_shot():
    a = clause(0, 0.0, 3.0, "The bronze Balto statue on its rock", [web("shot_000", 1, 1)])
    b = clause(1, 3.0, 1.8, "Balto statue on its rock in the snow", [web("shot_001", 1, 2)])
    sl = listed(a, b)
    assert len(H.merge_short(sl)) == 1
    assert [(s.start, s.end, s.duration, len(s.candidates)) for s in sl.shots] == [(0.0, 4.8, 4.8, 2)]


def test_short_neighbours_stay_apart_when_the_want_the_period_the_scene_or_a_layout_differs():
    def pair(**kw: Any) -> int:
        a = clause(0, 0.0, 2.0, "The bronze Balto statue on its rock")
        b = clause(1, 2.0, 2.0, kw.pop("intent", "The bronze Balto statue on its rock"), **kw)
        if kw.get("scene"):
            b.scene_id = "s2"
        sl = listed(a, b)
        H.merge_short(sl)
        return len(sl.shots)
    number = LayoutSpec(kind=LayoutKind.number_over_footage, elements=[LayoutElement(role="number", text="5")])
    assert pair() == 1
    assert pair(intent="A doctor holding an empty vial") == 2
    assert pair(setting="Nome|2020|winter") == 2
    assert pair(layout=number) == 2


def test_long_neighbours_are_not_merged():
    sl = listed(clause(0, 0.0, 3.0, "The Balto statue"), clause(1, 3.0, 3.0, "The Balto statue"))
    assert H.merge_short(sl) == [] and len(sl.shots) == 2


def test_the_brief_carries_the_setting_and_a_rerun_adds_nothing():
    s = clause(0, 0.0, 3.0, "Children of the town.")
    H.write_brief(s)
    assert s.intent == "Children of the town (Nome, 1925, winter)" and "modern vehicles" in s.must_avoid
    again = s.model_copy(deep=True)
    H.write_brief(again)
    assert again == s
    today = clause(1, 3.0, 3.0, "A gravel road", setting="Alaska|present day|any")
    H.write_brief(today)
    assert today.intent == "A gravel road (Alaska, present day)" and "modern vehicles" not in today.must_avoid


def test_shortlist_takes_a_title_with_the_name_from_the_whole_scene_and_skips_local_rejects(ctx):
    own = [web("shot_000", n, n, "A dog in the snow") for n in range(1, 8)]
    small = web("shot_001", 1, 8, "Togo the sled dog", width=200, height=120)
    named = web("shot_001", 2, 9, "Togo with Seppala")
    sl = listed(clause(0, 0.0, 3.0, "Togo the lead dog", own, thing="Togo"),
                clause(1, 3.0, 3.0, "A harbour", [small, named]))
    H.shortlist_all(sl, ctx)
    ids = [c.id for c in sl.shots[0].candidates]
    assert len(ids) == H.SHORTLIST and ids[0] == named.id and small.id not in ids


def test_an_asset_offered_to_three_clauses_goes_behind_the_others(ctx):
    star = web("shot_000", 1, 1, "Togo")
    shots = [clause(i, i * 3.0, 3.0, "Togo", [web(f"shot_{i:03d}", n, 2, "A dog") for n in range(5, 13)],
                    thing="Togo") for i in range(5)]
    shots[0].candidates.insert(0, star)
    H.shortlist_all(listed(*shots), ctx)
    assert [s.candidates[0].id == star.id for s in shots] == [True, True, True, False, False]


def test_every_clause_ends_with_a_picture_and_the_shared_rulings_run(ctx, monkeypatch, registry):
    monkeypatch.setattr(ctx.seats, "vision_json", fake_vision({"sample_image_01.jpg": 90, "sample_image_02.jpg": 10}))
    seen = []
    real = classic_rulings.enforce_rulings
    monkeypatch.setattr(classic_rulings, "enforce_rulings", lambda sl, c: seen.append(len(sl.shots)) or real(sl, c))
    full = LayoutSpec(kind=LayoutKind.equals_card, elements=[LayoutElement(role="left", text="1"),
                                                             LayoutElement(role="right", text="2")])
    number = LayoutSpec(kind=LayoutKind.number_over_footage, elements=[LayoutElement(role="number", text="5")])
    sl = listed(clause(0, 20.0, 3.0, "A harbour at dawn", [web("shot_000", 1, 1)]),
                clause(1, 23.0, 3.0, "A doctor with an empty vial", [web("shot_001", 1, 2)]),
                clause(2, 26.0, 3.0, "Five ships at sea", [web("shot_002", 1, 1)], layout=number),
                clause(3, 29.0, 3.0, "One is two", [web("shot_003", 1, 3)], layout=full, type=ShotType.motion_graphic),
                clause(4, 32.0, 3.0, "A road with no finds"))
    out = H.judge_clauses(sl, ctx)
    assert seen == [5]
    for s in out.shots:
        assert s.selected_candidate() is not None or s.type == ShotType.motion_graphic, s.id
    assert out.shots[-1].end == 35.0
    card = next(s for s in out.shots if s.type == ShotType.motion_graphic)
    assert (card.start, card.end) == (29.0, 32.0) and card.layout.kind == LayoutKind.equals_card
    assert any(c.score is not None for c in card.candidates)  # judged, for when the card cannot be drawn


def test_a_number_is_drawn_over_the_real_pick_and_dropped_over_an_ai_still():
    def numbered(c: Any) -> Shot:
        lay = LayoutSpec(kind=LayoutKind.number_over_footage, elements=[LayoutElement(role="number", text="5", anchor="five")])
        s = clause(0, 0.0, 3.0, "Ships", [c], layout=lay)
        s.selected = c.id
        H.set_background(s)
        return s
    real = numbered(web("shot_000", 1, 1))
    assert [(e.role, e.picture) for e in real.layout.elements] == [("background", "shot_000_local_1"), ("number", None)]
    ai = numbered(cand("shot_000", 1, 1, id="shot_000_ai_image_1", source="ai_image"))
    assert ai.layout is None and ai.selected == "shot_000_ai_image_1"


def test_the_setting_is_off_by_default_and_never_takes_the_pickers_path():
    assert not L.plans_clauses(StyleProfile(id="x"))
    hybrid = SimpleNamespace(planner="clause_classic")
    assert L.plans_clauses(hybrid) and L.is_clause_classic(hybrid) and not L.is_clause(hybrid)


def test_the_judge_stage_routes_the_setting_to_the_hybrid(monkeypatch):
    from vidbush.jobs import stages
    calls = []
    monkeypatch.setattr(H, "judge_clauses", lambda sl, c: calls.append("hybrid") or sl)
    monkeypatch.setattr("vidbush.judge.director_loop.judge_and_select", lambda sl, c: calls.append("classic") or sl)
    monkeypatch.setattr(stages, "apply_trim", lambda sl, c: sl)
    for planner in ("clause_classic", ""):
        stages.stage_judge(SimpleNamespace(load=lambda *a: "sl", save=lambda *a: "p", extra={},
                                           profile=SimpleNamespace(planner=planner)))
    assert calls == ["hybrid", "classic"]


def test_a_borrowed_picture_is_judged_on_the_words_of_its_new_clause(ctx, monkeypatch, registry):
    """Its score for the neighbour's words says nothing here (waves scored 85 played over marching soldiers)."""
    monkeypatch.setattr("vidbush.plan.vocab.AI_OPENING_S", 0.0)

    def run(planner: str) -> tuple[Any, list[str]]:
        needy = clause(0, 0.0, 3.0, "Soldiers walk along the pier", [cand("shot_000", 1, 4)])
        donor = clause(1, 3.0, 3.0, "Waves break on rocks", [cand("shot_001", 1, 1), cand("shot_001", 2, 3)])
        base, asked = fake_vision({"sample_image_01.jpg": 90, "sample_image_03.jpg": 80, "sample_image_04.jpg": 20}), []

        def vision_json(*a: Any, **k: Any) -> dict[str, Any]:
            out = base(*a, **k)
            if "Soldiers walk" in a[3] and str(a[4][0]).endswith("sample_image_03.jpg"):
                asked.append(planner)
                out = {**out, "score": 10.0}
            return out

        monkeypatch.setattr(ctx.seats, "vision_json", vision_json)
        ctx.profile.planner = planner
        return dl.judge_and_select(listed(needy, donor), ctx).shots[0], asked

    before = ctx.profile.planner
    try:
        shot, asked = run("clause_classic")
        assert asked and dl.BORROWED_FLAG not in shot.selected_candidate().flags
        shot, asked = run("")  # the pacing table's beat shares one subject: the score still carries over
        assert not asked and dl.BORROWED_FLAG in shot.selected_candidate().flags
    finally:
        ctx.profile.planner = before
