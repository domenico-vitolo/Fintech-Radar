"""Extraction: hard rules, quote check, output cleanup, keep/drop decisions (TDD §8.1)."""

from datetime import date

import pytest

from radar.collect.base import Window
from radar.config import load_config
from radar.extract import (
    EXTRACTION_SCHEMA,
    Item,
    Prompt,
    clean_raw,
    extract_item,
    hard_rule,
    is_bugfix_only,
    parse_extraction,
    quote_in_text,
)
from radar.llm import FakeBackend, LlmClient, Overloaded, QuotaExhausted
from radar.models import Candidate, DropReason, SourceType, Update
from radar.weeks import Week

W50 = Window.of_week(Week.parse("2026-W50"))
CFG = load_config()
REVOLUT = CFG.company("revolut")
TEXT = ("Revolut today launched an AI assistant in its app. Customers in Austria can ask the assistant "
        "about their spending and get answers instantly. The feature is free for all plans.")


def cand(**kw) -> Candidate:
    base = dict(company="revolut", source_type="newsroom", url="https://www.revolut.com/news/ai/",
                title="Revolut launches AI assistant", published=date(2026, 12, 9), text=TEXT)
    base.update(kw)
    return Candidate(**base)


GOOD = {"relevant": True, "drop_reason": None, "type": "ai_feature", "title": "Revolut launches AI assistant",
        "summary": "An in-app AI assistant answers spending questions for customers in Austria.",
        "topics": ["ai_assistance", "financial_health"], "pricing_direction": None, "ai_role": "self_service",
        "markets": ["AT"], "confidence": "high",
        "evidence_quote": "Customers in Austria can ask the assistant about their spending"}


def run(answers, c=None):
    seq = iter(answers)
    backend = FakeBackend(lambda m, s, p: next(seq))
    s = CFG.settings.model_copy(deep=True)
    s.limits.min_seconds_between_calls = 0
    client = LlmClient(backend, s, sleep=lambda _x: None)
    out = extract_item(Item(c or cand()), REVOLUT, W50, client, Prompt.load())
    return out, backend


# --------------------------------------------------------------------------- prompt / schema


def test_prompt_renders_all_placeholders():
    p = Prompt.load()
    text = p.render(cand(), REVOLUT)
    assert "{{" not in text and "{{" not in p.system
    assert "Company: Revolut (neobank" in text and "URL: https://www.revolut.com/news/ai/" in text
    assert "Published: 2026-12-09" in text and TEXT in text
    for topic in CFG.settings.topics:
        assert f"`{topic}`" in p.system


def test_schema_lists_only_model_drop_reasons():
    reasons = EXTRACTION_SCHEMA["properties"]["drop_reason"]["anyOf"][0]["enum"]
    assert "unverifiable" not in reasons and "marketing" in reasons
    assert set(EXTRACTION_SCHEMA["required"]) == set(EXTRACTION_SCHEMA["properties"])


# --------------------------------------------------------------------------- hard rules


@pytest.mark.parametrize(("notes", "expected"), [
    ("Bug fixes and performance improvements.", True),
    ("We update the app regularly to make it faster and better. This version includes bug fixes.", True),
    ("Thanks for using Revolut! This release contains minor fixes and stability improvements.", True),
    ("Fehlerbehebungen und Verbesserungen", True),
    ("New: savings goals with round-ups. Plus bug fixes.", False),
    ("You can now pay with Wero.", False),
])
def test_bugfix_only(notes, expected):
    assert is_bugfix_only(notes, "Revolut 10.1") is expected


def test_hard_rules():
    assert hard_rule(cand(published=date(2026, 11, 30)), W50)[0] == DropReason.out_of_window
    assert hard_rule(cand(published=None), W50)[0] == DropReason.out_of_window
    assert hard_rule(cand(text="Short."), W50)[0] == DropReason.extract_failed
    app = cand(source_type="app_store", title="Revolut 10.1 (App Store)", text="Bug fixes and improvements.")
    assert hard_rule(app, W50)[0] == DropReason.bugfix
    assert hard_rule(cand(source_type="app_store", text="You can now pay with Wero."), W50) is None
    assert hard_rule(cand(), W50) is None


# --------------------------------------------------------------------------- quote check


@pytest.mark.parametrize(("quote", "ok"), [
    ("Customers in Austria can ask the assistant about their spending", True),
    ("customers in austria can ASK the assistant   about their spending", True),
    ("Revolut today launched ... free for all plans", True),
    ("Revolut launched an AI assistant in its app", False),  # paraphrase
    ("free for all plans ... Revolut today launched", False),  # wrong order
    ("the feature", False),  # too short to prove anything
    ("", False),
    (None, False),
])
def test_quote_in_text(quote, ok):
    assert quote_in_text(quote, TEXT) is ok


def test_quote_ignores_markdown_and_typographic_quotes():
    text = "The **new** card “Metal Plus” costs €9.99 – [see pricing](https://x.com/p) for details."
    assert quote_in_text('The new card "Metal Plus" costs €9.99 - see pricing for details', text)


# --------------------------------------------------------------------------- cleanup


def test_clean_raw_repairs_small_problems():
    raw = dict(GOOD, title="Revolut " + "x" * 120, summary="One sentence here. " * 30,
               topics=["ai_assistance", "ai_assistance", "bogus", "payments", "financial_health"],
               markets=["at", "EU", "Austria"], type="product_launch", pricing_direction="down")
    d = clean_raw(raw)
    assert len(d["title"]) <= 90 and len(d["summary"]) <= 300 and d["summary"].endswith(".")
    assert d["topics"] == ["ai_assistance", "payments"]
    assert d["markets"] == ["AT", "EU"]
    assert d["pricing_direction"] is None and d["ai_role"] is None  # not a pricing change / AI feature
    parse_extraction(raw)  # validates after cleanup


def test_long_quote_becomes_failed_quote_not_schema_error():
    ex = parse_extraction(dict(GOOD, evidence_quote=" ".join(["word"] * 30)))
    assert ex.evidence_quote is None


# --------------------------------------------------------------------------- extract_item


def test_kept_update():
    out, backend = run([GOOD])
    u = out.update
    assert isinstance(u, Update) and out.dropped is None and len(backend.calls) == 1
    assert u.id.startswith("revolut-2026-12-09-") and u.week == "2026-W50"
    assert u.type.value == "ai_feature" and u.ai_role.value == "self_service"
    assert u.source_url == "https://www.revolut.com/news/ai/" and u.confidence.value == "high"


def test_markets_never_guessed():
    out, _ = run([dict(GOOD, markets=[])])
    assert out.update.markets == []


def test_dropped_by_model():
    out, _ = run([{"relevant": False, "drop_reason": "hiring", "summary": "New CFO."}])
    assert out.dropped.reason == DropReason.hiring and out.dropped.detail == "New CFO."


def test_quote_retry_then_low_confidence():
    out, backend = run([dict(GOOD, evidence_quote="Revolut is the best bank in the world today"), GOOD])
    assert out.update.confidence.value == "low" and len(backend.calls) == 2
    assert "evidence_quote was not found" in backend.calls[1][1]


def test_quote_missing_twice_is_unverifiable():
    bad = dict(GOOD, evidence_quote="Revolut is the best bank in the world today")
    out, _ = run([bad, bad])
    assert out.update is None and out.dropped.reason == DropReason.unverifiable


def test_hard_rule_makes_no_call():
    out, backend = run([], cand(published=date(2026, 12, 1)))
    assert out.dropped.reason == DropReason.out_of_window and backend.calls == []


def test_invalid_output_is_extract_failed():
    out, _ = run(["{", "{"])
    assert out.dropped.reason == DropReason.extract_failed


def test_quota_queues_and_stops():
    out, _ = run([QuotaExhausted("day")])
    assert out.queued and out.stop and out.update is None and out.dropped is None


def test_overload_everywhere_queues_without_stopping():
    out, _ = run([Overloaded("503")] * 4)
    assert out.queued and not out.stop


def test_app_store_item_kept():
    c = cand(source_type=SourceType.app_store, url="https://apps.apple.com/at/app/revolut/id932493382",
             title="Revolut 10.160 (App Store)",
             text="New: set up savings goals and round up your card payments automatically.")
    ans = dict(GOOD, type="product_launch", ai_role="self_service", topics=["financial_health"],
               evidence_quote="set up savings goals and round up your card payments")
    out, _ = run([ans], c)
    assert out.update.source_type == SourceType.app_store and out.update.ai_role is None


def test_headline_only_caps_confidence():
    from radar.models import HEADLINE_ONLY
    headline = "Revolut launches an AI assistant for customers in Austria and Germany"
    c = cand(text=f"{HEADLINE_ONLY}\n\n{headline}")
    out, backend = run([dict(GOOD, evidence_quote=headline)], c)
    assert out.update.confidence.value == "medium" and "[Headline only" in backend.calls[0][1]
