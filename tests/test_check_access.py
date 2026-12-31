import email.message
import io
import sys
import urllib.error
import urllib.request
from typing import Any

import pytest

from hardware_catalog import site_terms
from scripts import check_access
from scripts.check_access import Reader, allowed, check, main, rules

ROBOTS = "User-agent: other\nDisallow: /\n\nUser-agent: *\nDisallow: /cart\nDisallow: /*.json$\nAllow: /cart/help\n"


class Answer:
    def __init__(self, status: int, body: bytes = b"", **headers: str) -> None:
        self.status, self.body = status, body
        self.headers = email.message.Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value

    def __enter__(self) -> Answer:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def reader(answers: dict[str, Answer], asked: list[str] | None = None) -> Reader:
    def open_url(request: urllib.request.Request) -> Answer:
        assert request.get_header("User-agent") == check_access.USER_AGENT
        if asked is not None:
            asked.append(request.full_url)
        answer = answers.get(request.full_url, Answer(404))
        if answer.status >= 300:
            raise urllib.error.HTTPError(request.full_url, answer.status, "", answer.headers, io.BytesIO())
        return answer

    return Reader(site_terms.load(), open_url, pause=0)


@pytest.mark.parametrize(
    ("path", "expected"),
    [("/products/a", True), ("/cart", False), ("/cart/help", True), ("/a.json", False), ("/a.json?x=1", True)],
)
def test_the_longest_matching_rule_decides(path: str, expected: bool) -> None:
    assert allowed(rules(ROBOTS), f"https://example.com{path}") is expected


def test_a_group_naming_the_catalog_replaces_the_general_one() -> None:
    text = f"User-agent: {check_access.PRODUCT}\nDisallow: /mine\nUser-agent: *\nDisallow: /\n# note\nDisallow:\n"
    assert rules(text) == [(False, "/mine")]


def test_a_page_that_answers_is_read(capsys: pytest.CaptureFixture[str]) -> None:
    answers = {"https://example.com/a": Answer(200, b"abc", content_type="text/html")}

    assert check(reader(answers), ["https://example.com/a"])
    assert capsys.readouterr().out == "read: https://example.com/a answered 200, text/html, 3 bytes\n"


@pytest.mark.parametrize(
    ("answer", "ends"),
    [(Answer(403), "answered 403, no type, 0 bytes"), (Answer(200, cf_mitigated="challenge"), ", challenged")],
)
def test_a_refusal_or_a_challenge_is_not_a_read(answer: Answer, ends: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert not check(reader({"https://example.com/a": answer}), ["https://example.com/a"])
    said = capsys.readouterr().out
    assert said.startswith("not read: ")
    assert said.endswith(f"{ends}\n")


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("https://wiki.bambulab.com/en/p2s", site_terms.REFUSAL),
        ("http://example.com/a", "not an https address"),
        ("https://example.com/cart", "its robots.txt disallows it"),
    ],
)
def test_an_address_not_to_be_fetched_is_not_asked(url: str, reason: str, capsys: pytest.CaptureFixture[str]) -> None:
    asked: list[str] = []
    answers = {"https://example.com/robots.txt": Answer(200, ROBOTS.encode())}

    assert not check(reader(answers, asked), [url])
    assert capsys.readouterr().out == f"not asked: {url}: {reason}\n"
    assert url not in asked


@pytest.mark.parametrize("status", [403, 404])
def test_a_host_without_a_robots_file_forbids_nothing(status: int) -> None:
    answers = {"https://example.com/robots.txt": Answer(status), "https://example.com/a": Answer(200)}

    assert check(reader(answers), ["https://example.com/a"])


@pytest.mark.parametrize("status", [429, 503])
def test_a_robots_file_that_cannot_be_read_stops_the_page(status: int, capsys: pytest.CaptureFixture[str]) -> None:
    asked: list[str] = []

    assert not check(reader({"https://example.com/robots.txt": Answer(status)}, asked), ["https://example.com/a"])
    assert asked == ["https://example.com/robots.txt"]
    assert f"its robots.txt answered {status}" in capsys.readouterr().out


def test_a_redirect_is_checked_before_it_is_followed(capsys: pytest.CaptureFixture[str]) -> None:
    asked: list[str] = []
    answers = {"https://example.com/a": Answer(302, location="https://wiki.bambulab.com/x")}

    assert not check(reader(answers, asked), ["https://example.com/a"])
    assert "https://wiki.bambulab.com/x" not in asked
    assert capsys.readouterr().out.startswith("not asked: https://example.com/a")


def test_an_allowed_redirect_is_followed() -> None:
    answers = {"https://example.com/a": Answer(301, location="/b"), "https://example.com/b": Answer(200)}

    assert check(reader(answers), ["https://example.com/a"])


def test_a_network_failure_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    def fails(request: urllib.request.Request) -> Answer:
        raise urllib.error.URLError("no route")

    assert not check(Reader(site_terms.load(), fails, pause=0), ["https://example.com/a"])
    assert capsys.readouterr().out.startswith("not read: https://example.com/a: ")


def test_redirects_are_handed_back() -> None:
    handler: Any = check_access._Stay()
    assert handler.redirect_request() is None


def test_the_opener_is_built_without_following_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    class Opened:
        def open(self, request: object, timeout: int) -> str:
            return f"{timeout}"

    monkeypatch.setattr(urllib.request, "build_opener", lambda handler: Opened())
    assert check_access._open(urllib.request.Request("https://example.com")) == "60"


def test_the_command_exits_by_what_was_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["check_access", "http://example.com/a"])
    assert main() == 1
    monkeypatch.setattr(sys, "argv", ["check_access"])
    with pytest.raises(SystemExit, match="usage"):
        main()


def test_a_redirected_robots_file_is_followed_but_not_to_a_refused_site() -> None:
    answers = {
        "https://allowed.example/robots.txt": Answer(301, location="/real.txt"),
        "https://allowed.example/real.txt": Answer(200, b"User-agent: *\nDisallow: /no"),
        "https://other.example/robots.txt": Answer(301, location="https://prusa3d.com/robots.txt"),
    }
    with pytest.raises(check_access.NotAsked, match="disallows"):
        reader(answers).fetch("https://allowed.example/no")
    with pytest.raises(check_access.NotAsked, match="refuse"):
        reader(answers).fetch("https://other.example/x")
