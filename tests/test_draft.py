import datetime
import sys
import tomllib
from pathlib import Path

import pytest

from hardware_catalog import bambu_sheet
from hardware_catalog.bambu_sheet import Row
from hardware_catalog.load import Catalog, load
from hardware_catalog.validate import validate
from scripts import draft
from scripts.draft import Page, drafts, main, pages
from tests.test_check_access import Answer, reader

ROOT = Path(__file__).resolve().parents[1]
STORE = "https://example.com/products/"
SHEET = "https://store.bblcdn.com/s7/new.pdf"
DAY = datetime.date(2026, 12, 31)

ROWS = [
    ("Build Volume (W*D*H)", "330*320*325 mm"),
    ("Max Heatbed Temperature", "80 °C"),
    ("Max Speed of Toolhead", "500 mm/s"),
    ("Door Sensor", "Supported"),
    ("Net Weight", "12.8 kg"),
    ("Nozzle", "Stainless Steel"),
]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "targets").mkdir()
    (tmp_path / "targets" / "bambu.toml").write_text(
        f'publisher = "bambu-lab"\nstore = "{STORE}"\nprefix = "bambu"\n[printers]\nnew = "New"\n'
    )
    (tmp_path / "data" / "vocabulary").mkdir(parents=True)
    for name in ("brands", "properties", "capabilities"):
        text = (ROOT / "data" / "vocabulary" / f"{name}.toml").read_text()
        (tmp_path / "data" / "vocabulary" / f"{name}.toml").write_text(text)
    return tmp_path


def rows(body: bytes) -> list[Row]:
    return ROWS if body == b"sheet" else ROWS[:1]


def site(page: str = SHEET, sheet: bytes = b"sheet") -> dict[str, Answer]:
    return {f"{STORE}new": Answer(200, page.encode()), SHEET: Answer(200, sheet)}


def test_a_new_sheet_becomes_an_entry_the_catalog_takes(root: Path) -> None:
    written, failed = drafts(reader(site()), load(root), rows, DAY)

    assert failed == []
    [(path, text)] = written.items()
    assert path == Path("data/printers/bambu-lab/bambu-new.toml")
    (root / path).parent.mkdir(parents=True)
    (root / path).write_text(text)
    assert validate(root) == []
    entry = tomllib.loads(text)
    assert entry["volume"]["height"] == {"value": 325, "unit": "mm"}
    assert entry["specs"]["weight"] == {"value": 12.8, "unit": "kg"}
    assert entry["sources"][0]["grade"] == "official"
    assert "limits.max_bed" in entry["sources"][0]["fields"]
    assert "Max Heatbed Temperature" not in text  # the value is stated, not the sheet's words
    assert entry["sources"][1]["fields"] == ["form"]


@pytest.mark.parametrize(
    "answers", [site(page="no sheet"), site(sheet=b"unreadable")], ids=["no sheet", "too few values"]
)
def test_nothing_is_drafted_without_a_readable_sheet(root: Path, answers: dict[str, Answer]) -> None:
    assert drafts(reader(answers), load(root), rows, DAY) == ({}, [])


def test_an_entry_the_catalog_holds_is_not_drafted_again(root: Path) -> None:
    catalog = load(root)
    held = Catalog(root, {"printers": {Path("x"): {"id": "bambu-new"}}}, catalog.vocabularies)

    assert drafts(reader({}), held, rows, DAY) == ({}, [])


def test_what_cannot_be_read_is_said(root: Path) -> None:
    written, failed = drafts(reader({}), load(root), rows, DAY)

    assert written == {}
    assert failed == [f"{STORE}new: answered 404"]


def test_the_repositorys_targets_give_each_page_an_entry() -> None:
    assert Page("printers", "https://us.store.bambulab.com/products/h2d", "bambu-h2d", "H2D", "bambu-lab") in pages(
        ROOT
    )


@pytest.mark.parametrize(("answers", "status"), [(site(), 0), ({}, 1)])
def test_the_command_writes_each_draft(
    root: Path,
    answers: dict[str, Answer],
    status: int,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["draft", str(root)])
    monkeypatch.setattr(draft, "Reader", lambda entries: reader(answers))
    monkeypatch.setattr(bambu_sheet, "rows", rows)

    assert main() == status
    said = capsys.readouterr().out
    assert said.startswith("drafted data/printers" if status == 0 else "not read: ")
    assert (root / "data/printers/bambu-lab/bambu-new.toml").exists() is (status == 0)


def test_the_command_works_on_the_working_directory(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "argv", ["draft"])
    monkeypatch.setattr(draft, "Reader", lambda entries: reader(site()))
    monkeypatch.setattr(bambu_sheet, "rows", rows)

    assert main() == 0
