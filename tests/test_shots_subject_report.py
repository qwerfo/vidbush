"""The free subject report: which sentence a shot's subject came from, and whether it is the one being spoken."""
from __future__ import annotations

from vidbush.models import Shot, ShotList, ShotType, VisualIdea, Word
from vidbush.shots import report as R


def say(text: str, beat: str = "b001", at: float = 0.0, step: float = 0.5) -> list[Word]:
    return [Word(text=t, start=at + k * step, end=at + k * step + 0.4, beat_id=beat) for k, t in enumerate(text.split())]


def shot(k: int, start: float, end: float, intent: str) -> Shot:
    return Shot(id=f"shot_{k:03d}", beat_id="b001", start=start, end=end, duration=end - start,
                type=ShotType.footage, intent=intent)


def test_a_shot_is_right_only_while_its_own_sentence_is_spoken() -> None:
    words = say("The baker lit the oven before dawn. The miller loaded forty sacks of flour.")
    ideas = [VisualIdea(beat_id="b001", family="footage", intent="Baker at a glowing oven", anchor="lit the oven"),
             VisualIdea(beat_id="b001", family="still", intent="Miller with sacks", anchor="forty sacks")]
    sl = ShotList(project_id="p", duration=7.0, shots=[
        shot(1, 0.0, 3.5, "Miller with sacks"), shot(2, 3.5, 5.0, "Miller with sacks"),
        shot(3, 5.0, 7.0, "Archival footage of people, 1950s.")])
    table = R.rows(sl, ideas, words, {"b001": (0.0, 7.0)})
    assert [r["class"] for r in table] == [R.NEIGHBOUR, R.RIGHT, R.TEMPLATE]
    assert table[0]["from_sentence"].startswith("The miller")
    assert R.shares(table) == {"neighbour": 50.0, "right": 21.4, "template": 28.6}


def test_a_template_names_nothing() -> None:
    assert R.is_template("Footage of a bay, 2020s.")
    assert R.is_template("Close detail photograph of a sea.")
    assert not R.is_template("Historical photograph of a canal at Suez, 1950s.")
    assert not R.is_template("Medium shot of a baker loading an oven")
