"""Live probes for the TTS seats, the Anthropic provider, streaming and the seat policy.

Run on a machine with keys in .env. Each probe sends at most one or two small requests and prints what
came back, so a person can check the adapters that were built offline:

    python -m vidbush.live_probe seats              # resolved provider and model per role (GET /models only)
    python -m vidbush.live_probe anthropic          # one streamed and one plain call on anthropic_direct
    python -m vidbush.live_probe stream closerouter # one streamed chat on a provider (wellflow_cheap, wellflow)
    python -m vidbush.live_probe openlux            # OpenLux :floor route check per model in use (see PROVIDER_NOTES)
    python -m vidbush.live_probe pairs [--only p,q:model] # every provider and model pair of every LLM and vision role:
                                                    # the gate checks (providers/pair_probe.py), table, gate file
    python -m vidbush.live_probe algrow             # one short Algrow narration, then script alignment
    python -m vidbush.live_probe algrow --credits   # Algrow credit balance only, no audio made
    python -m vidbush.live_probe elevate            # one short Elevate narration, then script alignment
    python -m vidbush.live_probe elevate --credits  # Elevate tts lane health only, no audio made

Output goes to data/live_probe/. Nothing here is used by a pipeline run.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from .config import REPO_ROOT, load_settings
from .providers.base import CostTracker, ProviderSpec
from .providers.seats import ROLES, Seats, chat_fn
from .util import JsonLogger

PROBE_TEXT = ("The Panama Canal opened in August 1914. It cut the voyage from New York to San Francisco by "
              "about eight thousand miles, and it changed how the world moved its goods.")


def _seats() -> tuple[Seats, Path]:
    settings = load_settings(REPO_ROOT)
    out = Path(settings.data_folder) / "live_probe"
    out.mkdir(parents=True, exist_ok=True)
    return Seats(settings, CostTracker("live_probe", out / "cost_report.json"),
                 JsonLogger("live_probe", out, echo=True)), out


def _spec(seats: Seats, role: str, provider: str) -> ProviderSpec:
    for p in seats.providers_for(role):
        if p.name == provider:
            if not p.configured:
                raise SystemExit(f"{provider} is not configured for {role} (key, base URL or model missing)")
            return p
    raise SystemExit(f"{provider} is not listed for role {role} in config/seats.yaml")


def probe_seats() -> None:
    seats, _ = _seats()
    for role in ROLES:
        rows = [f"{p.name}:{p.model or '-'}{'' if p.configured else ' (not configured)'}"
                for p in seats.providers_for(role)]
        print(f"{role:17s} " + "  >  ".join(rows or ["mock"]))


def probe_chat(provider: str, role: str = "director") -> None:
    seats, _ = _seats()
    spec = _spec(seats, role, provider)
    for stream in (True, False) if spec.type == "anthropic" else (True,):
        s = ProviderSpec(spec.name, spec.type, spec.model, spec.base_url, spec.api_key,
                         {**spec.options, "stream": stream})
        t0 = time.time()
        res = chat_fn(s)(s, "You answer in JSON.", 'Return {"ok": true, "model": "<your model name>"}',
                         want_json=True, timeout=180)
        print(json.dumps({"provider": provider, "model": spec.model, "stream": stream, "value": res.value,
                          "tokens": res.units, "cost_usd": round(res.cost_usd, 6),
                          "seconds": round(time.time() - t0, 1)}))


FLOOR_MARKER = "ZEBRA-4412"
FLOOR_CODE = "PELICAN-7"


def _floor_image(path: Path) -> Path:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (512, 512), "white")
    ImageDraw.Draw(im).ellipse((96, 96, 416, 416), fill=(220, 20, 20))
    im.save(path)
    return path


def probe_openlux() -> None:
    """The OpenLux floor route check (docs/PROVIDER_NOTES.md, OpenLux routing) for every OpenLux seat in
    use: a system only instruction is obeyed, the JSON mode the project uses comes back with the asked
    keys, a marker at the end of a long input comes back, and a vision role's model describes a picture.
    Prints the raw usage of each reply so the price can be booked from it."""
    from .providers import llm as llm_mod
    from .providers.seats import VISION_ROLES
    seats, out = _seats()
    raw: list[dict[str, Any]] = []
    orig = llm_mod.post_stream
    llm_mod.post_stream = lambda *a, **k: raw.append(orig(*a, **k)) or raw[-1]
    image = _floor_image(out / "floor_red_circle.png")
    seen: dict[str, set[str]] = {}
    for role in ROLES:
        for spec in seats.providers_for(role):
            if spec.name == "openlux" and spec.configured:
                seen.setdefault(spec.model, set()).add(role)
    filler = " ".join(f"Line {i}: the canal locks raise each ship twenty six metres." for i in range(2500))
    checks: list[tuple[str, str, Any, Any]] = [
        ("system_only", f'You reply in JSON. Every reply has the key "code" with the value "{FLOOR_CODE}".',
         'Return {"ok": true} plus any keys your instructions require.',
         lambda v: isinstance(v, dict) and v.get("code") == FLOOR_CODE and v.get("ok") is True),
        ("long_input_end", "You reply in JSON only.",
         f'{filler}\nThe final marker is {FLOOR_MARKER}. Return {{"marker": "<the final marker>"}}.',
         lambda v: isinstance(v, dict) and v.get("marker") == FLOOR_MARKER),
        ("picture", "You reply in JSON only.",
         [{"type": "text", "text": 'Return {"shape": "<the main shape>", "color": "<its colour>"}'},
          llm_mod.image_part(image)],
         lambda v: isinstance(v, dict) and "circle" in str(v.get("shape", "")).lower()
         and "red" in str(v.get("color", "")).lower()),
    ]
    for model, roles in seen.items():
        spec = next(p for r in roles for p in seats.providers_for(r) if p.name == "openlux")
        for name, system, user, ok in checks:
            if name == "picture" and not roles & VISION_ROLES:
                continue
            raw.clear()
            t0 = time.time()
            try:
                res = chat_fn(spec)(spec, system, user, want_json=True, temperature=0.0, timeout=300)
                row = {"value": res.value, "passed": bool(ok(res.value)), "cost_usd_booked": round(res.cost_usd, 6)}
            except Exception as e:  # noqa: BLE001  a failed check is a result, not a crash
                row = {"passed": False, "error": f"{type(e).__name__}: {e}"[:300]}
            row.update({"model": llm_mod.request_model(spec), "roles": sorted(roles), "check": name,
                        "usage": [r.get("usage") for r in raw], "reply_cost": [r.get("cost") for r in raw],
                        "seconds": round(time.time() - t0, 1)})
            print(json.dumps(row, default=str))


def probe_pairs(only: str = "") -> None:
    """Probe every configured pair of every LLM and vision role (or only the named providers), write each
    result to the gate file and print the table: pair, roles, checks, measured USD per million tokens."""
    from .providers import pair_probe
    from .providers.seats import LLM_ROLES, VISION_ROLES
    seats, _ = _seats()
    names = {n.strip() for n in only.split(",") if n.strip()}
    path = pair_probe.gate_path(seats.settings)
    image = pair_probe._red_circle(path.parent / "red_circle.png")
    pairs: dict[str, tuple[Any, set[str]]] = {}
    for role in sorted(LLM_ROLES | VISION_ROLES):
        for spec in seats.providers_for(role, gated=False):
            if spec.configured and (not names or spec.name in names or f"{spec.name}:{spec.model}" in names):
                key = pair_probe.pair_key(spec.name, spec.model)
                pairs.setdefault(key, (spec, set()))[1].add(role)
    gate = pair_probe.load(path)
    for key, (spec, roles) in pairs.items():
        entry = pair_probe.probe_pair(spec, bool(roles & VISION_ROLES), image, seats._balance_reader(spec))
        pair_probe.save_entry(path, key, entry)
        seats.client._record("probe", "probe", spec, ok=bool(entry["passed"]), latency=0.0,
                             note="live probe of a pair", cost=float(entry.get("booked_usd") or 0))
        gate[key] = entry
    print(f"gate file: {path}")
    print(f"{'pair':44s} {'pass':5s} {'checks':40s} {'USD/Mtok':>9s} {'probe USD':>9s}  roles / error")
    for key, (spec, roles) in sorted(pairs.items()):
        e = gate[key]
        checks = " ".join(f"{k}={'ok' if v else 'FAIL'}" for k, v in e.get("checks", {}).items())
        print(f"{key:44s} {'yes' if e['passed'] else 'NO':5s} {checks:40s} {str(e.get('usd_per_mtok')):>9s} "
              f"{e.get('balance_drop_usd') or e.get('booked_usd') or 0:>9.4f}  {','.join(sorted(roles))}"
              + (f"  [{e.get('error', '')[:120]}]" if not e["passed"] else ""))


def probe_tts(provider: str, credits_only: bool) -> None:
    """One short narration on an audio only tts seat (algrow_tts, elevate_tts), then script alignment."""
    from .audio import align
    from .audio.narration import Aligner
    from .config import load_brand
    from .providers.seats import TTS_TYPES
    seats, out = _seats()
    spec = _spec(seats, "tts", provider)
    adapter = TTS_TYPES[spec.type]
    if credits_only:
        print(adapter.probe(spec))
        return
    voice = load_brand(seats.settings, "default").voice
    t0 = time.time()
    res = adapter.synthesize(spec, PROBE_TEXT, seats.voice_id(voice, spec), "auto", out / f"{provider}.mp3")
    path, words, model = res.value
    print(json.dumps({"audio": str(path), "bytes": path.stat().st_size, "words_returned": words is not None,
                      "model": model, "credits": res.credits, "seconds": round(time.time() - t0, 1)}))
    from .audio.loudness import read_audio, write_audio
    samples = read_audio(path)[:, 0]
    wav = write_audio(out / f"{provider}.wav", samples)
    aligner = Aligner(wav, seats.settings, seats.log)
    aligned = aligner.align(align.text_tokens(PROBE_TEXT, "b1"), 0.0, len(samples) / 48000)
    print(json.dumps({"aligned_by": aligner.method(), "first_words": [
        {"text": w.text, "start": round(w.start, 2), "end": round(w.end, 2)} for w in aligned[:8]]}))


def main(argv: Any = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m vidbush.live_probe", description=__doc__.split("\n")[0])
    ap.add_argument("probe", choices=["seats", "anthropic", "stream", "algrow", "elevate", "openlux", "pairs"])
    ap.add_argument("provider", nargs="?", default="closerouter")
    ap.add_argument("--role", default="", help="role whose seat entry to use (default: director, or editor)")
    ap.add_argument("--only", default="", help="pairs: comma list of providers or provider:model to probe (default: all)")
    ap.add_argument("--credits", action="store_true",
                    help="algrow: only read the credit balance; elevate: only read the tts lane health")
    a = ap.parse_args(argv)
    if a.probe == "seats":
        probe_seats()
    elif a.probe == "pairs":
        probe_pairs(a.only)
    elif a.probe == "openlux":
        probe_openlux()
    elif a.probe == "anthropic":
        probe_chat("anthropic_direct", a.role or "director")
    elif a.probe == "stream":
        probe_chat(a.provider, a.role or ("editor" if a.provider in ("closerouter", "wellflow") else "director"))
    else:
        probe_tts(f"{a.probe}_tts", a.credits)


if __name__ == "__main__":
    main()
