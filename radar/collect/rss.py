"""RSS/Atom collector (TDD §7.3).

Entries whose publication date falls inside the window become candidates. When the feed
only carries a teaser, the full article is read through Jina Reader (Firecrawl as fallback).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import feedparser

from radar.collect.base import (
    CollectError,
    Http,
    Window,
    canonical_url,
    html_to_markdownish,
    parse_datetime,
    read_page,
)
from radar.models import Candidate, SourceType, content_hash

TEASER_CHARS = 600  # shorter feed bodies are treated as teasers


@dataclass
class FeedEntry:
    url: str
    title: str
    published: date | None
    body: str


@dataclass
class RssResult:
    candidates: list[Candidate] = field(default_factory=list)
    entries_total: int = 0
    newest: date | None = None  # newest entry date in the feed (staleness check)
    errors: list[str] = field(default_factory=list)


def parse_feed(raw: bytes | str, base_url: str = "") -> list[FeedEntry]:
    feed = feedparser.parse(raw)
    if feed.bozo and not feed.entries:
        raise CollectError(f"not a valid feed: {feed.get('bozo_exception')}")
    out = []
    for e in feed.entries:
        link = e.get("link") or e.get("id") or ""
        if not link.startswith("http"):
            continue
        published = parse_datetime(e.get("published") or e.get("updated") or e.get("created"))
        if e.get("content"):
            body_html = max((c.get("value", "") for c in e.content), key=len)
        else:
            body_html = e.get("summary", "")
        out.append(FeedEntry(
            url=canonical_url(link, base_url),
            title=(e.get("title") or "").strip(),
            published=published,
            body=html_to_markdownish(body_html),
        ))
    return out


def collect_rss(company: str, feed_url: str, window: Window, http: Http,
                fetch_full: bool = True, max_items: int | None = None) -> RssResult:
    res = RssResult()
    r = http.get(feed_url)
    entries = parse_feed(r.content, feed_url)
    res.entries_total = len(entries)
    dated = [e.published for e in entries if e.published]
    res.newest = max(dated) if dated else None
    in_window = [e for e in entries if window.contains(e.published)]
    if max_items is not None:
        in_window = in_window[:max_items]
    for e in in_window:
        text = e.body
        if fetch_full and len(text) < TEASER_CHARS:
            try:
                page = read_page(e.url, http)
                if len(page.text) > len(text):
                    text = page.text
            except CollectError as exc:
                res.errors.append(f"full text for {e.url}: {exc}")
        res.candidates.append(Candidate(
            company=company, source_type=SourceType.rss, url=e.url, title=e.title,
            published=e.published, text=text, content_hash=content_hash(text),
        ))
    return res
