"""Reading a page's specification rows, without the network."""

import sys

import pytest

from hardware_catalog import page_rows
from scripts import survey
from tests.test_check_access import Answer, reader

PAGE = b"""<html><head><style>.a { width: 1px }</style></head><body>
<nav><p>Bed size: 1</p></nav>
<table><tr><th>Build Volume:</th><td>256 \xc3\x97 256 mm</td></tr><tr><td>Price</td><td>9</td></tr>
<tr><td>Weight</td><td>1</td><td>2</td></tr></table>
<ul><li><strong>Max Nozzle Temperature</strong>: 300 \xc2\xb0C</li><li>Max Nozzle Temperature: 300 \xc2\xb0C</li></ul>
<p>Our story: it began</p><p>No rows here</p></body></html>"""

SITE = "https://allowed.example/printer"


def test_rows_are_the_specifications_a_page_states() -> None:
    assert page_rows.rows(PAGE) == [("Build Volume", "256 \u00d7 256 mm"), ("Max Nozzle Temperature", "300 °C")]


def test_survey_prints_rows_and_says_when_a_page_is_not_read(capsys: pytest.CaptureFixture[str]) -> None:
    pages = {
        "https://allowed.example/robots.txt": Answer(404),
        SITE: Answer(200, PAGE),
        "https://allowed.example/empty": Answer(200, b"<p>hello</p>"),
        "https://allowed.example/gone": Answer(404),
    }
    urls = [SITE, "https://allowed.example/empty", "https://allowed.example/gone"]
    assert not survey.survey(reader(pages), urls)
    said = capsys.readouterr().out
    assert "- Build Volume: 256 \u00d7 256 mm" in said
    assert "- no rows" in said
    assert "Not read: answered 404" in said


@pytest.mark.parametrize(("read", "status"), [(True, 0), (False, 1)])
def test_main(monkeypatch: pytest.MonkeyPatch, read: bool, status: int) -> None:
    monkeypatch.setattr(sys, "argv", ["survey", SITE])
    monkeypatch.setattr(survey, "survey", lambda _reader, _urls: read)
    assert survey.main() == status


def test_main_wants_an_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["survey"])
    with pytest.raises(SystemExit, match="usage"):
        survey.main()


def test_a_row_of_labelled_cells_states_each() -> None:
    cell = "<td><span>{}</span> <span>{}</span></td>"
    paired = "<tr>" + cell.format("Net Weight", "18 kg") + cell.format("Nozzle Diameter", "0.4 mm") + "</tr>"
    split = "<tr>" + cell.format("Build", "Volume") + cell.format("256", "mm") + "</tr>"
    assert page_rows.rows(paired.encode()) == [("Net Weight", "18 kg"), ("Nozzle Diameter", "0.4 mm")]
    assert page_rows.rows(split.encode()) == [("Build Volume", "256 mm")]
