"""Decide whether the checked-out commit is due a release, and under which tag.

Prints ``tag=catalog-<version>`` when the entries, vocabularies or schemas differ from the last
release's, and nothing on stdout when they do not. Before the first release it prints a tag once the
catalog has an entry. Exits 1 when the published format changed since the last release: a reader takes
exactly one format, so such a release goes with a change to its readers and is tagged by hand.

A version is ``YYYY.M.R``, as Prism3D's are: the year and month in UTC, and the release's number
within the month, from 0.
"""

import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

DATA = "data"
VOCABULARY = "data/vocabulary/"
SCHEMA = "schema"
PUBLISH = ".github/workflows/publish.yml"
WRITER = "src/hardware_catalog/publish.py"
_calendar = re.compile(r"catalog-([1-9][0-9]{3})\.([1-9]|1[0-2])\.(0|[1-9][0-9]*)")
_artifact_type = re.compile(r"application/vnd\.prism3d\.hardware-catalog\.v[0-9]+")
_layout = re.compile(r"^FORMAT = [0-9]+$", re.MULTILINE)

Version = tuple[int, int, int]


class FormatChanged(Exception):
    """The published format is not the last release's."""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def _version(tag: str) -> Version | None:
    found = _calendar.fullmatch(tag)
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def last_release(tags: list[str]) -> str | None:
    """The tag with the newest version, or ``None`` before the first release."""
    dated = [(version, tag) for tag in tags if (version := _version(tag))]
    return max(dated)[1] if dated else None


def following(last: str | None, today: datetime.date) -> str:
    """The tag after ``last``: the month's first, or the next in ``last``'s month. Never an earlier one,
    whatever the clock says."""
    first = (today.year, today.month, 0)
    before = _version(last) if last else None
    year, month, release = first if before is None or before < first else (before[0], before[1], before[2] + 1)
    return f"catalog-{year}.{month}.{release}"


def _files(repo: Path, ref: str, directory: str) -> list[str]:
    return _git(repo, "ls-tree", "-r", "--name-only", ref, "--", directory).splitlines()


def _format(repo: Path, ref: str) -> tuple[object, ...]:
    """What a reader depends on: the artifact type, the release's layout and each schema's version."""
    versions = {
        path: json.loads(_git(repo, "show", f"{ref}:{path}")).get("x-version") for path in _files(repo, ref, SCHEMA)
    }
    return (
        sorted(set(_artifact_type.findall(_git(repo, "show", f"{ref}:{PUBLISH}")))),
        _layout.findall(_git(repo, "show", f"{ref}:{WRITER}")),
        sorted(versions.items()),
    )


def next_tag(repo: Path, today: datetime.date) -> str | None:
    """The tag HEAD is due, or ``None`` when it holds what the last release does."""
    last = last_release(_git(repo, "tag", "--list").splitlines())
    if last is None:
        entries = [path for path in _files(repo, "HEAD", DATA) if not path.startswith(VOCABULARY)]
        return following(None, today) if entries else None
    released = f"refs/tags/{last}"

    def same(path: str) -> bool:
        return _git(repo, "rev-parse", f"{released}:{path}") == _git(repo, "rev-parse", f"HEAD:{path}")

    if same(DATA) and same(SCHEMA):
        return None
    if _format(repo, released) != _format(repo, "HEAD"):
        raise FormatChanged(f"the published format changed since {last}")
    return following(last, today)


def main() -> int:
    try:
        tag = next_tag(Path.cwd(), datetime.datetime.now(datetime.UTC).date())
    except FormatChanged as changed:
        print(f"::error::{changed}. Prepare its readers for it, then push catalog-<version> by hand.", file=sys.stderr)
        return 1
    if tag is None:
        print("nothing to release", file=sys.stderr)
    else:
        print(f"tag={tag}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
