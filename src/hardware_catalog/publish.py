"""Writes a release of the catalog: what a reader bundles, and nothing it must work out.

``hardware-publish <directory> <version> <revision>`` checks the catalog and writes

- ``<kind>.json`` for each kind of entry: its entries by id, each with the grade of every value;
- ``vocabularies.json``: the terms the entries use;
- ``schema/``: the schema each file's entries follow;
- ``credits.json``: every source a value rests on;
- ``LICENSE``; and
- ``manifest.json``: the version, the revision it was built from, and each file's size and digest.

The same catalog at the same version and revision writes the same bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from hardware_catalog.load import KINDS, Catalog, Entry, load
from hardware_catalog.validate import SCHEMAS, grades, validate

#: The layout of a release. A reader takes exactly one: changing what is written changes this, and
#: the artifact type publish.yml pushes it under.
FORMAT = 1

_VERSION = re.compile(r"[0-9]+(\.[0-9]+)*")
_REVISION = re.compile(r"[0-9a-f]{40}")


def _json(value: object) -> bytes:
    # TOML reads a bare date as a date; a release states it as text.
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str) + "\n").encode()


def _schema_version(name: str) -> int:
    return int(json.loads((SCHEMAS / f"{name}.schema.json").read_text())["x-version"])


def _index(schema: str, entries: list[Entry]) -> dict[str, Any]:
    """One kind's entries, in id order, each with the grade its sources give every value."""
    ordered = sorted(entries, key=lambda entry: str(entry["id"]))
    return {
        "kind": schema,
        "schema_version": _schema_version(schema),
        "entries": [{**entry, "grades": grades(entry)} for entry in ordered],
    }


def _credits(catalog: Catalog) -> list[dict[str, str]]:
    """Each address a value rests on, once, with who published it."""
    found = {
        (str(source.get("publisher", "")), str(source["url"]))
        for entries in catalog.entries.values()
        for entry in entries.values()
        for source in entry.get("sources", [])
        if "url" in source
    }
    return [{"publisher": publisher, "url": url} for publisher, url in sorted(found)]


def files(catalog: Catalog) -> dict[str, bytes]:
    """Every file of a release but its manifest, by its path in the release."""
    written = {
        f"{kind}.json": _json(_index(schema, list(catalog.entries.get(kind, {}).values())))
        for kind, schema in KINDS.items()
    }
    written["vocabularies.json"] = _json(
        {str(contents["vocabulary"]): contents["terms"] for contents in catalog.vocabularies.values()}
    )
    written["credits.json"] = _json(_credits(catalog))
    written["LICENSE"] = (catalog.root / "LICENSE").read_bytes()
    for path in sorted(SCHEMAS.glob("*.schema.json")):
        written[f"schema/{path.name}"] = path.read_bytes()
    return written


def manifest(catalog: Catalog, written: dict[str, bytes], version: str, revision: str) -> dict[str, Any]:
    return {
        "catalog": "hardware",
        "format": FORMAT,
        "version": version,
        "revision": revision,
        "kinds": {
            kind: {
                "file": f"{kind}.json",
                "schema": f"schema/{schema}.schema.json",
                "schema_version": _schema_version(schema),
                "entries": len(catalog.entries.get(kind, {})),
            }
            for kind, schema in KINDS.items()
        },
        "files": {
            name: {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
            for name, content in sorted(written.items())
        },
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
    written = files(catalog)
    described = manifest(catalog, written, version, revision)
    written["manifest.json"] = _json(described)
    try:
        for name, content in written.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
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
    count = sum(kind["entries"] for kind in described["kinds"].values())
    print(f"{described['version']}: {count} entries in {len(described['files']) + 1} files")
