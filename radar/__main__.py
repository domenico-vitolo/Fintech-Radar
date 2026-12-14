"""CLI entry point: ``python -m radar ...`` (TDD §7.1)."""

from __future__ import annotations

import argparse
import sys

from radar.weeks import Week

NOT_YET = {
    "run": "milestone 3",
    "backfill": "milestone 7",
    "build-site": "milestone 5",
}


def _week(text: str) -> Week:
    try:
        return Week.parse(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="radar", description="Fintech Radar pipeline")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="collect, extract and report one week")
    run.add_argument("--week", type=_week, default="last", help="'last' (default) or YYYY-Www")
    run.add_argument("--dry-run", action="store_true", help="no network, no writes to data/")
    run.add_argument("--fixtures", action="store_true", help="use recorded pages and a fake LLM")
    run.add_argument("--if-incomplete", action="store_true", help="exit if the week is complete")

    bf = sub.add_parser("backfill", help="one-time launch backfill")
    bf.add_argument("--weeks", type=int, default=None, help="default: run.backfill_weeks")

    sub.add_parser("build-site", help="rebuild site/ from data/ (no network)")
    sub.add_parser("check", help="validate config files and print a summary")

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
    from radar.collect.base import Http, Window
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
    http = Http(timeout_s=cfg.settings.run.request_timeout_s)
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
          f"{len(zero)} with 0: {zero_names}. HTTP requests: {http.requests}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return cmd_check()
    if args.command == "collect":
        return cmd_collect(args)
    print(f"'{args.command}' is not implemented yet ({NOT_YET[args.command]}).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
