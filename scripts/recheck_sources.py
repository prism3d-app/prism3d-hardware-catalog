"""Fetches every document the catalog's entries cite, and says whether each is still what was read.

``python -m scripts.recheck_sources [catalog root]`` prints a Markdown table with a row for each
address: unchanged or changed where a source records a digest, read where none does, or why it could
not be read. It writes nothing. The exit status is 1 when a document changed or could not be read.
The words a source quotes are not looked for.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from hardware_catalog import site_terms
from hardware_catalog.load import Catalog, load
from scripts.check_access import NotAsked, Reader

_WELL = ("unchanged", "read, no digest")


def cited(catalog: Catalog) -> dict[str, tuple[set[str], set[str]]]:
    """Each cited address, with the digests recorded for it and the entries that cite it."""
    stated = [
        (str(entry.get("id")), source)
        for entries in catalog.entries.values()
        for entry in entries.values()
        for source in entry.get("sources", [])
        if "url" in source
    ]
    found: dict[str, tuple[set[str], set[str]]] = {}
    for identity, source in stated:
        digests, ids = found.setdefault(str(source["url"]), (set(), set()))
        ids.add(identity)
        digests.update([str(source["sha256"])] if "sha256" in source else [])
    return found


def state(reader: Reader, url: str, digests: set[str]) -> str:
    try:
        got = reader.fetch(url)
    except NotAsked as reason:
        return f"not asked: {reason}"
    except OSError as error:
        return f"not read: {error}"
    if not got.read:
        return f"not read: answered {got.status}" + (", challenged" if got.challenged else "")
    if not digests:
        return "read, no digest"
    return "unchanged" if digests == {hashlib.sha256(got.body).hexdigest()} else "changed"


def recheck(reader: Reader, catalog: Catalog) -> bool:
    """Prints the table, and says whether every document is still as it was read."""
    print("| State | Entries | Address |\n| --- | --- | --- |")
    well = True
    for url, (digests, ids) in sorted(cited(catalog).items()):
        said = state(reader, url, digests)
        print(f"| {said} | {', '.join(sorted(ids))} | {url} |", flush=True)
        well = well and said in _WELL
    return well


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    return 0 if recheck(Reader(site_terms.load()), load(root)) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
