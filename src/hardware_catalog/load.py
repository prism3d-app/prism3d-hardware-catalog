"""Reads the catalog's files: one TOML file an entry, one a vocabulary.

``data/<kind>/<brand>/<id>.toml`` is an entry; ``data/vocabulary/<vocabulary>.toml`` the terms a field may use.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# The directory each kind of entry is kept in, and the schema it follows.
KINDS = {
    "printers": "printer",
    "toolheads": "toolhead",
    "extruders": "extruder",
    "hotends": "hotend",
    "nozzles": "nozzle",
    "plates": "plate",
    "material-systems": "material-system",
    "add-ons": "add-on",
}

type Entry = dict[str, Any]


@dataclass(frozen=True)
class Problem:
    """What is wrong, and in which file."""

    path: Path
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


@dataclass
class Catalog:
    """Every file read, the ones that would not parse left out and named in ``problems``."""

    root: Path
    # kind directory -> the entries in it, by file
    entries: dict[str, dict[Path, Entry]] = field(default_factory=dict)
    # vocabulary file -> its contents
    vocabularies: dict[Path, Entry] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)

    def ids(self, kind: str) -> set[str]:
        return {str(entry.get("id")) for entry in self.entries.get(kind, {}).values()}

    def entry(self, kind: str, identity: object) -> Entry | None:
        """The entry of that kind and id, or ``None`` when the catalog has none."""
        return next((entry for entry in self.entries.get(kind, {}).values() if entry.get("id") == identity), None)

    def terms(self, vocabulary: str) -> dict[str, Entry]:
        for contents in self.vocabularies.values():
            if contents.get("vocabulary") == vocabulary and isinstance(contents.get("terms"), dict):
                return dict(contents["terms"])
        return {}


def _read(path: Path, catalog: Catalog) -> Entry | None:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except tomllib.TOMLDecodeError as error:
        catalog.problems.append(Problem(path.relative_to(catalog.root), f"not TOML: {error}"))
        return None


def load(root: Path) -> Catalog:
    """Read every entry and vocabulary under ``root``/data. A catalog with no data is empty, not wrong."""
    catalog = Catalog(root)
    data = root / "data"
    for path in sorted((data / "vocabulary").glob("*.toml")):
        if (contents := _read(path, catalog)) is not None:
            catalog.vocabularies[path.relative_to(root)] = contents
    for kind in KINDS:
        found = catalog.entries.setdefault(kind, {})
        for path in sorted((data / kind).rglob("*.toml")):
            if (contents := _read(path, catalog)) is not None:
                found[path.relative_to(root)] = contents
    return catalog
