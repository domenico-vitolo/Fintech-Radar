"""Site build (TDD §10): pages, data files, report HTML, links, CSP rules, PDF. Offline, fake Gemini."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from markupsafe import escape as _escape

from radar import store
from radar.__main__ import main
from radar.config import load_config
from radar.llm import FakeBackend, LlmClient
from radar.models import AnalysisStatus, CompanyRun, CompanyRunStatus, RunLog, RunMode
from radar.render import fmt_run_time, week_long
from radar.report import DISCLAIMER, make_report
from radar.site import build_site, run_status
from radar.weeks import Week

CFG = load_config()


def esc(text: str) -> str:
    return str(_escape(text))

NOW = datetime(2026, 12, 21, 6, 30, tzinfo=UTC)
PAGES = ["index.html", "companies.html", "about.html", "reports/index.html",
         "reports/2026-W50.html", "reports/2026-W51.html"]


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[tuple[str, str, dict]] = []
        self.inline_scripts = 0
        self.style_attrs = 0
        self.handlers = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and "src" not in a:
            self.inline_scripts += 1
        if "style" in a:
            self.style_attrs += 1
        self.handlers += sum(1 for k in a if k.startswith("on"))
        for key in ("href", "src"):
            if a.get(key):
                self.refs.append((tag, a[key], a))


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory) -> Path:
    """Offline pipeline on the recorded fixtures (W50) + a quiet W51 with a failed company."""
    d = tmp_path_factory.mktemp("data")
    assert main(["run", "--fixtures", "--data-dir", str(d), "-q"]) == 0
    w51 = Week.parse("2026-W51")
    log = RunLog(week=w51.id, mode=RunMode.weekly, started_at=NOW, finished_at=NOW,
                 companies={"revolut": CompanyRun(status=CompanyRunStatus.ok),
                            "scalable": CompanyRun(status=CompanyRunStatus.failed, error="no_articles")},
                 report_generated=True, complete=True)
    store.save_run(log, d)
    store.save_updates(w51.id, [], d)
    s = CFG.settings.model_copy(deep=True)
    client = LlmClient(FakeBackend(lambda *_a, **_k: pytest.fail("quiet week must not call Gemini")), s)
    out = make_report(CFG, w51, client=client, data_dir=d, run_log=log, now=NOW)
    assert out.doc.analysis == AnalysisStatus.quiet_week
    return d


@pytest.fixture(scope="module")
def site(data_dir, tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("site") / "site"
    res = build_site(CFG, data_dir, out, pdf=False, now=NOW)
    assert sorted(res.pages) == sorted(PAGES)
    assert res.pdfs == []
    return out


def _read(site: Path, rel: str) -> str:
    return (site / rel).read_text(encoding="utf-8")


def test_files_and_data(site, data_dir):
    for rel in PAGES + ["data/updates.json", "data/meta.json", "assets/styles.css", "assets/app.js",
                        "assets/site.js", "assets/fonts.css", "assets/favicon.svg",
                        "assets/vendor/chart.umd.min.js", "assets/vendor/lucide.min.js", ".nojekyll"]:
        assert (site / rel).exists(), rel
    updates = json.loads(_read(site, "data/updates.json"))
    stored = store.load_updates("2026-W50", data_dir)
    assert {u["id"] for u in updates} == {u.id for u in stored}
    assert [u["date"] for u in updates] == sorted((u["date"] for u in updates), reverse=True)
    meta = json.loads(_read(site, "data/meta.json"))
    assert meta["current_week"] == "2026-W51" and meta["previous_week"] == "2026-W50"
    assert [w["id"] for w in meta["weeks"]] == ["2026-W50", "2026-W51"]
    assert meta["period_weeks"] == {"week": ["2026-W51"], "4w": ["2026-W50", "2026-W51"]}
    assert len(meta["companies"]) == 16 and meta["tracked_since"] == "2026-W50"
    # items checked per company = kept + dropped (same definition as metrics.items_checked)
    report = store.load_report("2026-W50", data_dir)
    assert sum(meta["checked"]["2026-W50"].values()) == report.metrics["items_checked"]


def test_every_page_has_disclaimer_nav_and_follows_csp(site):
    for rel in PAGES:
        html = _read(site, rel)
        assert esc(DISCLAIMER) in html, rel
        assert "Content-Security-Policy" in html and "default-src 'self'" in html
        assert 'name="robots"' not in html  # public site: no noindex (TDD §10.3)
        p = _Links()
        p.feed(html)
        assert (p.inline_scripts, p.style_attrs, p.handlers) == (0, 0, 0), rel
        assert html.count("<h1") == 1, rel


def test_internal_links_resolve(site):
    for rel in PAGES:
        p = _Links()
        p.feed(_read(site, rel))
        for tag, ref, attrs in p.refs:
            parts = urlsplit(ref)
            if parts.scheme in ("http", "https"):
                if tag == "a":
                    assert attrs.get("target") == "_blank" and "noopener" in attrs.get("rel", ""), ref
                continue
            if not parts.path:  # in-page anchor
                assert parts.fragment and f'id="{parts.fragment}"' in _read(site, rel), ref
                continue
            target = (site / rel).parent / parts.path
            assert target.resolve().exists() or ref.endswith(".pdf"), f"{rel}: {ref}"


def test_report_page_links_every_claim(site, data_dir):
    doc = store.load_report("2026-W50", data_dir)
    html = _read(site, "reports/2026-W50.html")
    by_id = {u.id: u for u in store.load_updates("2026-W50", data_dir)}
    for block in doc.sections.executive_summary + list(doc.sections.trends):
        assert esc(block.text) in html
        for i in block.update_ids:
            assert f'href="{by_id[i].source_url}"' in html
    for u in by_id.values():  # appendix lists every update with its link
        assert u.source_url in html
    assert "Weekly Report #1" in html and week_long("2026-W50") in html
    assert 'href="2026-W51.html"' in html  # next report link
    for _id, label in [("summary", "Executive summary"), ("appendix", "Appendix: all updates")]:
        assert f'id="{_id}"' in html and label in html
    assert "Download PDF" not in html  # built without PDFs → no download button


def test_quiet_week_report_and_archive(site):
    html = _read(site, "reports/2026-W51.html")
    assert "No customer-facing updates this week. 0 items checked, all filtered out." in html
    assert "Not checked this week (source failed): Scalable Capital." in html
    arch = _read(site, "reports/index.html")
    assert arch.index("Weekly Report #2") < arch.index("Weekly Report #1")  # newest first
    assert arch.count("Latest") == 1
    assert ".pdf" not in arch  # no PDF built → no PDF button


def test_overview_status_and_companies(site):
    idx = _read(site, "index.html")
    assert 'href="reports/2026-W51.html"' in idx  # latest report button
    assert "1 company not checked" in idx and "Scalable Capital" in idx
    assert f"Last run {fmt_run_time(NOW)} · next run Mon 28 Dec" in idx
    comp = _read(site, "companies.html")
    assert 'href="index.html?company=revolut"' in comp
    assert re.search(r"Revolut</span><span class=\"cnt\">\d+ update", comp)
    for heading in ("Neobanks", "Neo-brokers", "Digital platforms"):
        assert heading in comp


def test_run_status_next_monday_and_stale():
    names = {c.id: c.name for c in CFG.companies}
    sunday = datetime(2026, 12, 20, 20, 0, tzinfo=UTC)
    log = RunLog(week="2026-W51", mode=RunMode.weekly, started_at=sunday, finished_at=sunday)
    st = run_status(log, names, latest_report="2026-W50")
    assert st["next_run"] == "Mon 21 Dec" and st["not_checked"] == []
    assert st["stale_from"] == week_long("2026-W50")  # report not generated → showing older data
    assert run_status(None, names, None) is None


def test_cli_build_site_no_pdf(data_dir, tmp_path, capsys):
    out = tmp_path / "s"
    assert main(["build-site", "--data-dir", str(data_dir), "--out", str(out), "--no-pdf"]) == 0
    assert (out / "index.html").exists() and "6 pages, 0 PDF(s)" in capsys.readouterr().out


def test_empty_data_builds(tmp_path):
    res = build_site(CFG, tmp_path / "nodata", tmp_path / "site", pdf=False, now=NOW)
    assert "index.html" in res.pages
    meta = json.loads((tmp_path / "site" / "data" / "meta.json").read_text(encoding="utf-8"))
    assert meta["current_week"] is None and meta["weeks"] == []
    assert "No reports yet" in (tmp_path / "site" / "reports" / "index.html").read_text(encoding="utf-8")


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.skipif(not _chromium_available(), reason="Playwright Chromium not installed")
def test_pdf_render(data_dir, tmp_path):
    out = tmp_path / "site"
    res = build_site(CFG, data_dir, out, pdf=True, now=NOW)
    assert res.pdfs == ["reports/2026-W50.pdf", "reports/2026-W51.pdf"], res.warnings
    pdf = (out / "reports" / "2026-W50.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and len(pdf) < 2 * 1024 * 1024
    assert b"/URI" in pdf  # source links stay clickable
    assert 'href="2026-W50.pdf"' in (out / "reports" / "index.html").read_text(encoding="utf-8")


def test_pdf_failure_hides_link(data_dir, tmp_path, monkeypatch):
    import radar.site as site_mod

    monkeypatch.setattr(site_mod, "render_pdfs", lambda _out, jobs: {pdf: "boom" for _r, pdf, _t, _p in jobs})
    out = tmp_path / "site"
    res = build_site(CFG, data_dir, out, pdf=True, now=NOW)
    assert res.pdfs == [] and any("boom" in w for w in res.warnings)
    assert "Download PDF" not in (out / "reports" / "2026-W50.html").read_text(encoding="utf-8")
    assert ".pdf" not in (out / "reports" / "index.html").read_text(encoding="utf-8")
