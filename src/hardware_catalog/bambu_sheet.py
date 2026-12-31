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
from typing import Any

import pdfplumber
from pdfplumber.page import Page

type Row = tuple[str, str]
#: What an entry states at a path: a number with its unit, a term, or a count.
type Value = float | str | dict[str, Any]


@dataclass(frozen=True)
class Read:
    value: Value
    #: The sheet's words that state it: the row's label and value.
    quote: str


def _text(cell: str) -> str:
    return " ".join(cell.split())


def _stray(chars: list[dict[str, Any]]) -> set[tuple[float, float]]:
    """Where a space lies on top of a character: the page shows none there, and it would split a number."""
    solid = [c for c in chars if not c["text"].isspace()]
    return {
        (space["x0"], space["top"])
        for space in chars
        if space["text"].isspace()
        and any(abs(c["top"] - space["top"]) < 1 and c["x0"] < (space["x0"] + space["x1"]) / 2 < c["x1"] for c in solid)
    }


def _tables(page: Page) -> list[list[list[str | None]]]:
    stray = _stray(page.chars)
    shown = page.filter(lambda item: item["object_type"] != "char" or (item["x0"], item["top"]) not in stray)
    return shown.extract_tables()


def rows(pdf: bytes) -> list[Row]:
    """Each table row's label and value: its last two cells that hold anything."""
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        tables = [table for page in document.pages for table in _tables(page)]
    filled = [[_text(cell) for cell in cells if cell and cell.strip()] for table in tables for cells in table]
    return [(cells[-2], cells[-1]) for cells in filled if len(cells) >= 2]


_NUMBER = r"(\d[\d,]*(?:\.\d+)?)"


def _number(text: str) -> float:
    number = float(text.replace(",", ""))
    return int(number) if number.is_integer() else number


def _is(value: object, unit: str) -> dict[str, Any]:
    """A number, or several, as an entry states it: with its unit."""
    return {"value": value, "unit": unit}


def _measure(pattern: str, unit: str) -> Callable[[str], Value | None]:
    """A value that begins with a number and what ``pattern`` matches, which is ``unit``."""

    def parse(value: str) -> Value | None:
        found = re.match(rf"{_NUMBER}\s*{pattern}", value)
        return _is(_number(found[1]), unit) if found else None

    return parse


_celsius = _measure("(?:°C|℃)", "degC")


def _acceleration(value: str) -> Value | None:
    found = re.match(rf"{_NUMBER}\s*(mm|m)/s(?:²|2)", value)
    return _is(_number(found[1]), f"{found[2]}/s2") if found else None


def _bare_celsius(value: str) -> Value | None:
    """A temperature whose unit the sheet prints with a mark its text does not keep."""
    found = re.fullmatch(rf"{_NUMBER}\s*(?:°C|℃)?", value)
    return _is(_number(found[1]), "degC") if found else None


def _sides(value: str) -> Any:
    """Three lengths, as 256*256*256 mm, and nothing else: a sheet that gives several is left alone."""
    found = re.fullmatch(rf"{_NUMBER}\s*[*x]\s*{_NUMBER}\s*[*x]\s*{_NUMBER}\s*mm³?", value)
    return tuple(_number(side) for side in found.groups()) if found else None


def _box(value: str) -> Value | None:
    sides = _sides(value)
    return _is(list(sides), "mm") if sides else None


def _diameters(value: str) -> Value | None:
    found = re.findall(rf"{_NUMBER}\s*mm", value)
    return _is([_number(each) for each in found], "mm") if found else None


def _words(value: str) -> Value | None:
    return {"value": " ".join(value.split())}


def _enclosed(value: str) -> Value | None:
    return "stock" if value == "Enclosed" else None


def _fitted(value: str) -> Value | None:
    """``stock`` for a part a sheet says is there; nothing for one it calls optional or unavailable."""
    return None if value.startswith(("Not", "Optional")) else "stock"


_FAN = "capabilities.{}.availability"

# A printer's rows: the label, the field it states, and how its value is read.
_PRINTER: dict[str, tuple[str, Callable[[str], Value | None]]] = {
    "Build Volume (W*D*H)": ("volume", _sides),
    "Build Volume (L * W * H)": ("volume", _sides),
    "Max Nozzle Temperature": ("limits.max_nozzle", _celsius),
    "Max Heatbed Temperature": ("limits.max_bed", _celsius),
    "Max Speed of Toolhead": ("limits.max_speed", _measure("mm/s", "mm/s")),
    "Max Acceleration of Toolhead": ("limits.max_acceleration", _acceleration),
    "Max Hot End Temperature": ("limits.max_nozzle", _bare_celsius),
    "Max Build Plate Temperature": ("limits.max_bed", _bare_celsius),
    "Max Hot End Flow": ("limits.max_flow", _measure("mm³/s", "mm3/s")),
    "Max Flow for Hotend (Optional High Flow Hotend)": ("specs.max-flow-high-flow-hotend", _measure("mm³/s", "mm3/s")),
    "Toolhead Camera": ("capabilities.camera.availability", _fitted),
    "Chamber Monitoring Camera": ("capabilities.camera.availability", _fitted),
    "Filament Tangle Sensor": ("capabilities.filament-tangle-sensor.availability", _fitted),
    "Power Loss Recover": ("capabilities.power-loss-recovery.availability", _fitted),
    "Enclosure Type": ("capabilities.enclosure.availability", _enclosed),
    "External Exhaust Fan": (_FAN.format("chamber-fan"), _fitted),
    "Air Filter": (_FAN.format("air-filter"), _fitted),
    "Supported Filament Diameter": ("specs.supported-filament-diameters", _diameters),
    "Nozzle Diameter (Included)": ("specs.included-nozzle-diameter", _measure("mm", "mm")),
    "Extruder Gears": ("specs.extruder-gear-material", _words),
    "Build Plate (Included)": ("specs.included-build-plate", _words),
    "Max Flow for Hotend": ("limits.max_flow", _measure("mm³/s", "mm3/s")),
    "Max Flow for Hotend (Standard Flow Hotend)": ("limits.max_flow", _measure("mm³/s", "mm3/s")),
    "Active Chamber Heating": ("capabilities.chamber-heater.availability", _fitted),
    "Activated Carbon Filter Type": (_FAN.format("air-filter"), _fitted),
    "HEPA Filter Grade": ("specs.hepa-filter-grade", _words),
    "Pre-filter Grade": ("specs.pre-filter-grade", _words),
    "Part Cooling Fan": (_FAN.format("part-cooling-fan"), _fitted),
    "Auxiliary Part Cooling Fan": (_FAN.format("auxiliary-fan"), _fitted),
    "Chamber Exhaust Fan": (_FAN.format("chamber-fan"), _fitted),
    "Exhaust Fan": (_FAN.format("chamber-fan"), _fitted),
    "Camera": ("capabilities.camera.availability", _fitted),
    "Live View Camera": ("capabilities.camera.availability", _fitted),
    "Door Sensor": ("capabilities.door-sensor.availability", _fitted),
    "Filament Run Out Sensor": ("capabilities.filament-runout-sensor.availability", _fitted),
    "Power Loss Recovery": ("capabilities.power-loss-recovery.availability", _fitted),
    "Supported Nozzle Diameter": ("specs.supported-nozzle-diameters", _diameters),
    "Included Nozzle Diameter": ("specs.included-nozzle-diameter", _measure("mm", "mm")),
    "Nozzle": ("specs.nozzle-material", _words),
    "Included Nozzle Material": ("specs.nozzle-material", _words),
    "Extruder Gear": ("specs.extruder-gear-material", _words),
    "Filament Diameter": ("specs.filament-diameter", _measure("mm", "mm")),
    "Included Build Plate Type": ("specs.included-build-plate", _words),
    "Supported Build Plate Type": ("specs.supported-build-plates", _words),
    "Physical Dimensions": ("specs.dimensions", _box),
    "Dimensions (WxDxH)": ("specs.dimensions", _box),
    "Product Dimensions": ("specs.dimensions", _box),
    "Net Weight": ("specs.weight", _measure("kg", "kg")),
    "Max Power": ("specs.max-power", _measure("W", "W")),
}

#: A row of one of these labels states a lowest and a highest temperature.
_RANGES = ("Working Temperature", "Operating Temperature")

_MATERIAL_SYSTEM: dict[str, tuple[str, Callable[[str], Value | None]]] = {
    "Dimensions": ("specs.dimensions", _box),
    "Net Weight": ("specs.weight", _measure("kg", "kg")),
    "Housing Material": ("specs.housing-material", _words),
    "Flame Retardant Grade": ("specs.flame-retardant-grade", _words),
    "Highest Temperature": ("drying.max_temperature", _celsius),
    "Voltage": ("specs.power-input", _words),
    "Input": ("specs.power-input", _words),
}


def _labelled(found: list[Row]) -> Iterator[tuple[str, str, str]]:
    """Each row's label as the sheet has it, the label without its footnote mark, and its value."""
    before = ""
    for label, value in found:
        # A footnote mark is an asterisk or a raised figure, sometimes with a bracket of its own.
        plain = _text(re.sub(r"(?:\s*(?:\*|[¹²³]\)?))+$", "", label))
        # "Max Temperature" says whose only by the row above it.
        yield (
            label,
            ("Chamber Max Temperature" if plain == "Max Temperature" and before == "Active Chamber Heating" else plain),
            value,
        )
        before = plain


def _nozzles(value: str) -> dict[str, Any]:
    """What a build volume stated for each of two nozzles says: the whole volume, the two positions,
    and how wide one nozzle and both print. A width the nozzles differ in is not one value."""
    stated = re.findall(rf"(Single Nozzle|Dual Nozzle|Total)[^:]*: {_NUMBER}\*{_NUMBER}\*{_NUMBER}", value)
    sizes = {name: tuple(_number(side) for side in sides) for name, *sides in stated}
    if "Total" not in sizes or "Dual Nozzle" not in sizes:
        return {}
    said: dict[str, Any] = {"volume": sizes["Total"], "tools.positions": 2}
    said["specs.dual-nozzle-print-width"] = _is(sizes["Dual Nozzle"][0], "mm")
    if "Single Nozzle" in sizes:
        said["specs.single-nozzle-print-width"] = _is(sizes["Single Nozzle"][0], "mm")
    return said


def _temperatures(value: str) -> dict[str, Value | None]:
    found = re.fullmatch(rf"{_NUMBER}\s*(?:°C|℃)?\s*[-\u2013]\s*{_NUMBER}\s*(?:°C|℃)", value)
    if not found:
        return {}
    span = {"min": _number(found[1]), "max": _number(found[2]), "unit": "degC"}
    return {"specs.operating-temperature": span}


def _conditions(field: str, value: str) -> str:
    if field == "specs.max-flow-high-flow-hotend":
        found = re.search(r"\(Test parameters: (.*)\)", value)
        return found[1] if found else ""
    if field == "specs.max-power":
        found = re.search(rf"{_NUMBER}\s*W\s*@\s*110\s*V", value)
        return f"at 220 V; {found[1]} W at 110 V" if found else ""
    return ""


def _volume(sides: Value | tuple[float, ...] | None) -> dict[str, Value | None]:
    """A build volume, as the height and the outline an entry states."""
    if not isinstance(sides, tuple):
        return {"volume.height": None, "volume.outline.polygon": None}
    across, deep, high = sides
    outline = [[0, 0], [across, 0], [across, deep], [0, deep]]
    return {"volume.height": _is(high, "mm"), "volume.outline.polygon": _is(outline, "mm")}


def _fields(
    plain: str, value: str, known: dict[str, tuple[str, Callable[[str], Value | None]]]
) -> dict[str, Value | None]:
    """The fields a row states, each with what is read of it: None when its value is not understood."""
    if plain.startswith("Build Volume") and "Nozzle" in value:
        said = _nozzles(value)
        return _volume(said.pop("volume")) | said if said else {}
    if plain in _RANGES:
        return _temperatures(value)
    if plain not in known:
        return {}
    field, parse = known[plain]
    # A power given for two editions reads as the higher voltage's, the other being a condition.
    if field == "specs.max-power":
        value = re.sub("^High-voltage [Vv]ersion: ", "", value)
    return _volume(parse(value)) if field == "volume" else {field: parse(value)}


def _own(found: list[Row]) -> list[Row]:
    """The rows about the machine itself. A sheet goes on to its laser module, or to the material
    system it ships with, whose rows share labels with the machine's."""
    packaged = 0
    for index, (label, _) in enumerate(found):
        packaged += label == "Package Dimensions"
        if label in ("Laser Type", "Cutting Area") or packaged == 2:
            return found[:index]
    return found


def _read(found: list[Row], known: dict[str, tuple[str, Callable[[str], Value | None]]]) -> dict[str, Read]:
    """The first row of each field: a sheet repeats some labels for a laser or another edition. A
    first row that is not understood still claims its field, so a later one cannot stand for it."""
    read: dict[str, Read | None] = {}
    for label, plain, value in _labelled(found):
        said: Read | None
        for field, parsed in _fields(plain, value, known).items():
            under = _conditions(field, value)
            if under and isinstance(parsed, dict):
                said = Read(parsed | {"conditions": under}, f"{label} {value}")
            else:
                said = None if parsed is None else Read(parsed, f"{label} {value}")
            read.setdefault(field, said)
    return {field: said for field, said in read.items() if said is not None}


def printer(found: list[Row]) -> dict[str, Read]:
    return _read(_own(found), _PRINTER | {"Chamber Max Temperature": ("limits.max_chamber", _celsius)})


def material_system(found: list[Row]) -> dict[str, Read]:
    return _read(found, _MATERIAL_SYSTEM)
