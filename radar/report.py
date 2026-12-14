"""Weekly report: prose from one Flash call → validated ``ReportDoc`` (TDD §8.2, §8.3).

- **Quiet week** (0 kept updates): no call; code-only report (``analysis=quiet_week``).
- **Normal week:** one call with the week's update records; the answer is cleaned by
  ``validate_draft``: unknown ids removed (a block left with none is dropped), AI-tracker and
  deep-dive citations restricted to matching records, trends need ids from ≥ 2 companies,
  deep dives only for topics with ≥ 2 updates, quiet topics recomputed in code, URLs stripped,
  numbers not found in the metrics or the cited records flagged as warnings.
  Any problem → one retry with the problems fed back; the better answer is kept.
- **Still unusable** (empty executive summary, invalid JSON twice): code-only report with
  "Analysis unavailable this week" (``analysis=unavailable``, final).
- **Gemini limit / overload:** code-only report for now (``analysis=pending``); the run stays
  incomplete so the catch-up run (``--if-incomplete``) writes the prose later.
- **Re-run with an unchanged update set:** the stored prose is reused (no call).

``report_markdown`` renders the full 8-section report (PRD §8) for review; the HTML/PDF
renderer (M5) uses the same ``ReportDoc``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from radar import store
from radar.config import ROOT, Config
from radar.llm import InvalidOutput, LlmClient, LlmError
from radar.metrics import week_metrics
from radar.models import (
    TOPIC_ORDER,
    AnalysisStatus,
    DeepDive,
    Period,
    ProseBlock,
    ReportDoc,
    ReportSections,
    RunLog,
    Topic,
    Trend,
    Update,
    UpdateType,
)
from radar.weeks import Week

PROMPT_PATH = ROOT / "prompts" / "report.md"
EXEC_SUMMARY_MAX = 5
BLOCK_TEXT_MAX = 900

TOPIC_LABELS: dict[str, str] = {
    "investing_wealth": "Investing and wealth",
    "ai_assistance": "AI and smart assistance",
    "platform_everyday": "Platform and everyday banking",
    "financial_health": "Financial health",
    "payments": "Payments",
    "young_customers": "Young customers",
    "trust_security": "Trust and security",
    "market_moves": "Market moves",
}
TYPE_LABELS = {"product_launch": "Product launch", "ai_feature": "AI feature",
               "pricing_change": "Pricing change", "ux_change": "UX change"}
AI_ROLE_LABELS = {"replaces_human": "Replaces human", "supports_human": "Supports human",
                  "self_service": "Self-service"}
PRICING_LABELS = {"up": "↑ Increase", "down": "↓ Decrease", "new": "New", "removed": "Removed"}
REASON_LABELS = {
    "marketing": "marketing", "hiring": "hiring / people", "funding": "funding / results",
    "partnership_no_customer_impact": "partnership, no customer impact", "bugfix": "bug fixes only",
    "not_customer_facing": "not customer-facing", "out_of_scope": "out of scope",
    "unverifiable": "could not be verified", "extract_failed": "could not be read",
    "out_of_window": "outside the week",
}
DISCLAIMER = ("Fintech Radar is an independent personal project. It isn't affiliated with or endorsed by "
              "any company it monitors. All information comes from public sources; summaries are "
              "AI-generated and may contain errors. Always check the linked source.")
UNAVAILABLE_NOTE = "Analysis unavailable this week."
assert list(TOPIC_LABELS) == TOPIC_ORDER

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_date(d: date | datetime) -> str:
    """UI-UX §11: '10 Dec 2026'."""
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


def week_label(week: Week) -> str:
    """UI-UX §11: 'W50 · 7–13 Dec'."""
    return f"W{week.id[-2:]} · {week.label}"


# --------------------------------------------------------------------------- LLM output schema


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class DraftBlock(_Lenient):
    text: str
    update_ids: list[str] = []


class DraftDeepDive(_Lenient):
    topic: str
    paragraphs: list[DraftBlock] = []


class ReportDraft(_Lenient):
    """What the model returns; ``validate_draft`` turns it into ``ReportSections``."""

    executive_summary: list[DraftBlock] = []
    ai_tracker_analysis: list[DraftBlock] = []
    deep_dives: list[DraftDeepDive] = []
    trends: list[DraftBlock] = []


_BLOCK = {
    "type": "object",
    "properties": {"text": {"type": "string"},
                   "update_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1}},
    "required": ["text", "update_ids"],
    "propertyOrdering": ["text", "update_ids"],
}
REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "array", "items": _BLOCK, "maxItems": EXEC_SUMMARY_MAX},
        "ai_tracker_analysis": {"type": "array", "items": _BLOCK, "maxItems": 2},
        "deep_dives": {"type": "array", "items": {
            "type": "object",
            "properties": {"topic": {"type": "string", "enum": TOPIC_ORDER},
                           "paragraphs": {"type": "array", "items": _BLOCK, "minItems": 1, "maxItems": 2}},
            "required": ["topic", "paragraphs"],
            "propertyOrdering": ["topic", "paragraphs"]}},
        "trends": {"type": "array", "items": _BLOCK, "maxItems": 5},
    },
    "required": ["executive_summary", "ai_tracker_analysis", "deep_dives", "trends"],
    "propertyOrdering": ["executive_summary", "ai_tracker_analysis", "deep_dives", "trends"],
}


# --------------------------------------------------------------------------- prompt


@dataclass(frozen=True)
class ReportPrompt:
    system: str
    input: str

    @classmethod
    def load(cls, path: Path = PROMPT_PATH) -> ReportPrompt:
        raw = path.read_text(encoding="utf-8")
        system, sep, inp = raw.partition("\n# Input\n")
        if not sep:
            raise ValueError(f"{path} needs a '# Input' section")
        return cls(system=system.removeprefix("# System").strip(), input=inp.strip())

    def render(self, week: Week, updates: list[Update], names: dict[str, str],
               deep_dive_topics: list[str]) -> str:
        lines = [json.dumps(update_record(u, names), ensure_ascii=False)
                 for u in sorted(updates, key=lambda u: (u.date, u.company, u.id))]
        dd = "\n".join(f"- {t}" for t in deep_dive_topics) or "- none (return an empty `deep_dives` list)"
        values = {
            "week": week.id, "period": f"{fmt_date(week.start)} to {fmt_date(week.end)}",
            "n_updates": str(len(updates)), "updates": "\n".join(lines), "deep_dive_topics": dd,
            "topic_names": "\n".join(f"- `{k}`: {v}" for k, v in TOPIC_LABELS.items()),
        }
        out = self.input
        for k, v in values.items():
            out = out.replace("{{" + k + "}}", v)
        return out


def update_record(u: Update, names: dict[str, str]) -> dict[str, Any]:
    """What the report model sees of one update (no URLs: it cites ids only)."""
    rec: dict[str, Any] = {"id": u.id, "company": names.get(u.company, u.company), "date": u.date.isoformat(),
                           "type": u.type.value, "title": u.title, "summary": u.summary,
                           "topics": [t.value for t in u.topics]}
    if u.pricing_direction:
        rec["pricing_direction"] = u.pricing_direction.value
    if u.ai_role:
        rec["ai_role"] = u.ai_role.value
    if u.markets:
        rec["markets"] = u.markets
    if u.confidence.value != "high":
        rec["confidence"] = u.confidence.value
    return rec


# --------------------------------------------------------------------------- validator

_URL = re.compile(r"\(?\b(?:https?://|www\.)\S+\)?", re.I)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")
_HYPE = re.compile(r"\b(revolutionary|game[- ]chang\w*|groundbreaking|disrupt\w*|exciting|unprecedented)\b",
                   re.I)


@dataclass
class Validation:
    sections: ReportSections
    problems: list[str] = field(default_factory=list)  # fed back to the model on the retry
    warnings: list[str] = field(default_factory=list)  # logged only

    @property
    def fatal(self) -> bool:
        """Unusable: nothing left in the executive summary."""
        return not self.sections.executive_summary


def _flatten_numbers(obj: Any, out: set[str]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, int | float):
        out.add(str(obj))
    elif isinstance(obj, str):
        out.update(_norm_num(n) for n in _NUMBER.findall(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _flatten_numbers(v, out)
    elif isinstance(obj, list | tuple):
        for v in obj:
            _flatten_numbers(v, out)


def _norm_num(n: str) -> str:
    n = n.replace(",", ".")
    return n[:-2] if n.endswith(".0") else n


def validate_draft(draft: ReportDraft, updates: list[Update], metrics: dict[str, Any]) -> Validation:
    """Clean the model's sections against this week's updates (TDD §8.2 rules 1–4)."""
    by_id = {u.id: u for u in updates}
    problems: list[str] = []
    warnings: list[str] = []
    metric_numbers: set[str] = set()
    _flatten_numbers({k: v for k, v in metrics.items() if k != "update_ids_digest"}, metric_numbers)

    def clean(block: DraftBlock, where: str, allowed=None, allowed_why: str = "") -> ProseBlock | None:
        text = block.text.strip()
        if _URL.search(text):
            problems.append(f"{where}: contains a URL (removed); cite update_ids instead")
            text = re.sub(r"\s{2,}", " ", _URL.sub("", text)).strip()
        if len(text) > BLOCK_TEXT_MAX:
            problems.append(f"{where}: text longer than {BLOCK_TEXT_MAX} characters")
        ids: list[str] = []
        for i in dict.fromkeys(x.strip() for x in block.update_ids):
            if i not in by_id:
                problems.append(f"{where}: unknown update_id {i!r} removed")
            elif allowed is not None and not allowed(by_id[i]):
                problems.append(f"{where}: update_id {i!r} removed ({allowed_why})")
            else:
                ids.append(i)
        if not text or not ids:
            problems.append(f"{where}: block dropped (no valid update_ids)")
            return None
        _check_numbers(text, ids, where)
        if _HYPE.search(text):
            warnings.append(f"{where}: hype word {_HYPE.search(text).group(0)!r}")
        return ProseBlock(text=text, update_ids=ids)

    def _check_numbers(text: str, ids: list[str], where: str) -> None:
        allowed = set(metric_numbers)
        for i in ids:
            _flatten_numbers([by_id[i].title, by_id[i].summary, by_id[i].markets], allowed)
        allowed |= {str(len(ids)), str(len({by_id[i].company for i in ids}))}
        odd = [n for n in _NUMBER.findall(text) if _norm_num(n) not in allowed
               and not re.fullmatch(r"(19|20)\d\d", n)]
        if odd:
            warnings.append(f"{where}: number(s) not in the metrics or cited updates: {', '.join(odd)}")

    # 1 executive summary
    exec_blocks = [b for n, raw in enumerate(draft.executive_summary, 1)
                   if (b := clean(raw, f"executive_summary[{n}]"))]
    if len(exec_blocks) > EXEC_SUMMARY_MAX:
        problems.append(f"executive_summary: {len(exec_blocks)} items, only {EXEC_SUMMARY_MAX} kept")
        exec_blocks = exec_blocks[:EXEC_SUMMARY_MAX]
    if updates and not exec_blocks:
        problems.append("executive_summary: empty; it needs at least one item")

    # 2 AI tracker: only ai_feature records
    has_ai = any(u.type == UpdateType.ai_feature for u in updates)
    ai_blocks = [b for n, raw in enumerate(draft.ai_tracker_analysis, 1)
                 if (b := clean(raw, f"ai_tracker_analysis[{n}]", lambda u: u.type == UpdateType.ai_feature,
                                "not an ai_feature"))]
    if has_ai and not ai_blocks:
        problems.append("ai_tracker_analysis: empty although there are ai_feature records")

    # 3 deep dives: only for topics with >= 2 updates, citing records of that topic
    required = list(metrics.get("deep_dive_topics", []))
    paragraphs: dict[str, list[ProseBlock]] = {}
    for dd in draft.deep_dives:
        if dd.topic not in TOPIC_ORDER:
            problems.append(f"deep_dives: unknown topic {dd.topic!r} dropped")
            continue
        if dd.topic not in required:
            problems.append(f"deep_dives: {dd.topic} has fewer than 2 updates this week; no deep dive")
            continue
        topic = Topic(dd.topic)
        for n, raw in enumerate(dd.paragraphs, 1):
            b = clean(raw, f"deep_dives[{dd.topic}][{n}]", lambda u, t=topic: t in u.topics,
                      f"not tagged {dd.topic}")
            if b:
                paragraphs.setdefault(dd.topic, []).append(b)
    missing = [t for t in required if t not in paragraphs]
    if missing:
        problems.append(f"deep_dives: missing for {', '.join(missing)}")
    deep_dives = [DeepDive(topic=Topic(t), paragraphs=paragraphs[t]) for t in TOPIC_ORDER if t in paragraphs]

    # 4 trends: >= 2 ids from >= 2 companies; company_count computed here
    trends: list[Trend] = []
    for n, raw in enumerate(draft.trends, 1):
        b = clean(raw, f"trends[{n}]")
        if not b:
            continue
        companies = {by_id[i].company for i in b.update_ids}
        if len(b.update_ids) < 2 or len(companies) < 2:
            problems.append(f"trends[{n}]: needs update_ids from at least 2 different companies (dropped)")
            continue
        trends.append(Trend(text=b.text, update_ids=b.update_ids, company_count=len(companies)))

    sections = ReportSections(
        executive_summary=exec_blocks, ai_tracker_analysis=ai_blocks, deep_dives=deep_dives,
        quiet_topics=[Topic(t) for t in metrics.get("quiet_topics", TOPIC_ORDER)],
        trends=trends)
    return Validation(sections=sections, problems=problems, warnings=warnings)


def parse_draft(raw: Any) -> ReportDraft:
    if not isinstance(raw, dict):
        raise ValueError("the answer must be a JSON object")
    return ReportDraft.model_validate(raw)


# --------------------------------------------------------------------------- report step


@dataclass
class ReportOutcome:
    doc: ReportDoc
    final: bool  # False → analysis pending (Gemini limit/overload): the catch-up run retries
    reused: bool = False
    calls: int = 0
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def report_number(week: str, data_dir: Path = store.DATA_DIR) -> int:
    """Position of the week among stored reports (first report = #1); stable on re-runs (TDD §7.4)."""
    weeks = sorted(set(store.report_weeks(data_dir)) | {week})
    return weeks.index(week) + 1


def refresh_report(cfg: Config, week: Week, data_dir: Path = store.DATA_DIR) -> bool:
    """Recompute a stored report's number and metrics, keeping its prose (no LLM call).

    Used after the backfill adds earlier weeks: a later report's number, "Δ vs last week" and
    "AI features tracked" change although its updates don't. Returns False (report left as is)
    when there is no stored report or its updates changed since the prose was written.
    """
    old = store.load_report(week.id, data_dir)
    if old is None:
        return False
    metrics, _ = compute_metrics(cfg, week, data_dir, store.load_run(week.id, data_dir))
    if (old.analysis == AnalysisStatus.ok
            and old.metrics.get("update_ids_digest") != metrics["update_ids_digest"]):
        return False
    store.save_report(old.model_copy(update={"metrics": metrics, "number": report_number(week.id, data_dir)}),
                      data_dir)
    return True


def compute_metrics(cfg: Config, week: Week, data_dir: Path, run_log: RunLog | None) -> tuple[
        dict[str, Any], list[Update]]:
    by_week = {w: store.load_updates(w, data_dir)
               for w in store.stored_update_weeks(data_dir) if w <= week.id}
    by_week.setdefault(week.id, [])
    prev = week.prev().id
    if prev in by_week and not by_week[prev] and not store.run_path(prev, data_dir).exists():
        del by_week[prev]  # an empty file written as a side effect: that week was never run
    first_report = min([*store.report_weeks(data_dir), week.id])
    m = week_metrics(week.id, by_week, store.load_dropped(week.id, data_dir), [c.id for c in cfg.companies],
                     prev_week=week.prev().id, run_log=run_log, tracked_since=first_report)
    return m, by_week[week.id]


def make_report(cfg: Config, week: Week, *, client: LlmClient, data_dir: Path = store.DATA_DIR,
                run_log: RunLog | None = None, force: bool = False, prompt: ReportPrompt | None = None,
                now: datetime | None = None,
                progress=lambda _m: None) -> ReportOutcome:
    """Metrics + prose for ``week`` from what is stored in ``data_dir``; saves the ReportDoc."""
    now = (now or datetime.now(UTC)).replace(microsecond=0)
    if run_log is None:
        run_log = store.load_run(week.id, data_dir)
    metrics, updates = compute_metrics(cfg, week, data_dir, run_log)
    base = {"number": report_number(week.id, data_dir), "week": week.id,
            "period": Period(**{"from": week.start, "to": week.end}), "metrics": metrics}

    def code_only(status: AnalysisStatus) -> ReportDoc:
        return ReportDoc(**base, published_at=now, model=None, analysis=status,
                         sections=ReportSections(quiet_topics=[Topic(t) for t in metrics["quiet_topics"]]))

    def save(out: ReportOutcome) -> ReportOutcome:
        store.save_report(out.doc, data_dir)
        return out

    if not updates:
        progress("report: quiet week (0 updates), code-only report, no Gemini call")
        return save(ReportOutcome(code_only(AnalysisStatus.quiet_week), final=True))

    old = store.load_report(week.id, data_dir)
    if (not force and old is not None and old.analysis == AnalysisStatus.ok
            and old.metrics.get("update_ids_digest") == metrics["update_ids_digest"]):
        progress("report: updates unchanged since the stored report, prose reused (no Gemini call)")
        doc = old.model_copy(update={"metrics": metrics, "number": base["number"]})
        return save(ReportOutcome(doc, final=True, reused=True))

    names = {c.id: c.name for c in cfg.companies}
    prompt = prompt or ReportPrompt.load()
    text = prompt.render(week, updates, names, metrics["deep_dive_topics"])
    calls_before = client.calls_by_kind["report"]
    attempts: list[tuple[Validation, str]] = []
    status: AnalysisStatus | None = None
    for attempt in range(2):
        if attempt == 1:
            prev_v = attempts[-1][0]
            text_try = (f"{text}\n\n---\nYour previous answer had these problems:\n"
                        + "\n".join(f"- {p}" for p in prev_v.problems[:20])
                        + "\nReturn the whole JSON again with these fixed, following all rules.")
        else:
            text_try = text
        progress(f"report: asking {client.models_for('report')[0]} (attempt {attempt + 1}) ...")
        try:
            res = client.generate_json("report", system=prompt.system, prompt=text_try, schema=REPORT_SCHEMA,
                                       parse=parse_draft)
        except InvalidOutput as exc:
            progress(f"report: invalid answer ({exc})")
            status = status or AnalysisStatus.unavailable
            break
        except LlmError as exc:  # daily limit, call cap, overload after fallback, rejected request
            progress(f"report: Gemini unavailable ({type(exc).__name__}: {exc})")
            status = AnalysisStatus.pending
            break
        v = validate_draft(res.value, updates, metrics)
        attempts.append((v, res.model))
        if not v.problems:
            break
        progress(f"report: {len(v.problems)} problem(s) in attempt {attempt + 1}")
    calls = client.calls_by_kind["report"] - calls_before

    usable = [(v, m) for v, m in attempts if not v.fatal]
    if usable:
        v, model = min(usable, key=lambda a: len(a[0].problems))
        doc = ReportDoc(**base, published_at=now, sections=v.sections, model=model,
                        analysis=AnalysisStatus.ok)
        return save(ReportOutcome(doc, final=True, calls=calls, problems=v.problems, warnings=v.warnings))
    problems = attempts[-1][0].problems if attempts else []
    if status is None:
        status = AnalysisStatus.unavailable  # answered, but unusable twice
    if status == AnalysisStatus.pending and old is not None and old.analysis == AnalysisStatus.ok:
        # keep the older prose rather than replacing it with nothing; retried by the catch-up run
        doc = old.model_copy(update={"metrics": metrics, "number": base["number"]})
        return save(ReportOutcome(doc, final=False, calls=calls, problems=problems))
    return save(ReportOutcome(code_only(status), final=status != AnalysisStatus.pending, calls=calls,
                              problems=problems))


# --------------------------------------------------------------------------- markdown (review)


def _links(ids: list[str], by_id: dict[str, Update], names: dict[str, str]) -> str:
    return " ".join(f"[↗ {names.get(by_id[i].company, by_id[i].company)}]({by_id[i].source_url})"
                    for i in ids if i in by_id)


def report_markdown(doc: ReportDoc, updates: list[Update], cfg: Config) -> str:
    """The whole report (PRD §8, 7 sections) as markdown, every claim followed by its source links."""
    names = {c.id: c.name for c in cfg.companies}
    by_id = {u.id: u for u in updates}
    m = doc.metrics
    s = doc.sections
    week = Week.parse(doc.week)
    name = lambda cid: names.get(cid, cid)  # noqa: E731
    out = [f"# Fintech Radar – Weekly Report #{doc.number}", "",
           f"{week_label(week)} {week.start.year} · published {fmt_date(doc.published_at)}"
           + (f" · prose by {doc.model}" if doc.model else " · code-only"), ""]
    if doc.analysis in (AnalysisStatus.unavailable, AnalysisStatus.pending):
        out += [f"> **{UNAVAILABLE_NOTE}** The numbers, tables and appendix below are complete.", ""]

    def prose(blocks: list[ProseBlock], empty: str) -> None:
        if not blocks:
            out.append(f"_{empty}_")
        for b in blocks:
            out.append(f"- {b.text} {_links(b.update_ids, by_id, names)}")
        out.append("")

    quiet = doc.analysis == AnalysisStatus.quiet_week
    quiet_msg = (f"No customer-facing updates this week. {m['items_checked']} items checked, "
                 "all filtered out." if quiet else "")
    no_prose = "Analysis unavailable this week." if doc.analysis != AnalysisStatus.ok else ""

    # 1
    out += ["## 1. Executive summary", ""]
    prose(s.executive_summary, quiet_msg or no_prose or "Nothing to report.")

    # 2
    delta = m.get("delta_vs_last_week")
    delta_txt = "first week tracked" if delta is None else f"{delta:+d} vs last week"
    out += ["## 2. Metrics overview", "",
            f"- **Updates this week:** {m['updates_this_week']} ({delta_txt})",
            f"- **AI features tracked:** {m['ai_features_tracked']} (since {m['ai_features_tracked_since']}; "
            f"{m['ai_features_this_week']} this week)",
            f"- **Pricing changes:** {m['pricing_changes']}",
            f"- **Items checked:** {m['items_checked']} ({m['filtered_out']} filtered out)",
            f"- **Companies active:** {m['companies_active']} of {m['companies_monitored']}", ""]
    if m["filtered_by_reason"]:
        out.append("Filtered out: " + ", ".join(f"{REASON_LABELS.get(r, r)} {n}"
                                                for r, n in m["filtered_by_reason"].items()) + ".")
        out.append("")
    if m.get("queued"):
        out += [f"{m['queued']} item(s) still waiting to be checked (Gemini daily limit); "
                "they are added on the next run.", ""]
    if m["companies_not_checked"]:
        out += ["Not checked this week (source failed): "
                + ", ".join(name(c) for c in m["companies_not_checked"]) + ".", ""]
    out += ["| Type | This week | Last week |", "|---|---:|---:|"]
    last = m.get("last_week_by_type") or {}
    for t, n in m["by_type"].items():
        out.append(f"| {TYPE_LABELS[t]} | {n} | {last.get(t, '–') if m.get('last_week_by_type') else '–'} |")
    out += ["", "| Company | Updates |", "|---|---:|"]
    for row in m["most_active"]:
        out.append(f"| {name(row['company'])} | {row['count']} |")
    if not m["most_active"]:
        out.append("| – | 0 |")
    out.append("")
    quiet_cos = [name(c) for c, n in m["by_company"].items() if n == 0]
    if quiet_cos:
        out += [f"No updates: {', '.join(quiet_cos)}.", ""]

    # 3
    ai = sorted((u for u in updates if u.type == UpdateType.ai_feature), key=lambda u: (u.date, u.company))
    out += ["## 3. AI tracker", ""]
    if ai:
        prose(s.ai_tracker_analysis, no_prose or "No analysis.")
        out += ["| Company | Feature | Date | AI role | Source |", "|---|---|---|---|---|"]
        out += [f"| {name(u.company)} | {u.title} | {fmt_date(u.date)} | "
                f"{AI_ROLE_LABELS.get(u.ai_role.value, '') if u.ai_role else '–'} | [↗]({u.source_url}) |"
                for u in ai]
        out.append("")
    else:
        out += ["_No AI features this week._", ""]
    if m["ai_features_by_company"]:
        out += [f"Running tally since {m['ai_features_tracked_since']}: "
                + ", ".join(f"{name(c)} {n}" for c, n in m["ai_features_by_company"].items()) + ".", ""]

    # 4
    pricing = sorted((u for u in updates if u.type == UpdateType.pricing_change),
                     key=lambda u: (u.date, u.company))
    out += ["## 4. Pricing and fee changes", ""]
    if pricing:
        out += ["| Company | What changed | Direction (cost to customer) | Source |", "|---|---|---|---|"]
        out += [f"| {name(u.company)} | {u.summary} | "
                f"{PRICING_LABELS.get(u.pricing_direction.value, '') if u.pricing_direction else '–'} | "
                f"[↗]({u.source_url}) |" for u in pricing]
    else:
        out.append("_No pricing or fee changes this week._")
    out.append("")

    # 5
    out += ["## 5. Topic deep dives", ""]
    if not s.deep_dives:
        out += [f"_{no_prose or 'No topic had two or more updates this week.'}_", ""]
    for dd in s.deep_dives:
        out += [f"### {TOPIC_LABELS[dd.topic.value]}", ""]
        prose(dd.paragraphs, "")
    if s.quiet_topics:
        out += ["Quiet this week: " + ", ".join(TOPIC_LABELS[t.value] for t in s.quiet_topics) + ".", ""]

    # 6
    out += ["## 6. Trends", ""]
    if not s.trends:
        out += [f"_{no_prose or 'No theme appeared at two or more companies this week.'}_", ""]
    for t in s.trends:
        out.append(f"- {t.text} ({t.company_count} companies) {_links(t.update_ids, by_id, names)}")
    if s.trends:
        out.append("")

    # 7
    out += ["## 7. Appendix: all updates", ""]
    if updates:
        out += ["| Date | Company | Type | Summary | Source |", "|---|---|---|---|---|"]
        for u in sorted(updates, key=lambda u: (u.date, u.company)):
            out.append(f"| {fmt_date(u.date)} | {name(u.company)} | {TYPE_LABELS[u.type.value]} | "
                       f"{u.summary} | [{u.source_type.value}]({u.source_url}) |")
    else:
        out.append("_No updates this week._")
    out += ["", "---", "", f"_{DISCLAIMER}_", "",
            f"_Generated automatically on {fmt_date(doc.published_at)} by Fintech Radar._", ""]
    return "\n".join(out)
