"""Finds the specification sheets that product pages link, and says what is read from the new ones.

The pages are those ``targets/*.toml`` lists. A sheet an entry already cites is only counted. A new
one is read, and its values printed for a person to judge: a page may link a document that is not a
specification sheet, or an entry's sheet at another address.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable
from pathlib import Path

from hardware_catalog import bambu_sheet
from hardware_catalog.load import Catalog
from scripts.check_access import NotAsked, Reader
from scripts.recheck_sources import cited

type Rows = Callable[[bytes], list[bambu_sheet.Row]]

KINDS = {"printers": bambu_sheet.printer, "material-systems": bambu_sheet.material_system}
#: A document on Bambu Lab's own host, as a page links it: in full or without its scheme.
_SHEET = re.compile(r"//(store\.bblcdn\.(?:com|eu)/[A-Za-z0-9._/%-]+\.pdf)")


def links(page: bytes) -> list[str]:
    """The documents a page links, once each, in order of address. Scripts write ``/`` as ``\\/``."""
    found = _SHEET.findall(page.decode("utf-8", "replace").replace("\\/", "/"))
    return sorted({f"https://{address}" for address in found})


def targets(root: Path) -> list[tuple[str, str]]:
    """Each page to look at, with the kind of entry its sheet would make."""
    found: list[tuple[str, str]] = []
    for path in sorted((root / "targets").glob("*.toml")):
        with path.open("rb") as file:
            target = tomllib.load(file)
        found += [(kind, f"{target['store']}{page}") for kind in KINDS for page in target.get(kind, [])]
    return found


def _body(reader: Reader, url: str) -> bytes:
    got = reader.fetch(url)
    if not got.read:
        raise NotAsked(f"answered {got.status}")
    return got.body


def _new_sheet(reader: Reader, url: str, kind: str, rows: Rows) -> str:
    """What is read from a sheet no entry cites."""
    read = KINDS[kind](rows(_body(reader, url)))
    values = "; ".join(f"{path} = {found.value!r}" for path, found in sorted(read.items()))
    return f"- new: {url}: {len(read)} values{': ' if values else ''}{values}"


def _look(reader: Reader, page: str, kind: str, known: set[str], rows: Rows) -> list[str]:
    """What one page links, a line each."""
    found = links(_body(reader, page))
    said = [f"- cited: {url}" for url in found if url in known]
    said += [_new_sheet(reader, url, kind, rows) for url in found if url not in known]
    return said or ["- no sheet linked"]


def discover(reader: Reader, catalog: Catalog, rows: Rows) -> bool:
    """Prints what each page links, and says whether every page and new sheet was read."""
    known = set(cited(catalog))
    well = True
    for kind, page in targets(catalog.root):
        print(f"\n### {page.rsplit('/', 1)[-1]}\n")
        try:
            print("\n".join(_look(reader, page, kind, known, rows)), flush=True)
        except (NotAsked, OSError) as error:
            print(f"Not read: {error}")
            well = False
    return well
