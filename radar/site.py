"""Assemble the static site/ folder from data/ (TDD §10.3). No network, no LLM.

```
site/
├── index.html              Overview (JS reads data/updates.json + data/meta.json)
├── companies.html · about.html
├── reports/index.html      archive
├── reports/2026-W50.html   one page per report (static)
├── reports/2026-W50.pdf    printed from that page (Playwright)
├── data/updates.json, meta.json
├── assets/ styles.css, fonts.css, app.js, site.js, favicon.svg, vendor/, fonts/
└── .nojekyll
```

Numbers shown on the Overview are computed in the browser from ``updates.json`` with the same
definitions as ``metrics.py``; "items checked" comes from the stored kept + dropped files, as in
the report, so the dashboard and the report agree.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from radar import store
from radar.config import ROOT, Config
from radar.models import AnalysisStatus, CompanyRunStatus, ReportDoc, RunLog, Update
from radar.render import ReportLink, fmt_day, render_page, render_pdfs, report_context, week_long
from radar.report import REASON_LABELS, TOPIC_LABELS, TYPE_LABELS, UNAVAILABLE_NOTE, fmt_date
from radar.weeks import Week, to_vienna

WEB_DIR = ROOT / "web"
SITE_DIR = ROOT / "site"
CHART_WEEKS_MAX = 8
COMPANY_CARD_WEEKS = 4  # UI-UX §3.4: updates in the last 4 weeks


@dataclass
class SiteResult:
    out: Path
    pages: list[str] = field(default_factory=list)
    pdfs: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ReportEntry:
    doc: ReportDoc
    updates: list[Update]
    pdf: bool = False

    @property
    def headline(self) -> str:
        s = self.doc.sections.executive_summary
        if s:
            return s[0].text
        if self.doc.analysis == AnalysisStatus.quiet_week:
            return "No customer-facing updates this week."
        return UNAVAILABLE_NOTE


# --------------------------------------------------------------------------- data


def _week_range(first: str, last: str) -> list[str]:
    """Consecutive week ids from ``first`` to ``last`` inclusive."""
    out, w, end = [], Week.parse(first), Week.parse(last)
    while w.id <= end.id:
        out.append(w.id)
        w = w.next()
    return out


def _next_monday(d: date) -> date:
    return d + timedelta(days=7 - d.weekday())


def run_status(log: RunLog | None, names: dict[str, str], latest_report: str | None) -> dict[str, Any] | None:
    """The Overview's run status line (UI-UX §3.1, §5.6)."""
    if log is None:
        return None
    when = log.finished_at or log.started_at
    failed = sorted((c for c, r in log.companies.items() if r.status == CompanyRunStatus.failed),
                    key=lambda c: names.get(c, c))
    status: dict[str, Any] = {
        "week": log.week,
        "last_run": when,
        "next_run": fmt_day(_next_monday(to_vienna(when).date())),
        "not_checked": [names.get(c, c) for c in failed],
        "stale_from": None,
    }
    if not log.report_generated and latest_report and latest_report != log.week:
        status["stale_from"] = week_long(latest_report)  # "Last run incomplete. Showing data from …"
    return status


def lead_numbers(cfg: Config, data: dict[str, Any], data_dir: Path) -> dict[str, Any] | None:
    """The Overview lead (UI-UX §3.1): this week's answer and what the agent read, for all companies.

    Same definitions as ``metrics.py``: checked = kept + dropped; AI features are counted from
    ``tracked_since`` to the current week.
    """
    current = data["current"]
    if not current:
        return None
    known = {c.id for c in cfg.companies}
    kept = [u for u in data["updates_by_week"].get(current, []) if u.company in known]
    prev_id = Week.parse(current).prev().id
    prev = [u for u in data["updates_by_week"].get(prev_id, []) if u.company in known]
    reasons: dict[str, int] = {}
    for d in store.load_dropped(current, data_dir):
        if d.company in known:
            reasons[d.reason.value] = reasons.get(d.reason.value, 0) + 1
    since = data["tracked_since"]
    ai_total = sum(1 for w, us in data["updates_by_week"].items()
                   if (not since or w >= since) and w <= current
                   for u in us if u.company in known and u.type.value == "ai_feature")
    return {
        "week": current,
        "week_long": week_long(current),
        "kept": len(kept),
        "delta": len(kept) - len(prev) if prev_id in data["weeks"] else None,
        "prev_short": f"W{prev_id[-2:]}",
        "active": len({u.company for u in kept}),
        "monitored": len(cfg.companies),
        "ai_week": sum(1 for u in kept if u.type.value == "ai_feature"),
        "ai_total": ai_total,
        "since_short": f"W{since[-2:]}" if since else None,
        "pricing": sum(1 for u in kept if u.type.value == "pricing_change"),
        "dropped": sum(reasons.values()),
        "checked": len(kept) + sum(reasons.values()),
        "reasons": [(REASON_LABELS.get(r, r), n)
                    for r, n in sorted(reasons.items(), key=lambda x: (-x[1], x[0]))],
    }


def site_data(cfg: Config, data_dir: Path) -> dict[str, Any]:
    """Everything the pages need, read once from data/."""
    names = {c.id: c.name for c in cfg.companies}
    update_weeks = store.stored_update_weeks(data_dir)
    updates_by_week = {w: store.load_updates(w, data_dir) for w in update_weeks}
    report_weeks = store.report_weeks(data_dir)
    reports = [ReportEntry(doc, updates_by_week.get(w, []))
               for w in report_weeks if (doc := store.load_report(w, data_dir)) is not None]
    runs_dir = data_dir / "runs"
    run_weeks = sorted(p.stem for p in runs_dir.glob("*.json")) if runs_dir.exists() else []
    # tracked weeks = weeks that were run or reported (an updates/dropped file alone can be an
    # out-of-window item stored under its own week, not a week that was checked)
    known = sorted(set(report_weeks) | set(run_weeks)) or update_weeks
    current = known[-1] if known else None
    weeks = _week_range(known[0], current) if known else []

    checked: dict[str, dict[str, int]] = {}
    for w in weeks:
        per: dict[str, int] = {}
        for u in updates_by_week.get(w, []):
            per[u.company] = per.get(u.company, 0) + 1
        for d in store.load_dropped(w, data_dir):
            per[d.company] = per.get(d.company, 0) + 1
        if per or w in update_weeks:
            checked[w] = per

    latest_log = None
    for w in reversed(run_weeks):
        if (latest_log := store.load_run(w, data_dir)) is not None:
            break
    tracked_since = (reports[0].doc.metrics.get("ai_features_tracked_since") if reports else None) \
        or (weeks[0] if weeks else None)
    return {
        "names": names,
        "updates_by_week": updates_by_week,
        "reports": reports,
        "weeks": weeks,
        "current": current,
        "checked": checked,
        "tracked_since": tracked_since,
        "status": run_status(latest_log, names, report_weeks[-1] if report_weeks else None),
    }


def updates_json(cfg: Config, updates_by_week: dict[str, list[Update]]) -> list[dict[str, Any]]:
    """Compact records for the Overview (newest first)."""
    known = {c.id for c in cfg.companies}
    out = []
    for us in updates_by_week.values():
        for u in us:
            if u.company not in known:
                continue
            rec: dict[str, Any] = {"id": u.id, "co": u.company, "date": u.date.isoformat(), "week": u.week,
                                   "type": u.type.value, "title": u.title, "summary": u.summary,
                                   "topics": [t.value for t in u.topics], "url": u.source_url}
            if u.ai_role:
                rec["ai"] = u.ai_role.value
            if u.pricing_direction:
                rec["price"] = u.pricing_direction.value
            if u.confidence.value == "low":
                rec["low"] = True
            out.append(rec)
    return sorted(out, key=lambda r: (r["date"], r["id"]), reverse=True)


def meta_json(cfg: Config, data: dict[str, Any], now: datetime) -> dict[str, Any]:
    weeks = data["weeks"]
    current = data["current"]
    since = data["tracked_since"]
    return {
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "companies": [{"id": c.id, "name": c.name, "cat": c.category, "market": c.availability}
                      for c in cfg.companies],
        "types": TYPE_LABELS,
        "topics": TOPIC_LABELS,
        "weeks": [{"id": w, "short": f"W{w[-2:]}", "label": Week.parse(w).label} for w in weeks],
        "chart_weeks": weeks[-CHART_WEEKS_MAX:],
        "current_week": current,
        "previous_week": Week.parse(current).prev().id if current else None,
        "period_weeks": {"week": [current] if current else [], "4w": weeks[-4:]},
        "tracked_since": since,
        "tracked_since_label": fmt_date(Week.parse(since).start) if since else None,
        "checked": data["checked"],
        "reports": {r.doc.week: r.doc.number for r in data["reports"]},
    }


# --------------------------------------------------------------------------- build


def _copy_assets(out: Path) -> list[str]:
    """Copy web/ to site/assets/; returns the vendored font files (web/fonts/*.woff2, OFL)."""
    assets = out / "assets"
    shutil.copytree(WEB_DIR, assets, ignore=shutil.ignore_patterns(".gitkeep"), dirs_exist_ok=True)
    return sorted(f.name for f in (assets / "fonts").glob("*.woff2")) if (assets / "fonts").exists() else []


def _write(out: Path, rel: str, text: str, result: SiteResult) -> None:
    path = out / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    result.pages.append(rel)


def build_site(cfg: Config, data_dir: Path = store.DATA_DIR, out: Path = SITE_DIR, *, pdf: bool = True,
               now: datetime | None = None) -> SiteResult:
    """Rebuild ``out`` from ``data_dir``. PDF failures are warnings (TDD §12)."""
    now = (now or datetime.now(UTC)).replace(microsecond=0)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    result = SiteResult(out=out)
    data = site_data(cfg, data_dir)
    fonts = _copy_assets(out)
    if not fonts:
        result.warnings.append("no fonts in web/fonts/: pages use system fonts")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "data").mkdir()
    for name, obj in (("updates.json", updates_json(cfg, data["updates_by_week"])),
                      ("meta.json", meta_json(cfg, data, now))):
        (out / "data" / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")),
                                         encoding="utf-8")

    reports: list[ReportEntry] = data["reports"]
    site = cfg.settings.site
    common = {"site": site, "repo_url": str(site.repo_url),
              "base_url": str(site.base_url).rstrip("/") + "/" if site.base_url else None}

    def write_report(i: int, has_pdf: bool) -> None:
        r = reports[i]
        link = lambda e: ReportLink(e.doc.number, e.doc.week)  # noqa: E731
        ctx = report_context(r.doc, r.updates, cfg, has_pdf=has_pdf,
                             prev=link(reports[i - 1]) if i > 0 else None,
                             next_=link(reports[i + 1]) if i + 1 < len(reports) else None)
        rel = f"reports/{r.doc.week}.html"
        html = render_page("report.html.j2", root="../", page="reports", path=rel,
                           title=f"Weekly Report #{r.doc.number} ({week_long(r.doc.week)})", **common, **ctx)
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text(html, encoding="utf-8", newline="\n")
        if rel not in result.pages:
            result.pages.append(rel)

    # report pages first (the PDFs are printed from them); a page whose PDF failed is
    # re-rendered without the download link (TDD §12)
    for i in range(len(reports)):
        write_report(i, has_pdf=pdf)
    if pdf and reports:
        jobs = [(f"reports/{r.doc.week}.html", out / "reports" / f"{r.doc.week}.pdf",
                 f"Fintech Radar – Weekly Report #{r.doc.number}", week_long(r.doc.week)) for r in reports]
        outcome = render_pdfs(out, jobs)
        for i, r in enumerate(reports):
            err = outcome.get(out / "reports" / f"{r.doc.week}.pdf", "not rendered")
            if err is None:
                r.pdf = True
                result.pdfs.append(f"reports/{r.doc.week}.pdf")
            else:
                result.warnings.append(f"PDF for {r.doc.week} failed: {err}")
                write_report(i, has_pdf=False)

    latest = reports[-1] if reports else None
    current = data["current"]
    recent = set(data["weeks"][-COMPANY_CARD_WEEKS:])
    counts = {c.id: 0 for c in cfg.companies}
    for w, us in data["updates_by_week"].items():
        if w in recent:
            for u in us:
                if u.company in counts:
                    counts[u.company] += 1
    groups = [(cat, [c for c in cfg.companies if c.category == cat])
              for cat in ("neobank", "broker", "platform")]

    _write(out, "index.html", render_page(
        "index.html.j2", root="", page="overview", path="", title=site.title, latest=latest,
        status=data["status"], current=current, lead=lead_numbers(cfg, data, data_dir), **common), result)
    _write(out, "reports/index.html", render_page(
        "reports.html.j2", root="../", page="reports", path="reports/", title="Reports",
        reports=list(reversed(reports)), **common), result)
    _write(out, "companies.html", render_page(
        "companies.html.j2", root="", page="companies", path="companies.html", title="Companies",
        groups=groups, counts=counts, monitored=len(cfg.companies), **common), result)
    _write(out, "about.html", render_page(
        "about.html.j2", root="", page="about", path="about.html", title="About",
        monitored=len(cfg.companies), settings=cfg.settings, **common), result)
    return result
