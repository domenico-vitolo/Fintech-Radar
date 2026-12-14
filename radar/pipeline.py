"""Orchestrates one run (TDD §7.2): collect → dedupe → extract + filter → store → run log.

Steps 6–7 (metrics, report prose) are in ``report.make_report``; rendering (step 8) is milestone 5.

Collection and the LLM are passed in (``collect_fn``, ``client``) so the same code runs live,
on recorded fixtures with a fake LLM (``--fixtures``), and in tests.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from radar import store
from radar.collect import CompanyCollect, SourceReport
from radar.collect.base import Window
from radar.config import ROOT, Company, Config
from radar.dedupe import drop_seen, merge_candidates, merge_updates
from radar.extract import Item, Prompt, extract_item
from radar.llm import FakeBackend, LlmClient
from radar.models import (
    AppStoreSnapshot,
    Candidate,
    CompanyRun,
    CompanyRunStatus,
    Counts,
    DroppedItem,
    DropReason,
    ModelUsage,
    RunLog,
    RunMode,
    SourceType,
    Update,
)
from radar.report import ReportOutcome, make_report, refresh_report
from radar.weeks import Week, week_id

CollectFn = Callable[[list[Company], Window, dict[str, AppStoreSnapshot]], list[CompanyCollect]]
FIXTURES_DIR = ROOT / "tests" / "fixtures" / "pipeline"
FIXTURE_WEEK = "2026-W50"

# drop reasons that are not final: the item is tried again on the next run
# out_of_window too: the item belongs to another week and must be processed when that week runs
# (the backfill runs older weeks first; a date found only on the article page can differ)
RETRY_REASONS = {DropReason.extract_failed, DropReason.out_of_window}


@dataclass
class Queued:
    candidate: Candidate
    reason: str


@dataclass
class RunResult:
    log: RunLog
    kept: list[Update] = field(default_factory=list)  # new this run (after merging duplicates)
    dropped: list[DroppedItem] = field(default_factory=list)
    queued: list[Queued] = field(default_factory=list)
    skipped_seen: int = 0
    merged: list[Update] = field(default_factory=list)  # translated twins merged after extraction
    week_updates: dict[str, list[Update]] = field(default_factory=dict)  # all stored, per week
    report: ReportOutcome | None = None


def _week_of(day: date | None, fallback: Week) -> str:
    return week_id(day) if day else fallback.id


def run_week(cfg: Config, week: Week, *, client: LlmClient, collect_fn: CollectFn,
             data_dir: Path = store.DATA_DIR, companies: list[Company] | None = None,
             mode: RunMode = RunMode.weekly, window: Window | None = None,
             write_report: bool = True, force_report: bool = False,
             progress: Callable[[str], None] = lambda _m: None) -> RunResult:
    started = datetime.now(UTC).replace(microsecond=0)
    companies = companies or cfg.companies
    by_id = {c.id: c for c in companies}
    window = window or Window.of_week(week)
    prompt = Prompt.load()
    usage_before = {m: u.model_copy() for m, u in client.usage.items()}  # a client can serve several weeks

    # 1 collect -------------------------------------------------------------
    snapshots = {c.id: s for c in companies if (s := store.load_snapshot(c.id, data_dir))}
    progress(f"collecting {len(companies)} companies for {window} ...")
    collected = collect_fn(companies, window, snapshots)
    firecrawl_credits = getattr(collect_fn, "firecrawl_credits", 0)
    firecrawl_note = getattr(collect_fn, "firecrawl_note", "")

    # 2 dedupe --------------------------------------------------------------
    seen = store.load_seen(data_dir)
    hashes: dict[str, str] = {}
    company_runs: dict[str, CompanyRun] = {}
    work: list[Item] = []
    warnings: list[str] = []
    result = RunResult(log=RunLog(week=week.id, mode=mode, started_at=started))
    for res in collected:
        for c in res.candidates:
            hashes[c.url] = c.content_hash
        new, old = drop_seen(res.candidates, seen)
        result.skipped_seen += len(old)
        items = merge_candidates(new)
        work += items
        company_runs[res.company] = CompanyRun(
            status=res.status, error="; ".join(res.errors)[:500] or None,
            counts=Counts(candidates=len(res.candidates), new=len(items)))
        warnings += [f"{res.company}: {w}"[:300] for w in res.warnings]
    progress(f"{sum(len(r.candidates) for r in collected)} candidates, {result.skipped_seen} already seen, "
             f"{len(work)} to check")

    # 3–4 extract + filter --------------------------------------------------
    stop = False
    queued_companies: set[str] = set()
    for n, item in enumerate(work, 1):
        cand = item.candidate
        if stop:
            result.queued.append(Queued(cand, "stopped earlier in this run"))
            queued_companies.add(cand.company)
            continue
        out = extract_item(item, by_id[cand.company], window, client, prompt)
        if out.update:
            result.kept.append(out.update)
            progress(f"[{n}/{len(work)}] kept     {cand.company}: {out.update.title}")
        elif out.dropped:
            result.dropped.append(out.dropped)
            progress(f"[{n}/{len(work)}] dropped  {cand.company}: {out.dropped.reason.value} - "
                     f"{cand.title[:60]}")
        else:
            result.queued.append(Queued(cand, out.queued or "queued"))
            queued_companies.add(cand.company)
            progress(f"[{n}/{len(work)}] queued   {cand.company}: {out.queued}")
        stop = stop or out.stop

    # 5 store ---------------------------------------------------------------
    # merge translated twins against what is already stored for the affected weeks
    weeks_touched = {u.week for u in result.kept} | {_week_of(d.published, week) for d in result.dropped}
    stored = {w: store.load_updates(w, data_dir) for w in weeks_touched | {week.id}}
    new_ids = {u.id for u in result.kept}
    all_kept, gone = merge_updates([u for us in stored.values() for u in us if u.id not in new_ids]
                                   + result.kept)
    result.merged = [u for u in gone if u.id in new_ids]
    removed_ids = {u.id for u in gone}
    result.kept = [u for u in all_kept if u.id in new_ids]
    changed_old = [u for u in all_kept if u.id not in new_ids]  # may have gained also_seen_in
    if result.merged:
        warnings.append(f"merged {len(result.merged)} duplicate update(s) after extraction")

    per_week: dict[str, list[Update]] = defaultdict(list)
    for u in result.kept + changed_old:
        per_week[u.week].append(u)
    for w in sorted(weeks_touched | set(per_week) | {week.id}):
        result.week_updates[w] = store.merge_updates_into_week(w, per_week.get(w, []), data_dir,
                                                               remove_ids=removed_ids)
    dropped_by_week: dict[str, list[DroppedItem]] = defaultdict(list)
    for d in result.dropped:
        dropped_by_week[_week_of(d.published, week)].append(d)
    kept_urls = {u.source_url for u in result.kept}
    for w, items in dropped_by_week.items():
        store.merge_dropped_into_week(w, items, data_dir, kept_urls=kept_urls)
    for w in set(per_week) - set(dropped_by_week):  # a URL kept now may have been dropped before
        if store.dropped_path(w, data_dir).exists():
            store.merge_dropped_into_week(w, [], data_dir, kept_urls=kept_urls)

    # seen.json: everything processed for good (kept, dropped, merged twins); queued and
    # extract_failed items are left out so the next run tries them again
    done_urls = [u.source_url for u in result.kept + result.merged]
    done_urls += [x for u in result.kept + result.merged for x in u.also_seen_in]
    done_urls += [d.url for d in result.dropped if d.reason not in RETRY_REASONS]
    done_urls += [x for it in work if it.candidate.url in set(done_urls) for x in it.also_seen_in]
    for url in done_urls:
        if url in hashes:
            seen[url] = hashes[url]
    store.save_seen(seen, data_dir)

    # App Store snapshot: only when this version's notes were processed (else next run retries)
    queued_app = {q.candidate.company for q in result.queued
                  if q.candidate.source_type == SourceType.app_store}
    # A version released after the window belongs to a later week (backfill runs old weeks
    # first): saving it now would hide it from that week's run.
    for res in collected:
        later = res.snapshot and res.snapshot.release_date and res.snapshot.release_date > window.end
        if res.snapshot and res.company not in queued_app and not later:
            store.save_snapshot(res.snapshot, data_dir)

    # run log ---------------------------------------------------------------
    for u in result.kept:
        company_runs[u.company].counts.kept += 1
    for d in result.dropped:
        dr = company_runs[d.company].counts.dropped
        dr[d.reason] = dr.get(d.reason, 0) + 1
    for q in result.queued:
        company_runs[q.candidate.company].counts.queued += 1
    totals = Counts()
    for cr in company_runs.values():
        totals.candidates += cr.counts.candidates
        totals.new += cr.counts.new
        totals.kept += cr.counts.kept
        totals.queued += cr.counts.queued
        for k, v in cr.counts.dropped.items():
            totals.dropped[k] = totals.dropped.get(k, 0) + v
    if queued_companies:
        warnings.append(f"{len(result.queued)} item(s) queued for the next run: {result.queued[0].reason}")
    if firecrawl_note and firecrawl_note != "no FIRECRAWL_API_KEY":  # key set but stopped mid-run
        warnings.append(f"firecrawl: {firecrawl_note}")
    log = result.log
    log.companies = company_runs
    log.totals = totals
    log.firecrawl_credits = firecrawl_credits

    # 6–7 metrics + report ----------------------------------------------------
    report_final = False
    if write_report:
        rep = make_report(cfg, week, client=client, data_dir=data_dir, run_log=log, force=force_report,
                          progress=progress)
        result.report = rep
        report_final = rep.final
        log.report_generated = rep.final
        warnings += [f"report: {p}"[:300] for p in rep.problems]
        warnings += [f"report: {w}"[:300] for w in rep.warnings]
        if not rep.final:
            warnings.append("report: analysis pending (Gemini unavailable); the catch-up run retries")
        elif rep.doc.analysis.value == "unavailable":
            warnings.append("report: analysis unavailable (answer unusable twice); code-only report")
        # a re-run of an older week changes later reports' "Δ vs last week" / "AI features tracked"
        for w in store.report_weeks(data_dir):
            if w > week.id:
                refresh_report(cfg, Week.parse(w), data_dir)

    log.llm = _usage_since(client, usage_before)
    log.warnings = warnings
    log.complete = not result.queued and (report_final or not write_report)
    log.finished_at = datetime.now(UTC).replace(microsecond=0)
    store.save_run(log, data_dir)
    return result


def _usage_since(client: LlmClient, before: dict[str, ModelUsage]) -> dict[str, ModelUsage]:
    out = {}
    for model, u in client.usage.items():
        b = before.get(model)
        d = u if b is None else ModelUsage(
            **{k: getattr(u, k) - getattr(b, k) for k in ModelUsage.model_fields})
        if d.calls or d.overload_waits or d.fallback_uses:
            out[model] = d
    return out


# --------------------------------------------------------------------------- backfill


@dataclass
class BackfillResult:
    weeks: list[Week]
    ran: dict[str, RunResult] = field(default_factory=dict)  # week id → result (weeks run now)
    skipped: list[str] = field(default_factory=list)  # already complete before this run
    stopped_at: str | None = None  # week left incomplete (daily limit etc.); later weeks not run
    refreshed: list[str] = field(default_factory=list)  # reports renumbered / metrics updated

    @property
    def complete(self) -> bool:
        return self.stopped_at is None


def run_backfill(cfg: Config, weeks: list[Week], *, client: LlmClient, collect_fn: CollectFn,
                 data_dir: Path = store.DATA_DIR, companies: list[Company] | None = None,
                 progress: Callable[[str], None] = lambda _m: None) -> BackfillResult:
    """Launch backfill (PRD §7.1): run ``weeks`` oldest first, one week window each, so every week
    gets its own run log, dropped list and report (#1 = oldest).

    Weeks already complete are skipped, so running it again resumes. If a week stays incomplete
    (Gemini daily limit, call cap, overload) the backfill stops there: the later weeks need its
    counts for "Δ vs last week", and the next run (e.g. the next day) carries on from it.
    Afterwards every stored report is renumbered and its metrics recomputed (prose kept, no call).
    """
    weeks = sorted(weeks, key=lambda w: w.id)
    res = BackfillResult(weeks=weeks)
    for week in weeks:
        prev = store.load_run(week.id, data_dir)
        if prev is not None and prev.complete:
            progress(f"== {week.id} ({week.label}): already complete, skipped")
            res.skipped.append(week.id)
            continue
        progress(f"== {week.id} ({week.label}) ==")
        r = run_week(cfg, week, client=client, collect_fn=collect_fn, data_dir=data_dir,
                     companies=companies, mode=RunMode.backfill, progress=progress)
        res.ran[week.id] = r
        if not r.log.complete:
            res.stopped_at = week.id
            progress(f"== {week.id} left incomplete ({len(r.queued)} queued, report "
                     f"{'final' if r.log.report_generated else 'pending'}); backfill stops here. "
                     "Run the backfill again (e.g. tomorrow, after the Gemini daily limit resets) to resume.")
            break
    for w in store.report_weeks(data_dir):
        if refresh_report(cfg, Week.parse(w), data_dir):
            res.refreshed.append(w)
    return res


# --------------------------------------------------------------------------- live / fixture wiring


class LiveCollect:
    """Live collection (network). Remembers the Firecrawl use of its last call for the run log."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.firecrawl_credits = 0
        self.firecrawl_pages = 0
        self.firecrawl_note = ""

    def __call__(self, companies, window, snapshots):
        from radar.collect import collect_all
        from radar.collect.base import Http, firecrawl_key_from_env

        run = self.cfg.settings.run
        http = Http(timeout_s=run.request_timeout_s, firecrawl_key=firecrawl_key_from_env(),
                    firecrawl_max_pages=run.max_firecrawl_pages_per_run)
        try:
            return collect_all(companies, window, self.cfg.settings, http, snapshots)
        finally:
            http.close()
            self.firecrawl_credits = http.firecrawl_credits
            self.firecrawl_pages = http.firecrawl_pages
            self.firecrawl_note = http.firecrawl_off_reason


def live_collect_fn(cfg: Config) -> LiveCollect:
    return LiveCollect(cfg)


def fixture_collect_fn(fixtures_dir: Path = FIXTURES_DIR) -> CollectFn:
    """Recorded candidates (``candidates.json``) instead of the network."""
    raw = json.loads((fixtures_dir / "candidates.json").read_text(encoding="utf-8"))

    def _fn(companies, window, snapshots):
        out = []
        for c in companies:
            rec = raw.get(c.id)
            if rec is None:
                continue
            res = CompanyCollect(c.id, candidates=[Candidate.model_validate(x) for x in rec["candidates"]])
            res.sources = [SourceReport(**s) for s in rec.get("sources", [])]
            res.errors = rec.get("errors", [])
            if rec.get("snapshot"):
                res.snapshot = AppStoreSnapshot.model_validate(rec["snapshot"])
            out.append(res)
        return out

    return _fn


def fixture_backend(fixtures_dir: Path = FIXTURES_DIR) -> FakeBackend:
    """Fake LLM answering from ``llm_responses.json`` (url → answer, or a list of answers for
    successive calls on the same url); report calls get ``report_responses.json`` in turn."""
    answers = json.loads((fixtures_dir / "llm_responses.json").read_text(encoding="utf-8"))
    reports = json.loads((fixtures_dir / "report_responses.json").read_text(encoding="utf-8"))
    count: dict[str, int] = defaultdict(int)

    def responder(model: str, system: str, prompt: str):
        if "Weekly Report" in system:  # the report call: successive recorded answers
            i = min(count["#report"], len(reports) - 1)
            count["#report"] += 1
            return reports[i]
        url = next((line.removeprefix("URL: ").strip() for line in prompt.splitlines()
                    if line.startswith("URL: ")), "")
        ans = answers.get(url)
        if ans is None:
            return {"relevant": False, "drop_reason": "out_of_scope", "confidence": "low"}
        if isinstance(ans, list):
            i = min(count[url], len(ans) - 1)
            count[url] += 1
            ans = ans[i]
        return ans

    return FakeBackend(responder)


# --------------------------------------------------------------------------- human-readable output


def review_markdown(result: RunResult, cfg: Config) -> str:
    """The milestone-3 check list: kept updates with summary/type/topics/link, dropped items with
    their reason, queued items, Gemini usage."""
    names = {c.id: c.name for c in cfg.companies}
    log = result.log
    lines = [f"# Extraction check: {log.week}", ""]
    calls = sum(u.calls for u in log.llm.values())
    usage = ", ".join(f"{m}: {u.calls} calls ({u.input_tokens:,} in / {u.output_tokens:,} out tokens"
                      f"{f', {u.fallback_uses} fallback' if u.fallback_uses else ''}"
                      f"{f', {u.overload_waits} overload waits' if u.overload_waits else ''})"
                      for m, u in log.llm.items()) or "none"
    t = log.totals
    lines += [f"Candidates {t.candidates} · new {t.new} (already seen: {result.skipped_seen}) · "
              f"**kept {t.kept}** · dropped {sum(t.dropped.values())} · queued {t.queued}",
              f"Gemini calls: **{calls}** ({usage}). Cost: €0 (free plan).", ""]
    lines += ["## Kept updates", ""]
    if not result.kept:
        lines.append("_none_")
    for u in sorted(result.kept, key=lambda u: (u.company, u.date)):
        extra = [u.type.value]
        if u.pricing_direction:
            extra.append(f"pricing {u.pricing_direction.value}")
        if u.ai_role:
            extra.append(f"AI role {u.ai_role.value}")
        name = names.get(u.company, u.company)
        heading = u.title if u.title.lower().startswith(name.lower()) else f"{name}: {u.title}"
        lines += [f"### {heading}",
                  f"- **Date:** {u.date} · **Type:** {', '.join(extra)} · **Topics:** "
                  f"{', '.join(t.value for t in u.topics)} · **Markets:** {', '.join(u.markets) or '-'} · "
                  f"**Confidence:** {u.confidence.value}",
                  f"- **Summary:** {u.summary}",
                  f"- **Source ({u.source_type.value}):** {u.source_url}"]
        if u.also_seen_in:
            lines.append(f"- Also seen in: {', '.join(u.also_seen_in)}")
        lines.append("")
    lines += ["## Dropped items", "", "| Company | Date | Reason | Title | Link |", "|---|---|---|---|---|"]
    for d in sorted(result.dropped, key=lambda d: (d.company, d.reason.value)):
        title = d.title.replace("|", "/")[:80]
        lines.append(f"| {names.get(d.company, d.company)} | {d.published or '?'} | {d.reason.value} | "
                     f"{title} | {d.url} |")
    if not result.dropped:
        lines.append("| - | - | - | - | - |")
    if result.queued:
        lines += ["", "## Queued (not processed, retried on the next run)", ""]
        lines += [f"- {names.get(q.candidate.company)}: {q.candidate.title[:80]} ({q.reason})"
                  for q in result.queued]
    if result.merged:
        lines += ["", "## Merged duplicates", ""]
        lines += [f"- {u.title} ({u.source_url})" for u in result.merged]
    lines += ["", "## Company status", ""]
    for cid, cr in log.companies.items():
        lines.append(f"- {names.get(cid, cid)}: {cr.status.value}"
                     f"{f' ({cr.error})' if cr.error and cr.status != CompanyRunStatus.ok else ''}")
    return "\n".join(lines) + "\n"
