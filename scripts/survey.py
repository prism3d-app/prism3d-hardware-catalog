"""Prints the specification rows some pages state, and keeps nothing.

``python -m scripts.survey <url>...`` reads each page as the collector does, so a reader for a maker
can be written from what its pages state. The exit status is 1 when any page could not be read.
"""

from __future__ import annotations

import sys

from hardware_catalog import page_rows, site_terms
from scripts.check_access import NotAsked, Reader
from scripts.discover import body


def survey(reader: Reader, urls: list[str]) -> bool:
    every = True
    for url in urls:
        print(f"\n### {url}\n")
        try:
            found = page_rows.rows(body(reader, url))
        except (NotAsked, OSError) as error:
            print(f"Not read: {error}")
            every = False
            continue
        print("\n".join(f"- {label}: {value}" for label, value in found) or "- no rows", flush=True)
    return every


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit("usage: python -m scripts.survey <url>...")
    return 0 if survey(Reader(site_terms.load()), sys.argv[1:]) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
