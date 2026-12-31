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
    return float(text.replace(",", ""))


def _only(pattern: str, path: str, per: float = 1.0) -> Parse:
    """One number, when the whole value matches ``pattern``."""

    def parse(value: str) -> dict[str, Value] | None:
        found = re.fullmatch(pattern, value)
        return {path: _number(found[1]) / per} if found else None

    return parse


def _temperature(path: str) -> Parse:
    return _only(rf"≤?\s*{_NUMBER}\s*{_CELSIUS}(?:\s*\([\d.]+\s*℉\))?", path)


def _sides(value: str) -> tuple[float, ...] | None:
    found = re.fullmatch(rf"{_NUMBER}\s*[*\u00d7x]\s*{_NUMBER}\s*[*\u00d7x]\s*{_NUMBER}\s*mm³?\.?", value)
    return tuple(_number(side) for side in found.groups()) if found else None


def _volume(value: str) -> dict[str, Value] | None:
    sides = _sides(value)
    return {"volume": sides} if sides else None


def _box(value: str) -> dict[str, Value] | None:
    sides = _sides(value)
    return {"specs.dimensions": "*".join(f"{side:g}" for side in sides)} if sides else None


def _diameter(value: str) -> dict[str, Value] | None:
    """One filament diameter, in µm: a page that offers two does not say which this is."""
    found = re.fullmatch(rf"{_NUMBER}\s*mm", value)
    return {"filament_diameters_um": (round(_number(found[1]) * 1000),)} if found else None


def _heater(value: str) -> dict[str, Value] | None:
    found = re.fullmatch(r"(\d+)\s*W\s*\((\d+) or (\d+)\s*V\)", value)
    return {"heater.power_w": float(found[1]), "heater.voltages_v": (int(found[2]), int(found[3]))} if found else None


def _steps(value: str) -> dict[str, Value] | None:
    found = re.match(r"(\d+) using (\d+) microsteps", value)
    return {"steps_per_mm.value": float(found[1]), "steps_per_mm.microsteps": float(found[2])} if found else None


def _ratio(value: str) -> dict[str, Value] | None:
    return {"specs.gear-ratio": value} if re.fullmatch(r"\d+(?:\.\d+)?:1", value) else None


def _toleranced(value: str) -> dict[str, Value] | None:
    """A filament diameter stated with its tolerance, in µm."""
    found = re.fullmatch(rf"{_NUMBER}\s*(?:mm)?\s*±\s*{_NUMBER}\s*mm", value)
    return {"filament_diameters_um": (round(_number(found[1]) * 1000),)} if found else None


def _material(value: str) -> dict[str, Value] | None:
    return {"specs.extruder-gear-material": value.rstrip(";. ")}


_SPEED = _only(rf"{_NUMBER}\s*mm/s", "limits.max_speed_mm_s")
_ACCELERATION = _only(rf"≤?\s*{_NUMBER}\s*mm/s(?:²|\^2)", "limits.max_acceleration_mm_s2")
# A part's net weight is in grams on these pages and in kilograms in the catalog. A weight "with
# motor" is of another thing than the entry.
_WEIGHT = (r"(?!.*with motor).*net weight", _only(rf"{_NUMBER}\s*g", "specs.weight", 1000))

#: For each kind of entry: what a row's label matches, and how its value is read.
KNOWN: dict[str, list[tuple[str, Parse]]] = {
    "printers": [
        (r"build volume", _volume),
        (r"print size \(w\*d\*h\)", _volume),
        (r"printer (size|dimensions)", _box),
        (r"(max )?(printing )?speed|max printing speed|max speed of tool head|max\.? travel speed", _SPEED),
        (r"(max\.? )?acceleration", _ACCELERATION),
        (r"(print head |nozzle )temperature|max\.? extruder temperature", _temperature("limits.max_nozzle_c")),
        (r"hot ?bed temperature|max\.? platform temperature", _temperature("limits.max_bed_c")),
        (r"filament diameter", _only(rf"{_NUMBER}\s*mm", "specs.filament-diameter")),
        (r"default nozzle diameter", _only(rf"{_NUMBER}\s*mm\b.*", "specs.included-nozzle-diameter")),
        # A diameter with the others sold beside it, or marked as the default: the one fitted.
        (
            r"nozzle diameter",
            _only(
                rf"{_NUMBER}\s*mm\s*(?:\[?default\b.*|[(\uff08].*[Oo]ptional[)\uff09])",
                "specs.included-nozzle-diameter",
            ),
        ),
        (r"net weight", _only(rf"{_NUMBER}\s*kg", "specs.weight")),
        (r"rated power", _only(rf"{_NUMBER}\s*W", "specs.rated-power")),
    ],
    "hotends": [
        (r"temperature rating|max operating \(nozzle\) temperature", _temperature("limits.max_nozzle_c")),
        (r"maximum flow rate capacity", _only(rf"{_NUMBER}\s*mm(?:3|³)/s", "limits.max_flow_mm3_s")),
        (r"filament diameter", _diameter),
        (r"maximum heating power", _heater),
        (r"dimensions", _box),
        _WEIGHT,
    ],
    "extruders": [
        (r"max environment operating temperature", _temperature("limits.max_ambient_c")),
        (r"e-steps value", _steps),
        (r"drive wheels", _material),
        (r"gear[ _]ratio", _ratio),
        (r"filament diameter and tolerance", _toleranced),
        _WEIGHT,
    ],
}


#: Read only from a wiki's table of one part's parameters. On a shop's page a bare "Weight" may be
#: of another thing, such as the motor.
WIKI: dict[str, list[tuple[str, Parse]]] = {"extruders": [(r"weight", _only(rf"{_NUMBER}\s*g", "specs.weight", 1000))]}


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
