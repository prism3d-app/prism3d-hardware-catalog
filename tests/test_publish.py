import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from hardware_catalog.publish import CATALOG, SCHEMA, main, publish

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "catalog"
VERSION = "2026.12.1"
REVISION = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def catalog(tmp_path: Path) -> Path:
    root = tmp_path / "catalog"
    shutil.copytree(FIXTURE, root)
    shutil.copy(ROOT / "LICENSE", root / "LICENSE")
    return root


def tree(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes() for path in sorted(directory.rglob("*")) if path.is_file()
    }


def rows(out: Path, sql: str) -> list[Any]:
    """The rows of a query on a release's catalog.sqlite."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(gzip.decompress((out / CATALOG).read_bytes()))
        return db.execute(sql).fetchall()


def test_a_release_is_the_catalog_and_its_manifest(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    described = publish(catalog, out, VERSION, REVISION)

    written = tree(out)
    assert set(written) == {CATALOG, "manifest.json"}
    assert json.loads(written["manifest.json"]) == described
    assert described["catalog"] == "hardware"
    assert described["version"] == VERSION
    assert described["revision"] == REVISION
    assert described["license"] == "MIT"
    assert described["kinds"]["printers"] == 3
    assert described["files"] == {CATALOG: hashlib.sha256(written[CATALOG]).hexdigest()}


def test_the_manifest_credits_each_maker_a_value_rests_on(catalog: Path, tmp_path: Path) -> None:
    described = publish(catalog, tmp_path / "out", VERSION, REVISION)

    ids = [source["id"] for source in described["sources"]]
    assert ids == sorted(set(ids))
    assert "example" in ids
    assert all(source["name"] in source["credit"] for source in described["sources"])


def test_the_catalog_has_exactly_the_published_schema(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    found = [sql for (sql,) in rows(out, "select sql from sqlite_master where sql is not null order by rowid")]
    assert [" ".join(sql.split()) + ";" for sql in found] == [" ".join(sql.split()) for sql in SCHEMA]
    assert all(
        name == "hardware" or name.startswith("hardware_")
        for (name,) in rows(out, "select tbl_name from sqlite_master")
    )


def test_every_entry_is_a_row(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    ids = [identity for (identity,) in rows(out, "select id from hardware")]
    assert ids == sorted(ids)
    assert len(ids) == 12
    assert rows(out, "select count(*) from hardware where kind = 'printer'") == [(3,)]
    assert rows(out, "select kind, brand_id, discontinued from hardware where id = 'example-nozzle'") == [
        ("nozzle", "example", 0)
    ]


def values(out: Path, identity: str, field: str, variant: str = "") -> list[Any]:
    return rows(
        out,
        "select item, number, number_max, unit, text from hardware_values"
        f" where hardware_id = '{identity}' and variant = '{variant}' and field = '{field}' order by item",
    )


def test_every_value_is_a_row_in_one_unit_for_its_quantity(catalog: Path, tmp_path: Path) -> None:
    path = catalog / "data/printers/example/example-two.toml"
    text = path.read_text().replace('value = 12.5, unit = "kg"', 'value = 12500, unit = "g", conditions = "empty"')
    path.write_text(text)
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    assert values(out, "example-two", "specs.weight") == [(0, 12500.0, None, "g", None)]
    assert rows(out, "select conditions from hardware_values where field = 'specs.weight' and conditions > ''") == [
        ("empty",)
    ]
    assert values(out, "example-two", "motion") == [(0, None, None, None, "corexy")]
    assert values(out, "example-two", "tools.positions") == [(0, 2.0, None, None, None)]
    assert values(out, "example-two", "volume.outline.polygon.x") == [
        (item, x, None, "mm", None) for item, x in enumerate([0.0, 200.0, 200.0, 0.0])
    ]
    # Stated to have none.
    assert values(out, "example-two", "volume.keep_outs") == [(0, None, None, "mm", None)]
    assert values(out, "example-feeder", "spool.diameter") == [(0, None, 200.0, "mm", None)]
    assert values(out, "other-hotend", "heater.voltages") == [(0, 12.0, None, "V", None), (1, 24.0, None, "V", None)]
    assert values(out, "example-nozzle", "variants.diameter") == [
        (0, 0.4, None, "mm", None),
        (1, 0.8, None, "mm", None),
    ]
    assert values(out, "open-cube", "volume.height", "350") == [(0, 330.0, None, "mm", None)]
    assert values(out, "example-two", "links.url") == [(0, None, None, None, "https://example.com/store/example-two")]
    # A release says nothing of how an entry states a number.
    assert {unit for (unit,) in rows(out, "select unit from hardware_values")} <= {
        None,
        "mm",
        "degC",
        "g",
        "W",
        "V",
        "mm3/s",
    }


def test_several_polygons_are_numbered(catalog: Path, tmp_path: Path) -> None:
    path = catalog / "data/printers/example/example-two.toml"
    text = path.read_text().replace("keep_outs = { value = [],", "keep_outs = { value = [[[0, 0], [9, 0], [9, 9]]],")
    path.write_text(text)
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    assert values(out, "example-two", "volume.keep_outs.0.y") == [
        (item, y, None, "mm", None) for item, y in enumerate([0.0, 0.0, 9.0])
    ]


def test_every_value_names_its_sources_and_who_says_so(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    found = rows(
        out,
        "select grade, publisher, note from hardware_value_sources join hardware_sources using (source_id)"
        " where hardware_id = 'example-two' and field = 'specs.weight'",
    )
    assert found == [("user-reported", None, "Weighed by an owner.")]
    # Links, aliases and other names for a thing are not facts about it; the rest is sourced.
    unsourced = rows(
        out,
        "select distinct field from hardware_values v where not exists (select 1 from hardware_value_sources s"
        " where (s.hardware_id, s.variant, s.field, s.item) = (v.hardware_id, v.variant, v.field, v.item))",
    )
    assert all(field.startswith(("links.", "aliases.")) for (field,) in unsourced)


def test_what_a_part_fits_is_a_row_for_each_printer_and_size(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    fits = rows(out, "select hardware_id, variant, printer_id, level from hardware_fit")
    assert ("other-hotend", "", "open-cube") in [fit[:3] for fit in fits]
    assert {variant for part, variant, _, _ in fits if part == "other-sizes"} <= {"200", "350"}
    assert any(part == "other-sizes" and variant for part, variant, _, _ in fits)
    printers = {identity for (identity,) in rows(out, "select id from hardware where kind = 'printer'")}
    assert {printer for _, _, printer, _ in fits} <= printers


def test_advice_is_a_row_for_each_filament_type(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    assert rows(out, "select side, suitability from hardware_guidance where hardware_id = 'example-feeder'") == [
        ("", "not-recommended")
    ]
    sides = rows(out, "select distinct side from hardware_guidance where hardware_id = 'example-textured'")
    assert sides
    assert {side for (side,) in sides} <= {"a", "b"}


def test_an_id_an_entry_had_before_still_finds_it(catalog: Path, tmp_path: Path) -> None:
    path = catalog / "data/nozzles/example/example-nozzle.toml"
    path.write_text(
        path.read_text().replace('id = "example-nozzle"', 'id = "example-nozzle"\nmoved_from = ["old-nozzle"]')
    )
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    assert rows(out, "select * from hardware_aliases") == [("old-nozzle", "example-nozzle")]


def test_an_id_names_one_entry_whatever_its_kind(catalog: Path, tmp_path: Path) -> None:
    path = catalog / "data/nozzles/example/example-nozzle.toml"
    path.write_text(path.read_text().replace('id = "example-nozzle"', 'id = "example-drive"'))

    with pytest.raises(ValueError, match="problems"):
        publish(catalog, tmp_path / "out", VERSION, REVISION)


def test_vocabularies_are_published_as_terms(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    [(name, term)] = rows(
        out, "select name, term from hardware_terms where vocabulary = 'nozzle-materials' and id = 'stainless-steel'"
    )
    assert json.loads(term)["name"] == name
    named = {vocabulary for (vocabulary,) in rows(out, "select distinct vocabulary from hardware_terms")}
    assert named >= {"brands", "surfaces", "plate-formats", "nozzle-interfaces", "hotend-mounts"}


def test_the_same_catalog_writes_the_same_bytes(catalog: Path, tmp_path: Path) -> None:
    publish(catalog, tmp_path / "one", VERSION, REVISION)
    publish(catalog, tmp_path / "two", VERSION, REVISION)

    assert tree(tmp_path / "one") == tree(tmp_path / "two")


def test_the_repository_publishes(tmp_path: Path) -> None:
    out = tmp_path / "out"
    described = publish(ROOT, out, VERSION, REVISION)

    assert rows(out, "select count(*) from hardware") == [(sum(described["kinds"].values()),)]
    graded = {grade for (grade,) in rows(out, "select distinct grade from hardware_value_sources")}
    assert "official" in graded
    assert graded <= {"official", "third-party", "user-reported"}


def test_a_catalog_with_a_problem_is_not_published(catalog: Path, tmp_path: Path) -> None:
    path = catalog / "data/nozzles/example/example-nozzle.toml"
    path.write_text(path.read_text().replace('interface = "example-quick"', 'interface = "no-such"'))

    with pytest.raises(ValueError, match="1 problems"):
        publish(catalog, tmp_path / "out", VERSION, REVISION)
    assert not (tmp_path / "out").exists()


def test_a_directory_that_holds_something_is_left_alone(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "kept").write_text("kept")

    with pytest.raises(ValueError, match="is not empty"):
        publish(catalog, out, VERSION, REVISION)
    assert tree(out) == {"kept": b"kept"}


def test_an_empty_directory_is_written_into(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()

    publish(catalog, out, VERSION, REVISION)
    assert (out / "manifest.json").is_file()


@pytest.mark.parametrize(
    ("version", "revision", "expected"),
    [
        ("latest", REVISION, "expected a version"),
        ("2026.12.", REVISION, "expected a version"),
        (VERSION, "main", "expected a revision"),
        (VERSION, REVISION[:7], "expected a revision"),
    ],
)
def test_a_release_names_a_numbered_version_and_a_full_commit(
    catalog: Path, tmp_path: Path, version: str, revision: str, expected: str
) -> None:
    with pytest.raises(ValueError, match=expected):
        publish(catalog, tmp_path / "out", version, revision)


def test_half_a_release_is_removed(catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    written = Path.write_bytes

    def fails_on_the_manifest(path: Path, data: bytes) -> int:
        if path.name == "manifest.json":
            raise OSError("no space left")
        return written(path, data)

    monkeypatch.setattr(Path, "write_bytes", fails_on_the_manifest)

    with pytest.raises(OSError, match="no space left"):
        publish(catalog, tmp_path / "out", VERSION, REVISION)
    assert not (tmp_path / "out").exists()


def test_the_command_publishes_and_says_what_it_wrote(
    catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["hardware-publish", str(tmp_path / "out"), VERSION, REVISION, str(catalog)])

    main()

    assert capsys.readouterr().out == f"{VERSION}: 12 entries in {CATALOG}\n"


def test_the_command_publishes_the_working_directory(
    catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(catalog)
    monkeypatch.setattr(sys, "argv", ["hardware-publish", str(tmp_path / "out"), VERSION, REVISION])

    main()

    assert capsys.readouterr().out.startswith(f"{VERSION}: 12 entries")


def test_the_command_fails_on_a_refusal(catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["hardware-publish", str(tmp_path / "out"), "latest", REVISION, str(catalog)])

    with pytest.raises(SystemExit, match="expected a version"):
        main()


def test_the_command_says_how_it_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["hardware-publish"])

    with pytest.raises(SystemExit, match="usage: hardware-publish"):
        main()


def test_a_flow_rate_is_published_in_the_tables_there_are(catalog: Path, tmp_path: Path) -> None:
    path = catalog / "data/nozzles/example/example-nozzle.toml"
    rate = 'diameter = { value = 0.4, unit = "mm" }, type_id = "pla", rate = { value = 16, unit = "mm3/s" }'
    text = path.read_text().replace('fields = ["interface",', 'fields = ["flow_rates", "interface",')
    path.write_text(text.replace("abrasive_rated = true\n", f"abrasive_rated = true\nflow_rates = [{{ {rate} }}]\n"))
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    said = rows(
        out,
        "select field, item, number, unit, text from hardware_values "
        "where hardware_id = 'example-nozzle' and field like 'flow_rates.%' order by field",
    )

    assert said == [
        ("flow_rates.diameter", 0, 0.4, "mm", None),
        ("flow_rates.rate", 0, 16.0, "mm3/s", None),
        ("flow_rates.type_id", 0, None, None, "pla"),
    ]
