"""Production routine: render every script in a queue folder, one after another, on the batch queue.

`python -m vidbush produce [--queue FOLDER] [--cost-cap USD]` (docs/PRODUCTION_RUNBOOK.md):
- Every .md or .txt in the queue folder becomes one batch item (jobs/batch.py) with its own cost cap.
- After each video the review gate runs: a video passes only when its project finished (done), it has a
  tile audit (audit/audit_summary.json) with at most REVIEW_NOTICEABLE_MAX percent of frames noticeable,
  and the sound gate did not fail (work/sound_check.json). Anything else is needs_review, never passed.
- The script then moves to <queue>/done (passed) or <queue>/needs_review (everything else), so a script
  left in the queue is one that has not been rendered yet.
- One line per video goes to <queue>/reports/<batch id>.md (see report_line).
- <queue>/../channel.txt, when present, names the channel and its voice (read_channel); the brand
  config/brands/<slug>.yaml is written for it (ensure_brand) and used. Without it the default brand runs.
"""
from __future__ import annotations

import re
import shutil
import time
import traceback
from pathlib import Path
from typing import Any, Optional

import yaml

from ..config import Settings, save_yaml
from ..util import read_json
from . import lock
from .batch import TEXT_EXT, UNFINISHED, BatchItem, BatchState, _set_item, create_batch, load_batch, update_batch

DEFAULT_QUEUE = "E:/coding projects/Vidbush/inputs/queue"
DEFAULT_COST_CAP = 4.0
BATCH_PREFIX = "produce_"  # batch ids of this routine; whoever resumes such a batch must go through run()
REVIEW_NOTICEABLE_MAX = 30.0  # percent of audited frames; above this a viewer meets a fault too often
REVIEW_JUDGED_MIN = 0.9  # share of audited frames that must have a verdict
AUDIT_KEYS = ("real_share", "ai_share", "designed_share", "on_words", "noticeable", "overlay_noticeable")
COLUMNS = ("video", "verdict", "why", "real %", "AI %", "designed %", "on words %", "noticeable %",
           "overlay noticeable %", "cuts/min", "cost", "wall clock", "length", "final.mp4", "thumbnails",
           "description")
VOICE_ID = re.compile(r"[A-Za-z0-9]{20}")  # an ElevenLabs voice id, e.g. JBFqnCBsd6RMkjVDRZzb


# ---------------------------------------------------------------- channel.txt and the brand

def read_channel(path: Path) -> Optional[dict[str, str]]:
    """{'channel', 'voice'} from lines `channel: <name>` and `voice: <ElevenLabs voice id>` (# comments,
    any order, keys case blind). None when the file is missing. Raises ValueError when a line is missing or
    the voice is not a voice id."""
    if not path.is_file():
        return None
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.lstrip().startswith("#") and key.strip().lower() in ("channel", "voice"):
            found[key.strip().lower()] = value.strip()
    missing = [k for k in ("channel", "voice") if not found.get(k)]
    if missing:
        raise ValueError(f"{path}: missing line(s) {', '.join(k + ': ...' for k in missing)}")
    if not VOICE_ID.fullmatch(found["voice"]):
        raise ValueError(f"{path}: voice must be the 20 character ElevenLabs voice id (letters and digits), "
                         f"got {found['voice']!r}; find it in ElevenLabs under Voices, then 'Copy voice ID'")
    return found


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:60] or "channel"


def ensure_brand(settings: Settings, channel_file: Path) -> str:
    """The brand id to use: the channel's brand (written or updated from channel.txt) or "default".
    A new brand copies default.yaml with the channel voice on every TTS provider and niche_notes as a TODO;
    an existing one keeps everything Adam edited and only gets the voice from channel.txt."""
    channel = read_channel(channel_file)
    if channel is None:
        return "default"
    brands = Path(settings.config_folder) / "brands"
    bid = slug(channel["channel"])
    path = brands / f"{bid}.yaml"
    new = not path.exists()
    data: dict[str, Any] = yaml.safe_load((brands / "default.yaml" if new else path).read_text(encoding="utf-8"))
    voice = data.setdefault("voice", {})
    if new:
        data.update(id=bid, name=channel["channel"],
                    niche_notes="TODO for Adam: who watches this channel and how the narration should sound.")
    # elevenlabs reads voice_id; elevate_tts and algrow_tts front ElevenLabs, so the same id serves all three
    voice["voice_id"] = channel["voice"]
    voice["voice_ids"] = {p: channel["voice"] for p in (*(voice.get("voice_ids") or {}), "elevenlabs")}
    save_yaml(path, data)
    return bid


# ---------------------------------------------------------------- the review gate and the report line

def _read(path: Path) -> dict[str, Any]:
    try:
        data = read_json(path) if path.exists() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def review(settings: Settings, item: BatchItem) -> list[str]:
    """Reasons this video needs a person; [] means it passed. Never passes a video it cannot check."""
    from .pipeline import project_dir
    root = project_dir(settings, item.project_id)
    why = [] if item.status == "done" else [f"{item.status}: {item.note}".rstrip(": ")]
    audit = _read(root / "audit" / "audit_summary.json")
    if "noticeable" not in audit:
        why.append("no tile audit")
    elif float(audit["noticeable"]) > REVIEW_NOTICEABLE_MAX:
        why.append(f"{audit['noticeable']:g}% of frames noticeable (limit {REVIEW_NOTICEABLE_MAX:g}%)")
    judged, unjudged = audit.get("tiles") or 0, audit.get("failed_tiles") or 0  # both absent in old summaries
    if judged < REVIEW_JUDGED_MIN * (judged + unjudged):
        why.append(f"tile audit judged only {judged} of {judged + unjudged} frames")
    if _read(root / "work" / "sound_check.json").get("ok") is False:
        why.append("sound gate failed: narration not heard (work/sound_check.json)")
    return why


def video_facts(settings: Settings, item: BatchItem) -> dict[str, Any]:
    """Audit shares, cuts per minute and output paths of one project (None or [] where missing)."""
    from .pipeline import project_dir
    root = project_dir(settings, item.project_id)
    audit = _read(root / "audit" / "audit_summary.json")
    shots = _read(root / "shotlist.json")
    cuts = (round(len(shots.get("shots") or []) / (item.duration_s / 60.0), 1)
            if shots.get("shots") and item.duration_s else None)
    final, desc = root / "final.mp4", root / "description.md"
    thumbs = sorted(str(p) for p in (root / "thumbnails").glob("*") if p.is_file()) \
        if (root / "thumbnails").is_dir() else []
    return {**{k: audit.get(k) for k in AUDIT_KEYS}, "cuts_per_min": cuts,
            "final": str(final) if final.exists() else None, "thumbnails": thumbs,
            "description": str(desc) if desc.exists() else None}


def _pct(v: Any) -> str:
    return "-" if v is None else f"{float(v):g}"


def report_line(item: BatchItem, verdict: str, why: list[str], facts: dict[str, Any]) -> str:
    """One markdown table row per video, in COLUMNS order."""
    wall = (item.finished_at - item.started_at) if item.finished_at and item.started_at else None
    cells = [item.project_id, verdict, "; ".join(why) or "-",
             *(_pct(facts[k]) for k in AUDIT_KEYS), _pct(facts["cuts_per_min"]),
             "-" if item.cost_usd is None else f"${item.cost_usd:.2f}",
             "-" if wall is None else f"{int(wall // 3600)}h{int(wall % 3600 // 60):02d}m",
             "-" if item.duration_s is None else f"{int(item.duration_s // 60)}:{int(item.duration_s % 60):02d}",
             facts["final"] or "-", "; ".join(facts["thumbnails"]) or "-", facts["description"] or "-"]
    return "| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |"


def report_path(state: BatchState) -> Path:
    return Path(state.source) / "reports" / f"{state.id}.md"


def _move(src: Path, folder: Path) -> Path:
    """Move src into folder; a name already there gets _2, _3 so no earlier script is overwritten."""
    folder.mkdir(exist_ok=True)
    dest, n = folder / src.name, 2
    while dest.exists():
        dest, n = folder / f"{src.stem}_{n}{src.suffix}", n + 1
    return Path(shutil.move(str(src), str(dest)))


def finish_item(settings: Settings, state: BatchState, item: BatchItem) -> str:
    """Gate, file and report one finished item; returns its report line. Called by run_batch's on_item."""
    why = review(settings, item)
    verdict = "needs_review" if why else "passed"
    if why and item.status == "done":
        item = _set_item(settings, state.id, item.index, status="needs_review", note="; ".join(why)[:500])
    src = Path(item.input)
    folder = Path(state.source) / ("done" if verdict == "passed" else "needs_review")
    if src.exists() and src.parent != folder:  # a retried script may lie there already
        try:
            moved = _move(src, folder)
            _set_item(settings, state.id, item.index, input=str(moved))
        except OSError as e:
            why.append(f"script not moved: {e}"[:200])
    line = report_line(item, verdict, why, video_facts(settings, item))
    path = report_path(state)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# Production batch {state.id}\n\nBrand: {state.brand}. Cost cap per video: "
                        f"{'none' if not state.cost_cap_usd else f'${state.cost_cap_usd:.2f}'}.\n\n"
                        "| " + " | ".join(COLUMNS) + " |\n|" + "---|" * len(COLUMNS) + "\n", encoding="utf-8")
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    _set_item(settings, state.id, item.index, filed=True)
    return line


def _unfiled(state: BatchState) -> list[BatchItem]:
    """Finished items whose filing failed. An item from before the filed flag counts when it has no report row."""
    path = report_path(state)
    rows = path.read_text(encoding="utf-8") if path.exists() else ""
    return [i for i in state.items if i.status not in (*UNFINISHED, "skipped") and not i.filed
            and (i.filed is False or f"\n| {i.project_id} |" not in rows)]


# ---------------------------------------------------------------- the run

def start(settings: Settings, queue: Path, cost_cap: float = DEFAULT_COST_CAP,
          channel_file: Optional[Path] = None) -> BatchState:
    """Plan a batch over the scripts of queue (audio and other files are left alone), brand from channel.txt."""
    brand = ensure_brand(settings, channel_file or queue.parent / "channel.txt")
    state = create_batch(settings, queue, brand=brand, cost_cap=cost_cap,
                         batch_id=f"{BATCH_PREFIX}{time.strftime('%Y%m%d_%H%M%S')}")

    def scripts_only(s: BatchState) -> None:
        for i in s.items:
            if i.status == "queued" and Path(i.input).suffix.lower() not in TEXT_EXT:
                i.status, i.note = "skipped", "produce takes scripts only (.md or .txt)"
    return update_batch(settings, state.id, scripts_only)


def run(settings: Settings, batch_id: str, echo: bool = True, resume: bool = False,
        retry_failed: bool = False) -> BatchState:
    """Run (or resume) the batch; every finished item is gated, moved and reported as it ends, and one whose
    filing failed earlier is filed first. retry_failed (with resume) queues failed and capped items again."""
    from .batch import batch_dir, prepare_resume, run_batch
    if resume:
        prepare_resume(settings, batch_id, retry_failed)

    def on_item(state: BatchState, item: BatchItem) -> None:
        line = finish_item(settings, state, item)
        if echo:
            print(line, flush=True)
    with lock.project_lock(batch_dir(settings, batch_id), batch_id, owner=f"produce {batch_id}"):
        state = load_batch(settings, batch_id)
        for item in _unfiled(state):
            try:
                on_item(state, item)
            except Exception:  # noqa: BLE001 - filing one video never stops the batch
                traceback.print_exc()
        run_batch(settings, batch_id, echo=echo, on_item=on_item)
    return load_batch(settings, batch_id)

