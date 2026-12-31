import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from hardware_catalog import publish as publishing
from hardware_catalog.load import KINDS
from hardware_catalog.publish import main, publish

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


def read(path: Path) -> Any:
    return json.loads(path.read_text())


def tree(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes() for path in sorted(directory.rglob("*")) if path.is_file()
    }


def test_a_release_holds_an_index_for_each_kind_and_what_reads_them(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    described = publish(catalog, out, VERSION, REVISION)

    written = tree(out)
    schemas = {f"schema/{path.name}" for path in (ROOT / "schema").glob("*.schema.json")}
    assert set(written) == {
        *(f"{kind}.json" for kind in KINDS),
        *schemas,
        "vocabularies.json",
        "credits.json",
        "LICENSE",
        "manifest.json",
    }
    assert read(out / "manifest.json") == described
    assert described["catalog"] == "hardware"
    assert described["format"] == publishing.FORMAT
    assert described["version"] == VERSION
    assert described["revision"] == REVISION
    assert described["kinds"]["printers"] == {
        "file": "printers.json",
        "schema": "schema/printer.schema.json",
        "schema_version": 1,
        "entries": 3,
    }


def test_the_manifest_gives_every_other_file_its_size_and_digest(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    described = publish(catalog, out, VERSION, REVISION)

    written = tree(out)
    del written["manifest.json"]
    assert described["files"] == {
        name: {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        for name, content in written.items()
    }


def test_an_index_lists_entries_by_id_with_each_value_graded(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    printers = read(out / "printers.json")
    assert printers["kind"] == "printer"
    assert printers["schema_version"] == 1
    ids = [entry["id"] for entry in printers["entries"]]
    assert ids == sorted(ids)
    assert len(ids) == 3

    [nozzle] = read(out / "nozzles.json")["entries"]
    assert nozzle["id"] == "example-nozzle"
    assert nozzle["grades"]["interface"] == "quoted"
    assert nozzle["sources"][0]["read"] == "2026-12-30"


def test_vocabularies_are_published_by_name(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    vocabularies = read(out / "vocabularies.json")
    assert "stainless-steel" in vocabularies["nozzle-materials"]
    assert set(vocabularies) >= {"surfaces", "plate-formats", "nozzle-interfaces", "hotend-mounts"}


def test_credits_name_each_source_once(catalog: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    publish(catalog, out, VERSION, REVISION)

    named = read(out / "credits.json")
    assert {"publisher": "example", "url": "https://example.com/example/specs.pdf"} in named
    assert named == sorted(named, key=lambda credit: (credit["publisher"], credit["url"]))
    assert len({(credit["publisher"], credit["url"]) for credit in named}) == len(named)


def test_the_same_catalog_writes_the_same_bytes(catalog: Path, tmp_path: Path) -> None:
    publish(catalog, tmp_path / "one", VERSION, REVISION)
    publish(catalog, tmp_path / "two", VERSION, REVISION)

    assert tree(tmp_path / "one") == tree(tmp_path / "two")


def test_the_repository_publishes(tmp_path: Path) -> None:
    described = publish(ROOT, tmp_path / "out", VERSION, REVISION)

    printers = read(tmp_path / "out" / "printers.json")["entries"]
    assert described["kinds"]["printers"]["entries"] == len(printers)
    assert all(entry["grades"] for entry in printers)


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

    count = len(tree(tmp_path / "out"))
    assert capsys.readouterr().out == f"{VERSION}: 11 entries in {count} files\n"


def test_the_command_publishes_the_working_directory(
    catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(catalog)
    monkeypatch.setattr(sys, "argv", ["hardware-publish", str(tmp_path / "out"), VERSION, REVISION])

    main()

    assert capsys.readouterr().out.startswith(f"{VERSION}: 11 entries")


def test_the_command_fails_on_a_refusal(catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["hardware-publish", str(tmp_path / "out"), "latest", REVISION, str(catalog)])

    with pytest.raises(SystemExit, match="expected a version"):
        main()


def test_the_command_says_how_it_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["hardware-publish"])

    with pytest.raises(SystemExit, match="usage: hardware-publish"):
        main()
