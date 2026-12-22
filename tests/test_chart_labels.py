"""Chart labels read as a number with separators, a space, then the unit."""
from __future__ import annotations

import pytest

from vidbush.mg.layouts.data import parse_value
from vidbush.mg.layouts.stage import _value_text


@pytest.mark.parametrize("raw, shown", [
    ("Mole: 239000men", "239,000 men"), ("Mole: 239,000 men", "239,000 men"), ("Year: 1940", "1940"),
    ("Share: 82%", "82%"), ("Cost: $12000", "$12,000"), ("Way: 5 km", "5 km"), ("Built: in 1940", "in 1940"),
    ("Men: 1500 men", "1,500 men"),
])
def test_chart_values_read_as_numbers_with_a_unit(raw, shown):
    assert parse_value(raw)[1] == shown


def test_a_chart_inset_keeps_number_and_unit_apart():
    assert _value_text(239000, "men") == "239,000 men" and _value_text(1234567, "$") == "$1,234,567"
    assert _value_text(82.5, "percent") == "82.5%" and _value_text(3, "") == "3"
