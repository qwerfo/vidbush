"""The graphics reel covers every layout and shows a drop or a crash instead of hiding it."""
from vidbush.mg import reel
from vidbush.models import PANEL_LAYOUT_KINDS, LayoutKind


def test_every_layout_and_presentation_has_a_case():
    kinds = {LayoutKind(reel.KIND_OF.get(c, c)) for c in reel.CASES}
    assert kinds == set(LayoutKind)
    for c in reel.CASES:
        want = 4 if LayoutKind(reel.KIND_OF.get(c, c)) in PANEL_LAYOUT_KINDS else 1
        assert len(reel.presentations(c)) == want and set(reel.CASES[c]) == set(reel.LENGTHS)


def test_a_case_draws_real_frames_and_a_crash_is_a_finding(tmp_path, monkeypatch):
    pics = reel.make_pictures(tmp_path)
    rec = reel.run_case("equals_card", "full", "short", "light", pics, tmp_path, 640, 360)
    assert rec["shown"] == "full" and (tmp_path / "frames" / rec["frames"]["complete"][0]).stat().st_size > 1000
    from vidbush.mg.layouts import stage
    monkeypatch.setattr(stage, "make_job", lambda *a, **k: 1 / 0)
    bad = reel.run_case("equals_card", "full", "short", "light", pics, tmp_path, 640, 360)
    assert bad["shown"] == "CRASHED" and "ZeroDivision" in bad["error"]
