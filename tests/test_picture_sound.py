"""Sound matched to the picture: the matcher, the beds, the event effects, the guards and the planned mix."""
from __future__ import annotations

import json
import random
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from vidbush.audio import library, mixer, music, own_sound, picture_plan as pp, picture_sound as ps, sound_plan as sp
from vidbush.audio.library import Sound
from vidbush.audio.loudness import SR, read_audio, write_audio
from vidbush.config import REPO_ROOT
from vidbush.models import (Beat, Brand, Candidate, Narration, Scene, Script, Shot, ShotList, StyleProfile, Word)
from vidbush.util import NullLogger, run


def snd(sid: str, key: str, name: str, depicts: str, suits: str = "", category: str = "bed", **kw: Any) -> Sound:
    where = {"place": key} if category == "bed" else {"effect": key}
    return Sound(id=sid, file=f"{sid}.wav", category=category, name=name, depicts=depicts, suits=suits, seconds=30,
                 loudness_lufs=-30.0, **where, **kw)


WIND = snd("wind", "snow_wind", "Snow and ice, cold wind", "cold steady wind over snow and ice", "snow wind scenes",
           prompt="A wide snowfield in winter. A cold steady wind moving over snow and ice.")
SHIP = snd("ship", "ship_engine", "Ship engine under way", "Heard from the deck of a steamship. The low engine of the "
           "ship and water along the hull. No music, no speech.", "ships and steamers under way at sea")
CROWD = snd("crowd", "crowd", "Crowd cheering outdoors", "A large crowd cheering and clapping in a square",
            "celebrations and parades with a crowd")
ROAD = snd("road", "road", "Cars passing on a distant highway", "Heard outdoors. Cars passing on a highway. Set in the "
           "present day, small-town America.", "roadsides beside a highway")
OFFICE = snd("office", "interior_quiet", "Private office, chair creak", "Heard inside an office. A chair creaking.",
             "private offices with the door closed")
BEDS = [WIND, SHIP, CROWD, ROAD, OFFICE]


def cand(shows: str = "", title: str = "", media: str = "video", source: str = "archive", **kw: Any) -> Candidate:
    """shows is what the judge said it saw."""
    return Candidate(id="c", source=source, media=media, title=title, judge_reason=shows, score=80, **kw)


def shot(i: int, start: float, end: float, c: Candidate | None, scene: str = "s1", kind: str = "footage",
         **kw: Any) -> Shot:
    return Shot(id=f"shot_{i:03d}", beat_id="b1", scene_id=scene, start=start, end=end, duration=end - start,
                type=kind, intent=kw.pop("intent", "a picture"), candidates=[c] if c else [],
                selected=c.id if c else None, **kw)


def said(text: str, start: float, end: float) -> list[Word]:
    ws = text.split()
    step = (end - start) / len(ws)
    return [Word(text=w, start=start + i * step, end=start + (i + 0.8) * step) for i, w in enumerate(ws)]


def heard(c: Candidate, spoken: str = "") -> list[str]:
    v = ps.view_of(shot(1, 0, 10, c), said(spoken, 0, 10) if spoken else [])
    return [f.sound.id for f in ps.fits(v, BEDS, ps.subjects(BEDS))]


# ---------------------------------------------------------------- the matcher


def test_the_picture_is_matched_with_what_a_sound_depicts() -> None:
    assert heard(cand("A dog team crosses a snowfield")) == ["wind"]
    assert heard(cand("Large steamer, engines running, under way")) == ["ship"]
    assert heard(cand("Crowds cheering on the quay")) == ["crowd"]
    assert heard(cand("Windows of an empty building")) == []  # window is not wind
    assert heard(cand("A man at a door")) == []  # the door is only a detail of the office sound
    assert heard(cand("The parade, no crowd in view")) == []  # what the judge says is missing is not shown


def test_spoken_words_never_bring_in_a_sound_the_picture_does_not_show() -> None:
    assert heard(cand("A hospital nurse holds a vial"), "the crowd cheering as the ship came in") == []


def test_a_video_title_is_weaker_than_what_the_judge_saw() -> None:
    title = cand("", title="Life in Alaska: snow")
    assert heard(title) == [] and heard(title, "then came the snow") == ["wind"]  # the voice supports it
    assert heard(cand("A street with cars on the highway", title="Alaska snow and ice")) == ["road", "wind"]
    assert heard(cand("", title="Sailors in the snow", media="image")) == ["wind"]  # a photograph's own title


def test_refused_made_and_paper_pictures_show_nothing_to_hear() -> None:
    assert heard(cand("A snowfield", reject_reason="wrong_subject")) == []
    assert heard(cand("A snowfield", source="ai_image", media="image")) == []
    assert heard(cand("Newspaper front page about snow and ice")) == []
    assert heard(cand("Painting of a ship in the snow")) == []
    card = shot(1, 0, 5, cand("A snowfield"), kind="motion_graphic")
    assert ps.view_of(card, []).why_not == "a full frame graphic"


def test_a_word_said_by_every_sound_counts_for_little() -> None:
    w = ps.subjects(BEDS + [snd("x", "gale", "Gale", "wind"), snd("y", "field", "Field", "wind over a field")])
    assert w["wind"]["snow"] > 1.5 * w["wind"]["wind"]


# ---------------------------------------------------------------- beds and guards


def plan(shots: list[Shot], words: list[Word] = [], sounds: list[Sound] = BEDS) -> tuple[list[Any], list[Any]]:
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=shots)
    nar = Narration(audio_path="x", duration=sl.duration, words=words)
    return pp.plan_beds(pp.scene_views(sl, nar), sounds)


def spans(beds: list[Any]) -> list[tuple[str, float, float]]:
    return [(b.sound.id, b.start, b.end) for b in beds]


def test_a_snowfield_scene_shares_one_bed_across_its_cuts_and_meets_the_next() -> None:
    beds, _ = plan([shot(1, 0, 4, cand("A dog team crosses a snowfield")),
                    shot(2, 4, 7, cand("Portrait of a musher")),  # nothing to hear: the setting holds through it
                    shot(3, 7, 11, cand("Snow drifts against a cabin")), shot(4, 11, 15, cand("Sea ice to the horizon")),
                    shot(5, 15, 25, cand("A ship under way"))])
    assert spans(beds) == [("wind", 0.0, 15.0), ("ship", 15.0, 25.0)]
    assert beds[0].shots == ["shot_001", "shot_003", "shot_004"] and "snowfield" in beds[0].reason


def test_a_setting_shown_for_a_moment_gets_no_bed() -> None:
    beds, skipped = plan([shot(1, 0, 4, cand("A snowfield")), shot(2, 4, 20, cand("A clerk writes in a ledger"))])
    assert beds == [] and "flicker" in skipped[0]["why"]


def test_a_quiet_scene_gets_nothing() -> None:
    assert plan([shot(1, 0, 9, cand("A clerk writes in a ledger")), shot(2, 9, 20, cand("A child looks up"))]) == ([], [])


def test_a_sound_younger_than_the_picture_is_refused() -> None:
    street = "A road with carriages beside the highway"
    assert spans(plan([shot(1, 0, 10, cand(street, date="2015"))])[0]) == [("road", 0.0, 10.0)]
    for old in (cand(street, date="1890"), cand(street, title="Archival view")):
        beds, skipped = plan([shot(1, 0, 10, old)])
        assert beds == [] and "was not heard in" in skipped[0]["why"]
    told, _ = plan([shot(1, 0, 10, cand(street))], said("in eighteen ninety the road was mud", 0, 9))
    assert told == []  # the story's year counts as well


def test_at_a_loss_only_neutral_air_may_play() -> None:
    words = said("they buried forty men that winter", 0, 9)
    assert plan([shot(1, 0, 10, cand("Crowds cheering on the quay"))], words)[0] == []
    assert plan([shot(1, 0, 10, cand("A ship under way"))], words)[0] == []
    assert spans(plan([shot(1, 0, 10, cand("A snowfield"))], words)[0]) == [("wind", 0.0, 10.0)]
    # a crowd's bed never reaches into the shot where the loss is told
    beds, _ = plan([shot(1, 0, 10, cand("Crowds cheering")), shot(2, 10, 12, cand("A letter lies open")),
                    shot(3, 12, 30, cand("Crowds cheering"))], said("then the telegram: every man had drowned", 26, 30))
    assert spans(beds) == [("crowd", 0.0, 10.0)]


def test_a_sound_never_contradicts_the_season_hour_or_side_of_the_door() -> None:
    river = snd("river", "river", "River with insects", "A river flowing past. Insects by day.", "riverbanks")
    for shows, heard_ in (("A river between hills", True), ("A frozen river", False), ("The river at night", False)):
        assert bool(plan([shot(1, 0, 10, cand(shows))], sounds=[river, SHIP])[0]) is heard_
    assert plan([shot(1, 0, 10, cand("Interior of an ice storage room"))])[0] == []
    assert plan([shot(1, 0, 10, cand("Exterior of an office"))])[0] == []


# ---------------------------------------------------------------- single effects

BELL = snd("bell", "bell", "Church bell ringing once", "A church bell ringing, one stroke", "church towers", "effect")
JET = snd("jet", "jet", "Jet passing", "A jet passing low", "airfields with a jet passing", "effect")


def events(shots: list[Shot], words: list[Word] = [], purpose: str = "", **kw: Any) -> tuple[list[Any], list[Any]]:
    sl = ShotList(project_id="t", duration=shots[-1].end, shots=shots)
    nar = Narration(audio_path="x", duration=sl.duration, words=words)
    scenes = [sp.SceneInfo("s1", 0, sl.duration, purpose, "act")]
    return pp.plan_events(pp.scene_views(sl, nar), [BELL, JET], words, kw.pop("quiets", []), scenes, kw.pop("taken", []), **kw)


def test_an_event_effect_needs_the_event_in_the_picture_and_is_rare() -> None:
    ring = cand("The church bell is ringing over the square")
    words = said("and on that morning the whole town woke", 0, 4) + said("to the news", 5, 9)
    got, skipped = events([shot(1, 0, 10, ring), shot(2, 10, 20, cand("A church with a white tower")),
                           shot(3, 20, 30, ring), shot(4, 100, 110, ring)], words)
    assert [(e.sound.id, e.shots) for e in got] == [("bell", ["shot_001"])]
    assert got[0].start == words[7].end  # in the pause between the two phrases, not on a word
    assert [s["shot_id"] for s in skipped] == ["shot_003", "shot_004"]  # too soon, then already played
    assert events([shot(1, 0, 10, cand("", title="Church bell ringing"))])[0] == []  # a title only


def test_no_event_effect_at_a_loss_in_a_quiet_beside_a_graphic_or_before_its_time() -> None:
    ring = [shot(1, 0, 10, cand("The church bell is ringing"))]
    assert events(ring)[0]
    assert "loss" in events(ring, said("the dead were carried home", 0, 9))[1][0]["why"]
    assert "loss" in events(ring, purpose="Mourn the crew")[1][0]["why"]
    assert "quiet" in events(ring, quiets=[sp.QuietSpan(1.0, 4.0, "s1")])[1][0]["why"]
    assert "graphic" in events(ring, taken=[1.0])[1][0]["why"]
    jet = events([shot(1, 0, 10, cand("A jet passing over the field", date="1925"))])[1]
    assert jet and "not heard in 1925" in jet[0]["why"]


# ---------------------------------------------------------------- the clip's own sound


def noise(seconds: float, sr: int = SR, seed: int = 0) -> np.ndarray:
    """Wind: dark noise that swells slowly, stereo."""
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    spec = np.fft.rfft(rng.standard_normal((n, 2)), axis=0)
    f = np.fft.rfftfreq(n, 1 / sr)[:, None]
    y = np.fft.irfft(spec * (f > 40) / np.sqrt(np.maximum(f, 40.0)), n, axis=0)
    swell = 10 ** (2.5 * np.sin(2 * np.pi * np.arange(n) / sr / 5.0) / 20)
    return (y / np.abs(y).max() * 0.3 * swell[:, None]).astype(np.float32)


def test_only_a_clean_own_sound_is_kept(monkeypatch: Any) -> None:
    monkeypatch.setattr(own_sound, "speech_probability", lambda x: 0.05)
    wind = noise(8)
    assert own_sound.why_not_clean(wind) == ""
    music = read_audio(REPO_ROOT / "fixtures" / "music" / "harbor_light.ogg", SR, 2)[10 * SR: 18 * SR]
    assert "tones" in own_sound.why_not_clean(music)
    assert "tones" in own_sound.why_not_clean(wind + music * float(wind.std() / music.std()))
    voice = read_audio(REPO_ROOT / "fixtures" / "demo_voiceover.mp3", SR, 2)[5 * SR: 13 * SR]
    assert "not steady" in own_sound.why_not_clean(voice)
    hiss = np.random.default_rng(1).standard_normal((8 * SR, 2)).astype(np.float32) * 0.01
    assert "hiss" in own_sound.why_not_clean(hiss)
    assert "nothing recorded" in own_sound.why_not_clean(wind * 0.001)
    monkeypatch.setattr(own_sound, "speech_probability", lambda x: 0.6)
    assert "speech" in own_sound.why_not_clean(wind)


def test_speech_under_the_wind_is_heard_by_the_detector() -> None:
    pytest.importorskip("faster_whisper")
    wind = noise(8)
    voice = read_audio(REPO_ROOT / "fixtures" / "demo_voiceover.mp3", SR, 2)[5 * SR: 13 * SR]
    level = float(wind.std() / voice.std())
    assert own_sound.why_not_clean(wind) == ""
    assert own_sound.why_not_clean(wind + voice * level) and own_sound.why_not_clean(wind + voice * level * 0.5)


def test_own_sound_is_taken_only_from_sound_era_archive_clips(tmp_path: Path, settings: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(own_sound, "speech_probability", lambda x: 0.05)
    wav = write_audio(tmp_path / "wind.wav", noise(8))
    clip, mute = tmp_path / "clip.mp4", tmp_path / "mute.mp4"
    base = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x36:rate=30:duration=8"]
    run([*base, "-i", str(wav), "-c:v", "libx264", "-c:a", "aac", "-shortest", str(clip)])
    run([*base, "-c:v", "libx264", str(mute)])

    def own(path: Path = clip, words: list[Word] = [], **kw: Any) -> tuple[list[Any], list[Any]]:
        sl = ShotList(project_id="t", duration=6, shots=[shot(1, 0, 6, cand("Men on a quay", local_path=str(path), **kw))])
        vs = pp.scene_views(sl, Narration(audio_path="x", duration=6, words=words))
        return own_sound.plan_own(vs, settings, tmp_path / "stems", [])
    kept, dropped = own(date="1948")
    assert [k.kind for k in kept] == ["own"] and Path(kept[0].sound.file).exists() and not dropped
    assert "no sound" in own(mute)[1][0]["why"]
    assert "silent film" in own(date="1918")[1][0]["why"]
    assert "loss" in own(words=said("the wounded waited there", 0, 5))[1][0]["why"]
    assert own(source="pexels") == ([], [])


# ---------------------------------------------------------------- sounds to be made


def test_a_new_sound_is_planned_only_when_nothing_fits_with_its_cost() -> None:
    ship = [shot(1, 0, 6, cand("Authentic archival footage of a ship under way at sea", date="1915")),
            shot(2, 6, 12, cand("Another ship leaves the quay", date="1915"))]
    assert [b.sound.id for b in plan(ship)[0]] == ["ship"]
    beds, _ = plan(ship, sounds=[WIND, OFFICE])
    b = beds[0]
    assert [(i.rsplit("_", 1)[0], a, z) for i, a, z in spans(beds)] == [("new/picture_ship_1910s", 0.0, 12.0)]  # shared
    assert b.sound.prompt.startswith("a ship under way at sea in the 1910s, heard from close by")
    assert b.cost_usd == round(300 * 0.000182, 4) and plan(ship)[0][0].cost_usd == 0.0
    town = [shot(1, 0, 12, cand("A ship off the road to Nome", date="1905"))]  # today's road is refused, not the ship
    assert [x.sound.name for x in plan(town, sounds=[ROAD])[0]] == ["Ship, steady"]
    assert "Nome" not in plan(town, sounds=[ROAD])[0][0].sound.prompt
    # what is made is found by its description the next time
    made = b.sound.model_copy(update={"id": "made", "file": "made.wav"})
    assert [x.sound.id for x in plan(ship, sounds=[WIND, OFFICE, made])[0]] == ["made"]


def test_a_new_sound_is_stored_for_its_own_scene_and_never_stands_in_for_another() -> None:
    def key(shows: str) -> str:
        return plan([shot(1, 0, 12, cand(shows, date="1915"))], sounds=[WIND])[0][0].sound.key
    gale, pier = key("A ship labours in a gale at sea"), key("Passenger steamship at the pier")
    assert gale != pier and gale == key("A ship labours in a gale at sea")


def test_a_film_has_at_most_three_new_sounds_over_all_its_mixes() -> None:
    shots = [shot(i, i * 10, i * 10 + 10, cand(f"{x} fill the frame")) for i, x in
             enumerate(["Ships", "Trains", "Horses", "Waves", "Sheep"])]
    vs = pp.scene_views(ShotList(project_id="t", duration=50, shots=shots), Narration(audio_path="x", duration=50, words=[]))
    first = {b.sound.key for b in pp.plan_beds(vs, [WIND])[0]}
    assert len(first) == pp.MAX_NEW
    assert {b.sound.key for b in pp.plan_beds(vs, [WIND], made=first)[0]} == first  # the next mix asks for no other
    whistle = [shot(1, 0, 10, cand("A stationmaster blowing his whistle"))]
    assert events(whistle, new_left=0)[0] == []


@pytest.mark.parametrize("words", [
    "he was hanged at dawn", "the airship crashed in flames", "the mine collapsed on them",
    "fire swept through the ward", "they were shot at the wall", "slaves were sold here"])
def test_a_crowd_never_cheers_under_a_disaster(words: str) -> None:
    square = [shot(1, 0, 12, cand("Crowds cheering in the square"))]
    assert plan(square, said("the town came out to see", 0, 9))[0]
    assert plan(square, said(words, 0, 9))[0] == []


def test_no_new_sound_for_a_loss_a_silent_picture_or_words_alone() -> None:
    few = [WIND, OFFICE]
    assert plan([shot(1, 0, 12, cand("A ship under way"))], said("she sank that night", 0, 9), few)[0] == []
    assert plan([shot(1, 0, 12, cand("A clerk at a ledger"))], said("the ship was late", 0, 9), few)[0] == []
    many = [shot(i, i * 10, i * 10 + 10, cand(f"{x} fill the frame")) for i, x in
            enumerate(["Ships", "Trains", "Horses", "Waves"])]
    beds, skipped = plan(many, sounds=few)
    assert len(beds) == pp.MAX_NEW and "at most" in skipped[-1]["why"]


def test_a_new_event_effect_is_planned_for_a_thing_shown_sounding() -> None:
    got, _ = events([shot(1, 0, 10, cand("A stationmaster blowing his whistle"))])
    assert got[0].sound.id.startswith("new/picture_whistle_") and 0 < got[0].cost_usd < 0.01
    tolls = [shot(1, 0, 10, cand("A church bell tolls over the square"))]
    vs = pp.scene_views(ShotList(project_id="t", duration=10, shots=tolls), Narration(audio_path="x", duration=10, words=[]))
    want = pp.plan_events(vs, [], [], [], [], [])[0][0].sound
    made = want.model_copy(update={"id": "made", "file": "made.wav"})
    assert pp.plan_events(vs, [made], [], [], [], [])[0][0].sound.id == "made"  # known again by its own words
    assert events([shot(1, 0, 10, cand("A brass whistle on a chain"))])[0] == []


def test_a_planned_sound_is_made_by_the_library_booked_and_kept(settings: Any, monkeypatch: Any) -> None:
    beds, _ = plan([shot(1, 0, 12, cand("A ship under way"))], sounds=[WIND])
    want = beds[0].sound
    assert library.ensure(settings, "bed", want.key, wanted=want) is None  # offline: nothing is bought
    asked = []
    monkeypatch.setattr(library.elevenlabs_sfx, "generate", lambda text, seconds, *a: asked.append(text) or (b"x", 300.0))
    monkeypatch.setattr(library, "decode", lambda data, channels: noise(12))
    got = library.ensure(settings, "bed", want.key, wanted=want)
    booked = library._PAID.pop(threading.get_ident())
    assert asked == [want.prompt] and booked[0].cost_usd == pytest.approx(0.0546)
    kept = library.load_catalogue(library.library_root(settings))[0]
    assert kept.id == got.id != want.id and kept.depicts == want.depicts and kept.loopable
    assert library.ensure(settings, "bed", want.key, wanted=want).id == got.id and len(asked) == 1  # reused


# ---------------------------------------------------------------- the plan and the mix


SOUND_KEYS = {"duration", "narration_lufs", "music_folder", "music_source", "levels_db_rel_narration", "music", "changes",
              "music_level_points", "music_quiet_points", "scenes", "quiets", "ambience", "ambience_skipped", "effects",
              "effects_skipped", "loudness", "render_s", "qa"}


def film(tmp_path: Path, settings: Any, on: bool | None) -> tuple[dict[str, Any], str, bytes]:
    """A 60 s film with a snowfield scene, a ship, a celebration bell and a quiet ending, mixed for real."""
    root = library.library_root(settings)
    if not library.load_catalogue(root):
        for i, s in enumerate((WIND, CROWD)):
            library.store(root, s, noise(30, seed=i) * 0.3)
        t = np.arange(SR) / SR
        stroke = (np.sin(2 * np.pi * 400 * t) * np.exp(-4 * t) * 0.3).astype(np.float32)
        library.store(root, BELL.model_copy(update={"family": "events"}), np.stack([stroke, stroke], 1))
        folder = tmp_path / "music"
        write_audio(folder / "calm.wav", noise(40, seed=5) * 0.3)
        (folder / "tracks.json").write_text(json.dumps({"calm.wav": {"mood": "calm", "checked": ["mood"]}}), "utf-8")
        t = np.arange(60 * SR) / SR
        voice = 0.3 * np.sin(2 * np.pi * 200 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))
        voice[((t > 28) & (t < 33)) | (t > 59)] = 0  # a long pause
        write_audio(tmp_path / "narration.wav", voice.astype(np.float32))
    words = said("they drove the dogs over the ice and the wind never stopped", 0, 28) + \
        said("then the town came out to meet the ship and rang the bell", 33, 59)
    nar = Narration(audio_path=str(tmp_path / "narration.wav"), duration=60, words=words, beat_spans={"b1": [0.0, 60.0]})
    script = Script(scenes=[Scene(id="s1", title="a", purpose="setup", beats=[Beat(id="b1", text="w")])])
    shots = [shot(1, 0, 6, cand("A dog team crosses a snowfield"), intent="a dog team on sea ice"),
             shot(2, 6, 10, cand("A map", source="motion"), kind="motion_graphic"),
             shot(3, 10, 24, cand("Snow drifts against a cabin"), intent="a sled on sea ice"),
             shot(4, 24, 36, cand("A ship nears the quay"), intent="a ship"),
             shot(5, 36, 50, cand("Crowds cheering as the church bell is ringing"), intent="a celebration"),
             shot(6, 50, 60, cand("A clerk closes the ledger"), intent="a clerk")]
    profile = StyleProfile(id="p") if on is None else StyleProfile(id="p", sound={"picture_sounds": on})
    work = tmp_path / f"work_{on}"
    out = music.build_mix(nar, script, ShotList(project_id="t", duration=60, shots=shots),
                          Brand(id="b", music_folder=str(tmp_path / "music")), profile, settings, work, NullLogger(),
                          random.Random(1))
    return (json.loads((work / "sound_plan.json").read_text(encoding="utf-8")),
            (work / "sound_qa.md").read_text(encoding="utf-8"), out.read_bytes())


def test_switched_off_nothing_changes_and_nothing_new_runs(tmp_path: Path, settings: Any, monkeypatch: Any) -> None:
    def never(*a: Any, **k: Any) -> None:
        raise AssertionError("the picture planner ran while switched off")
    monkeypatch.setattr(mixer, "plan_pictures", never)
    plan_, qa, mix = film(tmp_path, settings, None)
    assert set(plan_) == SOUND_KEYS and "picture_sounds" not in plan_["levels_db_rel_narration"]
    assert "matched to the picture" not in qa
    said_off, qa_off, mix_off = film(tmp_path, settings, False)
    said_off.pop("render_s"), plan_.pop("render_s")
    assert (said_off, qa_off, mix_off) == (plan_, qa, mix)
    assert [r["place"] for r in plan_["ambience"]] == ["snow_wind"]  # still read from the shot description


def test_switched_on_the_plan_lists_every_sound_and_the_voice_wins(tmp_path: Path, settings: Any,
                                                                   monkeypatch: Any) -> None:
    quay = library.Sound(id="own/c", file=str(write_audio(tmp_path / "own.wav", noise(6, seed=9))), category="own",
                         loudness_lufs=-20.0, depicts="a quay")
    kept = pp.PictureSound("own", 12.0, 18.0, quay, ["shot_003"], "clean")
    monkeypatch.setattr(own_sound, "plan_own", lambda *a: ([kept], []))
    plan_, qa, _ = film(tmp_path, settings, True)
    rows = plan_["picture_sounds"]
    assert [(r["kind"], r["sound_id"].split("-")[0], r["t"], r["end"]) for r in rows if r["kind"] != "event"] == \
        [("bed", "snow_wind", 0.0, 24.0), ("own", "own/c", 12.0, 18.0), ("bed", "crowd", 36.0, 50.0)]
    bell = next(r for r in rows if r["kind"] == "event")
    assert bell["shots"] == ["shot_005"] and bell["level_db"] <= -20.0
    assert all(r["depicts"] and r["reason"] and r["cost_usd"] == 0.0 for r in rows)
    ship = next(r for r in plan_["picture_sounds_skipped"] if r["sound_id"].startswith("new/picture_ship_"))
    assert "not made" in ship["why"] and ship["prompt"] and ship["cost_usd"] > 0  # offline: planned, never bought
    assert plan_["qa"]["faults"] == [], plan_["qa"]["faults"]  # the own sound took over from the bed without a step
    crowd = next(b for b in plan_["qa"]["beds"] if b["place"].startswith("crowd"))
    assert abs(crowd["rel_db"] - (-30.0)) < 2.5
    assert "| 36.0 to 50.0 s | bed |" in qa and "Left out:" in qa


def test_the_plan_shows_what_was_paid_and_a_second_mix_pays_nothing(tmp_path: Path, settings: Any,
                                                                     monkeypatch: Any) -> None:
    monkeypatch.setattr(library.elevenlabs_sfx, "generate", lambda *a: (b"x", 300.0))
    monkeypatch.setattr(library, "decode", lambda data, channels: noise(12) * 0.3)
    try:
        for paid in (0.0546, 0.0):
            plan_, qa, _ = film(tmp_path, settings, True)
            ship = next(r for r in plan_["picture_sounds"] if "ship" in r["sound_id"])
            assert ship["cost_usd"] == pytest.approx(paid) and f"{paid:.3f} USD paid" in qa
            assert len(plan_["picture_sounds_made"]) == 1
        assert len(library.bought()) == 1
    finally:
        library._PAID.pop(threading.get_ident(), None)


def test_picture_sounds_rise_only_in_a_long_pause() -> None:
    pts = sp.music_gain_points([(0.0, 28.0), (33.0, 59.0)], 60.0, 0.0, mixer.PICTURE_OPEN_DB)
    level = dict(pts)
    assert level[28.3] == 0.0 and level[32.8] == 0.0 and level[29.3] == mixer.PICTURE_OPEN_DB
