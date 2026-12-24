"""Three 1280x720 YouTube thumbnails from the best frames, short punchy text and an AI background.

make_thumbnails(shotlist, titles, ctx) -> [thumb_1.png, thumb_2.png, thumb_3.png] in ctx.root/thumbnails.
1: best frame, boosted contrast and saturation, dark gradient on the side away
   from the subject, huge stroked text with a drop shadow.
2: another frame zoomed to its most detailed region, bold colour block with
   text and an arrow toward the subject.
3: AI image of the title concept (image seat) with centred text and an accent bar.
Text is Inter Black, uppercase, at most 2 lines, sized as large as fits.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .. import prompt_set
from ..models import ShotList, SourceKind
from ..providers.base import ProviderError
from ..util import no_em_dash, read_json, run, slug, write_json
from .cache import resolve_media

SIZE = (1280, 720)
ACCENT = (255, 216, 74)
ARROW = (235, 40, 40)
MAX_WORDS = 4
MAX_CHARS = 24  # longer texts get too small to read on a phone
STOP = {"the", "a", "an", "of", "to", "and", "in", "on", "at", "for", "with", "by", "from", "that", "this",
        "how", "why", "what", "is", "was", "it", "its", "into", "they", "who", "really", "still"}
BREAK_WORDS = STOP | {"before", "after", "during", "since", "until", "over", "under", "between", "through",
                      "across", "against", "without", "when", "where", "while", "as", "than", "about", "who",
                      "which", "will", "would", "could", "has", "had", "have", "were", "are", "be"}
ARROW_MIN_PEAK = 1.5  # energy peak / mean below this: no distinct subject, no arrow
ARROW_SHORT_PX = 60
JUDGE_SYSTEM = 'Reply with strict JSON only: {"score": 0-100, "reason": "one line"}.'
JUDGE_PROMPT = ("Score this frame as a YouTube thumbnail background for a video about: {intent}. "
                "Rubric: one clear subject, strong contrast and colour, readable at small size, "
                "no burned-in text, no logos or watermarks. Return the JSON object.")
SYSTEM = ("You write YouTube thumbnail text. Two to four punchy words each, uppercase, accurate, no clickbait, "
          "no emojis, no em dashes. Reply with strict JSON only.")
# prompt set fable1 (docs/FABLE_PROMPTS.md): the frame is scored for the film, not for its own shot
JUDGE_PROMPT_FABLE1 = (
    "You are choosing the background picture for the YouTube thumbnail of a documentary titled: {title}. Code "
    "crops this frame to 16:9, may zoom to its most detailed area, and sets two to four large words over one "
    "side or along the bottom. Score how well the frame serves that, 0 to 100. "
    "80 to 100: one clear subject from this film's world, strong contrast and colour, and a calm area on one "
    "side or along the bottom for the words. "
    "50 to 79: a clear subject with one weakness (flat colour, busy all over, or the subject small). "
    "20 to 49: no clear subject, or unreadable at small size. "
    "0 to 19: text, a logo or a watermark already in the picture, a face cut by the frame edge, or a picture "
    "from another subject altogether. "
    "A whole face well inside the frame is a strength. The picture need not illustrate the title literally: "
    "any strong picture from the film's world is right. Return the JSON object.")
SYSTEM_FABLE1 = ("You write YouTube thumbnail text. Two to four punchy words each and at most 24 characters "
                 "with spaces, because the text is set in huge capitals over the picture and a longer one is "
                 "dropped as unreadable on a phone. Uppercase, accurate, no clickbait, no emojis, no em dashes. "
                 "Reply with strict JSON only.")


def make_thumbnails(shotlist: ShotList, titles: list[str], ctx: Any) -> list[Path]:
    """Write thumb_1..3.png (1280x720) and return their paths."""
    out_dir = ctx.root / "thumbnails"
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = best_frames(shotlist, ctx, 5, titles[0] if titles else "")
    texts = thumbnail_texts(titles, ctx)
    font = font_path(ctx.settings)
    concept = titles[0] if titles else ctx.project.title
    ai_bg = _ai_background(concept, ctx, out_dir)
    first = frames[0] if frames else ai_bg
    second = frames[1] if len(frames) > 1 else first
    images = [comp_gradient(_load(first), texts[0], font),
              comp_subject(_load(second), texts[1], font),
              comp_centered(_load(ai_bg), texts[2], font)]
    paths = []
    for i, im in enumerate(images, 1):
        p = out_dir / f"thumb_{i}.png"
        im.convert("RGB").save(p, "PNG", optimize=True)
        paths.append(p)
    ctx.log.info("thumbnails written", count=len(paths), frames=len(frames), texts=texts)
    return paths


def font_path(settings: Any) -> Path:
    return settings.path("assets/fonts/Inter-Black.otf")


# ---------------------------------------------------------------- frames

SCORE_MAX = 12  # frames scored by the judge for thumbnail candidates
# a thumbnail is a new work on the channel page: pictures with no reuse licence never become one
NO_REUSE_FLAGS = {"standard_youtube_licence", "licence_unknown", "nc_nd"}

def best_frames(shotlist: ShotList, ctx: Any, k: int, title: str = "") -> list[Path]:
    """Up to k distinct frame images from selected candidates, best judge score first (motion graphics last).
    title: the packaged film title, read by the fable1 prompt only (the project title is the script's first words)."""
    scored: list[tuple[int, float, Path]] = []
    seen: set[str] = set()
    grab_dir = ctx.work / "thumbs"
    shots = [s for s in shotlist.shots if s.selected_candidate() is not None]
    step = max(1, len(shots) // SCORE_MAX)  # a few frames spread over the film, not a paid call per shot
    asked = 0
    for n, shot in enumerate(shots):
        c = shot.selected_candidate()
        if c.id in seen or NO_REUSE_FLAGS & set(c.flags):
            continue
        seen.add(c.id)
        score = c.score if c.score is not None else shot.judge_score
        if score is None and (n % step or asked >= SCORE_MAX):
            continue
        img = _frame_for(shot, c, ctx, grab_dir)
        if img is None:
            continue
        if score is None:
            asked += 1
            try:
                if prompt_set.active() == "fable1":  # ctx.project is read under fable1 only
                    ask = JUDGE_PROMPT_FABLE1.format(title=title or ctx.project.title or "a documentary")
                else:
                    ask = JUDGE_PROMPT.format(intent=shot.intent or "documentary")
                res = ctx.seats.vision_json("judge", "thumbnail_score", JUDGE_SYSTEM, ask, [str(img)],
                                            stage="packaging", intent=shot.intent)
                score = float(res.get("score", 0) or 0)
            except ProviderError as e:  # thumbnails are a by-product: an outage never fails the render
                ctx.log.warn("thumbnail scoring unavailable, frames unscored", error=str(e)[:200])
                score = 0.0
        scored.append((1 if c.source == SourceKind.motion else 0, -float(score), img))
    scored.sort(key=lambda t: (t[0], t[1]))
    return [p for _, _, p in scored[:k]]


def _frame_for(shot: Any, c: Any, ctx: Any, grab_dir: Path) -> Optional[Path]:
    """Keyframe (middle one for video), the still itself, or a frame grabbed from the clip or segment."""
    keys = [resolve_media(p, ctx.settings) for p in c.keyframes if p]
    keys = [p for p in keys if p.is_file()]
    if keys:
        return keys[len(keys) // 2]
    src = resolve_media(c.local_path, ctx.settings) if c.local_path else None
    if src is not None and src.is_file() and c.media == "image":
        return src
    t = (c.in_point if src is not None and src.is_file() else 0.0) + shot.duration / 2
    for video in (src, Path(shot.render_segment_path) if shot.render_segment_path else None):
        if video is not None and video.is_file():
            out = grab_dir / f"{slug(shot.id)}.png"
            grab_dir.mkdir(parents=True, exist_ok=True)
            try:
                run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{t:.3f}", "-i", str(video),
                     "-frames:v", "1", str(out)], timeout=60)
            except Exception as e:  # noqa: BLE001 - an unreadable clip just gives no candidate frame
                ctx.log.warn("thumbnail frame grab failed", shot=shot.id, error=str(e)[:200])
                continue
            if out.exists():
                return out
            t = shot.duration / 2
    return None


def _ai_background_prompt(concept: str) -> str:
    if prompt_set.active() == "fable1":
        # the AI still limits (ruling B): no named real person, no generated map or document; and the
        # compositor (comp_centered) sets its words over the lower third
        return (f"Cinematic, dramatic documentary still for a film titled: {concept}. One strong subject from "
                "the film's world: a place, an object, weather, or anonymous figures seen from behind or far "
                "off. If the title names a person, show their setting, not them. Bold lighting, rich colour, "
                "high contrast. Keep the lower third calm and dark, because words are laid over it. Do not show "
                "a recognisable real person, a close-up face, a map, a chart, a document or page, or any "
                "lettering, text or logo.")
    return (f"Cinematic, dramatic documentary still illustrating: {concept}. Strong subject, bold lighting, "
            f"rich colour, high contrast, no text, no logos.")


def _ai_background(concept: str, ctx: Any, out_dir: Path) -> Path:
    prompt = _ai_background_prompt(concept)
    out = ctx.work / "thumbs" / "ai_background.png"
    note = out.with_suffix(".json")  # written after the picture: a stopped packaging stage does not buy it again
    extra = getattr(ctx, "extra", {})
    again = "packaging" in extra.get("forced", ()) and not extra.get("edit_render")  # asked for by hand: a new picture
    try:
        if not again and out.is_file() and read_json(note).get("prompt") == prompt:
            return out
    except (OSError, ValueError, AttributeError):
        pass
    path, mock = ctx.seats.image(prompt, out, stage="packaging")
    if not mock and Path(path) == out:
        write_json(note, {"prompt": prompt})
    return Path(path)


def _load(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


# ---------------------------------------------------------------- text

def thumbnail_texts(titles: list[str], ctx: Any) -> list[str]:
    """Three short uppercase texts (writer seat task thumbnail_text, heuristic fallback)."""
    user = ("Titles:\n" + "\n".join(f"- {t}" for t in titles) +
            '\nReturn {"texts": [3 different thumbnail texts, 2 to 4 words each]}.')
    data = ctx.seats.llm_json("writer", "thumbnail_text", _system(ctx), user, stage="packaging")
    texts: list[str] = []
    if isinstance(data, dict):
        for t in data.get("texts") or []:
            t = _short(t) if isinstance(t, str) else ""
            if t and t not in texts:
                texts.append(t)
    for t in (heuristic_text(x) for x in titles or [ctx.project.title]):
        if t and t not in texts:
            texts.append(t)
    while len(texts) < 3:
        texts.append(texts[-1] if texts else "WATCH THIS")
    return texts[:3]


def _system(ctx: Any) -> str:
    from .package import system_prompt
    return system_prompt(prompt_set.choose(SYSTEM, fable1=SYSTEM_FABLE1), ctx)


def _short(text: str) -> str:
    """Uppercase text of at most MAX_WORDS words and MAX_CHARS characters, else ''."""
    words = re.sub(r"\s+", " ", no_em_dash(text)).strip().upper().split()
    out = " ".join(words)
    return out if 1 <= len(words) <= MAX_WORDS and len(out) <= MAX_CHARS else ""


def _number_phrase(title: str) -> str:
    """A number plus the words after it up to a break word, trailing stopwords dropped ('22,000 LOST')."""
    m = re.search(r"\b\d[\d,.]*\b", title)
    if not m:
        return ""
    words = [m.group(0).rstrip(",.")]
    for w in re.findall(r"[A-Za-z0-9']+", title[m.end():]):
        if w.lower() in BREAK_WORDS or len(words) >= 3:
            break
        words.append(w)
    while len(words) > 1 and words[-1].lower() in STOP:
        words.pop()
    if len(words) < 2 or words[-1].lower().endswith("ly"):
        return ""
    return _short(" ".join(words))


def _strong_runs(text: str) -> list[list[str]]:
    """Runs of consecutive words with no stopword between them."""
    runs: list[list[str]] = [[]]
    for w in re.findall(r"[A-Za-z0-9',]+", text):
        w = w.strip(",")
        if w.lower() in STOP:
            runs.append([])
        elif w:
            runs[-1].append(w)
    return [r for r in runs if r]


def heuristic_text(title: str) -> str:
    """2 to 4 strong words from a title: a number phrase, else the subtitle, else the strongest run of
    adjacent content words (never words joined across a dropped stopword)."""
    title = no_em_dash(title)
    num = _number_phrase(title)
    if num:
        return num
    parts = [p.strip() for p in title.split(":") if p.strip()]
    for part in reversed(parts):
        words = [w for w in re.findall(r"[A-Za-z0-9']+", part)]
        while words and words[0].lower() in STOP:
            words.pop(0)
        if 2 <= len(words) <= MAX_WORDS and _short(" ".join(words)):
            return _short(" ".join(words))
    runs = _strong_runs(title)
    best = max(runs, key=lambda r: (min(len(r), 3) if len(r) > 1 else 0, -runs.index(r)), default=[])
    best = best[:3]
    while len(best) > 1 and not _short(" ".join(best)):
        best.pop()
    if len(best) < 2:
        strong = [w for r in runs for w in r]
        best = strong[:3]
        while len(best) > 1 and not _short(" ".join(best)):
            best.pop()
    return _short(" ".join(best))


def split_lines(text: str) -> list[list[str]]:
    """Candidate layouts: one line, then the most balanced two-line split."""
    words = text.split()
    options = [[text]]
    if len(words) > 1:
        best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        options.append([" ".join(words[:best]), " ".join(words[best:])])
    return options


def fit_text(text: str, font: Path, max_w: int, max_h: int, top: int = 190) -> tuple[list[str], ImageFont.FreeTypeFont]:
    """Largest Inter Black size and 1 or 2 line layout whose block fits max_w x max_h (one line preferred)."""
    best: tuple[float, int, list[str]] = (0.0, 30, [text])
    for lines in split_lines(text):
        for size in range(top, 30, -4):
            f = ImageFont.truetype(str(font), size)
            w = max(f.getlength(ln) for ln in lines) + size * 0.16
            if w <= max_w and len(lines) * size * 1.02 <= max_h:
                rank = size * (1.1 if len(lines) == 1 else 1.0)
                if rank > best[0]:
                    best = (rank, size, lines)
                break
    return best[2], ImageFont.truetype(str(font), best[1])


def draw_text(im: Image.Image, lines: list[str], font: ImageFont.FreeTypeFont, x: int, y: int,
              fills: list[tuple[int, int, int]], align: str = "left") -> tuple[int, int, int, int]:
    """Stroked text with a soft drop shadow; returns the text block box."""
    size = font.size
    stroke = max(4, int(size * 0.075))
    line_h = int(size * 1.02)
    widths = [font.getlength(ln) for ln in lines]
    block_w = int(max(widths))
    shadow = Image.new("L", im.size, 0)
    sd = ImageDraw.Draw(shadow)
    pos = []
    for i, (ln, w) in enumerate(zip(lines, widths)):
        lx = x + (block_w - w) / 2 if align == "center" else x
        pos.append((lx, y + i * line_h))
        sd.text((lx + size * 0.05, y + i * line_h + size * 0.07), ln, font=font, fill=200,
                stroke_width=stroke)
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(3, size // 18)))
    im.paste(Image.new("RGB", im.size, (0, 0, 0)), (0, 0), shadow)
    d = ImageDraw.Draw(im)
    for i, (ln, p) in enumerate(zip(lines, pos)):
        d.text(p, ln, font=font, fill=fills[min(i, len(fills) - 1)], stroke_width=stroke, stroke_fill=(0, 0, 0))
    return x, y, x + block_w, y + line_h * len(lines)


# ---------------------------------------------------------------- image helpers

def cover(im: Image.Image, size: tuple[int, int] = SIZE, centering: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    return ImageOps.fit(im, size, method=Image.LANCZOS, centering=centering)


def punch(im: Image.Image, contrast: float = 1.22, colour: float = 1.38) -> Image.Image:
    """Thumbnail grade: contrast, saturation and a little sharpening."""
    im = ImageEnhance.Contrast(im).enhance(contrast)
    im = ImageEnhance.Color(im).enhance(colour)
    return ImageEnhance.Sharpness(im).enhance(1.25)


def energy(im: Image.Image) -> np.ndarray:
    """Detail and saturation map used to locate the subject."""
    a = np.asarray(im.convert("RGB").resize((160, 90)), dtype=np.float32) / 255.0
    lum = a.mean(axis=2)
    gx = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1]))
    gy = np.abs(np.diff(lum, axis=0, prepend=lum[:1, :]))
    sat = a.max(axis=2) - a.min(axis=2)
    e = gx + gy + 0.25 * sat
    return np.asarray(Image.fromarray((e / (e.max() + 1e-6) * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(3)), dtype=np.float32)


def subject_box(im: Image.Image, frac: float = 0.6) -> tuple[float, float, float, float]:
    """(x, y, w, h) in 0..1 of the frac-sized 16:9 window with the most detail."""
    e = energy(im)
    h, w = e.shape
    bw, bh = int(w * frac), int(h * frac)
    ii = np.pad(e.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    sums = ii[bh:, bw:] - ii[:-bh, bw:] - ii[bh:, :-bw] + ii[:-bh, :-bw]
    y, x = np.unravel_index(int(np.argmax(sums)), sums.shape)
    return x / w, y / h, bw / w, bh / h


def subject_side(im: Image.Image) -> str:
    """'left' or 'right': where most of the detail sits."""
    e = energy(im)
    half = e.shape[1] // 2
    return "left" if e[:, :half].sum() >= e[:, half:].sum() else "right"


def side_gradient(im: Image.Image, side: str, reach: float = 0.62, strength: float = 0.88) -> Image.Image:
    """Darken one side with a smooth gradient reaching `reach` of the width."""
    w, h = im.size
    x = np.linspace(0, 1, w, dtype=np.float32)
    ramp = np.clip(1 - x / reach, 0, 1) if side == "left" else np.clip((x - (1 - reach)) / reach, 0, 1)
    alpha = (strength * ramp ** 1.3 * 255).astype(np.uint8)
    mask = Image.fromarray(np.tile(alpha, (h, 1)), "L")
    return Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, mask)


def vignette(im: Image.Image, strength: float = 0.55) -> Image.Image:
    w, h = im.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = ((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2) * 2.4
    mask = Image.fromarray((np.clip(d, 0, 1) * strength * 255).astype(np.uint8), "L")
    return Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, mask)


# ---------------------------------------------------------------- compositions

def comp_gradient(src: Image.Image, text: str, font: Path) -> Image.Image:
    """Composition 1: graded frame, dark gradient on the text side, huge two-colour text."""
    im = punch(cover(src))
    text_side = "right" if subject_side(im) == "left" else "left"
    im = side_gradient(im, text_side)
    max_w, max_h = int(SIZE[0] * 0.54), int(SIZE[1] * 0.72)
    lines, f = fit_text(text, font, max_w, max_h)
    block_h = int(f.size * 1.02 * len(lines))
    block_w = int(max(f.getlength(ln) for ln in lines))
    margin = 56
    x = margin if text_side == "left" else SIZE[0] - margin - block_w
    draw_text(im, lines, f, x, (SIZE[1] - block_h) // 2, [(255, 255, 255), ACCENT])
    return im


def comp_subject(src: Image.Image, text: str, font: Path) -> Image.Image:
    """Composition 2: zoom to the subject, yellow block with black text, red arrow toward the subject."""
    bx, by, bw, bh = subject_box(src)
    w, h = src.size
    crop = src.crop((int(bx * w), int(by * h), int((bx + bw) * w), int((by + bh) * h)))
    im = vignette(punch(cover(crop), 1.18, 1.3), 0.35)
    lines, f = fit_text(text, font, int(SIZE[0] * 0.5), int(SIZE[1] * 0.36), top=150)
    pad = int(f.size * 0.28)
    block_w = int(max(f.getlength(ln) for ln in lines)) + 2 * pad
    block_h = int(f.size * 1.02 * len(lines)) + 2 * pad
    x0, y1 = 40, SIZE[1] - 40
    y0 = y1 - block_h
    d = ImageDraw.Draw(im)
    d.polygon([(x0, y0), (x0 + block_w + 24, y0), (x0 + block_w, y1), (x0 - 12, y1)], fill=ACCENT,
              outline=(0, 0, 0), width=6)
    for i, ln in enumerate(lines):
        d.text((x0 + pad, y0 + pad * 0.6 + i * f.size * 1.02), ln, font=f, fill=(15, 15, 15))
    start = np.array([x0 + block_w + 36, y0 + 24], dtype=np.float32)
    peak = arrow_target(im, (x0 - 12, y0 - 20, x0 + block_w + 48, SIZE[1]))
    if peak is not None:
        v = np.array(peak, dtype=np.float32) - start
        dist = float(np.linalg.norm(v))
        if dist > ARROW_SHORT_PX + 120:
            end = start + v * (dist - ARROW_SHORT_PX) / dist
            _arrow(im, (int(start[0]), int(start[1])), (int(end[0]), int(end[1])))
    return im


def arrow_target(im: Image.Image, text_box: tuple[int, int, int, int]) -> Optional[tuple[int, int]]:
    """Pixel position of the detail peak outside text_box, or None when no peak stands out."""
    e = energy(im)
    h, w = e.shape
    sx, sy = SIZE[0] / w, SIZE[1] / h
    x0, y0, x1, y1 = text_box
    e[max(0, int(y0 / sy)):int(np.ceil(y1 / sy)), max(0, int(x0 / sx)):int(np.ceil(x1 / sx))] = 0
    margin = 4
    e[:margin], e[-margin:], e[:, :margin], e[:, -margin:] = 0, 0, 0, 0
    mean = float(e.mean())
    if mean <= 1e-6 or float(e.max()) / mean < ARROW_MIN_PEAK:
        return None
    y, x = np.unravel_index(int(np.argmax(e)), e.shape)
    return int((x + 0.5) * sx), int((y + 0.5) * sy)


def _arrow(im: Image.Image, start: tuple[int, int], end: tuple[int, int], width: int = 26) -> None:
    """Thick red arrow with a white outline, from start toward end."""
    d = ImageDraw.Draw(im)
    fill = _contrasting(im, start, end, [ARROW, ACCENT])
    v = np.array(end, dtype=np.float32) - np.array(start, dtype=np.float32)
    length = float(np.linalg.norm(v)) or 1.0
    u = v / length
    n = np.array([-u[1], u[0]])
    head = width * 2.6
    base = np.array(end) - u * head
    for colour, grow in (((255, 255, 255), 6), (fill, 0)):
        d.line([start, tuple(base)], fill=colour, width=width + 2 * grow)
        tip = np.array(end) + u * grow
        pts = [tuple(tip), tuple(base + n * (head * 0.75 + grow)), tuple(base - n * (head * 0.75 + grow))]
        d.polygon(pts, fill=colour)


def _contrasting(im: Image.Image, start: tuple[int, int], end: tuple[int, int],
                 options: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    """The option farthest in RGB from the mean colour of the box spanned by start and end."""
    x0, x1 = sorted((start[0], end[0]))
    y0, y1 = sorted((start[1], end[1]))
    region = np.asarray(im.crop((x0, y0, max(x1, x0 + 1), max(y1, y0 + 1))), dtype=np.float32)
    mean = region.reshape(-1, 3).mean(axis=0)
    return max(options, key=lambda c: float(np.linalg.norm(np.array(c, dtype=np.float32) - mean)))


def comp_centered(src: Image.Image, text: str, font: Path) -> Image.Image:
    """Composition 3: AI background, vignette, centred text over an accent bar."""
    im = vignette(punch(cover(src), 1.15, 1.25), 0.7)
    lines, f = fit_text(text, font, int(SIZE[0] * 0.86), int(SIZE[1] * 0.5))
    block_w = int(max(f.getlength(ln) for ln in lines))
    block_h = int(f.size * 1.02 * len(lines))
    x = (SIZE[0] - block_w) // 2
    y = int(SIZE[1] * 0.92) - block_h - 28
    shade = Image.new("L", SIZE, 0)
    ImageDraw.Draw(shade).rectangle([0, y - 40, SIZE[0], SIZE[1]], fill=150)
    im.paste(Image.new("RGB", SIZE, (0, 0, 0)), (0, 0), shade.filter(ImageFilter.GaussianBlur(40)))
    draw_text(im, lines, f, x, y, [(255, 255, 255)], align="center")
    ImageDraw.Draw(im).rectangle([x, y + block_h + 8, x + block_w, y + block_h + 22], fill=ACCENT)
    return im
