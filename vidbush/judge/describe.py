"""Describe each asset once: one vision call on frames spread across the usable part of the asset.

The record says what is visible (what it shows, people, place, period and look, text in the frame,
quality problems, and for video the time ranges worth using) and, kept apart, what sourcing already
knows (title, source, date, description, page, licence, the query that found it). Stills also get the
words the local text reader (rapidocr) finds. The describer is not shown the title or the query, so
the visible fields say only what the frames show; identity is judged later by comparing the two.

Visible fields are cached by the asset's content hash (and, for a video, the clip range), so an asset
is described once across all shots and all runs. The local prefilter runs first: its rejects never
cost a call.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from .. import prompt_set
from ..models import Candidate, SourceKind

VERSION = 1
ROLE, FALLBACK_ROLE, TASK, STAGE = "describer", "vision", "describe_asset", "judge"
VIDEO_FRAMES = 3  # spread over the clip; 4 cost a third more for little more seen
FRAME_W = 640  # the vision seat fits every image into 640 px; a frame is sent at that width
OCR_MAX_SIDE = 2000
OCR_MIN_CONF = 0.5
WORKERS = 8
QUALITY = ("burned_in_subtitles", "watermark", "stock_preview_mark", "channel_logo", "low_resolution",
           "presenter_to_camera", "screen_recording")
# a record listing one of these is never picked (Adam: no subtitles, marks or logos on screen)
BLOCKING = ("burned_in_subtitles", "watermark", "stock_preview_mark", "channel_logo",
            "overlaid_text")  # overlaid_text is only ever listed by a fable1 record (QUALITY_FABLE1)
LOOKS = ("black_and_white", "colour_film", "modern_digital", "illustration", "document", "unknown")

SYSTEM = (
    "You describe one picture asset for a documentary picture editor who will compare many assets and "
    "choose between them. Describe only what is visible in the frames: never guess a name, a title or a "
    "place that nothing in the frames shows. Reply with one JSON object only."
)

RULES = [
    "What your output is used for: the editor reads your record instead of watching the asset, and code "
    "refuses an asset whose record lists a watermark, a stock preview mark, burned-in subtitles or a channel "
    "logo. A missed mark ships a faulty picture; an invented one loses a good picture. Report only what you see.",
    "shows: one plain sentence of what the asset shows, the main subject first.",
    "people: how many people are visible (0 when none), what they are doing, and whether anyone faces or "
    "speaks to the camera.",
    "place: the place as far as the frames show it (landscape, buildings, signs). Name a specific place only "
    "when visible text or an unmistakable landmark shows it; otherwise describe it (example, invented: "
    "'a harbour town with wooden houses under snowy hills').",
    "period: the period as far as the frames show it (clothing, vehicles, film stock), and look: one of "
    + ", ".join(LOOKS) + ".",
    "text_in_frame: every readable text in the frames, transcribed exactly (headlines, signs, captions, "
    "page text). Empty when there is none. Do not transcribe a watermark here; list it under quality.",
    "quality: the problems you see, from this list only: " + ", ".join(QUALITY) + ". burned_in_subtitles "
    "is dialogue or narration text burned into the picture; a sign or a newspaper page is not. "
    "stock_preview_mark is a stock agency's preview mark or tiled watermark. screen_recording is a "
    "computer or phone screen, a browser or an app window. presenter_to_camera is someone talking to the "
    "camera.",
    "usable, for a video only: the time ranges worth using, from the frame times given, each with one line "
    "of what plays there. Leave out ranges with a quality problem, a black frame or a title card. Empty for "
    "a still.",
    "No em dash characters anywhere.",
]

OUTPUT = {"shows": "", "people": {"count": 0, "doing": "", "facing_camera": False}, "place": "",
          "period": "", "look": "unknown", "text_in_frame": "", "quality": [],
          "usable": [{"from": 0.0, "to": 0.0, "note": ""}]}

# ---------------------------------------------------------------- prompt set fable1 (docs/FABLE_PROMPTS.md)
# SYSTEM is shared. The reply keeps the original shape; kind, people.face and people.head_at_edge are optional.
QUALITY_FABLE1 = QUALITY + ("overlaid_text",)
KINDS = ("real_scene", "map", "chart", "table", "document", "artwork", "screen")
FACES = ("none", "small", "large")
KIND_LOOK = {"map": "document", "chart": "document", "table": "document", "document": "document",
             "artwork": "illustration"}

USED_FOR_FABLE1 = (
    "The editor never watches the asset. They read your record beside the records of many other assets and "
    "choose between them, so write what would let someone with no eyes on it tell this asset from the others. "
    "Code reads four fields directly: quality (an asset with a mark, logo, subtitles or overlaid text is "
    "refused), look (pages and drawings are kept out of slots that need a plain photograph), period (compared "
    "with the years the narration speaks of) and usable (where a clip may be cut). A missed fault ships a "
    "faulty picture; an invented one loses a good picture. Report only what you see."
)

RULES_FABLE1 = [
    "Length: the parser cuts longer text in mid sentence, so keep to the word limits given and put the most "
    "identifying fact first. Say what is there. When something is absent leave the field empty instead of "
    "saying so (not 'no people are visible', not 'no sign names the place').",
    "kind: what fills the frame (for a video, in most of its frames), one of " + ", ".join(KINDS) + ". "
    "real_scene is a photograph or film of the "
    "real world. document is a page, letter, newspaper, card or form. artwork is a painting, drawing, cartoon "
    "or computer render. screen is a computer or phone screen, a browser or an app window (list "
    "screen_recording under quality as well). A map or page photographed on a wall or desk is still a map or "
    "a document; a street with a poster in it is a real_scene.",
    "shows: one plain sentence, at most 40 words, the main subject first. For anything but a real_scene start "
    "with what it is ('A map of ...', 'A bar chart of ...') and say 'part of' when the frame cuts it off, "
    "because a graphic is only ever shown whole.",
    "people: count is how many people are visible (0 when none, an estimate for a crowd). doing is what they "
    "are doing, at most 20 words, empty when count is 0. facing_camera is true only when someone looks into the "
    "lens. face is the size of the largest face: none (no face, or too small to recognise), small, or large "
    "(the head takes a fifth of the frame height or more). head_at_edge is true when any head touches or is cut "
    "by the edge of the frame. The last two warn the editor off a zoom or crop that would cut a face.",
    "place: at most 30 words. Start with 'indoors' or 'outdoors' when the frames show which. Then the name of "
    "the place, only when visible text or an unmistakable landmark gives it, with the words that give it; then "
    "what the place looks like (landscape, buildings, weather). Example (invented): 'outdoors: Halden station, "
    "named on the platform sign; a small brick station on a single track in flat farmland'. Example (invented): "
    "'indoors: a mill floor with rows of looms under skylights'.",
    "period: the time the picture shows, at most 20 words. Start with exactly one of: a decade or span of "
    "decades in digits, as narrow as the visible evidence supports and no narrower ('1930s', '1900s to 1920s'; "
    "never a century in words, which code cannot read); 'present day'; or 'undated' when neither the subject "
    "nor the picture itself gives a clue. Code compares only the years you write, so for a span wider than "
    "three decades write every decade in it. Then the season and day or night when the frames show them (snow "
    "cover, bare or leafed trees, summer dress), because a picture fits a line by its situation. Then the clue "
    "you dated it by. Example (invented): '1920s to 1930s, summer, daylight: open-top cars, cloche hats'. "
    "Example (invented): 'present day, winter, night: LED street lights, recent cars'.",
    "look: one of " + ", ".join(LOOKS) + ". black_and_white, colour_film (older colour stock) and "
    "modern_digital are for a real_scene. Write document for a map, chart, table or document however it was "
    "photographed, and illustration for artwork. unknown only when you cannot tell.",
    "text_in_frame: the readable text, at most 60 words, most identifying first: headline, caption, names, "
    "dates, sign wording; for a page its heading and first lines. The editor is shown only the start, and a "
    "local text reader stores the full page of a still separately. Copy the wording as written, with a hyphen "
    "in place of any long dash. After text that sits on a border, mount or strip outside the picture itself, "
    "add where it sits in brackets, so the editor knows the frame carries it. Empty when there is none. Do not "
    "copy a watermark here; list it under quality.",
    "quality: the problems you see, from this list only: " + ", ".join(QUALITY_FABLE1) + ". "
    "burned_in_subtitles is dialogue or narration text burned into the picture. overlaid_text is any other "
    "text that an editor or broadcaster laid over the picture itself: a title, a programme or episode name, a "
    "caption bar, a name strap, a credit. Text that belongs to the scene or to the object (a sign, a banner, a "
    "page, writing on an old print, an archive's strip outside the picture) is neither; when unsure leave the "
    "label out and copy the text into text_in_frame. For a video list overlaid_text only when every frame "
    "carries it; when only some do, keep those times out of usable instead. stock_preview_mark is a stock "
    "agency's preview mark or tiled watermark. screen_recording is a computer or phone screen, a browser or an "
    "app window. presenter_to_camera is someone talking to the camera. low_resolution means visibly soft, "
    "blocky or pixelated at the size you see it; small type you cannot read is not a reason, because you see a "
    "reduced copy and code knows the true size.",
    "usable, for a video only: the time ranges an editor may cut from, in seconds of the clip, each with a "
    "note of at most 15 words on what plays there. The frames are samples, not limits: when no frame shows a "
    "fault, give one range from the clip start to the clip end, as the output shows. When a frame shows a "
    "fault (overlaid text, a title card, a black frame, a quality problem) start or end the range halfway to "
    "the nearest clean frame. When every frame shows it, give no range. Empty list for a still.",
    "No em dash characters anywhere.",
]

OUTPUT_FABLE1 = {"kind": "", "shows": "",
                 "people": {"count": 0, "doing": "", "facing_camera": False, "face": "none", "head_at_edge": False},
                 "place": "", "period": "", "look": "unknown", "text_in_frame": "", "quality": [], "usable": []}

_OCR_LOCK = threading.Lock()


def is_ai(c: Candidate) -> bool:
    return c.source in (SourceKind.ai_image, SourceKind.ai_video)


def cache_dir(settings: Any = None) -> Path:
    """env DESCRIBE_CACHE_FOLDER, else settings.describe_cache_folder, else <source cache>/describe (on E:
    through the data/source_cache link)."""
    env = os.environ.get("DESCRIBE_CACHE_FOLDER", "") or getattr(settings, "describe_cache_folder", "") or ""
    if env:
        return Path(env)
    base = getattr(settings, "source_cache_folder", "") or "data/source_cache"
    root = Path(getattr(settings, "repo_root", ".") or ".")
    p = Path(base)
    return (p if p.is_absolute() else root / p) / "describe"


def content_hash(path: str) -> str:
    """sha1 of size, the first 4 MB and the last 1 MB: identical files share it; reading whole videos is slow."""
    p = Path(path)
    h = hashlib.sha1()
    size = p.stat().st_size
    h.update(str(size).encode())
    with p.open("rb") as f:
        h.update(f.read(4 << 20))
        if size > 5 << 20:
            f.seek(-(1 << 20), os.SEEK_END)
            h.update(f.read())
    return h.hexdigest()[:24]


def record_key(c: Candidate) -> str:
    """Content hash, plus the clip range for a video (two clips of one file show different things)."""
    k = content_hash(c.local_path)
    if c.media == "video":
        k += f"_{c.in_point:.1f}-{c.out_point:.1f}"
    return k


def frame_times(c: Candidate, n: int = VIDEO_FRAMES) -> list[float]:
    """n times spread across [in_point, out_point], away from the edges."""
    a, b = c.in_point, max(c.in_point, c.out_point)
    if b - a < 0.2:
        return [a]
    return [round(a + (b - a) * (i + 0.5) / n, 2) for i in range(n)]


def extract_frame(video: str, t: float, out: Path, width: int = FRAME_W) -> Optional[str]:
    if out.exists() and out.stat().st_size > 0:
        return str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
           "-vf", f"scale={width}:-2", "-q:v", "3", str(out)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=60)
    except (subprocess.SubprocessError, OSError):
        return None
    return str(out) if out.exists() and out.stat().st_size > 0 else None


def still_frame(path: str, out: Path, width: int = FRAME_W) -> Optional[str]:
    from PIL import Image
    if out.exists() and out.stat().st_size > 0:
        return str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((width, width))
            im.save(out, quality=90)
    except OSError:
        return None
    return str(out)


def frames_for(c: Candidate, key: str, root: Path) -> list[tuple[float, str]]:
    """(time, path) frames at 640 px; a still gives one frame at time 0."""
    fdir = root / "frames"
    if c.media != "video":
        p = still_frame(c.local_path, fdir / f"{key}_0.jpg")
        return [(0.0, p)] if p else []
    out = []
    for i, t in enumerate(frame_times(c)):
        p = extract_frame(c.local_path, t, fdir / f"{key}_{i}.jpg")
        if p:
            out.append((t, p))
    return out


def ocr_words(path: str) -> str:
    """Words the local text reader finds on a still, in reading order; empty when the reader is missing."""
    try:
        import numpy as np
        from PIL import Image
        from .prefilter import ocr_engine
    except ImportError:
        return ""
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((OCR_MAX_SIDE, OCR_MAX_SIDE))
            arr = np.ascontiguousarray(np.asarray(im))
        with _OCR_LOCK:  # one ONNX session is shared; it is not safe across threads
            result, _ = ocr_engine()(arr)
    except Exception:  # noqa: BLE001 - an unreadable image has no words, the record still stands
        return ""
    lines = []
    for box, text, conf in result or []:
        try:
            if float(conf) >= OCR_MIN_CONF and str(text).strip():
                lines.append((min(p[1] for p in box), min(p[0] for p in box), str(text).strip()))
        except (TypeError, ValueError):
            continue
    lines.sort(key=lambda x: (round(x[0] / 12), x[1]))
    return " ".join(t for _, _, t in lines)[:4000]


def source_facts(c: Candidate) -> dict[str, Any]:
    """What sourcing already knows about the asset (never shown to the describer)."""
    f = {"title": c.title, "source": c.source.value, "date": getattr(c, "date", "") or "",
         "description": (getattr(c, "description", "") or "")[:600], "page_url": getattr(c, "page_url", "") or "",
         "licence": c.licence, "author": c.author, "query": getattr(c, "query", "") or "",
         "found_by": getattr(c, "found_by", "") or "", "flags": list(c.flags)}
    if c.width and c.height:
        f["size"] = f"{c.width}x{c.height}"
    if c.media == "video":
        f["clip"] = [round(c.in_point, 2), round(c.out_point, 2)]
    return {k: v for k, v in f.items() if v not in ("", [], None)}


def _prompt_fable1(c: Candidate, frames: list[tuple[float, str]]) -> str:
    out = dict(OUTPUT_FABLE1)
    if c.media == "video":
        what = (f"A video clip that plays from {c.in_point:.1f} s to {c.out_point:.1f} s. The {len(frames)} images "
                "are sample frames taken at " + ", ".join(f"{t:.1f} s" for t, _ in frames) + ", in order. The clip "
                "plays on before, between and after them.")
        # the whole clip is the default range: a model asked for ranges "from the frame times" gave back the
        # first to the last frame, two thirds of every clip
        out["usable"] = [{"from": round(c.in_point, 1), "to": round(c.out_point, 1), "note": ""}]
    else:
        what = "A still image (photograph, document page, map, chart, painting or graphic), reduced in size."
    return json.dumps({"used_for": USED_FOR_FABLE1, "asset": what, "rules": RULES_FABLE1, "output": out},
                      ensure_ascii=False)


def _prompt(c: Candidate, frames: list[tuple[float, str]]) -> str:
    if prompt_set.active() == "fable1":
        return _prompt_fable1(c, frames)
    if c.media == "video":
        what = (f"A video clip from {c.in_point:.1f} s to {c.out_point:.1f} s. The {len(frames)} images are frames "
                "at these times, in order: " + ", ".join(f"{t:.1f} s" for t, _ in frames) + ".")
    else:
        what = "A still image (photograph, document page, painting or graphic). The one image is the asset."
    return json.dumps({"asset": what, "rules": RULES, "output": OUTPUT}, ensure_ascii=False)


def _clean(raw: Any, c: Candidate) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    ppl = raw.get("people") if isinstance(raw.get("people"), dict) else {}
    try:
        count = int(ppl.get("count") or 0)
    except (TypeError, ValueError):
        count = 0
    labels = prompt_set.choose(QUALITY, fable1=QUALITY_FABLE1)
    q = [str(x).strip().lower() for x in (raw.get("quality") or []) if str(x).strip().lower() in labels]
    usable = []
    if c.media == "video":
        for u in raw.get("usable") or []:
            try:
                a, b = float(u.get("from")), float(u.get("to"))
            except (TypeError, ValueError, AttributeError):
                continue
            a, b = max(a, c.in_point), min(b, c.out_point)
            if b - a >= 0.5:
                usable.append({"from": round(a, 2), "to": round(b, 2), "note": str(u.get("note", ""))[:120]})
    look = str(raw.get("look") or "unknown").strip().lower()
    out = {"shows": str(raw.get("shows") or "")[:300],
           "people": {"count": count, "doing": str(ppl.get("doing") or "")[:160],
                      "facing_camera": bool(ppl.get("facing_camera"))},
           "place": str(raw.get("place") or "")[:200], "period": str(raw.get("period") or "")[:160],
           "look": look if look in LOOKS else "unknown",
           "text_in_frame": str(raw.get("text_in_frame") or "")[:1200], "quality": sorted(set(q)),
           "usable": usable}
    if prompt_set.active() != "fable1":
        return out
    # optional fields the fable1 prompt asks for: a reply without them cleans to the record above
    face = str(ppl.get("face") or "").strip().lower()
    if face in FACES:
        out["people"]["face"] = face
    if isinstance(ppl.get("head_at_edge"), bool):
        out["people"]["head_at_edge"] = ppl["head_at_edge"]
    kind = str(raw.get("kind") or "").strip().lower()
    if kind in KINDS:
        out["kind"] = kind
        # a map, chart, table or page is never a plain photograph, whatever medium the model named: the
        # stand-in checks read look (plan.edit.STAND_IN_REFUSED_LOOKS)
        out["look"] = KIND_LOOK.get(kind, out["look"])
    return out


def _role(seats) -> str:
    try:
        return ROLE if any(p.configured for p in seats.providers_for(ROLE)) else FALLBACK_ROLE
    except AttributeError:  # a test double without providers_for
        return ROLE


def describe_one(seats, c: Candidate, root: Path) -> Optional[dict[str, Any]]:
    """The asset's record (visible fields cached), or None when it has no readable frame."""
    if not c.local_path or not Path(c.local_path).exists():
        return None
    key = record_key(c)
    # a prompt set keeps its records in its own subfolder (frames are shared); the original set stays in root
    path = root / prompt_set.choose("", fable1="fable1") / f"{key}.json"
    vis: Optional[dict] = None
    if path.exists():
        try:
            vis = json.loads(path.read_text(encoding="utf-8"))
            if vis.get("version") != VERSION:
                vis = None
        except (OSError, ValueError):
            vis = None
    cached = vis is not None
    if vis is not None and not all(Path(f.get("path", "")).exists() for f in vis.get("frames") or [{}]):
        # records store absolute frame paths: a moved cache would leave every card unseeable and the pool empty
        # without a word; look beside the record first, else draw the frames again from the asset (free)
        here = [{"t": f.get("t", 0.0), "path": str(root / "frames" / Path(str(f.get("path", ""))).name)}
                for f in vis.get("frames") or []]
        if here and all(Path(f["path"]).exists() for f in here):
            vis["frames"] = here
        else:
            got = frames_for(c, key, root)
            if got:
                vis["frames"] = [{"t": t, "path": p} for t, p in got]
        _write_atomic(path, json.dumps(vis, ensure_ascii=False, indent=1))
    if vis is None:
        frames = frames_for(c, key, root)
        if not frames:
            return None
        raw = seats.vision_json(_role(seats), TASK, SYSTEM, _prompt(c, frames), [p for _, p in frames], STAGE,
                                details=["high"] * len(frames))
        if not answered(raw) and not (isinstance(raw, dict) and raw.get("_mock")):
            return None  # an unusable reply: the asset is simply not offered, and asked again next run
        vis = {"version": VERSION, "key": key, "media": c.media,
               "frames": [{"t": t, "path": p} for t, p in frames], "visual": _clean(raw, c),
               "ocr_text": ocr_words(c.local_path) if c.media != "video" else "",
               "mock": bool(isinstance(raw, dict) and raw.get("_mock"))}
        if not vis["mock"]:  # a mock answer is never cached as a description
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_atomic(path, json.dumps(vis, ensure_ascii=False, indent=1))
    rec = dict(vis)
    rec["visual"] = with_burned_title(rec.get("visual") or {}, c)
    rec["cached"] = cached
    rec["ai"] = is_ai(c)
    rec["source_facts"] = source_facts(c)
    return rec


# words of a video's own production title card: a camera, a resolution, a channel call (never a sign or a page)
_TITLE_CARD = re.compile(r"\b(?:[48]k|uhd|hdr|1080p|2160p|dji|mavic|gopro|drone|cinematic|subscribe|footage)\b|"
                         r"www\.|\.com\b|@\w", re.I)


def with_burned_title(vis: dict[str, Any], c: Candidate) -> dict[str, Any]:
    """A modern video whose frames carry its own title card (a camera or resolution tag, a channel call, or two
    words of the clip's own title) has burned-in text: the describer often transcribes it into text_in_frame and
    leaves quality empty, and a split panel then showed "December in Southeast Alaska 4K DJI MAVIC 4" (night 4)."""
    text = str(vis.get("text_in_frame") or "")
    if c.media != "video" or not text.strip() or vis.get("look") not in ("modern_digital", "unknown"):
        return vis
    words = {w for w in re.findall(r"[a-z]{4,}", text.lower())}
    shared = words & {w for w in re.findall(r"[a-z]{4,}", (c.title or "").lower())}
    if not (_TITLE_CARD.search(text) or len(shared) >= 2):
        return vis
    out = dict(vis)
    out["quality"] = sorted(set(out.get("quality") or []) | {"burned_in_subtitles"})
    return out


def rejected(c: Candidate) -> bool:
    """A local reject (prefilter labels read "<label> (prefilter: ...)"), a resolution reject, or an AI still
    that failed its fixed questions: physical or legal, never described and never offered to the picker."""
    rr = (c.reject_reason or "").lower()
    return (rr.startswith(("prefilter", "resolution")) or "(prefilter" in rr or "burned_in" in rr
            or "ai_check_failed" in c.flags)


def answered(raw: Any) -> bool:
    """A real description: a dict with what it shows and a quality list. Anything else is never cached,
    because a cached empty record would pass a watermarked asset as clean for every later run."""
    return isinstance(raw, dict) and bool(str(raw.get("shows") or "").strip()) and isinstance(raw.get("quality"), list)


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def blocked(rec: dict[str, Any]) -> list[str]:
    return [q for q in rec.get("visual", {}).get("quality", []) if q in BLOCKING]


def describe_pool(seats, pool: list[Candidate], settings: Any = None, log: Optional[Callable] = None,
                  root: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    """Records by candidate id for every candidate that passes the prefilter; one call per uncached asset."""
    from .prefilter import apply_prefilter
    root = root or cache_dir(settings)
    root.mkdir(parents=True, exist_ok=True)
    fresh = [c for c in pool if c.score is None and c.reject_reason is None and not is_ai(c)]
    if settings is not None and fresh:
        apply_prefilter(fresh, settings)
    todo = [c for c in pool if not rejected(c)]
    from ..providers.base import CheapSeatDown, CostCapReached
    out: dict[str, dict[str, Any]] = {}
    lock = threading.Lock()
    stopped: list[str] = []  # the describe step stopped (Adam: never on a provider over 5x the cheapest)
    errors: list[Exception] = []

    def one(c: Candidate) -> None:
        try:
            r = describe_one(seats, c, root)
        except (CheapSeatDown, CostCapReached) as e:  # stored records still serve; a new asset is not offered
            with lock:
                stopped.append(str(e)[:200])
                errors.append(e)
            return
        except Exception as e:  # noqa: BLE001 - one broken asset never sinks the pool; it is simply not offered
            if log:
                log(f"describe failed for {c.id}: {str(e)[:160]}")
            return
        if r is not None:
            with lock:
                out[c.id] = r

    groups: dict[str, list[Candidate]] = {}
    for c in todo:
        try:
            k = record_key(c) if c.local_path and Path(c.local_path).exists() else c.id
        except OSError:
            k = c.id
        groups.setdefault(k, []).append(c)

    def first_then_rest(cs: list[Candidate]) -> None:
        one(cs[0])
        for c in cs[1:]:  # same content and range: the first call's cached record serves them
            one(c)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(first_then_rest, groups.values()))
    if log:
        log(f"described {len(out)} of {len(pool)} assets ({len(pool) - len(todo)} prefilter rejects, "
            f"{sum(1 for r in out.values() if not r['cached'])} new calls)")
        if stopped:
            log(f"describe stopped (cheap seat down or cost cap): {len(stopped)} assets not described and not offered "
                f"({stopped[0]})")
    if errors:  # every stored record was served and every new one written; a thinned pool never ends "done"
        raise errors[0]
    return out
