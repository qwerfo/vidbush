"""Reply cache: every LLM and vision reply stored under a hash of role, model, prompt and images.

Principle: a model call whose inputs have not changed is answered from disk, so a replay of a run with
unchanged prompts costs nothing and returns the same decisions.

- Key: sha256 of role, model (its canonical name, so a relay's spelling of the same model shares the key),
  system prompt, user prompt (text or the image parts, whose base64 data is
  part of the prompt) and the call options that change the reply (json mode, temperature).
- The n-th identical request in one process is answered by the n-th stored reply in occurrence order (a
  map keyed by occurrence, never a list). A failed attempt stores nothing, so gaps are skipped: files written
  before one lookup per request held a provider's failed attempt as an empty occurrence, and a replay asking
  for occurrence 0 missed the reply stored at 1. A caller that retries the same prompt gets the next stored
  reply on replay, and a live call when none is left, so retries never loop on one cached answer.
- fresh=True asks live and overwrites the stored reply for that occurrence.
- One writer per key at a time inside a process; two processes writing the same key at the same moment
  can lose one reply (shortcut: a thread lock only; add a file lock if runs ever share prompts in parallel).
- Only real replies are stored (never mock output, never None).
- forget() drops a reply its caller refused for good: the counters start again in every process, so a refused
  reply left in the store is what each later run is served first.
- Files live beside the source cache (settings.reply_cache_folder): <folder>/<role>/<key[:2]>/<key>.json.
- Switch: settings.reply_cache (config reply_cache, env VIDBUSH_REPLY_CACHE=0, CLI --no-reply-cache).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

VERSION = 1  # part of every key: bump only when the key itself changes, not the file format


def canonical_model(model: str) -> str:
    """One name per model across relays: 'anthropic/claude-sonnet-5.5' and 'claude-sonnet-5-5' are one model,
    so a change of provider for the same model never misses a stored reply by itself."""
    m = str(model or "").strip().lower().split("/")[-1].split(":")[0]
    return m.replace(".", "-").replace("_", "-")


def request_key(role: str, model: str, system: str, user: Any, options: dict[str, Any]) -> str:
    """Stable hash of everything that decides the reply."""
    blob = json.dumps({"v": VERSION, "role": role, "model": model, "system": system, "user": user,
                       "options": options}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ReplyCache:
    """Disk store of replies with a per-process occurrence counter per key."""

    def __init__(self, folder: Path, enabled: bool = True) -> None:
        self.folder = Path(folder)
        self.enabled = enabled
        self._lock = threading.Lock()
        self._served: dict[str, int] = {}  # key -> replies already handed out in this process
        self.hits = 0
        self.stores = 0

    def replay(self) -> None:
        """Serve every stored reply from its first occurrence again, as a new process does."""
        with self._lock:
            self._served.clear()

    def _path(self, role: str, key: str) -> Path:
        return self.folder / (role or "any") / key[:2] / f"{key}.json"

    def _read(self, role: str, key: str) -> dict[str, Any]:
        p = self._path(role, key)
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def take(self, role: str, key: str, fresh: bool = False) -> tuple[int, Optional[Any]]:
        """(occurrence index, stored reply or None). The index is reserved for this request.

        fresh=True never serves a stored reply (the caller wants a new one) but still reserves the index,
        so the live reply is stored as the next occurrence."""
        with self._lock:
            n = self._served.get(key, 0)
            self._served[key] = n + 1
        if not self.enabled or fresh:
            return n, None
        replies = _as_map(self._read(role, key).get("replies"))
        slot = _slot(replies, n)
        if slot in replies:
            with self._lock:
                self.hits += 1
            return n, replies[slot]
        return n, None

    def take_any(self, role: str, keys: list[str], fresh: bool = False) -> tuple[dict[str, int], Optional[Any]]:
        """One logical request looked up under several keys (every provider of the role, canonical first, then
        the older per-spelling keys): each key reserves its next occurrence, whether or not anything is served,
        so a run and its replay advance every counter alike; the first key holding its occurrence answers."""
        keys = list(dict.fromkeys(keys))
        with self._lock:
            ns = {k: self._served.get(k, 0) for k in keys}
            for k in keys:
                self._served[k] = ns[k] + 1
        if not self.enabled or fresh:
            return ns, None
        for k in keys:
            replies = _as_map(self._read(role, k).get("replies"))
            slot = _slot(replies, ns[k])
            if slot in replies:
                with self._lock:
                    self.hits += 1
                return ns, replies[slot]
        return ns, None

    def put(self, role: str, model: str, key: str, n: int, value: Any, overwrite: bool = False,
            provider: str = "") -> None:
        """Store a live reply as occurrence n (a filled occurrence is kept unless overwrite), with the provider
        that answered, so a provider's replies can be found again (quarantined) without dates."""
        if not self.enabled or value is None:
            return
        p = self._path(role, key)
        with self._lock:
            data = self._read(role, key) or {"role": role, "model": model, "replies": {}}
            replies = data["replies"] = _as_map(data.get("replies"))
            slot = _slot(replies, n)
            if slot in replies and not overwrite:
                return
            replies[slot] = value
            if provider:
                data.setdefault("providers", {})[slot] = provider
            data["ts"] = time.time()
            if _write(p, data):
                self.stores += 1

    def forget(self, role: str, key: str, value: Any) -> None:
        """Drop the stored replies of this request that equal value; its other replies stay."""
        if not self.enabled:
            return
        with self._lock:
            data = self._read(role, key)
            replies = _as_map(data.get("replies"))
            keep = {slot: v for slot, v in replies.items() if v != value}
            if len(keep) < len(replies):
                data["replies"] = keep
                _write(self._path(role, key), data)


def _write(p: Path, data: dict[str, Any]) -> bool:
    """Replace p with data in one step; False when it could not be written (the old file stays)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        tmp.unlink(missing_ok=True)
        return False
    for attempt in range(5):  # Windows: a reader holding the file makes os.replace fail briefly
        try:
            os.replace(tmp, p)
            return True
        except PermissionError:
            time.sleep(0.05 * (attempt + 1))
        except OSError:
            break
    tmp.unlink(missing_ok=True)
    return False


def _slot(replies: dict[str, Any], n: int) -> str:
    """Occurrence n's stored index: the n-th stored reply in order, else the next free index after them."""
    have = sorted(int(k) for k in replies if str(k).isdigit())
    if n < len(have):
        return str(have[n])
    return str(max(have[-1] + 1 + n - len(have), n) if have else n)


def _as_map(replies: Any) -> dict[str, Any]:
    """Replies by occurrence index; files written before the map format hold a plain list."""
    if isinstance(replies, list):
        return {str(i): v for i, v in enumerate(replies)}
    return dict(replies) if isinstance(replies, dict) else {}


def default_folder(source_cache_folder: str) -> str:
    """Beside the source cache: <parent of source cache>/reply_cache."""
    return str(Path(source_cache_folder).parent / "reply_cache")
