"""Shared collector plumbing: date window, polite HTTP client, Jina Reader, date parsing.

Politeness (TDD §7.3): identifiable User-Agent, robots.txt checked before direct page
fetches, at most one request per second per host (Jina Reader: one per 3.5 s, its free
keyless limit is 20 requests/minute), retries with backoff on network errors and 5xx.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from dateutil import parser as dateparser
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from radar.weeks import Week, to_vienna

USER_AGENT = "FintechRadar/1.0 (+https://github.com/fintech-radar/fintech-radar)"
JINA_BASE = "https://r.jina.ai/"
JINA_HOST = "r.jina.ai"
HOST_INTERVAL_S = 1.0
JINA_INTERVAL_S = 3.5


class CollectError(Exception):
    """A source could not be read (after retries)."""


# --------------------------------------------------------------------------- window


@dataclass(frozen=True)
class Window:
    """Inclusive date range in Europe/Vienna (one ISO week, or several for the backfill)."""

    start: date
    end: date

    @classmethod
    def of_week(cls, week: Week) -> Window:
        return cls(week.start, week.end)

    @classmethod
    def of_weeks(cls, weeks: list[Week]) -> Window:
        return cls(min(w.start for w in weeks), max(w.end for w in weeks))

    def contains(self, day: date | None) -> bool:
        return day is not None and self.start <= day <= self.end

    def __str__(self) -> str:
        return f"{self.start.isoformat()}..{self.end.isoformat()}"


# --------------------------------------------------------------------------- URLs

_TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|ref_src|igshid|_hs.*|af_.*)$", re.I)


def canonical_url(url: str, base: str | None = None) -> str:
    """Absolute URL without fragment, tracking parameters or a trailing ``?``."""
    if base:
        url = urljoin(base, url)
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k)]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", urlencode(query), ""))


# --------------------------------------------------------------------------- dates

_MONTHS = {
    "jan": 1, "januar": 1, "january": 1, "jänner": 1, "feb": 2, "februar": 2, "february": 2,
    "mar": 3, "mär": 3, "märz": 3, "march": 3, "apr": 4, "april": 4, "may": 5, "mai": 5,
    "jun": 6, "juni": 6, "june": 6, "jul": 7, "juli": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "okt": 10, "oktober": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "dez": 12, "dezember": 12, "december": 12,
}  # fmt: skip
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_PATTERNS = [
    # 2026-12-08 (also the date part of ISO timestamps)
    re.compile(r"\b(?P<y>20\d\d)-(?P<m>\d{1,2})-(?P<d>\d{1,2})(?!\d)"),
    # 8 December 2026 · 08. Dez. 2026 · 10 Dec (year optional)
    re.compile(rf"\b(?P<d>\d{{1,2}})\.?\s+(?P<mon>{_MONTH_ALT})\.?(?:,?\s+(?P<y>20\d\d))?(?![a-zäöü])", re.I),
    # December 8, 2026 · Dec 8 2026
    re.compile(rf"\b(?P<mon>{_MONTH_ALT})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>20\d\d)\b", re.I),
    # 14.10.2026 (European numeric)
    re.compile(r"\b(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>20\d\d)\b"),
]


@dataclass(frozen=True)
class DateMatch:
    day: date
    start: int
    end: int


def find_dates(text: str, today: date) -> list[DateMatch]:
    """All dates in ``text`` in reading order. A missing year means the most recent such day
    on or before ``today`` (listing pages often show "10 Dec")."""
    found: list[DateMatch] = []
    taken: list[tuple[int, int]] = []
    for pat in _DATE_PATTERNS:
        for m in pat.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            g = m.groupdict()
            month = _MONTHS[g["mon"].lower()] if g.get("mon") else int(g["m"])
            try:
                if g.get("y"):
                    day = date(int(g["y"]), month, int(g["d"]))
                else:
                    day = date(today.year, month, int(g["d"]))
                    if day > today + timedelta(days=1):
                        day = date(today.year - 1, month, int(g["d"]))
            except ValueError:
                continue
            found.append(DateMatch(day, m.start(), m.end()))
            taken.append((m.start(), m.end()))
    return sorted(found, key=lambda d: d.start)


def parse_datetime(value: str | None) -> date | None:
    """A machine-readable timestamp (RSS, meta tags, Jina header) as a Europe/Vienna date."""
    if not value:
        return None
    try:
        dt = dateparser.parse(value)
    except (ValueError, OverflowError):
        return None
    if dt is None:
        return None
    if isinstance(dt, datetime) and dt.tzinfo is not None:
        return to_vienna(dt).date()
    return dt.date()


# --------------------------------------------------------------------------- HTTP


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500 or exc.response.status_code == 429
    return isinstance(exc, httpx.TransportError)


@dataclass
class Page:
    url: str
    text: str
    title: str = ""
    published: date | None = None


class Http:
    """One polite HTTP client shared by all collectors of a run (thread-safe pacing)."""

    def __init__(self, timeout_s: float = 30, transport: httpx.BaseTransport | None = None,
                 check_robots: bool = True, pace: bool = True) -> None:
        self.client = httpx.Client(
            timeout=timeout_s, follow_redirects=True, transport=transport,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en;q=1.0, de;q=0.8"},
        )
        self.check_robots = check_robots
        self.pace = pace
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._delay: dict[str, float] = {}  # robots.txt Crawl-delay per host
        self._lock = threading.Lock()
        self.requests = 0

    def close(self) -> None:
        self.client.close()

    # -- pacing and robots

    def _wait_turn(self, host: str) -> None:
        if not self.pace:
            return
        interval = JINA_INTERVAL_S if host == JINA_HOST else max(HOST_INTERVAL_S, self._delay.get(host, 0.0))
        with self._lock:
            now = time.monotonic()
            ready = self._last.get(host, 0.0) + interval
            self._last[host] = max(now, ready)
        if ready > now:
            time.sleep(ready - now)

    def allowed(self, url: str) -> bool:
        if not self.check_robots:
            return True
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                r = self._send(origin + "/robots.txt")
                if r.status_code >= 400:
                    rp = None  # no robots.txt (or unreadable) = no restrictions
                else:
                    rp.parse(r.text.splitlines())
                    delay = rp.crawl_delay(USER_AGENT)
                    if delay:
                        self._delay[parts.netloc] = min(float(delay), 30.0)
            except (httpx.HTTPError, CollectError):
                rp = None
            self._robots[origin] = rp
        rp = self._robots[origin]
        return rp is None or rp.can_fetch(USER_AGENT, url)

    # -- requests

    @retry(retry=retry_if_exception(_retryable), stop=stop_after_attempt(3),
           wait=wait_exponential(multiplier=2, min=2, max=20), reraise=True)
    def _send(self, url: str, headers: dict[str, str] | None = None,
              params: dict | None = None) -> httpx.Response:
        self._wait_turn(urlsplit(url).netloc)
        self.requests += 1
        r = self.client.get(url, headers=headers, params=params)
        if r.status_code >= 500 or r.status_code == 429:
            r.raise_for_status()
        return r

    def get(self, url: str, headers: dict[str, str] | None = None, params: dict | None = None,
            robots: bool = True) -> httpx.Response:
        """GET with retries; raises CollectError on 4xx, disallowed robots or network failure."""
        if robots and not self.allowed(url):
            raise CollectError(f"robots.txt disallows {url}")
        try:
            r = self._send(url, headers=headers, params=params)
        except httpx.HTTPError as exc:
            raise CollectError(f"{type(exc).__name__} for {url}: {exc}") from exc
        if r.status_code >= 400:
            raise CollectError(f"HTTP {r.status_code} for {url}")
        return r

    def jina(self, url: str) -> Page:
        """Read a page as markdown through Jina Reader (renders JavaScript, reads PDFs)."""
        r = self.get(JINA_BASE + url, headers={"Accept": "text/plain", "X-Return-Format": "markdown"},
                     robots=False)
        return parse_jina(url, r.text)


_JINA_HEADER = re.compile(r"^(Title|URL Source|Published Time|Markdown Content):\s?(.*)$")


def parse_jina(url: str, raw: str) -> Page:
    """Split Jina Reader's plain-text answer into its header fields and the markdown body."""
    title, published, body_start = "", None, 0
    lines = raw.splitlines()
    for i, line in enumerate(lines[:12]):
        m = _JINA_HEADER.match(line)
        if not m:
            continue
        key, value = m.groups()
        if key == "Title":
            title = value.strip()
        elif key == "Published Time":
            published = parse_datetime(value.strip())
        elif key == "Markdown Content":
            body_start = i + 1
            break
    return Page(url=url, text="\n".join(lines[body_start:]).strip(), title=title, published=published)


# --------------------------------------------------------------------------- HTML → text

_META_DATE = re.compile(
    r"""<meta[^>]+(?:property|name|itemprop)=["'](?:article:published_time|og:published_time|"""
    r"""datePublished|date|publish[_-]?date|pubdate|dc\.date)["'][^>]*content=["']([^"']+)["']""",
    re.I,
)
_META_DATE_REV = re.compile(
    r"""<meta[^>]+content=["']([^"']+)["'][^>]*(?:property|name|itemprop)=["'](?:article:published_time|"""
    r"""og:published_time|datePublished|publish[_-]?date)["']""",
    re.I,
)
_JSONLD_DATE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')
_TIME_TAG = re.compile(r"<time[^>]+datetime=[\"']([^\"']+)[\"']", re.I)


def html_published_date(html: str) -> date | None:
    """Publication date from page metadata: meta tags, JSON-LD, then the first <time>."""
    for pat in (_META_DATE, _META_DATE_REV, _JSONLD_DATE, _TIME_TAG):
        m = pat.search(html)
        if m and (d := parse_datetime(m.group(1))):
            return d
    return None


_A_TAG = re.compile(r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
_DROP_BLOCKS = re.compile(r"<(script|style|noscript|svg|head)\b.*?</\1>", re.I | re.S)
_BLOCK_TAGS = re.compile(r"</?(p|div|li|ul|ol|h[1-6]|br|tr|section|article|header|footer|time)\b[^>]*>", re.I)
_ANY_TAG = re.compile(r"<[^>]+>")
_TIME_TAG_FULL = re.compile(r"<time[^>]+datetime=[\"']([^\"']+)[\"'][^>]*>.*?</time>", re.I | re.S)


def html_to_markdownish(html: str) -> str:
    """Crude HTML → text that keeps links as ``[text](href)`` and block breaks as newlines.
    Enough for listing pages and for RSS bodies; articles are read through Jina Reader."""
    import html as _html

    s = _DROP_BLOCKS.sub(" ", html)
    s = _TIME_TAG_FULL.sub(lambda m: f" {m.group(1)} ", s)  # keep machine dates of <time> tags

    def _link(m: re.Match) -> str:
        inner = _ANY_TAG.sub(" ", m.group(2))
        inner = re.sub(r"\s+", " ", _html.unescape(inner)).strip()
        return f"[{inner}]({m.group(1)})"

    s = _A_TAG.sub(_link, s)
    s = _BLOCK_TAGS.sub("\n", s)
    s = _ANY_TAG.sub(" ", s)
    s = _html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()
