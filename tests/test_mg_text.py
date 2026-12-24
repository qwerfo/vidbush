"""Long labels wrap, or are shortened after a whole word: never an ellipsis inside a word."""
import pytest

from vidbush.mg.textdraw import ELLIPSIS, fit_text, text_width

LONG = "First deputy commissioner for inland waterways and harbour defences of the northern provinces"


@pytest.mark.parametrize("width", [180, 260, 340, 520, 700])
@pytest.mark.parametrize("lines", [1, 2, 3])
def test_shortening_keeps_whole_words(width, lines):
    f, ln = fit_text(LONG, "Medium", 60, width, lines, 40)
    assert len(ln) <= lines and all(text_width(s, f) <= width for s in ln)
    words = " ".join(ln).replace("- ", "").split()
    if words[-1] == ELLIPSIS:
        words.pop()
        assert words[-1].lower() not in {"for", "and", "of", "the"}
    elif words[-1].endswith("."):  # one word too wide for its line: abbreviated
        assert LONG.split()[len(words) - 1].startswith(words.pop()[:-1])
    assert words == LONG.split()[:len(words)]


def test_a_word_wider_than_its_column_is_hyphenated():
    f, ln = fit_text("Featherstonehaugh", "Bold", 60, 300, 2, 50)
    assert len(ln) == 2 and ln[0].endswith("-") and ln[0][:-1] + ln[1] == "Featherstonehaugh"


def test_a_long_name_is_shown_whole(tmp_path):
    from vidbush.mg import reel
    from vidbush.mg.layouts import comp_class, stage
    seen = {}

    def grab(job, out, alpha=False):
        comp = comp_class(job.spec.kind)(job, job.width, job.height)
        seen["lines"] = comp.balanced("Wilhelmina Featherstonehaugh Montgomery", 120, "paper", 0.45 * comp.W, 56, 0.0, "Bold",
                                      caps=False).h / comp.fs(56, 56)
        comp.close()
        out.write_bytes(b"x")
        return 0.0
    keep = stage.render_full
    stage.render_full = grab
    try:
        pics = reel.make_pictures(tmp_path)
        shot, nar = reel.build_shot("name_card", "full", "long", "dark", pics)
        from vidbush.models import ShotList
        stage.render_shot_layouts(ShotList(project_id="p", duration=shot.duration, shots=[shot]),
                                  reel._ctx(nar, tmp_path, 1280, 720))
    finally:
        stage.render_full = keep
    assert seen["lines"] > 3  # three full lines, no cut
