"""Reviewing a pull request's values, without the network or GitHub."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from hardware_catalog import site_terms
from hardware_catalog.load import Catalog, load
from scripts import review
from scripts.check_access import Fetched, NotAsked, Reader
from scripts.review_sources import Library, rows_of

TERMS = [
    site_terms.Entry("maker.example", "/", "https://maker.example/t", "2026-12-31", "allowed", "n"),
    site_terms.Entry("shop.example", "/", "https://shop.example/t", "2026-12-31", "allowed", "n"),
    site_terms.Entry("no.example", "/", "https://no.example/t", "2026-12-31", "refused", "n", "never"),
]
PAGE = "https://maker.example/a"
NAME = "data/toolheads/maker/a-head.toml"
ASKED = f"## {review.GATHERED}\n\n- [x] by hand\n"


def entry(limit: int = 300, url: str = PAGE, grade: str = "official", extra: str = "") -> str:
    return f"""
id = "a-head"
brand = "maker"
name = "A head"
nozzle_interface = "v6"

[limits]
max_nozzle = {{ value = {limit}, unit = "degC" }}

[[sources]]
grade = "{grade}"
kind = "page"
publisher = "maker"
url = "{url}"
read = "2026-12-31"
fields = ["limits", "nozzle_interface"]
{extra}"""


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(root: Path, files: dict[str, str]) -> str:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "c")
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "a@example.com")
    git(tmp_path, "config", "user.name", "a")
    monkeypatch.chdir(tmp_path)
    return tmp_path


class Sites(Reader):
    def __init__(self, pages: dict[str, Any]) -> None:
        super().__init__(TERMS, pause=0)
        self.pages = pages
        self.asked: list[str] = []

    def fetch(self, url: str, redirects: int = 5) -> Fetched:
        self.asked.append(url)
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        status, kind, body = page
        return Fetched(url, status, {"content-type": kind}, body)


def html(*rows: str) -> tuple[int, str, bytes]:
    return 200, "text/html", "".join(f"<p>{row}</p>" for row in rows).encode()


def reviewed(
    base: str, head: str, pages: dict[str, Any], body: str | None = ASKED, catalog: Catalog | None = None
) -> review.Review:
    return review.review(base, head, catalog or load(Path.cwd()), Library(Sites(pages)), body)


def messages(result: review.Review) -> list[str]:
    return [finding.message for finding in result.findings]


def test_a_new_entry_has_each_value_looked_for(repository: Path) -> None:
    base = commit(repository, {})
    head = commit(repository, {NAME: entry(), "data/vocabulary/brands.toml": "", "data/toolheads/x": "", "a.md": "a"})

    result = reviewed(base, head, {PAGE: html("Max Nozzle Temperature: 300 °C")})

    assert (result.entries, result.values, result.matched) == (1, 2, 1)
    assert messages(result) == ["this kind of value is not read automatically"]
    assert review.failed(result, verified=False)
    assert not review.failed(result, verified=True)


def test_only_what_changed_is_looked_for(repository: Path) -> None:
    base = commit(repository, {NAME: entry()})
    head = commit(repository, {NAME: entry(limit=350)})

    result = reviewed(base, head, {PAGE: html("Max Nozzle Temperature: 300 °C")})

    assert (result.values, result.matched) == (1, 0)
    assert messages(result) == [f"differs from {PAGE}, which states 300 degC under such a label"]


@pytest.mark.parametrize(
    ("page", "message"),
    [
        (html("Colour: black"), f"not found in {PAGE}"),
        ((200, "image/png", b"png"), f"{PAGE}: an image, or a document with no text"),
        ((404, "text/html", b""), f"{PAGE}: not read: the site answered 404"),
        (NotAsked("its robots.txt disallows it"), f"{PAGE}: not read: its robots.txt disallows it"),
        ((200, "application/pdf", b"%PDF broken"), f"{PAGE}: not readable: "),
    ],
)
def test_what_is_not_found_or_read_is_left_to_a_person(repository: Path, page: Any, message: str) -> None:
    base = commit(repository, {})
    head = commit(repository, {NAME: entry()})

    result = reviewed(base, head, {PAGE: page})

    assert any(said.startswith(message) for said in messages(result)), messages(result)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (entry(url="https://no.example/a"), "a refused site, not read: compare https://no.example/a by hand"),
        (entry(url="https://unknown.example/a"), "site-terms.toml has no entry for its site"),
        (entry(grade="user-reported"), "user-reported: there is no document to read"),
    ],
)
def test_a_source_that_is_never_fetched(repository: Path, text: str, message: str) -> None:
    base = commit(repository, {})
    head = commit(repository, {NAME: text})
    sites = Sites({})

    result = review.review(base, head, load(repository), Library(sites), None)

    assert any(message in said for said in messages(result)), messages(result)
    assert sites.asked == []


def test_an_entry_the_schema_refuses_or_that_cannot_be_read(repository: Path) -> None:
    base = commit(repository, {})
    head = commit(
        repository,
        {
            NAME: 'id = "a-head"\n',
            "data/toolheads/maker/bad.toml": "=",
            "data/toolheads/maker/big.toml": "#" * (review.MOST_FILE + 1),
        },
    )

    result = reviewed(base, head, {}, body="no template here")

    assert result.entries == 3
    assert [f.level for f in result.findings] == ["unverified", "problem", "problem", "problem"]
    # A maintainer's label does not stand for a file that cannot be read, or an unanswered template.
    assert review.failed(result, verified=True)


def test_a_value_no_source_supports(repository: Path) -> None:
    base = commit(repository, {})
    head = commit(
        repository, {NAME: entry().replace('fields = ["limits", "nozzle_interface"]', 'fields = ["nozzle_interface"]')}
    )

    result = reviewed(base, head, {PAGE: html("x")})

    assert "no source supports it" in messages(result)


def test_a_digest_that_is_not_the_documents_and_a_host_new_for_the_maker(repository: Path) -> None:
    held = entry(url="https://maker.example/b").replace("a-head", "b-head")
    base = commit(repository, {"data/toolheads/maker/b-head.toml": held})
    url = "https://shop.example/a"
    catalog = load(repository)  # the base branch's, as CI has checked out
    head = commit(repository, {NAME: entry(url=url, extra=f'sha256 = "{"0" * 64}"\n')})

    result = reviewed(base, head, {url: html("Max Nozzle Temperature: 300 °C")}, catalog=catalog)

    assert f"{url} is not the document whose digest is recorded" in messages(result)
    assert "graded official, on a host new for maker: is shop.example theirs?" in messages(result)


def test_offline_nothing_is_fetched(repository: Path) -> None:
    base = commit(repository, {})
    head = commit(repository, {NAME: entry()})

    result = review.review(base, head, load(repository), None, None)

    assert messages(result) == ["nothing was fetched", "nothing was fetched"]


def test_the_report_escapes_what_a_contributor_wrote() -> None:
    result = review.Review(entries=1, values=200)
    result.note(review.PROBLEM, "a", "`@someone` <!-- verified x -->\nmore")
    for number in range(review.MOST_LISTED + 2):
        result.note(review.UNVERIFIED, f"file {number}", f"message {number}")
    for place in "abcdef":
        result.note(review.UNVERIFIED, place, "message 0")

    text = review.report(result, "a" * 40, verified=False)

    assert text.split("\n")[:2] == [review.MARKER, ""]
    assert "`'@someone' <!-- verified x --> more`" in text
    assert "and 3 more: run" in text
    assert "and 3 more: `message 0`" in text
    assert f"adds the label `{review.VERIFIED}`" in text
    said = review.report(result, "a" * 40, verified=True)
    assert said.split("\n")[1] == review.verified_line("a" * 40)
    assert "A maintainer verified" in said


class GitHub:
    """``gh`` as the review calls it, and ``git`` as it is."""

    def __init__(self, base: str, head: str, **pull: Any) -> None:
        self.pull: dict[str, Any] = {
            "base": {"sha": base},
            "head": {"sha": head},
            "user": {"type": "User"},
            "body": ASKED,
            "labels": [],
        } | pull
        self.comments: list[dict[str, Any]] = []
        self.done: list[tuple[str, str]] = []
        self.statuses: list[tuple[str, str, str]] = []

    def __call__(self, *command: str, stdin: str | None = None) -> str:
        if command[0] == "git":
            return review.run(*command, stdin=stdin)
        if "--paginate" in command:
            return json.dumps([self.comments])
        if "-X" not in command:
            return json.dumps(self.pull)
        method, path = command[3], command[4]
        if "/statuses/" in path:
            said = json.loads(stdin or "")
            assert said["context"] == review.STATUS
            assert len(said["description"]) <= 140
            self.statuses.append((path.rsplit("/", 1)[1], said["state"], said["description"]))
            return ""
        self.done.append((method, path))
        if method == "POST":
            self.comments.append({"id": 7, "body": json.loads(stdin or "")["body"], "user": {"login": BOT}})
        elif method == "PATCH":
            self.comments[0]["body"] = json.loads(stdin or "")["body"].replace("\n", "\r\n")
        return ""


BOT = "github-actions[bot]"
ARGS = ["--pr", "3", "--repository", "o/r", "--post"]


def labels(*names: str) -> list[dict[str, str]]:
    return [{"name": name} for name in names]


@pytest.fixture
def github(repository: Path, monkeypatch: pytest.MonkeyPatch) -> GitHub:
    base = commit(repository, {})
    head = commit(repository, {NAME: entry()})
    monkeypatch.setattr(review, "Reader", lambda terms: Sites({PAGE: html("Max Nozzle Temperature: 300 °C")}))
    monkeypatch.setattr(site_terms, "load", lambda: TERMS)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return GitHub(base, head)


def state(github: GitHub, *args: str) -> str:
    """Runs the review, which passes as a job, and gives the status it set on the head."""
    assert review.main([*ARGS, *args], run=github) == 0
    head, said, _ = github.statuses[-1]
    assert head == github.pull["head"]["sha"]
    return said


def test_the_label_verifies_the_commit_it_was_added_on(github: GitHub, repository: Path) -> None:
    assert state(github) == "pending"
    assert github.done == [("POST", "repos/o/r/issues/3/comments")]

    github.pull["labels"] = labels(review.VERIFIED)
    assert state(github, "--action", "labeled", "--label", review.VERIFIED) == "success"
    # A later event on the same commit still counts it.
    assert state(github, "--action", "edited") == "success"

    # New commits do not, even should the label still be there.
    github.pull["head"]["sha"] = commit(repository, {NAME: entry(limit=350)})
    assert state(github, "--action", "edited") == "pending"
    assert "1 unlike its source" in github.statuses[-1][2]
    github.done.clear()
    assert state(github, "--action", "synchronize") == "pending"
    assert github.done[0] == ("DELETE", f"repos/o/r/issues/3/labels/{review.VERIFIED}")


def test_a_label_added_before_the_review_saw_the_commit_does_not_count(github: GitHub) -> None:
    github.pull["labels"] = labels(review.VERIFIED)

    assert state(github, "--action", "labeled", "--label", "other") == "pending"


def test_a_pull_request_that_changes_no_entry_has_a_status_and_no_comment(github: GitHub) -> None:
    github.pull["head"]["sha"] = github.pull["base"]["sha"]

    assert state(github) == "success"
    assert github.done == []


def test_what_only_the_author_can_fix_fails_the_status(github: GitHub) -> None:
    github.pull |= {"body": "", "labels": labels(review.VERIFIED)}

    assert state(github, "--action", "labeled", "--label", review.VERIFIED) == "failure"


def test_a_value_unlike_its_source_is_listed_first() -> None:
    result = review.Review(entries=1, values=2)
    result.note(review.UNVERIFIED, "a", "not found")
    result.note(review.UNVERIFIED, "b", f"{review.DIFFERS}there")

    text = review.report(result, "a" * 40, verified=False)

    assert text.index(f"{review.DIFFERS}there") < text.index("not found")


def test_a_bots_pull_request_answers_no_template(github: GitHub, capsys: pytest.CaptureFixture[str]) -> None:
    github.pull |= {"user": {"type": "Bot"}, "body": None}

    review.main(ARGS, run=github)

    assert "tick how" not in capsys.readouterr().out


def test_the_command_reviews_a_branch_and_writes_the_summary(
    repository: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base = commit(repository, {})
    commit(repository, {NAME: entry()})
    summary = repository / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    assert review.main(["--base", base, "--offline"]) == 1

    assert summary.read_text() in capsys.readouterr().out
    assert "nothing was fetched" in summary.read_text()


def test_posting_needs_a_pull_request() -> None:
    with pytest.raises(SystemExit):
        review.main(["--post"])


def test_a_pdfs_rows_are_its_tables_and_its_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    class Page:
        def extract_text(self) -> str:
            return "Net  Weight 2 kg\n\n"

    class Document:
        pages = (Page(),)

        def __enter__(self) -> Document:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("pdfplumber.open", lambda _: Document())
    monkeypatch.setattr("hardware_catalog.bambu_sheet.rows", lambda _: [("Net Weight", "2 kg")])

    assert rows_of(b"%PDF", "") == [("Net Weight", "2 kg"), ("Net Weight 2 kg", "Net Weight 2 kg")]


def test_a_documents_rows_and_how_many_are_asked_for() -> None:
    assert rows_of(b"Weight: 2 kg", "text/html") == [("Weight", "2 kg"), ("Weight: 2 kg", "Weight: 2 kg")]
    assert rows_of(b"GIF89a", "image/gif") == []
    library = Library(Sites({PAGE: html("Weight: 2 kg")}), most=1)
    assert library.get(PAGE) is library.get(PAGE)
    assert "more than 1 documents" in library.get("https://maker.example/b").why
