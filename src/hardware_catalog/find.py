"""Looks in a document's rows for a value an entry states: finds the field by its label, reads the
numbers and units beside it, and says whether they are the entry's.

It reads no layout in particular, so it can be wrong both ways: a label it does not know, or a number
that sits in an image, is not found, and a document that states a figure for something else under
such a label can seem to match. It says where to look, and proves nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from hardware_catalog.measure import UNITS, is_measurement, published

MATCHES, DIFFERENT, NOT_FOUND, PERSON = "matches", "differs", "not found", "for a person"

type Row = tuple[str, str]

#: What a row's label says, for each field. A field with none, and not in ``specs``, is a person's.
LABELS = {
    "volume.height": r"(build|print(ing|able)?) ?(volume|size|area)",
    "volume.outline.polygon": r"(build|print(ing|able)?) ?(volume|size|area)",
    "limits.max_nozzle": r"(nozzle|hot ?end|extruder|print ?head).*temp|temp.*(nozzle|hot ?end|rating)",
    "limits.max_bed": r"(bed|build ?plate|platform).*temp",
    "limits.max_chamber": r"chamber.*temp|^max temperature",
    "limits.max_ambient": r"(ambient|environment).*temp",
    "limits.max_speed": r"speed|velocity",
    "limits.max_acceleration": r"acceleration",
    "limits.max_flow": r"flow",
    "filament_diameters": r"filament.*diameter|diameter.*filament",
    "spool.diameter": r"spool",
    "spool.width": r"spool",
    "spool.max_weight": r"spool",
    "drying.max_temperature": r"dry|highest temperature",
    "heater.power": r"heat",
    "heater.voltages": r"heat|voltage",
    "specs.weight": r"weight",
    "specs.dimensions": r"dimension|size",
    "specs.filament-diameter": r"filament.*diameter|diameter.*filament",
    "specs.supported-filament-diameters": r"filament.*diameter|diameter.*filament",
    "specs.included-nozzle-diameter": r"nozzle",
    "specs.supported-nozzle-diameters": r"nozzle",
    "specs.nozzle-material": r"nozzle",
    "specs.extruder-gear-material": r"extruder.?gear|drive.?(wheel|gear)",
    "specs.included-build-plate": r"build.?plate",
    "specs.supported-build-plates": r"build.?plate",
    "specs.power-input": r"voltage|input|power",
    "specs.max-flow-high-flow-hotend": r"flow",
    "specs.operating-temperature": r"(working|operating).*temp",
    "specs.single-nozzle-print-width": r"(build|print)",
    "specs.dual-nozzle-print-width": r"(build|print)",
}

_WRITTEN = {
    "mm/s²": "mm/s2",
    "mm/s^2": "mm/s2",
    "mm/s2": "mm/s2",
    "m/s²": "m/s2",
    "m/s2": "m/s2",
    "mm³/s": "mm3/s",
    "mm3/s": "mm3/s",
    "mm/s": "mm/s",
    "mm³": "mm",  # a build volume is written as three lengths and then mm³
    "mm": "mm",
    "µm": "um",
    "μm": "um",
    "°c": "degC",
    "℃": "degC",
    "kg": "kg",
    "g": "g",
    "w": "W",
    "v": "V",
    "n": "N",
}
_UNIT = "|".join(re.escape(unit) for unit in sorted(_WRITTEN, key=len, reverse=True))
_NUMBER = re.compile(
    rf"(\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:\s*({_UNIT})(?![a-z0-9/^²³]))?", re.IGNORECASE
)
#: What may stand between numbers that share the unit after the last of them.
_SHARED = re.compile(r"\s*(?:[*\u00d7x,/~\u00b1\u2013-]|or|and|to)\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    status: str
    #: For a value that differs: what the document's rows state, in the published unit.
    stated: str = ""


def quantities(text: str) -> dict[str, set[float]]:
    """The numbers a text states with a unit, in each quantity's published unit."""
    found: dict[str, set[float]] = {}
    waiting: list[float] = []
    end = 0
    for match in _NUMBER.finditer(text):
        if waiting and not _SHARED.fullmatch(text[end : match.start()]):
            waiting = []
        waiting.append(float(match[1].replace(",", "")))
        end = match.end()
        if match[2]:
            quantity, factor = UNITS[_WRITTEN[match[2].lower()]]
            found.setdefault(quantity, set()).update(round(number * factor, 6) for number in waiting)
            waiting = []
    return found


def _numbers(value: Any) -> set[float]:
    """The numbers of a measurement's value: of a point, each that is not zero."""
    if isinstance(value, list):
        return {number for item in value for number in _numbers(item)}
    return {round(float(value), 6)} if value else set()


def _folded(text: str) -> str:
    return " ".join(text.split()).casefold()


def _label(path: str) -> str | None:
    field = re.sub(r"^variants\.[^.]+\.", "", path)
    if field in LABELS:
        return LABELS[field]
    return field.removeprefix("specs.").replace("-", ".?") if field.startswith("specs.") else None


def find(path: str, value: object, rows: list[Row]) -> Found:
    """Whether the rows of a document state the value at ``path``."""
    label = _label(path)
    if label is None or not isinstance(value, dict) or not is_measurement(value):
        return Found(PERSON)
    beside = [said for named, said in rows if re.search(label, named, re.IGNORECASE)]
    said = published(value)
    if "unit" not in said:
        term = said.get("value")
        if not isinstance(term, str):
            return Found(PERSON)  # a count
        return Found(MATCHES if any(_folded(term) in _folded(text) for text in beside) else NOT_FOUND)
    expected = {number for key in ("value", "min", "max") if key in said for number in _numbers(said[key])}
    if not expected:
        return Found(PERSON)  # stated to be empty
    quantity = UNITS[said["unit"]][0]
    stated = {number for text in beside for number in quantities(text).get(quantity, set())}
    if expected <= stated:
        return Found(MATCHES)
    if stated:
        return Found(DIFFERENT, ", ".join(f"{number:g}" for number in sorted(stated)[:8]) + f" {said['unit']}")
    return Found(NOT_FOUND)
