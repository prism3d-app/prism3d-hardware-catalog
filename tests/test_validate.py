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


def test_a_list_and_a_number_with_its_unit_are_one_value() -> None:
    entry = {"a": {"b": 1, "c": [1, 2]}, "d": {}, "e": {"min": 1, "max": 2, "unit": "mm"}}
    assert list(leaves(entry)) == ["a.b", "a.c", "d", "e"]


def test_a_value_takes_its_best_sources_grade() -> None:
    entry = tomllib.loads((FIXTURE / PRINTER).read_text())
    found = grades(entry)
    assert found["volume.height"] == "official"
    assert found["specs.weight"] == "user-reported"
    entry["sources"].append({"grade": "third-party", "fields": ["specs"]})
    assert grades(entry)["specs.weight"] == "third-party"
    entry["sources"].append({"grade": "official", "fields": ["specs.weight"]})
    assert grades(entry)["specs.weight"] == "official"


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [(PRINTER, 'weight = { value = 12.5, unit = "kg" }', 'weight = { value = 12500, unit = "g" }')],
)
def test_any_unit_of_the_quantity_will_do(catalog: Path, file: str, old: str, new: str) -> None:
    assert change(catalog, file, old, new) == []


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
            "specs.weight: no source supports it",
        ),
        (PRINTER, 'fields = ["specs.weight"]', 'fields = ["specs.height"]', "a source supports specs.height, which"),
        (PRINTER, 'unit = "kg"', 'unit = "lb"', "specs.weight.unit: 'lb' is not one of"),
        (PRINTER, 'unit = "kg"', 'unit = "mm"', "specs.weight: its unit is 'g' or 'kg'"),
        (PRINTER, "value = 12.5", 'value = "heavy"', "specs.weight: its value is a number"),
        (
            "data/vocabulary/properties.toml",
            'name = "Weight"\nquantity = "mass"',
            'name = "Weight"',
            "specs.weight: it takes no unit",
        ),
        (PRINTER, "[capabilities.auxiliary-fan]", "[capabilities.laser]", "'laser' is not in the capabilities"),
        (PRINTER, 'id = "example-two"', 'id = "example-2"', "id 'example-2' is not the file's name"),
        (PRINTER, 'brand = "example"', 'brand = "other"', "brand 'other' is not the file's directory"),
        (PRINTER, "value = 210", "value = -1", "volume.height.value: -1 is less than or equal to"),
        (PRINTER, "value = 0.4", "value = 400", "nozzle_variant.diameter: a diameter is from 0.1 to 3 mm"),
        (HOTEND, "value = [1.75]", "value = [1750]", "filament_diameters: a diameter is from 1 to 3.5 mm"),
        (FEEDER, "max = 200", "min = 300, max = 200", "spool.diameter: its min is more than its max"),
        (PRINTER, 'grade = "official"\nkind = "page"', 'grade = "third-party"\nkind = "page"', "so it is an official"),
        (
            PRINTER,
            'kind = "page"\npublisher = "example"',
            'kind = "page"\npublisher = "other"',
            "'other' is not 'example', so it is a third-party source",
        ),
        (PRINTER, 'grade = "user-reported"', 'grade = "rumour"', "sources.2.grade: 'rumour' is not one of"),
        (PRINTER, 'grade = "user-reported"', 'grade = "official"', "sources.2: 'publisher' is a required property"),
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
        (SIZES, 'unit = "kg"', 'unit = "W"', "variants.350.specs.weight: its unit is 'g' or 'kg'"),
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


NOZZLE = "data/nozzles/example/example-nozzle.toml"


def flows(catalog: Path, rate: str) -> list[str]:
    """The problems once the example nozzle states one flow rate."""
    path = catalog / NOZZLE
    text = path.read_text().replace('fields = ["interface",', 'fields = ["flow_rates", "interface",')
    path.write_text(text.replace("abrasive_rated = true\n", f"abrasive_rated = true\nflow_rates = [{rate}]\n"))
    return [str(problem) for problem in validate(catalog)]


@pytest.mark.parametrize("filament", ['type_id = "pla"', 'filament = "Example PLA"'])
def test_a_flow_rate_is_of_a_size_and_a_filament(catalog: Path, filament: str) -> None:
    rate = f'{{ diameter = {{ value = 400, unit = "um" }}, {filament}, rate = {{ value = 16, unit = "mm3/s" }} }}'

    assert flows(catalog, rate) == []


@pytest.mark.parametrize(
    ("diameter", "filament", "problem"),
    [
        (0.6, 'type_id = "pla", ', "flow_rates.0.diameter: it is not the diameter of a variant"),
        (0.4, "", "flow_rates.0"),
    ],
)
def test_a_flow_rate_that_is_of_neither(catalog: Path, diameter: float, filament: str, problem: str) -> None:
    rate = f'{{ diameter = {{ value = {diameter}, unit = "mm" }}, {filament}rate = {{ value = 16, unit = "mm3/s" }} }}'

    found = flows(catalog, rate)

    assert any(problem in message for message in found), found


def test_an_extruders_nozzle_interface_is_a_term(catalog: Path) -> None:
    path = next((catalog / "data/extruders").rglob("*.toml"))
    text = path.read_text()
    path.write_text('nozzle_interface = "nothing"\n' + text.replace("fields = [", 'fields = ["nozzle_interface", ', 1))

    found = [str(problem) for problem in validate(catalog)]

    assert any("'nothing' is not in the nozzle-interfaces vocabulary" in message for message in found), found


def colored(catalog: Path, file: str, colorway: str) -> list[str]:
    """The problems once an entry states one colourway, as someone saw it."""
    source = '\n[[sources]]\ngrade = "user-reported"\nread = "2027-01-01"\nfields = ["colorways"]\n'
    path = catalog / file
    path.write_text(f"{path.read_text()}\n[colorways.gold]\n{colorway}\n{source}")
    return [str(problem) for problem in validate(catalog)]


@pytest.mark.parametrize(
    ("file", "colorway"),
    [
        (PRINTER, 'name = "Gold"\nbody = { value = "#2b2b2e" }\naccent = { value = "#c9a227" }'),
        (FEEDER, 'body = { value = "#2b2b2e" }'),
        (PLATE, 'side_a = { value = "#c9a227" }'),
    ],
)
def test_a_colorway_is_of_named_parts(catalog: Path, file: str, colorway: str) -> None:
    assert colored(catalog, file, colorway) == []


@pytest.mark.parametrize(
    ("file", "colorway"),
    [
        (PRINTER, 'body = { value = "black" }'),
        (PRINTER, 'side_a = { value = "#c9a227" }'),
        (PRINTER, 'name = "Gold"'),
        (PLATE, 'body = { value = "#c9a227" }'),
        (NOZZLE, 'body = { value = "#c9a227" }'),
    ],
)
def test_a_colorway_that_is_not(catalog: Path, file: str, colorway: str) -> None:
    found = colored(catalog, file, colorway)

    assert any("colorways" in message for message in found), found
