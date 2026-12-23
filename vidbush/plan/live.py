"""The clause-first planner's sourcing and pick stages in a live run (style profile `planner: clause`).

shotlist (planner.plan_shotlist): clauses, then the director per scene; writes work/clauses.json,
    work/direct.json (the scene plans) and a shot list with per-class queries and real things.
sourcing (source_clause): one pool per scene through registry.source_pool, each shot searching with the
    director's real_thing and per-class queries; a full layout that shows real pictures (a portrait, two
    sides, list items, a document) searches for stills. Candidates land on their shots.
pick (pick_clause, the judge stage's place): the picker lane's stage (judge/pick_stage.py: describe each
    asset once, pick per scene by comparison, its ladder, AI stills under the fixed checks); then every
    layout that cannot be shown whole is dropped to a picture, an asset serves at most two shots in a row and
    never again within a minute, an empty shot holds a neighbour, and Adam's AI rulings are measured.
    No narration is ever typed over a picture (Adam).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from ..models import GENERATED_SOURCES, PANEL_LAYOUT_KINDS, LayoutKind, Narration, ShotList, ShotType, SourceKind
from . import edit as E
from . import vocab as V

# full layouts that draw real pictures: their shots source stills even though nothing plays beneath them
PICTURE_LAYOUTS = {LayoutKind.name_card, LayoutKind.split_comparison, LayoutKind.list_slideshow,
                   LayoutKind.document_focus}
DIRECT_FILE, CLAUSES_FILE, PLAN_FILE = "direct.json", "clauses.json", "plan_v2.json"
SCENE_WORKERS = 3


def is_clause(profile: Any) -> bool:
    return str(getattr(profile, "planner", "") or "") == "clause"


def is_clause_classic(profile: Any) -> bool:
    """The clause plan filled by the classic judge (judge/clause_classic.py)."""
    return str(getattr(profile, "planner", "") or "") == "clause_classic"


def plans_clauses(profile: Any) -> bool:
    return is_clause(profile) or is_clause_classic(profile)


# ---------------------------------------------------------------- sourcing

def source_clause(shotlist: ShotList, ctx: Any) -> ShotList:
    """Every scene sourced into one pool (each asset fetched once, at most max_candidates distinct assets a
    shot); each shot keeps the candidates the pool fetched for it."""
    from ..source.registry import shot_media, source_pool
    scenes: dict[str, list[Any]] = {}
    for s in shotlist.shots:
        probe = s
        if shot_media(s) is None and s.layout is not None and s.layout.kind in PICTURE_LAYOUTS:
            probe = s.model_copy(update={"type": ShotType.image})  # a layout's pictures are stills
        scenes.setdefault(s.scene_id, []).append((s, probe))
    from concurrent.futures import ThreadPoolExecutor

    def one(item: tuple[str, list[Any]]) -> None:
        sid, pairs = item
        got = source_pool([p for _, p in pairs], ctx)  # one call per scene: its dedupe is the scene's own
        for s, p in pairs:
            have = {c.id for c in s.candidates}
            s.candidates += [c for c in got.get(p.id, []) if c.id not in have]
        ctx.log.info("scene pool", scene=sid, shots=len(pairs),
                     candidates=sum(len(got.get(p.id, [])) for _, p in pairs))

    # scenes in parallel: one short scene must not hold the downloads of the rest (adapters throttle per host)
    with ThreadPoolExecutor(max_workers=SCENE_WORKERS) as pool:
        list(pool.map(one, scenes.items()))
    return shotlist


# ---------------------------------------------------------------- pick

def pick_clause(sourced: ShotList, ctx: Any) -> ShotList:
    """The picker lane's stage (judge/pick_stage.pick_shotlist: describe once, pick per scene by comparison,
    the ladder, AI stills under the checks), then Adam's AI rulings measured on the result and flagged."""
    from ..judge.pick_stage import pick_shotlist
    work = Path(ctx.work)
    for name in (CLAUSES_FILE, PLAN_FILE):
        if not (work / name).exists():
            raise RuntimeError(f"{work / name} is missing: rerun the shotlist stage (resume --force shotlist)")
    sl = pick_shotlist(sourced, ctx)
    for n in drop_incomplete_layouts(sl):
        ctx.log.info("layout dropped", note=n)
    for n in enforce_repeats(sl):
        ctx.log.info("repeat", note=n)
    title = ""
    try:
        from ..models import Script
        title = ctx.load("script", Script).title
    except Exception:  # noqa: BLE001 - a card without the film's title still carries the clause's setting
        pass
    for n in fill_empty_shots(sl, film=getattr(ctx, "film_pool", None) or [], title=title):
        ctx.log.info("empty shot filled", note=n)
    renumber(sl)
    rulings = check_ai_rulings(sl)
    plan = json.loads((work / PLAN_FILE).read_text(encoding="utf-8"))
    plan["ai_rulings"] = rulings
    (work / PLAN_FILE).write_text(json.dumps(plan, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    if any(rulings.values()):
        ctx.log.warn("AI rulings broken on the picked shot list", **{k: v for k, v in rulings.items() if v})
    return sl


def _real(c: Any) -> bool:
    return (c is not None and c.source not in GENERATED_SOURCES and c.source != SourceKind.motion
            and not c.reject_reason and bool(c.local_path))


def key_of(c: Any) -> str:
    # a still is its source picture: the same file fetched for two shots lands in two folders (one Seppala
    # photo showed three times in 40 s); a video's windows of one source can be different pictures
    if c.media == "image" and c.url:
        return c.url.lower()
    return (c.local_path or c.url or c.id).lower()


def _file_s(c: Any) -> float:
    from ..util import media_duration
    try:
        return media_duration(c.local_path)
    except Exception:  # noqa: BLE001 - an unreadable length gives no room to grow
        return c.out_point or 0.0


def can_cover(c: Any, start: float, end: float, earlier: float = 0.0) -> bool:
    """The picture may stay on screen over [start, end): inside its hold limit (4 s for an AI still), and a
    video has the frames for it (earlier: seconds it must start before its current in point)."""
    if end - start > E.hold_limit(c) + 1e-6:
        return False
    if c.media != "video":
        return True
    first = (c.in_point or 0.0) - earlier
    return first >= -0.05 and first + (end - start) <= _file_s(c) + 0.05


# full layouts made of real pictures: every one of them must be there, or the layout is not drawn
PICTURE_ROLES = {LayoutKind.document_focus: ("document",), LayoutKind.name_card: ("portrait",),
                 LayoutKind.list_slideshow: ("item",), LayoutKind.split_comparison: ("left", "right")}


def incomplete(lay: Any) -> Optional[str]:
    """Why a layout cannot be shown whole, or None (Adam: a graphic is shown whole or not at all)."""
    roles = PICTURE_ROLES.get(lay.kind)
    if roles:
        need = [e for e in lay.elements if e.role in roles]
        if not need or any(not e.picture for e in need):
            return f"{lay.kind.value} is missing real pictures"
        if lay.kind == LayoutKind.split_comparison and {e.role for e in need} != {"left", "right"}:
            return "split_comparison needs both sides"
    if lay.kind == LayoutKind.route_map:
        from ..judge.ladder import place_resolves
        names = []
        for e in lay.elements:
            if e.role == "route":
                a, _, b = e.text.partition(" to ")
                names += [a, b.split(" by ")[0]]
            elif e.role == "place":
                names.append(e.text)
        names = [n.strip() for n in names if n.strip()]
        lost = [n for n in names if not place_resolves(n)]
        if not names or lost:
            return f"route_map places not found: {', '.join(lost) or 'none given'}"
    return None


def drop_incomplete_layouts(sl: ShotList) -> list[str]:
    """A layout missing a picture or a place is not drawn (empty boxes, one-sided comparisons and empty maps
    were the worst opening faults); the shot keeps its own picture, else the picker's alternate."""
    from .emit import drop_layout
    notes = []
    for s in sl.shots:
        why = incomplete(s.layout) if s.layout is not None else None
        if why:
            drop_layout(s, why)
            notes.append(f"{s.id}: {why}; the shot keeps a picture")
    return notes


drop_pictureless_layouts = drop_incomplete_layouts  # earlier name


def _shown_near(shots: list, s: Any, c: Any) -> bool:
    """Another shot shows this asset within a minute of s."""
    k = key_of(c)
    for t in shots:
        if t is s or not (t.start < s.end + V.REPEAT_GAP_S and t.end > s.start - V.REPEAT_GAP_S):
            continue
        if k in shown_keys(t):
            return True
    return False


def shown_keys(t: Any) -> set:
    """Every asset a shot puts on screen: its selected picture and the pictures inside its layout's panels (a
    satellite crop shown in a split comparison came back 28 s later as a fill, night 4 pass 8)."""
    out = set()
    o = t.selected_candidate()
    if o is not None:
        out.add(key_of(o))
    by_id = {x.id: x for x in t.candidates}
    for el in (t.layout.elements if t.layout is not None else []):
        if el.picture:
            ref = by_id.get(el.picture)
            out.add(key_of(ref) if ref is not None else el.picture.lower())
    return out


def _merge(prev: Any, s: Any) -> None:
    """prev stays on screen over s: one shot, one move."""
    pc = prev.selected_candidate()
    if pc is not None and pc.media == "video":
        pc.out_point = round(pc.out_point + (s.end - prev.end), 3)
    prev.end = s.end
    prev.duration = round(prev.end - prev.start, 3)
    for spec in (prev.motion, prev.overlay):
        if spec is not None:
            spec.duration = prev.duration
    prev.flags.append(f"held_over:{s.id}")


def enforce_repeats(sl: ShotList) -> list[str]:
    """Adam: one asset serves at most two consecutive shots (a whole view, then one closer view) and is never
    shown again within a minute. A shot that breaks it takes its real alternate when that is free; else, when
    it continues the same asset, the previous shot holds over it inside its limit (one shot, one move); else
    its picture is removed and the fill holds a neighbour."""
    from .emit import alternate_of, drop_layout, picture_type
    notes: list[str] = []
    out: list[Any] = []
    for s in sl.shots:
        if s.layout is not None:  # a picture inside the layout shown within a minute: the layout is not drawn
            own = shown_keys(s) - ({key_of(s.selected_candidate())} if s.selected_candidate() is not None else set())
            if any(own & shown_keys(t) and s.start - t.end < V.REPEAT_GAP_S for t in out):
                drop_layout(s, "a picture in it was shown within a minute")
                notes.append(f"{s.id}: layout dropped, a picture in it shown within a minute")
        c = s.selected_candidate()
        if c is None or not _real(c):
            out.append(s)
            continue
        k = key_of(c)
        run = 1
        for t in reversed(out):
            if t.selected_candidate() is None or key_of(t.selected_candidate()) != k:
                break
            run += 1
        before = out[:len(out) - (run - 1)]
        soon = any(k in shown_keys(t) and s.start - t.end < V.REPEAT_GAP_S for t in before)
        if run <= V.REPEAT_RUN_MAX and not soon:
            out.append(s)
            continue
        why = "a third shot in a row" if run > V.REPEAT_RUN_MAX else "again within a minute"
        alt = alternate_of(s)
        if alt is not None and key_of(alt) != k and not _shown_near(sl.shots, s, alt):
            s.selected = alt.id
            if s.layout is None:
                s.type = picture_type(alt)
            s.flags.append("repeat:alternate")
            notes.append(f"{s.id}: {c.id} {why}; shows {alt.id}")
            out.append(s)
            continue
        prev = out[-1] if out else None
        pc = prev.selected_candidate() if prev is not None else None
        if (run > 1 and pc is not None and prev.layout is None and s.layout is None and s.overlay is None
                and can_cover(pc, prev.start, s.end)):
            _merge(prev, s)
            notes.append(f"{s.id}: {why}; {prev.id} holds over it as one shot")
            continue
        # a number or panel over the picture loses it too (the fill then treats the layout as pictureless): a
        # number over footage kept a picture shown 8 s before (dunkirk_v3, 4 Dec)
        s.selected = None
        s.flags.append("repeat:removed")
        notes.append(f"{s.id}: {c.id} {why}; picture removed for the fill")
        out.append(s)
    sl.shots = out
    return notes


OVER_PICTURE_KINDS = (LayoutKind.number_over_footage, LayoutKind.date_title)


def needs_picture(s: Any) -> bool:
    """The shot shows nothing unless it gets a picture: no selected candidate, and no full-frame layout."""
    return s.selected_candidate() is None and (s.layout is None or s.type != ShotType.motion_graphic)


def layout_without_picture(s: Any, notes: list[str]) -> None:
    """A panel with no picture beneath shows full screen (the graphic is all there is to see); a number or
    date over footage with no footage is dropped, and the shot is then filled like any empty shot."""
    from .emit import drop_layout
    if s.layout.kind in PANEL_LAYOUT_KINDS:
        s.layout.presentation = "full"
        s.type = ShotType.motion_graphic
        s.flags.append("panel_shown_full:no_picture")
        notes.append(f"{s.id}: {s.layout.kind.value} panel has no picture beneath; shown full screen")
    else:
        drop_layout(s, "no real picture to show it over")
        notes.append(f"{s.id}: {s.layout.kind.value if s.layout else 'layout'} dropped, no picture beneath")


_YEAR = re.compile(r"\b(1[5-9]\d\d|20\d\d)s?\b")
_NOW = ("present", "today", "contemporary", "modern", "recent")


def _years(text: str) -> list[int]:
    return [int(m) for m in _YEAR.findall(text or "")]


def period_agrees(want: str, got: str) -> bool:
    """The record's period agrees with the clause's: a year or decade within 10 years, or both present day.
    A record that states no period never agrees with a historical clause."""
    want_now = any(w in (want or "").lower() for w in _NOW)
    got_now = any(w in (got or "").lower() for w in _NOW)
    if want_now:
        return got_now or bool([y for y in _years(got) if y >= 2000])
    wy, gy = _years(want), _years(got)
    return bool(wy and gy and min(abs(a - b) for a in wy for b in gy) <= 10)


def place_levels(place: str) -> list[list[str]]:
    """The place's proper names by level, most specific first ('Anchorage, Alaska' -> [[Anchorage], [Alaska]])."""
    out = []
    for part in (place or "").split(","):
        names = re.findall(r"[A-Z][a-zA-Z'\-]{2,}", part)
        if names:
            out.append(names)
    return out


def place_names(place: str) -> list[str]:
    """Proper names of the clause's most specific place, all of which a picture's record must name
    ('Anchorage, Alaska' -> Anchorage; 'Fort Worth, Texas' -> Fort, Worth; 'remote village, western Alaska' ->
    Alaska). The state alone let a North Slope satellite crop stand for Anchorage (night 4 pass 8)."""
    levels = place_levels(place)
    return levels[0] if levels else []


def setting_match(s: Any, film: list, shots: list) -> Optional[Any]:
    """Last resort before a shot stays empty (Adam's step 4, a loosely related real picture shown plain): a
    clean real photograph or film from the whole film's described pool whose recorded place names the
    clause's place and whose recorded period agrees with the clause's (the describe record against the
    director's setting, ruling C), never a page or a drawing, never shown within a minute. Video first."""
    from ..judge.describe import BLOCKING
    from ..plan.edit import STAND_IN_REFUSED_LOOKS, in_point
    tag = next((f for f in s.flags if f.startswith("setting:")), "")
    if not tag:
        return None
    place, period, _ = (tag[len("setting:"):].split("|") + ["", ""])[:3]
    levels = place_levels(place)
    if not levels or not period:
        return None
    # the period's own pictures of the place first, then the place unchanged by time; only then a landscape of
    # the wider region (nothing made by people can contradict the town it stands for)
    tries = [(levels[0], False), (levels[0], True)] + [(names, True) for names in levels[1:]]
    for names, timeless_only in tries:
        best = _setting_pick(s, film, shots, names, period, timeless_only, BLOCKING, STAND_IN_REFUSED_LOOKS)
        if best is not None:
            break
    if best is None:
        return None
    cc = best.model_copy(deep=True)
    cc.in_point, cc.out_point = in_point(best, "a", s.duration)
    cc.flags = list(cc.flags) + ["alt:setting"]
    return cc


_NATURE = re.compile(r"\b(mountain|mountains|peak|peaks|ridge|glacier|ice ?field|valley|river|lake|coast|coastline|"
                     r"shore|bay|inlet|fjord|sea|ocean|tundra|forest|spruce|sky|clouds|aurora|snowfield|range)\b")
_MADE = re.compile(r"\b(car|cars|truck|road|street|highway|building|buildings|house|houses|town|city|village|"
                   r"skyline|bridge|plane|aircraft|boat|ship|vessel|people|person|man|woman|sign|text|tower|"
                   r"pipeline|dock|harbor|harbour|port|satellite|map)\b")


def timeless(vis: dict) -> bool:
    """Ruling C: a picture whose subject time does not change (landscape, mountain, coastline): nothing made by
    people and nobody in it, by the describe record."""
    shows = str(vis.get("shows") or "").lower()
    people = (vis.get("people") or {}).get("count") or 0
    return not people and bool(_NATURE.search(shows)) and not _MADE.search(shows)


def _setting_pick(s: Any, film: list, shots: list, names: list, period: str, timeless_only: bool,
                  blocking: tuple, refused_looks: tuple) -> Any:
    best = None
    for c, rec in film:
        vis = rec.get("visual") or {}
        if (not _real(c) or vis.get("look") in refused_looks + ("unknown",)
                or set(vis.get("quality", [])) & (set(blocking) | {"low_resolution", "presenter_to_camera",
                                                                     "screen_recording"})):
            continue
        where = " ".join([vis.get("place", ""), vis.get("shows", ""), c.title or ""])
        if not all(re.search(r"\b" + re.escape(n.lower()) + r"\b", where.lower()) for n in names):
            continue
        if not (timeless(vis) if timeless_only else period_agrees(period, vis.get("period", ""))):
            continue
        if c.media == "video" and (c.out_point - c.in_point) * V.VIDEO_SLOW_MAX < s.duration - 0.05:
            continue
        if c.media != "video" and s.duration > E.hold_limit(c) + 1e-6:
            continue
        if _shown_near(shots, s, c):
            continue
        if best is None or (c.media == "video" and best.media != "video"):
            best = c
            if c.media == "video":
                break
    return best


def fill_empty_shots(sl: ShotList, *_: Any, film: Optional[list] = None, title: str = "", **__: Any) -> list[str]:
    """No shot leaves the pick with nothing on screen, and nothing is ever typed over a picture to fill one
    (Adam). In order: the shot's own real alternate (the picker's fitting, removed pick, then loose picture);
    the previous shot's real picture holds over it (one shot, one move) inside its hold limit; the next shot's
    real picture starts early over it; a real picture of its place and period; the previous still closer; the
    best described loose asset of the whole film's pool; last, a designed card in the house style (its setting
    or the film's title, never the narration). Black is never an outcome. A shot with a layout is left to the
    renderer.
    Word overlap with the narration no longer ranks anything: fit is the picker's judgement of the situation."""
    from .emit import alternate_of, picture_type
    notes: list[str] = []
    out: list[Any] = []
    shots = sl.shots
    for i, s in enumerate(shots):
        if not needs_picture(s):
            out.append(s)
            continue
        alt = alternate_of(s)
        if alt is not None and not _shown_near(shots, s, alt):
            s.selected = alt.id
            if s.layout is None:
                s.type = picture_type(alt)
            s.flags.append("filled:alternate")
            notes.append(f"{s.id}: its alternate {alt.id}")
            out.append(s)
            continue
        if s.layout is not None:
            layout_without_picture(s, notes)
            if not needs_picture(s):
                out.append(s)
                continue
        prev = out[-1] if out else None
        pc = prev.selected_candidate() if prev is not None else None
        if (prev is not None and prev.scene_id == s.scene_id and _real(pc) and prev.layout is None
                and can_cover(pc, prev.start, s.end)):
            _merge(prev, s)
            notes.append(f"{s.id}: {prev.id}'s picture holds over it")
            continue
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        nc = nxt.selected_candidate() if nxt is not None else None
        early = nxt.start - s.start if nxt is not None else 0.0
        back = min(early, nc.in_point or 0.0) if nc is not None and nc.media == "video" else early
        if (nxt is not None and nxt.scene_id == s.scene_id and _real(nc) and nxt.layout is None
                and can_cover(nc, s.start, nxt.end, earlier=back)):
            if nc.media == "video":  # play earlier frames where there are some, else the same window longer
                nc.in_point = round(nc.in_point - back, 3)
            nxt.start = s.start
            nxt.duration = round(nxt.end - nxt.start, 3)
            if nc.media == "video":
                nc.out_point = round(nc.in_point + nxt.duration, 3)
            for spec in (nxt.motion, nxt.overlay):
                if spec is not None:
                    spec.duration = nxt.duration
            nxt.flags.append(f"started_early_over:{s.id}")
            notes.append(f"{s.id}: {nxt.id}'s picture starts early over it")
            continue
        if split_between(s, prev, pc, nxt, nc):
            notes.append(f"{s.id}: {prev.id} holds into it and {nxt.id} starts early, meeting inside it")
            continue
        # one picture of the place and period, else the shot cut in parts each with its own (a small still
        # holds 4 s, so a 7 s line takes two)
        parts = cover(s, lambda part, have: setting_match(part, film or [], shots + out + have), "filled:setting")
        if parts:
            out.extend(parts)
            notes.append(f"{s.id}: real pictures of the same place and period, {', '.join(x.selected for x in parts)}")
            continue
        if closer_view(s, prev, pc):
            notes.append(f"{s.id}: {prev.id}'s still again, a closer view")
            out.append(s)
            continue
        loose = cover(s, lambda part, have: best_loose(part, film or [], shots + out + have))
        if loose:
            out.extend(loose)
            notes.append(f"{s.id}: the film's best described loose picture, {', '.join(x.selected for x in loose)}")
            continue
        designed_card(s, title)
        notes.append(f"{s.id}: nothing real fits; a designed card")
        out.append(s)
    sl.shots = out
    return notes


def cover(s: Any, choose: Any, flag: str = "filled:loose") -> list:
    """The shot covered by real pictures, each inside its own hold limit: one picture, or the shot cut in equal
    parts (at most three) each with its own picture, never the same one twice. choose(part, taken_parts)
    returns a candidate or None. [] when it cannot be covered."""
    from .emit import picture_type
    for n in (1, 2, 3):
        parts = [s] if n == 1 else []
        if n > 1:
            for k in range(n):
                part = s.model_copy(deep=True)
                part.start = round(s.start + s.duration * k / n, 3)
                part.end = round(s.start + s.duration * (k + 1) / n, 3) if k < n - 1 else s.end
                part.duration = round(part.end - part.start, 3)
                part.id = s.id if k == 0 else f"{s.id}{'abc'[k]}"
                for spec in (part.motion, part.overlay):
                    if spec is not None:
                        spec.duration = part.duration
                parts.append(part)
        got: list = []
        for part in parts:
            alt = choose(part, got)
            if alt is None or any(key_of(alt) == key_of(g.selected_candidate()) for g in got):
                break
            part.candidates.append(alt)
            part.selected, part.type = alt.id, picture_type(alt)
            part.flags.append(flag)
            got.append(part)
        if len(got) == len(parts):
            return got  # (a failed single part was never changed; failed parts are copies)
    return []


def best_loose(s: Any, film: list, shots: list) -> Any:
    """The best described real asset of the whole film's pool for an empty shot. It must share a word with the
    shot's subject or real thing, or name the most specific place of its setting (another town of the same state
    never stands for it); when the setting gives a period, its record's period agrees or its subject is
    timeless. Ranked by words shared with the subject (twice) and the setting, then video. Clean, a photograph
    or film, long enough, never shown within a minute. None when nothing qualifies: a designed card says less
    that is false than an unrelated picture."""
    from ..judge.describe import BLOCKING
    from ..plan.edit import STAND_IN_REFUSED_LOOKS, in_point
    rt = getattr(s, "real_thing", None)
    subject = set(E.content_words(" ".join([s.intent or "", " ".join(s.must_show or []),
                                            rt.name if rt is not None else ""])))
    tag = next((f for f in s.flags if f.startswith("setting:")), "")
    place, period = (tag[len("setting:"):].split("|") + ["", ""])[:2] if tag else ("", "")
    town = {n.lower() for n in place_names(place)}
    where = set(E.content_words(place))
    best, best_score = None, 0.0
    for c, rec in film:
        vis = rec.get("visual") or {}
        if (not _real(c) or vis.get("look") in STAND_IN_REFUSED_LOOKS
                or set(vis.get("quality", [])) & (set(BLOCKING) | {"presenter_to_camera", "screen_recording"})):
            continue
        if c.media == "video" and (c.out_point - c.in_point) * V.VIDEO_SLOW_MAX < s.duration - 0.05:
            continue
        if c.media != "video" and s.duration > E.hold_limit(c) + 1e-6:
            continue
        have = set(E.content_words(" ".join([vis.get("shows", ""), vis.get("place", ""), c.title or ""])))
        on_subject = len(subject & have)
        in_town = bool(town) and town <= have
        if not (on_subject or in_town):
            continue
        if period and not (period_agrees(period, vis.get("period", "")) or timeless(vis)):
            continue
        score = 2 * on_subject + len(where & have) + 0.25 * (c.media == "video")             - 0.5 * ("low_resolution" in vis.get("quality", []))
        if score <= best_score or _shown_near(shots, s, c):
            continue
        best, best_score = c, score
    if best is None:
        return None
    cc = best.model_copy(deep=True)
    cc.in_point, cc.out_point = in_point(best, "a", s.duration)
    cc.flags = list(cc.flags) + ["alt:loose_film"]
    return cc


def designed_card(s: Any, title: str) -> None:
    """The last rung: a full-frame card in the house style (the date title on the house ground) carrying the
    clause's setting (its year large, its place beneath), else the film's title. Never the narration's words."""
    from ..models import LayoutElement, LayoutSpec
    tag = next((f for f in s.flags if f.startswith("setting:")), "")
    place, period = (tag[len("setting:"):].split("|") + ["", ""])[:2] if tag else ("", "")
    years = _YEAR.findall(period or "")
    head = (years[0] + ("s" if re.search(years[0] + r"s\b", period) else "")) if years else ""
    label = place.split(",")[0].strip() if head else ""
    if not head:
        head = (title or place.split(",")[0]).strip()
    els = [LayoutElement(role="date", text=head)]
    if label:
        els.append(LayoutElement(role="label", text=label))
    s.layout = LayoutSpec(kind=LayoutKind.date_title, elements=els)
    s.type = ShotType.motion_graphic
    s.selected = None
    s.flags.append("filled:card")


def closer_view(s: Any, prev: Any, pc: Any) -> bool:
    """Ruling G allows one picture in two consecutive shots, whole then closer: an empty shot after a real still
    of its scene shows that still again, closer, before it is left black (night 4: three empty shots, two real
    pictures of the place and period in the whole film)."""
    from ..models import StillSequence
    if (prev is None or pc is None or not _real(pc) or pc.media != "image" or prev.layout is not None
            or prev.scene_id != s.scene_id or s.duration > E.hold_limit(pc) + 1e-6
            or (prev.still_sequence is not None and prev.still_sequence.step != "whole")):
        return False
    seq = prev.still_sequence or StillSequence(id=f"seq_{prev.id}", step="whole")
    prev.still_sequence = seq
    cc = pc.model_copy(deep=True)
    s.candidates.append(cc)
    s.selected, s.type = cc.id, prev.type
    s.still_sequence = StillSequence(id=seq.id, step="closer")
    s.flags.append("filled:closer_view")
    return True


def setting_pair(s: Any, film: list, shots: list) -> list:
    """An empty shot longer than one picture may hold, covered by two real pictures of its place and period in
    sequence (each within its own limit, never the same one): a 9.3 s line had one 9.0 s still too few and
    stayed black (night 4). [] when the pair cannot be made."""
    from .emit import picture_type
    if s.duration <= V.HOLD_MAX_S + 1e-6:
        return []
    cut = round(s.start + s.duration / 2, 3)
    a, b = s.model_copy(deep=True), s.model_copy(deep=True)
    a.end, a.duration = cut, round(cut - s.start, 3)
    b.start, b.duration = cut, round(s.end - cut, 3)
    b.id = f"{s.id}b"
    for part in (a, b):
        for spec in (part.motion, part.overlay):
            if spec is not None:
                spec.duration = part.duration
    got = []
    for part in (a, b):
        alt = setting_match(part, film, shots + got)
        if alt is None:
            return []
        part.candidates.append(alt)
        part.selected, part.type = alt.id, picture_type(alt)
        part.flags.append("filled:setting")
        got.append(part)
    return got


def split_between(s: Any, prev: Any, pc: Any, nxt: Any, nc: Any) -> bool:
    """Cover an empty shot with both neighbours: the previous picture holds into it and the next starts early,
    each inside its own limit, meeting at a point inside it. Only within one scene, real pictures, no layout."""
    def ok(n, c):
        return n is not None and n.scene_id == s.scene_id and _real(c) and n.layout is None
    if not (ok(prev, pc) and ok(nxt, nc)):
        return False
    for frac in (0.5, 0.35, 0.65, 0.2, 0.8):
        cut = round(s.start + frac * s.duration, 3)
        if can_cover(pc, prev.start, cut) and can_cover(nc, cut, nxt.end, earlier=nxt.start - cut):
            prev.end, prev.duration = cut, round(cut - prev.start, 3)
            if pc.media == "video":
                pc.out_point = round(pc.in_point + prev.duration, 3)
            if nc.media == "video":
                nc.in_point = round(nc.in_point - (nxt.start - cut), 3)
            nxt.start, nxt.duration = cut, round(nxt.end - cut, 3)
            for spec in (prev.motion, prev.overlay, nxt.motion, nxt.overlay):
                if spec is not None:
                    spec.duration = prev.duration if spec in (prev.motion, prev.overlay) else nxt.duration
            prev.flags.append(f"held_into:{s.id}")
            nxt.flags.append(f"started_early_over:{s.id}")
            return True
    return False


def renumber(sl: ShotList) -> None:
    """Shot ids follow screen order again after merges (the AI takes on disk were named before, by emit's
    deterministic ids, and are matched there, so renaming here is safe)."""
    for i, s in enumerate(sl.shots):
        s.id = f"shot_{i + 1:03d}"
        s.index = i


def check_ai_rulings(sl: ShotList) -> dict[str, Any]:
    """Adam's AI rulings measured on the emitted shot list: runs longer than two, stills over 4 s, AI on a
    named real person or a document, AI in the opening 15 s. Each offending shot is flagged; the counts go into
    plan_v2.json."""
    out = {"run_over_two": [], "over_4s": [], "real_thing": [], "opening": []}
    run = 0
    for s in sl.shots:
        ai = s.type in (ShotType.ai_image, ShotType.ai_video)
        run = run + 1 if ai else 0
        if not ai:
            continue
        if run > V.AI_RUN_MAX:
            out["run_over_two"].append(s.id)
        if s.duration > V.AI_HOLD_MAX_S + 1e-6:
            out["over_4s"].append(s.id)
        rt = getattr(s, "real_thing", None)
        if rt is not None and rt.kind in E.NO_AI_KINDS:
            out["real_thing"].append(s.id)
        if not E.ai_allowed_at(s.start):
            out["opening"].append(s.id)
    for key, ids in out.items():
        for s in sl.shots:
            if s.id in ids:
                s.flags.append(f"ai_ruling:{key}")
    return out
