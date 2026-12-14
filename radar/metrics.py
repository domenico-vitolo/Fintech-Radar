"""All numbers for the report and the dashboard, computed in code (TDD §9).

The report model never computes numbers: it gets these, and the report's metrics section,
tables and appendix are rendered from them. The dashboard's totals (M5) come from the same
functions, so report and dashboard always agree.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable
from typing import Any

from radar.models import (
    TOPIC_ORDER,
    AiRole,
    CompanyRunStatus,
    DroppedItem,
    RunLog,
    Update,
    UpdateType,
)

TYPE_ORDER: list[str] = [t.value for t in UpdateType]
AI_ROLE_ORDER: list[str] = [r.value for r in AiRole]
DEEP_DIVE_MIN_UPDATES = 2  # PRD §8: a topic gets a deep dive only with >= 2 updates this week
MOST_ACTIVE_N = 5


def ids_digest(updates: Iterable[Update]) -> str:
    """Fingerprint of a week's update set (ids + content): unchanged → the report can be reused."""
    h = hashlib.sha256()
    for u in sorted(updates, key=lambda u: u.id):
        h.update(u.model_dump_json(exclude={"extracted_at", "model"}).encode("utf-8"))
    return h.hexdigest()[:16]


def _count(values: Iterable[str], order: list[str]) -> dict[str, int]:
    c = Counter(values)
    return {k: c.get(k, 0) for k in order}


def topic_counts(updates: list[Update]) -> dict[str, int]:
    return _count((t.value for u in updates for t in u.topics), TOPIC_ORDER)


def deep_dive_topics(updates: list[Update]) -> list[str]:
    """Topics (fixed order) with enough updates for a deep dive; the rest are quiet."""
    return [t for t, n in topic_counts(updates).items() if n >= DEEP_DIVE_MIN_UPDATES]


def quiet_topics(updates: list[Update]) -> list[str]:
    dived = set(deep_dive_topics(updates))
    return [t for t in TOPIC_ORDER if t not in dived]


def week_metrics(week: str, updates_by_week: dict[str, list[Update]], dropped: list[DroppedItem],
                 company_ids: list[str], *, prev_week: str, run_log: RunLog | None = None,
                 tracked_since: str | None = None) -> dict[str, Any]:
    """The metrics object stored in ``ReportDoc.metrics`` (TDD §9).

    ``updates_by_week`` holds every stored week (so W-1 and the AI running tally can be read);
    a missing ``prev_week`` key means that week was never processed (no "vs last week").
    ``tracked_since`` is the first week counted for "AI features tracked" (the first report's
    week); by default the oldest stored week.
    """
    ups = updates_by_week.get(week, [])
    prev = updates_by_week.get(prev_week)
    since = tracked_since or min([w for w in updates_by_week if w <= week], default=week)
    tracked = [u for w, us in updates_by_week.items() if since <= w <= week for u in us]
    ai_all = [u for u in tracked if u.type == UpdateType.ai_feature]
    ai_week = [u for u in ups if u.type == UpdateType.ai_feature]

    by_company = _count((u.company for u in ups), company_ids)
    most_active = sorted(((c, n) for c, n in by_company.items() if n > 0), key=lambda x: (-x[1], x[0]))
    ai_by_company = Counter(u.company for u in ai_all)
    reasons = Counter(d.reason.value for d in dropped)

    not_checked: list[str] = []
    partial: list[str] = []
    queued = 0
    if run_log is not None:
        not_checked = sorted(c for c, r in run_log.companies.items() if r.status == CompanyRunStatus.failed)
        partial = sorted(c for c, r in run_log.companies.items() if r.status == CompanyRunStatus.partial)
        queued = run_log.totals.queued

    return {
        "week": week,
        "updates_this_week": len(ups),
        "updates_last_week": None if prev is None else len(prev),
        "delta_vs_last_week": None if prev is None else len(ups) - len(prev),
        "ai_features_this_week": len(ai_week),
        "ai_features_tracked": len(ai_all),
        "ai_features_tracked_since": since,
        "pricing_changes": sum(u.type == UpdateType.pricing_change for u in ups),
        "items_checked": len(ups) + len(dropped),
        "filtered_out": len(dropped),
        "filtered_by_reason": dict(sorted(reasons.items(), key=lambda x: (-x[1], x[0]))),
        "queued": queued,
        "companies_monitored": len(company_ids),
        "companies_active": sum(1 for n in by_company.values() if n > 0),
        "companies_not_checked": not_checked,
        "companies_partial": partial,
        "by_company": by_company,
        "by_type": _count((u.type.value for u in ups), TYPE_ORDER),
        "last_week_by_type": None if prev is None else _count((u.type.value for u in prev), TYPE_ORDER),
        "by_topic": topic_counts(ups),
        "most_active": [{"company": c, "count": n} for c, n in most_active[:MOST_ACTIVE_N]],
        "ai_role_split": _count((u.ai_role.value for u in ai_week if u.ai_role), AI_ROLE_ORDER),
        "ai_features_by_company": dict(sorted(ai_by_company.items(), key=lambda x: (-x[1], x[0]))),
        "deep_dive_topics": deep_dive_topics(ups),
        "quiet_topics": quiet_topics(ups),
        "update_ids_digest": ids_digest(ups),
    }


def per_week_by_type(updates_by_week: dict[str, list[Update]]) -> dict[str, dict[str, int]]:
    """Chart series: for each stored week (oldest first), counts per update type."""
    return {w: _count((u.type.value for u in us), TYPE_ORDER) for w, us in sorted(updates_by_week.items())}
