import shutil
import tomllib
from pathlib import Path

import pytest

from hardware_catalog.validate import grades, leaves, main, validate

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "catalog"
PRINTER = "data/printers/example/example-two.toml"
DESIGN = "data/printers/opendesign/open-cube.toml"
KIT = "data/printers/other/other-cube-kit.toml"
HOTEND = "data/hotends/other/other-hotend.toml"
PLATE = "data/plates/example/example-textured.toml"
SIZES = "data/plates/other/other-sizes.toml"
FEEDER = "data/material-systems/example/example-feeder.toml"
HEATER = "data/add-ons/other/other-heater.toml"


@pytest.fixture
def catalog(tmp_path: Path) -> Path:
    shutil.copytree(FIXTURE, tmp_path, dirs_exist_ok=True)
    return tmp_path


def change(catalog: Path, file: str, old: str, new: str) -> list[str]:
    path = catalog / file
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    return [str(problem) for problem in validate(catalog)]


def test_the_repository_validates() -> None:
    assert validate(ROOT) == []


def test_the_fixture_validates(catalog: Path) -> None:
    assert validate(catalog) == []


def test_an_empty_catalog_validates(tmp_path: Path) -> None:
    assert validate(tmp_path) == []


def test_a_list_is_one_value() -> None:
    assert list(leaves({"a": {"b": 1, "c": [1, 2]}, "d": {}})) == ["a.b", "a.c", "d"]


def test_a_value_takes_its_best_sources_grade() -> None:
    entry = tomllib.loads((FIXTURE / PRINTER).read_text())
    found = grades(entry)
    assert found["volume.height_mm"] == "quoted"
    assert found["tools.reach.2.polygon_mm"] == "linked"
    assert found["specs.weight.value"] == "community"
    entry["sources"].append({"grade": "quoted", "quotes": {"specs.weight": "Weight 12.5 kg"}})
    assert grades(entry)["specs.weight.value"] == "quoted"


@pytest.mark.parametrize(
    ("file", "old", "new", "problem"),
    [
        (
            PRINTER,
            'motion = "corexy"\n',
            'motion = "scara"\n',
            "motion: 'scara' is not in the motion-systems vocabulary",
        ),
        (PRINTER, 'accepts = ["example-head"]', 'accepts = ["other-head"]', "no entry 'other-head' in toolheads"),
        (PRINTER, "positions = 2", "positions = 1", "tools.stock.2: position 2 of 1"),
        (PRINTER, 'material = "hardened-steel"', 'material = "ruby"', "'ruby' is not in the nozzle-materials"),
        (
            PRINTER,
            'fields = ["specs.weight"]',
            'fields = ["specs.height"]',
            "specs.weight.value: no source supports it",
        ),
        (PRINTER, 'fields = ["specs.weight"]', 'fields = ["specs.height"]', "a source supports specs.height, which"),
        (PRINTER, 'unit = "kg"', 'unit = "lb"', "specs.weight: its unit is 'kg'"),
        (PRINTER, "[capabilities.auxiliary-fan]", "[capabilities.laser]", "'laser' is not in the capabilities"),
        (PRINTER, 'id = "example-two"', 'id = "example-2"', "id 'example-2' is not the file's name"),
        (PRINTER, 'brand = "example"', 'brand = "other"', "brand 'other' is not the file's directory"),
        (PRINTER, "height_mm = 210", "height_mm = -1", "volume.height_mm: -1 is less than or equal to"),
        (PRINTER, 'grade = "community"', 'grade = "rumour"', "sources.2: is not a quoted, linked or community source"),
        (PRINTER, 'store = "example-store"', 'store = "corner-shop"', "'corner-shop' is not in the stores vocabulary"),
        (PRINTER, 'stock = ["example-feeder"]', 'stock = ["a-feeder"]', "no entry 'a-feeder' in material-systems"),
        (PRINTER, 'plate_format = "example-200"\n', 'plate_format = "flex-350"\n', "'example-textured' is of format"),
        (PRINTER, 'form = "product"', 'form = "design"', "license: a design names its license, and only a design"),
        (PRINTER, 'form = "product"', 'form = "kit"', "implements: a kit names the design it builds"),
        (DESIGN, 'plate_format = "flex-350"', 'plate_format = "round"', "variants.350.plate_format: 'round' is not"),
        (DESIGN, 'hotend_mount = "open-mount"', 'hotend_mount = "glue"', "tools.hotend_mount: 'glue' is not in"),
        (KIT, 'variant = "350"', 'variant = "500"', "implements.variant: 'open-cube' has no variant '500'"),
        (KIT, 'printer = "open-cube"', 'printer = "example-two"', "implements.printer: 'example-two' is not a design"),
        (KIT, 'hotend = "other-hotend"', 'hotend = "a-hotend"', "tools.stock.1.hotend: no entry 'a-hotend' in hotends"),
        (HOTEND, "[fit.open-cube]", "[fit.closed-cube]", "fit.closed-cube: no entry 'closed-cube' in printers"),
        (HOTEND, "positions = [1]", "positions = [3]", "fit.example-two.positions: position 3 of 2"),
        (HOTEND, 'level = "drop-in"', 'level = "drop-in"\nvariants = ["500"]', "'open-cube' has no variant '500'"),
        (HOTEND, 'nozzle_interface = "v6"', 'nozzle_interface = "mk8"', "'mk8' is not in the nozzle-interfaces"),
        (PLATE, 'surface = "smooth-pei"', 'surface = "glass"', "sides.b.surface: 'glass' is not in the surfaces"),
        (PLATE, "[sides.b]", "[sides.c]", "sides: 'c' is not one of ['a', 'b']"),
        (PLATE, 'format = "example-200"\n', "", "format: a plate names its format, or the variants it is sold in"),
        (
            SIZES,
            'name = "Other Plate"',
            'name = "Other Plate"\nformat = "flex-350"',
            "or the variants it is sold in, and not",
        ),
        (SIZES, 'format = "flex-350"', 'format = "round"', "variants.350.format: 'round' is not in the plate-formats"),
        (SIZES, 'unit = "kg"', 'unit = "lb"', "variants.350.specs.weight: its unit is 'kg'"),
        (
            SIZES,
            "[variants.200.fit.example-two]",
            "[variants.200.fit.a-printer]",
            "variants.200.fit.a-printer: no entry",
        ),
        (SIZES, 'variants = ["350"]', 'variants = ["500"]', "variants.350.fit.open-cube.variants: 'open-cube' has no"),
        (
            PRINTER,
            'plate_format = "example-200"\nstock_plate = "example-textured"',
            'plate_format = "round"\nstock_plate = "other-sizes"',
            "stock_plate: 'other-sizes' is of format 'example-200', 'flex-350'",
        ),
        (FEEDER, 'form = "product"', 'form = "design"', "license: a design names its license"),
        (FEEDER, 'publisher = "example"', 'publisher = "someone"', "sources.publisher: 'someone' is not in the brands"),
        (HEATER, 'id = "other-enclosure" }', 'id = "a-tent" }', "requires: no entry 'a-tent' in add-ons"),
        (HEATER, 'category = "chamber-heater"', 'category = "lamp"', "'lamp' is not in the add-on-categories"),
        (HEATER, "[provides.chamber-heater]", "[provides.warmth]", "provides.warmth: 'warmth' is not in the capab"),
        ("data/vocabulary/surfaces.toml", 'vocabulary = "surfaces"', 'vocabulary = "brands"', "is not the file's name"),
        ("data/vocabulary/surfaces.toml", 'vocabulary = "surfaces"', 'vocabulary = "brands"', "already holds this"),
        ("data/vocabulary/surfaces.toml", 'name = "Satin PEI"', 'title = "Satin PEI"', "terms.satin-pei: "),
        (PRINTER, 'id = "example-two"', "id = ", "not TOML"),
    ],
)
def test_what_is_wrong_is_named(catalog: Path, file: str, old: str, new: str, problem: str) -> None:
    found = change(catalog, file, old, new)
    assert any(problem in message for message in found), found


def test_an_id_names_one_entry_even_one_it_had_before(catalog: Path) -> None:
    found = change(
        catalog, PLATE, 'name = "Example Dual Plate"', 'name = "Example Dual Plate"\nmoved_from = ["old-plate"]'
    )
    assert found == []
    other = catalog / "data/plates/other"
    other.mkdir(exist_ok=True)
    (other / "old-plate.toml").write_text(
        (catalog / PLATE)
        .read_text()
        .replace('id = "example-textured"', 'id = "old-plate"')
        .replace('brand = "example"', 'brand = "other"')
        .replace('moved_from = ["old-plate"]', "")
    )
    assert any("already has the id 'old-plate'" in str(problem) for problem in validate(catalog))


def test_the_command_fails_on_a_problem(
    catalog: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["hardware-validate", str(catalog)])
    with pytest.raises(SystemExit) as passed:
        main()
    assert passed.value.code == 0
    assert "12 entries, 12 vocabularies, 0 problems" in capsys.readouterr().out
    change(catalog, PRINTER, 'motion = "corexy"\n', 'motion = "scara"\n')
    with pytest.raises(SystemExit) as failed:
        main()
    assert failed.value.code == 1
    assert "motion-systems" in capsys.readouterr().err
