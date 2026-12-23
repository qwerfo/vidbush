"""House rule: movement eases and settles, nothing overshoots and comes back."""
from pathlib import Path

import vidbush.mg


def test_no_graphic_bounces():
    here = Path(vidbush.mg.__file__).parent
    users = [f.name for f in here.rglob("*.py") if f.name != "easing.py" and "ease_out_back" in f.read_text(encoding="utf-8")]
    assert users == []
