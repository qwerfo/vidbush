"""A map panel draws the coordinates the plan stored, with no second lookup."""
from __future__ import annotations

import pytest

from test_classic_rulings import real, shot
from vidbush.mg.layouts import comp_class, routemap
from vidbush.mg.layouts.jobs import make_job
from vidbush.mg.layouts.stage import legacy_panel
from vidbush.models import MapMarker, MapPayload, MotionKind, MotionSpec, ShotType


def _map_shot(sid: int = 0):
    s = shot(sid, 0.0, 5.0, [real(f"shot_{sid:03d}", 1, 1)], typ=ShotType.image_overlay)
    s.overlay = MotionSpec(kind=MotionKind.map, duration=5.0, background="transparent", payload=MapPayload(
        center=[51, 2], markers=[MapMarker(lat=51.13, lon=1.31, label="Dover"),
                                 MapMarker(lat=51.04, lon=2.37, label="Dunkirk")]).model_dump())
    return s


def test_a_map_panel_uses_the_stored_points_and_looks_nothing_up(monkeypatch):
    s = _map_shot()
    monkeypatch.setattr("vidbush.mg.inset.is_inset", lambda ov: True)
    spec = legacy_panel(s)
    assert [e.at for e in spec.elements] == [[51.13, 1.31], [51.04, 2.37]]
    monkeypatch.setattr(routemap, "resolve", lambda *a, **k: pytest.fail("looked a stored place up again"))
    comp = comp_class(spec.kind)(make_job(spec, [], 0.0, 5.0, {}), 640, 360, True)
    try:
        assert [(m.lat, m.lon) for m in comp.map.p.markers] == [(51.13, 1.31), (51.04, 2.37)]
    finally:
        comp.close()
