"""Polite HTTP fetcher: identifying User-Agent, per-host rate limit, robots.txt check.

No proxies, no UA spoofing, no anti-bot evasion. A blocked source is reported
to the manual queue instead of being worked around.
"""
from __future__ import annotations

import os
import time
import urllib.parse
import urllib.robotparser

import requests

CONTACT = os.environ.get("CONTACT_EMAIL", "")
UA = "news-scenario-sim/0.1 (+https://github.com/astrea-47/news-scenario-sim" + (f"; {CONTACT}" if CONTACT else "") + ")"


class Blocked(Exception):
    """Source refused us (robots.txt, 401/403/429, paywall). Goes to manual queue."""


class Fetcher:
    def __init__(self, min_interval: float = 2.0, timeout: float = 20.0):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.min_interval = min_interval
        self.timeout = timeout
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def allowed(self, url: str) -> bool:
        p = urllib.parse.urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        rp = self._robots.get(base)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self._raw_get(base + "/robots.txt")
                if r.status_code in (401, 403):
                    rp.disallow_all = True
                elif r.status_code >= 400:
                    rp.allow_all = True
                else:
                    rp.parse(r.text.splitlines())
            except requests.RequestException:
                rp.allow_all = True
            self._robots[base] = rp
        return rp.can_fetch(UA, url)

    def _raw_get(self, url: str, **kw) -> requests.Response:
        host = urllib.parse.urlsplit(url).netloc
        wait = self.min_interval - (time.monotonic() - self._last.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        try:
            return self.s.get(url, timeout=self.timeout, **kw)
        finally:
            self._last[host] = time.monotonic()

    def get(self, url: str, check_robots: bool = True, **kw) -> requests.Response:
        if check_robots and not self.allowed(url):
            raise Blocked(f"robots.txt disallows {url}")
        r = self._raw_get(url, **kw)
        if r.status_code in (401, 402, 403, 429, 451):
            raise Blocked(f"HTTP {r.status_code} {url}")
        r.raise_for_status()
        return r
