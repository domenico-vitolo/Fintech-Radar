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


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return cmd_check()
    print(f"'{args.command}' is not implemented yet ({NOT_YET[args.command]}).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
