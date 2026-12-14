"""Gemini client: retries, fallback model, call cap, usage log (TDD §8.4, pattern from Mimmo).

- **Overload** (503 "high demand", other 5xx, timeouts): wait ``overload_wait_s`` and retry
  ``retries_on_overload`` times, then send the same request once to the fallback model.
- **Per-minute rate limit** (429 without a daily quota): wait the delay Google asks for and retry.
- **Daily limit** (429 ``RESOURCE_EXHAUSTED`` with a per-day quota): raise ``QuotaExhausted``;
  the pipeline stops extracting and queues the rest.
- **Call cap:** ``max_extract_calls_per_run`` / ``max_report_calls_per_day`` → ``CallCapReached``.
- **Invalid JSON or schema error:** one retry with the error fed back, then ``InvalidOutput``.
- **Usage log:** calls, tokens, fallback uses and overload waits per model (``RunLog.llm``).

The network is behind a small ``Backend`` interface so tests use ``FakeBackend`` (no key, no
calls). The API key is read from ``GEMINI_API_KEY`` only and never logged.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from radar.config import ROOT, Settings
from radar.models import ModelUsage

Kind = Literal["extract", "report"]
M = TypeVar("M", bound=BaseModel)

DEFAULT_RATE_LIMIT_WAIT_S = 30.0
MAX_RATE_LIMIT_RETRIES = 3


# --------------------------------------------------------------------------- errors


class LlmError(Exception):
    """Base class. ``str()`` never contains the API key."""


class Overloaded(LlmError):
    """503 / 5xx / timeout: the model is busy; worth retrying later or on another model."""


class RateLimited(LlmError):
    """429 for a per-minute quota: wait ``retry_after_s`` and try again."""

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class QuotaExhausted(LlmError):
    """429 for the daily free-plan quota: stop for today, re-run later resumes."""


class CallCapReached(LlmError):
    """The run's own call cap from settings.yaml is used up."""


class InvalidOutput(LlmError):
    """The model returned invalid JSON / failed the schema twice."""


class RequestRejected(LlmError):
    """4xx other than 429 (bad request, bad key, unknown model): not retryable."""


# --------------------------------------------------------------------------- backend


@dataclass
class RawResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class Backend(Protocol):
    def generate(self, *, model: str, system: str, prompt: str, schema: dict[str, Any],
                 thinking_level: str | None) -> RawResponse: ...


_PER_DAY = re.compile(r"per ?day|perday|daily", re.I)
_RETRY_DELAY = re.compile(r"retry(?:Delay|_delay)?['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.I)


def classify_api_error(code: int | None, status: str | None, text: str) -> LlmError:
    """Map an HTTP error from Gemini to one of our error types (pure, tested)."""
    text = text or ""
    if code == 429 or status == "RESOURCE_EXHAUSTED":
        if _PER_DAY.search(text):
            return QuotaExhausted(f"daily free-plan limit reached ({status or code})")
        m = _RETRY_DELAY.search(text)
        return RateLimited(f"rate limited ({status or code})", float(m.group(1)) if m else None)
    if code is not None and (code >= 500 or code == 408):
        return Overloaded(f"model unavailable ({code} {status or ''})".strip())
    return RequestRejected(f"request rejected ({code} {status or ''}): {text[:300]}".strip())


class GeminiBackend:
    """Real calls through the official ``google-genai`` SDK (temperature 0, JSON schema)."""

    def __init__(self, api_key: str, timeout_s: float = 120) -> None:
        from google import genai
        from google.genai import types

        self._types = types
        self._client = genai.Client(api_key=api_key,
                                    http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))

    def generate(self, *, model: str, system: str, prompt: str, schema: dict[str, Any],
                 thinking_level: str | None) -> RawResponse:
        from google.genai import errors

        types = self._types
        cfg: dict[str, Any] = {
            "system_instruction": system or None,
            "temperature": 0,
            "response_mime_type": "application/json",
            "response_json_schema": schema,
        }
        if thinking_level:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_level=thinking_level)
        try:
            resp = self._client.models.generate_content(
                model=model, contents=prompt, config=types.GenerateContentConfig(**cfg))
        except errors.APIError as exc:
            detail = f"{exc.message or ''} {json.dumps(exc.details, default=str)[:2000]}"
            raise classify_api_error(exc.code, exc.status, detail) from None
        except Exception as exc:  # timeouts / connection errors from httpx
            name = type(exc).__name__
            if "Timeout" in name or "Connect" in name or "Network" in name:
                raise Overloaded(f"network: {name}") from None
            raise
        usage = resp.usage_metadata
        return RawResponse(
            text=resp.text or "",
            input_tokens=(usage.prompt_token_count or 0) if usage else 0,
            output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
            if usage else 0,
        )

    def list_models(self) -> list[str]:
        return [m.name.removeprefix("models/") for m in self._client.models.list()]


class FakeBackend:
    """Test double. ``responder(model, system, prompt) -> str | dict | Exception``.

    Records every call in ``calls`` as ``(model, prompt)``. A returned Exception is raised.
    """

    def __init__(self, responder: Callable[[str, str, str], Any]) -> None:
        self.responder = responder
        self.calls: list[tuple[str, str]] = []

    def generate(self, *, model: str, system: str, prompt: str, schema: dict[str, Any],
                 thinking_level: str | None) -> RawResponse:
        self.calls.append((model, prompt))
        out = self.responder(model, system, prompt)
        if isinstance(out, BaseException):
            raise out
        text = out if isinstance(out, str) else json.dumps(out)
        return RawResponse(text=text, input_tokens=len(prompt) // 4, output_tokens=len(text) // 4)


# --------------------------------------------------------------------------- client


@dataclass
class Result:
    value: Any
    model: str
    fallback: bool = False


@dataclass
class LlmClient:
    backend: Backend
    settings: Settings
    sleep: Callable[[float], None] = time.sleep
    usage: dict[str, ModelUsage] = field(default_factory=dict)
    calls_by_kind: dict[str, int] = field(default_factory=lambda: {"extract": 0, "report": 0})
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _last_call: float = 0.0

    # --- public -------------------------------------------------------------
    def models_for(self, kind: Kind) -> tuple[str, str]:
        m = self.settings.models
        return (m.extract, m.extract_fallback) if kind == "extract" else (m.report, m.report_fallback)

    def cap_for(self, kind: Kind) -> int:
        lim = self.settings.limits
        return lim.max_extract_calls_per_run if kind == "extract" else lim.max_report_calls_per_day

    def remaining(self, kind: Kind) -> int:
        return max(self.cap_for(kind) - self.calls_by_kind[kind], 0)

    def generate_json(self, kind: Kind, *, system: str, prompt: str, schema: dict[str, Any],
                      parse: Callable[[Any], M]) -> Result:
        """One logical request → a parsed, validated object.

        ``parse`` gets the decoded JSON and returns the model (raising ValueError /
        ValidationError on bad output). Bad output is retried once with the error appended.
        """
        primary, fallback = self.models_for(kind)
        thinking = self.settings.models.thinking_level_extract if kind == "extract" else None
        attempt_prompt = prompt
        last_err = ""
        for attempt in range(2):
            model, raw = self._call_with_fallback(kind, primary, fallback, system, attempt_prompt,
                                                  schema, thinking)
            try:
                value = parse(json.loads(raw.text))
                return Result(value=value, model=model, fallback=model != primary)
            except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
                last_err = _short_error(exc)
                if attempt == 0:
                    attempt_prompt = (f"{prompt}\n\n---\nYour previous answer was rejected: {last_err}\n"
                                      "Return only JSON that follows the schema and the rules.")
        raise InvalidOutput(f"invalid output twice: {last_err}")

    # --- internals ----------------------------------------------------------
    def _use(self, model: str) -> ModelUsage:
        return self.usage.setdefault(model, ModelUsage())

    def _reserve(self, kind: Kind) -> None:
        with self._lock:
            if self.calls_by_kind[kind] >= self.cap_for(kind):
                raise CallCapReached(f"{kind} call cap ({self.cap_for(kind)}) reached")
            self.calls_by_kind[kind] += 1

    def _pace(self) -> None:
        gap = self.settings.limits.min_seconds_between_calls
        if gap <= 0:
            return
        with self._lock:
            wait = self._last_call + gap - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self._last_call = time.monotonic()

    def _one(self, kind: Kind, model: str, system: str, prompt: str, schema: dict[str, Any],
             thinking: str | None) -> RawResponse:
        """One request to one model, with per-minute rate-limit waits (not overload retries)."""
        for rl_try in range(MAX_RATE_LIMIT_RETRIES + 1):
            self._reserve(kind)
            self._pace()
            try:
                raw = self.backend.generate(model=model, system=system, prompt=prompt, schema=schema,
                                            thinking_level=thinking)
            except RateLimited as exc:
                if rl_try == MAX_RATE_LIMIT_RETRIES:
                    raise Overloaded(f"still rate limited after {rl_try} waits") from None
                self.sleep(exc.retry_after_s or DEFAULT_RATE_LIMIT_WAIT_S)
                continue
            finally:
                self._use(model).calls += 1
            u = self._use(model)
            u.input_tokens += raw.input_tokens
            u.output_tokens += raw.output_tokens
            return raw
        raise AssertionError("unreachable")

    def _call_with_fallback(self, kind: Kind, primary: str, fallback: str, system: str, prompt: str,
                            schema: dict[str, Any], thinking: str | None) -> tuple[str, RawResponse]:
        lim = self.settings.limits
        for i in range(lim.retries_on_overload + 1):
            try:
                return primary, self._one(kind, primary, system, prompt, schema, thinking)
            except Overloaded:
                if i < lim.retries_on_overload:
                    self._use(primary).overload_waits += 1
                    self.sleep(lim.overload_wait_s[i])
        # primary still overloaded → same request once on the fallback model
        self._use(fallback).fallback_uses += 1
        return fallback, self._one(kind, fallback, system, prompt, schema, thinking)


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(map(str, e['loc'])) or 'root'}: {e['msg']}" for e in exc.errors()[:5]]
        return "; ".join(parts)
    return f"{type(exc).__name__}: {str(exc)[:200]}"


# --------------------------------------------------------------------------- key / factory


def load_dotenv(path=None) -> None:
    """Minimal .env reader (KEY=value lines); never overrides variables already set."""
    p = path or ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip("'\"")
        if key and value and key not in os.environ:
            os.environ[key] = value


def gemini_from_env(settings: Settings) -> LlmClient:
    load_dotenv()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise LlmError("GEMINI_API_KEY is not set (put it in the local .env file or a GitHub secret)")
    return LlmClient(GeminiBackend(key), settings)
