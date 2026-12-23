"""scripts/judge_blind_replay.py: the join of blind marks and pictures, the bands, and a dry run that calls nothing."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from test_judge_director import cand, shot, shotlist
from vidbush import prompt_set
from vidbush.config import REPO_ROOT
from vidbush.models import SourceKind

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import judge_blind_replay as M  # noqa: E402


@pytest.fixture
def blind_run(tmp_path: Path) -> Path:
    """alaska: one picture under two rows, an AI still, a picture with no file; dunkirk: nothing."""
    def write(name: str, data: Any) -> None:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    shots = [shot(0, cands=[cand("shot_000", 1, 1, score=80.0)], selected="shot_000_local_1"),
             shot(1, cands=[cand("shot_001", 1, 2, score=90.0, source=SourceKind.ai_image)], selected="shot_001_local_1"),
             shot(2, cands=[cand("shot_002", 1, 3, score=40.0, keyframes=[str(tmp_path / "gone.jpg")])],
                  selected="shot_002_local_1")]
    write("run/alaska_open/rendered_r2.json", shotlist(shots).model_dump_json())
    rows = [("alaska_open_001", "shot_000", 2.0, "wrong"), ("alaska_open_002", "shot_000", 3.0, "fits"),
            ("alaska_open_003", "shot_001", 4.0, "fits"), ("alaska_open_004", "shot_002", 5.0, "loose")]
    write("keys/alaska_v3_r2.json", {r: {"letters": {"A": "v2", "B": "hybrid"}, "seconds": sec,
                                         "shots": {"v2": "shot_009", "hybrid": sid}} for r, sid, sec, _ in rows})
    write("verdicts_alaska_v3_r2.json", {"verdicts": [{"row": r, "A": "none", "B": m} for r, _s, _n, m in rows]})
    write("keys/dunkirk_v3_r2.json", {})
    write("verdicts_dunkirk_v3_r2.json", {"verdicts": []})
    return tmp_path


def test_a_dry_run_counts_unique_pictures_and_calls_nothing(blind_run, monkeypatch, capsys):
    from vidbush.providers.seats import Seats
    monkeypatch.setattr(Seats, "__init__", lambda *a, **k: pytest.fail("a dry run builds no seats"))
    assert M.main([str(blind_run)]) == 0
    out = capsys.readouterr().out
    assert "3 marked rows, 2 picture and shot pairs, 1 with a keyframe to judge" in out
    assert "missing keyframes: alaska_open shot_002 shot_002_local_1" in out
    assert ">= 70: fits 3.0 s, loose 0.0 s, wrong 2.0 s" in out and "<  70: fits 0.0 s, loose 5.0 s" in out
    assert "prompt set fit: 1 calls" in out and prompt_set.active() == ""


def test_a_live_run_judges_each_pair_once_per_prompt_set_under_the_cap(blind_run, monkeypatch, capsys):
    from vidbush.providers.seats import Seats
    caps, sets = [], []

    def vision_json(self, *a: Any, **k: Any) -> dict[str, Any]:
        caps.append(self.cost_cap)
        sets.append(prompt_set.active())
        return {"fit": "loose", "score": 75, "reason": "r", "rejects": []}

    monkeypatch.setattr(Seats, "is_real", lambda self, role: True)
    monkeypatch.setattr(Seats, "vision_json", vision_json)
    load = M.load_settings  # never the operator's keys in a test
    monkeypatch.setattr(M, "load_settings", lambda root, use_dotenv: load(root, use_dotenv=False))
    assert M.main([str(blind_run), "--live"]) == 0
    assert sets == list(prompt_set.KNOWN) and set(caps) == {0.5}
    out = capsys.readouterr().out
    assert "prompt set default\n  >= 70: fits 3.0 s, loose 0.0 s, wrong 2.0 s" in out
    assert "prompt set fit\n  >= 70: fits 0.0 s, loose 0.0 s, wrong 0.0 s\n  <  70: fits 3.0 s" in out


def test_a_marked_set_loads_with_its_own_frames_and_an_unscored_picture_is_not_a_low_one(tmp_path, capsys):
    s = shot(0, cands=[cand("shot_000", 1, 1, keyframes=["frames/m001_0.jpg"])], selected="shot_000_local_1")
    (tmp_path / "frames").mkdir()
    (tmp_path / "frames" / "m001_0.jpg").write_bytes(b"x")
    pair = {"id": "m001", "film": "a_film", "seconds": 4.0, "shot": s.model_dump(mode="json")}
    (tmp_path / "pairs.json").write_text(json.dumps([pair]), encoding="utf-8")
    (tmp_path / "marks.json").write_text(json.dumps([{"id": "m001", "mark": "fits"}]), encoding="utf-8")
    [row] = M.load_marks(tmp_path)
    assert (row.passage, row.mark, row.seconds) == ("a_film", "fits", 4.0) and Path(row.cand.keyframes[0]).exists()
    assert M.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "1 marked rows, 1 picture and shot pairs, 1 with a keyframe to judge" in out and "not judged: 4.0 s" in out
