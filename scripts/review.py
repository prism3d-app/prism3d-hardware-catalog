"""Reviews the values a pull request adds or changes: finds each in the document it cites, and says
what a person has to check. ``python -m scripts.review --base <commit> --head <commit>``.

The code, schemas, terms record and catalog are the checkout's, which in CI is the base branch. The
pull request's files are read from git as data: nothing of it is run. With ``--post`` it says where
it stands in the commit status ``Sources checked``, pending while a value is unverified, until a
maintainer who has checked the sources adds the label ``sources-verified``, which counts for the
commit it was added on and no later one. It approves, merges and pushes nothing.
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
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from hardware_catalog import site_terms
from hardware_catalog.find import DIFFERENT, MATCHES, NOT_FOUND, PERSON, Found, find
from hardware_catalog.load import KINDS, Catalog, Entry, load
from hardware_catalog.validate import stated, supports, validator
from scripts.check_access import Reader
from scripts.review_sources import Library

#: A problem fails the review whatever a maintainer says; the rest they can verify.
PROBLEM, UNVERIFIED = "problem", "unverified"
#: The first line of the review's comment, by which it is found to be edited.
MARKER = "<!-- hardware-catalog-review -->"
#: The label a maintainer adds once they have checked the sources.
VERIFIED = "sources-verified"
#: The commit status that says whether anything is still a person's to check.
STATUS = "Sources checked"
#: How a finding starts where a document states another value: listed first.
DIFFERS = "differs from "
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


@dataclass
class Review:
    """How many entries and values changed, how many were found in their documents, and what else."""

    entries: int = 0
    values: int = 0
    matched: int = 0
    findings: list[Finding] = field(default_factory=list)

    def note(self, level: str, where: str, message: str) -> None:
        self.findings.append(Finding(level, where, message))


@dataclass(frozen=True)
class Change:
    """One entry file: its kind, what it was where the pull request left the base, and what it is."""

    name: str
    kind: str
    was: Entry | None
    now: Entry | None


def _entry(commit: str, name: str, run: Run) -> Entry | None:
    if int(run("git", "cat-file", "-s", f"{commit}:{name}")) > MOST_FILE:
        return None
    try:
        return tomllib.loads(run("git", "show", f"{commit}:{name}"))
    except tomllib.TOMLDecodeError, UnicodeDecodeError:
        return None


def changed(base: str, head: str, run: Run = run) -> Iterator[Change]:
    """Each entry file ``head`` adds or changes since it left ``base``."""
    left = run("git", "merge-base", base, head).strip()
    had = set(run("git", "ls-tree", "-r", "-z", "--name-only", left, "--", "data").split("\0"))
    names = run("git", "diff", "--name-only", "-z", "--diff-filter=AMR", left, head, "--", "data")
    for name in filter(None, names.split("\0")):
        parts = PurePosixPath(name).parts
        if len(parts) >= 3 and parts[1] in KINDS and name.endswith(".toml"):
            was = _entry(left, name, run) if name in had else None
            yield Change(name, parts[1], was, _entry(head, name, run))


def _backing(entry: Entry, path: str) -> list[Entry]:
    return [source for source in entry.get("sources", []) if supports(source, path)]


def _rests(entry: Entry, path: str) -> object:
    """What a value rests on, apart from the other fields its sources support."""
    return [sorted((key, str(it)) for key, it in source.items() if key != "fields") for source in _backing(entry, path)]


def _at(entry: Entry, path: str) -> object:
    value: object = entry
    for key in path.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def new_values(change: Change, now: Entry) -> Iterator[str]:
    """The path of each value that is new, or changed, or rests on something else."""
    was = change.was if change.was and isinstance(change.was.get("sources"), list) else {}
    for path in stated(now):
        if (_at(was, path), _rests(was, path)) != (_at(now, path), _rests(now, path)):
            yield path


def hosts(catalog: Catalog) -> dict[str, set[str]]:
    """The hosts each publisher's official sources are on."""
    found: dict[str, set[str]] = {}
    for entries in catalog.entries.values():
        for entry in entries.values():
            for source in entry.get("sources", []):
                if source.get("grade") == "official" and "url" in source:
                    host = str(urlsplit(str(source["url"])).hostname)
                    found.setdefault(str(source.get("publisher")), set()).add(host)
    return found


def checked(path: str, value: object, source: Entry, library: Library | None) -> tuple[Found, str]:
    """What one source's document says of a value, and why where that is a person's to check."""
    url = str(source.get("url", ""))
    if source["grade"] == "user-reported":
        return Found(PERSON), "user-reported: there is no document to read"
    if library is None:
        return Found(PERSON), "nothing was fetched"
    if refused := site_terms.refusal(url, library.reader.entries):
        return Found(PERSON), f"a refused site, not read: compare {url} by hand ({refused})"
    document = library.get(url)
    if not document.rows:
        return Found(PERSON), f"{url}: {document.why}"
    found = find(path, value, document.rows)
    if found.status == DIFFERENT:
        return found, f"{DIFFERS}{url}, which states {found.stated} under such a label"
    if found.status == NOT_FOUND:
        return found, f"not found in {url}"
    return found, "this kind of value is not read automatically" if found.status == PERSON else ""


def review_entry(result: Review, change: Change, known: dict[str, set[str]], library: Library | None) -> None:
    now = change.now
    if now is None:
        result.note(PROBLEM, change.name, "not read: it is not TOML, or too large for an entry")
        return
    if not validator(KINDS[change.kind]).is_valid(now):
        result.note(UNVERIFIED, change.name, "not checked: the base branch's schema refuses it")
        return
    paths = list(new_values(change, now))
    result.values += len(paths)
    order = [MATCHES, DIFFERENT, NOT_FOUND, PERSON]
    used: dict[str, Entry] = {}
    for path in paths:
        sources = _backing(now, path)
        used |= {str(source["url"]): source for source in sources if "url" in source}
        said = [checked(path, _at(now, path), source, library) for source in sources]
        if not said:
            result.note(UNVERIFIED, f"{change.name} {path}", "no source supports it")
            continue
        found, why = min(said, key=lambda one: order.index(one[0].status))
        if found.status == MATCHES:
            result.matched += 1
        else:
            result.note(UNVERIFIED, f"{change.name} {path}", why)
    for url, source in used.items():
        document = library.read.get(url) if library else None
        if document and document.digest and source.get("sha256", document.digest) != document.digest:
            result.note(UNVERIFIED, change.name, f"{url} is not the document whose digest is recorded")
        publisher, host = str(source.get("publisher")), str(urlsplit(url).hostname)
        if source["grade"] == "official" and publisher in known and host not in known[publisher]:
            result.note(UNVERIFIED, change.name, f"graded official, on a host new for {publisher}: is {host} theirs?")


def gathering(body: str) -> bool:
    """Whether the template's question of how the values were gathered is answered."""
    _, found, after = body.partition(GATHERED)
    section = after.split("\n## ", 1)[0]
    return bool(found) and re.search(r"^\s*[-*] \[[xX]\]", section, re.MULTILINE) is not None


def review(
    base: str,
    head: str,
    catalog: Catalog,
    library: Library | None,
    body: str | None,
    *,
    run: Run = run,
) -> Review:
    """``body`` is the pull request's description, ``None`` where none is asked for."""
    result = Review()
    known = hosts(catalog)
    for change in changed(base, head, run):
        result.entries += 1
        review_entry(result, change, known, library)
    if result.entries and body is not None and not gathering(body):
        result.note(PROBLEM, "pull request", f'tick how the values were gathered ("{GATHERED}" in the template)')
    return result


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
        (", ".join(safe(where, 160) for where in of[:4]) + (f" and {len(of) - 4} more" if len(of) > 4 else ""), message)
        for message, of in places.items()
    ]


def verified_line(head: str) -> str:
    """The comment's second line, once a maintainer has verified ``head``."""
    return f"<!-- verified {head} -->"


def report(result: Review, head: str, *, verified: bool) -> str:
    lines = [MARKER, verified_line(head) if verified else "", "## Source review", ""]
    lines.append(
        f"Commit {head[:12]}: {result.entries} changed entries, {result.values} new or changed values, "
        f"{result.matched} found in their documents."
    )
    listed = 0
    for level, title in ((PROBLEM, "Problems"), (UNVERIFIED, "Not verified")):
        at = [finding for finding in result.findings if finding.level == level]
        of = grouped(sorted(at, key=lambda finding: not finding.message.startswith(DIFFERS)))
        if not of:
            continue
        lines += ["", f"### {title}", ""]
        shown = of[: max(0, MOST_LISTED - listed)]
        listed += len(shown)
        lines += [f"- {where}: {safe(message, 400)}" for where, message in shown]
        if len(shown) < len(of):
            lines.append(f"- and {len(of) - len(shown)} more: run `python -m scripts.review` to list them")
    if any(finding.level == UNVERIFIED for finding in result.findings):
        lines += [
            "",
            f"A maintainer verified the sources of this commit with `{VERIFIED}`."
            if verified
            else f"A maintainer checks these against their sources, then adds the label `{VERIFIED}`. "
            "It counts for this commit only.",
        ]
    lines += ["", "A match is a number found under a fitting label, not proof. This approves nothing."]
    return "\n".join(lines) + "\n"


def failed(result: Review, *, verified: bool) -> bool:
    return any(finding.level == PROBLEM or not verified for finding in result.findings)


def standing(result: Review, *, verified: bool) -> tuple[str, str]:
    """The commit status's state and description."""
    if problems := sum(finding.level == PROBLEM for finding in result.findings):
        return "failure", f"{problems} to fix: see the review's comment"
    unverified = [finding for finding in result.findings if finding.level == UNVERIFIED]
    if not unverified:
        return "success", "Nothing left to check by hand" if result.entries else "No catalog entries changed"
    if verified:
        return "success", "A maintainer checked the sources"
    differ = sum(finding.message.startswith(DIFFERS) for finding in unverified)
    also = f", {differ} unlike its source" if differ else ""
    return "pending", f"{len(unverified)} to check by hand{also}; then add the label {VERIFIED}"


def mark(repository: str, head: str, state: str, description: str, *, run: Run = run) -> None:
    """Sets the review's status on ``head``."""
    said = {"context": STATUS, "state": state, "description": description}
    if at := os.environ.get("GITHUB_RUN_ID"):
        said["target_url"] = (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repository}/actions/runs/{at}"
        )
    run("gh", "api", "-X", "POST", f"repos/{repository}/statuses/{head}", "--input", "-", stdin=json.dumps(said))


def comment(repository: str, number: int, author: str, *, run: Run = run) -> tuple[int, str] | None:
    """The review's own comment: its id and text. Only a comment by ``author`` is taken for it."""
    path = f"repos/{repository}/issues/{number}/comments"
    pages = json.loads(run("gh", "api", "--paginate", "--slurp", path))
    return next(
        (
            (it["id"], it["body"].replace("\r\n", "\n"))
            for page in pages
            for it in page
            if it["body"].startswith(MARKER) and it["user"]["login"] == author
        ),
        None,
    )


def post(repository: str, number: int, text: str, mine: int | None, *, run: Run = run) -> None:
    """Edits the review's comment, or makes one."""
    target = f"repos/{repository}/issues/comments/{mine}" if mine else f"repos/{repository}/issues/{number}/comments"
    run("gh", "api", "-X", "PATCH" if mine else "POST", target, "--input", "-", stdin=json.dumps({"body": text}))


def pull_request(repository: str, number: int, run: Run = run) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(run("gh", "api", f"repos/{repository}/pulls/{number}"))
    return found


def main(argv: list[str] | None = None, run: Run = run) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="", help="the commit to review, with --pr the one the event is of")
    parser.add_argument("--pr", type=int, help="take base, head and description from this pull request")
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--post", action="store_true", help="comment on the pull request")
    parser.add_argument("--offline", action="store_true", help="fetch nothing")
    parser.add_argument("--action", default="", help="what happened to the pull request")
    parser.add_argument("--label", default="", help="the label just added")
    args = parser.parse_args(argv)
    if args.post and not (args.pr and args.repository):
        parser.error("--post needs --pr and --repository")
    base, head, body = args.base, args.head or "HEAD", None
    verified, mine = False, None
    if args.pr:
        found = pull_request(args.repository, args.pr, run)
        base, head = found["base"]["sha"], args.head or found["head"]["sha"]
        # The collector's own pull requests are a bot's, and answer no template.
        body = None if found["user"]["type"] == "Bot" else found["body"] or ""
        head = run("git", "rev-parse", head).strip()
        mine = comment(args.repository, args.pr, "github-actions[bot]", run=run)
        labelled = any(label["name"] == VERIFIED for label in found["labels"])
        if labelled and args.action in ("synchronize", "reopened"):
            run("gh", "api", "-X", "DELETE", f"repos/{args.repository}/issues/{args.pr}/labels/{VERIFIED}")
        elif labelled:
            just = args.action == "labeled" and args.label == VERIFIED
            verified = just or (mine is not None and mine[1].split("\n")[1:2] == [verified_line(head)])
    else:
        head = run("git", "rev-parse", head).strip()
    terms = site_terms.load()
    library = None if args.offline else Library(Reader(terms))
    result = review(base, head, load(Path.cwd()), library, body, run=run)
    text = report(result, head, verified=verified)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a") as file:
            file.write(text)
    if args.post:
        if result.entries:
            post(args.repository, args.pr, text, mine[0] if mine else None, run=run)
        # The status says where the review stands, so the job fails only when the review cannot run.
        mark(args.repository, head, *standing(result, verified=verified), run=run)
        return 0
    return 1 if failed(result, verified=verified) else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
