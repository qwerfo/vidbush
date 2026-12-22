"""A script word spelled for the voice is spoken as written for it and shown in its correct spelling."""
from __future__ import annotations

from vidbush.models import Script, Word
from vidbush.render.captions import shown_words
from vidbush.script.parser import parse_script

TEXT = """# The Road to {Leel|Lille}

The army fell back from {Leel|Lille} in May. Leel's gates were shut, and nobody left.

They met at {Go Dahl Ming|Godalming}, and Leelah waited there for the last train home.
"""


def test_the_voice_reads_the_spoken_spelling_and_titles_show_the_written_one():
    s = parse_script(TEXT)
    said = " ".join(b.text for b in s.beats())
    assert "from Leel in May" in said and "Go Dahl Ming," in said and "{" not in said and "Lille" not in said
    assert s.shown == {"Leel": "Lille", "Go Dahl Ming": "Godalming"}
    assert "Lille" in s.title and "Leel" not in s.title
    assert Script.model_validate_json(s.model_dump_json()).shown == s.shown  # survives the stage files


def test_captions_show_the_written_spelling_on_the_spoken_words_time():
    s = parse_script(TEXT)
    toks = " ".join(b.text for b in s.beats()).split()
    words = [Word(text=t, start=float(i), end=i + 0.9) for i, t in enumerate(toks)]
    out = shown_words(words, s.shown)
    text = " ".join(w.text for w in out)
    assert "from Lille in May." in text and "Lille's gates" in text and "at Godalming, and Leelah" in text
    g = next(w for w in out if w.text == "Godalming,")
    i = toks.index("Go")
    assert (g.start, g.end) == (float(i), i + 2.9)
    assert shown_words(words, {}) == words


def test_a_script_without_pairs_is_unchanged():
    s = parse_script("The army fell back in May {cut to map} and nobody left the town before the morning came.")
    assert s.shown == {} and "map" not in s.beats()[0].text
