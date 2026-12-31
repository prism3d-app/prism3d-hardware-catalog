"""Whether a quoted source's words are in its document.

Only a site whose terms have been read and do not refuse it is fetched, and robots.txt decides too
(``scripts.check_access.Reader``). An image, or a document with no text, cannot be checked. Words are
compared with every space removed, since a page's markup and a sheet's layout break them apart.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser

import pdfplumber

from hardware_catalog import site_terms
from scripts.check_access import NotAsked, Reader

#: The most documents one review asks for.
MOST_DOCUMENTS = 60

#: The dashes and quotation marks a text may have, and the plain one each is compared as.
_MARKS = str.maketrans(
    dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-")
    | dict.fromkeys("\u2018\u2019\u2032", "'")
    | dict.fromkeys("\u201c\u201d\u2033", '"')
)


def _folded(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_MARKS).casefold()


def plain(text: str) -> str:
    """``text`` as it is compared: compatible characters as one, no case and no space."""
    return re.sub(r"\s+", "", _folded(text))


def tokens(text: str) -> list[str]:
    """The words and numbers of ``text``."""
    return re.findall(r"[^\W\d_]+|\d+(?:\.\d+)?", _folded(text))


def together(quote: list[str], document: list[str]) -> bool:
    """Whether every word of the quote is in one stretch of the document, in any order, as a table's
    label and value are, or a label beside the group of rows it heads. The stretch is twice the quote's length
    and some lines more."""
    wanted = set(quote)
    if not wanted:
        return False
    width = 2 * len(quote) + 60
    held: dict[str, int] = {}
    for at, word in enumerate(document):
        if word in wanted:
            held[word] = at
            if len(held) == len(wanted) and at - min(held.values()) < width:
                return True
    return False


class _Text(HTMLParser):
    """A page's words, a script's and a style's among them last: a shop may keep its facts in one."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[str] = []
        self.hidden: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.depth += tag in ("script", "style")

    def handle_endtag(self, tag: str) -> None:
        self.depth -= tag in ("script", "style") and self.depth > 0

    def handle_data(self, data: str) -> None:
        (self.hidden if self.depth else self.shown).append(data)


def pdf_text(body: bytes) -> str:
    with pdfplumber.open(io.BytesIO(body)) as document:
        return "\n".join(page.extract_text() or "" for page in document.pages)


def text_of(body: bytes, content_type: str, pdf: Callable[[bytes], str] = pdf_text) -> str | None:
    """The words of a document, or ``None`` when it is not one whose words can be read."""
    if body.startswith(b"%PDF"):
        return pdf(body) or None
    if not content_type.startswith(("text/", "application/json", "application/xhtml")):
        return None
    decoded = body.decode("utf-8", "replace")
    if "html" not in content_type:
        return decoded
    parser = _Text()
    parser.feed(decoded)
    parser.close()
    return " ".join(parser.shown) + "\n" + " ".join(parser.hidden)


@dataclass(frozen=True)
class Document:
    """What came of asking for one: its words, or why there are none to search."""

    words: str | None
    why: str = ""
    digest: str = ""
    tokens: tuple[str, ...] = ()

    def holds(self, quote: str) -> str:
        """How the document holds ``quote``: ``whole``, ``apart`` or ``not`` at all."""
        if plain(quote) in (self.words or ""):
            return "whole"
        return "apart" if together(tokens(quote), list(self.tokens)) else "not"


class Library:
    """The documents a review has asked for, each once."""

    def __init__(self, reader: Reader, pdf: Callable[[bytes], str] = pdf_text, most: int = MOST_DOCUMENTS) -> None:
        self.reader = reader
        self.pdf = pdf
        self.most = most
        self.read: dict[str, Document] = {}

    def get(self, url: str) -> Document:
        if url not in self.read:
            self.read[url] = self._ask(url)
        return self.read[url]

    def _ask(self, url: str) -> Document:
        entry = site_terms.covering(url, self.reader.entries)
        if entry is None:
            return Document(None, "its site's terms have not been read")
        if len(self.read) >= self.most:
            return Document(None, f"more than {self.most} documents in one review")
        try:
            got = self.reader.fetch(url)
        except (NotAsked, OSError, ValueError, http.client.HTTPException) as reason:
            return Document(None, f"not read: {reason}")
        if not got.read:
            return Document(None, f"not read: the site answered {got.status}")
        try:
            words = text_of(got.body, got.headers.get("content-type", ""), self.pdf)
        except Exception as error:
            return Document(None, f"not readable: {type(error).__name__}")
        why = "" if words else "an image, or a document with no text"
        digest = hashlib.sha256(got.body).hexdigest()
        return Document(plain(words) if words else None, why, digest, tuple(tokens(words or "")))
