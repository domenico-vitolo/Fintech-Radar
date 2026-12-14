"""Metrics (TDD §9), report validator and report step (TDD §8.2, §8.3), all with a fake Gemini."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from radar import store
from radar.config import load_config
from radar.llm import FakeBackend, LlmClient, Overloaded, QuotaExhausted
from radar.metrics import week_metrics
from radar.models import (
    CompanyRun,
    CompanyRunStatus,
    Counts,
    DroppedItem,
    ReportDoc,
    RunLog,
    RunMode,
    Topic,
    Update,
    make_update_id,
)
from radar.report import (
    DISCLAIMER,
    ReportDraft,
    ReportPrompt,
    make_report,
    report_markdown,
    report_number,
    validate_draft,
)
from radar.weeks import Week

CFG = load_config()
W50 = Week.parse("2026-W50")
W49 = W50.prev()
IDS = [c.id for c in CFG.companies]


def upd(company: str, day: int, type_: str = "product_launch", topics=("payments",), url: str | None = None,
        month: int = 12, **kw) -> Update:
    d = date(2026, month, day)
    url = url or f"https://{company}.example/{type_}/{day}/{'-'.join(topics)}"
    extra = {}
    if type_ == "ai_feature":
        extra["ai_role"] = kw.pop("ai_role", "self_service")
    if type_ == "pricing_change":
        extra["pricing_direction"] = kw.pop("pricing_direction", "down")
    return Update(id=make_update_id(company, d, url), company=company, date=d, week=Week.of(d).id, type=type_,
                  title=kw.pop("title", f"{company} {type_} {day}"),
                  summary=kw.pop("summary", f"{company} did something on day {day}."),
                  topics=list(topics), source_url=url, source_type="newsroom", confidence="high",
                  model="fake", extracted_at=datetime(2026, 12, 14, tzinfo=UTC), **extra, **kw)


def dropped(company: str, reason: str, n: int = 0) -> DroppedItem:
    return DroppedItem(company=company, url=f"https://{company}.example/d{n}-{reason}", title="x",
                       source_type="newsroom", published=date(2026, 12, 9), reason=reason)


WEEK = [
    upd("revolut", 8, "ai_feature", ("ai_assistance",), ai_role="self_service"),
    upd("revolut", 9, "product_launch", ("payments", "market_moves")),
    upd("wise", 10, "pricing_change", ("payments",), summary="Wise cuts EUR to HUF fees by 20%."),
    upd("bunq", 11, "ai_feature", ("ai_assistance", "financial_health"), ai_role="supports_human"),
    upd("n26", 12, "ux_change", ("platform_everyday",)),
]
PREV = [upd("revolut", 1, "ai_feature", ("ai_assistance",)),
        upd("klarna", 2, "product_launch", ("payments",))]


def _client(responder, **limits) -> LlmClient:
    s = CFG.settings.model_copy(deep=True)
    s.limits.min_seconds_between_calls = 0
    for k, v in limits.items():
        setattr(s.limits, k, v)
    return LlmClient(FakeBackend(responder), s, sleep=lambda _x: None)


def _seed(tmp_path, week_updates=WEEK, prev=PREV, drops=None):
    store.save_updates(W50.id, list(week_updates), tmp_path)
    if prev is not None:
        store.save_updates(W49.id, list(prev), tmp_path)
        store.save_run(RunLog(week=W49.id, mode=RunMode.weekly, started_at=datetime(2026, 12, 7, tzinfo=UTC),
                              complete=True), tmp_path)
    store.merge_dropped_into_week(W50.id, drops if drops is not None else
                                  [dropped("revolut", "marketing"), dropped("wise", "bugfix", 1),
                                   dropped("wise", "bugfix", 2)], tmp_path)


def good_draft(updates=WEEK) -> dict:
    i = {f"{u.company}-{u.type.value}": u.id for u in updates}
    return {
        "executive_summary": [
            {"text": "Wise cuts EUR to HUF fees by 20%.", "update_ids": [i["wise-pricing_change"]]},
            {"text": "Revolut launches an AI assistant.", "update_ids": [i["revolut-ai_feature"]]},
        ],
        "ai_tracker_analysis": [{"text": "Two AI features: one self-service, one supporting staff.",
                                 "update_ids": [i["revolut-ai_feature"], i["bunq-ai_feature"]]}],
        "deep_dives": [
            {"topic": "payments", "paragraphs": [{"text": "Payments moved.",
                                                  "update_ids": [i["revolut-product_launch"],
                                                                 i["wise-pricing_change"]]}]},
            {"topic": "ai_assistance", "paragraphs": [{"text": "AI moved.",
                                                       "update_ids": [i["revolut-ai_feature"],
                                                                      i["bunq-ai_feature"]]}]},
        ],
        "trends": [{"text": "AI assistants at two companies.",
                    "update_ids": [i["revolut-ai_feature"], i["bunq-ai_feature"]]}],
        "incumbent_implications": [{"text": "Banks may need an assistant.",
                                    "update_ids": [i["revolut-ai_feature"]]}],
    }


# --------------------------------------------------------------------------- metrics


def test_week_metrics_counts():
    run = RunLog(week=W50.id, mode=RunMode.weekly, started_at=datetime(2026, 12, 14, tzinfo=UTC),
                 companies={"revolut": CompanyRun(status=CompanyRunStatus.ok),
                            "scalable": CompanyRun(status=CompanyRunStatus.failed, error="x"),
                            "vivid": CompanyRun(status=CompanyRunStatus.partial)},
                 totals=Counts(queued=2))
    drops = [dropped("revolut", "marketing"), dropped("wise", "bugfix", 1), dropped("wise", "bugfix", 2)]
    m = week_metrics(W50.id, {W49.id: PREV, W50.id: WEEK}, drops, IDS, prev_week=W49.id, run_log=run)
    assert m["updates_this_week"] == 5 and m["updates_last_week"] == 2 and m["delta_vs_last_week"] == 3
    assert m["ai_features_this_week"] == 2 and m["ai_features_tracked"] == 3  # since W49
    assert m["ai_features_by_company"] == {"revolut": 2, "bunq": 1}
    assert m["pricing_changes"] == 1
    assert m["items_checked"] == 8 and m["filtered_out"] == 3
    assert m["filtered_by_reason"] == {"bugfix": 2, "marketing": 1}
    assert m["by_type"] == {"product_launch": 1, "ai_feature": 2, "pricing_change": 1, "ux_change": 1}
    assert m["last_week_by_type"]["ai_feature"] == 1
    assert m["most_active"][0] == {"company": "revolut", "count": 2} and len(m["most_active"]) == 4
    assert m["companies_active"] == 4 and m["companies_monitored"] == 16
    assert m["companies_not_checked"] == ["scalable"] and m["companies_partial"] == ["vivid"]
    assert m["queued"] == 2
    assert m["ai_role_split"] == {"replaces_human": 0, "supports_human": 1, "self_service": 1}
    assert m["deep_dive_topics"] == ["ai_assistance", "payments"]  # fixed topic order, >= 2 updates
    assert m["quiet_topics"] == ["investing_wealth", "platform_everyday", "financial_health",
                                 "young_customers", "trust_security", "market_moves"]
    json.dumps(m)  # serializable


def test_metrics_first_week_has_no_delta_and_tracked_since():
    m = week_metrics(W50.id, {W50.id: WEEK}, [], IDS, prev_week=W49.id)
    assert m["updates_last_week"] is None and m["delta_vs_last_week"] is None
    m2 = week_metrics(W50.id, {W49.id: PREV, W50.id: WEEK}, [], IDS, prev_week=W49.id, tracked_since=W50.id)
    assert m2["ai_features_tracked"] == 2


def test_most_active_is_top_five():
    ups = [upd(c, 8 + n % 5) for n, c in enumerate(IDS[:7])] + [upd("wise", 13, "ux_change"),
                                                              upd("wise", 12, "ux_change")]
    m = week_metrics(W50.id, {W50.id: ups}, [], IDS, prev_week=W49.id)
    assert len(m["most_active"]) == 5 and m["most_active"][0]["company"] == "wise"


# --------------------------------------------------------------------------- validator


def _metrics(updates=WEEK):
    return week_metrics(W50.id, {W50.id: list(updates)}, [], IDS, prev_week=W49.id)


def test_validator_accepts_good_draft():
    v = validate_draft(ReportDraft.model_validate(good_draft()), WEEK, _metrics())
    assert v.problems == [] and v.warnings == [] and not v.fatal
    assert [d.topic for d in v.sections.deep_dives] == [Topic.ai_assistance, Topic.payments]  # fixed order
    assert v.sections.trends[0].company_count == 2
    assert Topic.market_moves in v.sections.quiet_topics


def test_validator_removes_fake_references():
    d = good_draft()
    d["executive_summary"][0]["update_ids"].append("revolut-2026-12-31-abcdef")  # invented id
    d["executive_summary"].append({"text": "Invented news.", "update_ids": ["monzo-2026-12-09-000000"]})
    v = validate_draft(ReportDraft.model_validate(d), WEEK, _metrics())
    assert len(v.sections.executive_summary) == 2  # the invented block is dropped
    assert all(i in {u.id for u in WEEK} for b in v.sections.executive_summary for i in b.update_ids)
    assert any("unknown update_id 'revolut-2026-12-31-abcdef'" in p for p in v.problems)
    assert any("block dropped" in p for p in v.problems)


def test_validator_trend_needs_two_companies():
    d = good_draft()
    rev = [u.id for u in WEEK if u.company == "revolut"]
    d["trends"] = [{"text": "Revolut is busy.", "update_ids": rev},
                   {"text": "One id.", "update_ids": rev[:1]}]
    v = validate_draft(ReportDraft.model_validate(d), WEEK, _metrics())
    assert v.sections.trends == [] and sum("2 different companies" in p for p in v.problems) == 2


def test_validator_quiet_topics_and_deep_dive_rules():
    d = good_draft()
    n26 = next(u.id for u in WEEK if u.company == "n26")
    d["deep_dives"].append({"topic": "platform_everyday", "paragraphs": [{"text": "x", "update_ids": [n26]}]})
    d["deep_dives"][0]["paragraphs"][0]["update_ids"].append(n26)  # not tagged payments
    d["deep_dives"].append({"topic": "crypto", "paragraphs": [{"text": "x", "update_ids": [n26]}]})
    v = validate_draft(ReportDraft.model_validate(d), WEEK, _metrics())
    topics = [dd.topic.value for dd in v.sections.deep_dives]
    assert topics == ["ai_assistance", "payments"]
    assert n26 not in v.sections.deep_dives[1].paragraphs[0].update_ids
    assert "platform_everyday" in [t.value for t in v.sections.quiet_topics]  # recomputed in code
    assert any("fewer than 2 updates" in p for p in v.problems)
    assert any("unknown topic 'crypto'" in p for p in v.problems)
    assert any("not tagged payments" in p for p in v.problems)


def test_validator_missing_deep_dive_and_ai_tracker_restricted():
    d = good_draft()
    d["deep_dives"] = d["deep_dives"][:1]
    wise = next(u.id for u in WEEK if u.company == "wise")
    d["ai_tracker_analysis"][0]["update_ids"].append(wise)
    v = validate_draft(ReportDraft.model_validate(d), WEEK, _metrics())
    assert any("missing for ai_assistance" in p for p in v.problems)
    assert wise not in v.sections.ai_tracker_analysis[0].update_ids


def test_validator_urls_numbers_and_limits():
    d = good_draft()
    d["executive_summary"][0]["text"] = "Wise cuts fees by 20% for 37 currencies, see https://wise.com/x."
    d["executive_summary"] += [dict(d["executive_summary"][1]) for _ in range(5)]
    v = validate_draft(ReportDraft.model_validate(d), WEEK, _metrics())
    assert "https://" not in v.sections.executive_summary[0].text
    assert any("contains a URL" in p for p in v.problems)
    assert len(v.sections.executive_summary) == 5
    assert any("37" in w and "20" not in w.split(":")[-1] for w in v.warnings)  # 20 is in the summary


def test_validator_empty_executive_summary_is_fatal():
    d = good_draft()
    d["executive_summary"] = [{"text": "x", "update_ids": ["nope-2026-12-09-000000"]}]
    v = validate_draft(ReportDraft.model_validate(d), WEEK, _metrics())
    assert v.fatal


# --------------------------------------------------------------------------- report step


def test_quiet_week_makes_no_call(tmp_path):
    _seed(tmp_path, week_updates=[], drops=[dropped("wise", "bugfix")])
    client = _client(lambda *a: pytest.fail("no call expected"))
    out = make_report(CFG, W50, client=client, data_dir=tmp_path)
    assert out.final and out.doc.analysis.value == "quiet_week" and out.doc.model is None
    assert out.doc.sections.quiet_topics == list(Topic)
    md = report_markdown(out.doc, [], CFG)
    assert "No customer-facing updates this week. 1 items checked, all filtered out." in md


def test_good_report_one_call_and_saved(tmp_path):
    _seed(tmp_path)
    prompts = []
    client = _client(lambda m, s, p: prompts.append(p) or good_draft())
    out = make_report(CFG, W50, client=client, data_dir=tmp_path)
    assert out.final and out.calls == 1 and out.doc.analysis.value == "ok"
    assert out.doc.model == CFG.settings.models.report and out.doc.number == 1
    saved = store.load_report(W50.id, tmp_path)
    assert saved == out.doc
    assert saved.metrics["updates_this_week"] == 5 and saved.metrics["delta_vs_last_week"] == 3
    # the model sees ids and summaries, never URLs
    assert WEEK[0].id in prompts[0] and "https://" not in prompts[0]
    assert "- ai_assistance\n- payments" in prompts[0]


def test_retry_feeds_problems_back_and_keeps_better(tmp_path):
    _seed(tmp_path)
    bad = good_draft()
    bad["trends"][0]["update_ids"] = bad["trends"][0]["update_ids"][:1]
    answers = [bad, good_draft()]
    prompts = []
    client = _client(lambda m, s, p: prompts.append(p) or answers[len(prompts) - 1])
    out = make_report(CFG, W50, client=client, data_dir=tmp_path)
    assert out.calls == 2 and out.problems == [] and len(out.doc.sections.trends) == 1
    assert "previous answer had these problems" in prompts[1] and "2 different companies" in prompts[1]


def test_unusable_twice_gives_code_only_report(tmp_path):
    _seed(tmp_path)
    useless = {"executive_summary": [{"text": "x", "update_ids": ["fake-2026-12-09-000000"]}],
               "ai_tracker_analysis": [], "deep_dives": [], "trends": [], "incumbent_implications": []}
    client = _client(lambda *a: useless)
    out = make_report(CFG, W50, client=client, data_dir=tmp_path)
    assert out.final and out.calls == 2 and out.doc.analysis.value == "unavailable" and out.doc.model is None
    assert out.doc.sections.executive_summary == []
    md = report_markdown(out.doc, WEEK, CFG)
    assert "Analysis unavailable this week." in md and "## 8. Appendix" in md
    assert all(u.source_url in md for u in WEEK)  # appendix still complete


def test_invalid_json_twice_gives_code_only_report(tmp_path):
    _seed(tmp_path)
    out = make_report(CFG, W50, client=_client(lambda *a: "not json"), data_dir=tmp_path)
    assert out.final and out.doc.analysis.value == "unavailable"


@pytest.mark.parametrize("err", [QuotaExhausted("day"), Overloaded("busy")])
def test_gemini_unavailable_leaves_report_pending(tmp_path, err):
    _seed(tmp_path)
    out = make_report(CFG, W50, client=_client(lambda *a: err), data_dir=tmp_path)
    assert not out.final and out.doc.analysis.value == "pending"
    assert store.load_report(W50.id, tmp_path).analysis.value == "pending"
    # the catch-up run writes the prose
    out2 = make_report(CFG, W50, client=_client(lambda *a: good_draft()), data_dir=tmp_path)
    assert out2.final and out2.doc.analysis.value == "ok"


def test_unchanged_updates_reuse_prose_force_rewrites(tmp_path):
    _seed(tmp_path)
    first = make_report(CFG, W50, client=_client(lambda *a: good_draft()), data_dir=tmp_path)
    again = make_report(CFG, W50, client=_client(lambda *a: pytest.fail("no call")), data_dir=tmp_path)
    assert again.reused and again.doc.sections == first.doc.sections
    forced = make_report(CFG, W50, client=_client(lambda *a: good_draft()), data_dir=tmp_path, force=True)
    assert forced.calls == 1 and not forced.reused
    # a new update changes the digest → new prose
    store.merge_updates_into_week(W50.id, [upd("monzo", 13, "ux_change", ("young_customers",))], tmp_path)
    changed = make_report(CFG, W50, client=_client(lambda *a: good_draft()), data_dir=tmp_path)
    assert changed.calls == 1 and changed.doc.metrics["updates_this_week"] == 6


def test_report_number_is_position_of_week(tmp_path):
    assert report_number("2026-W50", tmp_path) == 1
    for w in ("2026-W48", "2026-W49", "2026-W50"):
        (tmp_path / "reports").mkdir(exist_ok=True)
        (tmp_path / "reports" / f"{w}.json").write_text("{}", encoding="utf-8")
    assert report_number("2026-W49", tmp_path) == 2 and report_number("2026-W51", tmp_path) == 4


def test_prompt_renders_all_placeholders():
    text = ReportPrompt.load().render(W50, WEEK, {"revolut": "Revolut"}, ["payments"])
    assert "{{" not in text and "Week: 2026-W50 (7 Dec 2026 to 13 Dec 2026)" in text
    rec = json.loads(next(line for line in text.splitlines() if line.startswith("{")))
    assert set(rec) >= {"id", "company", "type", "title", "summary", "topics"} and "source_url" not in rec


def test_markdown_has_all_sections_and_links(tmp_path):
    _seed(tmp_path)
    doc = make_report(CFG, W50, client=_client(lambda *a: good_draft()), data_dir=tmp_path).doc
    md = report_markdown(ReportDoc.model_validate(doc.dump()), WEEK, CFG)
    for n, title in enumerate(["Executive summary", "Metrics overview", "AI tracker",
                               "Pricing and fee changes", "Topic deep dives", "Trends",
                               "What this means for incumbent banks",
                               "Appendix"], 1):
        assert f"## {n}. {title}" in md
    assert "Weekly Report #1" in md and "W50 · 7–13 Dec 2026" in md and DISCLAIMER in md
    for line in md.splitlines():  # every prose bullet ends with source links
        if line.startswith("- ") and not line.startswith("- **"):
            assert "[↗ " in line, line
    assert "Self-service" in md and "Supports human" in md and "↓ Decrease" in md
    assert "Quiet this week: Investing and wealth" in md
    assert "(2 companies)" in md and "+3 vs last week" in md
