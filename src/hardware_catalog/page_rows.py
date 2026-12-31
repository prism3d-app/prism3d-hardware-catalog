"""The specification rows a web page states: a label and what it says of it.

Makers write these as a table of two cells, or as a line "Label: value". A line is kept only when its
label names something a specification would, so that a page's prose is not taken for one.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

#: Words that mark a label as a specification's.
_SPEC = re.compile(
    r"volume|size|dimension|weight|temp|speed|velocity|acceleration|flow|diameter|nozzle|hot ?end|extruder"
    r"|gear|e-?steps|drive|bed|plate|chamber|filament|material|power|voltage|motion|kinematic|leveling|camera|filter|enclosure",
    re.IGNORECASE,
)
_HIDDEN = {"script", "style", "svg", "nav", "header", "footer", "noscript", "template"}
_BREAKS = {"br", "p", "li", "div", "tr", "table", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}
#: The longest label, and the longest value, a row may have.
LABEL, VALUE = 60, 160


class _Text(HTMLParser):
    """A page's visible text as lines, with a tab between a table row's cells."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.hidden += tag in _HIDDEN
        if tag in _BREAKS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("\t")

    def handle_endtag(self, tag: str) -> None:
        self.hidden -= tag in _HIDDEN and self.hidden > 0
        if tag in _BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def _row(line: str) -> tuple[str, str] | None:
    """The label and value a line states, if it states one."""
    cells = [cell.strip() for cell in line.split("\t") if cell.strip()]
    if len(cells) == 1:
        label, colon, value = cells[0].replace("\uff1a", ":").partition(":")
        cells = [label.strip(), value.strip()] if colon else []
    if len(cells) != 2:
        return None
    label, value = cells[0].rstrip(":\uff1a "), cells[1]
    said = 0 < len(label) <= LABEL and 0 < len(value) <= VALUE and _SPEC.search(label)
    return (label, value) if said else None


def rows(page: bytes) -> list[tuple[str, str]]:
    """Each row once, in the page's order."""
    text = _Text()
    text.feed(page.decode("utf-8", "replace"))
    found = (_row(line) for line in "".join(text.parts).split("\n"))
    return list(dict.fromkeys(row for row in found if row))
