"""Reading a maker's page into an entry, without the network."""

import datetime
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from hardware_catalog import page_specs, validate
from hardware_catalog.load import load
from scripts import draft_pages
from tests.test_check_access import Answer, reader

ROOT = Path(__file__).parent.parent
DAY = datetime.date(2026, 12, 31)


def page(*rows: str) -> bytes:
    return "".join(f"<p>{row}</p>" for row in rows).encode()


PRINTER = page(
    "Build Volume: 350*350*345mm\u00b3",
    "Printer size: 550 \u00d7 537 \u00d7 575mm",
    "Max Printing Speed: 700mm/s",
    "Max acceleration: 30,000 mm/s\u00b2",
    "Nozzle Temperature: \u2264300\u2103 (572\u2109)",
    "Default Nozzle Diameter: 0.4 mm hardened steel nozzle",
)
HOTEND = page(
    "Filament Diameter: 1.75 mm",
    "Temperature Rating: 500\u00b0C",
    "Maximum Flow Rate Capacity: 35 mm3/s",
    "Maximum Heating Power: 50 W (12 or 24 V)",
    "Dimensions: 27 x 18 x 41 mm",
)
EXTRUDER = page(
    "e-steps value: 562 using 16 microsteps; 1124 using 32 microsteps.",
    "Drive wheels: hardened steel;",
    "Max Environment operating temperature: 70\u00b0C",
    "LGX Lite net weight: 48 g",
    "LGX Lite with motor net weight: 141 g",
)


def test_a_value_with_more_to_it_or_two_ways_is_left_alone() -> None:
    rows = [
        ("Build Volume", "500 mm (450 with enclosure)"),
        ("Speed", "600mm/s Acceleration: 20,000mm/s\u00b2"),
        ("Nozzle Temperature", "300\u00b0C"),
        ("Nozzle Temperature", "350\u00b0C"),
        ("Colour", "black"),
    ]
    assert page_specs.read("printers", rows) == {}
    assert (
        page_specs.read("hotends", [("Filament Diameter", "1.75 mm or 2.85 mm"), ("Dimensions", "1 x 2 x 3 cm")]) == {}
    )


def test_drafts_are_valid_entries(tmp_path: Path) -> None:
    for name in ("data", "schema"):
        shutil.copytree(ROOT / name, tmp_path / name)
    targets = tmp_path / "targets" / "pages"
    targets.mkdir(parents=True)
    (targets / "maker.toml").write_text(
        'publisher = "sovol"\n'
        + "".join(
            f'[{kind}.{identity}]\nname = "N"\nurl = "https://allowed.example/{identity}"\n'
            for kind, identity in [
                ("printers", "a"),
                ("hotends", "b"),
                ("extruders", "c"),
                ("hotends", "empty"),
                ("hotends", "gone"),
            ]
        )
    )
    answers = {
        "https://allowed.example/robots.txt": Answer(404),
        "https://allowed.example/a": Answer(200, PRINTER),
        "https://allowed.example/b": Answer(200, HOTEND),
        "https://allowed.example/c": Answer(200, EXTRUDER),
        "https://allowed.example/empty": Answer(200, b""),
    }
    written, failed = draft_pages.drafts(reader(answers), load(tmp_path), DAY)

    assert [str(path) for path in sorted(written)] == [
        "data/extruders/sovol/c.toml",
        "data/hotends/sovol/b.toml",
        "data/printers/sovol/a.toml",
    ]
    assert failed == ["https://allowed.example/gone: answered 404"]
    for path, text in written.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    assert validate.validate(tmp_path) == []
    extruder = tomllib.loads(written[Path("data/extruders/sovol/c.toml")])
    assert extruder["steps_per_mm"] == {"value": 562, "microsteps": 16}
    assert extruder["specs"]["weight"] == {"value": 48, "unit": "g"}
    # An entry already held is not drafted again.
    assert list(draft_pages.drafts(reader(answers), load(tmp_path), DAY)[0]) == []


@pytest.mark.parametrize(("failed", "status"), [([], 0), (["x"], 1)])
def test_main_writes_what_it_drafts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failed: list[str], status: int
) -> None:
    shutil.copytree(ROOT / "schema", tmp_path / "schema")
    monkeypatch.setattr(sys, "argv", ["draft_pages", str(tmp_path)])
    monkeypatch.setattr(draft_pages, "drafts", lambda *_: ({Path("data/x.toml"): "id = 1\n"}, failed))
    assert draft_pages.main() == status
    assert (tmp_path / "data/x.toml").read_text() == "id = 1\n"


def test_what_a_printer_table_states() -> None:
    rows = [
        ("Print Size (W*D*H)", "245*245*240 mm"),
        ("Acceleration", "\u226420000mm/s^2"),
        ("Nozzle Diameter", "0.4mm \uff080.2/0.6/0.8mm Optional\uff09"),
        ("Net Weight", "16.9kg"),
        ("Rated Power", "350W+280W(Chamber Heating)"),
    ]
    assert {path: found.value for path, found in page_specs.read("printers", rows).items()} == {
        "volume.height": {"value": 240, "unit": "mm"},
        "volume.outline.polygon": {"value": [[0, 0], [245, 0], [245, 245], [0, 245]], "unit": "mm"},
        "limits.max_acceleration": {"value": 20000, "unit": "mm/s2"},
        "specs.included-nozzle-diameter": {"value": 0.4, "unit": "mm"},
        "specs.weight": {"value": 16.9, "unit": "kg"},
    }


def test_a_bare_weight_is_read_from_a_wiki_only() -> None:
    rows = [("Weight", "143g"), ("Gear Ratio", "11.25:1"), ("Filament diameter and tolerance", "1.75mm\u00b10.05mm")]
    assert "specs.weight" not in page_specs.read("extruders", rows)
    assert {path: found.value for path, found in page_specs.read("extruders", rows, wiki=True).items()} == {
        "specs.weight": {"value": 143, "unit": "g"},
        "specs.gear-ratio": {"value": "11.25:1"},
        "filament_diameters": {"value": [1.75], "unit": "mm"},
    }


def test_a_build_volume_with_more_to_it_is_left_alone() -> None:
    assert page_specs.read("printers", [("Build Volume", "350 mm cube")]) == {}


def test_a_heater_stated_another_way_is_left_alone() -> None:
    assert page_specs.read("hotends", [("Maximum Heating Power", "50 W")]) == {}
