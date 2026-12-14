"""Load and validate config/settings.yaml and config/companies.yaml (TDD §5)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from radar.models import COMPANY_ID_RE, TOPIC_ORDER

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- settings


class Models(_Strict):
    extract: str
    extract_fallback: str
    report: str
    report_fallback: str
    thinking_level_extract: Literal["minimal", "low", "medium", "high"] = "minimal"


class RunSettings(_Strict):
    timezone: Literal["Europe/Vienna"] = "Europe/Vienna"
    backfill_weeks: Annotated[int, Field(ge=1, le=12)]
    max_articles_per_company: Annotated[int, Field(ge=1)]
    max_firecrawl_pages_per_run: Annotated[int, Field(ge=0)]
    request_timeout_s: Annotated[int, Field(ge=1)]


class Limits(_Strict):
    max_extract_calls_per_run: Annotated[int, Field(ge=1)]
    max_report_calls_per_day: Annotated[int, Field(ge=1)]
    retries_on_overload: Annotated[int, Field(ge=0)]
    overload_wait_s: list[Annotated[int, Field(ge=0)]]
    # client-side pacing so the free plan's per-minute limit is rarely hit
    min_seconds_between_calls: Annotated[float, Field(ge=0)] = 0

    @model_validator(mode="after")
    def _waits(self) -> Limits:
        if len(self.overload_wait_s) < self.retries_on_overload:
            raise ValueError("overload_wait_s needs one wait per retry")
        return self


class SiteSettings(_Strict):
    """Public site (TDD §10.3). repo_url: footer link and User-Agent (kept equal to base.REPO_URL)."""

    title: str = "Fintech Radar"
    description: str = ("An AI agent that checks 16 neobanks, neo-brokers and fintech platforms "
                        "every week and reports what changed.")
    repo_url: HttpUrl = HttpUrl("https://github.com/domenico-vitolo/fintech-radar")
    # absolute URL of the published site (Open Graph); None until GitHub Pages is on (M6)
    base_url: HttpUrl | None = None


class Settings(_Strict):
    models: Models
    run: RunSettings
    limits: Limits
    topics: list[str]
    site: SiteSettings = SiteSettings()

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        if v != TOPIC_ORDER:
            raise ValueError(f"topics must be exactly the PRD §7.4 list in order: {TOPIC_ORDER}")
        return v


# --------------------------------------------------------------------------- companies


class Newsroom(_Strict):
    listing_url: HttpUrl | None = None
    # rss: the feed is the newsroom (listing_url is for reference only)
    # firecrawl / jina: listing read as rendered markdown · http: listing read as plain HTML
    # none: no usable newsroom (listing_url, if set, is for reference only)
    fetch: Literal["rss", "firecrawl", "jina", "http", "none"]
    # regex an article URL must match (defaults to "starts with listing_url")
    article_pattern: str | None = None
    # where the listing shows each article's date relative to its link
    date_position: Literal["inside", "before", "after"] = "inside"

    @field_validator("article_pattern")
    @classmethod
    def _regex(cls, v: str | None) -> str | None:
        if v is not None:
            re.compile(v)
        return v

    @model_validator(mode="after")
    def _listing(self) -> Newsroom:
        if self.fetch not in ("rss", "none") and self.listing_url is None:
            raise ValueError(f"fetch '{self.fetch}' needs a listing_url")
        return self


class Sources(_Strict):
    newsroom: Newsroom
    rss_url: HttpUrl | None = None
    app_store_id: Annotated[int, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _rss(self) -> Sources:
        if self.newsroom.fetch == "rss" and self.rss_url is None:
            raise ValueError("fetch 'rss' needs an rss_url")
        return self


class Company(_Strict):
    id: Annotated[str, Field(pattern=COMPANY_ID_RE)]
    name: Annotated[str, Field(min_length=1)]
    category: Literal["neobank", "broker", "platform"]
    home_country: Annotated[str, Field(min_length=1)]
    availability: Literal["AT", "EU", "UK"]
    why_monitored: Annotated[str, Field(min_length=1)]
    sources: Sources

    @property
    def has_verified_sources(self) -> bool:
        s = self.sources
        return bool(s.newsroom.listing_url or s.rss_url or s.app_store_id)


class Config(_Strict):
    settings: Settings
    companies: list[Company]

    @field_validator("companies")
    @classmethod
    def _unique(cls, v: list[Company]) -> list[Company]:
        ids = [c.id for c in v]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate company ids: {dupes}")
        if not v:
            raise ValueError("companies.yaml is empty")
        return v

    def company(self, company_id: str) -> Company:
        for c in self.companies:
            if c.id == company_id:
                return c
        raise KeyError(company_id)


# --------------------------------------------------------------------------- loading


def _read_yaml(path: Path):
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_settings(path: Path | None = None) -> Settings:
    return Settings.model_validate(_read_yaml(path or CONFIG_DIR / "settings.yaml"))


def load_companies(path: Path | None = None) -> list[Company]:
    data = _read_yaml(path or CONFIG_DIR / "companies.yaml")
    if not isinstance(data, list):
        raise ValueError("companies.yaml must be a list of companies")
    return [Company.model_validate(item) for item in data]


def load_config(config_dir: Path | None = None) -> Config:
    d = config_dir or CONFIG_DIR
    return Config(
        settings=load_settings(d / "settings.yaml"),
        companies=load_companies(d / "companies.yaml"),
    )
