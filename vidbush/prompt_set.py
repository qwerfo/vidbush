"""Prompt set switch: which version of each model instruction is sent.

Principle: a rewritten prompt lives beside the one it replaces and is chosen by one setting, so a new
wording can be compared with the old one on the same inputs and switched back without a code change.

- Setting: settings.prompt_set (config prompt_set, env VIDBUSH_PROMPT_SET). Empty = the original prompts.
- load_settings() calls use(); prompt builders call choose(OLD, fable1=NEW) when they build the text,
  never at import time, so the setting is read on every call.
- A set that has no version of a prompt gets the original, so a set can cover some prompts only.
- "fit" covers the picture judge only (judge/judge.py): the fable1 judge text with the source record of a real
  picture; the judge names the moment and answers four checks (subject, action, place, time), and code holds the
  score of a real picture by those answers and the fit it named. Off by default: docs/DECISIONS.md, "Judge that
  means it", has the test.
- The reply cache key holds the prompt text, so the two sets never share stored replies.
- shortcut: one active set per process, pass the name through ctx if two sets must run in one process.
"""
from __future__ import annotations

from typing import TypeVar

T = TypeVar("T")

KNOWN = ("", "fable1", "fit")

_active = ""


def use(name: str) -> None:
    """Make one prompt set active for this process. Unknown names fail here, not as a silent fallback."""
    global _active
    name = (name or "").strip()
    if name not in KNOWN:
        raise ValueError(f"unknown prompt_set {name!r}; known: {', '.join(n or '(empty)' for n in KNOWN)}")
    _active = name


def active() -> str:
    return _active


def choose(original: T, **versions: T) -> T:
    """The active set's version of a prompt, or the original when the set has none."""
    return versions.get(_active, original)
