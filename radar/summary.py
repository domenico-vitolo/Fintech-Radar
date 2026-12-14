"""Run summary for the GitHub job page (TDD §11.1): per-company status table, Gemini calls,
fallback uses, Firecrawl credits and warnings, read from the stored run log and report."""

from __future__ import annotations

from pathlib import Path

from radar import store
from radar.config import Config
from radar.weeks import Week

ICON = {"ok": "✅ ok", "partial": "⚠️ partial", "failed": "❌ failed"}
MAX_WARNINGS = 25


def _cell(text: str | None, limit: int = 90) -> str:
    t = (text or "").replace("|", "\\|").replace("\n", " ").strip()
    return t if len(t) <= limit else t[: limit - 1] + "…"


def run_summary_markdown(cfg: Config, week: Week, data_dir: Path = store.DATA_DIR,
                         site_url: str | None = None) -> str:
    log = store.load_run(week.id, data_dir)
    report = store.load_report(week.id, data_dir)
    lines = [f"## Fintech Radar: {week.id} ({week.label})", ""]
    if log is None:
        lines.append(f"No run log for {week.id}: the run did not get as far as writing one.")
        return "\n".join(lines) + "\n"

    t = log.totals
    dropped = sum(t.dropped.values())
    state = "✅ complete" if log.complete else "⏳ incomplete (the catch-up run or a re-run resumes it)"
    took = ""
    if log.finished_at:
        secs = int((log.finished_at - log.started_at).total_seconds())
        took = f" · took {secs // 60} min {secs % 60} s"
    lines.append(f"**Status:** {state} · mode `{log.mode.value}`{took}")
    if report:
        lines.append(f"**Report #{report.number}:** analysis `{report.analysis.value}`"
                     f"{' · model ' + report.model if report.model else ''}")
    else:
        lines.append("**Report:** not written")
    if site_url:
        lines.append(f"**Site:** {site_url}")
    lines += ["", f"**Items:** {t.candidates} found · {t.new} new · **{t.kept} kept** · {dropped} dropped · "
              f"{t.queued} queued", ""]

    names = {c.id: c.name for c in cfg.companies}
    lines += ["| Company | Status | Found | New | Kept | Dropped | Queued | Note |",
              "|---|---|---:|---:|---:|---:|---:|---|"]
    order = [c.id for c in cfg.companies if c.id in log.companies]
    order += sorted(set(log.companies) - set(order))
    for cid in order:
        r = log.companies[cid]
        c = r.counts
        status = ICON.get(r.status.value, r.status.value)
        nums = " | ".join(str(n) for n in (c.candidates, c.new, c.kept, sum(c.dropped.values()), c.queued))
        lines.append(f"| {names.get(cid, cid)} | {status} | {nums} | {_cell(r.error)} |")
    if t.dropped:
        why = ", ".join(f"{k} {v}" for k, v in sorted(t.dropped.items(), key=lambda kv: -kv[1]))
        lines += ["", f"**Dropped by reason:** {why}"]

    lines += ["", "**Gemini (free plan, €0):**", ""]
    if log.llm:
        lines += ["| Model | Calls | Input tokens | Output tokens | Fallback uses | Overload waits |",
                  "|---|---:|---:|---:|---:|---:|"]
        for model, u in sorted(log.llm.items()):
            lines.append(f"| `{model}` | {u.calls} | {u.input_tokens:,} | {u.output_tokens:,} | "
                         f"{u.fallback_uses} | {u.overload_waits} |")
    else:
        lines.append("no calls")
    lines += ["", f"**Firecrawl:** ~{log.firecrawl_credits} credit(s) this run (free plan: 1,000/month)"]

    if log.warnings:
        lines += ["", f"<details><summary>Warnings ({len(log.warnings)})</summary>", ""]
        lines += [f"- {_cell(w, 300)}" for w in log.warnings[:MAX_WARNINGS]]
        if len(log.warnings) > MAX_WARNINGS:
            lines.append(f"- … and {len(log.warnings) - MAX_WARNINGS} more (see data/runs/{week.id}.json)")
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"
