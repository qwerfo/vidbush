"""Library of Congress adapter: photos and films through the loc.gov JSON API.

Search: https://www.loc.gov/photos/?q=...&fo=json (or /film-and-videos/).
Fetch: the item JSON (<item url>?fo=json) lists resource files; the largest
jpeg (or an mp4) is downloaded; films over the full download size are read
as a section. Rights statements become licence strings. loc.gov blocks
clients that exceed its rate limits for an hour, so every request goes
through the base throttle (about 1 request per 3 s).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from ..config import Settings
from ..models import Candidate, Shot
from . import base
from .base import BaseAdapter, Media, RawResult, cached_download, link_into, make_candidates
from .licence import NOT_PUBLIC_DOMAIN

PHOTOS = "https://www.loc.gov/photos/"
FILMS = "https://www.loc.gov/film-and-videos/"
ACCEPT = {"Accept": "application/json"}
RESTRICTED = "Rights restricted (Library of Congress, see item page)"


def rights_to_licence(rights: str) -> str:
    """Map an LoC rights statement to a licence string."""
    low = (rights or "").lower()
    if not low:
        return "unknown (Library of Congress)"
    if NOT_PUBLIC_DOMAIN.search(low):
        return RESTRICTED
    if "no known restrictions" in low or "public domain" in low or "no known copyright" in low:
        return "Public domain (Library of Congress, no known restrictions)"
    if "creativecommons.org" in low or re.search(r"\bcc[\s-]*by", low):
        return rights
    return RESTRICTED


def _text(v: Any) -> str:
    if isinstance(v, list):
        return "; ".join(str(x) for x in v[:2])
    return str(v or "")


def _largest_image_url(urls: list[str]) -> tuple[str, int, int]:
    """Pick the largest of LoC image_url entries ('...jpg#h=150&w=118')."""
    best = ("", 0, 0)
    for u in urls or []:
        m = re.search(r"#h=(\d+)&w=(\d+)", u)
        h, w = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        if w * h >= best[1] * best[2]:
            best = (u.split("#")[0], w, h)
    return best


def parse_search(data: dict[str, Any], media: Media) -> list[RawResult]:
    out = []
    for r in data.get("results") or []:
        page = r.get("url") or r.get("id") or ""
        if not page:
            continue
        img, w, h = _largest_image_url(r.get("image_url") or [])
        if media == "image" and not img:
            continue
        rights = _text(r.get("rights") or (r.get("item") or {}).get("rights_advisory"))
        out.append(RawResult(source="loc", url=page, page_url=page, title=_text(r.get("title")),
                             author=_text(r.get("contributor")), licence=rights_to_licence(rights), media=media,
                             width=w, height=h, download_url=img if media == "image" else "", score=0.75,
                             extra={"date": _text(r.get("date"))}))
    return out


def best_resource(item: dict[str, Any], media: Media) -> Optional[dict[str, Any]]:
    """Largest jpeg, or an mp4, from an item JSON's resources[].files[][]."""
    files: list[dict[str, Any]] = []
    for res in item.get("resources") or []:
        for group in res.get("files") or []:
            files.extend(f for f in (group if isinstance(group, list) else [group]) if isinstance(f, dict))
    want = "video/mp4" if media == "video" else "image/jpeg"
    pool = [f for f in files if f.get("mimetype") == want and f.get("url")]
    if not pool:
        return None
    return max(pool, key=lambda f: (int(f.get("width") or 0) * int(f.get("height") or 0), int(f.get("size") or 0)))


class LocAdapter(BaseAdapter):
    name = "loc"
    media = {"video", "image"}
    keyword_words = 3  # loc.gov search matches every word
    classes = frozenset({"archive"})
    matches_description = True  # loc.gov search matches item descriptions and subjects, not only titles

    def timeout(self, settings: Settings) -> float:
        """loc.gov search often takes 20 to 40 s; a short timeout loses most of its results."""
        return max(settings.sources.timeout_s, 60.0)

    def search(self, query: str, media: Media, n: int, settings: Settings,
               shot: Optional[Shot] = None) -> list[RawResult]:
        url = FILMS if media == "video" else PHOTOS
        for q in base.archive_queries(query, self.keyword_words):  # each form only when the one before it finds nothing
            data = base.http_get_json(url, params={"q": q, "fo": "json", "c": max(n, 5)}, headers=ACCEPT,
                                      timeout=self.timeout(settings))
            res = parse_search(data, media)
            if res:
                return res[:n]
        return []

    def fetch(self, raw: RawResult, out_dir: Path, shot: Shot, settings: Settings) -> list[Candidate]:
        item = base.http_get_json(raw.page_url.rstrip("/") + "/", params={"fo": "json"}, headers=ACCEPT,
                                  timeout=self.timeout(settings))
        f = best_resource(item, raw.media)
        if f:
            raw = raw.model_copy(update={"download_url": f["url"], "width": int(f.get("width") or raw.width),
                                         "height": int(f.get("height") or raw.height),
                                         "extra": {**raw.extra, "size": float(f.get("size") or 0)}})
        if not raw.download_url:
            return []
        if raw.media == "video":
            ext = ".mp4"
            src = base.cached_video(raw.download_url, ext, settings, shot.duration, size=raw.extra.get("size", 0.0),
                                    shot=shot, title=raw.title)
        else:
            ext, src = ".jpg", cached_download(raw.download_url, ".jpg", settings, max_bytes=base.MAX_IMAGE_BYTES)
        dst = link_into(src, out_dir, f"loc_{base.url_hash(src.name)}{ext}")
        spans = base.cut_clips(base.focused_scenes(dst, shot, settings, raw.download_url, raw.title), shot.duration,
                               max_clips=3) if raw.media == "video" else None
        return make_candidates(raw, dst, shot, settings, spans=spans)
