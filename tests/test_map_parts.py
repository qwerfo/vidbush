"""A state or country of several islands is framed with all of its parts."""
from __future__ import annotations

from vidbush.mg import geo


def test_a_state_of_islands_is_framed_with_all_of_them_and_far_territories_are_not():
    la0, lo0, la1, lo1 = geo.region_bbox("Hawaii")
    assert lo0 < -159.3 and la1 > 21.8 and lo1 > -155.5  # Kauai to the Big Island
    assert geo.region_bbox("New Zealand")[2] > -35 and geo.region_bbox("New Zealand")[0] < -46
    assert geo.region_bbox("France")[1] > -10  # not French Guiana
