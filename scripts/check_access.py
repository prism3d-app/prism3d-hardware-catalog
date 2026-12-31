"""Says whether this runner can read some addresses, and keeps nothing.

``python -m scripts.check_access <url>...`` asks each address once, under the catalog's own name, and
prints what the site answered. An address is not asked when the terms record refuses its site or its
robots.txt disallows it, nor is a redirect to such an address followed. Nothing is retried, and
nothing is written: the exit status is 1 when any address could not be read.
"""

from __future__ import annotations

import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from hardware_catalog import site_terms

PRODUCT = "prism3d-hardware-catalog"
USER_AGENT = f"{PRODUCT} (+https://github.com/prism3d-app/prism3d-hardware-catalog)"
#: The wait between two requests, in seconds.
PAUSE = 5.0

type Rules = list[tuple[bool, str]]
type Opener = Callable[[urllib.request.Request], Any]


class NotAsked(Exception):
    """The address is one not to be fetched."""


def _add(groups: dict[str, Rules], agents: list[str], rule: tuple[bool, str]) -> None:
    """Gives a rule to each agent of the group. A rule with no path says nothing."""
    if rule[1]:
        for agent in agents:
            groups[agent].append(rule)


def rules(text: str) -> Rules:
    """The (allowed, path pattern) rules a robots.txt gives this catalog: its own group's, else ``*``'s."""
    groups: dict[str, Rules] = {}
    agents: list[str] = []
    ruled = False
    for line in text.splitlines():
        key, _, value = line.partition("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            agents = [] if ruled else agents
            ruled = False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            ruled = True
            _add(groups, agents, (key == "allow", value))
    return groups.get(PRODUCT, groups.get("*", []))


def allowed(found: Rules, url: str) -> bool:
    """Whether the rules let ``url`` be fetched: the longest matching pattern decides, allow on a tie."""
    parts = urlsplit(url)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    matching = [
        (len(pattern), allow)
        for allow, pattern in found
        if re.match(re.escape(pattern).replace(r"\*", ".*").replace(r"\$", "$"), path)
    ]
    return max(matching, default=(0, True))[1]


class _Stay(urllib.request.HTTPRedirectHandler):
    """Hands a redirect back, so its target is checked before it is asked."""

    def redirect_request(self, *args: object) -> None:
        return None


def _open(request: urllib.request.Request) -> Any:
    return urllib.request.build_opener(_Stay).open(request, timeout=60)


@dataclass(frozen=True)
class Fetched:
    """A site's last answer for an address."""

    url: str
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def challenged(self) -> bool:
        return "cf-mitigated" in self.headers

    @property
    def read(self) -> bool:
        return 200 <= self.status < 300 and not self.challenged


class Reader:
    def __init__(self, entries: list[site_terms.Entry], open_url: Opener = _open, pause: float = PAUSE) -> None:
        self.entries = entries
        self.open_url = open_url
        self.pause = pause
        self.robots: dict[str, Rules] = {}

    def _ask(self, url: str) -> tuple[int, dict[str, str], bytes]:
        time.sleep(self.pause)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with self.open_url(request) as response:
                return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
        except urllib.error.HTTPError as error:
            return error.code, {k.lower(): v for k, v in error.headers.items()}, b""

    def _robots_file(self, url: str, redirects: int = 5) -> tuple[int, bytes]:
        """A robots.txt, after any redirects, as RFC 9309 asks. None is followed to a refused site."""
        status, headers, body = self._ask(url)
        if status in (301, 302, 303, 307, 308) and "location" in headers and redirects:
            target = urllib.parse.urljoin(url, headers["location"])
            if refused := site_terms.refusal(target, self.entries):
                raise NotAsked(refused)
            return self._robots_file(target, redirects - 1)
        return status, body

    def _rules(self, url: str) -> Rules:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self.robots:
            status, body = self._robots_file(f"{origin}/robots.txt")
            if 200 <= status < 300:
                self.robots[origin] = rules(body.decode("utf-8", "replace"))
            elif 400 <= status < 500 and status != 429:
                # No robots.txt, as RFC 9309 and the Filament catalog read it.
                self.robots[origin] = []
            else:
                raise NotAsked(f"its robots.txt answered {status}")
        return self.robots[origin]

    def fetch(self, url: str, redirects: int = 5) -> Fetched:
        """What the site answered for ``url``, after any redirects, each checked like the first."""
        if refused := site_terms.refusal(url, self.entries):
            raise NotAsked(refused)
        if urlsplit(url).scheme != "https":
            raise NotAsked("not an https address")
        if not allowed(self._rules(url), url):
            raise NotAsked("its robots.txt disallows it")
        status, headers, body = self._ask(url)
        if status in (301, 302, 303, 307, 308) and "location" in headers and redirects:
            return self.fetch(urllib.parse.urljoin(url, headers["location"]), redirects - 1)
        return Fetched(url, status, headers, body)

    def read(self, url: str) -> str:
        """What the site said of ``url``, as one line beginning ``read`` when it was read."""
        got = self.fetch(url)
        said = f"{got.url} answered {got.status}, {got.headers.get('content-type', 'no type')}, {len(got.body)} bytes"
        return f"{'read' if got.read else 'not read'}: {said}" + (", challenged" if got.challenged else "")


def check(reader: Reader, urls: list[str]) -> bool:
    """Prints a line for each address, and says whether every one was read."""
    every = True
    for url in urls:
        try:
            line = reader.read(url)
        except NotAsked as reason:
            line = f"not asked: {url}: {reason}"
        except OSError as error:
            line = f"not read: {url}: {error}"
        print(line, flush=True)
        every = every and line.startswith("read: ")
    return every


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit("usage: python -m scripts.check_access <url>...")
    return 0 if check(Reader(site_terms.load()), sys.argv[1:]) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
