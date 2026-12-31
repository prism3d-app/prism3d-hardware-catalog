"""Turns the specification rows of a maker's page into the values an entry states.

Pages are looser than sheets, so a value is taken only when it is all of what a row says: one that
adds a condition or a second figure is left alone, as is a field two rows state differently.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from hardware_catalog.bambu_sheet import Read, Value

type Parse = Callable[[str], dict[str, Value] | None]

_NUMBER = r"(\d+(?:,\d{3})*(?:\.\d+)?)"
_CELSIUS = r"(?:°C|℃)"


def _number(text: str) -> float:
    number = float(text.replace(",", ""))
    return int(number) if number.is_integer() else number


def _is(value: object, unit: str) -> Value:
    """A number, or several, as an entry states it: with its unit."""
    return {"value": value, "unit": unit}


def _only(pattern: str, path: str, unit: str) -> Parse:
    """One number in ``unit``, when the whole value matches ``pattern``."""

    def parse(value: str) -> dict[str, Value] | None:
        found = re.fullmatch(pattern, value)
        return {path: _is(_number(found[1]), unit)} if found else None

    return parse


def _temperature(path: str) -> Parse:
    return _only(rf"≤?\s*{_NUMBER}\s*{_CELSIUS}(?:\s*\([\d.]+\s*℉\))?", path, "degC")


def _sides(value: str) -> tuple[float, ...] | None:
    found = re.fullmatch(rf"{_NUMBER}\s*[*\u00d7x]\s*{_NUMBER}\s*[*\u00d7x]\s*{_NUMBER}\s*mm³?\.?", value)
    return tuple(_number(side) for side in found.groups()) if found else None


def _volume(value: str) -> dict[str, Value] | None:
    sides = _sides(value)
    if not sides:
        return None
    across, deep, high = sides
    outline = [[0, 0], [across, 0], [across, deep], [0, deep]]
    return {"volume.height": _is(high, "mm"), "volume.outline.polygon": _is(outline, "mm")}


def _box(value: str) -> dict[str, Value] | None:
    sides = _sides(value)
    return {"specs.dimensions": _is(list(sides), "mm")} if sides else None


def _diameter(value: str) -> dict[str, Value] | None:
    """One filament diameter: a page that offers two does not say which this is."""
    found = re.fullmatch(rf"{_NUMBER}\s*mm", value)
    return {"filament_diameters": _is([_number(found[1])], "mm")} if found else None


def _heater(value: str) -> dict[str, Value] | None:
    found = re.fullmatch(r"(\d+)\s*W\s*\((\d+) or (\d+)\s*V\)", value)
    if not found:
        return None
    return {"heater.power": _is(_number(found[1]), "W"), "heater.voltages": _is([int(found[2]), int(found[3])], "V")}


def _steps(value: str) -> dict[str, Value] | None:
    found = re.match(r"(\d+) using (\d+) microsteps", value)
    return {"steps_per_mm.value": float(found[1]), "steps_per_mm.microsteps": float(found[2])} if found else None


def _ratio(value: str) -> dict[str, Value] | None:
    return {"specs.gear-ratio": {"value": value}} if re.fullmatch(r"\d+(?:\.\d+)?:1", value) else None


def _toleranced(value: str) -> dict[str, Value] | None:
    """A filament diameter stated with its tolerance."""
    found = re.fullmatch(rf"{_NUMBER}\s*(?:mm)?\s*±\s*{_NUMBER}\s*mm", value)
    return {"filament_diameters": _is([_number(found[1])], "mm")} if found else None


def _material(value: str) -> dict[str, Value] | None:
    return {"specs.extruder-gear-material": {"value": value.rstrip(";. ")}}


_SPEED = _only(rf"{_NUMBER}\s*mm/s", "limits.max_speed", "mm/s")
_ACCELERATION = _only(rf"≤?\s*{_NUMBER}\s*mm/s(?:²|\^2)", "limits.max_acceleration", "mm/s2")
# A part's net weight is in grams on these pages. A weight "with motor" is of another thing than
# the entry.
_WEIGHT = (r"(?!.*with motor).*net weight", _only(rf"{_NUMBER}\s*g", "specs.weight", "g"))

#: For each kind of entry: what a row's label matches, and how its value is read.
KNOWN: dict[str, list[tuple[str, Parse]]] = {
    "printers": [
        (r"build volume", _volume),
        (r"print size \(w\*d\*h\)", _volume),
        (r"printer (size|dimensions)", _box),
        (r"(max )?(printing )?speed|max printing speed|max speed of tool head|max\.? travel speed", _SPEED),
        (r"(max\.? )?acceleration", _ACCELERATION),
        (r"(print head |nozzle )temperature|max\.? extruder temperature", _temperature("limits.max_nozzle")),
        (r"hot ?bed temperature|max\.? platform temperature", _temperature("limits.max_bed")),
        (r"filament diameter", _only(rf"{_NUMBER}\s*mm", "specs.filament-diameter", "mm")),
        (r"default nozzle diameter", _only(rf"{_NUMBER}\s*mm\b.*", "specs.included-nozzle-diameter", "mm")),
        # A diameter with the others sold beside it, or marked as the default: the one fitted.
        (
            r"nozzle diameter",
            _only(
                rf"{_NUMBER}\s*mm\s*(?:\[?default\b.*|[(\uff08].*[Oo]ptional[)\uff09])",
                "specs.included-nozzle-diameter",
                "mm",
            ),
        ),
        (r"net weight", _only(rf"{_NUMBER}\s*kg", "specs.weight", "kg")),
        (r"rated power", _only(rf"{_NUMBER}\s*W", "specs.rated-power", "W")),
    ],
    "hotends": [
        (r"temperature rating|max operating \(nozzle\) temperature", _temperature("limits.max_nozzle")),
        (r"maximum flow rate capacity", _only(rf"{_NUMBER}\s*mm(?:3|³)/s", "limits.max_flow", "mm3/s")),
        (r"filament diameter", _diameter),
        (r"maximum heating power", _heater),
        (r"dimensions", _box),
        _WEIGHT,
    ],
    "extruders": [
        (r"max environment operating temperature", _temperature("limits.max_ambient")),
        (r"e-steps value", _steps),
        (r"drive wheels", _material),
        (r"gear[ _]ratio", _ratio),
        (r"filament diameter and tolerance", _toleranced),
        _WEIGHT,
    ],
}


#: Read only from a wiki's table of one part's parameters. On a shop's page a bare "Weight" may be
#: of another thing, such as the motor.
WIKI: dict[str, list[tuple[str, Parse]]] = {"extruders": [(r"weight", _only(rf"{_NUMBER}\s*g", "specs.weight", "g"))]}


def _values(known: list[tuple[str, Parse]], label: str, value: str) -> dict[str, Value]:
    for pattern, parse in known:
        if re.fullmatch(pattern, label, re.IGNORECASE):
            return parse(value) or {}
    return {}


def read(kind: str, rows: list[tuple[str, str]], *, wiki: bool = False) -> dict[str, Read]:
    """Each field the rows state one way, with the first row that states it."""
    found: dict[str, Read] = {}
    disputed: set[str] = set()
    known = KNOWN[kind] + (WIKI.get(kind, []) if wiki else [])
    for label, value in rows:
        for path, parsed in _values(known, label, value).items():
            first = found.setdefault(path, Read(parsed, f"{label}: {value}"))
            if first.value != parsed:
                disputed.add(path)
    return {path: said for path, said in found.items() if path not in disputed}
