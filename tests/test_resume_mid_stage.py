"""A film stopped in the middle of any stage resumes without doing its finished work again.

The stop is a BaseException out of the second unit of work, as a killed process leaves things: nothing is caught, no
stage is saved. Every file the stage had finished must still be the same file after the resume."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from test_judge_director import cand
from vidbush.audio import narration
from vidbush.jobs import stages
from vidbush.jobs.pipeline import create_project, load_project, run_project
from vidbush.judge import director_loop
from vidbush.mg import renderer
from vidbush.models import Candidate, InputMode, Shot, ShotList, ShotType, StageStatus
from vidbush.render import assemble, thumbnails
from vidbush.source import base, checkpoint, firstlook, keyframes, registry


class Stop(BaseException):
    """The process is killed."""


def stop_at(monkeypatch: pytest.MonkeyPatch, obj: Any, name: str, n: int) -> None:
    real, lock, calls = getattr(obj, name), threading.Lock(), [0]

    def fn(*a: Any, **k: Any) -> Any:
        with lock:
            calls[0] += 1
            now = calls[0]
        if now >= n:
            raise Stop(name)
        return real(*a, **k)
    monkeypatch.setattr(obj, name, fn)


# ---------------------------------------------------------------- sourcing and second searches, shot by shot

@pytest.fixture
def world(make_ctx: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    ctx = make_ctx()
    ctx.extra["resumable"] = True
    fetched: list[str] = []
    cut: list[str] = []

    class Web:
        name, media, uses_real_thing, matches_description = "pexels", {"image"}, False, True
        classes = base.SOURCE_CLASSES

        def search(self, query: str, media: str, n: int, settings: Any, shot: Any = None, **_: Any) -> Any:
            return [base.RawResult(source="pexels", url=f"https://pexels.test/{query.replace(' ', '_')}", title=query,
                                   media="image", width=1920, height=1080)]

        def fetch(self, raw: Any, out_dir: Path, shot: Shot, settings: Any) -> list[Candidate]:
            fetched.append(raw.url)
            return [cand(shot.id, 0, 1 + len(fetched) % 5, source="pexels", url=raw.url, width=1920, height=1080)]

    def frames(c: Candidate, d: Any, **k: Any) -> None:
        cut.append(c.url)
        c.keyframes = [c.local_path]
    monkeypatch.setattr(registry, "active_adapters", lambda c: [Web()])
    monkeypatch.setattr(registry, "_workers", lambda: 1)
    monkeypatch.setattr(firstlook, "order", lambda shot, plan, *a, **k: plan)
    monkeypatch.setattr(keyframes, "extract_keyframes", frames)
    return ctx, fetched, cut


def film(n: int) -> ShotList:
    return ShotList(project_id="t1", duration=4.0 * n, shots=[
        Shot(id=f"shot_{i:03d}", index=i, beat_id=f"b{i}", scene_id="s0", start=4.0 * i, end=4.0 * i + 4, duration=4.0,
             type=ShotType.image, intent=f"harbour crane {i}", must_show=[f"harbour crane {i}"],
             queries=[f"harbour crane {i}"]) for i in range(n)])


def test_sourcing_stopped_half_way_keeps_the_finished_shots(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx, fetched, cut = world
    whole = registry.source_all(film(4), ctx)
    checkpoint.clear(ctx)
    fetched.clear(), cut.clear()
    with monkeypatch.context() as m, pytest.raises(Stop):
        stop_at(m, registry, "_source_with_plan", 3)
        registry.source_all(film(4), ctx)
    done = list(fetched)
    assert 0 < len(done) < len({c.url for s in whole.shots for c in s.candidates})
    out = registry.source_all(film(4), ctx)
    assert len(fetched) == len(set(fetched)) and cut == fetched  # nothing fetched or cut twice
    assert [[c.url for c in s.candidates] for s in out.shots] == [[c.url for c in s.candidates] for s in whole.shots]


def test_a_second_search_finished_before_the_stop_is_not_repeated(world: Any) -> None:
    ctx, fetched, _ = world
    shot = film(1).shots[0]
    first = registry.source_shot(shot, ctx, ["harbour crane 0 night"])
    again = registry.source_shot(shot, ctx, ["harbour crane 0 night"])
    assert first and [c.id for c in again] == [c.id for c in first] and len(fetched) == len(set(fetched))
    Path(ctx.work / "sourced").rename(ctx.work / "gone")
    n = len(fetched)
    registry.source_shot(shot, ctx, ["harbour crane 0 night"])
    assert len(fetched) > n  # no note, no memory
    ctx.extra.pop("resumable")
    n = len(fetched)
    registry.source_shot(shot, ctx, ["harbour crane 0 night"])
    assert len(fetched) > n  # an operator who asks again gets a new search


def test_a_kept_shot_with_a_file_gone_is_sourced_again(world: Any, tmp_path: Path) -> None:
    ctx, _, _ = world
    path = checkpoint.path_for(film(1).shots[0], ctx)
    checkpoint.save(path, [cand("shot_000", 0, 1, local_path=str(tmp_path / "gone.jpg"))])
    assert path.is_file() and checkpoint.load(path) == ([], set())


def test_a_stopped_packaging_stage_does_not_buy_its_picture_again(make_ctx: Any, monkeypatch: Any) -> None:
    ctx, bought = make_ctx(), []

    def image(prompt: str, out: Path, stage: str) -> Any:
        bought.append(prompt)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"png")
        return out, False
    monkeypatch.setattr(ctx.seats, "image", image)
    for concept in ("A harbour", "A harbour", "A glacier"):
        thumbnails._ai_background(concept, ctx, ctx.work)
    assert len(bought) == 2
    ctx.extra["forced"], ctx.extra["edit_render"] = {"packaging"}, True  # the render of an edit
    thumbnails._ai_background("A glacier", ctx, ctx.work)
    assert len(bought) == 2
    ctx.extra["edit_render"] = False  # asked for by hand: the picture was not liked
    thumbnails._ai_background("A glacier", ctx, ctx.work)
    assert len(bought) == 3


def test_a_kept_shot_is_not_used_under_other_rules(world: Any, tmp_path: Path) -> None:
    ctx, _, _ = world
    shot = film(1).shots[0]
    paths = [checkpoint.path_for(shot, ctx)]
    ctx.brand.blocklist = ["pexels.test"]
    paths.append(checkpoint.path_for(shot, ctx))
    ctx.settings.sources.local_library = str(tmp_path / "own")
    paths.append(checkpoint.path_for(shot, ctx))
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "harbour.jpg").write_bytes(b"jpg")
    paths.append(checkpoint.path_for(shot, ctx))
    assert len(set(paths)) == 4 and checkpoint.path_for(shot, ctx) == paths[-1]


def test_a_kept_shot_still_tells_its_neighbours_what_it_planned(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """It planned more than it fetched; the shots after it prefer other pictures than the ones it planned."""
    ctx, _, _ = world
    plans: list[Any] = []
    real = registry.plan_shot
    monkeypatch.setattr(registry, "plan_shot", lambda raws, b, recent, *a: plans.append(set(recent)) or real(raws, b, recent, *a))
    first = film(2)
    checkpoint.save(checkpoint.path_for(first.shots[0], ctx), [cand("shot_000", 0, 1, url="https://pexels.test/a")],
                    {"https://pexels.test/a", "https://pexels.test/b"})
    registry.source_all(first, ctx)
    assert plans[0] == {"https://pexels.test/a", "https://pexels.test/b"}


def test_no_more_shots_load_previews_at_once_than_before(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx, _, _ = world
    now, most, lock = [0], [0], threading.Lock()

    def look(shot: Shot, plan: Any, *a: Any, **k: Any) -> Any:
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.05)
        with lock:
            now[0] -= 1
        return plan
    monkeypatch.setattr(firstlook, "order", look)
    monkeypatch.setattr(registry, "_workers", lambda: 4)
    monkeypatch.setattr(registry, "_LOOKING", threading.BoundedSemaphore(2))
    registry.source_all(film(8), ctx)
    assert most[0] == 2


# ---------------------------------------------------------------- the whole pipeline, stopped inside each stage

STOPS = {  # stage -> (object, function, the call that never returns)
    "narration": (narration, "synthesize_chunk", 2),
    "shotlist": (stages, "record_fallbacks", 1),
    "sourcing": (registry, "_source_with_plan", 3),
    "judge": (director_loop, "_select_all", 1),
    "visuals": (stages.StageContext, "save", 1),
    "motion": (renderer, "_still_notes_and_grades", 1),
    "mix": (stages.StageContext, "rng", 1),
    "assembly": (assemble, "render_segment", 3),
    "packaging": (thumbnails, "_ai_background", 1),
}
MADE = ("work/narration", "work/mg", "work/segments", "work/ai", "sources")  # where finished pieces live


def made(root: Path) -> dict[str, int]:
    return {str(p.relative_to(root)): p.stat().st_mtime_ns for d in MADE for p in (root / d).rglob("*")
            if p.is_file() and ".tmp" not in p.name}


@pytest.mark.slow
def test_a_film_stopped_inside_every_stage_keeps_every_finished_piece(settings: Any, tmp_path: Path,
                                                                      monkeypatch: Any) -> None:
    script = tmp_path / "s.md"
    script.write_text("# The harbour\n\n## Arrival\n\nThe convoy came in at dawn. Crews unloaded 400 crates before noon."
                      "\n\n## Night\n\nBy night the quay was empty. In 1943 the last ship left for the north.",
                      encoding="utf-8")
    create_project(settings, "stopped", InputMode.script, script_path=str(script), seed=3)
    root = Path(settings.output_folder) / "stopped"
    for stage, (obj, name, n) in STOPS.items():
        with monkeypatch.context() as m, pytest.raises(Stop):
            stop_at(m, obj, name, n)
            run_project(settings, "stopped", echo=False)
        project = load_project(settings, "stopped")
        assert project.stages[stage].status == StageStatus.running, f"the stop missed {stage}"
        before = made(root)
        project = run_project(settings, "stopped", echo=False, until=stage)
        assert project.stages[stage].status == StageStatus.done
        after = made(root)
        assert {k: after.get(k) for k in before} == before, f"{stage} made finished pieces again"
    assert run_project(settings, "stopped", echo=False).status in ("done", "needs_review")
