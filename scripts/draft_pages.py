"""Writes an entry for a printer or part whose maker states its specifications on a web page.

``python -m scripts.draft_pages [catalog root]`` reads the pages ``targets/pages/*.toml`` lists that
have no entry yet, and writes ``data/<kind>/<brand>/<id>.toml`` for each, holding only what was read,
each value quoted.
"""

from __future__ import annotations

import datetime
import hashlib
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from hardware_catalog import manual_rows, page_rows, page_specs, site_terms
from hardware_catalog.bambu_sheet import Read
from hardware_catalog.load import Catalog, load
from scripts.check_access import NotAsked, Reader
from scripts.discover import body
from scripts.draft import tables, toml_value

#: A page that states fewer values than this is not worth an entry.
FEWEST = 2


@dataclass(frozen=True)
class Page:
    """A page a target lists, and the entry it would make."""

    kind: str
    url: str
    identity: str
    name: str
    brand: str
    publisher: str
    #: A wiki's page, not a shop's.
    wiki: bool = False


def pages(root: Path) -> list[Page]:
    found: list[Page] = []
    for path in sorted((root / "targets" / "pages").glob("*.toml")):
        with path.open("rb") as file:
            target = tomllib.load(file)
        found += [
            Page(
                kind,
                one["url"],
                identity,
                one["name"],
                one.get("brand", target["publisher"]),
                target["publisher"],
                target.get("source") == "wiki",
            )
            for kind in page_specs.KNOWN
            for identity, one in target.get(kind, {}).items()
        ]
    return found


def _manual(url: str) -> bool:
    return url.endswith(".pdf")


def entry(
    page: Page, read: dict[str, Read], *, units: dict[str, str], day: datetime.date, document: bytes = b""
) -> str:
    """The entry's file, from a page's or a manual's values."""
    head = f'id = "{page.identity}"\nbrand = "{page.brand}"\nname = {toml_value(page.name)}\n'
    product = page.kind == "printers"
    head += 'form = "product"\n' if product else ""
    top = {path: found for path, found in read.items() if path == "filament_diameters_um"}
    head += "".join(f"{path} = {toml_value(found.value)}\n" for path, found in top.items())
    kind = "manual" if _manual(page.url) else "wiki" if page.wiki else "store"
    digest = f'sha256 = "{hashlib.sha256(document).hexdigest()}"\n' if _manual(page.url) else ""
    source = f'kind = "{kind}"\npublisher = "{page.publisher}"\nurl = {toml_value(page.url)}\n'
    source += f'{digest}read = "{day.isoformat()}"\n'
    quoted = f'\n[[sources]]\ngrade = "quoted"\n{source}\n[sources.quotes]\n'
    quoted += "".join(f"{toml_value(path)} = {toml_value(found.quote)}\n" for path, found in read.items())
    # That it is a product its maker sells is what the page shows.
    linked = f'\n[[sources]]\ngrade = "linked"\n{source}fields = ["form"]\n' if product else ""
    rest = {path: found for path, found in read.items() if path not in top}
    return head + "".join(tables(rest, units)) + quoted + linked


def drafts(reader: Reader, catalog: Catalog, day: datetime.date) -> tuple[dict[Path, str], list[str]]:
    """Each entry to add, by its path under the catalog, and what could not be read."""
    units = {name: str(term.get("unit", "")) for name, term in catalog.terms("properties").items()}
    written: dict[Path, str] = {}
    failed: list[str] = []
    for page in pages(catalog.root):
        if catalog.entry(page.kind, page.identity) is not None:
            continue
        try:
            document = body(reader, page.url)
            rows = manual_rows.rows if _manual(page.url) else page_rows.rows
            read = page_specs.read(page.kind, rows(document), wiki=page.wiki)
        except (NotAsked, OSError) as error:
            failed.append(f"{page.url}: {error}")
            continue
        if len(read) >= FEWEST:
            path = Path("data") / page.kind / page.brand / f"{page.identity}.toml"
            written[path] = entry(page, read, units=units, day=day, document=document)
    return written, failed


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    day = datetime.datetime.now(datetime.UTC).date()
    written, failed = drafts(Reader(site_terms.load()), load(root), day)
    for path, text in written.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
        print(f"drafted {path}")
    for line in failed:
        print(f"not read: {line}")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
