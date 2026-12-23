"""The prompt set switch: off by default, one setting turns the rewritten set on."""
import pytest

from vidbush import prompt_set
from vidbush.config import load_settings


def test_default_is_original(tmp_path, monkeypatch):
    monkeypatch.delenv("VIDBUSH_PROMPT_SET", raising=False)
    s = load_settings(root=tmp_path, use_dotenv=False)
    assert s.prompt_set == "" and prompt_set.active() == ""
    assert prompt_set.choose("old", fable1="new") == "old"


def test_setting_switches_and_resets(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDBUSH_PROMPT_SET", "fable1")
    try:
        assert load_settings(root=tmp_path, use_dotenv=False).prompt_set == "fable1"
        assert prompt_set.choose("old", fable1="new") == "new"
        assert prompt_set.choose("old") == "old"  # a set without a version of this prompt gets the original
    finally:
        prompt_set.use("")
    with pytest.raises(ValueError):
        prompt_set.use("nope")


def test_fit_covers_the_judge_only():
    """Every other prompt, and every record stored per prompt set, is the original one under fit."""
    prompt_set.use("fit")
    try:
        assert prompt_set.active() == "fit" and prompt_set.choose("old", fable1="new") == "old"
    finally:
        prompt_set.use("")
