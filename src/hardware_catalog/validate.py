"""Checks the catalog: each file against its schema, each name against what it names, and each value
against the source it rests on. ``hardware-validate`` prints what is wrong and fails if anything is.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from hardware_catalog.load import KINDS, Catalog, Entry, Problem, load
from hardware_catalog.measure import UNITS, is_measurement, published

SCHEMAS = Path(__file__).resolve().parents[2] / "schema"

# What an entry is, where it is sold and what others call it: these state nothing a source must support.
UNSOURCED = {"id", "brand", "name", "moved_from", "aliases", "links", "sources"}

# Who says so. A value's grade is the best of the sources that support it.
GRADES = ("official", "third-party", "user-reported")

# The narrowest and widest a diameter can be, in mm: enough to catch a number stated in the wrong unit.
DIAMETERS = {"filament_diameters": (1.0, 3.5), "filament_diameter": (1.0, 3.5), "diameter": (0.1, 3.0)}


@cache
def _registry() -> Registry[Any]:
    resources = []
    for path in sorted(SCHEMAS.glob("*.schema.json")):
        schema = json.loads(path.read_text())
        resources.append((schema["$id"], Resource.from_contents(schema)))
    return Registry().with_resources(resources)


@cache
def validator(name: str) -> Draft202012Validator:
    """The validator for ``schema/<name>.schema.json``, with the shared definitions it refers to."""
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text())
    return Draft202012Validator(schema, registry=_registry(), format_checker=FormatChecker())


def _schema_problems(name: str, contents: Entry) -> Iterator[str]:
    for error in sorted(
        validator(name).iter_errors(contents), key=lambda error: [str(part) for part in error.absolute_path]
    ):
        where = ".".join(str(part) for part in error.absolute_path) or "the file"
        yield f"{where}: {error.message}"


def leaves(value: object, path: str = "") -> Iterator[str]:
    """The path of every value in an entry. A list, and a number with its unit, is one value: its source
    supports it whole."""
    if isinstance(value, dict) and value and not is_measurement(value):
        for key, inner in value.items():
            yield from leaves(inner, f"{path}.{key}" if path else str(key))
    else:
        yield path


def _within(path: str, field: str) -> bool:
    return path == field or path.startswith(f"{field}.")


def supports(source: Entry, path: str) -> bool:
    """Whether a source supports the value at ``path``."""
    return any(_within(path, field) for field in source.get("fields", []))


def stated(entry: Entry) -> list[str]:
    """The path of every value an entry states that a source must support."""
    return [path for key, value in entry.items() if key not in UNSOURCED for path in leaves(value, key)]


def grades(entry: Entry) -> dict[str, str]:
    """The grade of each value an entry states, by its path. A value no source supports has none."""
    found: dict[str, str] = {}
    paths = stated(entry)
    for grade in GRADES:
        sources = [source for source in entry.get("sources", []) if source.get("grade") == grade]
        for path in paths:
            if path not in found and any(supports(source, path) for source in sources):
                found[path] = grade
    return found


def _source_problems(entry: Entry) -> Iterator[str]:
    """Every value has a source, and every source is of a value the entry has."""
    paths = stated(entry)
    graded = grades(entry)
    for path in paths:
        if path not in graded:
            yield f"{path}: no source supports it"
    for field in (field for source in entry.get("sources", []) for field in source["fields"]):
        if not any(_within(path, field) for path in paths):
            yield f"a source supports {field}, which the entry does not state"


def _grade_problems(entry: Entry, catalog: Catalog) -> Iterator[str]:
    """An official source is the maker's own; a third-party one is anyone else's."""
    brand = entry["brand"]
    own = {brand, *catalog.terms("brands").get(brand, {}).get("published_by", [])}
    for index, source in enumerate(entry["sources"]):
        if source["grade"] == "official" and source["publisher"] not in own:
            yield f"sources.{index}: {source['publisher']!r} is not {brand!r}, so it is a third-party source"
        if source["grade"] == "third-party" and source["publisher"] in own:
            yield f"sources.{index}: {source['publisher']!r} is the maker, so it is an official source"


def _measurements(value: object, path: str = "") -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Every number with its unit, wherever it sits: its path, its field's name and itself."""
    if isinstance(value, dict) and is_measurement(value):
        yield path, path.rpartition(".")[2], value
        return
    inner: list[tuple[object, object]] = []
    if isinstance(value, dict):
        inner = list(value.items())
    elif isinstance(value, list):
        inner = list(enumerate(value))
    for key, each in inner:
        yield from _measurements(each, f"{path}.{key}" if path else str(key))


def _measurement_problems(entry: Entry) -> Iterator[str]:
    for path, name, measurement in _measurements(entry):
        converted = published(measurement)
        if "min" in converted and "max" in converted and converted["min"] > converted["max"]:
            yield f"{path}: its min is more than its max"
        if name in DIAMETERS and not path.startswith("specs.") and "value" in converted:
            low, high = DIAMETERS[name]
            values = converted["value"] if isinstance(converted["value"], list) else [converted["value"]]
            if not all(low <= each <= high for each in values):
                yield f"{path}: a diameter is from {low:g} to {high:g} mm"


def _table(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


class _References:
    """Checks that each name an entry uses is one the catalog has."""

    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog
        self.found: list[str] = []

    def term(self, vocabulary: str, value: object, where: str) -> None:
        if value is not None and value not in self.catalog.terms(vocabulary):
            self.found.append(f"{where}: {value!r} is not in the {vocabulary} vocabulary")

    def entry(self, kind: str, value: object, where: str) -> None:
        if value is not None and value not in self.catalog.ids(kind):
            self.found.append(f"{where}: no entry {value!r} in {kind}")

    def variants(self, variants: object, where: str) -> None:
        for index, variant in enumerate(_list(variants)):
            self.variant(variant, f"{where}.{index}")

    def variant(self, variant: object, where: str) -> None:
        self.term("nozzle-materials", _table(variant).get("material"), f"{where}.material")
        self.term("flow-classes", _table(variant).get("flow"), f"{where}.flow")

    def capabilities(self, value: object, where: str) -> None:
        for name in _table(value):
            self.term("capabilities", name, f"{where}.{name}")

    def specs(self, value: object, where: str) -> None:
        properties = self.catalog.terms("properties")
        for name, spec in _table(value).items():
            self.term("properties", name, f"{where}.{name}")
            quantity = properties.get(name, {}).get("quantity")
            unit = _table(spec).get("unit")
            if quantity is None and unit is not None:
                self.found.append(f"{where}.{name}: it takes no unit")
            elif quantity is not None and UNITS.get(str(unit), ("", 0))[0] != quantity:
                units = " or ".join(repr(each) for each, (of, _) in UNITS.items() if of == quantity)
                self.found.append(f"{where}.{name}: its unit is {units}")
            elif quantity is not None and isinstance(_table(spec).get("value"), str):
                self.found.append(f"{where}.{name}: its value is a number")

    def fit(self, value: object, where: str = "fit") -> None:
        """A part's fit names printers, and only variants and positions those printers have."""
        for printer, stated in _table(value).items():
            self.entry("printers", printer, f"{where}.{printer}")
            target = self.catalog.entry("printers", printer) or {}
            for variant in _list(_table(stated).get("variants")):
                if variant not in _table(target.get("variants")):
                    self.found.append(f"{where}.{printer}.variants: {printer!r} has no variant {variant!r}")
            positions = _table(target.get("tools")).get("positions")
            for position in _list(_table(stated).get("positions")):
                if isinstance(positions, int) and position > positions:
                    self.found.append(f"{where}.{printer}.positions: position {position} of {positions}")

    def shared(self, entry: Entry) -> None:
        self.term("brands", entry.get("brand"), "brand")
        self.specs(entry.get("specs"), "specs")
        self.capabilities(entry.get("capabilities"), "capabilities")
        self.fit(entry.get("fit"))
        for source in _list(entry.get("sources")):
            self.term("brands", _table(source).get("publisher"), "sources.publisher")
        for link in _list(entry.get("links")):
            self.term("stores", _table(link).get("store"), "links.store")
        for need in _list(entry.get("requires")):
            self.entry(str(_table(need).get("kind")), _table(need).get("id"), "requires")

    def body(self, body: Entry, where: str, positions: object) -> None:
        """What a printer and each of its variants may state. A variant counts its printer's positions."""
        prefix = f"{where}." if where else ""
        self.term("motion-systems", body.get("motion"), f"{prefix}motion")
        self.term("plate-formats", body.get("plate_format"), f"{prefix}plate_format")
        self.capabilities(body.get("capabilities"), f"{prefix}capabilities")
        tools = _table(body.get("tools"))
        positions = tools.get("positions", positions)
        for toolhead in _list(tools.get("accepts")):
            self.entry("toolheads", toolhead, f"{prefix}tools.accepts")
        self.term("hotend-mounts", tools.get("hotend_mount"), f"{prefix}tools.hotend_mount")
        for position, fitted in _table(tools.get("stock")).items():
            at = f"{prefix}tools.stock.{position}"
            for field, kind in (
                ("toolhead", "toolheads"),
                ("extruder", "extruders"),
                ("hotend", "hotends"),
                ("nozzle", "nozzles"),
            ):
                self.entry(kind, _table(fitted).get(field), f"{at}.{field}")
            self.variant(_table(fitted).get("nozzle_variant"), f"{at}.nozzle_variant")
        for name in ("stock", "reach"):
            for position in _table(tools.get(name)):
                if isinstance(positions, int) and int(position) > positions:
                    self.found.append(f"{prefix}tools.{name}.{position}: position {position} of {positions}")
        for unit in _list(_table(body.get("material_systems")).get("stock")):
            self.entry("material-systems", unit, f"{prefix}material_systems.stock")
        plate = body.get("stock_plate")
        self.entry("plates", plate, f"{prefix}stock_plate")
        stocked = self.catalog.entry("plates", plate)
        if stocked is not None and "plate_format" in body and body["plate_format"] not in formats(stocked):
            sold = ", ".join(sorted(map(repr, formats(stocked))))
            self.found.append(f"{prefix}stock_plate: {plate!r} is of format {sold}")


def _form(entry: Entry, check: _References) -> None:
    """A design has a license and a kit builds a design; a product has neither."""
    form = entry.get("form")
    if ("license" in entry) != (form == "design"):
        check.found.append("license: a design names its license, and only a design")
    if ("implements" in entry) != (form == "kit"):
        check.found.append("implements: a kit names the design it builds, and only a kit")


def _printer(entry: Entry, check: _References) -> None:
    _form(entry, check)
    built = _table(entry.get("implements"))
    check.entry("printers", built.get("printer"), "implements.printer")
    design = check.catalog.entry("printers", built.get("printer"))
    if design is not None:
        if design.get("form") != "design":
            check.found.append(f"implements.printer: {design.get('id')!r} is not a design")
        if "variant" in built and built["variant"] not in _table(design.get("variants")):
            check.found.append(f"implements.variant: {design.get('id')!r} has no variant {built['variant']!r}")
    check.body(entry, "", None)
    positions = _table(entry.get("tools")).get("positions")
    for name, variant in _table(entry.get("variants")).items():
        check.body(_table(variant), f"variants.{name}", positions)
        check.specs(_table(variant).get("specs"), f"variants.{name}.specs")


def _toolhead(entry: Entry, check: _References) -> None:
    check.entry("extruders", entry.get("extruder"), "extruder")
    check.entry("hotends", entry.get("hotend"), "hotend")
    check.term("hotend-mounts", entry.get("hotend_mount"), "hotend_mount")
    check.term("nozzle-interfaces", entry.get("nozzle_interface"), "nozzle_interface")


def _extruder(entry: Entry, check: _References) -> None:
    check.term("nozzle-interfaces", entry.get("nozzle_interface"), "nozzle_interface")


def _hotend(entry: Entry, check: _References) -> None:
    check.term("nozzle-interfaces", entry.get("nozzle_interface"), "nozzle_interface")
    check.term("hotend-mounts", entry.get("mount"), "mount")
    check.variants(entry.get("nozzles"), "nozzles")


def _nozzle(entry: Entry, check: _References) -> None:
    check.term("nozzle-interfaces", entry.get("interface"), "interface")
    check.variants(entry.get("variants"), "variants")
    sold = {_diameter(variant) for variant in _list(entry.get("variants"))}
    for index, stated in enumerate(_list(entry.get("flow_rates"))):
        if _diameter(stated) not in sold:
            check.found.append(f"flow_rates.{index}.diameter: it is not the diameter of a variant")


def _diameter(value: object) -> object:
    """A size's diameter in the published unit, so that sizes compare whatever unit states them."""
    measurement = _table(_table(value).get("diameter"))
    return published(measurement).get("value") if measurement else None


def formats(plate: Entry) -> set[object]:
    """The formats a plate is sold in: its own, or each of its variants'."""
    return {
        plate.get("format"),
        *(_table(variant).get("format") for variant in _table(plate.get("variants")).values()),
    } - {None}


def _plate(entry: Entry, check: _References) -> None:
    if ("format" in entry) == ("variants" in entry):
        check.found.append("format: a plate names its format, or the variants it is sold in, and not both")
    check.term("plate-formats", entry.get("format"), "format")
    for name, variant in _table(entry.get("variants")).items():
        check.term("plate-formats", _table(variant).get("format"), f"variants.{name}.format")
        check.specs(_table(variant).get("specs"), f"variants.{name}.specs")
        check.fit(_table(variant).get("fit"), f"variants.{name}.fit")
    for name, side in _table(entry.get("sides")).items():
        check.term("surfaces", _table(side).get("surface"), f"sides.{name}.surface")
    for name, colorway in _table(entry.get("colorways")).items():
        if "side_b" in colorway and "b" not in _table(entry.get("sides")):
            check.found.append(f"colorways.{name}.side_b: the plate has no side b")


def _material_system(entry: Entry, check: _References) -> None:
    if ("license" in entry) != (entry.get("form") == "design"):
        check.found.append("license: a design names its license, and only a design")


def _add_on(entry: Entry, check: _References) -> None:
    check.term("add-on-categories", entry.get("category"), "category")
    check.capabilities(entry.get("provides"), "provides")


# An extruder states nothing but what every entry may.
_BY_KIND = {
    "printers": _printer,
    "toolheads": _toolhead,
    "extruders": _extruder,
    "hotends": _hotend,
    "nozzles": _nozzle,
    "plates": _plate,
    "material-systems": _material_system,
    "add-ons": _add_on,
}


def _reference_problems(kind: str, entry: Entry, catalog: Catalog) -> list[str]:
    check = _References(catalog)
    check.shared(entry)
    if kind in _BY_KIND:
        _BY_KIND[kind](entry, check)
    return check.found


def _entry_problems(kind: str, path: Path, entry: Entry, catalog: Catalog) -> Iterator[str]:
    wrong = list(_schema_problems(KINDS[kind], entry))
    yield from wrong
    if wrong:
        return  # the checks below read the entry as its schema describes it
    if entry["id"] != path.stem:
        yield f"id {entry['id']!r} is not the file's name"
    if entry["brand"] != path.parent.name:
        yield f"brand {entry['brand']!r} is not the file's directory"
    yield from _reference_problems(kind, entry, catalog)
    yield from _measurement_problems(entry)
    yield from _grade_problems(entry, catalog)
    yield from _source_problems(entry)


def _vocabulary_problems(catalog: Catalog) -> Iterator[Problem]:
    seen: dict[str, Path] = {}
    for path, contents in catalog.vocabularies.items():
        for message in _schema_problems("vocabulary", contents):
            yield Problem(path, message)
        name = str(contents.get("vocabulary"))
        if name != path.stem:
            yield Problem(path, f"vocabulary {name!r} is not the file's name")
        if name in seen:
            yield Problem(path, f"{seen[name]} already holds this vocabulary")
        seen.setdefault(name, path)


def validate(root: Path) -> list[Problem]:
    """Everything wrong with the catalog under ``root``, in file order."""
    catalog = load(root)
    problems = [*catalog.problems, *_vocabulary_problems(catalog)]
    # An id names one entry in the whole catalog, whatever its kind: a release keys every entry by it.
    first: dict[str, Path] = {}
    for kind, entries in catalog.entries.items():
        for path, entry in entries.items():
            problems += [Problem(path, message) for message in _entry_problems(kind, path, entry, catalog)]
            for identity in [str(entry.get("id")), *map(str, _list(entry.get("moved_from")))]:
                if identity in first:
                    problems.append(Problem(path, f"{first[identity]} already has the id {identity!r}"))
                first.setdefault(identity, path)
    return problems


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    problems = validate(root)
    for problem in problems:
        print(problem, file=sys.stderr)
    catalog = load(root)
    count = sum(len(entries) for entries in catalog.entries.values())
    print(f"{count} entries, {len(catalog.vocabularies)} vocabularies, {len(problems)} problems")
    sys.exit(1 if problems else 0)
