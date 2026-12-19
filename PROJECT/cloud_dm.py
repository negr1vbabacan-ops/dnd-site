"""Streaming cloud transports, enabled only with explicit free-account configuration."""

import json
import os
import re
from http.client import HTTPException
from random import uniform
from time import monotonic, sleep
from urllib.error import HTTPError, URLError

RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_DELAY_SECONDS = 3.0
PERMANENT_429_MARKERS = ("quota", "billing", "perday", "per_day", "per day", "daily", "limit: 0")
# A 503 ("model overloaded") from Gemini clears within seconds most of the time, so a
# server-side transient error gets three tries with exponential backoff. A 429 keeps a
# single retry: every extra request spends the free-tier quota.
TRANSIENT_MAX_ATTEMPTS = 3
RATE_LIMIT_MAX_ATTEMPTS = 2
BACKOFF_BASE_SECONDS = 0.5
BACKOFF_JITTER_SECONDS = 0.25
# The player waits for the turn synchronously (room.js aborts at 45 s and the stream
# guard below at 28 s), so no retry starts once this much of the turn has gone.
RETRY_BUDGET_SECONDS = 10.0
RETRYABLE_STREAM_STATUS = {"UNAVAILABLE", "INTERNAL"}


def backoff_delay(attempt: int) -> float:
    """Exponential backoff with a little jitter, never above MAX_RETRY_DELAY_SECONDS."""
    return min(MAX_RETRY_DELAY_SECONDS, BACKOFF_BASE_SECONDS * 2 ** attempt + uniform(0, BACKOFF_JITTER_SECONDS))


def _retry_delay(error: HTTPError, attempt: int = 0) -> float | None:
    if error.code not in RETRYABLE_HTTP_STATUS:
        return None
    if error.code == 429:
        body = ""
        try:
            if error.fp is not None:
                raw = error.read(4096)
                body = raw.decode("utf-8", errors="ignore").casefold() if raw else ""
        except (OSError, ValueError):
            body = ""
        if any(marker in body for marker in PERMANENT_429_MARKERS):
            return None
    headers = getattr(error, "headers", None)
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after is not None:
        try:
            delay = float(retry_after.strip())
        except (TypeError, ValueError, AttributeError):
            return None
        if delay < 0 or delay > MAX_RETRY_DELAY_SECONDS:
            return None
        return delay
    return 1.0 if error.code == 429 else backoff_delay(attempt)


def _stream_retry_delay(meta: dict, attempt: int) -> float | None:
    """A transient error frame inside the SSE stream (Gemini sends 503 this way too)."""
    code, status = meta.get("stream_error_code"), meta.get("stream_error_status")
    if not ((code in RETRYABLE_HTTP_STATUS and code != 429) or status in RETRYABLE_STREAM_STATUS):
        return None
    hint = meta.get("stream_retry_after")
    if hint is not None:
        return hint if hint <= MAX_RETRY_DELAY_SECONDS else None
    return backoff_delay(attempt)
from urllib.request import ProxyHandler, Request, build_opener

from ollama_dm import DM_SCHEMA, PROVIDER_RETRY_LISTENER, ModelUnavailable, NoRedirect, ProviderUnavailable

PROVIDERS = {
    "gemini": ("gemini-3.5-flash-lite", "GEMINI_API_KEY"),
    "groq": ("openai/gpt-oss-20b", "GROQ_API_KEY"),
}
GEMINI_THINKING = {"gemini-3.5-flash-lite": "minimal", "gemini-3.8-flash": "low"}

def request_for(provider, model, key, messages):
    if provider == "gemini":
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": key}
        body = {
            "systemInstruction": {"parts": [{"text": messages[0]["content"]}]},
            "contents": [{"role": "user", "parts": [{"text": messages[1]["content"]}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": DM_SCHEMA,
                                 "maxOutputTokens": 600, "temperature": 0.65,
                                 "thinkingConfig": {"thinkingLevel": GEMINI_THINKING[model]}},
        }
    else:
        endpoint = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}"}
        body = {"model": model, "messages": messages, "stream": True, "max_completion_tokens": 600,
                "reasoning_effort": "low", "response_format": {"type": "json_object"}, "temperature": 0.65}
    return Request(endpoint, json.dumps(body).encode(), {
        **headers, "Content-Type": "application/json", "Accept": "text/event-stream",
    })



_SAFE_STATUS_RE = re.compile(r"^[A-Z0-9_]{1,40}$")
_RETRY_DELAY_RE = re.compile(r"^(\d+(?:\.\d+)?)s?$")


def _safe_stream_error_meta(raw_error) -> dict:
    """Extract only safe code/status/retry fields for server-side metrics."""
    if not isinstance(raw_error, dict):
        return {}
    meta = {}
    code = raw_error.get("code")
    if isinstance(code, int) and not isinstance(code, bool):
        meta["stream_error_code"] = code
    status = raw_error.get("status")
    if isinstance(status, str) and _SAFE_STATUS_RE.match(status):
        meta["stream_error_status"] = status
    retry = raw_error.get("retry_after")
    if retry is None and isinstance(raw_error.get("details"), list):
        for item in raw_error["details"]:
            if isinstance(item, dict) and "retryDelay" in item:
                retry = item.get("retryDelay")
                break
    if isinstance(retry, (int, float)) and not isinstance(retry, bool) and retry >= 0:
        meta["stream_retry_after"] = float(retry)
    elif isinstance(retry, str):
        match = _RETRY_DELAY_RE.match(retry.strip())
        if match:
            meta["stream_retry_after"] = float(match.group(1))
    return meta


def collect_stream(response, provider, started, usage=None, error_meta=None):
    chunks = []
    first = None
    finish = None
    remaining = 96_000
    while line := response.readline(32_768):
        remaining -= len(line)
        if remaining < 0 or monotonic() - started > 28:
            raise ModelUnavailable("Provider stream limit exceeded")
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            break
        data = json.loads(payload)
        if usage is not None and isinstance(data.get("usageMetadata"), dict):
            usage.update(data["usageMetadata"])
        if "error" in data:
            if error_meta is not None:
                error_meta.update(_safe_stream_error_meta(data.get("error")))
            raise ModelUnavailable("Provider stream failed")
        if provider == "groq":
            for choice in data.get("choices", []):
                part = choice.get("delta", {}).get("content")
                if isinstance(part, str):
                    chunks.append(part)
                    if first is None and part.strip():
                        first = monotonic() - started
                finish = choice.get("finish_reason") or finish
        else:
            for candidate in data.get("candidates", []):
                for part in candidate.get("content", {}).get("parts", []):
                    value = part.get("text")
                    if not part.get("thought") and isinstance(value, str):
                        chunks.append(value)
                        if first is None and value.strip():
                            first = monotonic() - started
                finish = candidate.get("finishReason") or finish
    if first is None or finish not in {"stop", "STOP"}:
        raise ModelUnavailable("Incomplete provider stream" + (" (token limit)" if finish in {"length", "MAX_TOKENS"} else ""))
    return "".join(chunks), first, monotonic() - started


def cloud_chat(provider, metrics=None, *, gemini_model=None):
    if provider == "groq":
        raise ModelUnavailable("Groq temporarily disabled after network edge rejection")
    model, env = PROVIDERS[provider]
    if gemini_model is not None:
        if provider != "gemini" or gemini_model not in GEMINI_THINKING:
            raise ModelUnavailable("Unknown Gemini DM model")
        model = gemini_model
    key = os.environ.get(env, "").strip()
    # Operator attestation. The inference API does not attest account billing status.
    if not key or os.environ.get("VAELTHAR_FREE_TIER") != provider:
        raise ModelUnavailable(f"{env} and a confirmed free account are required")
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def chat(payload):
        started = monotonic()
        usage = {} if metrics is not None else None
        attempt = 0
        while True:
            # Each attempt starts from nothing: whatever a failed attempt streamed is
            # an invalid turn and is thrown away, never stitched into the next one.
            error_meta = {}
            limit = TRANSIENT_MAX_ATTEMPTS
            status = None
            try:
                with opener.open(request_for(provider, model, key, payload["messages"]), timeout=12) as response:
                    content, first, total = collect_stream(response, provider, started, usage, error_meta=error_meta)
                break
            except HTTPError as error:
                status = error.code
                limit = RATE_LIMIT_MAX_ATTEMPTS if status == 429 else TRANSIENT_MAX_ATTEMPTS
                delay = _retry_delay(error, attempt) if attempt + 1 < limit else None
                failure = {"http_status": status}
                cause, message = error, "Cloud DM unavailable"
            except ModelUnavailable as error:
                status = error_meta.get("stream_error_code") or error_meta.get("stream_error_status")
                delay = _stream_retry_delay(error_meta, attempt) if attempt + 1 < limit else None
                failure = {"stream_failure": str(error), **error_meta}
                cause, message = error, str(error)
                if status is None:
                    # Truncated or oversized output is a model defect, not a provider
                    # outage: retrying would only double the wait.
                    if metrics is not None:
                        metrics.append({**failure, "elapsed_seconds": monotonic() - started})
                    raise
            except (URLError, OSError, HTTPException, ValueError, TypeError, AttributeError) as error:
                if metrics is not None:
                    metrics.append({"http_status": getattr(error, "code", None), "elapsed_seconds": monotonic() - started})
                raise ModelUnavailable("Cloud DM unavailable") from error
            attempt += 1
            elapsed = monotonic() - started
            if delay is not None and elapsed + delay > RETRY_BUDGET_SECONDS:
                delay = None
            if delay is None:
                if metrics is not None:
                    metrics.append({**failure, "elapsed_seconds": elapsed, "attempts": attempt,
                                    "provider_error": f"sağlayıcı hatası ({status})"})
                raise ProviderUnavailable(message, status=status, attempts=attempt) from cause
            if metrics is not None:
                metrics.append({**failure, "elapsed_seconds": elapsed, "attempt": attempt, "discarded": True,
                                "retry_in_seconds": round(delay, 2),
                                "provider_error": f"sağlayıcı hatası ({status})"})
            listener = PROVIDER_RETRY_LISTENER.get()
            if listener is not None:
                try:
                    listener(attempt + 1, limit, delay, status)
                except Exception:
                    pass  # A UI notice must never break the turn itself.
            sleep(delay)
        if metrics is not None:
            metrics.append({"first_text_seconds": first, "total_seconds": total, "raw_reply": content,
                            "usage": usage, "attempts": attempt + 1})
        return {"message": {"content": content}}
    return model, chat
