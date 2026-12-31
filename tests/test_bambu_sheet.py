import pytest

from hardware_catalog import bambu_sheet
from hardware_catalog.bambu_sheet import Read, material_system, printer, rows


def pdf(table: list[list[str]]) -> bytes:
    """A one-page PDF with ``table`` drawn as a ruled grid, in ASCII."""
    across, down, width, height = 50, 750, 200, 20
    draw = []
    for at in range(len(table) + 1):
        draw.append(f"{across} {down - at * height} m {across + 2 * width} {down - at * height} l S")
    for column in range(3):
        draw.append(f"{across + column * width} {down} m {across + column * width} {down - len(table) * height} l S")
    for row, cells in enumerate(table):
        for column, cell in enumerate(cells):
            draw.append(f"BT /F 9 Tf {across + column * width + 4} {down - (row + 1) * height + 6} Td ({cell}) Tj ET")
    content = "\n".join(draw).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    starts = []
    for number, body in enumerate(objects, 1):
        starts.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table_at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % start for start in starts)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table_at)
    return bytes(out)


def test_the_rows_of_a_table_are_its_labels_and_values() -> None:
    assert rows(pdf([["Net Weight", "2.5 kg"], ["Heading", ""]])) == [("Net Weight", "2.5 kg")]


@pytest.mark.parametrize(
    ("label", "value", "field", "read"),
    [
        ("Build Volume (W*D*H)", "256*256*256 mm³", "volume", (256.0, 256.0, 256.0)),
        ("Max Nozzle Temperature", "350 ℃", "limits.max_nozzle_c", 350.0),
        ("Max Acceleration of Toolhead", "20,000 mm/s²", "limits.max_acceleration_mm_s2", 20000.0),
        ("Max Flow for Hotend (Standard Flow Hotend)", "40 mm³/s (Test)", "limits.max_flow_mm3_s", 40.0),
        ("Supported Nozzle Diameter", "0.2 mm, 0.4 mm", "specs.supported-nozzle-diameters", "0.2, 0.4"),
        ("Physical Dimensions", "392*406*478 mm³", "specs.dimensions", "392*406*478"),
        ("Max Power*", "1200 W@220 V", "specs.max-power", 1200.0),
        ("Door Sensor", "Supported", "capabilities.door-sensor", "stock"),
        ("Extruder Gear", "Hardened Steel", "specs.extruder-gear-material", "Hardened Steel"),
    ],
)
def test_a_printers_row_states_a_field(label: str, value: str, field: str, read: object) -> None:
    assert printer([(label, value)]) == {field: Read(read, f"{label} {value}")}  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("Build Volume (W*D*H)", "Single Nozzle Printing: 305*320*325 mm³ Dual Nozzle Printing: 300*320*325 mm³"),
        ("Physical Dimensions", "large"),
        ("Supported Nozzle Diameter", "several"),
        ("Max Speed of Toolhead", "fast"),
        ("Door Sensor", "Not Available"),
        ("BirdsEye Camera", "Optional; 3264*2448"),
        ("Voltage", "100-120 VAC"),
    ],
)
def test_a_row_that_does_not_plainly_state_a_field_is_left_alone(label: str, value: str) -> None:
    assert printer([(label, value)]) == {}


def test_the_first_row_of_a_field_is_the_one_read() -> None:
    found = printer([("Door Sensor", "Supported"), ("Door Sensor", "Built-in")])

    assert found["capabilities.door-sensor"].quote == "Door Sensor Supported"


def test_a_max_temperature_is_the_chambers_only_under_its_heating_row() -> None:
    chamber = printer([("Active Chamber Heating", "Supported"), ("Max Temperature", "65 °C")])

    assert chamber["limits.max_chamber_c"].value == 65.0
    assert printer([("Laser Power", "10 W"), ("Max Temperature", "65 °C")]) == {}


def test_a_material_systems_rows() -> None:
    found = material_system([("Highest Temperature", "85 °C"), ("Housing Material", "PC/PA"), ("Door Sensor", "Yes")])

    assert {field: read.value for field, read in found.items()} == {
        "drying.max_c": 85.0,
        "specs.housing-material": "PC/PA",
    }
    assert bambu_sheet.material_system([]) == {}
