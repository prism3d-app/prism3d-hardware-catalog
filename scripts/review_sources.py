"""The rows of the documents a review reads.

Only a site whose terms have been read and do not refuse it is fetched, and robots.txt decides too
(``scripts.check_access.Reader``). An image, or a document with no text, cannot be read.
"""

from __future__ import annotations

import hashlib
import http.client
import io
from collections.abc import Callable
from dataclasses import dataclass

import pdfplumber

from hardware_catalog import bambu_sheet, page_rows, site_terms
from hardware_catalog.find import Row
from scripts.check_access import NotAsked, Reader

#: The most documents one review asks for.
MOST_DOCUMENTS = 60


def pdf_rows(body: bytes) -> list[Row]:
    """A PDF's table rows, and then each of its lines as both label and value."""
    with pdfplumber.open(io.BytesIO(body)) as document:
        text = "\n".join(page.extract_text() or "" for page in document.pages)
    lines = [(line, line) for line in (" ".join(each.split()) for each in text.splitlines()) if line]
    return bambu_sheet.rows(body) + lines


def rows_of(body: bytes, content_type: str, pdf: Callable[[bytes], list[Row]] = pdf_rows) -> list[Row]:
    """A document's rows, none where it is not one whose words can be read."""
    if body.startswith(b"%PDF"):
        return pdf(body)
    return page_rows.every(body) if content_type.startswith(("text/", "application/xhtml")) else []


@dataclass(frozen=True)
class Document:
    """What came of asking for one: its rows, or why there are none to search."""

    rows: list[Row]
    why: str = ""
    digest: str = ""


class Library:
    """The documents a review has asked for, each once."""

    def __init__(
        self, reader: Reader, pdf: Callable[[bytes], list[Row]] = pdf_rows, most: int = MOST_DOCUMENTS
    ) -> None:
        self.reader = reader
        self.pdf = pdf
        self.most = most
        self.read: dict[str, Document] = {}

    def get(self, url: str) -> Document:
        if url not in self.read:
            self.read[url] = self._ask(url)
        return self.read[url]

    def _ask(self, url: str) -> Document:
        if site_terms.covering(url, self.reader.entries) is None:
            return Document([], "site-terms.toml has no entry for its site: read its terms and add one")
        if len(self.read) >= self.most:
            return Document([], f"more than {self.most} documents in one review")
        try:
            got = self.reader.fetch(url)
        except (NotAsked, OSError, ValueError, http.client.HTTPException) as reason:
            return Document([], f"not read: {reason}")
        if not got.read:
            return Document([], f"not read: the site answered {got.status}")
        try:
            rows = rows_of(got.body, got.headers.get("content-type", ""), self.pdf)
        except Exception as error:  # whatever a broken document raises, it is one that was not read
            return Document([], f"not readable: {type(error).__name__}")
        why = "" if rows else "an image, or a document with no text"
        return Document(rows, why, hashlib.sha256(got.body).hexdigest())
