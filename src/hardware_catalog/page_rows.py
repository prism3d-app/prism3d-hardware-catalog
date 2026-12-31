"""The specification rows a web page states: a label and what it says of it.

Makers write these as a table of two cells, as a line "Label: value", or as a table row whose every
cell holds a label and its value in elements of their own. A line is kept only when its label names
something a specification would, so that a page's prose is not taken for one.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

#: Words that mark a label as a specification's.
_SPEC = re.compile(
    r"volume|size|dimension|weight|temp|speed|velocity|acceleration|flow|diameter|nozzle|hot ?end|extruder"
    r"|gear|e-?steps|drive|surface|material|force|bed|plate|chamber|filament|material|power|voltage|motion|kinematic|leveling|camera|filter|enclosure",
    re.IGNORECASE,
)
# "math" is the markup form of a formula a page also writes out.
_HIDDEN = {"script", "style", "svg", "nav", "header", "footer", "noscript", "template", "math"}
_BREAKS = {"br", "p", "li", "div", "tr", "table", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}
#: The longest label, and the longest value, a row may have.
LABEL, VALUE = 60, 160
#: Stands between the text of one element and the next.
_EDGE = "\x1f"


class _Text(HTMLParser):
    """A page's visible text as lines, with a tab between a table row's cells."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.hidden += tag in _HIDDEN
        self.parts.append(_EDGE)
        if tag in _BREAKS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("\t")

    def handle_endtag(self, tag: str) -> None:
        self.hidden -= tag in _HIDDEN and self.hidden > 0
        self.parts.append(_EDGE)
        if tag in _BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def _plain(text: str) -> str:
    return " ".join(text.replace(_EDGE, "").split())


def _paired(cells: list[str]) -> list[list[str]]:
    """The label and value each cell holds, when every cell of a row holds one of each. Two labels
    at least must name a specification, or a label and a value each set in two elements would pass."""
    pairs = [[part.strip() for part in cell.split(_EDGE) if part.strip()] for cell in cells]
    labelled = len(cells) > 1 and all(len(pair) == 2 and not pair[0][0].isdigit() for pair in pairs)
    return pairs if labelled and sum(bool(_SPEC.search(pair[0])) for pair in pairs) > 1 else []


def _stated(line: str) -> list[list[str]]:
    """What a line offers as labels and values."""
    cells = [cell for cell in line.split("\t") if _plain(cell)]
    if paired := _paired(cells):
        return paired
    cells = [_plain(cell) for cell in cells]
    if len(cells) == 1:
        label, colon, value = cells[0].replace("\uff1a", ":").partition(":")
        cells = [label.strip(), value.strip()] if colon else []
    return [cells] if len(cells) == 2 else []


def _row(cells: list[str]) -> tuple[str, str] | None:
    label, value = cells[0].rstrip(":\uff1a "), cells[1]
    said = 0 < len(label) <= LABEL and 0 < len(value) <= VALUE and _SPEC.search(label)
    return (label, value) if said else None


def lines(page: bytes) -> list[str]:
    """The page's visible text, a line each, a table row's cells on one."""
    text = _Text()
    text.feed(page.decode("utf-8", "replace"))
    return "".join(text.parts).split("\n")


def every(page: bytes) -> list[tuple[str, str]]:
    """Each label and value the page sets out, whatever it names, and then each short line as both."""
    found = [(line, cells) for line in lines(page) for cells in _stated(line)]
    pairs = [(cells[0], cells[1]) for _, cells in found]
    plain = (_plain(line.replace("\t", " ")) for line in lines(page))
    return list(dict.fromkeys(pairs + [(line, line) for line in plain if 0 < len(line) <= VALUE]))


def rows(page: bytes) -> list[tuple[str, str]]:
    """Each row once, in the page's order."""
    found = (_row(cells) for line in lines(page) for cells in _stated(line))
    return list(dict.fromkeys(row for row in found if row))
