"""Run 3 selection rules: spoken words first for real candidates, real over AI, the floor, type follows pick,
small archival stills accepted and framed."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import numpy as np
import pytest

from test_judge_director import cand, ctx, fake_vision, img, registry, shot, shotlist  # noqa: F401  fixtures
from test_render_helpers import make_clip, make_still
from vidbush.judge import director_loop as dl
from vidbush.judge import judge as J
from vidbush.models import MotionKind, MotionSpec, Narration, ShotType, SourceKind, Word
from vidbush.render.segment import _prepare_still, framed_scale


def ai_cand(shot_id: str, n: int, image: int) -> Any:
    return cand(shot_id, n, image, id=f"{shot_id}_ai_image_{n}", source=SourceKind.ai_image, licence="AI generated")


def vision(scores: dict[str, float], reasons: Optional[dict[str, str]] = None, ai_score: float = 85.0):
    """fake_vision with a per-file reason; records each prompt."""
    prompts: list[str] = []

    def vision_json(role: str, task: str, system: str, prompt: str, images: list[str], stage: str,
                    intent: str = "", details: Optional[list[str]] = None) -> dict[str, Any]:
        prompts.append(prompt)
        name = Path(images[0]).name
        score = ai_score if Path(images[0]).parent.name == "ai" else scores.get(name, 50.0)
        return {"score": score, "reason": (reasons or {}).get(name, f"scored {name}"), "rejects": [], "_mock": False}

    vision_json.prompts = prompts  # type: ignore[attr-defined]
    return vision_json


# ---------------------------------------------------------------- 1. spoken words

def test_real_candidate_prompt_leads_with_spoken_words_ai_keeps_strict_brief():
    s = shot(0)
    real = cand("shot_000", 1, 1)
    p = J.judge_prompt(s, real, "The whole beat.", "words over the shot")
    assert p.startswith("Spoken during this shot: words over the shot")
    assert "Beat narration (context): The whole beat." in p and "Director's intent (a hint, not a checklist)" in p
    assert "Beat intent:" not in p and "Must show:" not in p
    ai = ai_cand("shot_000", 1, 1)
    q = J.judge_prompt(s, ai, "The whole beat.", "words over the shot")
    assert "Spoken during" not in q and q.startswith("Narration: The whole beat.") and "Must show: steam shovel" in q
    assert J.judge_prompt(s, real, "The whole beat.").startswith("Narration: The whole beat.")  # no timings
    assert "the words spoken during the shot come first" in J.JUDGE_SYSTEM


def test_score_many_gives_the_judge_words_spoken_in_the_shot_window(ctx, monkeypatch):
    ctx.save("narration", Narration(audio_path="n.wav", duration=4.0, words=[
        Word(text="before", start=0.0, end=0.4), Word(text="edge", start=0.6, end=0.9),
        Word(text="inside", start=1.2, end=1.6), Word(text="after", start=2.6, end=3.0)]))
    s = shot(1, cands=[cand("shot_001", 1, 1)])  # window 1.0 to 2.0 s, margin 0.5 s
    fake = vision({})
    monkeypatch.setattr(ctx.seats, "vision_json", fake)
    J.score_many([(s, s.candidates[0])], ctx)
    assert fake.prompts[0].startswith("Spoken during this shot: edge inside\n")


# ---------------------------------------------------------------- 2. real over AI

def test_real_at_55_is_not_converted_to_ai_but_still_requeried(ctx, monkeypatch, registry):
    s = shot(0, ShotType.image, [cand("shot_000", 1, 1)])
    monkeypatch.setattr(ctx.seats, "vision_json", fake_vision({"sample_image_01.jpg": 58}, ai_score=95))
    out = dl.judge_and_select(shotlist([s]), ctx).shots[0]
    assert len(registry["calls"]) == 1, "below 70 still requeries"
    assert not any(c.source == SourceKind.ai_image for c in out.candidates), "no AI still generated"
    assert out.selected == "shot_000_local_1" and out.type == ShotType.image
    assert "no AI still" in out.judge_notes


def test_real_at_55_beats_a_better_scored_ai_still_in_selection(ctx, monkeypatch, registry):
    s = shot(0, ShotType.footage, [cand("shot_000", 1, 1), ai_cand("shot_000", 1, 2)])
    monkeypatch.setattr(ctx.seats, "vision_json", fake_vision({"sample_image_01.jpg": 55, "sample_image_02.jpg": 92}))
    out = dl.judge_and_select(shotlist([s]), ctx).shots[0]
    assert out.selected == "shot_000_local_1" and out.type == ShotType.image  # real still: its media sets the type


def test_picture_kind_is_the_one_classifier(monkeypatch):
    assert J.picture_kind(cand("s", 1, 1, media="video")) == J.REAL_FOOTAGE
    assert J.picture_kind(cand("s", 1, 1)) == J.REAL_STILL
    assert J.picture_kind(ai_cand("s", 1, 1)) == J.AI_PHOTO
    assert J.picture_kind(cand("s", 1, 1, source=SourceKind.motion)) == J.GRAPHIC
    monkeypatch.setattr(J, "DESIGNED_SOURCES", {"pixabay"})
    assert J.picture_kind(cand("s", 1, 1, source=SourceKind.pixabay)) == J.DESIGNED and not J.is_real(
        cand("s", 1, 1, source=SourceKind.pixabay))


# ---------------------------------------------------------------- 3. floor and branding

@pytest.mark.parametrize("text,hit", [
    ("Clip ends on a like and subscribe animation", "subscribe"),
    ("Lighthouse fits, but a station logo watermark sits in the corner.", "logo"),
    ("fits the beat, though a corner archive logo is minor", "logo"),
    ("Ends with an end screen of the channel", "end screen"),
    ("Vintage bar; no modern elements or logos.", ""),
    ("Clear harbour; watermark: none", ""),
    ("Liberty Bell in Philadelphia, free of watermarks", ""),
    ("No people, watermark or text", ""),
    ("Without people, text, or logos", ""),
    ("Clean watermark-free archival photo", ""),
    ("Fits narration, logo-free frame", ""),
    ("watermark free image of dogs", ""),
    ("Great shot. Channel name in lower third is absent", ""),
    ("Newspaper delivered to subscribers in 1920", ""),
    ("Not a perfect match, watermark or logo in corner", "watermark"),
    ("Watermark visible in corner, subject not visible", "watermark"),
    ("Station logo in corner while the tower is not visible", "logo"),
    ("asks viewers to subscribe at the end", "subscribe"),
])
def test_branding_note_reads_reason_text_and_respects_negation(text, hit):
    assert J.branding_note(text) == hit


def test_branding_the_brief_asks_for_is_subject():
    assert J.branding_note("shows the railway logo on the car", "Close detail of the railway logo") == ""


def test_branded_or_low_real_never_ships_ai_takes_the_slot(ctx, monkeypatch, registry):
    monkeypatch.setattr("vidbush.plan.vocab.AI_OPENING_S", 0.0)  # shots at 0 to 2 s; the opening rule: test_classic_rulings
    branded = shot(0, ShotType.footage, [cand("shot_000", 1, 1, media="video")])
    low = shot(1, ShotType.image, [cand("shot_001", 1, 2)])
    monkeypatch.setattr(ctx.seats, "vision_json", vision(
        {"sample_image_01.jpg": 88, "sample_image_02.jpg": 40},
        {"sample_image_01.jpg": "Right subject but the clip ends on a subscribe animation"}, ai_score=80))
    b, lo = dl.judge_and_select(shotlist([branded, low]), ctx).shots
    for out in (b, lo):
        assert out.selected_candidate().source == SourceKind.ai_image and out.type == ShotType.ai_image
        assert dl.BELOW_FLOOR_FLAG not in out.flags


def test_floor_slot_borrows_the_best_real_candidate_of_the_beat(ctx, monkeypatch, registry):
    good = shot(0, ShotType.image, [cand("shot_000", 1, 1), cand("shot_000", 2, 2)])
    weak = shot(1, ShotType.image_overlay, [cand("shot_001", 1, 3)], overlay=MotionSpec(
        kind=MotionKind.lower_third, duration=1.0, background="transparent", payload={"title": "x"}))
    sl = shotlist([good, weak])
    sl.shots[1].start, sl.shots[1].end, sl.shots[1].duration = 90.0, 94.0, 4.0  # outside the recent window, so a still may repeat
    monkeypatch.setattr(ctx.seats, "vision_json", fake_vision(
        {"sample_image_01.jpg": 90, "sample_image_02.jpg": 75, "sample_image_03.jpg": 20}))
    out = dl.judge_and_select(sl, ctx).shots[1]
    pick = out.selected_candidate()
    assert not any(c.source == SourceKind.ai_image for c in out.candidates), "no AI still while the beat has real"
    assert pick.id.startswith("shot_001_local_b") and dl.BORROWED_FLAG in pick.flags and pick.score >= 75
    assert out.type == ShotType.image_overlay and out.overlay is not None


def test_borrow_never_takes_a_later_siblings_best_and_skips_assets_already_held(ctx, monkeypatch, registry):
    # needy shot first; its donor follows. The donor's best (01) stays with it; 02 is already on the needy
    # shot (failed there), so the needy shot borrows the next one (03) instead of giving up.
    needy = shot(0, ShotType.image, [cand("shot_000", 1, 4), cand("shot_000", 2, 2, score=40.0)])
    donor = shot(1, ShotType.image, [cand("shot_001", 1, 1), cand("shot_001", 2, 2), cand("shot_001", 3, 3)])
    monkeypatch.setattr(ctx.seats, "vision_json", fake_vision(
        {"sample_image_01.jpg": 90, "sample_image_02.jpg": 85, "sample_image_03.jpg": 70,
         "sample_image_04.jpg": 20}))
    n, d = dl.judge_and_select(shotlist([needy, donor]), ctx).shots
    assert d.selected == "shot_001_local_1", "the donor keeps its best"
    assert n.selected_candidate().local_path == img(3) and dl.BORROWED_FLAG in n.selected_candidate().flags
    assert not any(c.source == SourceKind.ai_image for c in n.candidates + d.candidates)


def test_borrow_is_rejudged_when_the_donor_brief_missed_a_must_avoid_and_refused_falls_to_ai(
        ctx, monkeypatch, registry):
    monkeypatch.setattr("vidbush.plan.vocab.AI_OPENING_S", 0.0)  # shots at 0 to 2 s; the opening rule: test_classic_rulings
    monkeypatch.setattr("vidbush.judge.classic_rulings.fill_order", lambda *a: "")  # a hold would replace the still
    needy = shot(0, ShotType.image, [cand("shot_000", 1, 4)], must_avoid=["people"])
    donor = shot(1, ShotType.image, [cand("shot_001", 1, 1), cand("shot_001", 2, 3)])
    base = fake_vision({"sample_image_01.jpg": 90, "sample_image_03.jpg": 70, "sample_image_04.jpg": 20})

    def vision_json(*a: Any, **k: Any) -> dict[str, Any]:
        out = base(*a, **k)
        if "Must avoid: people" in a[3] and Path(a[4][0]).name == "sample_image_03.jpg":
            out = {**out, "score": 15.0, "reason": "a crowd of people fills the dock"}
        return out

    monkeypatch.setattr(ctx.seats, "vision_json", vision_json)
    n, d = dl.judge_and_select(shotlist([needy, donor]), ctx).shots
    copy = next(c for c in n.candidates if dl.BORROWED_FLAG in c.flags)
    assert copy.score == 15.0, "judged against the needy shot's own brief"
    assert n.selected_candidate().source == SourceKind.ai_image and n.type == ShotType.ai_image
    assert d.selected == "shot_001_local_1"


def test_nothing_meets_floor_and_generation_fails_keeps_least_bad_flagged(ctx, monkeypatch, registry):
    s = shot(0, ShotType.image, [cand("shot_000", 1, 1), cand("shot_000", 2, 2), cand("shot_000", 3, 3)])
    monkeypatch.setattr(ctx.seats, "vision_json", vision(
        {"sample_image_01.jpg": 45, "sample_image_02.jpg": 30, "sample_image_03.jpg": 49},
        {"sample_image_03.jpg": "has a channel watermark"}))

    def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("image seat down")

    monkeypatch.setattr("vidbush.visuals.ai_images.generate_ai_candidate", boom)
    out = dl.judge_and_select(shotlist([s]), ctx).shots[0]
    assert out.selected == "shot_000_local_1", "branded 49 loses to clean 45"
    assert dl.BELOW_FLOOR_FLAG in out.flags and "no_match_accepted" in out.flags


# ---------------------------------------------------------------- 4. type follows pick

def test_sync_type_per_pick_kind(monkeypatch):
    overlay = MotionSpec(kind=MotionKind.lower_third, duration=1.0, background="transparent", payload={"title": "x"})
    s = shot(0, ShotType.footage_overlay, [cand("shot_000", 1, 1), ai_cand("shot_000", 1, 2),
                                           cand("shot_000", 2, 3, media="video")], overlay=overlay)
    s.selected = "shot_000_ai_image_1"
    dl.sync_type(s)
    assert s.type == ShotType.ai_image and s.overlay is overlay
    s.selected = "shot_000_local_1"
    dl.sync_type(s)
    assert s.type == ShotType.image_overlay
    s.selected = "shot_000_local_2"
    dl.sync_type(s)
    assert s.type == ShotType.footage_overlay
    plain = shot(1, ShotType.ai_image, [cand("shot_001", 1, 1, media="video")], selected="shot_001_local_1")
    dl.sync_type(plain)
    assert plain.type == ShotType.footage
    planned = shot(2, ShotType.ai_video, [ai_cand("shot_002", 1, 1)], selected="shot_002_ai_image_1")
    dl.sync_type(planned)
    assert planned.type == ShotType.ai_video, "a planned animation waits for _finish_ai_video"
    monkeypatch.setattr(J, "DESIGNED_SOURCES", {"pixabay"})
    art = shot(3, ShotType.image, [cand("shot_003", 1, 1, source=SourceKind.pixabay)], selected="shot_003_local_1")
    dl.sync_type(art)
    assert art.type == ShotType.ai_image and dl.DESIGNED_FLAG in art.flags


def test_ensure_usable_and_segment_repeat_ai_paths_set_ai_type(ctx, monkeypatch, registry):
    monkeypatch.setattr("vidbush.plan.vocab.AI_OPENING_S", 0.0)  # shots at 0 to 2 s; the opening rule: test_classic_rulings
    empty = shot(0, ShotType.footage)
    clip = cand("shot_001", 1, 1, media="video", url="https://x/v", in_point=0.0, out_point=4.0)
    first = shot(1, ShotType.footage, [clip])
    again = shot(2, ShotType.footage, [clip.model_copy(update={"id": "shot_002_local_1"})])
    monkeypatch.setattr(ctx.seats, "vision_json", fake_vision({"sample_image_01.jpg": 90}, ai_score=80))
    a, f, g = dl.judge_and_select(shotlist([empty, first, again]), ctx).shots
    assert a.selected_candidate().source == SourceKind.ai_image and a.type == ShotType.ai_image
    assert f.type == ShotType.footage
    assert g.selected_candidate().source == SourceKind.ai_image and g.type == ShotType.ai_image


# ---------------------------------------------------------------- 5. small archival stills

def test_narrow_still_is_framed_never_on_blurred_bars(tmp_path, settings):
    """A still under half the frame wide (600 x 400 at 1.5x is 900 px) sits framed on the dark house ground."""
    from vidbush.mg.house import DEFAULT
    from vidbush.mg.palettes import hex_rgb
    kb = {"zoom0": 1.0, "zoom1": 1.0, "x0": 0.5, "y0": 0.5, "x1": 0.5, "y1": 0.5}
    img = _prepare_still(make_still(tmp_path / "n.png", size=(600, 400)), None, kb, settings, tmp_path / "c",
                         1080).astype(int)
    side = img[400:700, 40:300]
    assert abs(side.mean() - np.mean(hex_rgb(DEFAULT.ink))) < 25, "house ink ground beside the picture"
    centre = img[500:580, 900:1020]
    assert np.abs(centre - side.mean()).mean() > 20, "the picture itself in the middle"


def test_small_public_domain_archival_still_is_accepted_stock_is_not():
    pd = cand("s", 1, 1, source=SourceKind.loc, licence="No known restrictions on publication", width=600, height=450)
    assert J.local_reject(pd) is None
    nara = pd.model_copy(update={"source": "nara", "licence": "Public domain"}, deep=True)
    assert J.archival_still(nara)
    assert J.archival_still(pd.model_copy(update={"source": SourceKind.wikimedia, "licence": "No restrictions"}))
    assert "too small" in J.local_reject(pd.model_copy(update={"width": 400}))
    assert "too small" in J.local_reject(cand("s", 1, 1, source=SourceKind.pexels, licence="Pexels", width=600))
    assert "too small" in J.local_reject(pd.model_copy(update={"licence": "CC BY-SA 4.0"}))


def test_small_still_renders_whole_in_its_frame_at_a_readable_size(tmp_path, settings):
    # a still too small to cover the frame sits whole in its designed frame on the house ground, fitted to 0.8
    # of the visible height (enlarged up to 2.5x), never tiny on a blurred fill
    p = make_still(tmp_path / "small.png", size=(700, 460))
    kb = {"zoom0": 1.0, "zoom1": 1.0, "x0": 0.5, "y0": 0.5, "x1": 0.5, "y1": 0.5}
    img = _prepare_still(p, None, kb, settings, tmp_path / "cache", 1080).astype(int)
    assert img.shape[:2] == (1080, 1920)
    s = framed_scale(700, 460, 1920, 1080)
    fw, fh = int(700 * s), int(460 * s)  # 1314 x 864, centred
    assert fw > 700 * 1.5
    from PIL import Image

    from vidbush.render.segment import framed_image, to_8bit_rgb
    ref = np.asarray(framed_image(to_8bit_rgb(Image.open(p)), 1920, 1080, 1080)).astype(int)
    assert np.abs(img - ref).mean() < 1, "framed on the house ground, not on a blurred fill"
    big = _prepare_still(make_still(tmp_path / "big.png", size=(1600, 1000)), None, kb, settings,
                         tmp_path / "cache", 1080).astype(int)
    assert np.abs(np.diff(big[100:900, 20:300], axis=1)).mean() > 2, "a large still still covers the frame"
    # a derived detail crop (half of a 1920 still) is a zoom: it still covers the frame, no blurred border
    full = make_still(tmp_path / "full.png", size=(1920, 1080))
    zoom = _prepare_still(full, [0.25, 0.25, 0.5, 0.5], kb, settings, tmp_path / "cache", 1080).astype(int)
    assert np.abs(np.diff(zoom[100:900, 20:300], axis=1)).mean() > 2, "a crop of a large still covers the frame"


# ---------------------------------------------------------------- 6. short clip penalty

def test_short_window_in_a_long_file_is_not_penalised(tmp_path):
    long = make_clip(tmp_path / "long.mp4", 6.0, rate=30)
    s = shot(0, ShotType.footage)
    s.duration = 5.0
    c = cand("shot_000", 1, 1, media="video", local_path=str(long), in_point=0.5, out_point=2.0)
    assert J._short_clip_penalty(s, c, 80.0, "ok") == (80.0, "ok")
    short = make_clip(tmp_path / "short.mp4", 2.0, rate=30)
    assert J._short_clip_penalty(s, c.model_copy(update={"local_path": str(short)}), 80.0, "ok")[0] == 65.0


def test_finalize_flags_small_archival_instead_of_low_res(ctx, monkeypatch):
    from vidbush.source import keyframes, registry as reg
    monkeypatch.setattr(keyframes, "extract_keyframes", lambda c, d, **kw: None)
    pd = cand("x", 1, 1, source=SourceKind.wikimedia, licence="Public domain", width=700, height=500)
    stock = cand("x", 2, 2, source=SourceKind.pexels, licence="Pexels", width=1100, height=700)
    out = reg.finalize(shot(0), [pd, stock], ctx)
    assert "small_archival" in out[0].flags and "low_res" not in out[0].flags
    assert "low_res" in out[1].flags


def test_a_provider_outage_is_waited_out_not_scored_zero(monkeypatch):
    """All judge providers failing is not a verdict: the candidate is retried after a wait, never given 0."""
    from types import SimpleNamespace
    from vidbush.judge import judge as JM
    from vidbush.providers.base import ProviderError
    from vidbush.models import Candidate, Shot, ShotType

    calls = {"n": 0}

    def fake_score(shot, cand, ctx, beat, spoken):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ProviderError("all providers failed for judge: closerouter: transport getaddrinfo failed")
        return 81.0, "fits the words", None

    monkeypatch.setattr(JM, "score_candidate", fake_score)
    monkeypatch.setattr(JM, "narration_by_beat", lambda ctx: {})
    monkeypatch.setattr(JM, "narration_words", lambda ctx: [])
    monkeypatch.setattr(JM, "OUTAGE_WAITS_S", (0.01,))
    log = SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None)
    shot = Shot(id="s1", index=0, beat_id="b", start=0, end=4, duration=4, type=ShotType.footage, intent="x")
    cand = Candidate(id="c1", source="youtube", media="video", url="https://y/1")
    JM.score_many([(shot, cand)], SimpleNamespace(log=log), workers=1)
    assert cand.score == 81.0 and cand.reject_reason is None and calls["n"] == 2


def test_an_outage_that_outlasts_the_waits_leaves_the_candidate_unscored(monkeypatch):
    from types import SimpleNamespace
    from vidbush.judge import judge as JM
    from vidbush.providers.base import ProviderError
    from vidbush.models import Candidate, Shot, ShotType

    def down(*a, **k):
        raise ProviderError("all providers failed for judge: closerouter: marked down")

    monkeypatch.setattr(JM, "score_candidate", down)
    monkeypatch.setattr(JM, "narration_by_beat", lambda ctx: {})
    monkeypatch.setattr(JM, "narration_words", lambda ctx: [])
    monkeypatch.setattr(JM, "OUTAGE_WAITS_S", (0.01,))
    log = SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None)
    shot = Shot(id="s1", index=0, beat_id="b", start=0, end=4, duration=4, type=ShotType.footage, intent="x")
    cand = Candidate(id="c1", source="youtube", media="video", url="https://y/1")
    import pytest
    with pytest.raises(ProviderError, match="unjudged"):  # the stage stops; resume rescores from the cache
        JM.score_many([(shot, cand)], SimpleNamespace(log=log), workers=1)
    assert cand.score is None and cand.reject_reason is None and "unavailable" in cand.judge_reason


def _unusable_ctx(tmp_path, replies, with_fresh):
    from types import SimpleNamespace
    from PIL import Image
    frame = tmp_path / "k0.jpg"
    Image.new("RGB", (1280, 720), (90, 90, 120)).save(frame)
    sent: list = []

    if with_fresh:
        def vision_json(role, task, system, prompt, images, stage, intent="", details=None, fresh=False):
            sent.append(fresh)
            return replies.pop(0)
    else:
        def vision_json(role, task, system, prompt, images, stage, **k):
            sent.append(k.get("fresh"))
            return replies.pop(0)
    log = SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None)
    return SimpleNamespace(seats=SimpleNamespace(vision_json=vision_json), stage="judge", log=log), str(frame), sent


@pytest.mark.parametrize("with_fresh", [True, False])
def test_an_unusable_judge_reply_is_retried_then_left_unjudged(tmp_path, with_fresh):
    """A reply with no usable score is asked again (fresh when the seat supports it), never scored 50."""
    from vidbush.judge import judge as JM
    from vidbush.models import Candidate, Shot, ShotType
    ctx, frame, sent = _unusable_ctx(tmp_path, [{"reason": "?"}, "garbage", {"score": "high"}], with_fresh)
    shot = Shot(id="s1", index=0, beat_id="b", start=0, end=4, duration=4, type=ShotType.footage, intent="x")
    cand = Candidate(id="c1", source="youtube", media="video", url="https://y/1", keyframes=[frame],
                     width=1920, height=1080)
    JM.score_many([(shot, cand)], ctx, workers=1)
    assert cand.score is None and cand.reject_reason is None and cand.judge_reason == "judge reply unusable"
    assert sent == ([False, True, True] if with_fresh else [None, None, None])
    ctx2, _, sent2 = _unusable_ctx(tmp_path, [{"reason": "?"}, {"score": 77, "reason": "fits"}], with_fresh)
    assert JM.score_candidate(shot, cand, ctx2)[0] == 77.0 and len(sent2) == 2


def test_an_unjudged_candidate_never_ranks_over_a_judged_one():
    from vidbush.judge import director_loop as DL
    from vidbush.models import Candidate, Shot, ShotType
    unjudged = Candidate(id="u", source="youtube", media="video", url="https://y/u", judge_reason="judge reply unusable")
    judged = Candidate(id="j", source="youtube", media="video", url="https://y/j", score=0.0, judge_reason="weak")
    shot = Shot(id="s1", index=0, beat_id="b", start=0, end=4, duration=4, type=ShotType.footage, intent="x",
                candidates=[unjudged, judged])
    assert [c.id for c in DL._ranked(shot)] == ["j", "u"]
    assert not DL._shippable(unjudged, shot)



def _sel_ctx():
    from types import SimpleNamespace
    log = SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None)
    return SimpleNamespace(log=log, settings=SimpleNamespace(judge=SimpleNamespace(threshold=70, ai_retries=0)))


def test_the_fallback_never_ships_an_unjudged_candidate_while_a_judged_one_exists():
    """Judged A repeats a banned neighbour segment, unjudged B is free: the fallback still keeps judged A."""
    from vidbush.judge import director_loop as DL
    from vidbush.models import Candidate, Shot, ShotType
    a = Candidate(id="a", source="youtube", media="video", url="https://y/a", score=20.0, judge_reason="weak")
    b = Candidate(id="b", source="youtube", media="video", url="https://y/b", judge_reason="judge reply unusable")
    s = Shot(id="s1", index=0, beat_id="b", start=0, end=4, duration=4, type=ShotType.footage, intent="x",
             candidates=[b, a])

    class Usage(DL._Usage):
        def banned(self, c, scene_id, shot=None):
            return c.id == "a"
    pick = DL._choose(s, Usage(), 70.0, _sel_ctx())[0]
    assert pick.id == "a"
    DL._apply(s, pick, True, [])
    assert DL.UNJUDGED_FLAG not in s.flags
    only = Shot(id="s2", index=1, beat_id="b", start=4, end=8, duration=4, type=ShotType.footage, intent="x",
                candidates=[b.model_copy()])
    pick = DL._choose(only, DL._Usage(), 70.0, _sel_ctx())[0]
    DL._apply(only, pick, True, [])
    assert pick.score is None and DL.UNJUDGED_FLAG in only.flags  # nothing judged at all: shipped, flagged


def test_add_ai_returns_no_unjudged_take(monkeypatch):
    """No AI take judged: add_ai returns None, the editor drops the edit, the selection keeps a judged pick."""
    import pytest as _pytest
    from types import SimpleNamespace
    from vidbush.editor import ops
    from vidbush.editor.retime import EditError
    from vidbush.judge import ai_checks
    from vidbush.judge import director_loop as DL
    from vidbush.models import Candidate, Shot, ShotType
    from vidbush.visuals import ai_images
    monkeypatch.setattr(ai_images, "generate_ai_candidate", lambda shot, ctx, prompt=None, problem="", reuse=True: Candidate(
        id=f"{shot.id}_ai_{len(shot.candidates)}", source="ai_image", media="image"))
    monkeypatch.setattr(DL, "_prefilter_and_score", lambda pairs, ctx, workers=1: None)  # judge reply unusable
    monkeypatch.setattr(ai_checks, "check_still", lambda *a, **k: None)
    s = Shot(id="s1", index=0, beat_id="b", start=0, end=4, duration=4, type=ShotType.ai_image, intent="x")
    assert DL.add_ai(s, _sel_ctx()) is None and len(s.candidates) == 1
    assert DL._try_ai(Shot(id="s3", index=2, beat_id="b", start=0, end=4, duration=4, type=ShotType.footage,
                           intent="x"), _sel_ctx()) is False
    with _pytest.raises(EditError):
        ops._ai_candidate(SimpleNamespace(ctx=_sel_ctx), s, None)


def _refusing_ctx(tmp_path, refused: set[str]):
    """The real provider client with two judge providers that answer, and refuse the pictures named."""
    from types import SimpleNamespace
    from PIL import Image
    from vidbush.providers.base import CallResult, CostTracker, ProviderClient, ProviderSpec, RefusalError
    client = ProviderClient(CostTracker("t"), sleep=lambda s: None)
    specs = [ProviderSpec(name=f"refusal_test_{n}", type="openai_compat", model="m", base_url="u", api_key="k")
             for n in "ab"]

    def vision_json(role, task, system, prompt, images, stage, **k):
        def fn(spec):
            if Path(images[0]).stem in refused:
                raise RefusalError("no content in response")
            return CallResult(value={"score": 80, "reason": "ok", "rejects": []}, provider=spec, mock=False)
        return client.call(role, stage, specs, fn).value

    pairs = []
    for name in ("war", "harbour"):
        Image.new("RGB", (1280, 720), (90, 90, 120)).save(tmp_path / f"{name}.jpg")
        pairs.append((shot(0), cand("shot_000", len(pairs), 1, id=name, keyframes=[str(tmp_path / f"{name}.jpg")])))
    log = SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None)
    return pairs, SimpleNamespace(seats=SimpleNamespace(vision_json=vision_json), stage="judge", log=log,
                                  maybe_load=lambda *a: None)


def test_a_refused_picture_is_left_unjudged_without_a_wait(tmp_path, monkeypatch):
    from vidbush.judge import judge as JM
    monkeypatch.setattr(JM.time, "sleep", lambda s: pytest.fail("a refusal is not an outage"))
    pairs, c = _refusing_ctx(tmp_path, {"war"})
    JM.score_many(pairs, c)
    assert [x.score for _, x in pairs] == [None, 80.0] and pairs[0][1].judge_reason == JM.UNUSABLE_REASON
    assert pairs[0][1].reject_reason is None


def test_a_seat_that_refuses_every_picture_stops_the_stage(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from vidbush.judge import director_loop as DL, judge as JM, pick_stage
    from vidbush.providers.base import ProviderError
    pairs, c = _refusing_ctx(tmp_path, {"war", "harbour"})
    assert JM.score_many(pairs, c) == ["war", "harbour"]  # a small later batch leaves them unjudged
    monkeypatch.setattr(pick_stage, "is_clause_project", lambda ctx: False)
    monkeypatch.setattr(DL, "apply_prefilter", lambda *a: None)
    c.settings = SimpleNamespace(judge=SimpleNamespace(threshold=70))
    s = pairs[0][0]
    s.candidates = [x for _, x in pairs]
    with pytest.raises(ProviderError, match="refused all 2"):
        DL.judge_and_select(SimpleNamespace(shots=[s]), c)
    old = pairs[0][1].model_copy(update={"id": "old", "score": 80.0, "judge_reason": "ok", "keyframes": []})
    s.candidates.append(old)  # the seat worked before: a re-sourced shot keeps its judged picture
    monkeypatch.setattr(DL, "_select_all", lambda *a: None)
    monkeypatch.setattr(DL, "_resolve", lambda *a: "")
    DL.judge_and_select(SimpleNamespace(shots=[s]), c)
    assert [x.score for x in s.candidates] == [None, None, 80.0]


def test_keyframes_are_cut_side_by_side_with_the_ids_and_order_of_one_by_one(ctx, monkeypatch):
    import threading
    from vidbush.source import keyframes, registry as reg
    together = threading.Barrier(2, timeout=10)

    def cut(c, d, **kw):
        if c.url.endswith("1"):
            raise RuntimeError("broken file")
        together.wait()
    monkeypatch.setattr(keyframes, "extract_keyframes", cut)
    files = [cand("x", n, n + 1, source=SourceKind.pexels, licence="Pexels", width=1920, height=1080,
                  url=f"https://pexels.test/{n}") for n in range(3)]
    out = reg.finalize(shot(0), files, ctx)
    assert [(c.id, c.url[-1]) for c in out] == [("shot_000_pexels_0", "0"), ("shot_000_pexels_2", "2")]
