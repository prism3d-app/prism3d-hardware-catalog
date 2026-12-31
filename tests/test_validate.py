import shutil
from pathlib import Path

import pytest

from hardware_catalog.validate import leaves, main, validate

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "catalog"
PRINTER = "data/printers/example/example-two.toml"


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
        (PRINTER, "positions = 2", "positions = 1", "tools.stock.1: position 2 of 1"),
        (PRINTER, 'material = "hardened-steel"', 'material = "ruby"', "'ruby' is not in the nozzle-materials"),
        (PRINTER, '"specs.weight" = "Weight 12.5 kg"\n', "", "specs.weight.value: no evidence quotes it"),
        (PRINTER, "[limits]\nmax_nozzle_c = 300\nmax_bed_c = 110\n", "", "evidence quotes limits, which the entry"),
        (PRINTER, 'unit = "kg"', 'unit = "lb"', "specs.weight: its unit is 'kg'"),
        (PRINTER, "[capabilities.auxiliary-fan]", "[capabilities.laser]", "'laser' is not in the capabilities"),
        (PRINTER, 'id = "example-two"', 'id = "example-2"', "id 'example-2' is not the file's name"),
        (PRINTER, 'tier = "reviewed"', 'tier = "derived"', "only reviewed entries are kept"),
        (PRINTER, "height_mm = 210", "height_mm = -1", "volume.height_mm: -1 is less than or equal to"),
        (PRINTER, 'read = "2026-12-30"', 'read = "yesterday"', "evidence.0.read: 'yesterday' is not a 'date'"),
        (PRINTER, 'plate_format = "example-200"\n', 'plate_format = "other"\n', "'other' is not in the plate-formats"),
        (
            "data/plates/example/example-textured.toml",
            'surface = "smooth-pei"',
            'surface = "glass"',
            "sides.1.surface: 'glass' is not in the surfaces vocabulary",
        ),
        (
            "data/toolheads/example/example-head.toml",
            'fits_printers = ["example-two"]',
            'fits_printers = ["example-three"]',
            "fits_printers: no entry 'example-three' in printers",
        ),
        (
            "data/material-systems/example/example-feeder.toml",
            'publisher = "example"',
            'publisher = "someone"',
            "evidence.publisher: 'someone' is not in the brands vocabulary",
        ),
        ("data/vocabulary/surfaces.toml", 'vocabulary = "surfaces"', 'vocabulary = "brands"', "is not the file's name"),
        (PRINTER, 'id = "example-two"', "id = ", "not TOML"),
    ],
)
def test_what_is_wrong_is_named(catalog: Path, file: str, old: str, new: str, problem: str) -> None:
    assert any(problem in found for found in change(catalog, file, old, new))


def test_a_stock_plate_is_of_the_printers_format(catalog: Path) -> None:
    formats = catalog / "data/vocabulary/plate-formats.toml"
    formats.write_text(formats.read_text() + '\n[terms.example-300]\nname = "Example 300 mm"\n')
    found = change(
        catalog, "data/plates/example/example-textured.toml", 'format = "example-200"', 'format = "example-300"'
    )
    assert any("stock_plate: 'example-textured' is of format 'example-300'" in problem for problem in found)


def test_an_id_names_one_entry(catalog: Path) -> None:
    other = catalog / "data/plates/other"
    other.mkdir()
    shutil.copy(catalog / "data/plates/example/example-textured.toml", other)
    found = [str(problem) for problem in validate(catalog)]
    assert any("already has the id 'example-textured'" in problem for problem in found)


def test_the_command_fails_on_a_problem(
    catalog: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["hardware-validate", str(catalog)])
    with pytest.raises(SystemExit) as passed:
        main()
    assert passed.value.code == 0
    assert "5 entries, 9 vocabularies, 0 problems" in capsys.readouterr().out
    change(catalog, PRINTER, 'motion = "corexy"\n', 'motion = "scara"\n')
    with pytest.raises(SystemExit) as failed:
        main()
    assert failed.value.code == 1
    assert "motion-systems" in capsys.readouterr().err
