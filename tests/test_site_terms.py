"""site-terms.toml: what each site's terms were found to say, which addresses an entry covers, and
which verdict stops a fetch."""

import sys
from pathlib import Path

import pytest

from hardware_catalog import site_terms
from hardware_catalog.site_terms import (
    ALLOWED,
    PERMISSION,
    REFUSED,
    UNCONSIDERED,
    Entry,
    covering,
    lines,
    load,
    main,
    place,
    refusal,
)

ROOT = Path(__file__).resolve().parents[1]
TERMS = "https://maker.test/terms"


def entry(host: str, verdict: str = REFUSED, path: str = "/") -> Entry:
    quoting = verdict in (REFUSED, UNCONSIDERED)
    return Entry(host, path, TERMS, "2026-12-30", verdict, "read", '"no scraping"' if quoting else None)


def written(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "site-terms.toml"
    path.write_text(text, encoding="utf-8")
    return path


def site(**given: str) -> str:
    fields = {"host": "maker.test", "terms": TERMS, "reviewed": "2026-12-30", "verdict": "allowed", "note": "read"}
    fields |= given
    return "[[site]]\n" + "".join(f"{key} = '{value}'\n" for key, value in fields.items() if value)


def test_each_verdict_is_read_with_what_it_must_say(tmp_path: Path) -> None:
    text = (
        site()
        + site(host="shop.test", verdict="permission", recorded="issue 12")
        + site(host="store.test", verdict="unconsidered", clause='12(i): "spider, crawl, or scrape"')
        + site(host="files.test", path="/bucket/", verdict="refused", clause='4.2: "no robots"')
    )
    assert load(written(tmp_path, text)) == [
        Entry("maker.test", "/", TERMS, "2026-12-30", ALLOWED, "read"),
        Entry("shop.test", "/", TERMS, "2026-12-30", PERMISSION, "read", recorded="issue 12"),
        Entry("store.test", "/", TERMS, "2026-12-30", UNCONSIDERED, "read", clause='12(i): "spider, crawl, or scrape"'),
        Entry("files.test", "/bucket/", TERMS, "2026-12-30", REFUSED, "read", clause='4.2: "no robots"'),
    ]


def test_no_file_is_no_entries(tmp_path: Path) -> None:
    assert load(tmp_path / "site-terms.toml") == []


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("[[site]\n", "site-terms.toml: "),
        ("[[page]]\n", "expected [[site]] entries"),
        ("site = 'maker.test'\n", "expected [[site]] entries"),
        (site(host=""), "site 1: expected host"),
        (site() + site(host="b.test", reviewed=""), "site 2: expected reviewed"),
        (site(colour="red"), "site 1: unknown colour"),
        (site(note=" padded "), "site 1: expected nonblank note"),
        ("[[site]]\nhost = 7\n", "site 1: expected nonblank host"),
        (site(host="https://maker.test"), "expected host as a bare name"),
        (site(host="Maker.test"), "expected host as a bare name"),
        (site(host="."), "expected host as a bare name"),
        (site(path="bucket/"), 'expected path to begin with "/"'),
        (site(terms="http://maker.test/terms"), "expected terms as an https:// address"),
        (site(reviewed="last week"), "expected reviewed as a date"),
        (site(verdict="fine"), "expected verdict as one of allowed, permission, unconsidered, refused"),
        (site(verdict="refused"), "expected clause for unconsidered and refused"),
        (site(verdict="unconsidered"), "expected clause for unconsidered and refused"),
        (site(clause="4.2"), "expected clause for unconsidered and refused, and only then"),
        (site(verdict="permission"), "expected recorded for permission"),
        (site(recorded="issue 12"), "expected recorded for permission, and only then"),
        (site() + site(), "more than one entry for maker.test/"),
    ],
)
def test_an_entry_that_does_not_say_what_it_must_is_refused(tmp_path: Path, text: str, error: str) -> None:
    with pytest.raises(ValueError, match=r"site-terms\.toml") as refused:
        load(written(tmp_path, text))
    assert error in str(refused.value)


def test_an_entry_covers_its_host_and_every_host_under_it() -> None:
    entries = [entry("maker.test")]
    assert covering("https://maker.test/a", entries) == entries[0]
    assert covering("https://wiki.maker.test/a", entries) == entries[0]
    assert covering("https://notmaker.test/a", entries) is None
    assert covering("not an address", entries) is None
    assert covering("https://[bad/a", entries) is None


def test_the_longer_host_then_the_longer_path_decides() -> None:
    whole, store, bucket = entry("maker.test"), entry("store.maker.test", ALLOWED), entry("maker.test", ALLOWED, "/b/")
    entries = [whole, store, bucket]
    assert covering("https://store.maker.test/a", entries) == store
    assert covering("https://maker.test/b/file.pdf", entries) == bucket
    assert covering("https://maker.test/c", entries) == whole


def test_a_place_is_a_host_and_a_path() -> None:
    assert place("https://Maker.test./") == ("maker.test", "/")
    assert place("https://maker.test") == ("maker.test", "/")


def test_only_a_refusal_stops_a_fetch() -> None:
    entries = [entry("no.test"), entry("stock.test", UNCONSIDERED), entry("yes.test", ALLOWED)]
    assert refusal("https://www.no.test/specs", entries) == site_terms.REFUSAL
    assert refusal("https://www.stock.test/specs", entries) is None
    assert refusal("https://www.yes.test/specs", entries) is None
    assert refusal("https://unreviewed.test/specs", entries) is None


def test_sites_are_listed_with_the_ones_that_stop_a_fetch_first() -> None:
    entries = [entry("yes.test", ALLOWED), entry("stock.test", UNCONSIDERED), entry("no.test", path="/files/")]
    assert lines(entries) == [
        "refused: no.test/files; reviewed 2026-12-30",
        "unconsidered: stock.test; reviewed 2026-12-30",
        "allowed: yes.test; reviewed 2026-12-30",
        "3 sites reviewed in site-terms.toml, 1 of them refused",
    ]


def test_the_repositorys_own_file_quotes_a_clause_for_each_verdict_that_rests_on_one() -> None:
    entries = load(ROOT / "site-terms.toml")
    assert entries
    assert all(each.clause and '"' in each.clause for each in entries if each.verdict in (REFUSED, UNCONSIDERED))
    assert refusal("https://wiki.elegoo.com/en/home", entries) == site_terms.REFUSAL
    assert refusal("https://wiki.qidi3d.com/en/home", entries) is None
    # A wiki that refuses in its own words, on a site whose terms do not.
    assert refusal("https://wiki.bambulab.com/en/home", entries) == site_terms.REFUSAL
    assert refusal("https://bambulab.com/en/x1", entries) is None
    assert refusal("https://us.store.bambulab.com/products/x1-carbon", entries) is None


def test_the_command_lists_the_working_directorys_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    written(tmp_path, site(verdict="refused", clause='"no robots"'))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["hardware-terms"])

    main()

    assert capsys.readouterr().out.splitlines()[-1] == "1 sites reviewed in site-terms.toml, 1 of them refused"


def test_the_command_fails_on_a_file_that_is_wrong(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    written(tmp_path, site(verdict="fine"))
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit, match="expected verdict"):
        main()


@pytest.mark.parametrize(
    ("url", "refused"),
    [
        ("https://storage.googleapis.com/prusa3d-content-prod-14e8-wordpress-prusament-prod/sheet.pdf", True),
        ("https://s3.us-west-2.amazonaws.com/snapmaker.com/download/manual/sheet.pdf", True),
        ("https://cdn.shopify.com/s/files/1/0685/7578/9245/files/sheet.pdf", True),
        ("https://cdn.shopify.com/s/files/1/1619/4791/files/image.jpg", False),
        ("https://store.bblcdn.com/s7/default/sheet.pdf", False),
        ("https://store.bblcdn.eu/s8/default/sheet.pdf", False),
    ],
)
def test_a_sites_files_on_another_host_carry_its_verdict(url: str, refused: bool) -> None:
    entries = load()

    assert covering(url, entries) is not None
    assert (refusal(url, entries) is not None) is refused
