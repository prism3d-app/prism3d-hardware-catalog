import contextlib
import hashlib
import io
import json
import ssl
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

import pdfplumber
import pytest

from hardware_catalog import site_terms
from scripts import review, review_model, review_sources
from scripts.check_access import Fetched, NotAsked, Reader
from scripts.review_sources import Document, Library, plain, text_of, together, tokens

TERMS = [
    site_terms.Entry("maker.example", "/", "https://maker.example/t", "2026-12-31", "allowed", "n"),
    site_terms.Entry("no.example", "/", "https://no.example/t", "2026-12-31", "refused", "n", "never"),
]

ENTRY = """
id = "a-nozzle"
brand = "maker"
name = "A nozzle"
[limits]
max_nozzle_c = 300
[[sources]]
grade = "quoted"
url = "https://maker.example/a"
[sources.quotes]
"limits.max_nozzle_c" = "Max temperature 300 C"
"""


def repository(root: Path, files: dict[str, str]) -> tuple[str, str]:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "a@example.com")
    git("config", "user.name", "a")
    git("commit", "-q", "--allow-empty", "-m", "base")
    base = git("rev-parse", "HEAD")
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git("add", "-A")
    git("commit", "-q", "-m", "head")
    return base, git("rev-parse", "HEAD")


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


def test_changed_reads_entries_and_nothing_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base, head = repository(
        tmp_path,
        {
            "data/nozzles/maker/a.toml": ENTRY,
            "data/nozzles/maker/bad.toml": "=",
            "data/nozzles/maker/big.toml": "#" * (review.MOST_FILE + 1),
            "data/vocabulary/brands.toml": "",
            "data/other/x.toml": "",
            "README.md": "x",
        },
    )
    monkeypatch.chdir(tmp_path)
    found = dict(review.changed(base, head))
    assert sorted(found) == [f"data/nozzles/maker/{n}.toml" for n in ("a", "bad", "big")]
    assert found["data/nozzles/maker/bad.toml"] is None
    assert found["data/nozzles/maker/big.toml"] is None
    library = Library(Sites({"https://maker.example/a": (200, "text/html", b"Max temperature <b>300</b> C")}))
    count, findings = review.review(base, head, TERMS, library, "no template here")
    assert count == 3
    assert [f.level for f in findings] == [review.PROBLEM] * 3
    assert "tick how the values" in findings[-1].message


def test_offline_checks() -> None:
    entry = {
        "limits": {"max_nozzle_c": 400, "max_acceleration_mm_s2": 10000},
        "specs": {"weight": {"value": 0.052, "unit": "kg"}, "speed": {"value": 1.0}},
        "variants": [{"diameter_um": 400, "abrasive": True, "none": 0}],
        "tools": {"positions": 2},
        "sides": {"b": {"bed_c": 60}},
        "sources": [
            {
                "grade": "quoted",
                "url": "https://maker.example/a",
                "quotes": {
                    "limits.max_nozzle_c": "Hot ... very hot",
                    "limits.max_acceleration_mm_s2": "10 m/s²",
                    "specs.weight": "52 g",
                    "variants": "0,4 mm",
                    "tools": "Dual nozzle",
                    "sides.b": "Double-sided",
                    "a": "same",
                    "b": "same",
                    "c": "same",
                },
            },
            {"grade": "quoted", "url": "https://no.example/a", "quotes": {"d": "this; that"}},
            {"grade": "linked", "url": "https://unread.example/a"},
        ],
    }
    said = [(f.level, f.message) for f in review.offline("e", entry, TERMS)]
    assert [level for level, _ in said].count(review.PROBLEM) == 1
    text = "\n".join(message for _, message in said)
    for part in (
        "ellipsis",
        "400 is not in",
        "join separate text",
        "unrelated fields",
        "no entry for",
        "a refused site",
    ):
        assert part in text
    assert "0.052" not in text
    assert "10000" not in text
    assert "60 is not" not in text
    assert list(review.offline("e", {"sources": "no"}, TERMS)) == []


def test_online_finds_quotes() -> None:
    pdf = lambda body: "Drying\nMode yes\nHighest Temperature 85 C"  # noqa: E731
    sites = Sites(
        {
            "https://maker.example/a": (200, "application/pdf", b"%PDF"),
            "https://maker.example/img": (200, "image/png", b"png"),
            "https://maker.example/gone": (404, "text/html", b""),
            "https://maker.example/no": NotAsked("robots"),
        }
    )
    quotes = {"whole": "Highest  Temperature 85 C", "apart": "Drying Highest Temperature 85 C", "not": "Cold 5 C"}
    sources: list[Any] = [{"grade": "quoted", "url": "https://maker.example/a", "quotes": quotes, "sha256": "0"}]
    for name in ("img", "gone", "no"):
        sources.append({"grade": "quoted", "url": f"https://maker.example/{name}", "quotes": {name: "x"}})
    sources.append({"grade": "quoted", "url": "https://no.example/a", "quotes": {"r": "x"}})
    sources.append({"grade": "quoted", "url": "https://unread.example/a", "quotes": {"u": "x"}})
    found = list(review.online("e", {"sources": sources}, Library(sites, pdf)))
    text = "\n".join(f"{f.level} {f.where}: {f.message}" for f in found)
    assert "problem e not: the quote is not in" in text
    assert "look e apart: words in" in text
    for part in ("an image", "answered 404", "robots", "terms have not been read", "digest is recorded"):
        assert part in text
    assert "https://no.example/a" not in sites.asked
    assert "https://unread.example/a" not in sites.asked
    assert list(review.online("e", {}, Library(sites))) == []


def test_documents() -> None:
    assert plain("350 ℃\u2013 X") == "350°c-x"
    assert together(tokens("a 1"), tokens("1 b a"))
    assert not together([], ["a"])
    assert not together(["a", "z"], ["a"])
    assert text_of(b"<p>a</p><script>b</script>", "text/html") == "a\nb"
    assert text_of(b"a", "text/plain") == "a"
    assert text_of(b"a", "image/png") is None
    assert text_of(b"%PDF", "", lambda body: "") is None
    assert Document(None).holds("") == "whole"

    def broken(body: bytes) -> str:
        raise KeyError

    library = Library(Sites({"https://maker.example/a": (200, "", b"%PDF")}), broken)
    assert "KeyError" in library.get("https://maker.example/a").why
    assert library.get("https://maker.example/a") is library.get("https://maker.example/a")
    full = Library(Sites({}), most=0)
    assert "more than 0" in full.get("https://maker.example/a").why
    page = (200, "text/html", b"words")
    digest = hashlib.sha256(b"words").hexdigest()
    library = Library(Sites({"https://maker.example/a": page}))
    source = {"grade": "quoted", "url": "https://maker.example/a", "quotes": {"a": "words"}, "sha256": digest}
    assert list(review.online("e", {"sources": [source]}, library)) == []


def test_pdf_text(monkeypatch: pytest.MonkeyPatch) -> None:
    class Page:
        def __init__(self, text: str | None) -> None:
            self.text = text

        def extract_text(self) -> str | None:
            return self.text

    class Opened(contextlib.nullcontext[None]):
        pages = (Page("a"), Page(None))

        def __enter__(self) -> Any:
            return self

    monkeypatch.setattr(pdfplumber, "open", lambda body: Opened())
    assert review_sources.pdf_text(b"%PDF") == "a\n"


def test_model_is_asked_without_proxy_or_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[object] = []

    class Built:
        def open(self, request: urllib.request.Request, timeout: float) -> str:
            return f"{request.full_url} {timeout}"

    def build(*handlers: object) -> Built:
        built.extend(handlers)
        return Built()

    monkeypatch.setattr(urllib.request, "build_opener", build)
    request = urllib.request.Request("https://router/x")
    assert review_model._open(request, ssl.create_default_context()) == f"https://router/x {review_model.WAIT}"
    assert review_model._Stay in built
    review_model._Stay().redirect_request()
    proxy = built[0]
    assert isinstance(proxy, urllib.request.ProxyHandler)
    assert not proxy.proxies  # type: ignore[attr-defined]


class Github:
    """``git`` for real, ``gh`` from memory."""

    def __init__(self, pulls: dict[int, dict[str, Any]], comments: list[dict[str, Any]] | None = None) -> None:
        self.pulls = pulls
        self.comments = comments or []
        self.sent: list[tuple[str, str]] = []

    def __call__(self, *command: str, stdin: str | None = None) -> str:
        if command[:2] == ("git", "fetch"):
            return ""
        if command[0] == "git":
            return review.run(*command)
        if "-X" in command:
            self.sent.append((command[4], json.loads(stdin or "")["body"]))
            return ""
        path = command[-1]
        if path.endswith("comments"):
            return json.dumps([self.comments])
        if "?" in path:
            return json.dumps([[{"number": number} for number in self.pulls]])
        return json.dumps(self.pulls[int(path.rsplit("/", 1)[1])])


def test_main_posts_and_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, head = repository(tmp_path, {"data/nozzles/maker/a.toml": ENTRY})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    pull = {"base": {"sha": base}, "head": {"sha": head}, "body": None, "user": {"type": "User"}}
    github = Github({7: pull})
    assert review.main(["--pr", "7", "--repository", "o/r", "--post", "--offline"], github) == 1
    assert github.sent[0][0] == "repos/o/r/issues/7/comments"
    assert "tick how the values" in (tmp_path / "summary").read_text()
    answered = f"## {review.GATHERED}\n\n- [x] by hand\n\n## Next\n"
    github = Github(
        {7: {**pull, "body": answered}},
        [{"id": 5, "body": review.MARKER, "user": {"login": "github-actions[bot]"}}],
    )
    assert review.main(["--pr", "7", "--repository", "o/r", "--post", "--offline"], github) == 0
    assert github.sent[0][0] == "repos/o/r/issues/comments/5"
    assert review.main(["--base", base, "--head", head, "--offline"], Github({})) == 0
    assert "site-terms.toml has no entry" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        review.main(["--post"])


def test_report_groups_and_stays_short() -> None:
    found = [review.Finding(review.LOOK, f"w{n}`@x", "same") for n in range(5)]
    assert "and 2 more" in review.report(1, found, "abc")
    many = [review.Finding(review.PROBLEM, "w", str(n)) for n in range(review.MOST_LISTED + 2)]
    assert "and 2 more: run" in review.report(1, many, "abc")
    assert "Nothing to report" in review.report(1, [], "abc")
    assert review.safe("a\n`b", 2) == "`a …`"


class Answer(io.BytesIO):
    def __init__(self, content: object, fallbacks: str = "0") -> None:
        super().__init__(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
        self.headers = {"x-litellm-attempted-fallbacks": fallbacks}


def test_model(capsys: pytest.CaptureFixture[str]) -> None:
    claim = review_model.Claim("w", "maker A", {"a": 1}, "quote")

    def model(answer: object) -> review_model.Model:
        def opened(request: urllib.request.Request, verify: ssl.SSLContext) -> Any:
            if isinstance(answer, Exception):
                raise answer
            assert json.loads(request.data or b"")["disable_fallbacks"]  # type: ignore[arg-type]
            return answer

        return review_model.Model("https://router/", "key", open_url=opened)

    said = '<think>x</think>```json\n{"answer": "unclear", "why": "no"}\n```'
    assert model(Answer(said))(claim) == ("unclear", "no")
    assert model(Answer(None))(claim) is None
    assert model(Answer("nothing"))(claim) is None
    assert model(Answer('{"answer": "maybe"}'))(claim) is None
    for bad in (Answer("x", "1"), OSError("https://secret")):
        asked = model(bad)
        assert asked(claim) is None
        assert asked.down
        assert asked(claim) is None
    assert "secret" not in capsys.readouterr().err
    assert review_model.Model.of({}) is None
    assert review_model.Model.of({"LLM_ROUTER_URL": "u", "LLM_ROUTER_API_KEY": "k"})
    assert review_model.report([claim], lambda c: None, "abc") is None
    assert "Each quote read states" in (review_model.report([claim], lambda c: ("states", ""), "abc") or "")


def test_model_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = 'id = "b"\n'
    base, head = repository(tmp_path, {"data/nozzles/maker/a.toml": ENTRY, "data/nozzles/maker/b.toml": empty})
    monkeypatch.chdir(tmp_path)
    pull = {"base": {"sha": base}, "head": {"sha": head}}
    none = {"base": {"sha": head}, "head": {"sha": head}}
    doubt = lambda claim: ("does-not-state", "why")  # noqa: E731
    args = ["--repository", "o/r", "--open", "--author", "me[bot]", "--post"]
    github = Github({1: pull, 2: none})
    assert review_model.main(args, github, doubt) == 0
    assert len(github.sent) == 1
    assert "**does-not-state**" in github.sent[0][1]
    seen = [{"id": 3, "body": github.sent[0][1], "user": {"login": "me[bot]"}}]
    again = Github({1: pull}, seen)
    assert review_model.main(args, again, doubt) == 0
    assert again.sent == []
    silent = Github({1: pull})
    assert review_model.main(["--repository", "o/r", "--pr", "1"], silent, lambda claim: None) == 0
    assert silent.sent == []
    with pytest.raises(SystemExit):
        review_model.main(["--repository", "o/r", "--pr", "1", "--post"])
    monkeypatch.delenv("LLM_ROUTER_URL", raising=False)
    with pytest.raises(SystemExit, match="no model"):
        review_model.main(["--repository", "o/r", "--pr", "1"])
