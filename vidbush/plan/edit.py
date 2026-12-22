"""Part 3 of the clause-first planner: describe the pool once, then pick by comparison, one call per scene.

Every asset in a scene's pool has a description record (vidbush/judge/describe.py): what is visible, and
apart from it what sourcing knows. The picker seat sees the scene's clauses, the records and one numbered
image per asset, and for each clause picks an asset and the time to play from, or says nothing fits and
what to search for. Code then checks only what can be checked: Adam's AI rulings (no AI still for a named
real person or a document; none in the opening 15 s; at most two in a row; each at most 4 s), no
accidental repeat of an asset (at most two shots in a row, never again within 60 s), that the picked time range exists, that a named real thing is supported by the record, that a
document's quoted words were found on the page, and that a label comes from the record. Problems go back
to the model once, in plain words; what is still wrong is removed and the clause goes down the ladder
(vidbush/judge/ladder.py).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Optional

from .. import prompt_set
from ..judge import describe as DS
from ..judge import pick_prompts as PP
from ..models import Candidate, Narration, ShotList, SourceKind
from . import sheets as SH
from . import vocab as V
from .clauses import Clause

RETRIES = 1
PICK_KEYS = frozenset(PP.PICK_OUTPUT["picks"][0]) | {"reason"}
SEAT, FALLBACK_SEAT, TASK, STAGE = "picker", "vision", "plan_pick", "judge"
FRAME_POS = {"a": 0.2, "b": 0.5, "c": 0.8}  # keyframe letters of source/keyframes.py, kept for old replays
NO_AI_KINDS = ("person", "document")  # Adam: anonymous figures in a real event may be an AI illustration
SECOND_LOOK = True  # clauses left without a pick see the next page and the neighbours' unused assets once
MAX_ASSETS = 40  # assets per picker call (one image each): a larger pool is shortlisted before description
# by how many clause words its sourcing text shares, and the rest are logged; a cost and image-count cap
OPEN_LICENCE = re.compile(r"public domain|\bcc0\b|\bcc[- ]by\b(?!.*\bn[cd]\b)|creative commons|no known copyright",
                          re.I)
IDENTITY_FIELDS = ("title", "description", "page_url", "date", "text_in_frame", "ocr_text")
LABEL_FIELDS = IDENTITY_FIELDS
DOC_WORDS_FOUND = 0.7  # share of a passage's words that must be on the page
_STOP = set("the a an and or of to in on at for by with from as is was were be been his her their its this that "
            "these those it he she they we you i not no but so than then there here into over under".split())
_WORD = re.compile(r"[a-z0-9]+")


def is_ai(c: Candidate) -> bool:
    return c.source in (SourceKind.ai_image, SourceKind.ai_video)


def _usable(c: Candidate) -> bool:
    """Drop what the local prefilter rejected for physical or legal reasons, and mocks."""
    rr = (c.reject_reason or "").lower()
    if "mock" in c.flags or not c.local_path or not Path(c.local_path).exists():
        return False
    return not rejected(c)


rejected = DS.rejected  # the one definition lives with describe, which also skips them


def asset_key(c: Candidate) -> str:
    # a still is its source picture: the same file fetched for two shots lands in two folders (one Seppala
    # photo showed three times in 40 s); a video's windows of one source can be different pictures
    if c.media == "image" and c.url:
        return c.url.lower()
    return (c.local_path or c.url or c.id).lower()


def scene_pool(old: ShotList, lo: float, hi: float,
               extra: Optional[list[tuple[Candidate, float, float]]] = None) -> list[Candidate]:
    """Candidates found for any stored shot overlapping [lo, hi), plus extra (candidate, start, end) found
    for that stretch elsewhere; one per asset."""
    seen: set[str] = set()
    pool = []
    found = [(c, s.start, s.end) for s in old.shots for c in s.candidates] + list(extra or [])
    for c, a, b in found:
        if b <= lo or a >= hi:
            continue
        k = asset_key(c)
        if k in seen or not _usable(c):
            continue
        seen.add(k)
        pool.append(c)
    return pool


def shots_of(plans: list[dict], clauses: list[Clause]) -> list[dict]:
    """One entry per shot: head clause plan plus the clauses its holds cover."""
    out: list[dict] = []
    for p, c in zip(plans, clauses):
        if p["treatment"] == "hold" and out:
            out[-1]["clauses"].append(c)
        else:
            out.append({"plan": p, "clauses": [c]})
    return out


def needs_pick(plan: dict) -> bool:
    """A picture on screen beneath (or as) this shot is needed."""
    t = plan["treatment"]
    if t == "picture" or t in V.OVER_PICTURE_KINDS:
        return True
    return t in V.PRESENTED_KINDS and plan.get("presentation") in ("panel", "full_then_dock", "panel_then_expand")


def needs_document(plan: dict) -> bool:
    return plan["treatment"] == "document_focus"


def shot_seconds(shot: dict) -> float:
    return shot["clauses"][-1].end - shot["clauses"][0].start


def clause_row(shot: dict, narration: Narration) -> dict:
    p, cl = shot["plan"], shot["clauses"]
    lo, hi = cl[0].words[0], cl[-1].words[1]
    row = {"clause": cl[0].id, "at_s": round(cl[0].start, 1), "seconds": round(shot_seconds(shot), 2),
           "words": " ".join(w.text for w in narration.words[lo:hi + 1]),
           "subject": p.get("subject", ""), "treatment": p["treatment"], "needs_pick": needs_pick(p)}
    if p.get("setting"):
        row["setting"] = p["setting"]
    if needs_document(p):
        lay = p.get("layout") or {}
        row["needs_document_pick"] = True
        row["document_purpose"] = lay.get("purpose", "")
        row["passages"] = [e.get("text", "") for e in lay.get("elements", [])]
    for k in ("presentation", "real_thing", "medium", "grammar"):
        if p.get(k):
            row[k] = p[k]
    els = [{"element": k, "picture_subject": e.get("picture_subject", ""), "text": e.get("text", "")}
           for k, e in enumerate((p.get("layout") or {}).get("elements", [])) if e.get("picture_subject")]
    if els:
        row["element_pictures"] = els
    return row


# ---------------------------------------------------------------- record text checks


def words(s: str) -> list[str]:
    return _WORD.findall((s or "").lower())


def content_words(s: str) -> list[str]:
    return [w for w in words(s) if w not in _STOP and (len(w) > 2 or w.isdigit())]


def record_field(rec: dict, field: str) -> str:
    f = rec.get("source_facts", {})
    if field in ("text_in_frame",):
        return rec.get("visual", {}).get("text_in_frame", "")
    if field == "ocr_text":
        return rec.get("ocr_text", "")
    return str(f.get(field, ""))


def record_text(rec: dict, fields=IDENTITY_FIELDS) -> str:
    return " ".join(record_field(rec, f) for f in fields)


def _norm(s: str) -> str:
    return " ".join(words(s))


_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")
_TITLES = set("mr mrs ms dr sir lord lady president general gen captain capt colonel col lieutenant lt major admiral "
              "adm sergeant sgt private pvt king queen prince princess saint st governor gov senator sen judge "
              "father reverend rev commander cdr chief".split())


# words that name a kind of thing, not which one: 'Juneau Harbour' is told apart by Juneau, never by Harbour
KIND_WORDS = set("""port harbour harbor bay river lake sea ocean beach coast island mount mountain peak glacier valley
creek falls street road avenue square bridge station pier mole quay dock wharf fort castle palace tower church
cathedral capitol state city town village county district province region north south east west northern southern
eastern western upper lower old new great little national federal royal united ship destroyer boat steamer liner
ferry train locomotive plane aircraft airport airfield car truck parade float celebration ceremony festival
procession march meeting rally map atlas chart photo photograph portrait film footage newspaper headline page
front document letter treaty act law bill flag building house hall hotel school university hospital museum mine
camp base airbase barracks harbourside waterfront park monument statue memorial""".split())


def distinguishing(name: str) -> list[str]:
    """The words that tell this real thing from others of its kind: the proper nouns of its name that are not
    kind words ('Port of Dunkirk' -> dunkirk; 'Juneau Harbour' -> juneau; 'Statehood parade float' ->
    statehood), else all its capitalised words, else its content words. Digits never count: a date alone
    identifies nothing."""
    toks = [t for t in _TOKEN.findall(name or "") if not t[0].isdigit()]
    caps = [w for t in toks if t[0].isupper() for w in content_words(t) if w not in _STOP and not w.isdigit()]
    out = [w for w in caps if w not in KIND_WORDS] or caps
    if not out:
        words_ = [w for w in content_words(name) if not w.isdigit()]
        out = [w for w in words_ if w not in KIND_WORDS] or words_
    return list(dict.fromkeys(out))


def _person_named(text: str, name: str) -> Optional[str]:
    """A named person needs the name: the surname, and no other given name directly before it (one shared
    surname is not the person). None when the text names this person, else the problem."""
    toks = [t for t in _TOKEN.findall(name or "") if t[0].isupper() and t.lower() not in _TITLES]
    if not toks:
        return "the person has no name to check"
    sur = toks[-1].lower().split("'")[0]
    given = {t.lower() for t in toks[:-1]}
    found = False
    for m in re.finditer(r"([A-Za-z][A-Za-z.'\-]*)?\s*\b" + re.escape(sur) + r"\b", text or "", re.I):
        found = True
        before = (m.group(1) or "").rstrip(".").lower()
        if (m.group(1) or "")[:1].isupper() and given and before not in given and before not in _TITLES \
                and len(before) > 1 and before not in _STOP:
            return f"the record names {m.group(1)} {toks[-1]}, another person"
    return None if found else f"the record does not name {name}"


def identity_supported(rec: dict, real_thing: dict, quote: str, field: str) -> Optional[str]:
    """None when the picture's record supports the distinguishing proper nouns of the real thing the plan asked
    for, else the problem. The picker's quote must be in the record (any identity field: the field it names is
    a hint, not a test) and holds most of the distinguishing words; a named person needs the name. A date
    alone never passes. When the quote does not decide it, the record's own identity text may."""
    name = str(real_thing.get("name", "") or "")
    want = distinguishing(name)
    if not want:
        return "the real thing has no name to check"
    q = _norm(quote)
    whole = _norm(record_text(rec))
    texts = [quote] if q and q in whole else []
    texts.append(record_text(rec, ("title", "description", "text_in_frame", "ocr_text")))
    problem = "the identity words are not in the record" if not texts[:-1] else ""
    for t in texts:
        if real_thing.get("kind") == "person":
            why = _person_named(t, name)
            if why is None:
                return None
            problem = why
            continue
        have = set(content_words(t))
        hit = sum(w in have for w in want)
        if hit and hit * 2 >= len(want):
            return None
        problem = problem or f"the identity words do not name {name or 'the real thing'}"
    return problem


def quote_card(pool: list[Candidate], recs: dict[str, dict], n: Any, quote: str) -> Optional[int]:
    """The card number whose record holds the picker's quote when the card it numbered does not (the picker
    writes card 17 for card 22): the one other card holding it, else None."""
    q = _norm(quote)
    c = _cand_at(pool, n)
    if len(q.split()) < 3 or c is None or q in _norm(record_text(recs.get(c.id, {}))):
        return None
    hits = [i for i, o in enumerate(pool, 1) if q in _norm(record_text(recs.get(o.id, {})))]
    return hits[0] if len(hits) == 1 else None


def passages_found(rec: dict, passages: list[str]) -> list[bool]:
    """Per passage: are DOC_WORDS_FOUND of its words on the page (local text reader or visible text)?"""
    page = set(content_words(rec.get("ocr_text", "") + " " + rec.get("visual", {}).get("text_in_frame", "")))
    out = []
    for p in passages:
        w = content_words(p)
        out.append(bool(w) and sum(x in page for x in w) / len(w) >= DOC_WORDS_FOUND)
    return out


def label_supported(rec: dict, label: str) -> bool:
    """Every content word of the label is in the record's facts or visible text."""
    lw = content_words(label)
    have = set(content_words(record_text(rec, LABEL_FIELDS)))
    return bool(lw) and all(w in have for w in lw)


def open_licence(c: Candidate) -> bool:
    return bool(OPEN_LICENCE.search(c.licence or "")) and "nc_nd" not in c.flags


# ---------------------------------------------------------------- pool for the prompt


def shortlist(pool: list[Candidate], recs: dict[str, dict], rows: list[dict],
              limit: int = MAX_ASSETS) -> tuple[list[Candidate], list[Candidate]]:
    """At most limit assets: ranked by how many clause words their record shares (a cap the image count
    of one call needs, not a judgement of quality); returns (kept, dropped) keeping pool order."""
    if len(pool) <= limit:
        return pool, []
    want, proper = set(), set()
    for r in rows:
        want |= set(content_words(r.get("subject", "") + " " + r.get("words", "") + " "
                                  + str((r.get("real_thing") or {}).get("name", ""))))
        proper |= set(distinguishing(str((r.get("real_thing") or {}).get("name", "") or "")))
        toks = _TOKEN.findall(r.get("words", ""))  # names spoken in the clause (a sentence's first word is not one)
        proper |= {w for t in toks[1:] if t[0].isupper() for w in content_words(t)} - KIND_WORDS - _STOP
    proper.discard("")

    def score(c: Candidate) -> tuple[int, int]:
        rec = recs.get(c.id)
        if rec is None:  # before description: what sourcing knows
            f = DS.source_facts(c)
            txt = " ".join(str(f.get(k, "")) for k in ("title", "description", "query", "page_url"))
            title = str(f.get("title", ""))
        else:
            txt = record_text(rec) + " " + rec.get("visual", {}).get("shows", "")
            title = record_field(rec, "title")
        # a short exact title naming the thing beats a long caption sharing many words (fable eyes, cause A)
        return len(proper & set(content_words(title))), len(want & set(content_words(txt)))

    ranked = sorted(pool, key=score, reverse=True)
    keep = {c.id for c in ranked[:limit]}
    return [c for c in pool if c.id in keep], [c for c in pool if c.id not in keep]


def cut_words(s: str, n: int) -> str:
    """At most n characters, cut at a word boundary (a word cut in half reads as another word)."""
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " ..."


def prompt_record(n: int, c: Candidate, rec: dict, used_before: dict[str, str]) -> dict:
    vis = rec.get("visual", {})
    sf = rec.get("source_facts", {})
    # the source's own title first: it names the ship, the year or the event, and it can reverse fitness (a
    # feature film, a broadcast) where the description of the frames cannot (fable eyes: 39 of 50 assets)
    e: dict[str, Any] = {"n": n, "title": cut_words(sf.get("title") or c.title, 200), "media": c.media,
                         "ai": is_ai(c), "open_licence": open_licence(c),
                         "shows": vis.get("shows", ""), "people": vis.get("people", {}),
                         "place": vis.get("place", ""), "period": vis.get("period", ""), "look": vis.get("look", "")}
    if vis.get("text_in_frame"):
        e["text_in_frame"] = vis["text_in_frame"][:400]
    if rec.get("ocr_text"):
        e["ocr_text"] = rec["ocr_text"][:600]
    if vis.get("quality"):
        e["quality"] = vis["quality"]
    if c.media == "video":
        e["clip"] = [round(c.in_point, 2), round(c.out_point, 2)]
        e["frame_times"] = [f["t"] for f in rec.get("frames", [])]
        e["usable"] = vis.get("usable", [])
    e["facts"] = {k: (cut_words(v, 300) if isinstance(v, str) else v) for k, v in sf.items()
                  if k in ("source", "date", "description", "page_url", "licence", "size")}
    if asset_key(c) in used_before:
        e["used_earlier_at"] = used_before[asset_key(c)]
    return e


# ---------------------------------------------------------------- code checks


def _cand_at(pool: list[Candidate], n: Any) -> Optional[Candidate]:
    try:
        i = int(n)
    except (TypeError, ValueError):
        return None
    return pool[i - 1] if 1 <= i <= len(pool) else None


FRAME = (1920, 1080)  # the renderer judges a small still on the whole frame


def small_still(c: Candidate) -> bool:
    """A still the renderer cannot enlarge to cover the frame: it sits whole in a frame (the renderer's rule)."""
    if c.media == "video" or is_ai(c) or not c.width or not c.height:
        return False
    from ..render.segment import small_still as too_small
    return too_small(c.width, c.height, *FRAME)


def hold_limit(c: Candidate) -> float:
    """Seconds one picture may stay on screen: an AI still or a small still on its dark fill 4 s (a small
    still held 7 to 12 s on a slate was 50 s of viewer faults in v3), any other still HOLD_MAX_S."""
    return V.AI_HOLD_MAX_S if is_ai(c) or small_still(c) else V.HOLD_MAX_S


def _limit(c: Candidate) -> float:
    return hold_limit(c)


def time_problem(c: Candidate, rec: dict, start: Any, seconds: float) -> tuple[Optional[float], Optional[str]]:
    """(start, problem): a video needs start inside the clip with start plus the shot inside it too."""
    if c.media != "video":
        return None, None
    span = c.out_point - c.in_point
    need = seconds / V.VIDEO_SLOW_MAX  # the renderer slows a slightly short clip to fill its shot
    if span + 0.05 < need:
        return None, f"the clip is {span:.1f} s and the shot needs {seconds:.1f} s"
    seconds = min(seconds, span)
    try:
        t = float(start)
    except (TypeError, ValueError):
        ranges = rec.get("visual", {}).get("usable") or []
        t = ranges[0]["from"] if ranges else c.in_point
        t = min(t, c.out_point - seconds)  # a late usable range still leaves the shot inside the clip
    if t < c.in_point - 0.05 or t + seconds > c.out_point + 0.05:
        why = (f"start {t:.1f} s plus {seconds:.1f} s is outside the clip "
               f"({c.in_point:.1f} to {c.out_point:.1f} s)")
        if prompt_set.active() == "fable1":  # the range that works, so the picker need not do the sum
            why += f"; a start from {c.in_point:.1f} to {c.out_point - seconds:.1f} s fits"
        return None, why
    return round(max(c.in_point, t), 3), None


STAND_IN_REFUSED_LOOKS = ("document", "illustration")


def ai_allowed_at(start: float) -> bool:
    return start >= V.AI_OPENING_S - 1e-6


def ai_may_fill(s: dict, t0: float) -> bool:
    """The ladder could put an AI still on this clause (the run of two is decided later)."""
    rt = s["plan"].get("real_thing") or {}
    return (rt.get("kind") not in NO_AI_KINDS and not needs_document(s["plan"]) and ai_allowed_at(t0)
            and shot_seconds(s) <= V.AI_HOLD_MAX_S + 1e-6)


def alternate(p: dict, field: str, pool: list[Candidate], recs: dict[str, dict], seconds: float,
              taken: Any, still_max: float = V.HOLD_MAX_S, stand_in: bool = True) -> Optional[tuple[Candidate, Any]]:
    """The picker's fitting or loose asset for a clause, (candidate, start), when it is real, clean and plays
    long enough; taken(key) refuses an asset by key. Whether showing it repeats a picture too soon is decided
    on the final shot list (live.enforce_repeats and the fill), where every shot's time is known."""
    c = _cand_at(pool, p.get(field)) if p.get(field) is not None else None
    if c is None or is_ai(c) or DS.blocked(recs.get(c.id, {})) or taken(asset_key(c)):
        return None
    vis = recs.get(c.id, {}).get("visual", {})
    # a stand-in is a plain photograph or film: a page reads as the document the line names, a drawing
    # clashes with the archive around it, and a small picture sits tiny on its fill (night 3 viewer check)
    if stand_in and (vis.get("look") in STAND_IN_REFUSED_LOOKS or "low_resolution" in vis.get("quality", [])):
        return None
    t, why = time_problem(c, recs.get(c.id, {}), p.get(f"{field}_start"), seconds)
    top = still_max if still_max > V.HOLD_MAX_S else min(still_max, hold_limit(c))  # under a layout it is dimmed
    if why or (c.media != "video" and seconds > top + 1e-6):
        return None
    return c, (t if t is not None else "a")


def check(raw: Any, shots: list[dict], pool: list[Candidate], recs: dict[str, dict],
          used_before: dict[str, str], ai_tail: int,
          shown_end: Optional[dict[str, float]] = None) -> tuple[list[dict], list[str]]:
    """Normalised picks, one per shot in order, and plain-language problems. shown_end: asset key to the end
    time of its last showing before this scene (the 60 s repeat rule)."""
    errors: list[str] = []
    items = raw.get("picks") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return ([{"clause": s["clauses"][0].id, "pick": None, "_cand": None, "element_picks": [], "_doc": None}
                 for s in shots], ["The reply needs a picks list."])
    by = {str(i.get("clause")): i for i in items if isinstance(i, dict)}
    picks: list[dict] = []
    used: dict[str, str] = {}
    run = ai_tail
    prev_key, prev_secs, same_run = None, 0.0, 0
    last_end = dict(shown_end or {})

    def seen(key: str) -> Optional[str]:
        return used.get(key) or used_before.get(key)

    for s in shots:
        cid = s["clauses"][0].id
        t0 = s["clauses"][0].start
        got = by.get(cid) or {"clause": cid, "pick": None, "reason": "no answer for this clause"}
        # only the picker's own fields: fallbacks, overlay text and internal keys belong to the ladder and code
        p = {k: v for k, v in got.items() if k in PICK_KEYS}
        p["clause"] = cid
        dur = shot_seconds(s)
        rt = s["plan"].get("real_thing") or {}
        n = p.get("pick")
        moved = quote_card(pool, recs, n, str(p.get("identity") or "")) if n is not None else None
        if moved is not None:
            p["_moved"] = f"pick {n} read as {moved}: the quoted words are in card {moved}'s record"
            p["pick"] = n = moved
            p.pop("start", None)  # the time given was read off the other card
        cand = _cand_at(pool, n) if n is not None else None
        if n is not None and cand is None:
            errors.append(f"{cid}: pick {n} is not an asset number.")
            p["pick"] = None
        ai_here = False
        if cand is not None:
            rec = recs.get(cand.id, {})
            t, why = time_problem(cand, rec, p.get("start"), dur)
            if why:
                errors.append(f"{cid}: asset {n}: {why}; give a start inside the clip or pick another asset.")
                p["_time_bad"] = why  # kept as given, so resolve removes the pick if the retry repeats it
            else:
                p["start"] = t
                p["frame"] = t if t is not None else "a"  # emit reads the play-from point as frame
            if DS.blocked(rec):
                errors.append(f"{cid}: asset {n} has {', '.join(DS.blocked(rec))} in its record; never pick it.")
            key = asset_key(cand)
            adjacent = key == prev_key
            if seen(key) and not adjacent and not p.get("callback"):
                errors.append(f"{cid}: asset {n} is already used at {seen(key)}; pick another, or mark it a "
                              f"callback and say what changed.")
            elif not adjacent and key in last_end and t0 - last_end[key] < V.REPEAT_GAP_S:
                errors.append(f"{cid}: asset {n} was on screen {t0 - last_end[key]:.0f} s ago; an asset is never "
                              f"shown again within {V.REPEAT_GAP_S:g} s. Pick another.")
                p["_too_soon"] = True
            if adjacent and same_run + 1 > V.REPEAT_RUN_MAX:
                errors.append(f"{cid}: asset {n} would be its shot number {same_run + 1} in a row; one asset serves "
                              f"at most {V.REPEAT_RUN_MAX} shots in a row. Pick another.")
            on_screen = dur + (prev_secs if adjacent else 0.0)
            if on_screen > _limit(cand) + 1e-6:
                errors.append(f"{cid}: asset {n} would stay on screen {on_screen:.1f} s; the limit is "
                              f"{_limit(cand):g} s{' for an AI still' if is_ai(cand) else ''}. Use another picture.")
            if is_ai(cand):
                ai_here = True
                if rt.get("kind") in NO_AI_KINDS:
                    errors.append(f"{cid}: asset {n} is an AI still, never allowed for a real {rt['kind']} "
                                  f"({rt.get('name', '')}).")
                if not ai_allowed_at(t0):
                    errors.append(f"{cid}: asset {n} is an AI still in the first {V.AI_OPENING_S:g} s of the film; "
                                  f"never there.")
            elif rt.get("name"):
                why = identity_supported(rec, rt, str(p.get("identity") or ""), str(p.get("identity_field") or ""))
                if why:
                    errors.append(f"{cid}: asset {n} is not shown to be {rt['name']}: {why}. Copy the record "
                                  f"words that show it, or answer nothing fits.")
                    p["_unsupported"] = True
            if p.get("label") and (is_ai(cand) or not label_supported(rec, str(p["label"]))):
                errors.append(f"{cid}: label '{p['label']}' is not supported by asset {n}'s record; a label comes "
                              f"only from its title, description, date, page or visible text. Leave it empty.")
                p["_bad_label"] = True
            used.setdefault(key, cid)
            same_run = same_run + 1 if adjacent else 1
            prev_key, prev_secs = key, on_screen
            last_end[key] = s["clauses"][-1].end
        else:
            prev_key, prev_secs, same_run = None, 0.0, 0
            p["label"] = ""
        for field in ("fitting", "loose"):
            fc = _cand_at(pool, p.get(field)) if p.get(field) is not None else None
            if fc is not None and is_ai(fc):
                errors.append(f"{cid}: {field} {p.get(field)} is an AI still; {field} is always a real asset.")
        hold = str(p.get("hold") or "").strip().lower()
        p["hold"] = hold if hold in ("previous", "next") else ""
        doc_open = needs_document(s["plan"]) and p.get("document_pick") is None
        # loose is the last step of the ladder; whether an AI still can fill depends on the run around it,
        # known only after the ladder, so every open clause names one (night 3: a third AI in a row left black)
        if (p.get("pick") is None and p.get("fitting") is None and p.get("loose") is None
                and (needs_pick(s["plan"]) or doc_open)):
            errors.append(prompt_set.choose(
                f"{cid}: no pick, fitting, hold or loose, and no AI still may fill it; name the loose "
                f"real asset that best keeps the viewer in the story (its place, its people, its "
                f"subject), unless every asset would show the viewer something false.",
                # fable1: the old text claimed no AI still may fill, false for most clauses, and put loose
                # before AI; loose is the last resort (Adam's fill order)
                fable1=f"{cid}: no pick, fitting or loose is named for this clause. If a real asset fits its "
                       f"situation, name it in fitting. If none does, name in loose the real asset that best "
                       f"keeps the viewer in the story (its place, its people, its subject): it is shown only "
                       f"as the last resort, after a held neighbour and an AI still, and neither of those is "
                       f"certain. Leave both empty only if every asset would show the viewer something false."))
        if ai_here:
            run += 1
            if run > V.AI_RUN_MAX:
                errors.append(f"{cid}: this would be AI still number {run} in a row; at most {V.AI_RUN_MAX}. "
                              f"Answer nothing fits instead.")
        else:
            run = 0
        n_els = len((s["plan"].get("layout") or {}).get("elements", []))
        eps = []
        for ep in p.get("element_picks") or []:
            ec = _cand_at(pool, ep.get("pick")) if isinstance(ep, dict) else None
            try:
                k = int(ep.get("element", -1))
            except (TypeError, ValueError, AttributeError):
                k = -1
            if ec is None or not 0 <= k < n_els:
                if prompt_set.active() == "fable1":
                    if isinstance(ep, dict) and ep.get("pick") is None:
                        continue  # 'no asset for this element' is an answer, not a problem to send back
                    errors.append(f"{cid}: an element pick names no element of this layout or no asset "
                                  f"number; leave the entry out when no asset fits the element.")
                    continue
                errors.append(f"{cid}: element pick {ep} names no element of this layout or no asset.")
                continue
            if is_ai(ec) and (rt.get("kind") in NO_AI_KINDS or s["plan"]["treatment"] == "name_card"
                              or not ai_allowed_at(s["clauses"][0].start)):
                why = (f"the first {V.AI_OPENING_S:g} s of the film take no AI picture"
                       if not ai_allowed_at(s["clauses"][0].start) else
                       f"this layout shows a real {rt.get('kind') or 'person'}")
                errors.append(f"{cid}: element {k} cannot be an AI still: {why}.")
            if DS.blocked(recs.get(ec.id, {})):
                errors.append(f"{cid}: element {k} asset {ep.get('pick')} has a mark or subtitles; never pick it.")
            ek = asset_key(ec)
            if seen(ek) and seen(ek) != cid and not p.get("callback"):
                errors.append(f"{cid}: element {k} asset {ep.get('pick')} is already used at {seen(ek)}.")
            used.setdefault(ek, cid)
            et, ewhy = time_problem(ec, recs.get(ec.id, {}), ep.get("start"), dur)
            if ewhy:
                errors.append(f"{cid}: element {k} asset {ep.get('pick')}: {ewhy}.")
            eps.append({"element": k, "pick": int(ep["pick"]), "frame": et if et is not None else "a", "_cand": ec})
        p["element_picks"] = eps
        p["_doc"] = None
        if needs_document(s["plan"]) and p.get("document_pick") is not None:
            dc = _cand_at(pool, p.get("document_pick"))
            if dc is None or is_ai(dc):
                errors.append(f"{cid}: document_pick {p.get('document_pick')} must be a real asset, never AI.")
            elif seen(asset_key(dc)) and seen(asset_key(dc)) != cid and not p.get("callback"):
                errors.append(f"{cid}: document_pick {p.get('document_pick')} is already used at {seen(asset_key(dc))}.")
            else:
                lay = s["plan"].get("layout") or {}
                passages = [e.get("text", "") for e in lay.get("elements", [])] \
                    if lay.get("purpose") in V.MARKED_PURPOSES else []
                found = passages_found(recs.get(dc.id, {}), passages)
                p["passages_found"] = found
                if rt.get("name") and not passages and identity_supported(
                        recs.get(dc.id, {}), rt, str(p.get("identity") or ""), str(p.get("identity_field") or "")):
                    errors.append(f"{cid}: document_pick {p.get('document_pick')} is not shown to be "
                                  f"{rt['name']}; copy the record words that show it, or leave it null.")
                    p["_doc_unverified"] = True
                if passages and not all(found):
                    missing = [t for t, f in zip(passages, found) if not f]
                    errors.append(f"{cid}: document_pick {p.get('document_pick')}: the text reader did not find "
                                  f"{'; '.join(repr(m) for m in missing)} on that page, so it is not the document. "
                                  f"Leave document_pick null unless another page has those words.")
                    p["_doc_unverified"] = True
                used.setdefault(asset_key(dc), cid)
                p["_doc"] = dc
        p["_cand"] = cand
        picks.append(p)
    return picks, errors


def resolve(picks: list[dict], shots: list[dict], ai_tail: int, recs: dict[str, dict],
            used_before: Optional[dict[str, str]] = None, pool: Optional[list[Candidate]] = None) -> list[dict]:
    """Remove what is still illegal after the retry; the clause then goes down the ladder. Never adds content.
    The picker's fitting and loose assets become p['_fit'] and p['_loose'] ((candidate, start) or None)."""
    run = ai_tail
    used = dict(used_before or {})
    prev_key, prev_secs, same_run = None, 0.0, 0

    def drop(p: dict, why: str) -> None:
        p["resolved"] = (p.get("resolved", "") + "; " + why).strip("; ")
        p["pick"] = p["_cand"] = None
        p["label"] = ""

    for p, s in zip(picks, shots):
        dur = shot_seconds(s)
        rt = s["plan"].get("real_thing") or {}
        cand = p.get("_cand")
        if cand is not None:
            rec = recs.get(cand.id, {})
            key = asset_key(cand)
            adjacent = key == prev_key
            on_screen = dur + (prev_secs if adjacent else 0.0)
            _, twhy = time_problem(cand, rec, p.get("start"), dur)
            twhy = twhy or p.get("_time_bad")
            if key in used and not adjacent and not p.get("callback"):
                drop(p, f"pick {p.get('pick')} removed: asset already used at {used[key]}")
            elif twhy:
                drop(p, f"pick {p.get('pick')} removed: {twhy}")
            elif DS.blocked(rec):
                drop(p, f"pick {p.get('pick')} removed: {', '.join(DS.blocked(rec))}")
            elif on_screen > _limit(cand) + 1e-6:
                drop(p, f"pick {p.get('pick')} removed: {on_screen:.1f} s on screen is over the limit")
            elif is_ai(cand) and (rt.get("kind") in NO_AI_KINDS or run + 1 > V.AI_RUN_MAX
                                  or not ai_allowed_at(s["clauses"][0].start)):
                drop(p, f"AI pick {p.get('pick')} removed by the AI rulings")
            elif p.get("_too_soon") or (adjacent and same_run + 1 > V.REPEAT_RUN_MAX):
                drop(p, f"pick {p.get('pick')} removed: the same asset within a minute or a third shot in a row")
            elif not is_ai(cand) and rt.get("name") and identity_supported(
                    rec, rt, str(p.get("identity") or ""), str(p.get("identity_field") or "")):
                p["kept"], p["kept_start"] = p.get("pick"), p.get("start")  # stays available as a fill
                drop(p, f"pick {p.get('pick')} removed: the record does not show it is {rt['name']}")
            cand = p.get("_cand")
            if cand is not None:
                if p.get("label") and (is_ai(cand) or not label_supported(rec, str(p["label"]))):
                    p["resolved"] = (p.get("resolved", "") + f"; label '{p['label']}' removed: not in the record").strip("; ")
                    p["label"] = ""
                used.setdefault(key, p.get("clause", ""))
                same_run = same_run + 1 if adjacent else 1
                prev_key, prev_secs = key, on_screen
            else:
                prev_key, prev_secs, same_run = None, 0.0, 0
        else:
            prev_key, prev_secs, same_run = None, 0.0, 0
        keep = []
        for ep in p.get("element_picks", []):
            ec = ep["_cand"]
            ek = asset_key(ec)
            if is_ai(ec) and (rt.get("kind") in NO_AI_KINDS or s["plan"]["treatment"] == "name_card"
                              or not ai_allowed_at(s["clauses"][0].start)):
                continue
            if DS.blocked(recs.get(ec.id, {})):
                continue
            if ek in used and used[ek] != p.get("clause") and not p.get("callback"):
                continue
            used.setdefault(ek, p.get("clause", ""))
            keep.append(ep)
        p["element_picks"] = keep
        dc = p.get("_doc")
        if dc is not None and p.get("_doc_unverified"):
            p["_doc"] = dc = None
            p["resolved"] = (p.get("resolved", "") + "; document pick removed: quoted words not found on it").strip("; ")
        if dc is not None:
            if is_ai(dc) or (asset_key(dc) in used and used[asset_key(dc)] != p.get("clause") and not p.get("callback")):
                p["_doc"] = None
            else:
                used.setdefault(asset_key(dc), p.get("clause", ""))
        p["filled_by"] = "pick" if p.get("_cand") is not None or not needs_pick(s["plan"]) else ""
        run = run + 1 if (cand is not None and is_ai(cand)) else 0
    for p, s in zip(picks, shots):  # an alternate is never an asset some pick of the film already shows
        # a clause planned as a layout may hold its stand-in still as long as the layout would have held
        top = V.HOLD_MAX_S if s["plan"]["treatment"] in ("picture", "hold") else V.LAYOUT_HOLD_MAX_S
        p["_fit"] = alternate(p, "fitting", pool or [], recs, shot_seconds(s), lambda k: False, top)
        p["_loose"] = alternate(p, "loose", pool or [], recs, shot_seconds(s), lambda k: False, top)
        # the picker's own choice the identity check removed: unnamed, it is still the picture it chose
        p["_kept"] = alternate(p, "kept", pool or [], recs, shot_seconds(s), lambda k: False, top,
                               stand_in=False) if p.get("kept") is not None else None
    return picks


# ---------------------------------------------------------------- the call


def seeable(rec: dict) -> bool:
    """The picker is only offered an asset it can see: one with a frame on disk for its card."""
    return any(Path(f.get("path", "")).exists() for f in rec.get("frames", []))


def picker_role(seats) -> str:
    try:
        return SEAT if any(p.configured for p in seats.providers_for(SEAT)) else FALLBACK_SEAT
    except AttributeError:
        return SEAT


def _previous_note(previous: list[dict]) -> list[dict]:
    return [{"words": p.get("words", "")[:160], "picture": p.get("shows", "")[:160]} for p in previous[-2:]]


def pick_call(seats, scene_purpose: str, shots: list[dict], narration: Narration, pool: list[Candidate],
              recs: dict[str, dict], sheet_dir: Path, scene_id: str, used_before: dict[str, str],
              ai_tail: int, previous: list[dict], log: Optional[Callable] = None,
              tag: str = "", shown_end: Optional[dict[str, float]] = None,
              retries: int = RETRIES) -> tuple[list[dict], list[dict], Any]:
    """One picker call (and one retry) for these shots over this pool; returns (picks, attempts, raw)."""
    images = []
    for n, c in enumerate(pool, 1):
        p = SH.asset_card(n, recs[c.id], sheet_dir, f"{scene_id}{tag}")
        images.append(p)
    note = (f"{len(images)} images follow in order, one per asset, labelled #n (n is the asset number in "
            "assets). A video image shows its first frame large and its other frames below, each with its "
            "time in the asset.")
    rows = [clause_row(s, narration) for s in shots]
    records = [prompt_record(n, c, recs[c.id], used_before) for n, c in enumerate(pool, 1)]
    base = PP.pick_prompt(scene_purpose, rows, records, _previous_note(previous), note)
    prompt = base
    attempts: list[dict] = []
    raw: Any = None
    picks: list[dict] = []
    role = picker_role(seats)
    imgs = [i for i in images if i]
    for attempt in range(retries + 1):
        raw = seats.vision_json(role, TASK, PP.PICK_SYSTEM, prompt, imgs, STAGE, details=["high"] * len(imgs))
        picks, errors = check(raw, shots, pool, recs, used_before, ai_tail, shown_end)
        attempts.append({"attempt": attempt, "errors": errors})
        if log:
            log(f"{scene_id}{tag} pick attempt {attempt}: {len(errors)} problems, pool {len(pool)}")
        if not errors:
            break
        prompt = PP.pick_retry(base, {k: v for k, v in (raw or {}).items() if k != "_mock"}, errors)
    return resolve(picks, shots, ai_tail, recs, used_before, pool), attempts, raw


def second_look(seats, scene_plan: dict, shots: list[dict], narration: Narration, pool: list[Candidate],
                recs: dict[str, dict], picks: list[dict], rest: list[Candidate], sheet_dir: Path,
                used_before: dict[str, str], ai_tail: int, previous: list[dict], log=None, *, settings: Any = None,
                shown_end: Optional[dict[str, float]] = None) -> tuple[list[Candidate], list[dict]]:
    """Once, before the ladder: the clauses the picker left without a pick are offered the next page of the
    pool (the best of what the shortlist left out) and the neighbouring scenes' unused real assets, in one more
    call. A real pick found there replaces the empty one; an alternate found there fills an empty alternate.
    Returns (the assets added to the scene's pool, the second call's attempts)."""
    idx = [i for i, (p, s) in enumerate(zip(picks, shots)) if needs_pick(s["plan"]) and p.get("_cand") is None]
    if not idx or not rest:
        return [], []
    have = {asset_key(c) for c in pool}
    used = dict(used_before)
    for p in picks:
        for c in [p.get("_cand"), p.get("_doc")] + [ep["_cand"] for ep in p.get("element_picks", [])]:
            if c is not None:
                used.setdefault(asset_key(c), p["clause"])
    sub = [shots[i] for i in idx]
    rows = [clause_row(s, narration) for s in sub]
    fresh, seen = [], set(have)
    for c in rest:
        k = asset_key(c)
        if k in seen or k in used or is_ai(c):
            continue
        seen.add(k)
        fresh.append(c)
    page, _ = shortlist(fresh, {}, rows)
    if not page:
        return [], []
    got = DS.describe_pool(seats, page, settings, log)
    recs.update(got)
    page = [c for c in page if c.id in got and not DS.blocked(got[c.id]) and seeable(got[c.id])]
    if not page:
        return [], []
    new, attempts, _ = pick_call(seats, scene_plan.get("scene_purpose", ""), sub, narration, page, recs, sheet_dir,
                                 scene_plan["scene"], used, ai_tail, previous, log, tag="_p2", shown_end=shown_end,
                                 retries=0)  # one call: what is still wrong is removed, the ladder follows
    for i, p in zip(idx, new):
        if p.get("_cand") is not None and not is_ai(p["_cand"]):
            p["second_look"] = True
            picks[i] = p
            continue
        for k in ("_fit", "_kept", "_loose"):
            if not picks[i].get(k) and p.get(k):
                picks[i][k] = p[k]
    if log:
        log(f"{scene_plan['scene']} second look: {len(idx)} open clauses, {len(page)} more assets, "
            f"{sum(1 for i in idx if picks[i].get('second_look'))} picked")
    return page, [dict(a, step="second_look") for a in attempts]


def edit_scene(seats, scene_plan: dict, clauses: list[Clause], narration: Narration, old: ShotList,
               sheet_dir: Path, used_before: dict[str, str], ai_tail: int, log=None, *,
               settings: Any = None, extra: Optional[list] = None, previous: Optional[list[dict]] = None,
               ladder: Optional[Callable] = None, shown_end: Optional[dict[str, float]] = None,
               near: Optional[list[tuple[float, float]]] = None) -> dict:
    shots = shots_of(scene_plan["clauses"], clauses)
    lo, hi = clauses[0].start, clauses[-1].end
    pool_all = scene_pool(old, lo, hi, extra)
    rows = [clause_row(s, narration) for s in shots]
    pool, dropped = shortlist(pool_all, {}, rows)
    recs = DS.describe_pool(seats, pool, settings, log)
    blocked = [c for c in pool if c.id in recs and DS.blocked(recs[c.id])]
    pool = [c for c in pool if c.id in recs and not DS.blocked(recs[c.id]) and seeable(recs[c.id])]
    if log and dropped:
        log(f"{scene_plan['scene']}: pool shortlisted to {len(pool)} assets, {len(dropped)} left out")
    picks, attempts, raw = pick_call(seats, scene_plan.get("scene_purpose", ""), shots, narration, pool, recs,
                                     sheet_dir, scene_plan["scene"], used_before, ai_tail, previous or [], log,
                                     shown_end=shown_end)
    if SECOND_LOOK and not (isinstance(raw, dict) and raw.get("_mock")):
        rest = list(dropped) + [c for a, b in (near or []) for c in scene_pool(old, a, b, extra)]
        added, more = second_look(seats, scene_plan, shots, narration, pool, recs, picks, rest, sheet_dir,
                                  used_before, ai_tail, previous or [], log, settings=settings, shown_end=shown_end)
        pool = pool + added
        attempts += more
    out = {"scene": scene_plan["scene"], "pool": pool, "picks": picks, "attempts": attempts, "records": recs,
           "pool_all": len(pool_all), "blocked": [c.id for c in blocked], "shortlist_dropped": [c.id for c in dropped],
           "mock": bool(isinstance(raw, dict) and raw.get("_mock")), "shots": shots}
    if ladder is not None:
        ladder(out, scene_plan, narration, used_before, ai_tail, previous or [])
    return out


def _used_after(e: dict) -> list[tuple[Candidate, str]]:
    out = []
    for p in e["picks"]:
        for c in [p.get("_cand"), p.get("_doc")] + [ep["_cand"] for ep in p.get("element_picks", [])]:
            if c is not None:
                out.append((c, p["clause"]))
    return out


def last_picks(e: dict, narration: Narration) -> list[dict]:
    out = []
    for p, s in zip(e["picks"], e["shots"]):
        c = p.get("_cand")
        if c is None:
            continue
        rec = e["records"].get(c.id, {})
        lo, hi = s["clauses"][0].words[0], s["clauses"][-1].words[1]
        out.append({"clause": p["clause"], "words": " ".join(w.text for w in narration.words[lo:hi + 1]),
                    "shows": rec.get("visual", {}).get("shows", c.title)})
    return out[-2:]


def edit_all(seats, scene_plans: list[dict], clauses: list[Clause], narration: Narration, old: ShotList,
             sheet_dir: Path, log=None, *, settings: Any = None, extra: Optional[list] = None,
             ladder: Optional[Callable] = None) -> list[dict]:
    out = []
    used: dict[str, str] = {}
    shown_end: dict[str, float] = {}
    ai_tail = 0
    previous: list[dict] = []
    for j, sp in enumerate(scene_plans):
        cl = [c for c in clauses if c.scene == sp["scene"]]
        near = [(cs[0].start, cs[-1].end) for k in (j - 1, j + 1) if 0 <= k < len(scene_plans)
                for cs in [[c for c in clauses if c.scene == scene_plans[k]["scene"]]] if cs]
        e = edit_scene(seats, sp, cl, narration, old, sheet_dir, used, ai_tail, log, settings=settings,
                       extra=extra, previous=previous, ladder=ladder, shown_end=shown_end, near=near)
        for c, cid in _used_after(e):
            used.setdefault(asset_key(c), cid)
        for p, s in zip(e["picks"], e["shots"]):
            for c in [p.get("_cand"), p.get("_doc")] + [ep["_cand"] for ep in p.get("element_picks", [])]:
                if c is not None:
                    shown_end[asset_key(c)] = s["clauses"][-1].end
        ai_tail = 0
        for p in reversed(e["picks"]):
            c = p.get("_cand")
            if (c is not None and is_ai(c)) or p.get("fallback") == "ai_still":
                ai_tail += 1
            else:
                break
        previous = last_picks(e, narration)
        out.append(e)
    return out


def in_point(c: Candidate, frame: Any, seconds: float) -> tuple[float, float]:
    """In and out points for a shot of `seconds`: frame is the picked start time in the asset (seconds), or
    for older plans a keyframe letter (a, b, c at 20, 50, 80 percent); the shot stays inside the clip."""
    if c.media != "video":
        return c.in_point, c.out_point
    span = max(0.0, c.out_point - c.in_point)
    if isinstance(frame, (int, float)) and not isinstance(frame, bool):
        t = float(frame)
    else:
        t = c.in_point + span * FRAME_POS.get(str(frame), 0.2)
    t = max(c.in_point, min(t, c.out_point - seconds)) if span >= seconds else c.in_point
    return round(t, 3), round(min(c.out_point, t + seconds) if span else c.out_point, 3)
