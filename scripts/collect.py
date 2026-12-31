"""Reads the specification sheets the catalog cites and says where its readers and entries differ.

``python -m scripts.collect [catalog root]`` fetches each sheet, reads it, and prints in Markdown,
for each entry, how many values agree, which differ, which only the sheet's reader found and which
only the entry states. Then it looks for new sheets on the product pages the targets list
(scripts.discover). It writes nothing: proposing a change is not built yet. The exit status is 1
when a value differs or a sheet could not be read.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from hardware_catalog import bambu_sheet, site_terms
from hardware_catalog.bambu_sheet import Read, Value
from hardware_catalog.load import Catalog, Entry, load
from scripts.check_access import NotAsked, Reader
from scripts.discover import discover

READERS: dict[str, Callable[[list[bambu_sheet.Row]], dict[str, Read]]] = {
    "printers": bambu_sheet.printer,
    "material-systems": bambu_sheet.material_system,
}


def _volume(volume: dict[str, Any]) -> Value:
    points = volume["outline"]["polygon_mm"]
    across, deep = (max(p[axis] for p in points) - min(p[axis] for p in points) for axis in (0, 1))
    return (float(across), float(deep), float(volume["height_mm"]))


def _plain(value: object) -> Value:
    return float(value) if isinstance(value, int | float) else " ".join(str(value).split())


def stated(entry: Entry) -> dict[str, Value]:
    """The values an entry states, by the same paths a reader gives."""
    found: dict[str, Value] = {}
    if "outline" in entry.get("volume", {}):
        found["volume"] = _volume(entry["volume"])
    if "positions" in entry.get("tools", {}):
        found["tools.positions"] = float(entry["tools"]["positions"])
    for table in ("limits", "drying"):
        found |= {f"{table}.{name}": _plain(value) for name, value in entry.get(table, {}).items()}
    found |= {f"capabilities.{name}": str(it["availability"]) for name, it in entry.get("capabilities", {}).items()}
    found |= {f"specs.{name}": _plain(spec["value"]) for name, spec in entry.get("specs", {}).items()}
    return found


def _addresses(entry: Entry) -> list[str]:
    """The Bambu Lab sheets an entry is quoted from."""
    return [
        str(source["url"])
        for source in entry.get("sources", [])
        if source.get("kind") == "sheet" and source.get("publisher") == "bambu-lab"
    ]


def sheets(catalog: Catalog) -> Iterator[tuple[str, Entry, str]]:
    """Each entry with a Bambu Lab sheet of its own: its kind, the entry and the sheet's address.
    A material system quoted from a printer's sheet has none: the sheet's rows are the printer's."""
    cited = [
        (kind, entry, url)
        for kind in READERS
        for entry in sorted(catalog.entries.get(kind, {}).values(), key=lambda entry: str(entry.get("id")))
        for url in _addresses(entry)
    ]
    of_printers = {url for kind, _, url in cited if kind == "printers"}
    return ((kind, entry, url) for kind, entry, url in cited if kind == "printers" or url not in of_printers)


def compare(entry: Entry, read: dict[str, Read]) -> tuple[int, list[str], list[str], list[str]]:
    """How many values agree, then those that differ, those only read and those only stated."""
    said = stated(entry)
    both = sorted(said.keys() & read.keys())
    differ = [
        f"{path}: entry {said[path]!r}, sheet {read[path].value!r}" for path in both if said[path] != read[path].value
    ]
    new = [f"{path} = {read[path].value!r}" for path in sorted(read.keys() - said.keys())]
    return len(both) - len(differ), differ, new, sorted(said.keys() - read.keys())


def _sheet(reader: Reader, url: str) -> bytes:
    got = reader.fetch(url)
    if not got.read:
        raise NotAsked(f"answered {got.status}")
    return got.body


def collect(reader: Reader, catalog: Catalog, rows: Callable[[bytes], list[bambu_sheet.Row]]) -> bool:
    """Prints the report, and says whether every sheet was read and no value differs."""
    well = True
    for kind, entry, url in sheets(catalog):
        print(f"\n### {entry['id']}\n\n{url}\n")
        try:
            read = READERS[kind](rows(_sheet(reader, url)))
        except (NotAsked, OSError) as error:
            print(f"Not read: {error}")
            well = False
            continue
        agree, differ, new, unread = compare(entry, read)
        print(f"- agree: {agree}")
        for title, lines in (("differ", differ), ("only the reader", new), ("only the entry", unread)):
            print(f"- {title}: {'; '.join(lines) or 'none'}")
        sys.stdout.flush()
        well = well and not differ and bool(read)
    return well


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    reader, catalog = Reader(site_terms.load()), load(root)
    print("## Collection dry run")
    compared = collect(reader, catalog, bambu_sheet.rows)
    print("\n## Sheets on product pages")
    found = discover(reader, catalog, bambu_sheet.rows)
    return 0 if compared and found else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
