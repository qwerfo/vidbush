"""The graphics test reel: every layout in every presentation, over light, dark and busy pictures, with short,
typical and very long content, as frames and contact sheets.

    python -m vidbush.mg.reel --out DIR [--only chart,route_map] [--pres panel] [--jobs 2] [--bench]

Every case goes through the motion stage's own code (layouts/stage.render_shot_layouts): cues from words,
placement from the picture, drops and the fall back to full frame. Only the clip writer is replaced by one that
draws a few chosen moments, so what the reel shows is what a film would show, a dropped graphic included (its
tile says DROPPED and why). Pictures and pages are drawn here; nothing is downloaded and nothing is paid.
"""
from __future__ import annotations

import argparse
import inspect
import json
import pickle
import statistics
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw

from ..models import (PANEL_LAYOUT_KINDS, Candidate, LayoutElement, LayoutKind, LayoutSpec, Narration, Shot, ShotList,
                      Word)
from .textdraw import font, texture

GROUNDS = ("light", "dark", "busy")
LENGTHS = ("short", "typical", "long")
PANEL_PRES = ("full", "panel", "full_then_dock", "panel_then_expand")
WORD_S = 0.34  # seconds per narration word
TAIL_S = 4.0  # the shot runs this long after its last word

# kind -> length -> (title, narration, [(role, text, anchor, picture key, stage)])
PASSAGE = {
    "short": "four hundred men",
    "typical": "the harbour wall gave way shortly before midnight and the lower town was under water",
    "long": "the harbour wall gave way shortly before midnight and the lower town was under water within the hour "
            "so that by morning more than two thousand people had left their homes and were sheltering in the "
            "churches on the hill",
}
CASES: dict[str, dict[str, tuple[str, str, list[tuple]]]] = {
    "number_over_footage": {
        "short": ("", "it took 29 people", [("background", "", "", "ground"), ("number", "29 people", "29 people")]),
        "typical": ("", "the bridge cost 77 million dollars before a single car crossed it", [
            ("background", "", "", "ground"), ("number", "$77 million", "77 million dollars"),
            ("label", "before a single car crossed", "before a single car crossed")]),
        "long": ("", "they moved 1,250,000 cubic metres of rock and earth every year for eleven years without one "
                     "working crane on the northern side of the valley", [
            ("background", "", "", "ground"),
            ("number", "1,250,000 cubic metres of rock and earth every year", "1,250,000 cubic metres"),
            ("label", "for eleven years without one working crane on the northern side of the valley",
             "eleven years without one working crane")]),
    },
    "split_comparison": {
        "short": ("", "before the flood and after", [("left", "Before", "before", "ground"),
                                                       ("right", "After", "after", "busy")]),
        "typical": ("", "the old harbour in 1902 against the new container port", [
            ("left", "The old harbour, 1902", "old harbour in 1902", "dark"),
            ("right", "The container port", "container port", "light")]),
        "long": ("", "the Saint Lawrence river ice breaking station stood where the international telecommunications "
                     "headquarters stands", [
            ("left", "Saint Lawrence river ice breaking station and lighthouse keepers' quarters",
             "Saint Lawrence river ice breaking station", "busy"),
            ("right", "International telecommunications headquarters building", "international telecommunications",
             "light")]),
    },
    "name_card": {
        "short": ("", "her name was Ada Lin", [("portrait", "", "", "portrait"), ("name", "Ada Lin", "Ada Lin")]),
        "typical": ("", "the engineer was Margaret Holloway chief surveyor of the line", [
            ("portrait", "", "", "portrait"), ("name", "Margaret Holloway", "Margaret Holloway"),
            ("role", "Chief surveyor", "chief surveyor")]),
        "long": ("", "Wilhelmina Featherstonehaugh Montgomery was the first deputy commissioner for inland waterways "
                     "and harbour defences", [
            ("portrait", "", "", "portrait"),
            ("name", "Wilhelmina Featherstonehaugh Montgomery", "Wilhelmina Featherstonehaugh Montgomery"),
            ("role", "First deputy commissioner for inland waterways and harbour defences",
             "first deputy commissioner for inland waterways")]),
    },
    "list_slideshow": {
        "short": ("", "salt and iron", [("item", "Salt", "salt", "light"), ("item", "Iron", "iron", "dark")]),
        "typical": ("", "they carried tea and then copper and then raw silk", [
            ("item", "Tea", "tea", "light"), ("item", "Copper", "copper", "dark"),
            ("item", "Raw silk", "raw silk", "busy")]),
        "long": ("", "first hand cut limestone blocks then reinforced concrete then galvanised corrugated iron then "
                     "prefabricated steel then laminated timber", [
            ("item", "Hand cut limestone blocks from the northern quarry", "hand cut limestone", "light"),
            ("item", "Reinforced concrete", "reinforced concrete", "dark"),
            ("item", "Galvanised corrugated iron sheeting", "galvanised corrugated iron", "busy"),
            ("item", "Prefabricated steel", "prefabricated steel", "light"),
            ("item", "Laminated timber", "laminated timber", "dark")]),
    },
    "date_title": {
        "short": ("", "in 1914 it began", [("background", "", "", "ground"), ("date", "1914", "1914")]),
        "typical": ("", "by November 1918 the guns were silent", [
            ("background", "", "", "ground"), ("date", "November 1918", "November 1918"),
            ("label", "The guns fall silent", "guns were silent")]),
        "long": ("", "it was the morning of Wednesday 27 September 1922 and the provisional harbour government had "
                     "resigned for the third time", [
            ("background", "", "", "ground"),
            ("date", "Wednesday 27 September 1922", "Wednesday 27 September 1922"),
            ("label", "The provisional harbour government resigns for the third time in eleven weeks",
             "provisional harbour government had resigned")]),
    },
    "size_grid": {
        "short": ("", "one crate fills four of those crates", [
            ("one", "1 crate", "one crate"), ("many", "4 crates", "four")]),
        "typical": ("", "blow its box up and you would need nine of those boxes", [
            ("one", "1 box", "box"), ("many", "9 boxes", "nine")]),
        "long": ("", "a container ship needs twenty four of those refrigerated containers for one container of fruit", [
            ("one", "1 container", "container"),
            ("many", "24 containers", "twenty four")]),
    },
    "equals_card": {
        "short": ("", "one ton equals ten men", [("left", "1 ton", "one ton"), ("right", "10 men", "ten men")]),
        "typical": ("", "one barge carries as much as sixty trucks", [
            ("left", "1 barge", "one barge"), ("right", "60 trucks", "sixty trucks")]),
        "long": ("", "a single transcontinental freight train replaces three hundred and forty articulated lorries", [
            ("left", "1 transcontinental freight train", "single transcontinental freight train"),
            ("right", "340 articulated lorries", "three hundred and forty articulated lorries")]),
    },
    "chart": {
        "short": ("", "coal fell while wind rose", [("bar", "Coal: 12%", "coal"), ("bar", "Wind: 41%", "wind")]),
        "typical": ("Men under arms", "France had 239000 men and Britain 158000 while Belgium had only 43000", [
            ("bar", "France: 239000 men", "France"), ("bar", "Britain: 158000 men", "Britain"),
            ("bar", "Belgium: 43000 men", "Belgium", None, 2)]),
        "long": ("Average yearly change in household spending by region", "the north eastern counties lost 14 while "
                 "the capital gained 9 and the western islands lost 3 and the southern river towns gained 27 and the "
                 "central highlands gained 6", [
            ("bar", "North eastern counties: -14%", "north eastern counties"),
            ("bar", "Capital: 9%", "capital"), ("bar", "Western islands: -3%", "western islands"),
            ("bar", "Southern river towns: 27%", "southern river towns"),
            ("bar", "Central highlands and lakes: 6%", "central highlands", None, 2)]),
    },
    "line_chart": {
        "short": ("", "in 1990 and then 2020", [("point", "1990: 5", "1990"), ("point", "2020: 9", "2020")]),
        "typical": ("Price of a barrel", "it was 20 dollars in 1998 then 140 in 2008 then 44 in 2009 and 110 in 2011", [
            ("point", "1998: $20", "1998"), ("point", "2008: $140", "2008"), ("point", "2009: $44", "2009"),
            ("point", "2011: $110", "2011", None, 2)]),
        "long": ("Passengers carried each year on the northern line", "from 1890 to 1900 to 1910 to 1920 to 1930 to "
                 "1940 to 1950 the line grew", [
            ("point", "1890: 125000", "1890"), ("point", "1900: 480000", "1900"), ("point", "1910: 1250000", "1910"),
            ("point", "1920: 990000", "1920"), ("point", "1930: 2150000", "1930"),
            ("point", "1940: 1875000", "1940"), ("point", "1950: 3400000", "1950", None, 2)]),
    },
    "table": {
        "short": ("", "gold is 79 and iron is 26", [("row", "Gold | 79", "gold"), ("row", "Iron | 26", "iron")]),
        "typical": ("The three ships", "the Aurora carried 212 the Meridian 1480 and the Halcyon 96", [
            ("header", "Ship | Crew | Lost", ""), ("row", "Aurora | 212 | 9", "Aurora"),
            ("row", "Meridian | 1,480 | 310", "Meridian"), ("row", "Halcyon | 96 | 0", "Halcyon", None, 2)]),
        "long": ("Cargo landed at the northern harbours", "the port of Kristiansand landed timber while Saint "
                 "Petersburg landed machinery then Aberdeen landed herring and Rotterdam landed refrigerated goods "
                 "then Gothenburg landed ball bearings", [
            ("header", "Harbour | Main cargo | Tonnes", ""),
            ("row", "Kristiansand | Sawn timber and wood pulp | 1,204,000", "Kristiansand"),
            ("row", "Saint Petersburg | Agricultural machinery | 880,500", "Saint Petersburg"),
            ("row", "Aberdeen | Herring | 96,000", "Aberdeen"),
            ("row", "Rotterdam | Refrigerated goods | 2,310,000", "Rotterdam"),
            ("row", "Gothenburg | Ball bearings and engine parts | 415,250", "Gothenburg", None, 2)]),
    },
    "timeline": {
        "short": ("", "founded in 1901 and closed in 1975", [("event", "1901: Founded", "1901"),
                                                               ("event", "1975: Closed", "1975")]),
        "typical": ("The line to the coast", "surveyed in 1883 then opened in 1891 and electrified in 1934", [
            ("event", "1883: Surveyed", "1883"), ("event", "1891: Opened", "1891"),
            ("event", "1934: Electrified", "1934", None, 2)]),
        "long": ("How the harbour was lost and rebuilt", "in March 1902 the dock workers walked out and in 1905 the "
                 "board collapsed then in 1911 came the breakwater and in 1912 the storm and in 1913 the rebuilding "
                 "and by 1948 it was nationalised", [
            ("event", "March 1902: Dock workers walk out", "March 1902"), ("event", "1905: Harbour board collapses", "1905"),
            ("event", "1911: New breakwater finished", "1911"), ("event", "1912: The great storm", "1912"),
            ("event", "1913: Rebuilding begins", "1913"),
            ("event", "1948: Nationalised with the railways", "1948", None, 2)]),
    },
    "route_map": {
        "short": ("", "it began in Reykjavik", [("place", "Reykjavik", "Reykjavik")]),
        "typical": ("", "from Calais the train ran to Marseille in a single night", [
            ("place", "Calais", "Calais"), ("place", "Marseille", "Marseille"),
            ("route", "Calais to Marseille by rail", "the train ran")]),
        "long": ("", "they left Santa Monica for San Bernardino then Barstow and Needles and at last Kingman", [
            ("place", "Santa Monica", "Santa Monica"), ("place", "San Bernardino", "San Bernardino"),
            ("place", "Barstow", "Barstow"), ("place", "Needles", "Needles"),
            ("place", "Kingman", "Kingman", None, 2),
            ("route", "San Bernardino to Needles by rail", "then Barstow")]),
    },
    "document_focus": {
        k: ("", f"the paper reported that {v}", [
            ("document", "", "", "page"), ("quote", v, v), ("source", "The Harbour Gazette, 4 March 1902", "")])
        for k, v in PASSAGE.items()},
    "document_period": {
        k: ("", "it was the winter of the great flood and nobody slept", [
            ("document", "", "", page), ("source", src, "")])
        for k, page, src in (("short", "page", ""), ("typical", "letter", "Letter to the harbour board, 1902"),
                             ("long", "page", "The Harbour Gazette and Northern Shipping Intelligencer, 4 March 1902"))},
    "document_subject": {
        "short": ("", "the letter names 212 sailors", [("document", "", "", "letter"), ("mark", "212 sailors", "212 sailors")]),
        "typical": ("", "it is dated 9 March 1902 and it asks for new timbers and it is signed Edwin Marsh", [
            ("document", "", "", "letter"), ("mark", "9 March 1902", "9 March 1902"),
            ("mark", "new timbers", "new timbers"), ("mark", "signature Edwin Marsh", "Edwin Marsh"),
            ("source", "Letter to the harbour board", "")]),
        "long": ("", "it is dated 9 March 1902 and it says the north pier can not stand another winter without new "
                     "timbers and it names 212 sailors and it is signed Edwin Marsh", [
            ("document", "", "", "letter"), ("mark", "9 March 1902", "9 March 1902"),
            ("mark", "the north pier can not stand another winter without new timbers",
             "the north pier can not stand another winter without new timbers"),
            ("mark", "212 sailors", "212 sailors"), ("mark", "signature Edwin Marsh", "Edwin Marsh"),
            ("source", "Letter to the harbour board", "")]),
    },
}
KIND_OF = {"line_chart": "chart", "document_period": "document_focus", "document_subject": "document_focus"}
PURPOSE = {"document_focus": "evidence", "document_period": "period", "document_subject": "subject"}


# ---------------------------------------------------------------- test pictures

def _scene(kind: str, w: int = 1920, h: int = 1080) -> np.ndarray:
    """A plain landscape with one clear subject: light (snow and pale sky) or dark (night harbour)."""
    rng = np.random.default_rng(4)
    top, low, land = (((214, 226, 236), (244, 240, 230), (226, 230, 232)) if kind == "light"
                      else ((14, 20, 34), (38, 48, 66), (16, 18, 22)))
    u = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    img = np.repeat(np.array(top, np.float32) * (1 - u) + np.array(low, np.float32) * u, w, axis=1)
    hz = int(h * 0.62)
    img[hz:] = np.array(land, np.float32)
    img *= 1 + 0.05 * texture(w, h, 3, 4.0)[..., None]
    img = np.clip(img + rng.normal(0, 2, (h, w, 1)), 0, 255).astype(np.uint8)
    body, roof = ((92, 60, 48), (52, 46, 48)) if kind == "light" else ((206, 160, 84), (90, 70, 50))
    x, y = int(w * 0.62), int(h * 0.42)  # the subject: a house, right of centre
    cv2.rectangle(img, (x, y), (x + 250, y + 240), body, -1, cv2.LINE_AA)
    cv2.fillPoly(img, [np.array([[x - 30, y], [x + 125, y - 120], [x + 280, y]])], roof, cv2.LINE_AA)
    return img


def _crowd(w: int = 1920, h: int = 1080) -> np.ndarray:
    """A busy street: hundreds of small shapes edge to edge and a painted shop sign (burned in text)."""
    rng = np.random.default_rng(9)
    img = np.full((h, w, 3), (120, 108, 92), np.uint8)
    for _ in range(1500):
        x, y, s = int(rng.integers(0, w)), int(rng.integers(0, h)), int(rng.integers(14, 70))
        col = tuple(int(v) for v in rng.integers(20, 235, 3))
        if rng.random() < 0.5:
            cv2.rectangle(img, (x, y), (x + s, y + int(s * 1.7)), col, -1, cv2.LINE_AA)
        else:
            cv2.circle(img, (x, y), s // 2, col, -1, cv2.LINE_AA)
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    d.rectangle((120, 90, 800, 230), fill=(236, 226, 200))
    d.text((150, 110), "HARBOUR STORES", font=font("Bold", 74), fill=(40, 30, 26))
    return np.asarray(im)


def _portrait() -> Image.Image:
    im = Image.fromarray(_scene("dark", 900, 1200))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 900, 1200), fill=(92, 98, 104))
    d.ellipse((180, 760, 720, 1500), fill=(38, 42, 52))
    d.ellipse((310, 300, 590, 700), fill=(214, 178, 150))
    d.pieslice((290, 250, 610, 640), 180, 360, fill=(58, 42, 34))
    return im


FILL = ("Notice is given to all masters of vessels that the inner basin will be closed to traffic until the repairs "
        "ordered by the board have been carried out and approved. The price of coal rose again this week and the "
        "bakers of the upper town have asked for an inquiry. A concert in aid of the lifeboat fund was well attended "
        "and raised a handsome sum. The mail steamer is expected on Thursday if the weather allows. ").split()


def _wrap(words: list[str], f: Any, width: float) -> list[str]:
    out, cur = [], ""
    for w in words:
        if cur and f.getlength(f"{cur} {w}") > width:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return out + [cur]


def _newspaper(size: tuple[int, int] = (1350, 1800)) -> Image.Image:
    """A front page in three columns; the story in the middle one carries PASSAGE['long'] and 'four hundred men'."""
    W, H = size
    im = Image.fromarray(np.clip(np.array((228, 218, 194), np.float32)
                                 * (1 + 0.05 * texture(W, H, 8, 5.0)[..., None]), 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    ink = (38, 32, 28)
    d.text((W / 2, 98), "THE HARBOUR GAZETTE", font=font("Black", 93), fill=ink, anchor="mm")
    d.text((W / 2, 174), "TUESDAY, 4 MARCH 1902", font=font("Medium", 26), fill=ink, anchor="mm")
    d.line((68, 204, W - 68, 204), fill=ink, width=4)
    d.text((W / 2, 262), "FLOOD IN THE LOWER TOWN", font=font("Bold", 69), fill=ink, anchor="mm")
    f = font("Medium", 21)
    col, gap = (W - 136 - 2 * 34) / 3, 34
    story = (FILL[:46] + ("Last night " + PASSAGE["long"] + ". Some four hundred men worked with sandbags until dawn.")
             .split() + FILL * 3)
    for c, words in enumerate((FILL[20:] + FILL * 4, story, FILL[33:] + FILL * 4)):
        x, y = 68 + c * (col + gap), 338
        for line in _wrap(words, f, col):
            if y > H - 82:
                break
            d.text((x, y), line, font=f, fill=ink)
            y += 28
    return im


def _letter() -> Image.Image:
    im = Image.new("RGB", (1500, 1950), (240, 234, 220))
    d = ImageDraw.Draw(im)
    f, ink = font("Regular", 36), (34, 34, 44)
    lines = ["Harbour Master's Office", "9 March 1902", "", "To the members of the board,", "",
             "I must report that the north pier can not stand another", "winter without new timbers. The sea has opened "
             "the footings", "along forty yards of the outer face, and on Sunday last", "212 sailors were kept aboard "
             "because no boat could land.", "", "I ask that the work be ordered before the autumn gales.", "",
             "Your obedient servant,", "", "", "", "Edwin Marsh", "Harbour Master"]
    for k, line in enumerate(lines):
        d.text((170, 200 + 74 * k), line, font=f, fill=ink)
    pts = np.array([(180 + 5 * i, 1330 + 34 * np.sin(i / 4.0) * np.cos(i / 11.0)) for i in range(70)])
    d.line([tuple(p) for p in pts], fill=(30, 40, 90), width=5)
    return im


def make_pictures(out: Path) -> dict[str, str]:
    """Paths of the reel's test pictures by key, drawn on first use."""
    out.mkdir(parents=True, exist_ok=True)
    make = {"light": lambda: Image.fromarray(_scene("light")), "dark": lambda: Image.fromarray(_scene("dark")),
            "busy": lambda: Image.fromarray(_crowd()), "portrait": _portrait, "page": _newspaper, "letter": _letter}
    paths = {}
    for key, fn in make.items():
        p = out / f"{key}.png"
        if not p.exists():
            fn().save(p)
        paths[key] = str(p)
    return paths


# ---------------------------------------------------------------- one case

def presentations(case: str) -> tuple[str, ...]:
    return PANEL_PRES if LayoutKind(KIND_OF.get(case, case)) in PANEL_LAYOUT_KINDS else ("full",)


def build_shot(case: str, pres: str, length: str, ground: str, pics: dict[str, str]) -> tuple[Shot, Narration]:
    title, said, rows = CASES[case][length]
    toks = said.split()
    words = [Word(text=t, start=round(0.4 + i * WORD_S, 3), end=round(0.4 + i * WORD_S + WORD_S * 0.85, 3))
             for i, t in enumerate(toks)]
    els = []
    for row in rows:
        role, text, anchor, pic, stage = (*row, None, None, None)[:5]
        els.append(LayoutElement(role=role, text=text, anchor=anchor or "", stage=stage or 1,
                                 picture=pics[ground if pic == "ground" else pic] if pic else None))
    spec = LayoutSpec(kind=KIND_OF.get(case, case), title=title, elements=els, purpose=PURPOSE.get(case),
                      presentation=pres if presentations(case) != ("full",) else None)
    dur = round(max(words[-1].end + TAIL_S, 6.5), 2)
    own = Candidate(id="s_pic", source="wikimedia", local_path=pics[ground], width=1920, height=1080)
    shot = Shot(id="s", beat_id="b", start=0, end=dur, duration=dur, type="image", intent="reel", layout=spec,
                candidates=[own], selected="s_pic")
    return shot, Narration(audio_path="", duration=dur + 1, words=words)


def _ctx(nar: Narration, work: Path, width: int, height: int) -> Any:
    return SimpleNamespace(
        maybe_load=lambda key, model: nar if key == "narration" else None, brand=None, work=work,
        profile=SimpleNamespace(letterbox=SimpleNamespace(enabled=False, ratio=2.39),
                                captions=SimpleNamespace(enabled=True)),
        settings=SimpleNamespace(render=SimpleNamespace(width=width, height=height, fps=30)),
        log=SimpleNamespace(warn=lambda *a, **k: None, info=lambda *a, **k: None))


def moments(job: Any, plan: Any) -> list[tuple[str, float]]:
    """(name, clip seconds) worth looking at: mid build, around a size change, and complete."""
    live = sorted(c.appear for c in job.cues if c.appear < job.duration)
    last = live[-1] if live else 0.0
    done = min(job.duration - 0.45, max(max((c.word_end for c in job.cues if c.appear < job.duration), default=0),
                                        last) + 0.9)
    out = [("build", (live[len(live) // 2] if live else 0.0) + 0.3)]
    if plan is not None and plan.change_at < job.duration:
        out += [("before", max(0.5, plan.change_at - 0.05)), ("moving", plan.change_at + 0.4),
                ("after", min(job.duration - 0.45, plan.change_at + 1.0))]
    return out + [("complete", max(0.0, done))]


def run_case(case: str, pres: str, length: str, ground: str, pics: dict[str, str], out: Path, width: int, height: int,
             bench: int = 0) -> dict[str, Any]:
    """Draw one case; frames go to out/frames, the record (what happened, draw times) is returned."""
    from .layouts import comp_class, drift, placement, stage
    from .layouts.panel import PanelComp
    name = f"{case}__{pres}__{length}__{ground}"
    shot, nar = build_shot(case, pres, length, ground, pics)
    under = cv2.resize(_rgb(pics[ground]), (width, height), interpolation=cv2.INTER_AREA)
    rec: dict[str, Any] = {"case": case, "pres": pres, "length": length, "ground": ground, "name": name, "shown": "dropped",
                           "frames": {}, "dur": shot.duration}

    def keep(tag: str, t: float, frame: np.ndarray, start: float) -> None:
        if frame.shape[2] == 4:
            a = frame[..., 3:4].astype(np.float32) / 255
            frame = (frame[..., :3] + under * (1 - a)).clip(0, 255).astype(np.uint8)
        path = out / "frames" / f"{name}__{tag}.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(path), cv2.cvtColor(frame, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
        rec["frames"][tag] = [path.name, round(start + t, 2)]

    def sample(job: Any, plan: Any, clip: Path, make: Any, render: Any) -> float:
        t0 = time.perf_counter()
        comp = make()
        setup = time.perf_counter() - t0
        if job.missing:
            comp.close()
            return setup
        times = moments(job, plan)
        if bench:
            step = max(1, int(job.duration * job.fps) // bench)
            ms = []
            for i in range(0, int(job.duration * job.fps), step):
                t1 = time.perf_counter()
                render(comp, i)
                ms.append((time.perf_counter() - t1) * 1000)
            rec.update(setup_ms=round(setup * 1000, 1), frame_ms=round(statistics.mean(sorted(ms)[:-1] or ms), 2))
        else:
            for tag, t in times:
                keep(tag, t, render(comp, int(t * job.fps)), float(job.extra.get("_start", 0.0)))
        comp.close()
        clip.write_bytes(b"x")  # the stage checks that a clip was written
        rec["shown"] = "panel" if plan is not None else "full"
        if plan is not None:
            rec["position"] = plan.position
        return setup

    def full(job: Any, clip: Path, alpha: bool = False) -> float:
        return sample(job, None, clip, lambda: comp_class(job.spec.kind)(job, job.width, job.height, False),
                      lambda c, i: drift(c.render(i), i / job.fps, job.duration, job.house.drift))

    def panel(job: Any, plan: Any, clip: Path) -> float:
        cls = comp_class(job.spec.kind)
        return sample(job, plan, clip, lambda: PanelComp(job, lambda j, w, h, p: cls(j, w, h, p), plan),
                      lambda c, i: c.render(i))

    small = cv2.resize(under, (960, 540), interpolation=cv2.INTER_AREA)
    real = placement.analyse
    read = _READ.setdefault(pics[ground], real(small))  # the picture does not move: read once, not per case
    work = out / "work" / name
    clips = work / "mg"
    for old in clips.glob("layout_*") if clips.is_dir() else ():
        old.unlink()
    saved = stage.render_full, stage.render_panel, stage.underlying_frames
    stage.render_full, stage.render_panel = full, panel
    stage.underlying_frames = lambda *a, **k: [small]
    placement.analyse = lambda f, ocr=True: read
    try:
        stage.render_shot_layouts(ShotList(project_id="reel", duration=shot.duration, shots=[shot]),
                                  _ctx(nar, work, width, height))
    except Exception as e:  # noqa: BLE001  a crash is a finding: it goes on the sheet
        rec["shown"], rec["error"] = "CRASHED", f"{type(e).__name__}: {e}"
    finally:
        stage.render_full, stage.render_panel, stage.underlying_frames = saved
        placement.analyse = real
    rec["notes"] = list(shot.layout_notes)
    return rec


_READ: dict[str, Any] = {}


def keep_ocr(folder: Path) -> None:
    """Read each test page once and keep the lines on disk (minutes of OCR on a loaded laptop), for as long as the
    reading code is unchanged."""
    from ..util import stable_hash
    from .layouts import document as D
    code = stable_hash(*(inspect.getsource(f) for f in (D._ocr_cached.__wrapped__, D._dedupe, D._join_rows, _newspaper,
                                                        _letter)))
    real = D._ocr_cached

    @lru_cache(maxsize=None)
    def read(path: str, mtime: float) -> tuple:
        store = folder / f"{Path(path).stem}_{code}.pickle"
        if not store.exists():
            store.write_bytes(pickle.dumps(real(path, mtime)))
        return pickle.loads(store.read_bytes())
    D._ocr_cached = read


def _rgb(path: str) -> np.ndarray:
    return cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)


# ---------------------------------------------------------------- contact sheets

def tile(rec: dict[str, Any], tag: str, out: Path, w: int, label: str) -> np.ndarray:
    """One labelled frame of a case; a dropped or crashed case is a red tile with the reason."""
    h = round(w * 9 / 16)
    img = np.full((h + 26, w, 3), (24, 26, 30), np.uint8)
    got = rec["frames"].get(tag)
    if got:
        img[26:] = cv2.resize(_rgb(str(out / "frames" / got[0])), (w, h), interpolation=cv2.INTER_AREA)
        label += f"  {tag} {got[1]:.1f}s"
        if rec["shown"] != "panel" and rec["pres"] != "full":
            label += "  [went full frame]"
    elif rec["shown"] in ("dropped", "CRASHED"):
        img[26:] = (96, 26, 26)
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    d.text((6, 4), label, font=font("Medium", 15), fill=(235, 235, 235))
    if not got and rec["shown"] in ("dropped", "CRASHED"):
        why = rec.get("error") or next((n for n in rec["notes"] if "not shown" in n), "no reason recorded")
        for k, line in enumerate(_wrap(f"{rec['shown'].upper()}: {why}".split(), font("Medium", 18), w - 30)):
            d.text((15, 45 + 24 * k), line, font=font("Medium", 18), fill=(255, 235, 225))
    return np.asarray(im)


def grid(rows: list[list[np.ndarray]], path: Path, quality: int = 86) -> None:
    n = max(len(r) for r in rows)
    blank = np.zeros_like(rows[0][0])
    img = np.vstack([np.hstack(r + [blank] * (n - len(r))) for r in rows])
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])


def sheets(recs: list[dict[str, Any]], out: Path) -> list[Path]:
    """Per case and presentation: pictures by lengths when complete; per case: each presentation over time."""
    by = {(r["case"], r["pres"], r["length"], r["ground"]): r for r in recs}
    made = []
    for case in dict.fromkeys(r["case"] for r in recs):
        press = [p for p in presentations(case) if any(k[:2] == (case, p) for k in by)]
        for p in press:
            rows = [[tile(by[case, p, ln, g], "complete", out, 528, f"{case} {p} {ln} {g}")
                     for ln in LENGTHS if (case, p, ln, g) in by] for g in GROUNDS]
            rows = [r for r in rows if r]
            made.append(out / "sheets" / f"{case}__{p}.jpg")
            grid(rows, made[-1])
        tags = ("build", "before", "moving", "after", "complete")
        rows = [[tile(r, tg, out, 380, f"{p} {r['ground']}") for tg in tags if tg in r["frames"]]
                for p in press if (r := next((by.get((case, p, "typical", g)) for g in ("dark", "light", "busy")
                                              if by.get((case, p, "typical", g))
                                              and by[case, p, "typical", g]["frames"]), None))]
        rows = [r for r in rows if r]
        if rows:
            made.append(out / "sheets" / f"{case}__motion.jpg")
            grid(rows, made[-1])
    return made


# ---------------------------------------------------------------- command

def cases(only: Optional[list[str]], pres: Optional[list[str]], lengths: list[str], grounds: list[str]) -> list[tuple]:
    return [(c, p, ln, g) for c in CASES if not only or c in only or KIND_OF.get(c) in only
            for p in presentations(c) if not pres or p in pres for ln in lengths for g in grounds]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="", help="cases or layout kinds, comma separated")
    ap.add_argument("--pres", default="", help="presentations, comma separated")
    ap.add_argument("--lengths", default=",".join(LENGTHS))
    ap.add_argument("--grounds", default=",".join(GROUNDS))
    ap.add_argument("--height", type=int, default=720, help="output height; type floors scale with it")
    ap.add_argument("--jobs", type=int, default=2, help="processes")
    ap.add_argument("--bench", action="store_true", help="measure draw time instead (1080p, typical, dark, one process)")
    ap.add_argument("--shard", default="", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    out = Path(a.out)
    split = lambda s: [x for x in s.split(",") if x]  # noqa: E731
    if a.bench:
        a.height, a.jobs, a.lengths, a.grounds = 1080, 1, "typical", "dark"
    todo = cases(split(a.only), split(a.pres), split(a.lengths), split(a.grounds))
    pics = make_pictures(out.parent / "pictures")  # shared by neighbouring reels: drawing and reading them takes minutes
    keep_ocr(out.parent / "pictures")
    if a.shard or a.jobs <= 1:
        k, n = (int(v) for v in a.shard.split("/")) if a.shard else (0, 1)
        recs = [run_case(*c, pics, out, a.height * 16 // 9, a.height, 12 if a.bench else 0) for c in todo[k::n]]
        (out / f"records_{k}.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")
        if a.shard:
            return 0
        parts = 1
    else:
        from .layouts.document import ocr_lines
        for key in ("page", "letter"):  # before the shards start, so each page is read once
            ocr_lines(pics[key])
        args = [sys.executable, "-m", "vidbush.mg.reel", *(argv if argv is not None else sys.argv[1:])]
        procs = [subprocess.Popen(args + ["--shard", f"{k}/{a.jobs}"]) for k in range(a.jobs)]
        if any([p.wait() for p in procs]):
            return 1
        parts = a.jobs
    recs = [r for k in range(parts) for r in json.loads((out / f"records_{k}.json").read_text(encoding="utf-8"))]
    recs.sort(key=lambda r: todo.index((r["case"], r["pres"], r["length"], r["ground"])))
    (out / "records.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")
    if a.bench:
        for r in recs:
            print(f"{r['case']:20} {r['pres']:18} setup {r.get('setup_ms', 0):8.1f} ms  frame {r.get('frame_ms', 0):7.2f} ms"
                  f"  {r['shown']}")
        return 0
    made = sheets(recs, out)
    bad = [r for r in recs if r["shown"] in ("dropped", "CRASHED")]
    print(f"{len(recs)} cases, {len(bad)} not shown, {len(made)} sheets in {out / 'sheets'}")
    for r in bad:
        print(f"  {r['shown']} {r['name']}: {r.get('error') or next((n for n in r['notes'] if 'not shown' in n), '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
