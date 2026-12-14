"""Dedupe, typed store and the offline pipeline run (fixtures + fake LLM), TDD §7.2/§7.4/§14."""

import json
from datetime import UTC, date, datetime

from radar import store
from radar.__main__ import main
from radar.config import load_config
from radar.dedupe import drop_seen, looks_english, merge_candidates, merge_updates, titles_match
from radar.llm import FakeBackend, LlmClient, QuotaExhausted
from radar.models import Candidate, DroppedItem, DropReason, RunMode, Update
from radar.pipeline import (
    FIXTURE_WEEK,
    fixture_backend,
    fixture_collect_fn,
    review_markdown,
    run_week,
)
from radar.weeks import Week

CFG = load_config()
W50 = Week.parse(FIXTURE_WEEK)
THREE = [CFG.company(c) for c in ("revolut", "wise", "traderepublic")]


def cand(url, title, source="newsroom", text="Some English text about the new feature for the customers.",
         day=date(2026, 12, 9), company="revolut"):
    return Candidate(company=company, source_type=source, url=url, title=title, published=day, text=text)


def upd(uid_url, title, source="newsroom", company="revolut", day=date(2026, 12, 9)):
    from radar.models import make_update_id
    return Update(id=make_update_id(company, day, uid_url), company=company, date=day, week="2026-W50",
                  type="product_launch", title=title, summary="s", topics=["payments"], source_url=uid_url,
                  source_type=source, confidence="high", model="m",
                  extracted_at=datetime(2026, 12, 14, tzinfo=UTC))


# --------------------------------------------------------------------------- dedupe

NL_TEXT = "bunq lanceert vandaag een nieuwe functie voor alle gebruikers in Nederland en Duitsland."


def test_titles_match_is_strict_about_subsets():
    assert titles_match("Uber and Revolut Pay: Partnership Expansion",
                        "uber and revolut pay partnership expansion")
    assert not titles_match("Revolut launches new card", "Revolut launches new card in Austria and Germany")
    assert not titles_match("", "x")


def test_drop_seen_by_url_and_hash():
    a = cand("https://a/1", "A")
    b = cand("https://a/2", "B")
    seen = {a.url: a.content_hash, b.url: "other-hash"}
    new, old = drop_seen([a, b], seen)
    assert new == [b] and old == [a]  # b changed since last time → processed again


def test_merge_keeps_best_source_and_records_others():
    rss = cand("https://feed/x?utm_source=rss", "Revolut Pay now in Uber", source="rss")
    news = cand("https://www.revolut.com/news/x", "Revolut Pay now in Uber", text="longer " * 20)
    app = cand("https://apps.apple.com/at/app/id1", "Revolut Pay now in Uber", source="app_store")
    other = cand("https://www.revolut.com/news/y", "Something else entirely")
    items = merge_candidates([rss, news, app, other])
    assert [i.candidate.url for i in items] == [news.url, app.url, other.url]
    assert items[0].also_seen_in == [rss.url]


def test_merge_language_twins_same_day():
    en = cand("https://press.bunq.com/1-en", "bunq launches X",
              text="bunq today launches a new feature for all of the users in the Netherlands and Germany.")
    nl = cand("https://press.bunq.com/1-nl", "bunq lanceert X",
              text=NL_TEXT)
    later = cand("https://press.bunq.com/2-nl", "bunq opent kantoor in Madrid", day=date(2026, 12, 10),
                 text=NL_TEXT)
    assert looks_english(en.text) and not looks_english(nl.text)
    items = merge_candidates([nl, en, later])
    assert [i.candidate.url for i in items] == [en.url, later.url]
    assert items[0].also_seen_in == [nl.url]


def test_merge_never_crosses_companies():
    a = cand("https://a/1", "Same title for both", company="revolut")
    b = cand("https://b/1", "Same title for both", company="n26")
    assert len(merge_candidates([a, b])) == 2


def test_merge_updates_after_extraction():
    a = upd("https://x/en", "Trade Republic raises Saveback to 1.5%")
    b = upd("https://x/de", "Trade Republic raises Saveback to 1.5 %", source="rss")
    c = upd("https://x/other", "Trade Republic adds bonds")
    kept, gone = merge_updates([b, a, c])
    assert [k.source_url for k in kept] == [a.source_url, c.source_url] and gone == [b]
    assert kept[0].also_seen_in == [b.source_url]


# --------------------------------------------------------------------------- store


def test_week_files_merge_by_key(tmp_path):
    a, b = upd("https://x/1", "A"), upd("https://x/2", "B")
    store.merge_updates_into_week("2026-W50", [a], tmp_path)
    merged = store.merge_updates_into_week("2026-W50", [b], tmp_path)
    assert {u.id for u in merged} == {a.id, b.id}
    merged = store.merge_updates_into_week("2026-W50", [], tmp_path, remove_ids={a.id})
    assert [u.id for u in store.load_updates("2026-W50", tmp_path)] == [b.id]

    d = DroppedItem(company="revolut", url="https://x/2", title="B", source_type="newsroom",
                    published=date(2026, 12, 9), reason=DropReason.marketing)
    store.merge_dropped_into_week("2026-W50", [d], tmp_path)
    assert store.merge_dropped_into_week("2026-W50", [], tmp_path, kept_urls={"https://x/2"}) == []


# --------------------------------------------------------------------------- pipeline


def _client(backend=None):
    s = CFG.settings.model_copy(deep=True)
    s.limits.min_seconds_between_calls = 0
    return LlmClient(backend or fixture_backend(), s, sleep=lambda _x: None)


def _run(tmp_path, backend=None):
    return run_week(CFG, W50, client=_client(backend), collect_fn=fixture_collect_fn(), data_dir=tmp_path,
                    companies=THREE, mode=RunMode.weekly)


def test_offline_pipeline_on_fixtures(tmp_path):
    res = _run(tmp_path)
    kept = {u.company: [] for u in res.kept}
    for u in res.kept:
        kept[u.company].append(u.title)
    assert len(res.kept) == 4 and set(kept) == {"revolut", "wise", "traderepublic"}
    reasons = sorted(d.reason.value for d in res.dropped)
    assert reasons == ["bugfix", "hiring", "marketing", "out_of_window", "unverifiable"]
    tr = next(u for u in res.kept if u.company == "traderepublic")
    assert tr.also_seen_in == ["https://traderepublic.com/de-de/presse/karten-cashback-2026"]  # German twin
    wise = next(u for u in res.kept if u.company == "wise")
    assert wise.confidence.value == "low" and wise.ai_role is None  # quote fixed on retry

    # files written and valid
    assert len(store.load_updates("2026-W50", tmp_path)) == 4
    assert len(store.load_dropped("2026-W49", tmp_path)) == 1  # the 30 Nov item, stored under its own week
    assert len(store.load_dropped("2026-W50", tmp_path)) == 4
    log = store.load_run("2026-W50", tmp_path)
    assert log.complete and log.totals.kept == 4 and log.totals.candidates == 10 and log.totals.new == 9
    assert log.llm["gemini-3.5-flash-lite"].calls == 9
    assert store.load_snapshot("revolut", tmp_path).version == "10.160"
    seen = store.load_seen(tmp_path)
    assert "https://traderepublic.com/de-de/presse/karten-cashback-2026" in seen
    md = review_markdown(res, CFG)
    assert "Revolut Pay becomes a payment option" in md and "| hiring |" in md
    assert "Gemini calls: **11**" in md  # 9 extraction + 2 report

    # report: first recorded answer has an invented id etc., the retry fixes it (TDD §8.2)
    rep = res.report
    assert rep.final and rep.calls == 2 and rep.problems == [] and log.report_generated
    doc = store.load_report("2026-W50", tmp_path)
    assert doc.number == 1 and doc.analysis.value == "ok" and len(doc.sections.executive_summary) == 4
    assert [d.topic.value for d in doc.sections.deep_dives] == ["investing_wealth", "payments"]
    assert doc.metrics["updates_this_week"] == 4 and doc.metrics["updates_last_week"] is None
    assert log.llm["gemini-3.7-flash"].calls == 2


def test_rerun_is_idempotent_and_makes_no_calls(tmp_path):
    first = _run(tmp_path)
    backend = fixture_backend()
    second = _run(tmp_path, backend)
    assert backend.calls == [] and second.skipped_seen == 9 and second.kept == []  # out_of_window: not seen
    assert {u.id for u in store.load_updates("2026-W50", tmp_path)} == {u.id for u in first.kept}


def test_daily_limit_queues_rest_and_resume_finishes(tmp_path):
    n = {"calls": 0}
    real = fixture_backend()

    def limited(model, system, prompt):
        n["calls"] += 1
        if n["calls"] > 2:
            return QuotaExhausted("day")
        return real.responder(model, system, prompt)

    res = _run(tmp_path, FakeBackend(limited))
    log = store.load_run("2026-W50", tmp_path)
    assert res.queued and not log.complete and log.totals.queued == len(res.queued)
    assert store.load_snapshot("revolut", tmp_path) is not None or "revolut" in {
        q.candidate.company for q in res.queued}

    res2 = _run(tmp_path)  # next day: resumes, only the queued ones are sent
    assert not res2.queued and store.load_run("2026-W50", tmp_path).complete
    assert len(store.load_updates("2026-W50", tmp_path)) == 4


def test_cli_fixtures_run(tmp_path, capsys):
    review = tmp_path / "check.md"
    assert main(["run", "--fixtures", "-q", "--review", str(review)]) == 0
    out = capsys.readouterr().out
    assert "kept 4" in out and "data/ unchanged" in out
    assert "## Dropped items" in review.read_text(encoding="utf-8")
    assert "Report #1 for 2026-W50: analysis ok, 2 Gemini call(s)" in out


def test_daily_limit_on_report_keeps_week_incomplete(tmp_path):
    real = fixture_backend()

    def no_report(model, system, prompt):
        return QuotaExhausted("day") if "Weekly Report" in system else real.responder(model, system, prompt)

    res = _run(tmp_path, FakeBackend(no_report))
    log = store.load_run("2026-W50", tmp_path)
    assert not res.queued and not log.complete and not log.report_generated
    assert store.load_report("2026-W50", tmp_path).analysis.value == "pending"
    backend = fixture_backend()
    _run(tmp_path, backend)  # catch-up: nothing new to extract, only the report
    assert len(backend.calls) == 2 and store.load_run("2026-W50", tmp_path).complete
    assert store.load_report("2026-W50", tmp_path).analysis.value == "ok"


def test_fixture_files_are_valid():
    from radar.pipeline import FIXTURES_DIR
    raw = json.loads((FIXTURES_DIR / "candidates.json").read_text(encoding="utf-8"))
    for cid, rec in raw.items():
        if cid.startswith("_"):
            continue
        for c in rec["candidates"]:
            Candidate.model_validate(c)


def test_merge_updates_same_day_translation_twins():
    en = upd("https://press.bunq.com/1-en", "bunq adds Wero payments across the EU", company="bunq")
    de = upd("https://press.bunq.com/1-de", "bunq launches Wero payments across the EU", company="bunq")
    later = upd("https://press.bunq.com/2", "bunq launches Wero payments in Spain", company="bunq",
                day=date(2026, 12, 10))
    k1 = upd("https://k/1", "Klarna launches flexible virtual card in Canada", company="klarna")
    k2 = upd("https://k/2", "Klarna launches flexible payment options at Lakeland in the UK",
             company="klarna")
    kept, gone = merge_updates([en, de, later, k1, k2])
    assert len(gone) == 1 and gone[0].id in (en.id, de.id)  # same day: merged
    assert {later.id, k1.id, k2.id} <= {u.id for u in kept} and len(kept) == 4  # others stay apart
    twin = next(u for u in kept if u.id in (en.id, de.id))
    assert twin.also_seen_in == [gone[0].source_url]
