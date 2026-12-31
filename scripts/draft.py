"""Writes an entry for a printer or material system whose sheet a product page links and no entry cites.

``python -m scripts.draft [catalog root]`` writes ``data/<kind>/<brand>/<id>.toml`` for each, holding
only what the sheet's reader read, each value quoted. A person checks a draft against its sheet before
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

from hardware_catalog import bambu_sheet, site_terms
from hardware_catalog.bambu_sheet import Read
from hardware_catalog.load import Catalog, load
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


def toml_value(value: object) -> str:
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    return json.dumps(value, ensure_ascii=False)


def _volume(volume: tuple[float, ...]) -> list[str]:
    across, deep, high = (toml_value(side) for side in volume)
    outline = f"[[0, 0], [{across}, 0], [{across}, {deep}], [0, {deep}]]"
    return [f"\n[volume]\nheight_mm = {high}\n", f"\n[volume.outline]\npolygon_mm = {outline}\n"]


def _capability(name: str, found: Read, units: dict[str, str]) -> str:
    return f"\n[capabilities.{name}]\navailability = {toml_value(found.value)}\n"


def _spec(name: str, found: Read, units: dict[str, str]) -> str:
    unit = f"unit = {toml_value(units[name])}\n" if units.get(name) else ""
    under = f"conditions = {toml_value(found.conditions)}\n" if found.conditions else ""
    return f"\n[specs.{name}]\nvalue = {toml_value(found.value)}\n{unit}{under}"


_ONE_EACH = {"capabilities": _capability, "specs": _spec}


def tables(read: dict[str, Read], units: dict[str, str]) -> list[str]:
    """The entry's tables, from the values read, by their paths."""
    each = {path.partition(".")[::2]: found for path, found in read.items()}
    values = {key: found.value for key, found in each.items()}
    volume = values.pop(("volume", ""), None)
    said = _volume(volume) if isinstance(volume, tuple) else []
    for table in ("tools", "limits", "drying", "heater", "steps_per_mm"):
        rows = [f"{name} = {toml_value(value)}" for (group, name), value in values.items() if group == table]
        said += [f"\n[{table}]\n" + "\n".join(rows) + "\n"] if rows else []
    return said + [_ONE_EACH[group](name, found, units) for (group, name), found in each.items() if group in _ONE_EACH]


def entry(page: Page, found: tuple[str, bytes, dict[str, Read]], *, units: dict[str, str], day: datetime.date) -> str:
    """The entry's file, from a sheet's address, bytes and values."""
    url, sheet, read = found
    head = f'id = "{page.identity}"\nbrand = "{page.brand}"\nname = {toml_value(page.name)}\nform = "product"\n'
    quoted = (
        f'\n[[sources]]\ngrade = "quoted"\nkind = "sheet"\npublisher = "{page.brand}"\nurl = {toml_value(url)}\n'
        f'sha256 = "{hashlib.sha256(sheet).hexdigest()}"\nread = "{day.isoformat()}"\n\n[sources.quotes]\n'
        + "".join(f"{toml_value(path)} = {toml_value(found.quote)}\n" for path, found in read.items())
    )
    # That it is a product its maker sells is what the store page shows.
    linked = (
        f'\n[[sources]]\ngrade = "linked"\nkind = "store"\npublisher = "{page.brand}"\nurl = {toml_value(page.url)}\n'
        f'read = "{day.isoformat()}"\nfields = ["form"]\n'
    )
    return head + "".join(tables(read, units)) + quoted + linked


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
    units = {name: str(term.get("unit", "")) for name, term in catalog.terms("properties").items()}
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
            written[path] = entry(page, best, units=units, day=day)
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
