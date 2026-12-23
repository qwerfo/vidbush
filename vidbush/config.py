"""Configuration: loaded once at startup and passed down. Business logic never reads env."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, Field

from . import prompt_set as prompt_set_mod
from .models import Brand, StyleProfile

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE env file (.env or .env.local). load_settings lets process env win."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class SourcesConfig(BaseModel):
    enabled: list[str] = Field(
        default_factory=lambda: ["local", "youtube", "wikimedia", "chronam", "webimage", "openverse", "archive", "loc",
                                 "nara", "nasa", "pexels", "pixabay"]
    )
    allow_youtube: bool = True
    flag_nc_nd: bool = True
    blocklist: list[str] = Field(default_factory=list)
    max_candidates: int = 8
    youtube_max_height: int = 1080
    youtube_min_height: int = 720
    local_library: str = "fixtures/sample_assets"
    timeout_s: float = 20.0
    rate_limits: dict[str, list[float]] = Field(default_factory=dict)  # host -> [requests per second, burst]
    max_concurrency: int = 6
    query_budget: dict[str, int] = Field(default_factory=dict)  # source -> max searches per run
    flag_standard_youtube: bool = True  # Standard YouTube Licence clips are allowed but flagged in qa_report
    youtube_cookies_from_browser: str = ""  # yt-dlp cookiesfrombrowser, e.g. "firefox" or "chrome:Profile 1"
    youtube_cookie_file: str = ""  # yt-dlp cookiefile, a Netscape cookies.txt path
    youtube_download_workers: int = 3  # parallel downloads of different videos (searches stay serial)
    youtube_windows: int = 3  # windows sampled across a video when no transcript or chapters match
    # paid second route (source/youtube_api.py) taken once YouTube answers a download with a bot check
    youtube_api: bool = True
    youtube_api_budget_usd: float = 0.5  # per run (process); 0.0002 USD per 720p video, 0.0001 per subtitle file


class PrefilterConfig(BaseModel):
    """Local checks on keyframes before any vision call (vidbush/judge/prefilter.py)."""

    enabled: bool = True
    text: bool = True  # burned-in text (OCR)
    logo: bool = True  # static corner logo or watermark
    face: bool = True  # large frontal face to camera
    text_min_keyframes: int = 2  # keyframes with subtitle-like text before a reject
    text_band_top: float = 0.62  # share of frame height where the subtitle band and lower third start
    text_min_width: float = 0.25  # text in the band must span this share of frame width to count as a subtitle
    text_min_confidence: float = 0.6
    logo_corner: float = 0.22  # corner box size as a share of width and height
    logo_min_area: float = 0.002  # stable region must cover at least this share of the frame
    logo_max_area: float = 0.04  # and at most this share (bigger is the scene itself)
    logo_max_diff: float = 6.0  # mean absolute pixel difference that still counts as identical
    face_min_area: float = 0.06  # a face box covering this share of the frame is large
    face_centre: float = 0.5  # face centre within the middle share of the frame (width and height)
    face_min_share: float = 0.5  # reject when more than this share of keyframes show a large centred face


class JudgeConfig(BaseModel):
    threshold: float = 70.0
    max_attempts: int = 3
    ai_retries: int = 2  # regenerations of a failed AI still, the judge's reason as direction
    # picker ladder step 1 (live re-source of open clauses, once per scene): on, since sourcing's first look and
    # fetch cap bound what one re-source downloads (2026-12: the picker's search_again wishes were dropped)
    ladder_resource: bool = True
    post_render_every_s: float = 3.0
    first_keyframe_detail: str = "high"  # image detail for the first keyframe of each candidate: high | low | auto
    keyframe_detail: str = "low"  # detail for the other keyframes; the post-render QA pass is always low
    prefilter: PrefilterConfig = Field(default_factory=PrefilterConfig)


class CostConfig(BaseModel):
    image_ceiling_usd: float = 0.05
    image_warn_usd: float = 0.03
    # rough unit prices for estimates when the provider does not return cost
    llm_per_1k_tokens_usd: float = 0.002
    vision_per_image_usd: float = 0.002  # one low detail image
    vision_per_image_high_usd: float = 0.010  # one high detail 640 px keyframe: 2 tiles, 425 vs 85 tokens, 5x low
    tts_per_1k_chars_usd: float = 0.18
    image_per_image_usd: float = 0.02
    video_per_second_usd: float = 0.05


class BatchConfig(BaseModel):
    cost_cap_usd: Optional[float] = 5.0  # per project run in a batch; None or 0 = no cap


class RenderConfig(BaseModel):
    renderer: str = "python"  # python | remotion
    preset: str = "veryfast"
    crf: int = 20
    workers: int = 3
    width: int = 1920
    height: int = 1080
    fps: int = 30
    target_lufs: float = -14.0
    true_peak: float = -1.0
    narration_lufs: float = -16.0
    gate: bool = True  # the picture gate fails the run (False: it only writes work/render_gate.json)


class Settings(BaseModel):
    """All runtime settings. Built once by load_settings()."""

    repo_root: str
    output_folder: str
    data_folder: str
    source_cache_folder: str
    music_folder: str
    sound_library: str = "data/sound_library"  # labelled ambience beds and effects (vidbush/audio/library.py)
    config_folder: str
    env: dict[str, str] = Field(default_factory=dict)
    seats: dict[str, Any] = Field(default_factory=dict)
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    judge: JudgeConfig = Field(default_factory=JudgeConfig)
    cost: CostConfig = Field(default_factory=CostConfig)
    render: RenderConfig = Field(default_factory=RenderConfig)
    batch: BatchConfig = Field(default_factory=BatchConfig)
    offline: bool = False  # never touch the network (tests, sandbox)
    allow_mock_fallback: bool = False  # True: a role whose real providers all fail falls back to mock instead of failing the stage
    fail_at_stage: Optional[str] = None  # test hook: raise when this stage starts
    reply_cache: bool = True  # store every LLM and vision reply by request hash (providers/reply_cache.py)
    describe_cache_folder: str = ""  # empty: <source cache>/describe
    reply_cache_folder: str = ""  # empty: beside the source cache (<parent of source cache>/reply_cache)
    prompt_set: str = ""  # empty: original prompts; "fable1": rewritten set; "fit": strict picture judge only (vidbush/prompt_set.py)

    def key(self, name: str) -> str:
        return self.env.get(name, "")

    def path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else Path(self.repo_root) / p


def _yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_settings(root: Optional[Path] = None, overrides: Optional[dict[str, Any]] = None,
                  use_dotenv: bool = True) -> Settings:
    """Load .env, .env.local, config/vidbush.yaml and config/seats.yaml into one Settings object.
    Precedence: process env, then .env.local, then .env (operators keep keys in either file).
    use_dotenv=False ignores both files (tests must never see the operator's keys)."""
    root = Path(root or os.environ.get("VIDBUSH_ROOT") or REPO_ROOT)
    env = {**load_dotenv(root / ".env"), **load_dotenv(root / ".env.local")} if use_dotenv else {}
    env.update({k: v for k, v in os.environ.items() if k.isupper()})
    app = _yaml(root / "config" / "vidbush.yaml")
    seats = _yaml(root / "config" / "seats.yaml")
    s = Settings(
        repo_root=str(root),
        output_folder=env.get("OUTPUT_FOLDER") or app.get("output_folder", "output"),
        data_folder=app.get("data_folder", "data"),
        source_cache_folder=env.get("SOURCE_CACHE_FOLDER") or app.get("source_cache_folder", "data/source_cache"),
        music_folder=env.get("MUSIC_FOLDER") or app.get("music_folder", "fixtures/music"),
        sound_library=env.get("SOUND_LIBRARY") or app.get("sound_library", "data/sound_library"),
        config_folder=str(root / "config"),
        env=env,
        seats=seats,
        sources=SourcesConfig(**app.get("sources", {})),
        judge=JudgeConfig(**app.get("judge", {})),
        cost=CostConfig(**app.get("cost", {})),
        render=RenderConfig(**app.get("render", {})),
        batch=BatchConfig(**(app.get("batch") or {})),
        offline=_truthy(env.get("VIDBUSH_OFFLINE", app.get("offline", False))),
        allow_mock_fallback=_truthy(env.get("VIDBUSH_ALLOW_MOCK_FALLBACK", app.get("allow_mock_fallback", False))),
        fail_at_stage=env.get("VIDBUSH_FAIL_AT") or None,
        reply_cache=_truthy(env.get("VIDBUSH_REPLY_CACHE", app.get("reply_cache", True))),
        describe_cache_folder=env.get("DESCRIBE_CACHE_FOLDER") or app.get("describe_cache_folder", "") or "",
        reply_cache_folder=env.get("VIDBUSH_REPLY_CACHE_FOLDER") or app.get("reply_cache_folder", "") or "",
        prompt_set=env.get("VIDBUSH_PROMPT_SET") or app.get("prompt_set", "") or "",
    )
    if env.get("YOUTUBE_COOKIES"):
        s.sources.youtube_cookie_file = env["YOUTUBE_COOKIES"]
    if env.get("YOUTUBE_COOKIES_FROM_BROWSER"):
        s.sources.youtube_cookies_from_browser = env["YOUTUBE_COOKIES_FROM_BROWSER"]
    if env.get("YOUTUBE_ENABLED"):
        s.sources.allow_youtube = _truthy(env["YOUTUBE_ENABLED"])
    for k, v in (overrides or {}).items():
        setattr(s, k, v)
    prompt_set_mod.use(s.prompt_set)
    return s


def _truthy(v: Any) -> bool:
    return str(v).strip().lower() in {"1", "true", "yes", "on"}


def load_style_profile(settings: Settings, profile_id: str) -> StyleProfile:
    path = Path(settings.config_folder) / "style_profiles" / f"{profile_id}.yaml"
    if not path.exists():
        path = Path(settings.config_folder) / "style_profiles" / "documentary_default.yaml"
    data = _yaml(path)
    data.setdefault("id", profile_id)
    return StyleProfile(**data)


def load_brand(settings: Settings, brand_id: str) -> Brand:
    path = Path(settings.config_folder) / "brands" / f"{brand_id}.yaml"
    if not path.exists():
        path = Path(settings.config_folder) / "brands" / "default.yaml"
    data = _yaml(path)
    data.setdefault("id", brand_id)
    return Brand(**data)


def save_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def list_ids(settings: Settings, kind: str) -> list[str]:
    folder = Path(settings.config_folder) / kind
    return sorted(p.stem for p in folder.glob("*.yaml"))
