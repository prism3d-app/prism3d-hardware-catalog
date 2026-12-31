"""Reads a Bambu Lab specification sheet: a table of labels and values.

``rows`` takes the table rows out of the PDF. ``printer`` and ``material_system`` turn them into the
values an entry states, each with the sheet's words for it, keyed by the field's path. A row neither
knows is left alone, and nothing is worked out that the sheet does not state.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pdfplumber

type Row = tuple[str, str]
type Value = float | str | tuple[float, ...]


@dataclass(frozen=True)
class Read:
    value: Value
    #: The sheet's words that state it: the row's label and value.
    quote: str


def _text(cell: str) -> str:
    return " ".join(cell.split())


def rows(pdf: bytes) -> list[Row]:
    """Each table row's label and value: its last two cells that hold anything."""
    found: list[Row] = []
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        for page in document.pages:
            for table in page.extract_tables():
                for cells in table:
                    filled = [_text(cell) for cell in cells if cell and cell.strip()]
                    if len(filled) >= 2:
                        found.append((filled[-2], filled[-1]))
    return found


_NUMBER = r"(\d[\d,]*(?:\.\d+)?)"


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def _measure(unit: str) -> Callable[[str], Value | None]:
    """A value that begins with a number and ``unit``."""

    def parse(value: str) -> Value | None:
        found = re.match(rf"{_NUMBER}\s*{unit}", value)
        return _number(found[1]) if found else None

    return parse


_celsius = _measure("(?:°C|℃)")


def _sides(value: str) -> Value | None:
    """Three lengths, as 256*256*256 mm, and nothing else: a sheet that gives several is left alone."""
    found = re.fullmatch(rf"{_NUMBER}\*{_NUMBER}\*{_NUMBER}\s*mm³?", value)
    return tuple(_number(side) for side in found.groups()) if found else None


def _box(value: str) -> Value | None:
    sides = _sides(value)
    return "*".join(f"{side:g}" for side in sides) if isinstance(sides, tuple) else None


def _diameters(value: str) -> Value | None:
    found = re.findall(rf"{_NUMBER}\s*mm", value)
    return ", ".join(found) if found else None


def _words(value: str) -> Value | None:
    return value


def _fitted(value: str) -> Value | None:
    """``stock`` for a part a sheet says is there; nothing for one it calls optional or unavailable."""
    return None if value.startswith(("Not", "Optional")) else "stock"


_FAN = "capabilities.{}"

# A printer's rows: the label, the field it states, and how its value is read.
_PRINTER: dict[str, tuple[str, Callable[[str], Value | None]]] = {
    "Build Volume (W*D*H)": ("volume", _sides),
    "Build Volume (L * W * H)": ("volume", _sides),
    "Max Nozzle Temperature": ("limits.max_nozzle_c", _celsius),
    "Max Heatbed Temperature": ("limits.max_bed_c", _celsius),
    "Max Speed of Toolhead": ("limits.max_speed_mm_s", _measure("mm/s")),
    "Max Acceleration of Toolhead": ("limits.max_acceleration_mm_s2", _measure("mm/s²")),
    "Max Flow for Hotend": ("limits.max_flow_mm3_s", _measure("mm³/s")),
    "Max Flow for Hotend (Standard Flow Hotend)": ("limits.max_flow_mm3_s", _measure("mm³/s")),
    "Active Chamber Heating": ("capabilities.chamber-heater", _fitted),
    "Activated Carbon Filter Type": (_FAN.format("air-filter"), _fitted),
    "HEPA Filter Grade": ("specs.hepa-filter-grade", _words),
    "Pre-filter Grade": ("specs.pre-filter-grade", _words),
    "Part Cooling Fan": (_FAN.format("part-cooling-fan"), _fitted),
    "Auxiliary Part Cooling Fan": (_FAN.format("auxiliary-fan"), _fitted),
    "Chamber Exhaust Fan": (_FAN.format("chamber-fan"), _fitted),
    "Exhaust Fan": (_FAN.format("chamber-fan"), _fitted),
    "Camera": ("capabilities.camera", _fitted),
    "Live View Camera": ("capabilities.camera", _fitted),
    "Door Sensor": ("capabilities.door-sensor", _fitted),
    "Filament Run Out Sensor": ("capabilities.filament-runout-sensor", _fitted),
    "Power Loss Recovery": ("capabilities.power-loss-recovery", _fitted),
    "Supported Nozzle Diameter": ("specs.supported-nozzle-diameters", _diameters),
    "Included Nozzle Diameter": ("specs.included-nozzle-diameter", _measure("mm")),
    "Nozzle": ("specs.nozzle-material", _words),
    "Included Nozzle Material": ("specs.nozzle-material", _words),
    "Extruder Gear": ("specs.extruder-gear-material", _words),
    "Filament Diameter": ("specs.filament-diameter", _measure("mm")),
    "Included Build Plate Type": ("specs.included-build-plate", _words),
    "Supported Build Plate Type": ("specs.supported-build-plates", _words),
    "Physical Dimensions": ("specs.dimensions", _box),
    "Product Dimensions": ("specs.dimensions", _box),
    "Net Weight": ("specs.weight", _measure("kg")),
    "Max Power": ("specs.max-power", _measure("W")),
}

_MATERIAL_SYSTEM: dict[str, tuple[str, Callable[[str], Value | None]]] = {
    "Dimensions": ("specs.dimensions", _box),
    "Net Weight": ("specs.weight", _measure("kg")),
    "Housing Material": ("specs.housing-material", _words),
    "Flame Retardant Grade": ("specs.flame-retardant-grade", _words),
    "Highest Temperature": ("drying.max_c", _celsius),
}


def _labelled(found: list[Row]) -> Iterator[tuple[str, str, str]]:
    """Each row's label as the sheet has it, the label without its footnote mark, and its value."""
    before = ""
    for label, value in found:
        plain = _text(label.rstrip("*¹²³ )") + (")" if label.rstrip("*¹²³ ").endswith(")") else ""))
        # "Max Temperature" says whose only by the row above it.
        yield (
            label,
            ("Chamber Max Temperature" if plain == "Max Temperature" and before == "Active Chamber Heating" else plain),
            value,
        )
        before = plain


def _read(found: list[Row], known: dict[str, tuple[str, Callable[[str], Value | None]]]) -> dict[str, Read]:
    """The first row of each field: a sheet repeats some labels for a laser or another edition."""
    read: dict[str, Read] = {}
    for label, plain, value in _labelled(found):
        if plain in known:
            field, parse = known[plain]
            parsed = parse(value)
            if parsed is not None:
                read.setdefault(field, Read(parsed, f"{label} {value}"))
    return read


def printer(found: list[Row]) -> dict[str, Read]:
    return _read(found, _PRINTER | {"Chamber Max Temperature": ("limits.max_chamber_c", _celsius)})


def material_system(found: list[Row]) -> dict[str, Read]:
    return _read(found, _MATERIAL_SYSTEM)
