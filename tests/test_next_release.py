import datetime
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import next_release
from scripts.next_release import FormatChanged, following, last_release, main, next_tag

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "catalog"
TODAY = datetime.date(2026, 12, 30)
KEPT = [next_release.SCHEMA, next_release.PUBLISH, next_release.TABLES, "data/vocabulary"]
NOZZLE = "data/nozzles/example/example-nozzle.toml"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def commit(repo: Path, tag: str | None = None) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "change")
    if tag:
        git(repo, "tag", tag)


def edit(repo: Path, file: str, old: str, new: str) -> None:
    path = repo / file
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with this one's schemas, workflow, writer and vocabularies, and no entry."""
    for kept in KEPT:
        source = ROOT / kept
        target = tmp_path / kept
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target) if source.is_dir() else shutil.copy(source, target)
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "commit.gpgsign", "false")
    git(tmp_path, "config", "tag.gpgsign", "false")
    commit(tmp_path)
    return tmp_path


def add_nozzle(repo: Path) -> None:
    target = repo / NOZZLE
    target.parent.mkdir(parents=True)
    shutil.copy(FIXTURE / NOZZLE, target)


def test_the_last_release_is_the_newest_version_not_the_last_listed() -> None:
    tags = ["catalog-2026.12.9", "catalog-2026.12.10", "catalog-2026.9.30", "v1", "catalog-latest"]
    assert last_release(tags) == "catalog-2026.12.10"
    assert last_release(["v1"]) is None


@pytest.mark.parametrize(
    ("last", "expected"),
    [
        (None, "catalog-2026.12.0"),
        ("catalog-2026.11.4", "catalog-2026.12.0"),
        ("catalog-2026.12.0", "catalog-2026.12.1"),
        ("catalog-2027.1.2", "catalog-2027.1.3"),
    ],
)
def test_a_tag_follows_the_last_and_never_goes_back(last: str | None, expected: str) -> None:
    assert following(last, TODAY) == expected


def test_nothing_is_released_before_the_catalog_has_an_entry(repo: Path) -> None:
    assert next_tag(repo, TODAY) is None


def test_the_first_entry_is_due_the_first_release(repo: Path) -> None:
    add_nozzle(repo)
    commit(repo)

    assert next_tag(repo, TODAY) == "catalog-2026.12.0"


def test_a_release_with_nothing_new_since_is_not_repeated(repo: Path) -> None:
    add_nozzle(repo)
    commit(repo, "catalog-2026.12.0")
    (repo / "README.md").write_text("words")
    commit(repo)

    assert next_tag(repo, TODAY) is None


def test_a_changed_entry_is_due_the_next_release(repo: Path) -> None:
    add_nozzle(repo)
    commit(repo, "catalog-2026.12.0")
    edit(repo, NOZZLE, 'name = "Example Nozzle"', 'name = "Example Nozzle 2"')
    commit(repo)

    assert next_tag(repo, TODAY) == "catalog-2026.12.1"


def test_a_schema_changed_within_its_version_is_released(repo: Path) -> None:
    commit(repo, "catalog-2026.12.0")
    edit(repo, "schema/nozzle.schema.json", '"title": "Nozzle"', '"title": "A nozzle"')
    commit(repo)

    assert next_tag(repo, TODAY) == "catalog-2026.12.1"


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        ("schema/nozzle.schema.json", '"x-version": 1', '"x-version": 2'),
        (next_release.PUBLISH, "hardware-catalog.v1", "hardware-catalog.v2"),
        (next_release.TABLES, "condition text,", "condition text, positions text,"),
    ],
)
def test_a_changed_format_is_not_released_by_itself(repo: Path, file: str, old: str, new: str) -> None:
    commit(repo, "catalog-2026.12.0")
    edit(repo, file, old, new)
    # Changed tables or a changed artifact type is only noticed once there is something to release.
    edit(repo, "schema/plate.schema.json", '"title": "Plate"', '"title": "A plate"')
    commit(repo)

    with pytest.raises(FormatChanged, match=r"changed since catalog-2026\.12\.0"):
        next_tag(repo, TODAY)


def test_the_command_prints_the_tag_for_the_workflow(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_nozzle(repo)
    commit(repo)
    monkeypatch.chdir(repo)

    assert main() == 0
    assert capsys.readouterr().out.startswith("tag=catalog-")


def test_the_command_prints_no_tag_when_nothing_is_due(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo)

    assert main() == 0
    said = capsys.readouterr()
    assert said.out == ""
    assert "nothing to release" in said.err


def test_the_command_fails_when_the_format_changed(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, "catalog-2026.12.0")
    edit(repo, "schema/nozzle.schema.json", '"x-version": 1', '"x-version": 2')
    commit(repo)
    monkeypatch.chdir(repo)

    assert main() == 1
    said = capsys.readouterr()
    assert said.out == ""
    assert "::error::" in said.err
