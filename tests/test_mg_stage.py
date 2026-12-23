"""render_all_motion: candidates, overlays, cache reuse, stale overlay cleanup."""
from __future__ import annotations

from pathlib import Path

from vidbush.mg import builders as b
from vidbush.models import Candidate, Shot, ShotList, ShotType, SourceKind


def tiny_shotlist() -> ShotList:
    shots = [
        Shot(id="s1", beat_id="b1", start=0, end=1, duration=1.0, type=ShotType.motion_graphic, intent="cost",
             motion=b.number_card_spec("$375M", "Cost", count_up=True, duration=6.0),
             candidates=[Candidate(id="s1_motion_1", source=SourceKind.motion, local_path="old.mp4")]),
        Shot(id="s2", beat_id="b1", start=1, end=4, duration=3.0, type=ShotType.footage_overlay, intent="who",
             overlay=b.lower_third_spec("Theodore Roosevelt", "President")),
        Shot(id="s3", beat_id="b2", start=2, end=3, duration=1.0, type=ShotType.footage, intent="ships",
             overlay=b.callout_spec("Stale"), overlay_path="work/mg/stale.mov"),
        Shot(id="s4", beat_id="b2", start=3, end=4, duration=1.0, type=ShotType.motion_graphic, intent="Broken chart",
             motion=b.bar_chart_spec(["a"], [1]).model_copy(update={"payload": {"labels": "x"}})),
    ]
    return ShotList(project_id="t1", width=320, height=180, duration=4.0, shots=shots)


def test_render_all_motion_and_cache(make_ctx) -> None:
    from vidbush.mg.renderer import render_all_motion
    ctx = make_ctx()
    ctx.settings.render.workers = 2
    sl, outs = render_all_motion(tiny_shotlist(), ctx)
    s1, s2, s3, s4 = sl.shots
    motion = [c for c in s1.candidates if c.source == SourceKind.motion]
    assert len(motion) == 1 and s1.selected == "s1_motion_1"
    cand = motion[0]
    assert cand.media == "video" and cand.licence == "generated" and cand.score is None
    assert Path(cand.local_path).exists() and Path(cand.keyframes[0]).exists()
    assert Path(cand.local_path).parent == ctx.work / "mg"
    assert s2.overlay_path.endswith(".mov") and Path(s2.overlay_path).exists()
    assert s3.overlay_path == ""
    assert s4.selected is None  # an invalid spec draws nothing, never a text card of its title or intent
    assert len(outs) == 2
    mtimes = {p: p.stat().st_mtime_ns for p in outs}
    sl2, outs2 = render_all_motion(tiny_shotlist(), ctx)
    assert outs2 == outs
    assert all(p.stat().st_mtime_ns == mtimes[p] for p in outs2)
    log = ctx.log.path.read_text()
    assert '"cached": 2' in log and "invalid bar_chart payload" in log


def test_cache_key_includes_renderer_and_version(make_ctx) -> None:
    from vidbush.mg import renderer as r
    ctx = make_ctx()
    spec = b.number_card_spec("10", "Ten", duration=2.0)
    base = r.mg_key(spec, ctx.settings)
    other = ctx.settings.model_copy(deep=True)
    other.render.renderer = "remotion"
    assert r.mg_key(spec, other) != base
    assert r.mg_key(spec, ctx.settings) == base


def test_failed_render_draws_nothing_and_is_retried(make_ctx, monkeypatch) -> None:
    """A renderer error writes no clip and no text card: the shot shows its picture; the next run retries."""
    from vidbush.mg import renderer as r
    from vidbush.render import mg_python
    ctx = make_ctx()
    ctx.settings.render.workers = 1
    real = mg_python.render_spec_python
    broken = {"on": True}

    def flaky(spec, out, alpha, settings):  # noqa: ANN001
        if broken["on"]:
            raise RuntimeError("drawing bug")
        return real(spec, out, alpha, settings)

    monkeypatch.setattr(mg_python, "render_spec_python", flaky)
    pic = Candidate(id="s1_wikimedia_0", source=SourceKind.wikimedia, local_path="pic.jpg", score=0.4,
                    flags=["alt:loose"])
    fit = Candidate(id="s1_wikimedia_1", source=SourceKind.wikimedia, local_path="fit.jpg", score=0.2,
                    flags=["alt:fitting"])
    sl = ShotList(project_id="t1", width=320, height=180, duration=1.0, shots=[
        Shot(id="s1", beat_id="b1", start=0, end=1, duration=1.0, type=ShotType.motion_graphic, intent="cost",
             motion=b.number_card_spec("$375M", "Cost", duration=1.0), candidates=[pic, fit])])
    sl, outs = r.render_all_motion(sl, ctx)
    assert outs == [] and not list((ctx.work / "mg").glob("*.mp4"))
    assert sl.shots[0].selected == "s1_wikimedia_1"  # the planner's fitting alternate first
    broken["on"] = False
    sl, outs2 = r.render_all_motion(sl, ctx)
    assert len(outs2) == 1 and outs2[0].exists() and ".fallback" not in outs2[0].name
    assert sl.shots[0].selected_candidate().local_path == str(outs2[0])


def test_layout_clips_are_outputs_of_the_stage(make_ctx, monkeypatch) -> None:
    """A resume reruns the stage when a designed layout clip is gone, so the clips must be listed."""
    from vidbush.mg import renderer as r
    from vidbush.mg.layouts import stage
    from vidbush.models import LayoutKind, LayoutSpec
    monkeypatch.setattr(stage, "render_shot_layouts", lambda sl, ctx: {})
    spec = LayoutSpec(kind=next(iter(LayoutKind)))
    panel = Shot(id="s1", beat_id="b1", start=0, end=4, duration=4.0, type=ShotType.footage, intent="a",
                 layout=spec, overlay_path="panel.mov",
                 candidates=[Candidate(id="p", source=SourceKind.local, local_path="clip.mp4")], selected="p")
    full = Shot(id="s2", beat_id="b1", start=4, end=8, duration=4.0, type=ShotType.motion_graphic, intent="b",
                layout=spec, candidates=[Candidate(id="s2_layout_1", source=SourceKind.motion, local_path="full.mp4")],
                selected="s2_layout_1")
    _, outs = r.render_all_motion(ShotList(project_id="t1", duration=8.0, shots=[panel, full]), make_ctx())
    assert outs == [Path("panel.mov"), Path("full.mp4")]
