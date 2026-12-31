"""Writes a release of the catalog, in the shape the Filament catalog's releases have.

``hardware-publish <directory> <version> <revision>`` checks the catalog and writes

- ``catalog.sqlite.gz``: a plain SQLite file with exactly the schema in ``catalog.sqlite.sql``; and
- ``manifest.json``: the version, the revision it was built from, the license, each maker's credit
  and each file's sha256.

The same catalog at the same version and revision writes the same bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import zlib
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

from hardware_catalog.load import KINDS, Catalog, Entry, load
from hardware_catalog.validate import grades, validate

CATALOG = "catalog.sqlite.gz"

#: The published schema, ``sqlite3 catalog.sqlite .schema``: every statement in it.
SCHEMA: list[str] = [
    statement.strip().rstrip(";") + ";"
    for statement in "\n".join(
        line
        for line in Path(__file__).with_name("catalog.sqlite.sql").read_text("utf-8").splitlines()
        if not line.startswith("--")
    ).split(";\n")
    if statement.strip()
]

_VERSION = re.compile(r"[0-9]+(\.[0-9]+)*")
_REVISION = re.compile(r"[0-9a-f]{40}")

type Row = tuple[object, ...]


def _text(value: object) -> str:
    # TOML reads a bare date as a date; a release states it as text.
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _table(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _entries(catalog: Catalog) -> Iterator[tuple[str, Entry]]:
    """Every entry with the schema it follows, in id order."""
    found = [(schema, entry) for kind, schema in KINDS.items() for entry in catalog.entries.get(kind, {}).values()]
    return iter(sorted(found, key=lambda pair: str(pair[1]["id"])))


def _fits(entry: Entry) -> Iterator[Row]:
    """The printers an entry's maker says it fits: the entry's own, then each of its sizes'."""
    stated = [
        ("", entry.get("fit")),
        *((name, _table(size).get("fit")) for name, size in _table(entry.get("variants")).items()),
    ]
    for variant, fit in stated:
        for printer, how in _table(fit).items():
            yield (entry["id"], variant, printer, how["level"], how.get("condition"))


def _guidance(entry: Entry) -> Iterator[Row]:
    """Its maker's advice per Filament catalog type: an entry's own, then each of its sides'."""
    stated = [
        ("", entry.get("guidance")),
        *((name, _table(side).get("guidance")) for name, side in _table(entry.get("sides")).items()),
    ]
    for side, guidance in stated:
        for type_id, advice in _table(guidance).items():
            yield (
                entry["id"],
                side,
                type_id,
                advice.get("suitability"),
                advice.get("adhesive"),
                advice.get("bed_min_c"),
                advice.get("bed_max_c"),
            )


def tables(catalog: Catalog) -> dict[str, list[Row]]:
    """The rows of each published table."""
    entries = list(_entries(catalog))
    return {
        "hardware": [
            (
                entry["id"],
                schema,
                entry["brand"],
                entry["name"],
                int(bool(entry.get("discontinued"))),
                _text(entry),
                _text(grades(entry)),
            )
            for schema, entry in entries
        ],
        "hardware_aliases": sorted((old, entry["id"]) for _, entry in entries for old in entry.get("moved_from", [])),
        "hardware_fit": [row for _, entry in entries for row in _fits(entry)],
        "hardware_guidance": [row for _, entry in entries for row in _guidance(entry)],
        "hardware_terms": sorted(
            (str(contents["vocabulary"]), term, described.get("name"), _text(described))
            for contents in catalog.vocabularies.values()
            for term, described in contents["terms"].items()
        ),
    }


def sqlite(catalog: Catalog) -> bytes:
    """catalog.sqlite: exactly the published schema, holding the catalog's rows."""
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        db.execute("begin")
        for statement in SCHEMA:
            db.execute(statement)
        for name, found in tables(catalog).items():
            if found:
                db.executemany(f"insert into {name} values ({', '.join('?' * len(found[0]))})", found)
        db.execute("commit")
        db.execute("vacuum")
        return db.serialize()


def _gzip(data: bytes) -> bytes:
    """Gzip at its best compression with no time in its header, as the Filament catalog writes it."""
    compressor = zlib.compressobj(9, zlib.DEFLATED, 31)
    return compressor.compress(data) + compressor.flush()


def _sources(catalog: Catalog) -> list[dict[str, str]]:
    """Each maker whose document a value rests on, with its credit."""
    brands = catalog.terms("brands")
    publishers = {
        str(source["publisher"])
        for _, entry in _entries(catalog)
        for source in entry.get("sources", [])
        if "publisher" in source
    }
    named = {publisher: str(brands.get(publisher, {}).get("name", publisher)) for publisher in publishers}
    return [
        {"id": publisher, "name": name, "credit": f"Specifications as {name} publishes them."}
        for publisher, name in sorted(named.items())
    ]


def manifest(catalog: Catalog, written: dict[str, bytes], version: str, revision: str) -> dict[str, Any]:
    return {
        "catalog": "hardware",
        "version": version,
        "revision": revision,
        "license": "MIT",
        "attribution": "Hardware facts from what their makers publish. Each value names the document it came from.",
        "sources": _sources(catalog),
        "kinds": {kind: len(catalog.entries.get(kind, {})) for kind in KINDS},
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in sorted(written.items())},
    }


def publish(root: Path, directory: Path, version: str, revision: str) -> dict[str, Any]:
    """Write a release of the catalog under ``root`` into ``directory``, and return its manifest.

    Refuses a catalog with anything wrong in it, and a directory that already holds something."""
    if not _VERSION.fullmatch(version):
        raise ValueError(f"expected a version as 2026.12.1, not {version!r}")
    if not _REVISION.fullmatch(revision):
        raise ValueError(f"expected a revision as a full commit id, not {revision!r}")
    problems = validate(root)
    if problems:
        raise ValueError(f"the catalog has {len(problems)} problems; hardware-validate names them")
    if directory.exists() and any(directory.iterdir()):
        raise ValueError(f"{directory} is not empty")
    catalog = load(root)
    written = {CATALOG: _gzip(sqlite(catalog))}
    described = manifest(catalog, written, version, revision)
    written["manifest.json"] = (json.dumps(described, ensure_ascii=False, indent=2) + "\n").encode()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in written.items():
            (directory / name).write_bytes(content)
    except OSError:
        # Half a release is worse than none.
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return described


def main() -> None:
    if len(sys.argv) not in (4, 5):
        sys.exit("usage: hardware-publish <directory> <version> <revision> [catalog root]")
    root = Path(sys.argv[4]) if len(sys.argv) == 5 else Path.cwd()
    try:
        described = publish(root, Path(sys.argv[1]), sys.argv[2], sys.argv[3])
    except ValueError as error:
        sys.exit(str(error))
    print(f"{described['version']}: {sum(described['kinds'].values())} entries in {CATALOG}")
