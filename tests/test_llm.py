"""Gemini client with a fake backend: retries, fallback, call cap, rate limits, usage (TDD §8.4)."""

import pytest

from radar.config import load_config
from radar.llm import (
    CallCapReached,
    FakeBackend,
    InvalidOutput,
    LlmClient,
    Overloaded,
    QuotaExhausted,
    RateLimited,
    RequestRejected,
    classify_api_error,
    load_dotenv,
)
from radar.models import Extraction

PRIMARY, FALLBACK = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"
OK = {"relevant": False, "drop_reason": "marketing"}


def settings(**limits):
    s = load_config().settings.model_copy(deep=True)
    s.limits.min_seconds_between_calls = 0
    for k, v in limits.items():
        setattr(s.limits, k, v)
    return s


def client(responder, **limits):
    sleeps: list[float] = []
    c = LlmClient(FakeBackend(responder), settings(**limits), sleep=sleeps.append)
    return c, sleeps


def ask(c):
    return c.generate_json("extract", system="s", prompt="p", schema={}, parse=Extraction.model_validate)


def test_success_records_usage():
    c, sleeps = client(lambda m, s, p: OK)
    r = ask(c)
    assert r.model == PRIMARY and not r.fallback and r.value.drop_reason.value == "marketing"
    assert c.usage[PRIMARY].calls == 1 and c.usage[PRIMARY].output_tokens > 0
    assert sleeps == [] and c.calls_by_kind["extract"] == 1


def test_overload_waits_then_falls_back():
    def responder(model, s, p):
        return Overloaded("503") if model == PRIMARY else OK

    c, sleeps = client(responder)
    r = ask(c)
    assert r.model == FALLBACK and r.fallback
    assert sleeps == [10, 30]  # overload_wait_s from settings.yaml
    assert c.usage[PRIMARY].calls == 3 and c.usage[PRIMARY].overload_waits == 2
    assert c.usage[FALLBACK].calls == 1 and c.usage[FALLBACK].fallback_uses == 1


def test_overload_recovers_on_retry():
    seq = iter([Overloaded("503"), OK])
    c, sleeps = client(lambda m, s, p: next(seq))
    assert ask(c).model == PRIMARY and sleeps == [10]


def test_fallback_overloaded_too_raises():
    c, _ = client(lambda m, s, p: Overloaded("503"))
    with pytest.raises(Overloaded):
        ask(c)


def test_daily_quota_stops_immediately():
    c, sleeps = client(lambda m, s, p: QuotaExhausted("day"))
    with pytest.raises(QuotaExhausted):
        ask(c)
    assert sleeps == [] and c.usage[PRIMARY].calls == 1


def test_rate_limit_waits_requested_delay():
    seq = iter([RateLimited("rpm", 7.0), OK])
    c, sleeps = client(lambda m, s, p: next(seq))
    assert ask(c).model == PRIMARY and sleeps == [7.0]


def test_invalid_json_retried_once_with_feedback():
    seq = iter(["not json", OK])
    backend_calls = []

    def responder(m, s, p):
        backend_calls.append(p)
        return next(seq)

    c, _ = client(responder)
    assert ask(c).value.relevant is False
    assert "previous answer was rejected" in backend_calls[1]


def test_invalid_output_twice_raises():
    c, _ = client(lambda m, s, p: {"relevant": True})  # relevant without fields → schema error
    with pytest.raises(InvalidOutput, match="relevant item missing"):
        ask(c)
    assert c.usage[PRIMARY].calls == 2


def test_call_cap():
    c, _ = client(lambda m, s, p: OK, max_extract_calls_per_run=2)
    ask(c)
    ask(c)
    with pytest.raises(CallCapReached):
        ask(c)
    assert c.remaining("extract") == 0 and c.remaining("report") == 10


@pytest.mark.parametrize(("code", "status", "text", "kind"), [
    (503, "UNAVAILABLE", "The model is overloaded. Please try again later.", Overloaded),
    (500, "INTERNAL", "", Overloaded),
    (429, "RESOURCE_EXHAUSTED", "Quota exceeded for metric: generate_content_free_tier_requests, "
     "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier", QuotaExhausted),
    (429, "RESOURCE_EXHAUSTED", "quotaId: GenerateRequestsPerMinutePerProjectPerModel-FreeTier "
     "{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '41s'}", RateLimited),
    (400, "INVALID_ARGUMENT", "API key not valid", RequestRejected),
    (404, "NOT_FOUND", "models/x is not found", RequestRejected),
])
def test_classify_api_error(code, status, text, kind):
    err = classify_api_error(code, status, text)
    assert isinstance(err, kind)
    if kind is RateLimited:
        assert err.retry_after_s == 41.0


def test_load_dotenv_does_not_override(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nRADAR_TEST_A=one\nexport RADAR_TEST_B='two'\nRADAR_TEST_C=\n",
                   encoding="utf-8")
    monkeypatch.setenv("RADAR_TEST_A", "already")
    monkeypatch.delenv("RADAR_TEST_B", raising=False)
    monkeypatch.delenv("RADAR_TEST_C", raising=False)
    load_dotenv(env)
    import os
    assert os.environ["RADAR_TEST_A"] == "already" and os.environ["RADAR_TEST_B"] == "two"
    assert "RADAR_TEST_C" not in os.environ
    monkeypatch.delenv("RADAR_TEST_B")
