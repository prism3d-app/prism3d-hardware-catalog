"""Numbers with their units.

A value is stated once, in the unit its source uses: ``{value = 52, unit = "g"}``, or
``{min = 50, max = 68, unit = "mm"}`` for a range. A release holds every number of a quantity in one
unit, so a reader converts nothing.
"""

from __future__ import annotations

from typing import Any

#: Each unit's quantity, and how many of the quantity's published unit one of it is.
UNITS: dict[str, tuple[str, float]] = {
    "mm": ("length", 1),
    "um": ("length", 0.001),
    "degC": ("temperature", 1),
    "mm/s": ("speed", 1),
    "mm/s2": ("acceleration", 1),
    "m/s2": ("acceleration", 1000),
    "mm3/s": ("flow", 1),
    "g": ("mass", 1),
    "kg": ("mass", 1000),
    "N": ("force", 1),
    "W": ("power", 1),
    "V": ("voltage", 1),
    "s": ("time", 1),
}

#: The unit a release holds each quantity in.
PUBLISHED = {quantity: unit for unit, (quantity, factor) in UNITS.items() if factor == 1}

_KEYS = frozenset({"value", "unit", "min", "max", "conditions"})


def is_measurement(value: object) -> bool:
    """Whether a table is one stated value: a number or a term, with its unit, or a range."""
    return isinstance(value, dict) and bool(value.keys() & {"value", "min", "max"}) and value.keys() <= _KEYS


def _converted(value: Any, factor: float) -> Any:
    if isinstance(value, list):
        return [_converted(item, factor) for item in value]
    if isinstance(value, int | float) and not isinstance(value, bool):
        # Rounded, so that 1750 µm is 1.75 mm and not a number beside it.
        return round(value * factor, 9)
    return value


def published(measurement: dict[str, Any]) -> dict[str, Any]:
    """A measurement in its quantity's published unit. One with no unit is itself."""
    unit = measurement.get("unit")
    if unit not in UNITS:
        return dict(measurement)
    quantity, factor = UNITS[unit]
    converted = {
        key: _converted(value, factor) if key in ("value", "min", "max") else value
        for key, value in measurement.items()
    }
    return converted | {"unit": PUBLISHED[quantity]}
