"""Checks the catalog: each file against its schema, each name against what it names, and each value
against the maker's words for it. ``hardware-validate`` prints what is wrong and fails if anything is.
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

SCHEMAS = Path(__file__).resolve().parents[2] / "schema"

# What an entry is, not what a maker states of it: these need no quote.
UNQUOTED = {"id", "brand", "name", "tier", "aliases", "evidence"}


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
    for error in sorted(validator(name).iter_errors(contents), key=lambda error: list(error.absolute_path)):
        where = ".".join(str(part) for part in error.absolute_path) or "the file"
        yield f"{where}: {error.message}"


def leaves(value: object, path: str = "") -> Iterator[str]:
    """The path of every value in an entry. A list is one value: its evidence quotes it whole."""
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            yield from leaves(inner, f"{path}.{key}" if path else str(key))
    else:
        yield path


def _within(path: str, field: str) -> bool:
    return path == field or path.startswith(f"{field}.")


def _evidence_problems(entry: Entry) -> Iterator[str]:
    """Every value has a quote, and every quote is of a value the entry has."""
    stated = [path for key, value in entry.items() if key not in UNQUOTED for path in leaves(value, key)]
    quoted = [field for evidence in entry.get("evidence", []) for field in evidence.get("quotes", {})]
    for path in stated:
        if not any(_within(path, field) for field in quoted):
            yield f"{path}: no evidence quotes it"
    for field in quoted:
        if not any(_within(path, field) for path in stated):
            yield f"evidence quotes {field}, which the entry does not state"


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

    def entries(self, kind: str, values: object, where: str) -> None:
        for value in values if isinstance(values, list) else []:
            self.entry(kind, value, where)

    def variant(self, variant: object, where: str) -> None:
        if isinstance(variant, dict):
            self.term("nozzle-materials", variant.get("material"), f"{where}.material")
            self.term("flow-classes", variant.get("flow"), f"{where}.flow")

    def shared(self, entry: Entry) -> None:
        self.term("brands", entry.get("brand"), "brand")
        properties = self.catalog.terms("properties")
        for name, spec in _table(entry.get("specs")).items():
            self.term("properties", name, f"specs.{name}")
            unit = properties.get(name, {}).get("unit")
            if unit is not None and _table(spec).get("unit") != unit:
                self.found.append(f"specs.{name}: its unit is {unit!r}")
        for name in _table(entry.get("capabilities")):
            self.term("capabilities", name, f"capabilities.{name}")
        for evidence in entry.get("evidence", []) if isinstance(entry.get("evidence"), list) else []:
            self.term("brands", _table(evidence).get("publisher"), "evidence.publisher")


def _table(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _printer(entry: Entry, check: _References) -> None:
    check.term("motion-systems", entry.get("motion"), "motion")
    check.term("plate-formats", entry.get("plate_format"), "plate_format")
    tools = _table(entry.get("tools"))
    check.entries("toolheads", tools.get("accepts"), "tools.accepts")
    positions = tools.get("positions")
    for index, fitted in enumerate(tools.get("stock", [])):
        where = f"tools.stock.{index}"
        check.entry("toolheads", _table(fitted).get("toolhead"), f"{where}.toolhead")
        check.entry("nozzles", _table(fitted).get("nozzle"), f"{where}.nozzle")
        check.variant(_table(fitted).get("variant"), f"{where}.variant")
    for name in ("stock", "reach"):
        for index, item in enumerate(tools.get(name, [])):
            position = _table(item).get("position")
            if isinstance(position, int) and isinstance(positions, int) and position > positions:
                check.found.append(f"tools.{name}.{index}: position {position} of {positions}")
    systems = _table(entry.get("material_systems"))
    check.entries("material-systems", systems.get("accepts"), "material_systems.accepts")
    check.entries("material-systems", systems.get("stock"), "material_systems.stock")
    check.entry("plates", entry.get("stock_plate"), "stock_plate")
    for plate in check.catalog.entries.get("plates", {}).values():
        if plate.get("id") == entry.get("stock_plate") and plate.get("format") != entry.get("plate_format"):
            check.found.append(f"stock_plate: {plate.get('id')!r} is of format {plate.get('format')!r}")


def _toolhead(entry: Entry, check: _References) -> None:
    check.term("nozzle-interfaces", entry.get("nozzle_interface"), "nozzle_interface")
    check.entries("printers", entry.get("fits_printers"), "fits_printers")


def _nozzle(entry: Entry, check: _References) -> None:
    check.term("nozzle-interfaces", entry.get("interface"), "interface")
    for index, variant in enumerate(entry.get("variants", [])):
        check.variant(variant, f"variants.{index}")
    check.entries("printers", entry.get("excludes_printers"), "excludes_printers")


def _plate(entry: Entry, check: _References) -> None:
    check.term("plate-formats", entry.get("format"), "format")
    for index, side in enumerate(entry.get("sides", [])):
        check.term("surfaces", _table(side).get("surface"), f"sides.{index}.surface")
    check.entries("printers", entry.get("excludes_printers"), "excludes_printers")


def _material_system(entry: Entry, check: _References) -> None:
    check.entries("printers", entry.get("fits_printers"), "fits_printers")


_BY_KIND = {
    "printers": _printer,
    "toolheads": _toolhead,
    "nozzles": _nozzle,
    "plates": _plate,
    "material-systems": _material_system,
}


def _reference_problems(kind: str, entry: Entry, catalog: Catalog) -> list[str]:
    check = _References(catalog)
    check.shared(entry)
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
    if entry["tier"] != "reviewed":
        yield "tier: only reviewed entries are kept until profile-only values may be published"
    yield from _reference_problems(kind, entry, catalog)
    yield from _evidence_problems(entry)


def validate(root: Path) -> list[Problem]:
    """Everything wrong with the catalog under ``root``, in file order."""
    catalog = load(root)
    problems = list(catalog.problems)
    seen: dict[str, Path] = {}
    for path, contents in catalog.vocabularies.items():
        problems += [Problem(path, message) for message in _schema_problems("vocabulary", contents)]
        name = str(contents.get("vocabulary"))
        if name != path.stem:
            problems.append(Problem(path, f"vocabulary {name!r} is not the file's name"))
        if name in seen:
            problems.append(Problem(path, f"{seen[name]} already holds this vocabulary"))
        seen.setdefault(name, path)
    for kind, entries in catalog.entries.items():
        first: dict[str, Path] = {}
        for path, entry in entries.items():
            problems += [Problem(path, message) for message in _entry_problems(kind, path, entry, catalog)]
            identity = str(entry.get("id"))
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
