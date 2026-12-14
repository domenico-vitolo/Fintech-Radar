"""Launch backfill (PRD §7.1, TDD §7.1/§8.4): weeks run oldest first, resume after the daily
limit, reports renumbered without new calls. Offline: recorded candidates + fake LLM."""

from datetime import UTC, date, datetime

from radar import store
from radar.__main__ import main
from radar.collect import CompanyCollect
from radar.config import load_config
from radar.llm import FakeBackend, LlmClient, QuotaExhausted
from radar.models import AppStoreSnapshot, RunMode
from radar.pipeline import FIXTURE_WEEK, fixture_backend, fixture_collect_fn, run_backfill, run_week
from radar.weeks import Week

CFG = load_config()
W50 = Week.parse(FIXTURE_WEEK)
W49 = W50.prev()
THREE = [CFG.company(c) for c in ("revolut", "wise", "traderepublic")]
LITE = CFG.settings.models.extract
FLASH = CFG.settings.models.report


def _client(backend=None):
    s = CFG.settings.model_copy(deep=True)
    s.limits.min_seconds_between_calls = 0
    return LlmClient(backend or fixture_backend(), s, sleep=lambda _x: None)


def _backfill(tmp_path, backend=None, weeks=(W49, W50)):
    return run_backfill(CFG, list(weeks), client=_client(backend), collect_fn=fixture_collect_fn(),
                        data_dir=tmp_path, companies=THREE)


def test_backfill_runs_weeks_oldest_first_with_own_logs_and_reports(tmp_path):
    res = _backfill(tmp_path, weeks=(W50, W49))  # order given doesn't matter
    assert res.complete and list(res.ran) == ["2026-W49", "2026-W50"] and res.skipped == []

    w49, w50 = store.load_run("2026-W49", tmp_path), store.load_run("2026-W50", tmp_path)
    assert w49.mode == RunMode.backfill and w50.mode == RunMode.backfill and w49.complete and w50.complete
    # the 30 Nov item is checked in its own week; W50's items were only "outside the week" there
    titles = [d.title for d in store.load_dropped("2026-W49", tmp_path)]
    assert titles == ["Revolut to launch first ATMs in the UK"]
    assert w49.llm[LITE].calls == 1 and FLASH not in w49.llm  # quiet week: no report call
    assert w50.llm[LITE].calls == 9 and w50.llm[FLASH].calls == 2  # per week, not cumulative
    assert len(store.load_updates("2026-W50", tmp_path)) == 4
    w50_dropped = {d.reason.value for d in store.load_dropped("2026-W50", tmp_path)}
    assert "out_of_window" not in w50_dropped  # replaced by the real verdicts of the W50 run

    r49, r50 = store.load_report("2026-W49", tmp_path), store.load_report("2026-W50", tmp_path)
    assert (r49.number, r49.analysis.value) == (1, "quiet_week")
    assert (r50.number, r50.analysis.value) == (2, "ok")
    assert r50.metrics["updates_last_week"] == 0 and r50.metrics["ai_features_tracked_since"] == "2026-W49"


def test_out_of_window_items_are_not_marked_seen(tmp_path):
    run_week(CFG, W49, client=_client(), collect_fn=fixture_collect_fn(), data_dir=tmp_path,
             companies=THREE, mode=RunMode.backfill)
    seen = store.load_seen(tmp_path)
    assert "https://www.revolut.com/news/revolut_to_launch_first_atms_in_the_uk/" in seen
    assert "https://www.revolut.com/news/uber_and_revolut_pay_partnership_expansion/" not in seen


def test_backfill_stops_on_daily_limit_and_resumes(tmp_path):
    n = {"calls": 0}
    real = fixture_backend()

    def limited(model, system, prompt):
        n["calls"] += 1
        return QuotaExhausted("day") if n["calls"] > 3 else real.responder(model, system, prompt)

    res = _backfill(tmp_path, FakeBackend(limited), weeks=(W49, W50, W50.next()))
    assert res.stopped_at == "2026-W50" and list(res.ran) == ["2026-W49", "2026-W50"]
    assert not store.load_run("2026-W50", tmp_path).complete
    assert store.load_run("2026-W51", tmp_path) is None  # later weeks wait for this one

    backend = fixture_backend()
    res2 = _backfill(tmp_path, backend, weeks=(W49, W50))  # next day
    assert res2.complete and res2.skipped == ["2026-W49"] and list(res2.ran) == ["2026-W50"]
    assert store.load_run("2026-W50", tmp_path).complete
    assert len(store.load_updates("2026-W50", tmp_path)) == 4
    extract_calls = [c for c in backend.calls if c[0] == LITE]
    assert 0 < len(extract_calls) < 9  # only what was queued (2 were done before the limit)


def test_backfill_renumbers_an_existing_later_report_without_calls(tmp_path):
    run_week(CFG, W50, client=_client(), collect_fn=fixture_collect_fn(), data_dir=tmp_path,
             companies=THREE, mode=RunMode.weekly)
    assert store.load_report("2026-W50", tmp_path).number == 1
    prose = store.load_report("2026-W50", tmp_path).sections

    backend = fixture_backend()
    res = _backfill(tmp_path, backend)
    assert res.skipped == ["2026-W50"] and list(res.ran) == ["2026-W49"]
    assert "2026-W50" in res.refreshed
    r50 = store.load_report("2026-W50", tmp_path)
    assert r50.number == 2 and r50.sections == prose and r50.metrics["updates_last_week"] == 0
    assert not [c for c in backend.calls if c[0] == FLASH]
    assert store.load_run("2026-W50", tmp_path).mode == RunMode.weekly  # untouched


def test_app_store_version_released_after_the_window_is_not_saved(tmp_path):
    snap = AppStoreSnapshot(company="revolut", app_store_id=932493382, version="10.160",
                            release_date=date(2026, 12, 10), checked_at=datetime(2026, 12, 14, tzinfo=UTC))

    def collect(companies, window, snapshots):
        return [CompanyCollect("revolut", candidates=[], snapshot=snap)]

    run_week(CFG, W49, client=_client(), collect_fn=collect, data_dir=tmp_path,
             companies=[CFG.company("revolut")], mode=RunMode.backfill, write_report=False)
    assert store.load_snapshot("revolut", tmp_path) is None  # W50 must still see it as new
    run_week(CFG, W50, client=_client(), collect_fn=collect, data_dir=tmp_path,
             companies=[CFG.company("revolut")], mode=RunMode.backfill, write_report=False)
    assert store.load_snapshot("revolut", tmp_path).version == "10.160"


def test_cli_backfill_fixtures(tmp_path, capsys):
    assert main(["backfill", "--fixtures", "--weeks", "2"]) == 2  # never into data/
    capsys.readouterr()
    assert main(["backfill", "--fixtures", "--weeks", "2", "-q", "--data-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Backfill 2026-W49 → 2026-W50" in out
    assert "#1" in out and "#2" in out and "quiet_week" in out
    assert "Gemini calls this run: 12" in out  # 1 + 9 extraction, 2 report

    assert main(["summary", "--week", "2026-W50", "--weeks", "2", "--data-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "## Fintech Radar: 2026-W49" in out and "## Fintech Radar: 2026-W50" in out


def test_tests_cannot_reach_gemini(capsys):
    assert main(["backfill"]) == 2  # conftest blanks the keys: a live backfill stops at once
    assert "GEMINI_API_KEY is not set" in capsys.readouterr().err


def test_rerun_of_an_older_week_refreshes_later_reports(tmp_path):
    _backfill(tmp_path)
    assert store.load_report("2026-W50", tmp_path).metrics["updates_last_week"] == 0
    # pretend W49 now has an update (e.g. a fix found it), then re-run W49
    u = store.load_updates("2026-W50", tmp_path)[0]
    from radar.models import make_update_id
    day = date(2026, 12, 1)
    moved = u.model_copy(update={"week": "2026-W49", "date": day, "source_url": "https://x/moved",
                                 "id": make_update_id(u.company, day, "https://x/moved")})
    store.merge_updates_into_week("2026-W49", [moved], tmp_path)
    run_week(CFG, W49, client=_client(), collect_fn=fixture_collect_fn(), data_dir=tmp_path,
             companies=THREE, mode=RunMode.rerun)
    assert store.load_report("2026-W50", tmp_path).metrics["updates_last_week"] == 1
