"""Collector tests on saved (trimmed) sample pages; no network (TDD §14)."""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from radar.collect import collect_all, collect_company
from radar.collect.appstore import collect_appstore
from radar.collect.base import (
    FIRECRAWL_URL,
    REPO_URL,
    USER_AGENT,
    CollectError,
    Http,
    Window,
    canonical_url,
    find_dates,
    html_published_date,
    html_to_markdownish,
    parse_datetime,
    parse_firecrawl,
    parse_jina,
    read_page,
)
from radar.collect.newsroom import collect_newsroom, markdown_links, parse_listing, pick_title
from radar.collect.rss import collect_rss, parse_feed
from radar.config import Company, load_config
from radar.models import AppStoreSnapshot, SourceType
from radar.weeks import Week

FIX = Path(__file__).parent / "fixtures" / "collect"
W50 = Window.of_week(Week.parse("2026-W50"))  # 7–13 Dec 2026
TODAY = date(2026, 12, 14)


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- fake network


class FakeWeb:
    """Routes requests to fixture files. ``r.jina.ai/<url>`` is served from ``jina`` routes."""

    def __init__(self, pages: dict[str, tuple[int, str]] | None = None,
                 jina: dict[str, tuple[int, str]] | None = None, robots: str = "",
                 firecrawl: dict[str, tuple[int, dict]] | None = None) -> None:
        self.pages = pages or {}
        self.jina = jina or {}
        self.firecrawl = firecrawl or {}  # target url -> (status, response JSON)
        self.robots = robots
        self.calls: list[str] = []
        self.firecrawl_calls: list[tuple[str, dict]] = []  # (target url, headers)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        if url == FIRECRAWL_URL:
            body = json.loads(request.content)
            self.firecrawl_calls.append((body["url"], dict(request.headers)))
            status, payload = self.firecrawl.get(body["url"], (200, {"success": True, "data": {
                "markdown": "", "metadata": {"statusCode": 404}}}))
            return httpx.Response(status, json=payload)
        if url.startswith("https://r.jina.ai/"):
            target = url.removeprefix("https://r.jina.ai/")
            status, body = self.jina.get(target, (404, "not found"))
            return httpx.Response(status, text=body)
        if url.endswith("/robots.txt"):
            return httpx.Response(200 if self.robots else 404, text=self.robots)
        base = url.split("?")[0] if url.split("?")[0] in self.pages else url
        status, body = self.pages.get(base, (404, "not found"))
        return httpx.Response(status, text=body)


def make_http(web: FakeWeb, firecrawl_key: str | None = None, max_pages: int = 200) -> Http:
    return Http(transport=httpx.MockTransport(web), pace=False, firecrawl_key=firecrawl_key,
                firecrawl_max_pages=max_pages)


# --------------------------------------------------------------------------- base helpers


def test_window_of_week_and_weeks():
    assert (W50.start, W50.end) == (date(2026, 12, 7), date(2026, 12, 13))
    multi = Window.of_weeks([Week.parse("2026-W50"), Week.parse("2026-W47")])
    assert (multi.start, multi.end) == (date(2026, 11, 16), date(2026, 12, 13))
    assert W50.contains(date(2026, 12, 13)) and not W50.contains(date(2026, 12, 14))
    assert not W50.contains(None)


def test_canonical_url_strips_tracking_and_fragment():
    u = canonical_url("/news/a/?utm_source=x&id=3&fbclid=y#top", "https://Example.com/news/")
    assert u == "https://example.com/news/a/?id=3"
    assert canonical_url("https://example.com") == "https://example.com/"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Product ## Launch 30 November 2026", date(2026, 11, 30)),
        ("December 8, 2026 - 2 min read", date(2026, 12, 8)),
        ("posted 2026-12-09T08:00:00Z", date(2026, 12, 9)),
        ("am 14.10.2026 veröffentlicht", date(2026, 10, 14)),
        ("08. Dez. 2026", date(2026, 12, 8)),
        ("**10 Dec** Trade Republic", date(2026, 12, 10)),  # no year → this year
        ("**20 Dec** last year's news", date(2025, 12, 20)),  # no year, in the future → last year
    ],
)
def test_find_dates(text, expected):
    found = find_dates(text, TODAY)
    assert found and found[0].day == expected


def test_find_dates_ignores_invalid_and_plain_numbers():
    assert find_dates("31 February 2026, version 10.160, 2026 users", TODAY) == []


def test_parse_datetime_converts_to_vienna():
    assert parse_datetime("2026-12-13T23:30:00Z") == date(2026, 12, 14)  # 00:30 Monday in Vienna
    assert parse_datetime("Tue, 01 Dec 2026 18:12:00 -0500") == date(2026, 12, 2)
    assert parse_datetime("garbage") is None and parse_datetime(None) is None


def test_parse_jina_header_and_body():
    page = parse_jina("https://x/", fixture("article.jina.txt"))
    assert page.title.startswith("Klarna's Global Membership")
    assert page.published == date(2026, 12, 10)
    assert page.text.startswith("Sample article body")


def test_html_helpers():
    html = fixture("wise_ceu.html")
    md = html_to_markdownish(html)
    assert "[Wise launches interest & stocks in Austria](/en-CEU/279001" in md
    assert "1-fake" not in md  # scripts removed
    assert "2026-12-09" in md  # <time datetime> kept
    meta = '<meta property="article:published_time" content="2026-12-08T10:00:00+01:00">'
    assert html_published_date(meta) == date(2026, 12, 8)
    assert html_published_date('<script>{"datePublished": "2026-12-07"}</script>') == date(2026, 12, 7)
    assert html_published_date("<p>no date</p>") is None


# --------------------------------------------------------------------------- listing parsing


def test_markdown_links_handle_image_wrapped_links():
    links = markdown_links("[![img](https://cdn/x.png) Title 1 May 2026](https://a.com/n/1/) [b](/rel)")
    assert [lk.url for lk in links] == ["https://cdn/x.png", "https://a.com/n/1/", "/rel"]
    assert links[1].text.startswith("![img]")


def test_parse_listing_dates_inside_links():
    md = parse_jina("u", fixture("revolut_listing.jina.txt")).text
    items = parse_listing(md, "https://www.revolut.com/news/", r"revolut\.com/news/[a-z0-9_-]+/?$",
                          today=TODAY)
    assert [(i.title, i.date) for i in items] == [
        ("Revolut to launch first ATMs in the UK", date(2026, 11, 30)),
        ("Uber and Revolut Pay: Partnership Expansion Delivers Rewarding Payments", date(2026, 12, 9)),
        ("Revolut completes fundraising process", date(2026, 12, 8)),
    ]
    assert items[2].url == "https://www.revolut.com/news/revolut_completes_fundraising_process/"


def test_parse_listing_date_after_link():
    md = parse_jina("u", fixture("klarna_listing.jina.txt")).text
    items = parse_listing(md, "https://www.klarna.com/international/press/",
                          r"klarna\.com/international/press/(?!category/)[a-z0-9-]+/$", "after", TODAY)
    assert [i.date for i in items] == [date(2026, 12, 14), date(2026, 12, 10), date(2026, 12, 8)]
    assert items[1].title == "Klarna's Global Membership Program Reaches 4 Million Members"


def test_parse_listing_date_before_link():
    md = parse_jina("u", fixture("flatex_listing.jina.txt")).text
    items = parse_listing(md, "https://flatexdegiro.com/English/newsroom/news/default.aspx",
                          r"q4cdn\.com/.+\.pdf$", "before", TODAY)
    assert [i.date for i in items] == [date(2026, 12, 9), date(2026, 11, 18), date(2026, 11, 17)]


def test_parse_listing_html_with_time_tags():
    md = html_to_markdownish(fixture("wise_ceu.html"))
    items = parse_listing(md, "https://newsroom.wise.com/en-CEU/", r"newsroom\.wise\.com/en-CEU/\d+-",
                          "before", TODAY)
    assert [(i.date, i.title) for i in items] == [
        (date(2025, 3, 6), "Wise expands in London and Tallinn"),
        (date(2026, 12, 9), "Wise launches interest & stocks in Austria"),
        (date(2026, 10, 28), "Wise brings investment returns to everyday Hungarians"),
    ]
    assert items[1].url == "https://newsroom.wise.com/en-CEU/279001-wise-launches-interest-in-austria/"


def test_parse_listing_without_year_and_default_pattern():
    md = parse_jina("u", fixture("traderepublic_about.jina.txt")).text
    items = parse_listing(md, "https://traderepublic.com/en-de/about",
                          r"assets\.traderepublic\.com/assets/files/.+\.pdf$", today=TODAY)
    assert [i.date for i in items] == [date(2026, 12, 10), date(2026, 12, 8), date(2026, 11, 27)]
    assert items[0].title == "Trade Republic launches in Croatia and Bulgaria with 4 % interest."
    # without a pattern only links below the listing URL count
    assert parse_listing("[a](https://other.com/x) [b](https://s.com/news/b)", "https://s.com/news/",
                         None, today=TODAY)[0].url == "https://s.com/news/b"


def test_generic_link_text_falls_back_to_slug():
    md = "12.11.2026\n\nRaisin launcht X\n\n[Zur Mitteilung](/de-de/presse/raisin-launcht-kinderdepots/)"
    [item] = parse_listing(md, "https://www.raisin.com/de-de/presse/", r"/presse/[a-z-]+/$", "before", TODAY)
    assert (item.title, item.date) == ("Raisin launcht kinderdepots", date(2026, 11, 12))


def test_pick_title():
    assert pick_title("Big launch | Klarna International", "x") == "Big launch"
    assert pick_title("PR_Paris_EN.pdf", "Office in Paris") == "Office in Paris"
    assert pick_title("", "Listing title") == "Listing title"


# --------------------------------------------------------------------------- collectors


KLARNA = "https://www.klarna.com/international/press/"
KLARNA_PATTERN = r"klarna\.com/international/press/(?!category/)[a-z0-9-]+/$"


def test_collect_newsroom_reads_articles_in_window():
    art = KLARNA + "klarnas-global-membership-program-reaches-4-million-members/"
    web = FakeWeb(jina={KLARNA: (200, fixture("klarna_listing.jina.txt")),
                        art: (200, fixture("article.jina.txt"))})
    res = collect_newsroom("klarna", KLARNA, "jina", KLARNA_PATTERN, "after", W50, make_http(web),
                           today=TODAY)
    assert (res.links_found, res.dated, res.in_window) == (3, 3, 2)
    by_url = {c.url: c for c in res.candidates}
    assert set(by_url) == {art, KLARNA + "woo-names-klarna-a-preferred-partner-in-new-global-deal/"}
    c = by_url[art]
    assert c.source_type == SourceType.newsroom and c.published == date(2026, 12, 10)
    assert c.title == "Klarna's Global Membership Program Reaches 4 Million Members"
    assert c.text.startswith("Sample article body") and len(c.content_hash) == 64
    # the Woo article had no fixture: its listing headline becomes the text, the error is reported
    woo = by_url[KLARNA + "woo-names-klarna-a-preferred-partner-in-new-global-deal/"].text
    assert woo.startswith("[Headline only") and "preferred partner" in woo
    assert any("woo-names" in e for e in res.errors)


def test_collect_newsroom_without_reading_articles():
    web = FakeWeb(jina={KLARNA: (200, fixture("klarna_listing.jina.txt"))})
    res = collect_newsroom("klarna", KLARNA, "jina", KLARNA_PATTERN, "after", W50, make_http(web),
                           read_articles=False, today=TODAY)
    assert len(res.candidates) == 2 and res.articles_read == 0
    assert sum("r.jina.ai" in u for u in web.calls) == 1


def test_collect_newsroom_falls_back_to_second_reader():
    url = "https://newsroom.wise.com/en-CEU/"
    web = FakeWeb(pages={url: (200, fixture("wise_ceu.html"))}, jina={url: (500, "down")})
    res = collect_newsroom("wise", url, "jina", r"newsroom\.wise\.com/en-CEU/\d+-", "before", W50,
                           make_http(web), read_articles=False, today=TODAY)
    assert res.reader == "http" and len(res.candidates) == 1
    assert any("via jina" in e for e in res.errors)


def test_collect_newsroom_undated_listing_uses_article_dates():
    listing = "https://group.example.com/news"
    md = "Title: x\n\nMarkdown Content:\n[First](https://group.example.com/news/first) [Second](https://group.example.com/news/second)"
    art1 = "Title: First\n\nPublished Time: 2026-12-09T10:00:00Z\n\nMarkdown Content:\nBody one"
    art2 = "Title: Second\n\nMarkdown Content:\nVienna, 19.11.2026 – Body two"
    web = FakeWeb(jina={listing: (200, md), listing + "/first": (200, art1),
                        listing + "/second": (200, art2)},
                  pages={listing + "/second": (200, "<html>no meta</html>")})
    res = collect_newsroom("x", listing, "jina", None, "inside", W50, make_http(web), today=TODAY)
    assert res.dated == 2 and [c.title for c in res.candidates] == ["First"]
    assert sum(listing + "/first" in u for u in web.calls if "r.jina.ai" in u) == 1  # not read twice


def test_collect_newsroom_raises_when_nothing_found():
    url = "https://x.com/news"
    web = FakeWeb(pages={url: (403, "blocked")}, jina={url: (200, "Markdown Content:\nnothing here")})
    with pytest.raises(CollectError, match="no article links"):
        collect_newsroom("x", url, "jina", None, "inside", W50, make_http(web), today=TODAY)


FEED = "https://press.bunq.com/press_releases.atom"


def test_parse_feed():
    entries = parse_feed(fixture("bunq.atom"))
    assert [e.published for e in entries] == [date(2026, 12, 9), date(2026, 12, 14), date(2026, 12, 3)]
    assert entries[0].url == "https://press.bunq.com/277872-savers-spend-more-on-holidays"
    assert "Second paragraph with [a link](https://www.bunq.com/)" in entries[0].body
    with pytest.raises(CollectError):
        parse_feed("<html>not a feed")


def test_collect_rss_window_and_full_text():
    web = FakeWeb(pages={FEED: (200, fixture("bunq.atom"))})
    res = collect_rss("bunq", FEED, W50, make_http(web))
    assert [c.title for c in res.candidates] == ["Dutch savers spend more on the holidays"]
    c = res.candidates[0]
    assert c.source_type == SourceType.rss and c.published == date(2026, 12, 9)
    assert res.entries_total == 3 and res.newest == date(2026, 12, 14)
    # body is a teaser (< 600 chars) → full text attempted via Jina; it failed (404) → teaser kept
    assert c.text.startswith("Sample press release body") and res.errors


def test_collect_rss_respects_robots_and_crawl_delay():
    # urllib.robotparser matches path prefixes (no "*" wildcards), which covers real rules like
    # "Disallow: /press_releases.atom"
    web = FakeWeb(pages={FEED: (200, fixture("bunq.atom"))},
                  robots="User-agent: *\nDisallow: /press_releases.atom\nCrawl-delay: 5\n")
    http = make_http(web)
    with pytest.raises(CollectError, match="robots.txt"):
        collect_rss("bunq", FEED, W50, http)
    assert http._delay["press.bunq.com"] == 5.0
    assert FEED not in web.calls


LOOKUP = "https://itunes.apple.com/lookup"


def test_collect_appstore_new_version_in_window():
    web = FakeWeb(pages={LOOKUP: (200, fixture("appstore_lookup.json"))})
    res = collect_appstore("revolut", 932493382, W50, make_http(web))
    assert res.new_version and res.snapshot.version == "10.160"
    assert res.snapshot.release_date == date(2026, 12, 10)
    [c] = res.candidates
    assert c.source_type == SourceType.app_store and c.url.endswith("id932493382")
    assert "savings goals" in c.text and "10.160" in c.title
    assert "id=932493382" in web.calls[0] and "country=at" in web.calls[0]


def test_collect_appstore_same_version_or_outside_window():
    web = FakeWeb(pages={LOOKUP: (200, fixture("appstore_lookup.json"))})
    prev = AppStoreSnapshot(company="revolut", app_store_id=932493382, version="10.160",
                            checked_at="2026-12-07T05:00:00Z")
    assert collect_appstore("revolut", 932493382, W50, make_http(web), prev).candidates == []
    w49 = Window.of_week(Week.parse("2026-W49"))
    assert collect_appstore("revolut", 932493382, w49, make_http(web)).candidates == []


def test_collect_appstore_unknown_app():
    web = FakeWeb(pages={LOOKUP: (200, '{"resultCount": 0, "results": []}')})
    with pytest.raises(CollectError, match="not found"):
        collect_appstore("x", 1, W50, make_http(web))


# --------------------------------------------------------------------------- per company


def _company(**sources) -> Company:
    return Company.model_validate({
        "id": "klarna", "name": "Klarna", "category": "platform", "home_country": "SE",
        "availability": "AT", "why_monitored": "test", "sources": sources,
    })


def test_collect_company_combines_sources_and_isolates_failures():
    settings = load_config().settings
    company = _company(
        newsroom={"listing_url": KLARNA, "fetch": "jina", "article_pattern": KLARNA_PATTERN,
                  "date_position": "after"},
        rss_url=FEED, app_store_id=932493382,
    )
    web = FakeWeb(jina={KLARNA: (200, fixture("klarna_listing.jina.txt"))},
                  pages={FEED: (404, "gone"), LOOKUP: (200, fixture("appstore_lookup.json"))})
    res = collect_company(company, W50, settings, make_http(web), read_articles=False, today=TODAY)
    assert [s.kind for s in res.sources] == ["rss", "newsroom", "app_store"]
    assert [s.ok for s in res.sources] == [False, True, True]
    assert res.status.value == "partial" and len(res.candidates) == 3
    assert res.snapshot is not None and res.errors[0].startswith("rss:")


def test_collect_all_never_raises():
    settings = load_config().settings
    good = _company(newsroom={"listing_url": None, "fetch": "none"}, app_store_id=932493382)
    web = FakeWeb(pages={LOOKUP: (200, fixture("appstore_lookup.json"))})
    [res] = collect_all([good], W50, settings, make_http(web), read_articles=False)
    assert res.status.value == "ok" and len(res.candidates) == 1


def test_real_companies_all_have_sources():
    cfg = load_config()
    for c in cfg.companies:
        assert c.sources.app_store_id, c.id
        nr = c.sources.newsroom
        assert c.sources.rss_url or nr.fetch == "none" or nr.listing_url, c.id


def test_unreadable_article_falls_back_to_listing_headline():
    from radar.models import HEADLINE_ONLY

    listing = ("Title: Press\n\nURL Source: https://x.com/press\n\nMarkdown Content:\n"
               "[Trade Republic launches in Croatia and Bulgaria with 4 % interest 10 December 2026]"
               "(https://x.com/press/a.pdf)\n")
    empty = "Title: a.pdf\n\nURL Source: https://x.com/press/a.pdf\n\nMarkdown Content:\n"
    web = FakeWeb(jina={"https://x.com/press": (200, listing), "https://x.com/press/a.pdf": (200, empty)})
    res = collect_newsroom("traderepublic", "https://x.com/press", "jina", r"x\.com/press/.+\.pdf$", "inside",
                           W50, make_http(web), today=TODAY)
    [c] = res.candidates
    assert c.text.startswith(HEADLINE_ONLY) and "Croatia and Bulgaria" in c.text
    assert "listing headline" in res.errors[-1]


def test_bot_check_page_falls_back_to_listing_headline():
    listing = ("Title: News\n\nURL Source: https://x.com/news\n\nMarkdown Content:\n"
               "[Revolut to launch first ATMs in the UK 10 December 2026]"
               "(https://x.com/news/atms/)\n")
    blocked = ("Title: Just a moment...\n\nURL Source: https://x.com/news/atms/\n\nMarkdown Content:\n"
               "Verify you are human by completing the action below. x.com needs to review the security "
               "of your connection before proceeding.")
    web = FakeWeb(jina={"https://x.com/news": (200, listing), "https://x.com/news/atms/": (200, blocked)})
    res = collect_newsroom("revolut", "https://x.com/news", "jina", r"x\.com/news/.+", "inside",
                           W50, make_http(web), today=TODAY)
    [c] = res.candidates
    assert c.text.startswith("[Headline only") and "first ATMs" in c.text and "Just a moment" not in c.title


# --------------------------------------------------------------------------- Firecrawl (M6)

BLOCKED_JINA = ("Title: Just a moment...\n\nMarkdown Content:\nVerify you are human by completing the "
                "action below.")


def fc_ok(markdown: str, **meta) -> tuple[int, dict]:
    return 200, {"success": True, "data": {"markdown": markdown, "metadata": {"statusCode": 200, **meta}}}


def test_parse_firecrawl_metadata_and_credits():
    page, credits = parse_firecrawl("https://x.com/a", {"markdown": " Body ", "metadata": {
        "title": ["Launch day", "other"], "publishedTime": "2026-12-09T23:30:00Z", "statusCode": 200}})
    assert (page.title, page.text, page.published, credits) == ("Launch day", "Body", date(2026, 12, 10), 1)
    _, credits = parse_firecrawl("https://x.com/a.pdf", {"markdown": "x", "metadata": {
        "contentType": "application/pdf", "numPages": 3, "statusCode": 200}})
    assert credits == 4  # 1 per scrape + 1 per parsed PDF page
    with pytest.raises(CollectError, match="HTTP 404"):
        parse_firecrawl("https://x.com/a", {"markdown": "", "metadata": {"statusCode": 404}})


def test_user_agent_names_the_real_repo():
    cfg = load_config()
    assert str(cfg.settings.site.repo_url).rstrip("/") == REPO_URL and REPO_URL in USER_AGENT


def test_bot_check_article_is_read_through_firecrawl():
    art = "https://x.com/news/atms/"
    listing = f"Markdown Content:\n[Revolut to launch first ATMs in the UK 10 December 2026]({art})\n"
    web = FakeWeb(jina={"https://x.com/news": (200, listing), art: (200, BLOCKED_JINA)},
                  firecrawl={art: fc_ok("Revolut will open its first ATMs in London. " * 3,
                                        title="Revolut ATMs | Revolut")})
    http = make_http(web, firecrawl_key="fc-test")
    res = collect_newsroom("revolut", "https://x.com/news", "jina", r"x\.com/news/.+", "inside",
                           W50, http, today=TODAY)
    [c] = res.candidates
    assert c.text.startswith("Revolut will open") and c.title == "Revolut ATMs"
    assert (http.firecrawl_pages, http.firecrawl_credits) == (1, 1)
    assert web.firecrawl_calls[0][1]["authorization"] == "Bearer fc-test"


def test_image_pdf_is_read_through_firecrawl_ocr():
    pdf = "https://x.com/press/a.pdf"
    empty = "Title: a.pdf\n\nMarkdown Content:\n"
    web = FakeWeb(jina={pdf: (200, empty)},
                  firecrawl={pdf: fc_ok("Trade Republic launches in Croatia. " * 3,
                                        contentType="application/pdf", numPages=2)})
    http = make_http(web, firecrawl_key="fc-test")
    page = read_page(pdf, http)
    assert page.text.startswith("Trade Republic launches") and http.firecrawl_credits == 3


def test_no_key_means_no_firecrawl_calls():
    pdf = "https://x.com/press/a.pdf"
    web = FakeWeb(jina={pdf: (200, "Markdown Content:\n")})
    http = make_http(web)
    assert not http.firecrawl_available and http.firecrawl_off_reason == "no FIRECRAWL_API_KEY"
    assert read_page(pdf, http).text == "" and web.firecrawl_calls == []


def test_firecrawl_listing_first_then_free_readers():
    url = "https://de.scalable.capital/newsroom"
    md = "[Scalable launches X 9 December 2026](https://de.scalable.capital/newsroom/x)"
    web = FakeWeb(firecrawl={url: fc_ok(md)}, jina={url: (200, "Markdown Content:\nnothing")})
    res = collect_newsroom("scalable", url, "firecrawl", r"/newsroom/.+", "inside", W50,
                           make_http(web, firecrawl_key="k"), read_articles=False, today=TODAY)
    assert res.reader == "firecrawl" and len(res.candidates) == 1
    # without a key the free readers are tried and the reason is reported
    web2 = FakeWeb(jina={url: (200, f"Markdown Content:\n{md}")})
    res2 = collect_newsroom("scalable", url, "firecrawl", r"/newsroom/.+", "inside", W50, make_http(web2),
                            read_articles=False, today=TODAY)
    assert res2.reader == "jina" and "no FIRECRAWL_API_KEY" in res2.errors[0]


def test_firecrawl_402_turns_it_off_for_the_run():
    a, b = "https://x.com/a", "https://x.com/b"
    web = FakeWeb(jina={a: (500, "down"), b: (500, "down")},
                  firecrawl={a: (402, {"success": False, "error": "Insufficient credits"})})
    http = make_http(web, firecrawl_key="k")
    with pytest.raises(CollectError):
        read_page(a, http)
    assert "credits used up" in http.firecrawl_off_reason and http.firecrawl_pages == 0
    with pytest.raises(CollectError):
        read_page(b, http)
    assert len(web.firecrawl_calls) == 1  # not called again


def test_firecrawl_page_cap():
    a, b = "https://x.com/a", "https://x.com/b"
    web = FakeWeb(firecrawl={a: fc_ok("A " * 50), b: fc_ok("B " * 50)})
    http = make_http(web, firecrawl_key="k", max_pages=1)
    assert http.firecrawl(a).text.startswith("A")
    with pytest.raises(CollectError, match="cap of 1"):
        http.firecrawl(b)
    assert len(web.firecrawl_calls) == 1
