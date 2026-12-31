import hashlib
import sys
import urllib.request
from pathlib import Path

import pytest

from hardware_catalog import site_terms
from hardware_catalog.load import Catalog, load
from scripts import recheck_sources
from scripts.check_access import Reader
from scripts.recheck_sources import cited, main, recheck, state
from tests.test_check_access import Answer, reader

URL = "https://example.com/a.pdf"
DIGEST = hashlib.sha256(b"sheet").hexdigest()


def catalog(*sources: dict[str, str]) -> Catalog:
    return Catalog(Path(), {"nozzles": {Path("a.toml"): {"id": "a", "sources": list(sources)}}})


def test_each_address_is_listed_once_with_its_digests_and_entries() -> None:
    found = cited(catalog({"url": URL, "sha256": DIGEST}, {"url": URL}, {"note": "an owner's report"}))

    assert found == {URL: ({DIGEST}, {"a"})}


@pytest.mark.parametrize(
    ("answer", "digests", "expected"),
    [
        (Answer(200, b"sheet"), {DIGEST}, "unchanged"),
        (Answer(200, b"other"), {DIGEST}, "changed"),
        (Answer(200, b"sheet"), set(), "read, no digest"),
        (Answer(403), {DIGEST}, "not read: answered 403"),
        (Answer(200, cf_mitigated="challenge"), set(), "not read: answered 200, challenged"),
    ],
)
def test_a_document_is_compared_with_what_was_read(answer: Answer, digests: set[str], expected: str) -> None:
    assert state(reader({URL: answer}), URL, digests) == expected


def test_an_address_not_to_be_fetched_is_reported() -> None:
    assert state(reader({}), "https://wiki.bambulab.com/a", set()) == f"not asked: {site_terms.REFUSAL}"


def test_a_network_failure_is_reported() -> None:
    def fails(request: urllib.request.Request) -> Answer:
        raise OSError("no route")

    assert state(Reader([], fails, pause=0), URL, set()) == "not read: no route"


@pytest.mark.parametrize(("body", "well"), [(b"sheet", True), (b"other", False)])
def test_the_table_says_whether_all_is_as_read(body: bytes, well: bool, capsys: pytest.CaptureFixture[str]) -> None:
    assert recheck(reader({URL: Answer(200, body)}), catalog({"url": URL, "sha256": DIGEST})) is well
    assert f"| a | {URL} |" in capsys.readouterr().out


def test_the_command_reads_the_catalog_it_is_given(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "argv", ["recheck_sources", str(tmp_path)])
    assert main() == 0
    monkeypatch.setattr(sys, "argv", ["recheck_sources"])
    monkeypatch.setattr(recheck_sources, "load", lambda root: load(tmp_path))
    assert main() == 0
