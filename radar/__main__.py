"""CLI entry point: ``python -m radar ...`` (TDD §7.1)."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from radar.weeks import Week

NOT_YET: dict[str, str] = {}


def _week(text: str) -> Week:
    try:
        return Week.parse(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="radar", description="Fintech Radar pipeline")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="collect, extract and report one week")
    run.add_argument("--week", type=_week, default=None,
                     help="'last' (default; with --fixtures: the fixture week) or YYYY-Www")
    run.add_argument("--dry-run", action="store_true",
                     help="work on a temporary copy of data/ (data/ is not changed)")
    run.add_argument("--fixtures", action="store_true",
                     help="offline: recorded candidates and a fake LLM (no network, no key); "
                          "writes to a temporary folder unless --data-dir is given")
    run.add_argument("--if-incomplete", action="store_true", help="exit if the week is complete")
    run.add_argument("--company", action="append", help="only this company id (repeatable)")
    run.add_argument("--data-dir", type=Path, default=None, help="data folder (default: data/)")
    run.add_argument("--review", type=Path, default=None,
                     help="also write the kept/dropped check list (markdown) to this file")
    run.add_argument("--report-md", type=Path, default=None,
                     help="also write the weekly report (markdown) to this file")
    run.add_argument("--force-report", action="store_true",
                     help="write new report prose even if the week's updates are unchanged")
    run.add_argument("-q", "--quiet", action="store_true", help="no per-item progress lines")

    rep = sub.add_parser("report", help="(re)write one week's report from stored data (no collection)")
    rep.add_argument("--week", type=_week, default="last", help="'last' (default) or YYYY-Www")
    rep.add_argument("--data-dir", type=Path, default=None, help="data folder (default: data/)")
    rep.add_argument("--force", action="store_true", help="new prose even if the updates are unchanged")
    rep.add_argument("--md", type=Path, default=None, help="also write the report as markdown here")

    bf = sub.add_parser("backfill", help="launch backfill: the last N complete weeks, oldest first "
                                         "(resumes: complete weeks are skipped)")
    bf.add_argument("--weeks", type=int, default=None, help="default: run.backfill_weeks")
    bf.add_argument("--company", action="append", help="only this company id (repeatable)")
    bf.add_argument("--data-dir", type=Path, default=None, help="data folder (default: data/)")
    bf.add_argument("--fixtures", action="store_true",
                    help="offline: recorded candidates and a fake LLM (needs --data-dir)")
    bf.add_argument("-q", "--quiet", action="store_true", help="no per-item progress lines")

    bs = sub.add_parser("build-site", help="rebuild site/ from data/ (no network)")
    bs.add_argument("--data-dir", type=Path, default=None, help="data folder (default: data/)")
    bs.add_argument("--out", type=Path, default=None, help="output folder (default: site/)")
    bs.add_argument("--no-pdf", action="store_true", help="skip the report PDFs (no Chromium needed)")
    sub.add_parser("check", help="validate config files and print a summary")

    sm = sub.add_parser("summary", help="run summary (markdown) from the stored run log, for the job page")
    sm.add_argument("--week", type=_week, default="last", help="'last' (default) or YYYY-Www")
    sm.add_argument("--weeks", type=int, default=1, help="the N weeks ending with --week (backfill)")
    sm.add_argument("--data-dir", type=Path, default=None, help="data folder (default: data/)")
    sm.add_argument("--append", type=Path, default=None,
                    help="append to this file (e.g. $GITHUB_STEP_SUMMARY) instead of printing")

    col = sub.add_parser("collect", help="dry collection: list candidates per company (no LLM, no writes)")
    col.add_argument("--week", type=_week, default="last", help="'last' (default) or YYYY-Www")
    col.add_argument("--weeks", type=int, default=1, help="window of N weeks ending with --week")
    col.add_argument("--company", action="append", help="only this company id (repeatable)")
    col.add_argument("--no-articles", action="store_true", help="read listings and feeds only")
    col.add_argument("-v", "--verbose", action="store_true", help="also list every candidate")
    return p


def cmd_check() -> int:
    from radar.config import load_config

    cfg = load_config()
    last = Week.parse("last")
    print(f"settings OK: extract={cfg.settings.models.extract}, report={cfg.settings.models.report}")
    print(f"companies OK: {len(cfg.companies)}")
    for c in cfg.companies:
        flag = "sources set" if c.has_verified_sources else "sources not set yet"
        print(f"  {c.id:<14} {c.category:<9} {c.availability:<3} {flag}")
    print(f"last week (Europe/Vienna): {last.id} ({last.label})")
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    from radar.collect import collect_all
    from radar.collect.base import Http, Window, firecrawl_key_from_env
    from radar.config import load_config
    from radar.models import AppStoreSnapshot
    from radar.store import appstore_snapshot_path, read_json

    cfg = load_config()
    companies = cfg.companies
    if args.company:
        unknown = set(args.company) - {c.id for c in companies}
        if unknown:
            print(f"unknown company id(s): {sorted(unknown)}", file=sys.stderr)
            return 2
        companies = [c for c in companies if c.id in args.company]
    weeks = [args.week.prev(i) for i in range(max(args.weeks, 1))]
    window = Window.of_weeks(weeks)
    snapshots = {}
    for c in companies:
        raw = read_json(appstore_snapshot_path(c.id))
        if raw:
            snapshots[c.id] = AppStoreSnapshot.model_validate(raw)

    print(f"Collecting {len(companies)} companies for {window} (Europe/Vienna) ...", flush=True)
    http = Http(timeout_s=cfg.settings.run.request_timeout_s, firecrawl_key=firecrawl_key_from_env(),
                firecrawl_max_pages=cfg.settings.run.max_firecrawl_pages_per_run)
    try:
        results = collect_all(companies, window, cfg.settings, http, snapshots,
                              read_articles=not args.no_articles)
    finally:
        http.close()

    names = {c.id: c.name for c in companies}
    print()
    print(f"{'Company':<17}{'RSS':>5}{'News':>6}{'App':>5}{'Total':>7}  Status   Sources")
    print("-" * 100)
    zero = []

    def cell(r, kind: str) -> str:
        s = next((s for s in r.sources if s.kind == kind), None)
        return "-" if s is None else (str(s.found) if s.ok else "ERR")

    for r in results:

        total = len(r.candidates)
        if total == 0:
            zero.append(r.company)
        notes = "; ".join(f"{s.kind}: {s.note}" for s in r.sources if s.note)
        flag = "  <-- 0 found" if total == 0 else ""
        print(f"{names[r.company]:<17}{cell(r, 'rss'):>5}{cell(r, 'newsroom'):>6}{cell(r, 'app_store'):>5}"
              f"{total:>7}  {r.status.value:<8} {notes}{flag}")
        if args.verbose:
            for cand in r.candidates:
                print(f"{'':<19}{cand.published} [{cand.source_type.value}] {cand.title[:70]}  {cand.url}")
        for w in r.warnings:
            print(f"{'':<19}warning: {w[:150]}")
    print("-" * 100)
    zero_names = ", ".join(names[z] for z in zero) or "none"
    print(f"{sum(len(r.candidates) for r in results)} candidates from {len(results)} companies; "
          f"{len(zero)} with 0: {zero_names}. HTTP requests: {http.requests}. "
          f"Firecrawl: {http.firecrawl_pages} page(s), ~{http.firecrawl_credits} credit(s)"
          f"{' (' + http.firecrawl_off_reason + ')' if http.firecrawl_off_reason else ''}.")
    return 0


def _pick_companies(cfg, ids):
    if not ids:
        return cfg.companies
    unknown = set(ids) - {c.id for c in cfg.companies}
    if unknown:
        raise SystemExit(f"unknown company id(s): {sorted(unknown)}")
    return [c for c in cfg.companies if c.id in ids]


def cmd_run(args: argparse.Namespace) -> int:
    from radar import pipeline, store
    from radar.config import load_config
    from radar.llm import LlmClient, LlmError, gemini_from_env
    from radar.models import RunMode

    cfg = load_config()
    week = args.week or Week.parse(pipeline.FIXTURE_WEEK if args.fixtures else "last")
    companies = _pick_companies(cfg, args.company)
    data_dir = args.data_dir or store.DATA_DIR
    tmp = None
    # --fixtures --data-dir X writes the offline run into X (CI builds the site from it)
    fixtures_into_dir = args.fixtures and args.data_dir is not None and not args.dry_run
    if (args.dry_run or args.fixtures) and not fixtures_into_dir:
        tmp = Path(tempfile.mkdtemp(prefix="radar-dry-"))
        if not args.fixtures and data_dir.exists():
            shutil.copytree(data_dir, tmp, dirs_exist_ok=True)
        data_dir = tmp

    if args.if_incomplete:
        prev = store.load_run(week.id, data_dir)
        if prev and prev.complete:
            print(f"{week.id} is already complete; nothing to do.")
            return 0

    if args.fixtures:
        settings = cfg.settings.model_copy(deep=True)
        settings.limits.min_seconds_between_calls = 0
        client = LlmClient(pipeline.fixture_backend(), settings, sleep=lambda _s: None)
        collect_fn = pipeline.fixture_collect_fn()
        companies = [c for c in companies if c.id in ("revolut", "wise", "traderepublic")]
    else:
        try:
            client = gemini_from_env(cfg.settings)
        except LlmError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        collect_fn = pipeline.live_collect_fn(cfg)

    mode = RunMode.weekly if args.week is None else RunMode.rerun
    print(f"Run {week.id} ({week.label}), {len(companies)} companies, data: {data_dir}", flush=True)
    result = pipeline.run_week(cfg, week, client=client, collect_fn=collect_fn, data_dir=data_dir,
                               companies=companies, mode=mode, force_report=args.force_report,
                               progress=(lambda _m: None) if args.quiet else (lambda m: print(m, flush=True)))
    md = pipeline.review_markdown(result, cfg)
    print()
    print(md)
    if args.review:
        _write(args.review, md)
        print(f"check list written to {args.review}")
    if result.report:
        _print_report(result.report, cfg, data_dir, args.report_md)
    if tmp:
        print(f"(dry run: output in {tmp}; data/ unchanged)")
    t = result.log.totals
    failed = [c for c, r in result.log.companies.items() if r.status.value == "failed"]
    if t.kept == 0 and failed and len(failed) == len(result.log.companies):
        return 1
    return 0


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _print_report(outcome, cfg, data_dir: Path, md_path: Path | None) -> None:
    from radar import store
    from radar.report import report_markdown

    doc = outcome.doc
    how = ("reused (updates unchanged)" if outcome.reused
           else f"{outcome.calls} Gemini call(s), model {doc.model or '-'}")
    print(f"Report #{doc.number} for {doc.week}: analysis {doc.analysis.value}, {how}")
    for p in outcome.problems:
        print(f"  fixed by validator: {p}")
    for w in outcome.warnings:
        print(f"  warning: {w}")
    if md_path:
        _write(md_path, report_markdown(doc, store.load_updates(doc.week, data_dir), cfg))
        print(f"report written to {md_path}")


def cmd_report(args: argparse.Namespace) -> int:
    from radar import store
    from radar.config import load_config
    from radar.llm import LlmError, gemini_from_env
    from radar.report import make_report

    cfg = load_config()
    data_dir = args.data_dir or store.DATA_DIR
    if not store.updates_path(args.week.id, data_dir).exists():
        print(f"error: no stored updates for {args.week.id} in {data_dir}; run the week first",
              file=sys.stderr)
        return 2
    try:
        client = gemini_from_env(cfg.settings)
    except LlmError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = make_report(cfg, args.week, client=client, data_dir=data_dir, force=args.force,
                      progress=lambda m: print(m, flush=True))
    log = store.load_run(args.week.id, data_dir)
    if log is not None:  # keep the run log's report status in step
        log.report_generated = out.final
        log.complete = out.final and log.totals.queued == 0
        for model, u in client.usage.items():
            prev = log.llm.get(model)
            log.llm[model] = u if prev is None else prev.model_copy(update={
                k: getattr(prev, k) + getattr(u, k) for k in type(u).model_fields})
        store.save_run(log, data_dir)
    _print_report(out, cfg, data_dir, args.md)
    return 0 if out.final else 1


def cmd_backfill(args: argparse.Namespace) -> int:
    from radar import pipeline, store
    from radar.config import load_config
    from radar.llm import LlmClient, LlmError, gemini_from_env
    from radar.weeks import weeks_back

    cfg = load_config()
    n = cfg.settings.run.backfill_weeks if args.weeks is None else args.weeks
    if n < 1:
        print("error: --weeks must be >= 1", file=sys.stderr)
        return 2
    companies = _pick_companies(cfg, args.company)
    data_dir = args.data_dir or store.DATA_DIR
    if args.fixtures:
        if args.data_dir is None:
            print("error: --fixtures needs --data-dir (data/ is never written with fixture data)",
                  file=sys.stderr)
            return 2
        settings = cfg.settings.model_copy(deep=True)
        settings.limits.min_seconds_between_calls = 0
        client = LlmClient(pipeline.fixture_backend(), settings, sleep=lambda _s: None)
        collect_fn = pipeline.fixture_collect_fn()
        companies = [c for c in companies if c.id in ("revolut", "wise", "traderepublic")]
        weeks = [Week.parse(pipeline.FIXTURE_WEEK).prev(i) for i in range(n - 1, -1, -1)]
    else:
        try:
            client = gemini_from_env(cfg.settings)  # one client: call caps count across all weeks
        except LlmError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        collect_fn = pipeline.live_collect_fn(cfg)
        weeks = weeks_back(n)
    print(f"Backfill {weeks[0].id} → {weeks[-1].id} ({n} weeks), {len(companies)} companies, "
          f"data: {data_dir}", flush=True)
    progress = (lambda _m: None) if args.quiet else (lambda m: print(m, flush=True))
    res = pipeline.run_backfill(cfg, weeks, client=client, collect_fn=collect_fn, data_dir=data_dir,
                                companies=companies, progress=progress)

    print()
    print(f"{'Week':<10}{'Report':>8}{'Kept':>6}{'Dropped':>9}{'Queued':>8}  Analysis    Status")
    for w in res.weeks:
        log = store.load_run(w.id, data_dir)
        rep = store.load_report(w.id, data_dir)
        how = "skipped (complete)" if w.id in res.skipped else \
            "run now" if w.id in res.ran else "not run yet"
        if log is None:
            print(f"{w.id:<10}{'-':>8}{'-':>6}{'-':>9}{'-':>8}  {'-':<11} {how}")
            continue
        kept = len(store.load_updates(w.id, data_dir))
        dropped = len(store.load_dropped(w.id, data_dir))
        num = f"#{rep.number}" if rep else "-"
        print(f"{w.id:<10}{num:>8}{kept:>6}{dropped:>9}{log.totals.queued:>8}  "
              f"{(rep.analysis.value if rep else '-'):<11} {how}{'' if log.complete else ', incomplete'}")
    calls = {}
    for model, u in client.usage.items():
        calls[model] = u.calls
    print(f"Gemini calls this run: {sum(calls.values())} "
          f"({', '.join(f'{m}: {c}' for m, c in calls.items()) or 'none'}). Cost: €0 (free plan).")
    if res.refreshed:
        print(f"Reports renumbered / metrics updated (no call): {', '.join(res.refreshed)}")
    if not res.complete:
        print(f"Backfill stopped at {res.stopped_at} (Gemini limit or overload). "
              "Run it again later (e.g. tomorrow) to finish; complete weeks are skipped.")
    failed_all = res.ran and all(
        r.log.totals.kept == 0 and all(c.status.value == "failed" for c in r.log.companies.values())
        and r.log.companies for r in res.ran.values())
    return 1 if failed_all else 0


def cmd_build_site(args: argparse.Namespace) -> int:
    from radar import store
    from radar.config import load_config
    from radar.site import SITE_DIR, build_site

    cfg = load_config()
    data_dir = args.data_dir or store.DATA_DIR
    out = args.out or SITE_DIR
    res = build_site(cfg, data_dir, out, pdf=not args.no_pdf)
    print(f"site built in {out}: {len(res.pages)} pages, {len(res.pdfs)} PDF(s) (data: {data_dir})")
    for w in res.warnings:
        print(f"  warning: {w}")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    from radar import store
    from radar.config import load_config
    from radar.summary import run_summary_markdown

    cfg = load_config()
    base = cfg.settings.site.base_url
    weeks = [args.week.prev(i) for i in range(max(args.weeks, 1) - 1, -1, -1)]
    md = "\n".join(run_summary_markdown(cfg, w, args.data_dir or store.DATA_DIR,
                                         site_url=str(base) if base else None) for w in weeks)
    if args.append:
        with args.append.open("a", encoding="utf-8") as f:
            f.write(md + "\n")
    else:
        print(md)
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return cmd_check()
    if args.command == "collect":
        return cmd_collect(args)
    if args.command == "run":
        return cmd_run(args)
    if args.command == "report":
        return cmd_report(args)
    if args.command == "backfill":
        return cmd_backfill(args)
    if args.command == "build-site":
        return cmd_build_site(args)
    if args.command == "summary":
        return cmd_summary(args)
    print(f"'{args.command}' is not implemented yet ({NOT_YET[args.command]}).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
