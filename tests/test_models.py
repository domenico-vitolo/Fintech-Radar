"""Data format checks (TDD §6): good fixtures load, bad data is rejected."""

import copy
import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from radar.models import (
    TOPIC_ORDER,
    AppStoreSnapshot,
    Candidate,
    DroppedItem,
    Extraction,
    ReportDoc,
    RunLog,
    Update,
    content_hash,
    make_update_id,
)

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def update():
    return load("updates_2026-W50.json")[0]


# --------------------------------------------------------------------------- ids and hashes


def test_update_id_is_stable_and_well_formed():
    url = "https://www.revolut.com/news/example-ai-assistant/"
    a = make_update_id("revolut", date(2026, 12, 8), url)
    assert a == make_update_id("revolut", date(2026, 12, 8), url)
    assert a.startswith("revolut-2026-12-08-") and len(a.rsplit("-", 1)[1]) == 6
    assert a != make_update_id("revolut", date(2026, 12, 8), url + "x")


def test_content_hash_ignores_case_and_whitespace():
    assert content_hash("Hello   World\n") == content_hash("hello world")
    assert content_hash("hello world") != content_hash("hello world!")


def test_fixture_ids_match_their_urls():
    for u in load("updates_2026-W50.json"):
        assert u["id"] == make_update_id(u["company"], date.fromisoformat(u["date"]), u["source_url"])


# --------------------------------------------------------------------------- Update


def test_update_fixtures_are_valid():
    ups = [Update.model_validate(u) for u in load("updates_2026-W50.json")]
    assert len(ups) == 3
    # round trip: JSON form == stored form
    assert [u.model_dump(mode="json") for u in ups] == load("updates_2026-W50.json")


@pytest.mark.parametrize(
    "change",
    [
        {"type": "partnership"},  # unknown enum
        {"topics": []},  # needs 1-2 topics
        {"topics": ["payments", "ai_assistance", "market_moves"]},
        {"topics": ["payments", "payments"]},
        {"topics": ["crypto"]},  # not in taxonomy
        {"summary": "x" * 301},
        {"title": "x" * 91},
        {"week": "2026-W49"},  # does not match date
        {"id": "revolut-2026-12-09-8fce29"},  # date mismatch
        {"id": "n26-2026-12-08-8fce29"},  # company mismatch
        {"id": "revolut-2026-12-08-XYZ123"},
        {"ai_role": "customer_self_service"},  # TDD enum is self_service
        {"pricing_direction": "up"},  # only for pricing_change
        {"confidence": "certain"},
        {"markets": ["Austria"]},
        {"unexpected_field": 1},
    ],
)
def test_update_rejects_bad_data(update, change):
    bad = {**copy.deepcopy(update), **change}
    with pytest.raises(ValidationError):
        Update.model_validate(bad)


def test_ai_role_only_for_ai_features(update):
    bad = {**update, "type": "ux_change"}  # fixture has ai_role=self_service
    with pytest.raises(ValidationError):
        Update.model_validate(bad)
    Update.model_validate({**bad, "ai_role": None})


# --------------------------------------------------------------------------- Extraction (LLM output)


def test_extraction_relevant_and_dropped():
    ok = Extraction.model_validate(
        {
            "relevant": True,
            "type": "ai_feature",
            "title": "AI assistant",
            "summary": "Adds an assistant.",
            "topics": ["ai_assistance"],
            "ai_role": "self_service",
            "markets": ["AT"],
            "confidence": "high",
            "evidence_quote": "our new assistant helps you",
        }
    )
    assert ok.relevant
    dropped = Extraction.model_validate({"relevant": False, "drop_reason": "hiring"})
    assert dropped.drop_reason == "hiring"


@pytest.mark.parametrize(
    "data",
    [
        {"relevant": False},  # needs a drop reason
        {"relevant": True, "type": "ai_feature", "title": "t", "summary": "s"},  # no topics
        {"relevant": True, "drop_reason": "marketing", "type": "ux_change", "title": "t",
         "summary": "s", "topics": ["payments"]},
        {"relevant": False, "drop_reason": "spam"},
        {"relevant": False, "drop_reason": "hiring", "evidence_quote": " ".join(["w"] * 26)},
    ],
)
def test_extraction_rejects_bad_output(data):
    with pytest.raises(ValidationError):
        Extraction.model_validate(data)


def test_extraction_schema_is_exportable_for_gemini():
    schema = Extraction.model_json_schema()
    assert "relevant" in schema["required"]
    assert set(schema["properties"]) >= {"type", "summary", "topics", "evidence_quote"}


# --------------------------------------------------------------------------- Candidate


def test_candidate_truncates_text_and_hashes():
    c = Candidate(company="wise", source_type="rss", url="https://wise.com/x", title="t",
                  text="a" * 20_000)
    assert len(c.text) == 12_000
    assert c.content_hash == content_hash(c.text)


# --------------------------------------------------------------------------- ReportDoc


def test_report_fixture_round_trips_with_from_alias():
    raw = load("report_2026-W50.json")
    doc = ReportDoc.model_validate(raw)
    assert doc.period.from_ == date(2026, 12, 7)
    assert doc.dump() == raw


@pytest.mark.parametrize(
    "path,value",
    [
        (("period", "from"), "2026-12-08"),  # period must match the week
        (("number",), 0),
        (("sections", "executive_summary"), [{"text": "No source", "update_ids": []}]),
        (("sections", "trends"), [{"text": "One-company trend", "update_ids": ["a"],
                                   "company_count": 1}]),
        (("sections", "quiet_topics"), ["crypto"]),
        (("sections", "deep_dives"), [{"topic": "young_customers",
                                       "paragraphs": [{"text": "x", "update_ids": ["a"]}]}]),
    ],
)
def test_report_rejects_bad_data(path, value):
    raw = load("report_2026-W50.json")
    target = raw
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValidationError):
        ReportDoc.model_validate(raw)


def test_code_only_report_has_no_model():
    raw = load("report_2026-W50.json")
    raw["model"] = None
    raw["sections"] = {"quiet_topics": TOPIC_ORDER}
    assert ReportDoc.model_validate(raw).model is None


# --------------------------------------------------------------------------- RunLog and others


def test_runlog_fixture_is_valid():
    log = RunLog.model_validate(load("runlog_2026-W50.json"))
    assert log.companies["n26"].status == "failed"
    assert log.totals.dropped["marketing"] == 3
    with pytest.raises(ValidationError):
        RunLog.model_validate({**load("runlog_2026-W50.json"), "mode": "daily"})


def test_dropped_item_and_snapshot():
    DroppedItem(company="wise", url="https://wise.com/jobs", title="We're hiring",
                source_type="rss", reason="hiring")
    with pytest.raises(ValidationError):
        DroppedItem(company="wise", url="https://wise.com/jobs", title="x",
                    source_type="rss", reason="boring")
    AppStoreSnapshot(company="revolut", app_store_id=932493382, version="10.1",
                     checked_at="2026-12-14T05:00:00Z")
