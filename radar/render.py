"""Jinja → HTML pages; Playwright → report PDF (TDD §10.1, §10.2).

Every page is rendered from ``templates/`` with relative links (``root`` = "" or "../"), so the
site works at any URL prefix (GitHub Pages serves it under /<repo>/). Report pages are fully
static: sections, tables and "↗" source links are rendered here from the ``ReportDoc`` and the
week's ``Update`` records; nothing on them depends on JavaScript.

The PDF is printed by headless Chromium from the same report page (print CSS, A4), served over
a throw-away local HTTP server so the page's Content-Security-Policy (``'self'``) applies as on
the real site.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import http.server
import socketserver
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from radar.config import ROOT, Config
from radar.models import AnalysisStatus, ReportDoc, Update, UpdateType
from radar.report import (
    AI_ROLE_LABELS,
    DISCLAIMER,
    PRICING_LABELS,
    REASON_LABELS,
    TOPIC_LABELS,
    TYPE_LABELS,
    UNAVAILABLE_NOTE,
    fmt_date,
    week_label,
)
from radar.weeks import Week, to_vienna

TEMPLATES_DIR = ROOT / "templates"

TYPE_STYLE = {  # UI-UX §4.1: css class + Lucide icon per update type
    "product_launch": ("b-launch", "rocket"),
    "ai_feature": ("b-ai", "sparkles"),
    "pricing_change": ("b-price", "receipt-euro"),
    "ux_change": ("b-ux", "layout-dashboard"),
}
AI_ROLE_ICONS = {"replaces_human": "user-x", "supports_human": "users", "self_service": "user"}
CATEGORY_LABELS = {"neobank": "Neobanks", "broker": "Neo-brokers", "platform": "Digital platforms"}
REPORT_SECTIONS = [
    ("summary", "Executive summary"),
    ("metrics", "Metrics overview"),
    ("ai", "AI tracker"),
    ("pricing", "Pricing and fee changes"),
    ("topics", "Topic deep dives"),
    ("trends", "Trends"),
    ("appendix", "Appendix: all updates"),
]
_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_run_time(dt: datetime) -> str:
    """'Mon 14 Dec, 06:02' in Vienna time (UI-UX §3.1 run status line)."""
    v = to_vienna(dt)
    return f"{_WEEKDAYS[v.weekday()]} {v.day} {_MONTHS[v.month - 1]}, {v:%H:%M}"


def fmt_day(d: date) -> str:
    """'Mon 21 Dec'."""
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


def week_long(week_id: str) -> str:
    """'W50 · 7–13 Dec 2026' (the year only when the label lacks it)."""
    w = Week.parse(week_id)
    lab = week_label(w)
    return lab if str(w.end.year) in w.label else f"{lab} {w.end.year}"


def asset_v(name: str) -> str:
    """Short content hash of web/<name>, appended as ?v= so browsers fetch a changed file at once."""
    path = ROOT / "web" / name
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10] if path.exists() else "0"


@functools.cache
def environment() -> Environment:
    env = Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=select_autoescape(["j2", "html"]),
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters.update(fmt_date=fmt_date, week_long=week_long, run_time=fmt_run_time)
    env.globals.update(
        TYPE_LABELS=TYPE_LABELS, TYPE_STYLE=TYPE_STYLE, TOPIC_LABELS=TOPIC_LABELS,
        AI_ROLE_LABELS=AI_ROLE_LABELS, AI_ROLE_ICONS=AI_ROLE_ICONS, PRICING_LABELS=PRICING_LABELS,
        REASON_LABELS=REASON_LABELS, CATEGORY_LABELS=CATEGORY_LABELS, DISCLAIMER=DISCLAIMER,
        REPORT_SECTIONS=REPORT_SECTIONS, UNAVAILABLE_NOTE=UNAVAILABLE_NOTE, asset_v=asset_v,
    )
    return env


def render_page(template: str, **ctx: Any) -> str:
    return environment().get_template(template).render(**ctx)


# --------------------------------------------------------------------------- report page


@dataclass
class ReportLink:
    """Neighbouring report for the ‹ Previous / Next › links."""

    number: int
    week: str


def report_context(doc: ReportDoc, updates: list[Update], cfg: Config, *, has_pdf: bool,
                   prev: ReportLink | None, next_: ReportLink | None) -> dict[str, Any]:
    """Everything ``report.html.j2`` needs; tables come from data, never from model prose."""
    names = {c.id: c.name for c in cfg.companies}
    by_id = {u.id: u for u in updates}
    order = lambda u: (u.date, names.get(u.company, u.company), u.id)  # noqa: E731
    m = doc.metrics
    last_by_type = m.get("last_week_by_type")

    def sources(ids: list[str]) -> list[Update]:
        return [by_id[i] for i in ids if i in by_id]

    return {
        "doc": doc,
        "m": m,
        "names": names,
        "sections": doc.sections,
        "sources": sources,
        "quiet_week": doc.analysis == AnalysisStatus.quiet_week,
        "no_prose": doc.analysis in (AnalysisStatus.unavailable, AnalysisStatus.pending),
        "period": week_long(doc.week),
        "type_rows": [(t, n, None if last_by_type is None else last_by_type.get(t, 0))
                      for t, n in m["by_type"].items()],
        "ai_updates": sorted((u for u in updates if u.type == UpdateType.ai_feature), key=order),
        "pricing_updates": sorted((u for u in updates if u.type == UpdateType.pricing_change), key=order),
        "appendix": sorted(updates, key=order),
        "no_update_companies": [names.get(c, c) for c, n in m["by_company"].items() if n == 0],
        "has_pdf": has_pdf,
        "prev": prev,
        "next": next_,
    }


# --------------------------------------------------------------------------- PDF


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:  # no request lines in the build log
        pass


@contextlib.contextmanager
def serve_folder(folder: Path) -> Iterator[str]:
    """Serve ``folder`` on 127.0.0.1 (random free port) for the duration of the block."""
    handler = functools.partial(_QuietHandler, directory=str(folder))
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as httpd:
        httpd.daemon_threads = True
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_address[1]}"
        finally:
            httpd.shutdown()


_HEADER = ('<div style="width:100%;font:7.5pt Helvetica,Arial,sans-serif;color:#6B7280;padding:0 16mm;'
           'display:flex;justify-content:space-between"><span>{title}</span><span>{period}</span></div>')
_FOOTER = ('<div style="width:100%;font:6.5pt Helvetica,Arial,sans-serif;color:#6B7280;padding:0 16mm;'
           'display:flex;gap:12px;justify-content:space-between;align-items:flex-end">'
           '<span style="max-width:80%">{disclaimer}</span>'
           '<span style="white-space:nowrap"><span class="pageNumber"></span> / '
           '<span class="totalPages"></span></span></div>')


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_pdfs(site_dir: Path, jobs: list[tuple[str, Path, str, str]],
                timeout_ms: int = 60_000) -> dict[Path, str | None]:
    """Print each ``(page path relative to site_dir, pdf path, title, period)`` to an A4 PDF.

    Returns ``{pdf_path: None | error}``. A failure never raises (TDD §12: the web report is
    still published, its PDF link hidden).
    """
    results: dict[Path, str | None] = {}
    if not jobs:
        return results
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - playwright is pinned in requirements
        return {pdf: f"playwright not installed: {exc}" for _p, pdf, _t, _r in jobs}
    try:
        with serve_folder(site_dir) as base, sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page()
                page.emulate_media(media="print")
                for rel, pdf, title, period in jobs:
                    try:
                        page.goto(f"{base}/{rel}", wait_until="networkidle", timeout=timeout_ms)
                        page.evaluate("document.fonts.ready")
                        pdf.parent.mkdir(parents=True, exist_ok=True)
                        page.pdf(path=str(pdf), format="A4", print_background=True,
                                 display_header_footer=True, prefer_css_page_size=True,
                                 header_template=_HEADER.format(title=_esc(title), period=_esc(period)),
                                 footer_template=_FOOTER.format(disclaimer=_esc(DISCLAIMER)))
                        results[pdf] = None
                    except Exception as exc:  # noqa: BLE001 - one bad page must not stop the others
                        pdf.unlink(missing_ok=True)
                        results[pdf] = f"{type(exc).__name__}: {exc}"
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001 - e.g. Chromium not installed
        for _rel, pdf, _t, _r in jobs:
            results.setdefault(pdf, f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
    return results
