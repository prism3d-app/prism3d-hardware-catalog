"""Finding an entry's values in a document's rows."""

import pytest

from hardware_catalog.find import DIFFERENT, MATCHES, NOT_FOUND, PERSON, find, quantities


def said(value: object, unit: str) -> dict[str, object]:
    return {"value": value, "unit": unit}


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("≤350 °C (662 ℉)", {"temperature": {350}}),
        ("20,000 mm/s²", {"acceleration": {20000}}),
        ("20 m/s2", {"acceleration": {20000}}),
        ("52 g", {"mass": {52}}),
        ("12.95 kg", {"mass": {12950}}),
        ("256*256*260 mm³", {"length": {256, 260}}),
        ("Width: 50 mm-68 mm", {"length": {50, 68}}),
        ("50 W (12 or 24 V)", {"power": {50}, "voltage": {12, 24}}),
        ("1.75mm±0.05mm", {"length": {1.75, 0.05}}),
        ("35 mm3/s at 500 mm/s", {"flow": {35}, "speed": {500}}),
        ("0.2, 0.4, 0.6 mm", {"length": {0.2, 0.4, 0.6}}),
        # A number with a word between it and the next one does not take that one's unit.
        ("Model 3 with a 5 mm lip", {"length": {5}}),
        ("2 grams", {}),
        ("1.75±0.05 mm", {"length": {1.75, 0.05}}),
    ],
)
def test_numbers_are_read_with_their_units(text: str, found: dict[str, set[float]]) -> None:
    assert quantities(text) == found


ROWS = [
    ("Max Nozzle Temperature", "350 °C"),
    ("Build Volume (W*D*H)", "330*320*325 mm"),
    ("Net Weight", "12.8 kg"),
    ("Spool Dimension", "Width: 50 mm-68 mm Diameter: 197 mm-202 mm"),
    ("Included Nozzle Material", "Hardened Steel"),
    ("Gear Ratio", "7:1"),
    ("Extruder Gear", "Hardened Steel"),
    ("Supported Build Plate Type", "Textured PEI plate, Smooth PEI Plate"),
    ("Max Speed of Toolhead", "fast"),
]


@pytest.mark.parametrize(
    ("path", "value", "status"),
    [
        ("limits.max_nozzle", said(350, "degC"), MATCHES),
        ("variants.big.limits.max_nozzle", said(350, "degC"), MATCHES),
        ("limits.max_nozzle", said(300, "degC"), DIFFERENT),
        ("limits.max_bed", said(120, "degC"), NOT_FOUND),
        ("limits.max_speed", said(500, "mm/s"), NOT_FOUND),
        ("volume.height", said(325, "mm"), MATCHES),
        ("volume.outline.polygon", said([[0, 0], [330, 0], [330, 320], [0, 320]], "mm"), MATCHES),
        ("specs.weight", said(12800, "g"), MATCHES),
        ("spool.width", {"min": 50, "max": 68, "unit": "mm"}, MATCHES),
        ("specs.nozzle-material", {"value": "hardened  steel"}, MATCHES),
        ("specs.nozzle-material", {"value": "Brass"}, NOT_FOUND),
        ("specs.gear-ratio", {"value": "7:1"}, MATCHES),
        ("specs.extruder-gear-material", {"value": "Hardened Steel"}, MATCHES),
        ("specs.supported-build-plates", {"value": "Textured PEI plate, Smooth PEI Plate"}, MATCHES),
        # What is not a number under a label, or a term of the maker's, is a person's.
        ("tools.positions", 2, PERSON),
        ("fit.a-printer.level", "drop-in", PERSON),
        ("specs.drying-capacity", {"value": 2}, PERSON),
        ("volume.keep_outs", said([], "mm"), PERSON),
        ("specs.weight", said(0, "g"), PERSON),
        ("filament_diameters", said([1.75], "mm"), NOT_FOUND),
    ],
)
def test_a_value_is_found_by_its_label(path: str, value: object, status: str) -> None:
    assert find(path, value, ROWS).status == status


def test_a_value_that_differs_says_what_the_document_states() -> None:
    assert find("limits.max_nozzle", said(300, "degC"), ROWS).stated == "350 degC"
