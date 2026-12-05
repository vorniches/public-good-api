"""Shared polite HTTP client.

Rules (master plan, section 6):
- honest User-Agent with the repository URL;
- a minimum delay between requests to the same host (x5region.ru: 5 s, others: 1 s);
- retries with backoff on 403, 429 and 5xx; for x5region.ru a 403 waits 20 s;
- a 404 is returned at once, never retried;
- robots.txt is followed, and a few hosts and paths are never requested at all.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

REPOSITORY_URL = os.environ.get(
    "PUBLIC_GOOD_CONTACT_URL", "https://github.com/vorniches/public-good-api"
)
USER_AGENT = f"public-good-api/0.1 (+{REPOSITORY_URL})"

X5_HOST = "x5region.ru"
FUND_HOST = "xn--80adk2ars2a3a.xn--p1ai"  # выручаем.рф
FUND_API_HOST = "api." + FUND_HOST

HOST_DELAYS: dict[str, float] = {X5_HOST: 5.0}
DEFAULT_DELAY = 1.0
RETRY_STATUSES = frozenset({403, 429, 500, 502, 503, 504})
HOST_403_WAIT: dict[str, float] = {X5_HOST: 20.0}
MAX_RETRIES = 3
BACKOFF_BASE = 2.0


class ForbiddenURL(Exception):
    """The URL must not be requested: project rule or robots.txt."""


def check_project_rules(url: str) -> None:
    """Raise ForbiddenURL for URLs the project never requests."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in (FUND_API_HOST, "api.выручаем.рф"):
        raise ForbiddenURL(f"the fund API host is excluded by its robots.txt: {url}")
    if host == "tochno.st" and parts.path.startswith("/api/"):
        raise ForbiddenURL(f"tochno.st /api/ is excluded by its robots.txt: {url}")
    if host in (FUND_HOST, "выручаем.рф") and parts.query:
        raise ForbiddenURL(f"query strings are excluded on the fund site: {url}")


# robots.txt -------------------------------------------------------------------


@dataclass
class RobotsRules:
    """robots.txt rules for one user agent group, with '*' and '$' wildcards.

    The longest matching rule wins; on a tie, Allow wins (RFC 9309).
    """

    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)

    @classmethod
    def parse(cls, text: str, agent: str = "public-good-api") -> RobotsRules:
        groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
        agents: list[str] = []
        rules: list[tuple[bool, str]] = []
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if not last_was_agent and (agents or rules):
                    groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(value.lower())
                last_was_agent = True
            elif key in ("allow", "disallow"):
                last_was_agent = False
                if value:
                    rules.append((key == "allow", value))
            else:
                last_was_agent = False
        if agents or rules:
            groups.append((agents, rules))

        agent = agent.lower()
        specific = [r for a, r in groups if any(x != "*" and x in agent for x in a)]
        if specific:
            return cls([rule for group in specific for rule in group])
        return cls([rule for a, r in groups if "*" in a for rule in r])

    @staticmethod
    def _matches(pattern: str, path: str) -> bool:
        anchored = pattern.endswith("$")
        body = pattern[:-1] if anchored else pattern
        regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in body)
        return re.match(regex + ("$" if anchored else ""), path) is not None

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best: tuple[int, bool] | None = None
        for allow, pattern in self.rules:
            if self._matches(pattern, path):
                candidate = (len(pattern), allow)
                if best is None or candidate > best:
                    best = candidate
        return True if best is None else best[1]


# Client -----------------------------------------------------------------------


class PoliteClient:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        host_delays: dict[str, float] | None = None,
        default_delay: float = DEFAULT_DELAY,
        max_retries: int = MAX_RETRIES,
        respect_robots: bool = True,
        timeout: float = 60.0,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._client = httpx.Client(
            transport=transport,
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(timeout, connect=20.0),
            follow_redirects=True,
        )
        self._sleep = sleep
        self._clock = clock
        self._host_delays = HOST_DELAYS if host_delays is None else host_delays
        self._default_delay = default_delay
        self._max_retries = max_retries
        self._respect_robots = respect_robots
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, RobotsRules] = {}
        self._log = log or (lambda _msg: None)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # delays and robots

    def delay_for(self, host: str) -> float:
        return self._host_delays.get(host, self._default_delay)

    def _wait_turn(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            remaining = self.delay_for(host) - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def _robots_for(self, url: str) -> RobotsRules:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rules = RobotsRules()
            try:
                with self._open_raw("GET", origin + "/robots.txt", {}) as resp:
                    body = resp.read()
                    ctype = resp.headers.get("content-type", "")
                    # 4xx means no rules. Some hosts serve an HTML shell instead of robots.txt.
                    if resp.status_code == 200 and "html" not in ctype:
                        rules = RobotsRules.parse(body.decode("utf-8", errors="replace"))
            except httpx.HTTPError as exc:
                self._log(f"robots.txt unavailable for {origin}: {exc}; no rules applied")
            self._robots[origin] = rules
        return self._robots[origin]

    def check(self, url: str) -> None:
        check_project_rules(url)
        if self._respect_robots and not self._robots_for(url).allowed(url):
            raise ForbiddenURL(f"disallowed by robots.txt: {url}")

    # requests

    def _retry_wait(self, host: str, status: int | None, attempt: int, resp=None) -> float:
        if status == 403 and host in HOST_403_WAIT:
            return HOST_403_WAIT[host]
        if status == 429 and resp is not None:
            retry_after = resp.headers.get("retry-after", "")
            if retry_after.isdigit():
                return min(float(retry_after), 300.0)
        return BACKOFF_BASE * (2**attempt)

    @contextmanager
    def _open_raw(self, method: str, url: str, headers: dict[str, str]) -> Iterator[httpx.Response]:
        host = (urlsplit(url).hostname or "").lower()
        attempt = 0
        while True:
            self._wait_turn(host)
            try:
                request = self._client.build_request(method, url, headers=headers)
                resp = self._client.send(request, stream=True)
            except httpx.TransportError as exc:
                if attempt >= self._max_retries:
                    raise
                wait = self._retry_wait(host, None, attempt)
                self._log(f"{method} {url}: {exc!r}; retry in {wait:.0f} s")
                self._sleep(wait)
                attempt += 1
                continue
            if resp.status_code in RETRY_STATUSES and attempt < self._max_retries:
                wait = self._retry_wait(host, resp.status_code, attempt, resp)
                resp.close()
                self._log(f"{method} {url}: HTTP {resp.status_code}; retry in {wait:.0f} s")
                self._sleep(wait)
                attempt += 1
                continue
            try:
                yield resp
            finally:
                resp.close()
            return

    @contextmanager
    def open(
        self, method: str, url: str, headers: dict[str, str] | None = None
    ) -> Iterator[httpx.Response]:
        """Send a request after the project and robots checks; yield a streaming response."""
        self.check(url)
        with self._open_raw(method, url, headers or {}) as resp:
            yield resp

    def get(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
        with self.open("GET", url, headers) as resp:
            resp.read()
            return resp
