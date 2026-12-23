"""write_json: a reader that holds the file open delays the write, never fails it."""
import threading
import time

import pytest

from vidbush import util
from vidbush.util import read_json, write_json


def test_write_json_waits_for_a_reader(tmp_path):
    path = write_json(tmp_path / "state.json", {"n": 1})
    opened = threading.Event()

    def reader():
        with path.open(encoding="utf-8"):
            opened.set()
            time.sleep(0.3)
    t = threading.Thread(target=reader)
    t.start()
    opened.wait()
    write_json(path, {"n": 2})
    t.join()
    assert read_json(path) == {"n": 2} and [p.name for p in tmp_path.iterdir()] == ["state.json"]


def test_write_json_gives_up_without_leaving_a_temp_file(tmp_path, monkeypatch):
    path = write_json(tmp_path / "state.json", {"n": 1})
    monkeypatch.setattr(util.time, "sleep", lambda s: None)

    def locked(src, dst):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(util.os, "replace", locked)
    with pytest.raises(PermissionError):
        write_json(path, {"n": 2})
    assert read_json(path) == {"n": 1} and [p.name for p in tmp_path.iterdir()] == ["state.json"]


def test_write_json_flushes_to_disk_before_the_rename(tmp_path, monkeypatch):
    order = []
    fsync, replace = util.os.fsync, util.os.replace
    monkeypatch.setattr(util.os, "fsync", lambda fd: (order.append("fsync"), fsync(fd)))
    monkeypatch.setattr(util.os, "replace", lambda a, b: (order.append("replace"), replace(a, b)))
    write_json(tmp_path / "state.json", {"n": 1})
    assert order == ["fsync", "replace"]
