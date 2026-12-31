"""Reading a manual's parameter table, without a manual."""

import datetime
import tomllib

import pytest

from hardware_catalog import manual_rows, page_specs
from scripts import draft_pages

PAGES = [
    "Net Weight 1kg of filament",
    "Machine Name Example\nBuild Volume 220 x 220 x 220mm\nNozzle Diameter 0.4mm default [0.6mm optional]\n"
    "Max Acceleration 20000mm/s\u00b2\nMax Travel Speed 600mm/s\nMax Extruder Temperature 280\u2103\n"
    "Max Platform Temperature 110\u2103\nNet Weight 10.8kg\nConnectivity USB",
]


def test_only_the_parameter_table_is_read() -> None:
    read = page_specs.read("printers", manual_rows.lines(PAGES))
    assert {path: found.value for path, found in read.items()} == {
        "volume": (220.0, 220.0, 220.0),
        "specs.included-nozzle-diameter": 0.4,
        "limits.max_acceleration_mm_s2": 20000.0,
        "limits.max_speed_mm_s": 600.0,
        "limits.max_nozzle_c": 280.0,
        "limits.max_bed_c": 110.0,
        "specs.weight": 10.8,
    }


def test_rows_come_from_the_pdf_text(monkeypatch: pytest.MonkeyPatch) -> None:
    class Page:
        def __init__(self, text: str) -> None:
            self.text = text

        def extract_text(self) -> str:
            return self.text

    class Document:
        pages = tuple(Page(text) for text in PAGES)

        def __enter__(self) -> Document:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("pdfplumber.open", lambda _file: Document())
    assert manual_rows.rows(b"pdf") == manual_rows.lines(PAGES)


def test_a_manual_is_cited_with_its_digest() -> None:
    page = draft_pages.Page("printers", "https://allowed.example/a.pdf", "a", "A", "flashforge", "flashforge")
    read = page_specs.read("printers", manual_rows.lines(PAGES))
    text = draft_pages.entry(page, read, units={}, day=datetime.date(2026, 12, 31), document=b"pdf")
    source = tomllib.loads(text)["sources"][0]
    assert source["kind"] == "manual"
    assert len(source["sha256"]) == 64
