"""Candidates -> Update records: noise filter, LLM extraction, quote check (TDD §7.2 steps 3–4, §8.1).

Order per candidate:
1. **Hard rules (no LLM):** outside the run window → ``out_of_window``; App Store notes that
   only say "bug fixes and improvements" → ``bugfix``; no usable text → ``extract_failed``.
2. **Extraction:** one Flash-Lite call, JSON schema output, temperature 0 (``llm.py`` does
   retries, fallback model and the call cap).
3. **Verdict:** ``relevant=false`` → dropped with the model's reason.
4. **Grounding check (code):** ``evidence_quote`` must appear in the source text (normalized
   match). If it doesn't, the call is repeated once; a pass on the retry keeps the item with
   ``confidence=low``, a second miss drops it as ``unverifiable``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from radar.collect.base import Window
from radar.config import ROOT, Company
from radar.llm import CallCapReached, InvalidOutput, LlmClient, LlmError, Overloaded, QuotaExhausted
from radar.models import (
    HEADLINE_ONLY,
    TOPIC_ORDER,
    AiRole,
    Candidate,
    Confidence,
    DroppedItem,
    DropReason,
    Extraction,
    PricingDirection,
    SourceType,
    Topic,
    Update,
    UpdateType,
    make_update_id,
)
from radar.weeks import week_id

PROMPT_PATH = ROOT / "prompts" / "extract.md"
MIN_TEXT_CHARS = 40
MIN_APP_NOTES_CHARS = 15
TITLE_MAX, SUMMARY_MAX, QUOTE_MAX_WORDS = 90, 300, 25

TOPIC_DEFINITIONS: dict[str, str] = {  # PRD §7.4
    "investing_wealth": "Investing and wealth: savings-plan pricing, ETF/stock universe, fractional shares, "
                        "custody/order fees, interest on cash, robo/managed portfolios, kids'/retirement "
                        "accounts, crypto products",
    "ai_assistance": "AI and smart assistance: AI assistants/chat, AI spending insights, AI investment help, "
                     "agentic features, AI partnerships",
    "platform_everyday": "Platform and everyday banking: app redesigns, onboarding, new product lines in the "
                         "app, super-app moves, user milestones",
    "financial_health": "Financial health: budgeting tools, savings goals, round-ups, education content, "
                        "wellbeing scores, anti-gamification safeguards",
    "payments": "Payments: Wero/EPI, instant payments, P2P, wallets, card alternatives, FX/cross-border "
                "fees, BNPL",
    "young_customers": "Young customers: teen/kids accounts, student offers, kids' investment accounts, "
                       "social features",
    "trust_security": "Trust and security: fraud protection, outages, regulator actions, deposit-protection "
                      "changes",
    "market_moves": "Market moves: new licences, local IBANs, entry into Austria/CEE, new branches/entities",
}
assert list(TOPIC_DEFINITIONS) == TOPIC_ORDER


# --------------------------------------------------------------------------- prompt + schema


def _nullable_enum(values: list[str]) -> dict[str, Any]:
    return {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}]}


def _nullable_str(max_len: int | None = None) -> dict[str, Any]:
    s: dict[str, Any] = {"type": "string"}
    if max_len:
        s["maxLength"] = max_len
    return {"anyOf": [s, {"type": "null"}]}


EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "relevant": {"type": "boolean"},
        "drop_reason": _nullable_enum([r.value for r in DropReason
                                       if r not in (DropReason.unverifiable, DropReason.extract_failed,
                                                    DropReason.out_of_window)]),
        "type": _nullable_enum([t.value for t in UpdateType]),
        "title": _nullable_str(TITLE_MAX),
        "summary": _nullable_str(SUMMARY_MAX),
        "topics": {"type": "array", "items": {"type": "string", "enum": TOPIC_ORDER}, "maxItems": 2},
        "pricing_direction": _nullable_enum([p.value for p in PricingDirection]),
        "ai_role": _nullable_enum([a.value for a in AiRole]),
        "markets": {"type": "array", "items": {"type": "string", "pattern": "^[A-Z]{2}$"}},
        "confidence": {"type": "string", "enum": [c.value for c in Confidence]},
        "evidence_quote": _nullable_str(),
    },
    "required": ["relevant", "drop_reason", "type", "title", "summary", "topics", "pricing_direction",
                 "ai_role", "markets", "confidence", "evidence_quote"],
    "propertyOrdering": ["relevant", "drop_reason", "type", "title", "summary", "topics",
                         "pricing_direction", "ai_role", "markets", "confidence", "evidence_quote"],
}


@dataclass(frozen=True)
class Prompt:
    system: str
    item: str

    @classmethod
    def load(cls, path=PROMPT_PATH) -> Prompt:
        raw = path.read_text(encoding="utf-8")
        system, sep, item = raw.partition("\n# Item\n")
        if not sep:
            raise ValueError(f"{path} needs a '# Item' section")
        system = system.removeprefix("# System").strip()
        topics = "\n".join(f"- `{k}`: {v}" for k, v in TOPIC_DEFINITIONS.items())
        return cls(system=system.replace("{{topics}}", topics), item=item.strip())

    def render(self, cand: Candidate, company: Company) -> str:
        values = {
            "company": company.name, "category": company.category, "home_country": company.home_country,
            "source_type": cand.source_type.value, "url": cand.url,
            "published": cand.published.isoformat() if cand.published else "unknown",
            "title": cand.title or "(none)", "text": cand.text.replace('"""', "''"),
        }
        out = self.item
        for k, v in values.items():
            out = out.replace("{{" + k + "}}", str(v))
        return out


# --------------------------------------------------------------------------- hard rules

_BOILERPLATE = re.compile(
    r"bug ?fix\w*|fix(?:ed|es)?\b|crash\w*|issues?|performance|stability|improvements?|improved|"
    r"enhancements?|tweaks?|minor|updates?|updated|optimi[sz]\w*|small changes|under the hood|"
    r"we update|regularly|keep(?:ing)? your app|latest version|smoother|faster|better|thanks? for|"
    r"love hearing|feedback|reviews?|turn on|automatic updates|"
    r"fehlerbehebung\w*|verbesserung\w*|stabilität|leistung|aktualisier\w*|optimierung\w*|kleinere",
    re.I,
)
_FILLER = re.compile(r"\b(?:and|the|a|an|of|to|for|with|our|your|you|we|this|in|on|app|version|"
                     r"some|various|general|other|more|all|is|are|it|make|makes|includes?|contains?|release|using|"
                     r"brings?|has|have|been|got|just|und|die|der|das|von|zu|mit|für|"
                     r"wir|ihre|kleine|diverse|allgemeine)\b", re.I)


def is_bugfix_only(notes: str, app_name: str = "") -> bool:
    """True when App Store notes say nothing beyond "bug fixes and improvements"."""
    rest = notes
    for word in re.findall(r"\w+", app_name):
        rest = re.sub(rf"\b{re.escape(word)}\b", " ", rest, flags=re.I)
    rest = _BOILERPLATE.sub(" ", rest)
    rest = _FILLER.sub(" ", rest)
    rest = re.sub(r"[\W\d_]+", " ", rest).strip()
    return len(rest) < 12


def hard_rule(cand: Candidate, window: Window) -> tuple[DropReason, str] | None:
    if not window.contains(cand.published):
        return DropReason.out_of_window, f"published {cand.published or 'unknown'}, window {window}"
    app = cand.source_type == SourceType.app_store
    if app and is_bugfix_only(cand.text, cand.title.split(" (App Store)")[0]):
        return DropReason.bugfix, "release notes only mention fixes/improvements"
    if len(cand.text.strip()) < (MIN_APP_NOTES_CHARS if app else MIN_TEXT_CHARS):
        return DropReason.extract_failed, "no usable text"
    return None


# --------------------------------------------------------------------------- quote check

_QUOTE_CHARS = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'", "´": "'",
                              "`": "'", "“": '"', "”": '"', "„": '"', "«": '"',
                              "»": '"', "–": "-", "—": "-", "−": "-", " ": " "})


def _norm_for_quote(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTE_CHARS).lower()
    text = re.sub(r"\]\([^)]*\)", " ", text)  # markdown link targets
    text = re.sub(r"[*_#>\[\]()|\"'`~]", " ", text)  # markdown and quote marks
    text = re.sub(r"\s*([.,;:!?])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def quote_in_text(quote: str | None, text: str) -> bool:
    """Normalized substring match; ``...`` in the quote splits it into parts that must all appear
    in order. Very short quotes (< 4 words) don't count as evidence."""
    if not quote:
        return False
    hay = _norm_for_quote(text)
    parts = [p for p in (_norm_for_quote(x).strip(" .,;:") for x in re.split(r"\.\.\.|…", quote)) if p]
    if not parts or sum(len(p.split()) for p in parts) < 4:
        return False
    pos = 0
    for p in parts:
        i = hay.find(p, pos)
        if i < 0:
            return False
        pos = i + len(p)
    return True


# --------------------------------------------------------------------------- output cleanup


def _trim(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    sentence = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if sentence > limit * 0.5:
        return cut[: sentence + 1]
    return cut[: cut.rfind(" ")].rstrip(",;:-") + "…"


def clean_raw(raw: Any) -> dict[str, Any]:
    """Make small, safe repairs before schema validation instead of spending a retry on them:
    trim over-long title/summary, drop repeated/unknown topics, keep at most 2, null the
    fields that don't apply to the type, uppercase markets."""
    if not isinstance(raw, dict):
        raise ValueError("expected a JSON object")
    d = dict(raw)
    if isinstance(d.get("title"), str):
        d["title"] = _trim(d["title"], TITLE_MAX)
    if isinstance(d.get("summary"), str):
        d["summary"] = _trim(d["summary"], SUMMARY_MAX)
    topics = []
    for t in d.get("topics") or []:
        if t in TOPIC_ORDER and t not in topics:
            topics.append(t)
    d["topics"] = topics[:2]
    d["markets"] = sorted({str(m).strip().upper() for m in d.get("markets") or []
                           if re.fullmatch(r"[A-Za-z]{2}", str(m).strip())})
    if d.get("relevant"):
        d["drop_reason"] = None
        if d.get("type") != UpdateType.pricing_change:
            d["pricing_direction"] = None
        if d.get("type") != UpdateType.ai_feature:
            d["ai_role"] = None
    q = d.get("evidence_quote")
    if isinstance(q, str) and len(q.split()) > QUOTE_MAX_WORDS:
        d["evidence_quote"] = None  # treated as a failed quote check, not a schema error
    return d


def parse_extraction(raw: Any) -> Extraction:
    return Extraction.model_validate(clean_raw(raw))


# --------------------------------------------------------------------------- one candidate


@dataclass
class Item:
    """A deduplicated candidate plus the other URLs it was also seen at."""

    candidate: Candidate
    also_seen_in: list[str] = field(default_factory=list)


@dataclass
class Outcome:
    update: Update | None = None
    dropped: DroppedItem | None = None
    queued: str | None = None  # why it was not processed (limit, overload); not stored as seen
    stop: bool = False  # True when no further LLM calls should be made this run
    model: str | None = None
    fallback: bool = False


def _dropped(cand: Candidate, reason: DropReason, detail: str | None = None) -> DroppedItem:
    return DroppedItem(company=cand.company, url=cand.url, title=cand.title[:300],
                       source_type=cand.source_type, published=cand.published, reason=reason,
                       detail=(detail or None) and detail[:300])


def to_update(item: Item, ex: Extraction, model: str, now: datetime | None = None,
              company: Company | None = None) -> Update:
    cand = item.candidate
    assert cand.published is not None
    markets = ex.markets  # only what the text states; never guessed from the company
    return Update(
        id=make_update_id(cand.company, cand.published, cand.url),
        company=cand.company, date=cand.published, week=week_id(cand.published),
        type=ex.type, title=ex.title, summary=ex.summary, topics=ex.topics,
        pricing_direction=ex.pricing_direction if ex.type == UpdateType.pricing_change else None,
        ai_role=ex.ai_role if ex.type == UpdateType.ai_feature else None,
        markets=markets, source_url=cand.url, source_type=cand.source_type,
        also_seen_in=item.also_seen_in, confidence=ex.confidence, model=model,
        extracted_at=(now or datetime.now(UTC)).replace(microsecond=0),
    )


QUOTE_RETRY_NOTE = ("\n\n---\nNote: in a previous answer the evidence_quote was not found in the text. "
                    "Copy 5–25 consecutive words exactly as they appear in the text above.")


def extract_item(item: Item, company: Company, window: Window, client: LlmClient, prompt: Prompt,
                 now: datetime | None = None) -> Outcome:
    cand = item.candidate
    rule = hard_rule(cand, window)
    if rule:
        return Outcome(dropped=_dropped(cand, *rule))

    text = prompt.render(cand, company)
    used_fallback = False
    for attempt in range(2):
        try:
            res = client.generate_json("extract", system=prompt.system,
                                       prompt=text if attempt == 0 else text + QUOTE_RETRY_NOTE,
                                       schema=EXTRACTION_SCHEMA, parse=parse_extraction)
        except (QuotaExhausted, CallCapReached) as exc:
            return Outcome(queued=str(exc), stop=True)
        except Overloaded as exc:
            return Outcome(queued=f"model overloaded: {exc}")
        except InvalidOutput as exc:
            return Outcome(dropped=_dropped(cand, DropReason.extract_failed, str(exc)))
        except LlmError as exc:  # rejected request (bad key, unknown model): pointless to continue
            return Outcome(queued=f"LLM error: {exc}", stop=True)
        used_fallback = used_fallback or res.fallback
        ex: Extraction = res.value
        if not ex.relevant:
            return Outcome(dropped=_dropped(cand, ex.drop_reason, ex.summary or ex.title),
                           model=res.model, fallback=used_fallback)
        if quote_in_text(ex.evidence_quote, cand.text):
            if attempt == 1:
                ex = ex.model_copy(update={"confidence": Confidence.low})
            elif cand.text.startswith(HEADLINE_ONLY) and ex.confidence == Confidence.high:
                ex = ex.model_copy(update={"confidence": Confidence.medium})
            return Outcome(update=to_update(item, ex, res.model, now, company), model=res.model,
                           fallback=used_fallback)
    return Outcome(dropped=_dropped(cand, DropReason.unverifiable,
                                    f"quote not found in source: {ex.evidence_quote!r}"),
                   model=res.model, fallback=used_fallback)


__all__ = ["EXTRACTION_SCHEMA", "Item", "Outcome", "Prompt", "Topic", "extract_item", "hard_rule",
           "is_bugfix_only", "parse_extraction", "quote_in_text", "to_update"]
