"""With no editor answer the still's prompt keeps whose army it is and where the film is, and drops people."""
import pytest

from vidbush.visuals import ai_images as A


@pytest.mark.parametrize("text, gone", [
    ("Wide shot of German tanks idling in flat fields", []),
    ("British and French soldiers passing each other on a road", []),
    ("Royal Navy ratings crewing a small boat, White Ensign flying", []),
    ("A French officer beside Winston Churchill on a pier", ["Winston Churchill"]),
    ("A crowd around Hermann Goering at a table", ["Hermann Goering"]),
    ("Portrait of General Sherman standing by a tent", ["General Sherman"]),
    ("Ruins behind Daniel French at a desk", ["Daniel French"]),
    ("Two boys and Brian at a table", ["Brian"]),
])
def test_sides_and_services_stay_and_people_go(text, gone):
    assert A.guess_private_names(text) == gone


def test_a_place_the_narration_goes_to_stays_without_its_preposition():
    assert A.guess_private_names("A typed naval file, Dover 1940", None, "The plan was made at Dover.") == []
    assert A.places_named("A typed naval file, Dover 1940", "The plan was made at Dover.") == ["Dover"]


def test_the_place_named_most_is_the_films_place():
    story = "Men waited at Dunkirk. Ships came to Dunkirk by night. In Lille they fought on. Dunkirk fell in June."
    assert A.main_place(story) == "Dunkirk"
    assert A.main_place("They sailed from Dover once.") == ""


@pytest.mark.parametrize("text, name", [
    ("Soldiers on the beach salute Montgomery", "Montgomery"), ("Troops around Jackson at a breastwork", "Jackson"),
    ("Officers around Wellington on a ridge", "Wellington"), ("Maps spread out in Wellington's tent", "Wellington"),
    ("Portrait of Victoria on a throne", "Victoria")])
def test_a_surname_that_is_also_a_town_is_removed(text, name):
    assert name in A.guess_private_names(text) and A.places_named(text) == []


def test_a_rank_in_the_narration_makes_the_name_a_person_and_a_visit_makes_it_a_town():
    story = "Orders came from Montgomery that night. General Montgomery had slept two hours."
    assert A.guess_private_names("Staff cars wait for Montgomery", None, story) == ["Montgomery"]
    assert A.guess_private_names("Buses wait in Montgomery at dawn") == []
    assert A.guess_private_names("Smoke over Dunkirk", None, "The men waited at Dunkirk.") == []
    for text in ("White chalk cliffs of Dover", "A bombed Lille street", "Small boats off Dunkirk"):
        assert A.guess_private_names(text) == []
