"""kind_flags: the wrong kind of material read from free metadata (synthetic titles)."""

import pytest

from vidbush.source.kind import kind_flags


@pytest.mark.parametrize(
    "title, author, description",
    [
        ("River Crossing 1940: How 300,000 Soldiers Escaped", "Some Channel", ""),
        ("The Harbour Explained", "Some Channel", ""),
        ("Top 10 Lost Ships", "Some Channel", ""),
        ("The Valley in 12 Minutes", "Some Channel", ""),
        ("Why the Bridge Was Never Finished", "Some Channel", ""),
        ("The Battle of the River (WW2 Documentary)", "Some Channel", ""),
        ("Night Harbour (Official Music Video)", "A Band", ""),
        ("Harbour Town Council Meeting", "City Office", ""),
        ("Old Harbour Ambience ASMR", "Calm Sounds", ""),
        ("The Long Retreat", "Simple Past History", ""),
        ("The Long Retreat", "Some Channel", "A story told in pictures #documentary"),
        ("POV: You Are a Soldier on the Beach", "Some Channel", ""),
        ("Sea Image", "The Band - Topic", ""),
    ],
)
def test_other_edit_hits(title, author, description):
    assert "other_edit" in kind_flags(title, description, author, "youtube")


@pytest.mark.parametrize(
    "title, author, description",
    [
        ("Harbour (2017) - The Night Bombing Scene (4/10)", "Clip Channel", ""),
        ("Harbour - Official Trailer", "Studio", ""),
        ("Harbour (1958 film)", "Someone", ""),
        ("The Little Boats - Harbour", "Some Channel", "Source - Harbour (2017 Film)"),
        ("Harbour Town S01E02", "Someone", ""),
        ("Harbour Full Movie", "Someone", ""),
        ("Harbour - The Mole", "Someone", "ALL THE COPYRIGHTS OF THIS VIDEO IS OWNED BY a studio"),
        ("Harbour Ending", "Cinema Scenes", ""),
    ],
)
def test_feature_film_hits(title, author, description):
    assert "feature_film" in kind_flags(title, description, author, "youtube")


@pytest.mark.parametrize(
    "title",
    ["Alaska Vlog Day 3", "We Visited the Harbour", "A Day in the Life of a Fisherman", "Spending 5 Days In A Remote Village"],
)
def test_vlog_hits(title):
    assert "vlog" in kind_flags(title, "", "Someone", "youtube")


@pytest.mark.parametrize(
    "title, author, source, description",
    [
        # Period records and archive catalogue words are primary material.
        ("Newsreel: Evacuation of troops, 1940", "", "archive", ""),
        ("Prelude to War 1942 War Department documentary film (Full Film)", "", "archive", ""),
        ("Documentary film on Arctic air routes 1942", "PeriscopeFilm", "archive", "This brief drama film created during WW2"),
        ("TV Newsroom Early 1960s", "A Station", "archive", "a compilation starring the newsroom staff"),
        ("Interview with a veteran, 1946", "US National Archives", "nara", ""),
        ("How to Fly a Glider (1943)", "US National Archives", "nara", ""),
        ("Street scene, Nome, Alaska, 1900", "Unknown author", "wikimedia", ""),
        ("Expedition 30 Inflight Interview", "JSC", "nasa", ""),
        # Primary footage on an upload platform.
        ("Evacuation Ends - 1940 | Today In History", "British Newsreel Archive", "youtube", ""),
        ("Troops are rescued from ships during evacuation. HD Stock Footage", "Footage Vault", "youtube", ""),
        ("Bush plane landing on a gravel bar", "A Pilot", "youtube", ""),
        ("Ice breaking time lapse", "Coast Guard", "youtube", ""),
        # Stock captions and keyword lists.
        ("Road, cargo, trailer", "someone", "pixabay", ""),
        ("Rural airfield and wooden building scene", "someone", "pexels", ""),
        ("Along the trail - Alaska", "A Photographer - Alaska", "openverse", ""),
    ],
)
def test_primary_material_is_not_flagged(title, author, source, description):
    assert kind_flags(title, description, author, source) == []


def test_archive_still_flags_unambiguous_modern_formats():
    assert kind_flags("Snow Movie (2002)", "Snow Movie is a 2002 comedy film about", "", "archive") == ["feature_film"]
    assert kind_flags("Band - Song (Official Lyric Video)", "", "Band", "archive") == ["other_edit"]
    assert kind_flags("Film | VFX Breakdown (2020)", "", "", "archive") == ["feature_film"]


def test_tags_and_empty_input():
    assert kind_flags("Harbour", tags=["#shorts"], source="youtube") == ["other_edit"]
    assert kind_flags("") == []
