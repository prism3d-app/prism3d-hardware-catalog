"""The specification rows of a maker's PDF manual.

A manual is mostly instructions, so only the pages that name the machine in a table of parameters are
read, and only the lines that begin with a label known here.
"""

from __future__ import annotations

import io
import re

import pdfplumber

_TABLE = "Machine Name"
_LABELS = re.compile(
    r"(Build Volume|Nozzle Diameter|Max\.? Acceleration|Max\.? Travel Speed|Max\.? Extruder Temperature"
    r"|Max\.? Platform Temperature|Net Weight)\s+(\S.*)"
)


def lines(pages: list[str]) -> list[tuple[str, str]]:
    """Each row of the pages that hold the parameter table."""
    found = (_LABELS.fullmatch(line.strip()) for page in pages if _TABLE in page for line in page.splitlines())
    return list(dict.fromkeys((row[1], row[2]) for row in found if row))


def rows(pdf: bytes) -> list[tuple[str, str]]:
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        return lines([page.extract_text() or "" for page in document.pages])
