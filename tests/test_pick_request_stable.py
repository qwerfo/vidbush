"""A rerun of the pick stage with unchanged inputs must build byte-identical picker requests, so the reply
cache key of every picker call is the same on the second run and the stored reply is served for free.

The key hashes the system prompt, the prompt text and the base64 data of every asset card, so anything that
varies between two runs (the folder the cards are drawn into, the order of the pool, a time or an id in the
prompt) would turn every rerun into a paid call."""
from vidbush.models import Narration, Word
from vidbush.plan import edit as E
from vidbush.providers import llm, reply_cache

from test_plan_edit import jpg, pool, recs, shots  # noqa: F401  (fixtures)


class KeySeats:
    """Builds each vision request the way Seats.vision_json does and keeps its reply cache key."""

    def __init__(self, reply):
        self.reply, self.keys = reply, []

    def providers_for(self, role):
        return []

    def vision_json(self, role, task, system, prompt, images, stage, details=None, **kw):
        parts = [{"type": "text", "text": prompt}] + [llm.image_part(p, detail=d) for p, d in zip(images, details)]
        self.keys.append(reply_cache.request_key(role, "m", system, parts, {"json": True, "temperature": 0.1}))
        return dict(self.reply)


def _narration(sh):
    ws = [Word(text="words", start=s["clauses"][0].start, end=s["clauses"][0].start + 0.4, beat_id="b001")
          for s in sh]
    return Narration(audio_path="n.wav", duration=sh[-1]["clauses"][0].end, words=ws)


def _run(pool, recs, sheet_dir, reply):
    sh = shots([3.0, 3.0], t0=20.0)
    seats = KeySeats(reply)
    E.pick_call(seats, "what the scene is for", sh, _narration(sh), pool, recs, sheet_dir, "s01",
                {E.asset_key(pool[1]): "c000"}, 0, [{"words": "earlier words", "shows": "an earlier picture"}])
    return seats.keys


def test_a_second_run_builds_the_same_picker_cache_keys(pool, recs, tmp_path):
    # the first reply has a problem (asset 9 does not exist), so the retry request is covered too
    reply = {"picks": [{"clause": "c001", "pick": 1}, {"clause": "c002", "pick": 9}]}
    first = _run(pool, recs, tmp_path / "run1" / "pick_sheets", reply)
    second = _run(pool, recs, tmp_path / "copy_of_project" / "work" / "pick_sheets", reply)
    assert len(first) == 2  # the call and its one retry
    assert first == second


def test_the_picker_cache_key_follows_the_pool_order(pool, recs, tmp_path):
    """The guard above is not vacuous: the asset number is drawn on each card and written in the prompt, so
    a pool handed over in another order is another request."""
    reply = {"picks": [{"clause": "c001", "pick": 1}, {"clause": "c002", "pick": 2}]}
    assert _run(pool, recs, tmp_path / "a", reply) != _run(list(reversed(pool)), recs, tmp_path / "b", reply)
