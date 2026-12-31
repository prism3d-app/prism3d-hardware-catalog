"""Reviews the sources and values of the entries a pull request changes, and says what a person should
look at. ``python -m scripts.review --base <commit> --head <commit>``.

The code, schemas and terms record are the checkout's, which in CI is the base branch. The pull
request's files are read from git as data: nothing of it is run. A *problem* fails the review; a
*look* is for a person to judge. It approves, merges and pushes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from hardware_catalog import site_terms
from hardware_catalog.load import KINDS, Entry
from scripts.check_access import Reader
from scripts.review_sources import Library

PROBLEM, LOOK = "problem", "look"
#: The first line of the review's comment, by which it is found to be edited.
MARKER = "<!-- hardware-catalog-review -->"
#: The largest entry read, in bytes, and the most findings listed.
MOST_FILE = 200_000
MOST_LISTED = 150
#: The heading of the pull request template's question of how the values were gathered.
GATHERED = "How the values were gathered"

type Run = Callable[..., str]


def run(*command: str, stdin: str | None = None) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True, input=stdin).stdout


@dataclass(frozen=True)
class Finding:
    level: str
    where: str
    message: str


def changed(base: str, head: str, run: Run = run) -> Iterator[tuple[str, Entry | None]]:
    """Each entry file ``head`` adds or changes since it left ``base``; ``None`` when it is not read."""
    names = run("git", "diff", "--name-only", "-z", "--diff-filter=AMR", f"{base}...{head}", "--", "data")
    for name in filter(None, names.split("\0")):
        parts = PurePosixPath(name).parts
        if len(parts) < 3 or parts[1] not in KINDS or not name.endswith(".toml"):
            continue
        if int(run("git", "cat-file", "-s", f"{head}:{name}")) > MOST_FILE:
            yield name, None
            continue
        try:
            yield name, tomllib.loads(run("git", "show", f"{head}:{name}"))
        except tomllib.TOMLDecodeError, UnicodeDecodeError:
            yield name, None


def quoted(entry: Entry) -> Iterator[tuple[str, str, str]]:
    """The address, field and words of each quote. A shape the schema refuses is passed over."""
    sources = entry.get("sources")
    for source in sources if isinstance(sources, list) else []:
        if isinstance(source, dict) and source.get("grade") == "quoted" and isinstance(source.get("quotes"), dict):
            for field, words in source["quotes"].items():
                yield str(source.get("url", "")), str(field), str(words)


def value_of(entry: Entry, field: str) -> object:
    value: object = entry
    for key in field.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _numbers(value: object, key: str) -> Iterator[float]:
    """The numbers a value states, in the unit a maker would write: micrometres as millimetres."""
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        if value:
            yield value / 1000 if key.endswith("_um") else float(value)
    elif isinstance(value, dict):
        for name, inner in value.items():
            yield from _numbers(inner, str(name))
    elif isinstance(value, list):
        for inner in value:
            yield from _numbers(inner, key)


#: A count a maker writes as a word.
_COUNTS = {"single": 1.0, "dual": 2.0, "two": 2.0, "double": 2.0, "three": 3.0, "four": 4.0, "five": 5.0}


def _written(words: str) -> set[float]:
    """The numbers in a quote, a comma read both as a decimal point and as between thousands."""
    found = re.findall(r"\d+(?:[.,]\d+)*", words)
    readings = [text for each in found for text in (each.replace(",", "."), each.replace(",", ""), *each.split(","))]
    counted = {number for word, number in _COUNTS.items() if re.search(rf"\b{word}\b", words, re.IGNORECASE)}
    return counted | {float(text) for text in readings if re.fullmatch(r"\d+(\.\d+)?", text)}


def offline(name: str, entry: Entry, terms: list[site_terms.Entry]) -> Iterator[Finding]:
    """What can be said of an entry's quotes with nothing fetched."""
    quotes = list(quoted(entry))
    by_field: dict[str, str] = {}
    fields_of: dict[str, set[str]] = {}
    for url, field, words in quotes:
        if "..." in words or "\u2026" in words:
            yield Finding(PROBLEM, f"{name} {field}", f"the quote is cut or joined with an ellipsis: {words}")
        elif ";" in words and site_terms.refusal(url, terms):
            yield Finding(LOOK, f"{name} {field}", f"the quote may join separate text: {words}")
        by_field[field] = f"{by_field.get(field, '')} {words}"
        fields_of.setdefault(words, set()).add(field.split(".")[0])
    for field, words in by_field.items():
        value = value_of(entry, field)
        # A plate's second side is the first's when its maker says it has two: it repeats no numbers.
        if field.startswith("sides.") and re.search(r"double|both sides|dual", words, re.IGNORECASE):
            continue
        written = _written(words)
        # A maker writes grams for a weight kept in kilograms, and m/s² for one kept in mm/s².
        if isinstance(value, dict) and value.get("unit") == "kg":
            written |= {number / 1000 for number in written}
        if field.endswith("_mm_s2") and "m/s" in words:
            written |= {number * 1000 for number in written}
        stated = {round(number, 6) for number in _numbers(value, field.split(".")[-1])}
        missing = sorted(stated - {round(number, 6) for number in written})
        if missing:
            said = ", ".join(f"{number:g}" for number in missing)
            yield Finding(LOOK, f"{name} {field}", f"{said} is not in its quote")
    for words, fields in fields_of.items():
        if len(fields) >= 3:
            yield Finding(LOOK, f"{name} {', '.join(sorted(fields))}", f"one quote for unrelated fields: {words}")
    sources = entry.get("sources")
    for url in dict.fromkeys(
        str(s.get("url")) for s in (sources if isinstance(sources, list) else []) if isinstance(s, dict) and "url" in s
    ):
        covering = site_terms.covering(url, terms)
        if covering is None:
            yield Finding(LOOK, name, f"site-terms.toml has no entry for {url}: read its terms and add one")
        elif covering.verdict == site_terms.REFUSED:
            yield Finding(LOOK, name, f"a refused site, not checked here: a person compares {url} ({covering.clause})")


def online(name: str, entry: Entry, library: Library) -> Iterator[Finding]:
    """Looks for each quote in its document."""
    unread: dict[str, str] = {}
    apart: dict[str, list[str]] = {}
    for url, field, words in quoted(entry):
        if site_terms.refusal(url, library.reader.entries):
            continue
        document = library.get(url)
        if document.words is None:
            unread[url] = document.why
        elif (held := document.holds(words)) == "not":
            yield Finding(PROBLEM, f"{name} {field}", f"the quote is not in {url}: {words}")
        elif held == "apart":
            apart.setdefault(url, []).append(field)
    for url, fields in apart.items():
        yield Finding(LOOK, f"{name} {', '.join(fields)}", f"words in {url}, but not as one passage")
    for url, why in unread.items():
        yield Finding(LOOK, name, f"quotes not checked against {url}: {why}")
    sources = entry.get("sources")
    for source in sources if isinstance(sources, list) else []:
        if isinstance(source, dict) and "sha256" in source:
            seen = library.read.get(str(source.get("url")))
            if seen and seen.digest and seen.digest != source["sha256"]:
                yield Finding(LOOK, name, f"{source.get('url')} is not the document whose digest is recorded")


def gathering(body: str) -> Iterator[Finding]:
    """The template's question of how the values were gathered has to be answered."""
    _, found, after = body.partition(GATHERED)
    section = after.split("\n## ", 1)[0]
    if not found or not re.search(r"^\s*[-*] \[[xX]\]", section, re.MULTILINE):
        yield Finding(PROBLEM, "pull request", f'tick how the values were gathered ("{GATHERED}" in the template)')


def review(
    base: str, head: str, terms: list[site_terms.Entry], library: Library | None, body: str | None, *, run: Run = run
) -> tuple[int, list[Finding]]:
    """How many entries changed, and what was found. ``body`` is ``None`` where none is asked for."""
    found: list[Finding] = []
    count = 0
    for name, entry in changed(base, head, run):
        count += 1
        if entry is None:
            found.append(Finding(PROBLEM, name, "not read: it is not TOML, or too large for an entry"))
            continue
        found += offline(name, entry, terms)
        if library is not None:
            found += online(name, entry, library)
    if count and body is not None:
        found += gathering(body)
    return count, found


def safe(text: str, most: int = 300) -> str:
    """Another's text for a comment: one line, in code, so it is no link, mention or markup."""
    line = " ".join(text.split()).replace("`", "'")
    return f"`{line[:most]}{'…' if len(line) > most else ''}`"


def grouped(found: list[Finding]) -> list[tuple[str, str]]:
    """Each message once, with everywhere it was found."""
    places: dict[str, list[str]] = {}
    for finding in found:
        places.setdefault(finding.message, []).append(finding.where)
    return [
        (", ".join(safe(where, 160) for where in of[:3]) + (f" and {len(of) - 3} more" if len(of) > 3 else ""), message)
        for message, of in places.items()
    ]


def report(count: int, found: list[Finding], head: str) -> str:
    lines = [MARKER, "## Source review", "", f"Commit {head[:12]}: {count} changed entries."]
    listed = 0
    for level, title in ((PROBLEM, "Problems"), (LOOK, "For a person to look at")):
        of = grouped([finding for finding in found if finding.level == level])
        if not of:
            continue
        lines += ["", f"### {title} ({len(of)})", ""]
        shown = of[: max(0, MOST_LISTED - listed)]
        listed += len(shown)
        lines += [f"- {where}: {safe(message, 400)}" for where, message in shown]
        if len(shown) < len(of):
            lines.append(f"- and {len(of) - len(shown)} more: run `python -m scripts.review` to list them")
    if count and not found:
        lines += ["", "Nothing to report."]
    lines += ["", "This checks sources, not truth, and approves nothing."]
    return "\n".join(lines) + "\n"


def post(repository: str, number: int, text: str, *, run: Run = run, marker: str = MARKER, author: str = "") -> None:
    """Edits the review's comment, or makes one. Only a comment by ``author`` is taken for it."""
    path = f"repos/{repository}/issues/{number}/comments"
    pages = json.loads(run("gh", "api", "--paginate", "--slurp", path))
    mine = [
        comment["id"]
        for page in pages
        for comment in page
        if comment["body"].startswith(marker) and comment["user"]["login"] == author
    ]
    target = f"repos/{repository}/issues/comments/{mine[0]}" if mine else path
    run("gh", "api", "-X", "PATCH" if mine else "POST", target, "--input", "-", stdin=json.dumps({"body": text}))


def pull_request(repository: str, number: int, run: Run = run) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(run("gh", "api", f"repos/{repository}/pulls/{number}"))
    return found


def main(argv: list[str] | None = None, run: Run = run) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--pr", type=int, help="take base, head and description from this pull request")
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--post", action="store_true", help="comment on the pull request")
    parser.add_argument("--offline", action="store_true", help="fetch nothing")
    args = parser.parse_args(argv)
    if args.post and not (args.pr and args.repository):
        parser.error("--post needs --pr and --repository")
    base, head, body = args.base, args.head, None
    if args.pr:
        found = pull_request(args.repository, args.pr, run)
        base, head = found["base"]["sha"], found["head"]["sha"]
        # The collector's own pull requests are a bot's, and answer no template.
        body = None if found["user"]["type"] == "Bot" else found["body"] or ""
    terms = site_terms.load()
    library = None if args.offline else Library(Reader(terms))
    count, findings = review(base, head, terms, library, body, run=run)
    text = report(count, findings, run("git", "rev-parse", head).strip())
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a") as file:
            file.write(text)
    if args.post and count:
        post(args.repository, args.pr, text, run=run, author="github-actions[bot]")
    return 1 if any(finding.level == PROBLEM for finding in findings) else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
