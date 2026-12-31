from pathlib import Path

import pytest

from hardware_catalog.bambu_sheet import Row
from hardware_catalog.load import Catalog, load
from scripts.discover import discover, links, targets
from tests.test_check_access import Answer, reader

ROOT = Path(__file__).resolve().parents[1]
STORE = "https://example.com/products/"
NEW = "https://store.bblcdn.com/s7/new.pdf"
CITED = "https://store.bblcdn.eu/s8/cited.pdf"


@pytest.fixture
def catalog(tmp_path: Path) -> Catalog:
    (tmp_path / "targets").mkdir()
    (tmp_path / "targets" / "example.toml").write_text(f'store = "{STORE}"\n[printers]\none = "One"\n')
    entry = {"id": "a", "sources": [{"url": CITED}]}
    return Catalog(tmp_path, {"printers": {Path("a.toml"): entry}})


def rows(body: bytes) -> list[Row]:
    return [("Max Heatbed Temperature", body.decode())] if body else []


def test_a_pages_documents_are_listed_once_however_they_are_written() -> None:
    page = rb'"//store.bblcdn.com/b.pdf" "https:\/\/store.bblcdn.com\/a.pdf?v=1" //store.bblcdn.com/b.pdf x.pdf'

    assert links(page) == ["https://store.bblcdn.com/a.pdf", "https://store.bblcdn.com/b.pdf"]


def test_each_listed_page_says_what_its_sheet_would_make(catalog: Catalog) -> None:
    assert targets(catalog.root) == [("printers", f"{STORE}one")]


def test_the_repositorys_targets_name_pages() -> None:
    found = targets(ROOT)

    assert ("printers", "https://us.store.bambulab.com/products/p2s") in found
    assert {kind for kind, _ in found} == {"printers", "material-systems"}
    assert load(ROOT).problems == []


@pytest.mark.parametrize(
    ("page", "said"),
    [
        (f'"{CITED}"', f"- cited: {CITED}"),
        (f'"{NEW}"', f"- new: {NEW}: 1 values: limits.max_bed = " + "{'value': 110, 'unit': 'degC'}"),
        ("nothing", "- no sheet linked"),
    ],
)
def test_a_sheet_is_cited_new_or_not_there(
    catalog: Catalog, page: str, said: str, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = {f"{STORE}one": Answer(200, page.encode()), NEW: Answer(200, "110 °C".encode())}

    assert discover(reader(answers), catalog, rows)
    assert said in capsys.readouterr().out.splitlines()


def test_a_new_sheet_the_reader_gets_nothing_from_is_still_said(
    catalog: Catalog, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = {f"{STORE}one": Answer(200, NEW.encode()), NEW: Answer(200)}

    assert discover(reader(answers), catalog, rows)
    assert f"- new: {NEW}: 0 values\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    "answers", [{}, {f"{STORE}one": Answer(200, NEW.encode()), NEW: Answer(503)}], ids=["page", "sheet"]
)
def test_what_cannot_be_read_is_said(
    catalog: Catalog, answers: dict[str, Answer], capsys: pytest.CaptureFixture[str]
) -> None:
    assert not discover(reader(answers), catalog, rows)
    assert "Not read: answered " in capsys.readouterr().out
