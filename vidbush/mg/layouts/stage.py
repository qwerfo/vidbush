"""Rendering the shot list's layouts in the motion stage.

For every shot carrying a LayoutSpec (Shot.layout, written by the planner):
- the elements are timed from the narration words (timing.cue_times);
- a layout is shown whole or not at all: every anchored element must be spoken inside the shot, every
  picture, place and route it names must be real and drawable (job.missing), and it must stay at least
  3 s from its first word. Otherwise it is dropped (a render decision: the spec stays) and the shot shows a
  real picture of its own, the planner's fitting alternate before its loose one;
- a full layout (every non-panel kind, or presentation "full"/None) whose first words come within
  FULL_LATE_S of the cut renders to an opaque clip for the whole shot and becomes the shot's selected
  candidate (source motion, so it is never credited to a third party); one whose words come later is an
  alpha overlay entering on its first words over the shot's own picture, so no bare ground is ever held;
- a panel presentation is placed from the shot's own picture (placement.py) and renders to an alpha
  overlay that starts when its first element is spoken (Shot.layout_at) and ends when its content stops
  being relevant (_panel_window), not at the cut. With no clear position it is shown full
  frame instead (whole beats not at all), under the full layout's own timing rules.
A dropped layout is logged as a warning and flags the shot (GRAPHIC_DROPPED) for the QA report.
Every decision goes into Shot.layout_notes. Clips are cached by a hash of everything that changes pixels.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Optional

import numpy as np

from ...models import (GENERATED_SOURCES, PANEL_LAYOUT_KINDS, Candidate, LayoutKind, Narration, Shot, ShotList,
                       ShotType, SourceKind, StyleProfile)
from ...util import stable_hash
from ..house import SETTLE_S, house_style
from ..places import film_of
from ..spelling import shown_of, written, written_layout
from . import comp_class, render_full, render_panel
from .base import FrameProfile, LayoutJob
from .data import ROWS
from .jobs import make_job
from .panel import DOCK_S, NEVER, OUT_S, PanelPlan, change_time, large_rect
from .timing import anchor_span

LAYOUT_RENDER_VERSION = "layouts-16"  # bump when drawing code changes pixels
PANEL_READ_S = 0.8  # a panel stays at least this long after the last word it shows, whole for COMPLETE_MIN_S, then leaves
PANEL_MIN_S = 3.0  # a panel is on screen at least this long from its first word, else it is not shown
FULL_MIN_S, FULL_MAX_S = 3.0, 7.0  # a full layout lasts at least FULL_MIN_S from its first word to the cut
FULL_LATE_S = 0.75  # first words later than this after the cut: the layout enters on them, over the picture
DOC_MAX_S = 14.0  # a document read in two or three marked passages needs longer than a card
GRAPHIC_DROPPED = "graphic_dropped"  # shot flag: a planned graphic could not be shown whole, so it is not shown
SAMPLES = 4  # frames of the underlying picture read for placement
PANEL_ONLY = (LayoutKind.fact_tile, LayoutKind.name_card, LayoutKind.equals_card)  # never shown full frame for want of a place
# where a kind belongs when the picture leaves the choice, so panels do not all sit in one corner
LIKES = {LayoutKind.name_card: ("lower_left", "lower_right"), LayoutKind.equals_card: ("lower_right", "lower_left"),
         LayoutKind.fact_tile: ("left_centre", "right_centre"), LayoutKind.step_chain: ("right_centre", "upper_right"),
         LayoutKind.share: ("upper_right", "upper_left"), LayoutKind.size_grid: ("upper_right", "upper_left")}
SPARE = 2  # frames a part of a run runs on past its cut (never seen), so the panel cannot blink off before it
PANEL_SHRINK = (0.85, 0.72)  # smaller sizes tried when no position clears the picture at the preferred size


def frame_profile(profile: StyleProfile) -> FrameProfile:
    return FrameProfile(letterbox=profile.letterbox.enabled, captions=profile.captions.enabled,
                        ratio=profile.letterbox.ratio)


def presentation_of(shot: Shot) -> str:
    spec = shot.layout
    if spec is None or spec.kind not in PANEL_LAYOUT_KINDS:
        return "full"
    return spec.presentation or "full"


def _history(shots: list[Shot], upto: int, spec: Any) -> list[str]:
    """Earlier events of timelines with the same id, for a timeline that returns."""
    if spec.kind != LayoutKind.timeline or not spec.id:
        return []
    out: list[str] = []
    for s in shots[:upto]:
        lay = s.layout
        if lay is not None and lay.kind == LayoutKind.timeline and lay.id == spec.id:
            out += [e.text for e in lay.elements if e.role == "event" and e.text not in out]
    return out


def panel_share(spec: Any, extra: Optional[dict] = None) -> tuple[float, float]:
    cls = comp_class(spec.kind)
    share = getattr(cls, "panel_share", None)
    if not callable(share):
        return tuple(cls.panel_size)  # type: ignore[return-value]
    try:
        return tuple(share(spec, extra))  # type: ignore[return-value]
    except TypeError:  # kinds whose size does not depend on the job's extra
        return tuple(share(spec))  # type: ignore[return-value]


def first_word(job: LayoutJob) -> float:
    """Seconds into the clip of the layout's first spoken word (0 when nothing is anchored)."""
    return max(0.0, min((c.word for c in job.cues if c.found), default=0.0))


def enters(job: LayoutJob) -> float:
    """Seconds into the clip the layout enters: with its first element, a document early enough that the page is
    seen before its first passage is read."""
    at = min((c.appear for c in job.cues if c.found), default=0.0)
    if job.spec.kind == LayoutKind.document_focus:
        from .document import PAGE_LEAD_S
        said = [c.word for _, e, c in job.els("quote") + job.els("mark") if c.found]
        at = min(at, min(said, default=at) - PAGE_LEAD_S)
    return max(0.0, at)


def _panel_window(job: LayoutJob, presentation: str, shot_dur: float) -> Optional[tuple[float, float]]:
    """(start, end) of a panel inside the shot: from its first element (lead included) until it has stood whole for
    COMPLETE_MIN_S and its last word is PANEL_READ_S old (longer only hides the picture), and at
    least PANEL_MIN_S from the first word; None when the cut comes sooner (never clipped short)."""
    found = [c for c in job.cues if c.found]
    start = enters(job)
    first = first_word(job)
    if shot_dur - first < PANEL_MIN_S - 1e-6:
        return None
    end = max((max(c.appear + SETTLE_S + COMPLETE_MIN_S, c.word_end + PANEL_READ_S) for c in found), default=start) + OUT_S
    if presentation in ("full_then_dock", "panel_then_expand"):
        end = max(end, start + 2 * DOCK_S + 4.0)
    return start, min(shot_dur, max(end, first + PANEL_MIN_S))


def incomplete(job: LayoutJob, shot_dur: float) -> str:
    """Why the layout cannot be shown whole in this shot ('' when it can): a picture or element it cannot draw
    (job.missing), or an anchored element spoken outside the shot."""
    if job.missing:
        return job.missing[0]
    for c in job.cues:
        el = job.spec.elements[c.index]
        if el.anchor and c.found and not -1.0 <= c.word < shot_dur:
            return f"element {c.index} ({el.role}): its words are spoken outside the shot"
    return ""


def real_picture(shot: Shot) -> Optional[Candidate]:
    """The shot's selected picture when it is a real one (not generated, not motion), else None."""
    c = shot.selected_candidate()
    if c is None or c.source == SourceKind.motion or c.source in GENERATED_SOURCES or not c.local_path:
        return None
    return c


def keep_real_picture(shot: Shot, ctx: Any) -> bool:
    """Make sure the shot shows a real picture of its own: its selection, else its best real candidate (the
    planner's fitting alternate before its loose one). False, with a warning, when it has none."""
    if real_picture(shot) is not None:
        return True
    from ..renderer import picture_instead
    pick = picture_instead(shot, real=True)
    if pick is None:
        ctx.log.warn("shot has no real picture to show", shot=shot.id)
        return False
    shot.selected = pick.id
    shot.layout_notes.append(f"shows {pick.id}")
    return True


def _drop(shot: Shot, spec: Any, why: str, ctx: Any) -> None:
    """The layout is not shown: a render decision only (the spec stays, so a rerun with other timings or
    pictures can show it). The shot shows a real picture of its own; the drop is warned and flagged for QA."""
    shot.layout_notes.append(f"{spec.kind.value} not shown: {why}; the shot's picture stays")
    ctx.log.warn("planned graphic not shown", shot=shot.id, kind=spec.kind.value, why=why)
    if GRAPHIC_DROPPED not in shot.flags:
        shot.flags.append(GRAPHIC_DROPPED)
    keep_real_picture(shot, ctx)


def run_of(shots: list[Shot], idx: int) -> list[Shot]:
    """The shot and the ones right after it that carry the same run: one panel that goes on over their cuts."""
    lay = shots[idx].layout
    end = idx + 1
    while (lay is not None and lay.run and end < len(shots) and shots[end].layout is not None
           and shots[end].layout.run == lay.run):
        end += 1
    return shots[idx:end]


def _shift(job: LayoutJob, by: float) -> None:
    if "clip_start" in job.extra:
        job.extra["clip_start"] += by
    for c in job.cues:
        c.appear, c.word, c.word_end = c.appear - by, c.word - by, c.word_end - by


# ---------------------------------------------------------------- underlying picture

def underlying_frames(shot: Shot, profile: StyleProfile, settings: Any, times: list[float],
                      width: int = 960) -> list[np.ndarray]:
    """RGB frames of the shot's own picture at times (seconds into the shot), as it moves on screen."""
    from ...render.cache import is_still, kenburns_for, resolve_media
    cand = shot.selected_candidate()
    if cand is None or cand.source == SourceKind.motion:
        return []
    path = resolve_media(cand.local_path, settings)
    if path is None or not path.is_file():
        return []
    r = settings.render
    h = round(width * r.height / r.width)
    if is_still(shot):
        import cv2

        from ...render.segment import _prepare_still, still_frames, visible_height
        kb = kenburns_for(shot, profile)
        img = _prepare_still(path, cand.crop, kb, settings, Path(settings.path("data")) / "_stills_probe",
                             visible_height(profile, r.width, r.height))
        n = max(2, round(shot.duration * r.fps))
        frames = []
        for t in times:
            i = min(n - 1, int(t * r.fps))
            gen = still_frames(img, kb, n, r.width, r.height)
            for _ in range(i):
                next(gen)
            raw = np.frombuffer(next(gen), np.uint8).reshape(r.height, r.width, 3)
            frames.append(cv2.resize(raw, (width, h), interpolation=cv2.INTER_AREA))
        return frames
    import subprocess

    from ...render.segment import footage_plan
    plan = footage_plan(cand, path, shot.duration, r.fps)
    out = []
    vf = f"scale={width}:{h}:force_original_aspect_ratio=increase,crop={width}:{h}"
    for t in times:
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{plan.start + t / plan.slow:.3f}", "-i", str(path),
                            "-frames:v", "1", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, timeout=60)
        if len(p.stdout) == width * h * 3:
            out.append(np.frombuffer(p.stdout, np.uint8).reshape(h, width, 3))
    return out


# ---------------------------------------------------------------- stage

def _said_in(name: str, words: Any, shot: Shot) -> bool:
    """The name is spoken inside the shot (the window stage.incomplete accepts)."""
    span = anchor_span(name, words, near=shot.start, lo=shot.start - 1.0, hi=shot.end)
    return span is not None and -1.0 <= span[0] - shot.start < shot.duration


def _value_text(v: float, units: str) -> str:
    """'239,000 men', '$1,200', '82%', '3.5 km'."""
    from ..chartdraw import unit_affixes
    pre, suf = unit_affixes(units)
    num = f"{abs(v):,.2f}".rstrip("0").rstrip(".")
    return f"{'-' if v < 0 else ''}{pre}{num}{suf or (' ' + units.strip() if units.strip() and not pre else '')}"


def legacy_panel(shot: Shot, words: Any = ()) -> Optional[Any]:
    """A planned map or chart inset (old MotionSpec overlay) as a panel LayoutSpec: every marker or bar named
    inside the shot is an element anchored on its name, so it appears when named; one not named there appears
    with the panel (the old inset showed it whole), never dropping the whole graphic for an unspoken label.
    None (the old inset path, mg/inset.py) when the payload has what a panel does not draw: shaded regions,
    arrows or free labels on a map, more than one series on a chart."""
    from ...models import LayoutElement, LayoutSpec, MotionKind
    from ..inset import is_inset
    ov = shot.overlay
    if shot.layout is not None or ov is None or not is_inset(ov):
        return None
    try:
        pay = ov.typed_payload()
    except Exception:  # noqa: BLE001  an invalid payload stays on the old path
        return None
    els: list[Any] = []
    if ov.kind == MotionKind.map and (pay.shaded_regions or pay.arrows or pay.labels):
        return None
    if ov.kind != MotionKind.map and len(pay.series) > 1:
        return None
    if ov.kind == MotionKind.map:
        names: dict[str, Optional[list[float]]] = {}  # the coordinates the map was checked with, never a new lookup
        for m in pay.markers:
            if m.label:
                names.setdefault(m.label, [m.lat, m.lon])
        for r in pay.routes:
            for n, p in ((r.from_place, r.points[:1]), (r.to_place, r.points[-1:])):
                if n:
                    names.setdefault(n, list(p[0][:2]) if p else None)
        els = [LayoutElement(role="place", text=n, anchor=n if _said_in(n, words, shot) else "", at=at)
               for n, at in names.items()]
        for r in pay.routes:
            if r.from_place and r.to_place:
                via = f" by {r.via}" if r.via else ""
                els.append(LayoutElement(role="route", text=f"{r.from_place} to {r.to_place}{via}",
                                         anchor=r.to_place if _said_in(r.to_place, words, shot) else ""))
        kind = LayoutKind.route_map
    else:
        vals = pay.series[0].values if pay.series else []
        role = "point" if ov.kind == MotionKind.line_chart else "bar"
        els = [LayoutElement(role=role, text=f"{lab}: {_value_text(v, pay.units)}",
                             anchor=lab if _said_in(lab, words, shot) else "") for lab, v in zip(pay.labels, vals)]
        kind = LayoutKind.chart
    if not els:
        return None
    return LayoutSpec(kind=kind, elements=els, title=getattr(pay, "title", ""), presentation="panel")


def _pool(shotlist: ShotList) -> dict[str, Candidate]:
    return {c.id: c for s in shotlist.shots for c in s.candidates}


COMPLETE_MIN_S = 3.0  # ruling E: every layout is on screen whole for at least this long before its cut


LATE_GAP_S = 0.2  # elements brought forward together still enter one after the other


def complete_early(job: LayoutJob, tail: float = 0.0) -> None:
    """No element enters later than leaves the whole layout COMPLETE_MIN_S on screen (before its last `tail`
    seconds, a panel's fade): a chart's second bar arrived 2 s before the cut and the viewer saw the comparison
    for an instant (night 4). Elements keep their words when there is time; only late ones come forward, still
    in the order they are spoken, and their word times with them (what counts up or lights on the word)."""
    latest = max(0.0, job.duration - tail - COMPLETE_MIN_S - SETTLE_S)
    later = None  # (appear before, appear now) of the element spoken after this one
    for c in sorted((c for c in job.cues if c.appear < NEVER), key=lambda c: c.appear, reverse=True):
        was = c.appear
        if later is not None:
            latest = max(0.0, min(latest, later[1] - min(LATE_GAP_S, later[0] - was)))
        if was > latest:
            c.appear = latest
            if job.spec.kind != LayoutKind.document_focus:  # its highlight follows the words themselves
                c.word, c.word_end = c.word - (was - latest), c.word_end - (was - latest)
        later = (was, c.appear)


def _key(job: LayoutJob, plan: Optional[PanelPlan]) -> str:
    return stable_hash(LAYOUT_RENDER_VERSION, job.spec, [(c.appear, c.word, c.word_end, c.stage) for c in job.cues],
                       {k: (v.path, v.in_point) for k, v in job.pictures.items()}, job.duration, job.width,
                       job.height, job.fps, vars(job.frame), vars(job.house) if hasattr(job.house, "__dict__")
                       else repr(job.house), job.extra, vars(plan) if plan else None)


def render_shot_layouts(shotlist: ShotList, ctx: Any) -> dict[str, float]:
    """Render every shot's layout; returns render seconds per kind (summed), for the stage report. A legacy
    inset converted to a panel that is then not shown (a place that does not resolve, no word timings, under
    3 s on screen) goes back to its old inset: a planned map or chart never vanishes."""
    legacy: dict[str, Any] = {}
    nar = None
    for s in shotlist.shots:
        if s.layout is None and s.overlay is not None and nar is None:
            nar = ctx.maybe_load("narration", Narration)
        conv = legacy_panel(s, nar.words if nar is not None else ())
        if conv is not None:
            legacy[s.id] = s.overlay
            s.layout, s.overlay, s.overlay_path = conv, None, ""
            s.layout_notes = ["legacy map or chart inset converted to a word-timed, placed panel"]
    seconds = _render_layouts(shotlist, ctx)
    for s in shotlist.shots:
        if s.id in legacy and not s.overlay_path and s.selected != f"{s.id}_layout_1":
            s.layout, s.overlay = None, legacy[s.id]
            s.flags = [f for f in s.flags if f != GRAPHIC_DROPPED]
            s.layout_notes.append("panel not shown whole; the old inset is kept")
    return seconds


def _render_layouts(shotlist: ShotList, ctx: Any) -> dict[str, float]:
    shots = [s for s in shotlist.shots if s.layout is not None]
    if not shots:
        return {}
    nar = ctx.maybe_load("narration", Narration)
    if nar is None or not nar.words:  # no word timings: render nothing (specs are kept), shots show pictures
        ctx.log.warn("layouts skipped: no narration word timings")
        for s in shots:
            keep_real_picture(s, ctx)
        return {}
    words = nar.words
    frame = frame_profile(ctx.profile)
    house = house_style(getattr(ctx.brand, "house_style", None))
    r = ctx.settings.render
    pool = _pool(shotlist)
    shown = shown_of(ctx)
    out_dir = ctx.work / "mg"
    out_dir.mkdir(parents=True, exist_ok=True)
    seconds: dict[str, float] = {}
    previous = ""
    going_on: set[str] = set()  # shots whose panel was drawn with the first shot of its run
    for idx, shot in enumerate(shotlist.shots):
        if shot.layout is None or shot.id in going_on:
            continue
        spec = shot.layout
        run = run_of(shotlist.shots, idx)
        going_on.update(s.id for s in run)
        for s in run:
            _reset(s)
        lasts = run[-1].end - shot.start if len(run) > 1 else shot.duration
        extra: dict[str, Any] = {}
        if spec.kind == LayoutKind.timeline:
            extra["history"] = [written(x, shown) for x in _history(shotlist.shots, idx, spec)]
        if spec.kind == LayoutKind.route_map:
            film = film_of(written(" ".join(w.text for w in words), shown))  # settles a name with namesakes ("Santa Monica")
            extra["film"] = [sorted(film.regions), [list(p) for p in film.points]]
            # the art lane's registered painted bases for this project
            art = ctx.work / "art" / "maps"
            if art.is_dir():
                extra["art_bases"] = [str(art)]
                # which paintings exist (and when they changed) is part of the cache key
                extra["art_fp"] = sorted((f.name, int(f.stat().st_mtime)) for f in art.glob("*_base.*"))
        if spec.kind == LayoutKind.document_focus:
            extra["behind"] = _behind(shot, spec, ctx, out_dir)
        pres = presentation_of(shot)
        if len(run) > 1 and pres == "full":  # each shot of a run shows its own picture: always a panel
            pres = "panel"

        def build() -> LayoutJob:
            return make_job(written_layout(spec, shown), words, shot.start, lasts, pool, frame, house, r.width, r.height, r.fps,
                            dict(extra))
        job = build()
        why = incomplete(job, lasts)
        if why:  # a graphic missing a part, or at the wrong moment, is worse than the shot's own picture
            for s in run:
                _drop(s, spec, why, ctx)
            continue
        if len(run) > 1:
            seconds[spec.kind.value] = seconds.get(spec.kind.value, 0.0) + _render_run(
                run, job, pres, previous, out_dir, ctx)
            continue
        first = first_word(job)
        plan, overlay = None, False
        if pres != "full":
            if shot.selected_candidate() is None and not keep_real_picture(shot, ctx):
                _drop(shot, spec, "a panel needs the shot's own picture beneath it", ctx)
                continue
            plan, why = _plan_panel([shot], job, pres, previous, ctx)
            if plan is None and sum(e.role in ROWS for e in spec.elements) + len(extra.get("history") or []) == 1:
                _drop(shot, spec, f"one line alone would be an almost empty full frame, and as a panel: {why[:120]}", ctx)
                continue
            if plan is None and spec.kind in PANEL_ONLY:
                _drop(shot, spec, f"a card this small is never a frame of its own, and as a panel: {why[:120]}", ctx)
                continue
            if plan is None:  # whole beats not at all: full frame, under the full layout's timing rules
                spec.presentation = "full"
                shot.layout_notes.append(f"panel not placed ({why[:120]}); shown full frame instead")
                job, pres = build(), "full"
                shot.type = ShotType.motion_graphic
            else:
                previous = plan.position
                shot.layout_notes.append(f"panel {plan.presentation} at {why}")
        if pres == "full":
            if shot.duration - first < FULL_MIN_S:
                _drop(shot, spec, f"{shot.duration - first:.1f} s from its first words to the cut, under "
                                  f"{FULL_MIN_S:g} s", ctx)
                continue
            if first > FULL_LATE_S:  # never seconds of bare ground: the picture shows until the words
                if not keep_real_picture(shot, ctx):
                    _drop(shot, spec, f"its first words come {first:.1f} s after the cut and the shot has no "
                                      "real picture to show until then", ctx)
                    continue
                start = enters(job)
                _shift(job, start)
                job.duration = shot.duration - start
                job.extra["_start"] = start
                overlay = True
                shot.layout_notes.append(f"full layout enters on its first words, {start:.1f} s after the cut, "
                                         "over the shot's picture")
            else:  # words within FULL_LATE_S of the cut: the first element is on screen from the cut, never bare ground
                lead = min((c.appear for c in job.cues if c.found), default=0.0)
                for c in job.cues:
                    if c.found and c.appear <= lead + 1e-6:
                        c.appear = 0.0
            top = DOC_MAX_S if spec.kind == LayoutKind.document_focus else FULL_MAX_S
            if shot.duration > top:
                shot.layout_notes.append(f"full layout held {shot.duration:.1f} s, over {top:g} s")
        complete_early(job, OUT_S if plan else 0.0)
        key = _key(job, plan)
        out = out_dir / f"layout_{key}.{'mov' if plan or overlay else 'mp4'}"
        if not out.exists():
            secs = render_panel(job, plan, out) if plan else render_full(job, out, overlay)
            seconds[spec.kind.value] = seconds.get(spec.kind.value, 0.0) + secs
            if out.exists():
                ctx.log.info("layout rendered", shot=shot.id, kind=spec.kind.value, presentation=pres,
                             seconds=round(secs, 2), clip_s=round(job.duration, 2))
        else:  # cached clip: build the composition once so its notes (base used, fallbacks) are still recorded
            comp = comp_class(spec.kind)(job, job.width, job.height, plan is not None)
            comp.close()
        shot.layout_notes += list(dict.fromkeys(job.notes))
        if job.missing or not out.exists():  # the composition found a part it cannot draw: nothing was written
            _drop(shot, spec, job.missing[0] if job.missing else "no clip was written", ctx)
            continue
        if plan or overlay:
            shot.overlay_path = str(out)
            shot.layout_at = round(plan_start(shot, job), 3)
        else:
            shot.layout_at = 0.0
            cand = Candidate(id=f"{shot.id}_layout_1", source=SourceKind.motion, media="video", local_path=str(out),
                             licence="generated", width=r.width, height=r.height, in_point=0.0,
                             out_point=shot.duration, title=f"layout {spec.kind.value}")
            cand.judge_reason = f"replaces {shot.selected}" if shot.selected else ""
            shot.candidates = [c for c in shot.candidates if c.id != cand.id] + [cand]
            shot.selected = cand.id
    return seconds


def _render_run(run: list[Shot], job: LayoutJob, pres: str, previous: str, out_dir: Path, ctx: Any) -> float:
    """One panel over the cuts of a run: placed clear of every picture beneath it, drawn once, and each shot gets
    its own part, so nothing leaves, enters or moves at a cut. Not placeable: the whole run shows its pictures."""
    spec, start0, fps = run[0].layout, run[0].start, job.fps
    bare = [s.id for s in run if s.selected_candidate() is None and not keep_real_picture(s, ctx)]
    plan, why = (None, f"no picture beneath it in {', '.join(bare)}") if bare else \
        _plan_panel(run, job, pres, previous, ctx)
    if plan is None:
        for s in run:
            _drop(s, spec, why, ctx)
        return 0.0
    opens = round(plan_start(run[0], job) * fps)  # frames after the first shot's start
    total = max(1, round(job.duration * fps))
    # the film's own frame grid (render.cache.frame_span): a cut counted from the run's start could be a frame off
    cuts = [round(t * fps) - round(start0 * fps) - opens for t in [s.start for s in run] + [run[-1].end]]
    key = _key(job, plan)
    parts = []
    for i, s in enumerate(run):
        a, b = max(0, cuts[i]), min(total, cuts[i + 1])
        if b > a:  # the panel is on screen in this shot
            b = min(total, b + SPARE)
            parts.append((s, out_dir / f"layout_{key}_{a}_{b}.mov", a, b, max(0, -cuts[i]) / fps))
    secs = 0.0
    if not all(p[1].exists() for p in parts):
        secs = render_panel(job, plan, parts[0][1], [(f, a, b) for _, f, a, b, _ in parts])
        ctx.log.info("layout rendered over cuts", shots=[s.id for s in run], kind=spec.kind.value,
                     presentation=pres, seconds=round(secs, 2), clip_s=round(job.duration, 2))
    if job.missing or not all(p[1].exists() for p in parts):
        for s in run:
            _drop(s, spec, job.missing[0] if job.missing else "no clip was written", ctx)
        return secs
    for s, path, _, _, at in parts:
        s.overlay_path, s.layout_at = str(path), round(at, 3)
        s.layout_notes.append(f"panel {plan.presentation} over {len(run)} shots at {why}")
    run[0].layout_notes += list(dict.fromkeys(job.notes))
    return secs


def _reset(shot: Shot) -> None:
    """Undo an earlier render of this shot's layout, so a rerun starts from the shot's own picture."""
    shot.layout_notes = []
    shot.flags = [f for f in shot.flags if f != GRAPHIC_DROPPED]
    shot.overlay_path, shot.layout_at = "", 0.0
    lay = next((c for c in shot.candidates if c.id == f"{shot.id}_layout_1"), None)
    if lay is not None:
        prev = lay.judge_reason[len("replaces "):] if lay.judge_reason.startswith("replaces ") else None
        shot.candidates = [c for c in shot.candidates if c.id != lay.id]
        if shot.selected == lay.id:
            shot.selected = prev if any(c.id == prev for c in shot.candidates) else None


def _behind(shot: Shot, spec: Any, ctx: Any, out_dir: Path) -> Optional[str]:
    """A frame of the shot's own picture for the ground under a document page (blurred there), as a file named by
    its content; None when the shot has none."""
    frames = underlying_frames(shot, ctx.profile, ctx.settings, [shot.duration / 2], 480)
    if not frames:
        return None
    from PIL import Image
    path = out_dir / f"behind_{hashlib.sha1(frames[0].tobytes()).hexdigest()[:16]}.png"
    if not path.exists():
        Image.fromarray(frames[0]).save(path)
    return str(path)


def plan_start(shot: Shot, job: LayoutJob) -> float:
    return float(job.extra.get("_start", 0.0))


def _framed_rect(shot: Shot, ctx: Any, W: int, H: int) -> Optional[tuple[float, float, float, float]]:
    """0..1 box of a narrow still framed on the house ground (segment.framed_image geometry), else None."""
    from ...render.segment import framed_scale, small_still, visible_height
    from ...render.stillmotion import is_narrow
    c = shot.selected_candidate()
    if c is None or c.media != "image" or not c.width or not c.height:
        return None
    vis = visible_height(ctx.profile, W, H)
    if not (small_still(c.width, c.height, W, H) or is_narrow(c.width, c.height, W, vis)):
        return None
    s = framed_scale(c.width, c.height, W, vis)
    fw, fh = c.width * s / W, c.height * s / H
    m = 0.03  # the frame, its shadow and the slow push
    return 0.5 - fw / 2 - m, 0.5 - fh / 2 - m, 0.5 + fw / 2 + m, 0.5 + fh / 2 + m


def _fits(job: LayoutJob, size: tuple[float, float]) -> bool:
    """The content laid out at this panel size keeps every text whole at the floors (kinds that report it)."""
    missing = list(job.missing)
    comp = comp_class(job.spec.kind)(job, int(size[0]) // 2 * 2, int(size[1]) // 2 * 2, True)
    try:
        check = getattr(comp, "fits", None)
        return bool(check()) if callable(check) else bool(getattr(comp, "ok", True))
    finally:
        comp.close()
        job.missing[:] = missing  # a trial size never decides whether the layout is whole


def _frames_beneath(shots: list[Shot], times: list[float], ctx: Any) -> list[np.ndarray]:
    """The pictures beneath a panel at times (seconds after the first shot's start); over several shots times is
    (from, to) and each shot in it is read twice."""
    if len(shots) == 1:
        return underlying_frames(shots[0], ctx.profile, ctx.settings, times)
    lo, hi, t0 = times[0], times[-1], shots[0].start
    out: list[np.ndarray] = []
    for s in shots:
        a, b = max(lo, s.start - t0), min(hi, s.end - t0)
        if b > a:
            out += underlying_frames(s, ctx.profile, ctx.settings,
                                     [a + (b - a) * f - (s.start - t0) for f in (0.2, 0.8)])
    return out


def _plan_panel(shots: list[Shot], job: LayoutJob, pres: str, previous: str,
                ctx: Any) -> tuple[Optional[PanelPlan], str]:
    """Place the panel from the picture beneath (of every shot of a run); trims the job to the panel's visible window. None with the
    reason when it has under PANEL_MIN_S before the cut or no clear position."""
    win = _panel_window(job, pres, shots[0].duration if len(shots) == 1 else shots[-1].end - shots[0].start)
    if win is None:
        return None, f"under {PANEL_MIN_S:g} s from its first words to the cut"
    start, end = win
    _shift(job, start)
    job.duration = max(0.5, end - start)
    job.extra["_start"] = start
    if pres == "panel_then_expand" and any(c.stage == 2 for c in job.cues) and \
            job.duration < 1.5 + DOCK_S + SETTLE_S + COMPLETE_MIN_S:  # it would grow and be gone before it is read
        pres = "panel"
        job.spec = job.spec.model_copy(update={"presentation": pres})
        job.notes.append(f"{job.duration:.1f} s is too short to grow and be read: every element in the panel")
    W, H = job.width, job.height
    # a document's panel size comes from its page (OCR line heights), so the sizing sees the pictures too
    share = panel_share(job.spec, dict(job.extra, pictures={i: r.path for i, r in job.pictures.items()}))
    size = (share[0] * W, share[1] * H)
    complete_early(job, OUT_S)
    if pres != "panel_then_expand" and not _fits(job, size):  # (an expanding panel hides what it has no room for yet)
        return None, "its content does not fit a panel at a readable size"
    change = change_time(job, pres)
    page = size if job.spec.kind == LayoutKind.document_focus else None  # a page has no use for room beside it
    if pres == "full_then_dock":  # the panel rests only after the dock; read the picture over that time
        lo = min(job.duration, change + DOCK_S)
    else:
        lo = 0.0
    hi = job.duration if pres != "panel_then_expand" else min(job.duration, change if change < NEVER else job.duration)
    times = [start + lo + (hi - lo) * (k + 0.5) / SAMPLES for k in range(SAMPLES)] if len(shots) == 1 else \
        [start + lo, start + hi]
    frames = _frames_beneath(shots, times, ctx)
    visible = job.frame.visible(W, H)
    if not frames:
        from .placement import rect_for
        pos = "upper_right" if previous != "upper_right" else "upper_left"
        return PanelPlan(pres, rect_for(pos, size, visible, W), large_rect(job, pres == "panel_then_expand", page),
                         change, pos), f"{pos}: no picture to read beneath, default corner"
    from .placement import THING_LOOSE, THING_OVERLAP, analyse, choose
    samples = [analyse(f) for f in frames]
    for s in shots:
        framed = _framed_rect(s, ctx, W, H)
        if framed is not None:  # a framed narrow still: the whole framed picture is the subject
            for a in samples:
                a.protect.append(framed)
    forms = [[(1.0, size)]]
    wrapped = getattr(comp_class(job.spec.kind), "wrapped_share", None)
    if wrapped is not None:  # the wide form first; the narrower one where the picture has no room for it
        w, h = wrapped(job.spec, dict(job.extra))
        if w < share[0] and _fits(job, (w * W, h * H)):
            forms.append([(1.0, (w * W, h * H))])
    tries = [(m, f, False) for m in (THING_OVERLAP, THING_LOOSE) for f in forms]
    if pres == "panel":  # otherwise lost or a full frame: a sign or a ship's name beneath it is no reason
        tries += [(THING_LOOSE, f, True) for f in forms]
    for most, sizes, last in tries:
        # clear of people and things, else over part of one, never of a face
        for i, k in enumerate((1.0, *PANEL_SHRINK)):  # a smaller panel (content relaid out at the type floors) before giving up
            if i == len(sizes):
                small = (sizes[0][1][0] * k, sizes[0][1][1] * k)
                if not _fits(job, small):
                    break  # smaller would cut or shrink text under the floors
                sizes.append((k, small))
            pl = choose(samples, sizes[i][1], visible, W, H, previous, most=most,
                        likes=LIKES.get(job.spec.kind, ()), last=last)
            if pl.position is not None:
                break
        if pl.position is not None:
            if k < 1:
                pl.reason += f"; panel at {k:.0%} of its preferred size to clear the subject"
            if most == THING_LOOSE:
                pl.reason += "; no place is wholly clear: it covers part of a person or thing" + ", or writing, or a framed picture's corner" * last
            break
    if pl.position is None:
        return None, pl.reason
    return PanelPlan(pres, pl.rect, large_rect(job, pres == "panel_then_expand", page), change, pl.position), pl.reason
