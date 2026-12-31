import sys
from pathlib import Path
from typing import Any

import pytest

from hardware_catalog.bambu_sheet import Read, Row
from hardware_catalog.load import Catalog
from scripts import collect as collecting
from scripts.collect import collect, compare, main, sheets, stated
from tests.test_check_access import Answer, reader

SHEET = "https://example.com/a.pdf"


def entry(identity: str, url: str = SHEET, **values: Any) -> dict[str, Any]:
    return {"id": identity, "sources": [{"kind": "sheet", "publisher": "bambu-lab", "url": url}], **values}


def catalog(*printers: dict[str, Any], systems: tuple[dict[str, Any], ...] = ()) -> Catalog:
    return Catalog(
        Path(),
        {
            "printers": {Path(str(it["id"])): it for it in printers},
            "material-systems": {Path(str(it["id"])): it for it in systems},
        },
    )


def said(value: object, unit: str) -> dict[str, object]:
    return {"value": value, "unit": unit}


OUTLINE = [[0, 0], [330, 0], [330, 320], [0, 320]]
PRINTER = entry(
    "a",
    volume={"outline": {"polygon": said(OUTLINE, "mm")}, "height": said(325, "mm")},
    limits={"max_bed": said(120, "degC"), "max_acceleration": said(20, "m/s2")},
    capabilities={"camera": {"availability": "stock"}},
    specs={"weight": said(14900, "g"), "max-power": said(200, "W") | {"conditions": "at 220 V"}},
)


def test_an_entrys_values_are_given_by_the_paths_a_reader_gives() -> None:
    assert stated(PRINTER) == {
        "volume.outline.polygon": said(OUTLINE, "mm"),
        "volume.height": said(325, "mm"),
        "limits.max_bed": said(120, "degC"),
        # In the published unit, whatever the entry states, and without what it holds under.
        "limits.max_acceleration": said(20000, "mm/s2"),
        "capabilities.camera.availability": "stock",
        "specs.weight": said(14900, "g"),
        "specs.max-power": said(200, "W"),
    }


def test_values_agree_differ_or_are_on_one_side() -> None:
    read = {
        "limits.max_bed": Read(said(110, "degC"), ""),
        "specs.weight": Read(said(14.9, "kg"), ""),
        "specs.nozzle-material": Read({"value": "Steel"}, ""),
    }

    agree, differ, new, unread = compare(PRINTER, read)

    assert agree == 1
    assert differ == ["limits.max_bed: entry {'value': 120, 'unit': 'degC'}, sheet {'value': 110, 'unit': 'degC'}"]
    assert new == ["specs.nozzle-material = {'value': 'Steel'}"]
    assert unread == [
        "capabilities.camera.availability",
        "limits.max_acceleration",
        "specs.max-power",
        "volume.height",
        "volume.outline.polygon",
    ]


def test_a_material_system_cited_from_a_printers_sheet_is_not_read_as_one() -> None:
    other = "https://example.com/b.pdf"
    found = sheets(catalog(entry("p"), systems=(entry("shared"), entry("own", other))))

    assert [(kind, it["id"], url) for kind, it, url in found] == [
        ("printers", "p", SHEET),
        ("material-systems", "own", other),
    ]


def rows(body: bytes) -> list[Row]:
    return [("Max Heatbed Temperature", body.decode())]


@pytest.mark.parametrize(("sheet", "well"), [(b"120 C", False), ("120 °C".encode(), True), ("90 °C".encode(), False)])
def test_the_run_is_well_when_each_sheet_is_read_and_nothing_differs(sheet: bytes, well: bool) -> None:
    assert collect(reader({SHEET: Answer(200, sheet)}), catalog(PRINTER), rows) is well


def test_a_sheet_that_cannot_be_read_is_said(capsys: pytest.CaptureFixture[str]) -> None:
    assert not collect(reader({SHEET: Answer(503)}), catalog(PRINTER), rows)
    assert "Not read: answered 503" in capsys.readouterr().out


def test_the_command_reads_the_catalog_it_is_given(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "argv", ["collect", str(tmp_path)])
    assert main() == 0
    monkeypatch.setattr(sys, "argv", ["collect"])
    # A catalog with no targets, so that nothing is asked of a real store.
    monkeypatch.setattr(collecting, "load", lambda root: Catalog(tmp_path, {}))
    assert main() == 0


def test_an_entrys_tool_positions_are_compared() -> None:
    assert stated({"tools": {"positions": 2}}) == {"tools.positions": 2}
