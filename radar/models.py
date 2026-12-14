"""Data formats (TDD §6). JSON files in data/ are the serialized form of these models.

Field-level rules that need no outside context live here (enums, lengths, ID format,
pricing/AI-role consistency). Rules that need run context (date inside the run window,
update IDs that exist this week) are checked by the pipeline and the report validator.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from radar.weeks import WEEK_ID_RE, Week, week_id

# --------------------------------------------------------------------------- enums


class Topic(StrEnum):
    """PRD §7.4, in the fixed order used by filters and deep dives."""

    investing_wealth = "investing_wealth"
    ai_assistance = "ai_assistance"
    platform_everyday = "platform_everyday"
    financial_health = "financial_health"
    payments = "payments"
    young_customers = "young_customers"
    trust_security = "trust_security"
    market_moves = "market_moves"


TOPIC_ORDER: list[str] = [t.value for t in Topic]


class UpdateType(StrEnum):
    product_launch = "product_launch"
    ai_feature = "ai_feature"
    pricing_change = "pricing_change"
    ux_change = "ux_change"


class SourceType(StrEnum):
    rss = "rss"
    newsroom = "newsroom"
    app_store = "app_store"


class AiRole(StrEnum):
    replaces_human = "replaces_human"
    supports_human = "supports_human"
    self_service = "self_service"


class PricingDirection(StrEnum):
    up = "up"
    down = "down"
    new = "new"
    removed = "removed"


class Confidence(StrEnum):
    high = "high"
    medium = "medium"
    low = "low"


class DropReason(StrEnum):
    # returned by the extraction model (TDD §8.1)
    marketing = "marketing"
    hiring = "hiring"
    funding = "funding"
    partnership_no_customer_impact = "partnership_no_customer_impact"
    bugfix = "bugfix"
    not_customer_facing = "not_customer_facing"
    out_of_scope = "out_of_scope"
    # set by code
    unverifiable = "unverifiable"
    extract_failed = "extract_failed"
    out_of_window = "out_of_window"


class RunMode(StrEnum):
    weekly = "weekly"
    backfill = "backfill"
    rerun = "rerun"


class CompanyRunStatus(StrEnum):
    ok = "ok"
    partial = "partial"
    failed = "failed"


# --------------------------------------------------------------------------- helpers

COMPANY_ID_RE = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
UPDATE_ID_RE = re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)*)-(\d{4}-\d{2}-\d{2})-([0-9a-f]{6})$")
MARKET_RE = r"^[A-Z]{2}$"
MAX_TEXT_CHARS = 12_000
# Candidate text that is only the listing headline (the article itself could not be read,
# e.g. Trade Republic's image-only PDF press releases). Extraction caps confidence at medium.
HEADLINE_ONLY = "[Headline only: the full article could not be read.]"


def normalize_text(text: str) -> str:
    """Lowercase and collapse whitespace; the basis for hashes and quote matching."""
    return re.sub(r"\s+", " ", text).strip().lower()


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def make_update_id(company: str, day: date, url: str) -> str:
    """``{company}-{date}-{first 6 of sha256(url)}``: stable across re-runs (TDD §6.2)."""
    return f"{company}-{day.isoformat()}-{hashlib.sha256(url.encode('utf-8')).hexdigest()[:6]}"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


CompanyId = Annotated[str, Field(pattern=COMPANY_ID_RE)]
WeekId = Annotated[str, Field(pattern=WEEK_ID_RE.pattern)]
NonEmpty = Annotated[str, Field(min_length=1)]


def _check_topics(v: list[Topic]) -> list[Topic]:
    if len(set(v)) != len(v):
        raise ValueError("topics must not repeat")
    return v


# --------------------------------------------------------------------------- 6.1 Candidate


class Candidate(_Strict):
    company: CompanyId
    source_type: SourceType
    url: NonEmpty
    title: str
    published: date | None = None
    text: str
    content_hash: str = ""

    @field_validator("text")
    @classmethod
    def _truncate(cls, v: str) -> str:
        return v[:MAX_TEXT_CHARS]

    @model_validator(mode="after")
    def _hash(self) -> Candidate:
        if not self.content_hash:
            self.content_hash = content_hash(self.text)
        return self


# --------------------------------------------------------------------------- 8.1 LLM output


class Extraction(_Strict):
    """JSON schema the extraction model must return (TDD §8.1)."""

    relevant: bool
    drop_reason: DropReason | None = None
    type: UpdateType | None = None
    title: Annotated[str, Field(max_length=90)] | None = None
    summary: Annotated[str, Field(max_length=300)] | None = None
    topics: Annotated[list[Topic], Field(max_length=2)] = []
    pricing_direction: PricingDirection | None = None
    ai_role: AiRole | None = None
    markets: list[Annotated[str, Field(pattern=MARKET_RE)]] = []
    confidence: Confidence = Confidence.medium
    evidence_quote: str | None = None

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[Topic]) -> list[Topic]:
        return _check_topics(v)

    @field_validator("evidence_quote")
    @classmethod
    def _quote_len(cls, v: str | None) -> str | None:
        if v is not None and len(v.split()) > 25:
            raise ValueError("evidence_quote must be at most 25 words")
        return v

    @model_validator(mode="after")
    def _consistency(self) -> Extraction:
        if self.relevant:
            missing = [f for f in ("type", "title", "summary", "topics") if not getattr(self, f)]
            if missing:
                raise ValueError(f"relevant item missing: {missing}")
            if self.drop_reason is not None:
                raise ValueError("relevant item must not have a drop_reason")
        elif self.drop_reason is None:
            raise ValueError("irrelevant item needs a drop_reason")
        return self


# --------------------------------------------------------------------------- 6.2 Update


class Update(_Strict):
    id: str
    company: CompanyId
    date: date
    week: WeekId
    type: UpdateType
    title: Annotated[str, Field(min_length=1, max_length=90)]
    summary: Annotated[str, Field(min_length=1, max_length=300)]
    topics: Annotated[list[Topic], Field(min_length=1, max_length=2)]
    pricing_direction: PricingDirection | None = None
    ai_role: AiRole | None = None
    markets: list[Annotated[str, Field(pattern=MARKET_RE)]] = []
    source_url: NonEmpty
    source_type: SourceType
    also_seen_in: list[str] = []
    confidence: Confidence
    model: NonEmpty
    extracted_at: datetime

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[Topic]) -> list[Topic]:
        return _check_topics(v)

    @model_validator(mode="after")
    def _consistency(self) -> Update:
        m = UPDATE_ID_RE.match(self.id)
        if not m:
            raise ValueError(f"id {self.id!r} is not '{{company}}-{{date}}-{{6 hex}}'")
        if m.group(1) != self.company or m.group(2) != self.date.isoformat():
            raise ValueError("id must start with the update's company and date")
        if self.week != week_id(self.date):
            raise ValueError(f"week {self.week} does not match date {self.date}")
        if self.pricing_direction is not None and self.type != UpdateType.pricing_change:
            raise ValueError("pricing_direction is only allowed for pricing_change")
        if self.ai_role is not None and self.type != UpdateType.ai_feature:
            raise ValueError("ai_role is only allowed for ai_feature")
        return self


class DroppedItem(_Strict):
    """One entry of data/dropped/{week}.json (audit trail: checked vs kept)."""

    company: CompanyId
    url: NonEmpty
    title: str
    source_type: SourceType
    published: date | None = None
    reason: DropReason
    detail: str | None = None


# --------------------------------------------------------------------------- 6.3 ReportDoc


class ProseBlock(_Strict):
    text: NonEmpty
    update_ids: Annotated[list[str], Field(min_length=1)]


class DeepDive(_Strict):
    topic: Topic
    paragraphs: Annotated[list[ProseBlock], Field(min_length=1)]


class Trend(ProseBlock):
    update_ids: Annotated[list[str], Field(min_length=2)]
    company_count: Annotated[int, Field(ge=2)]


class ReportSections(_Strict):
    executive_summary: list[ProseBlock] = []
    ai_tracker_analysis: list[ProseBlock] = []
    deep_dives: list[DeepDive] = []
    quiet_topics: list[Topic] = []
    trends: list[Trend] = []
    incumbent_implications: list[ProseBlock] = []

    @model_validator(mode="after")
    def _topics_disjoint(self) -> ReportSections:
        dived = [d.topic for d in self.deep_dives]
        if len(set(dived)) != len(dived):
            raise ValueError("a topic can have only one deep dive")
        if set(dived) & set(self.quiet_topics):
            raise ValueError("a topic cannot be both a deep dive and quiet")
        return self


class Period(_Strict):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: date = Field(alias="from")
    to: date


class AnalysisStatus(StrEnum):
    """Why a report does or doesn't carry AI-written prose."""

    ok = "ok"                    # prose written and validated
    quiet_week = "quiet_week"    # 0 kept updates: no call made (TDD §8.3)
    unavailable = "unavailable"  # prose failed validation twice: code-only, final (TDD §8.2)
    pending = "pending"          # Gemini limit/overload: code-only for now, the catch-up run retries


class ReportDoc(_Strict):
    number: Annotated[int, Field(ge=1)]
    week: WeekId
    period: Period
    published_at: datetime
    metrics: dict[str, Any] = {}
    sections: ReportSections
    model: str | None = None  # None when the report is code-only (§8.2/§8.3)
    analysis: AnalysisStatus = AnalysisStatus.ok

    @model_validator(mode="after")
    def _period_matches_week(self) -> ReportDoc:
        w = Week.parse(self.week)
        if (self.period.from_, self.period.to) != (w.start, w.end):
            raise ValueError(f"period must be {w.start}..{w.end} for {self.week}")
        return self

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


# --------------------------------------------------------------------------- 6.4 RunLog


class Counts(_Strict):
    candidates: int = 0
    new: int = 0
    kept: int = 0
    queued: int = 0
    dropped: dict[DropReason, int] = {}


class CompanyRun(_Strict):
    status: CompanyRunStatus
    error: str | None = None
    counts: Counts = Counts()


class ModelUsage(_Strict):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    fallback_uses: int = 0
    overload_waits: int = 0


class RunLog(_Strict):
    week: WeekId
    mode: RunMode
    started_at: datetime
    finished_at: datetime | None = None
    companies: dict[str, CompanyRun] = {}
    totals: Counts = Counts()
    firecrawl_credits: int = 0
    llm: dict[str, ModelUsage] = {}
    report_generated: bool = False
    complete: bool = False  # used by the catch-up run (--if-incomplete)
    warnings: list[str] = []


# --------------------------------------------------------------------------- 6.5 other files


class AppStoreSnapshot(_Strict):
    """data/snapshots/appstore/{company}.json"""

    company: CompanyId
    app_store_id: int
    version: str
    release_date: date | None = None
    release_notes: str = ""
    checked_at: datetime


# data/seen.json is a plain mapping url -> content_hash
SeenIndex = dict[str, str]
