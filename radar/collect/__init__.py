"""Collectors: RSS, newsroom (Jina Reader / plain HTTP; Firecrawl from milestone 6) and
App Store (TDD §7.3). ``collect_all`` runs every company (max 4 at once), each isolated so
one failing source never stops the run.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

from radar.collect.appstore import collect_appstore
from radar.collect.base import CollectError, Http, Window
from radar.collect.newsroom import collect_newsroom
from radar.collect.rss import collect_rss
from radar.config import Company, Settings
from radar.models import AppStoreSnapshot, Candidate, CompanyRunStatus

MAX_PARALLEL = 4
STALE_FEED_DAYS = 120


@dataclass
class SourceReport:
    kind: str  # rss | newsroom | app_store
    found: int = 0  # candidates inside the window
    ok: bool = True
    note: str = ""


@dataclass
class CompanyCollect:
    company: str
    candidates: list[Candidate] = field(default_factory=list)
    sources: list[SourceReport] = field(default_factory=list)
    snapshot: AppStoreSnapshot | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> CompanyRunStatus:
        tried = [s for s in self.sources if s.kind != "app_store"] or self.sources
        if not tried or all(not s.ok for s in tried):
            return CompanyRunStatus.failed
        if any(not s.ok for s in self.sources):
            return CompanyRunStatus.partial
        return CompanyRunStatus.ok


def collect_company(company: Company, window: Window, settings: Settings, http: Http,
                    previous_snapshot: AppStoreSnapshot | None = None, read_articles: bool = True,
                    today: date | None = None) -> CompanyCollect:
    out = CompanyCollect(company.id)
    src = company.sources
    max_articles = settings.run.max_articles_per_company

    if src.rss_url:
        rep = SourceReport("rss")
        try:
            r = collect_rss(company.id, str(src.rss_url), window, http,
                            fetch_full=read_articles, max_items=max_articles)
            out.candidates += r.candidates
            rep.found = len(r.candidates)
            out.warnings += r.errors
            if r.newest and (window.end - r.newest).days > STALE_FEED_DAYS:
                rep.note = f"feed stale: newest entry {r.newest.isoformat()}"
                out.warnings.append(rep.note)
        except CollectError as exc:
            rep.ok, rep.note = False, str(exc)
            out.errors.append(f"rss: {exc}")
        out.sources.append(rep)

    nr = src.newsroom
    if nr.listing_url and nr.fetch not in ("rss", "none"):
        rep = SourceReport("newsroom")
        try:
            r = collect_newsroom(company.id, str(nr.listing_url), nr.fetch, nr.article_pattern,
                                 nr.date_position, window, http, max_articles=max_articles,
                                 read_articles=read_articles, today=today)
            out.candidates += r.candidates
            rep.found = len(r.candidates)
            rep.note = f"{r.reader}: {r.links_found} links, {r.dated} dated"
            out.warnings += r.errors
        except CollectError as exc:
            rep.ok, rep.note = False, str(exc)
            out.errors.append(f"newsroom: {exc}")
        out.sources.append(rep)

    if src.app_store_id:
        rep = SourceReport("app_store")
        try:
            r = collect_appstore(company.id, src.app_store_id, window, http, previous_snapshot)
            out.candidates += r.candidates
            out.snapshot = r.snapshot
            rep.found = len(r.candidates)
            if r.snapshot:
                rd = r.snapshot.release_date.isoformat() if r.snapshot.release_date else "?"
                rep.note = f"version {r.snapshot.version} ({rd})"
        except CollectError as exc:
            rep.ok, rep.note = False, str(exc)
            out.errors.append(f"app_store: {exc}")
        out.sources.append(rep)
    return out


def collect_all(companies: list[Company], window: Window, settings: Settings, http: Http,
                snapshots: dict[str, AppStoreSnapshot] | None = None,
                read_articles: bool = True) -> list[CompanyCollect]:
    snapshots = snapshots or {}

    def _one(c: Company) -> CompanyCollect:
        try:
            return collect_company(c, window, settings, http, snapshots.get(c.id), read_articles)
        except Exception as exc:  # noqa: BLE001 - one company must never stop the run
            res = CompanyCollect(c.id, errors=[f"unexpected: {type(exc).__name__}: {exc}"])
            res.sources.append(SourceReport("all", ok=False, note=str(exc)))
            return res

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
        return list(pool.map(_one, companies))
