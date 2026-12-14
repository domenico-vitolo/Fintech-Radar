"""Test-wide safety net: no test may use the real API keys or the live collectors.

The keys are blanked (the local .env loader never overrides a variable that is already set),
and live collection raises, so a test that reaches a live code path fails instead of calling
Gemini / Firecrawl or writing into data/.
"""

import pytest


@pytest.fixture(autouse=True)
def _no_live_services(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "")

    def _refuse(self, *a, **k):
        raise RuntimeError("live collection is not allowed in tests")

    monkeypatch.setattr("radar.pipeline.LiveCollect.__call__", _refuse)
