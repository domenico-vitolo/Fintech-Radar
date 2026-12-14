"""Newsroom listing + article fetch (TDD §7.3).

1. The listing page is read as markdown: through Jina Reader (``fetch: jina``, renders
   JavaScript) or as plain HTML (``fetch: http``). ``fetch: firecrawl`` uses Jina until the
   Firecrawl key exists (milestone 6). If the first reader fails or finds no article links,
   the other free reader is tried.
2. Article links are the links matching the company's ``article_pattern``.
3. Dates are parsed with code from the listing: inside the link text, or the nearest date
   before/after the link (``date_position``). If the listing has no dates at all, the
   newest links are opened and their publication date is read from the article page.
   (The Flash-Lite listing fallback of TDD §7.3 comes with the LLM in milestone 3.)
4. Articles inside the window are read through Jina Reader (max ``max_articles`` per run).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from radar.collect.base import (
    CollectError,
    DateMatch,
    Http,
    Page,
    Window,
    canonical_url,
    find_dates,
    html_published_date,
    html_to_markdownish,
)
from radar.models import HEADLINE_ONLY, Candidate, SourceType, content_hash
from radar.weeks import now_vienna

_LINK_END = re.compile(r"\]\(\s*(https?://[^)\s]+|/[^)\s]*)(?:\s+\"[^\"]*\")?\s*\)")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_HEADING_SPLIT = re.compile(r"#{2,6}\s+")
ARTICLE_TOP_CHARS = 1500
MIN_ARTICLE_CHARS = 40  # less than this = the article could not be read
MIN_HEADLINE_CHARS = 25  # a headline this long says enough to classify the item
# bot-check / error pages returned instead of the article (Cloudflare, Akamai, ...)
_BLOCKED = re.compile(r"just a moment|attention required|access denied|verify you are (a )?human|"
                      r"enable javascript and cookies|checking your browser|cf-chl|captcha|"
                      r"request (was )?blocked|403 forbidden", re.I)


def looks_blocked(title: str, text: str) -> bool:
    """A challenge or error page instead of an article (short page with a typical phrase)."""
    return bool(_BLOCKED.search(title or "")) or (len(text) < 1500 and bool(_BLOCKED.search(text[:1500])))
GENERIC_LINK_TEXT = {
    "", "featured", "more", "read more", "see more", "read article", "read release", "learn more",
    "mehr", "mehr erfahren", "weiterlesen", "zur mitteilung", "zum artikel",
}


@dataclass
class Link:
    url: str
    text: str
    start: int
    end: int


@dataclass
class ListingItem:
    url: str
    title: str
    date: date | None = None


@dataclass
class NewsroomResult:
    candidates: list[Candidate] = field(default_factory=list)
    reader: str = ""
    links_found: int = 0
    dated: int = 0
    in_window: int = 0
    articles_read: int = 0
    errors: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- listing parsing


def markdown_links(md: str) -> list[Link]:
    """``[text](url)`` links, including image-wrapped ones (``[![img](src) text](url)``)."""
    links = []
    for m in _LINK_END.finditer(md):
        close = m.start()
        depth, i = 0, close
        while i >= 0:
            ch = md[i]
            if ch == "]":
                depth += 1
            elif ch == "[":
                depth -= 1
                if depth == 0:
                    break
            i -= 1
        if i < 0:
            continue
        links.append(Link(url=m.group(1), text=md[i + 1 : close], start=i, end=m.end()))
    return links


def clean_title(text: str, today: date) -> str:
    """Link text → headline: drop images, keep the part after the last markdown heading
    marker, strip dates, markdown emphasis and whitespace."""
    t = _IMAGE.sub(" ", text)
    parts = _HEADING_SPLIT.split(t)
    if len(parts) > 1:
        t = parts[-1] if parts[-1].strip() else parts[-2]
    t = re.sub(r"[*_`]+", "", t)
    for d in reversed(find_dates(t, today)):
        t = t[: d.start] + " " + t[d.end :]
    return re.sub(r"\s+", " ", t).strip(" -–|·")


def parse_listing(md: str, base_url: str, article_pattern: str | None, date_position: str = "inside",
                  today: date | None = None) -> list[ListingItem]:
    """Article links in page order (one per URL), each with a date if the listing shows one."""
    today = today or now_vienna().date()
    pattern = re.compile(article_pattern) if article_pattern else None
    listing = canonical_url(base_url)
    dates = find_dates(md, today)

    links: list[Link] = []
    for link in markdown_links(md):
        url = canonical_url(link.url, base_url)
        if url == listing or (pattern and not pattern.search(url)):
            continue
        if not pattern and not url.startswith(listing):
            continue
        links.append(Link(url, link.text, link.start, link.end))

    def _inside(link: Link) -> date | None:
        for d in dates:
            if link.start <= d.start and d.end <= link.end:
                return d.day
        return None

    def _between(lo: int, hi: int, nearest_first: bool) -> date | None:
        hits: list[DateMatch] = [d for d in dates if lo <= d.start and d.end <= hi]
        if not hits:
            return None
        return hits[-1].day if nearest_first else hits[0].day

    items: dict[str, ListingItem] = {}
    for idx, link in enumerate(links):
        day = _inside(link)
        if day is None and date_position == "before":
            prev_end = next((p.end for p in reversed(links[:idx]) if p.url != link.url), 0)
            day = _between(prev_end, link.start, nearest_first=True)
        elif day is None and date_position == "after":
            nxt = next((n.start for n in links[idx + 1 :] if n.url != link.url), len(md))
            day = _between(link.end, nxt, nearest_first=False)
        title = clean_title(link.text, today)
        if title.lower() in GENERIC_LINK_TEXT:
            title = ""
        item = items.get(link.url)
        if item is None:
            items[link.url] = ListingItem(link.url, title, day)
        else:
            if len(title) > len(item.title):
                item.title = title
            item.date = item.date or day
    for item in items.values():
        item.title = item.title or slug_title(item.url)
    return list(items.values())


def slug_title(url: str) -> str:
    """Fallback headline from the URL's last path part: ``raisin-launcht-x/`` → "Raisin launcht x"."""
    slug = url.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
    slug = re.sub(r"\.(pdf|html?|aspx)$", "", slug, flags=re.I)
    words = re.sub(r"^\d+[-_]", "", slug).replace("_", " ").replace("-", " ").strip()
    return words[:1].upper() + words[1:]


def pick_title(page_title: str, listing_title: str) -> str:
    """The article page's title, without a trailing " | Site" part; the listing headline when
    the page has no real title (PDFs report their file name)."""
    t = page_title.strip()
    if " | " in t and len(t.rsplit(" | ", 1)[1]) <= 40:
        t = t.rsplit(" | ", 1)[0].strip()
    if not t or re.search(r"\.pdf$", t, re.I):
        return listing_title
    return t


# --------------------------------------------------------------------------- fetching


def read_listing(url: str, mode: str, http: Http) -> tuple[str, str]:
    """Return (markdown, reader used). Raises CollectError if the reader fails."""
    if mode == "http":
        r = http.get(url)
        return html_to_markdownish(r.text), "http"
    return http.jina(url).text, "jina"  # "jina", and "firecrawl" until milestone 6


def read_article(url: str, http: Http, today: date | None = None) -> Page:
    """Article text via Jina Reader; the date from its header, else from the page metadata."""
    page = http.jina(url)
    if page.published is None and not url.lower().endswith(".pdf"):
        try:
            page.published = html_published_date(http.get(url).text)
        except CollectError:
            pass
    if page.published is None:  # last resort: the first date near the top of the article
        top = find_dates(page.text[:ARTICLE_TOP_CHARS], today or now_vienna().date())
        page.published = top[0].day if top else None
    return page


def collect_newsroom(company: str, listing_url: str, mode: str, article_pattern: str | None,
                     date_position: str, window: Window, http: Http, max_articles: int = 15,
                     read_articles: bool = True, today: date | None = None) -> NewsroomResult:
    res = NewsroomResult()
    primary = "http" if mode == "http" else "jina"
    items: list[ListingItem] = []
    for reader in (primary, "jina" if primary == "http" else "http"):
        try:
            md, res.reader = read_listing(listing_url, reader, http)
        except CollectError as exc:
            res.errors.append(f"listing via {reader}: {exc}")
            continue
        items = parse_listing(md, listing_url, article_pattern, date_position, today)
        if items:
            break
        res.errors.append(f"listing via {reader}: no article links found")
    if not items:
        raise CollectError("; ".join(res.errors) or "no article links found")
    res.links_found = len(items)
    res.dated = sum(1 for i in items if i.date)

    pages: dict[str, Page] = {}
    if res.dated == 0:
        # No dates on the listing: open the newest links and use the article page dates.
        for item in items[:max_articles]:
            try:
                page = read_article(item.url, http, today)
            except CollectError as exc:
                res.errors.append(f"article {item.url}: {exc}")
                continue
            pages[item.url] = page
            item.date = page.published
        res.dated = sum(1 for i in items if i.date)

    hits = sorted((i for i in items if window.contains(i.date)), key=lambda i: i.date, reverse=True)
    res.in_window = len(hits)
    for item in hits[:max_articles]:
        page = pages.get(item.url)
        if page is None and read_articles:
            try:
                page = read_article(item.url, http, today)
            except CollectError as exc:
                res.errors.append(f"article {item.url}: {exc}")
        if page is not None:
            res.articles_read += 1
        text = page.text if page else ""
        title = pick_title(page.title if page else "", item.title)
        unreadable = len(text.strip()) < MIN_ARTICLE_CHARS or looks_blocked(page.title if page else "", text)
        if read_articles and unreadable:
            if len(item.title) >= MIN_HEADLINE_CHARS:
                # unreadable article (image-only PDF, bot check): the listing headline is the text
                res.errors.append(f"article {item.url}: no readable text, using the listing headline")
                title = item.title
                text = f"{HEADLINE_ONLY}\n\n{item.title}"
            else:  # never pass a bot-check page on; empty text = extract_failed, retried next run
                res.errors.append(f"article {item.url}: no readable text")
                title, text = item.title or title, ""
        res.candidates.append(Candidate(
            company=company, source_type=SourceType.newsroom, url=item.url, title=title,
            published=item.date, text=text, content_hash=content_hash(text) if text else "",
        ))
    return res
