"""Writes an entry for a printer or material system whose sheet a product page links and no entry cites.

``python -m scripts.draft [catalog root]`` writes ``data/<kind>/<brand>/<id>.toml`` for each, holding
only what the sheet's reader read, each value naming the sheet. A person checks a draft against its sheet before
it is committed: nothing here has seen the sheet's layout before.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hardware_catalog import bambu_sheet, site_terms
from hardware_catalog.bambu_sheet import Read
from hardware_catalog.load import Catalog, load
from hardware_catalog.measure import is_measurement
from scripts.check_access import NotAsked, Reader
from scripts.discover import KINDS, Rows, body, links
from scripts.recheck_sources import cited

#: A sheet the reader gets fewer values from than this is not one it can read.
FEWEST = 5


@dataclass(frozen=True)
class Page:
    """A product page a target lists, and the entry its sheet would make."""

    kind: str
    url: str
    identity: str
    name: str
    brand: str


def pages(root: Path) -> list[Page]:
    found: list[Page] = []
    for path in sorted((root / "targets").glob("*.toml")):
        with path.open("rb") as file:
            target = tomllib.load(file)
        found += [
            Page(kind, f"{target['store']}{page}", f"{target['prefix']}-{page}", name, target["publisher"])
            for kind in KINDS
            for page, name in target.get(kind, {}).items()
        ]
    return found


def _scalar(value: object) -> str:
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_scalar(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{key} = {_scalar(item)}" for key, item in value.items()) + " }"
    return json.dumps(value, ensure_ascii=False)


def _line(key: str, value: object) -> str:
    """One key and its value, a long list of fields an item a line."""
    if key == "fields" and isinstance(value, list) and len(_scalar(value)) > 90:
        return "fields = [\n" + "".join(f"  {_scalar(item)},\n" for item in value) + "]\n"
    return f"{key} = {_scalar(value)}\n"


def toml(table: dict[str, Any], path: str = "") -> str:
    """A table as TOML: its values, a number with its unit on one line, then the tables under it."""
    tables = {key: value for key, value in table.items() if isinstance(value, dict) and not is_measurement(value)}
    values = "".join(_line(key, value) for key, value in table.items() if key not in tables and key != "sources")
    said = f"\n[{path}]\n{values}" if path and values else values
    said += "".join(toml(value, f"{path}.{key}" if path else key) for key, value in tables.items())
    return said + "".join(
        "\n[[sources]]\n" + "".join(_line(key, value) for key, value in source.items())
        for source in table.get("sources", [])
    )


def nested(read: dict[str, Read]) -> dict[str, Any]:
    """The values read, as the entry's tables."""
    entry: dict[str, Any] = {}
    for path, found in read.items():
        *tables, key = path.split(".")
        inner = entry
        for name in tables:
            inner = inner.setdefault(name, {})
        inner[key] = found.value
    return entry


def grade(catalog: Catalog, brand: str, publisher: str) -> str:
    """official when the publisher is the maker, third-party when it is anyone else."""
    own = {brand, *catalog.terms("brands").get(brand, {}).get("published_by", [])}
    return "official" if publisher in own else "third-party"


def entry(page: Page, found: tuple[str, bytes, dict[str, Read]], day: datetime.date) -> str:
    """The entry's file, from a sheet's address, bytes and values."""
    url, sheet, read = found
    by_maker = {"grade": "official"}
    document = {"kind": "sheet", "publisher": page.brand, "url": url, "sha256": hashlib.sha256(sheet).hexdigest()}
    store = {"kind": "store", "publisher": page.brand, "url": page.url}
    return toml(
        {"id": page.identity, "brand": page.brand, "name": page.name, "form": "product"}
        | nested(read)
        | {
            "sources": [
                by_maker | document | {"read": day.isoformat(), "fields": list(read)},
                # That it is a product its maker sells is what the store page shows.
                by_maker | store | {"read": day.isoformat(), "fields": ["form"]},
            ]
        }
    )


def _best(reader: Reader, page: Page, known: set[str], rows: Rows) -> tuple[str, bytes, dict[str, Read]] | None:
    """Of the page's sheets no entry cites, the one most is read from, the first of equals."""
    found = []
    for url in links(body(reader, page.url)):
        if url not in known:
            sheet = body(reader, url)
            found.append((url, sheet, KINDS[page.kind](rows(sheet))))
    best = max(found, key=lambda one: len(one[2]), default=None)
    return best if best and len(best[2]) >= FEWEST else None


def drafts(reader: Reader, catalog: Catalog, rows: Rows, day: datetime.date) -> tuple[dict[Path, str], list[str]]:
    """Each entry to add, by its path under the catalog, and what could not be read."""
    known = set(cited(catalog))
    written: dict[Path, str] = {}
    failed: list[str] = []
    for page in pages(catalog.root):
        if catalog.entry(page.kind, page.identity) is not None:
            continue
        try:
            best = _best(reader, page, known, rows)
        except (NotAsked, OSError) as error:
            failed.append(f"{page.url}: {error}")
            continue
        if best:
            path = Path("data") / page.kind / page.brand / f"{page.identity}.toml"
            written[path] = entry(page, best, day)
    return written, failed


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    day = datetime.datetime.now(datetime.UTC).date()
    written, failed = drafts(Reader(site_terms.load()), load(root), bambu_sheet.rows, day)
    for path, text in written.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
        print(f"drafted {path}")
    for line in failed:
        print(f"not read: {line}")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
