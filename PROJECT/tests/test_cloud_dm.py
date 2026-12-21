import io
import json
import os
import unittest
from time import monotonic
from unittest.mock import patch

from cloud_dm import cloud_chat, collect_stream, request_for
from ollama_dm import ModelUnavailable


class CloudDMTests(unittest.TestCase):
    def test_confirmation_and_key_required(self):
        for values in ({}, {"GROQ_API_KEY": "placeholder"}, {"VAELTHAR_FREE_TIER": "groq"}):
            with patch.dict(os.environ, values, clear=True), self.assertRaises(ModelUnavailable):
                cloud_chat("groq")

    def test_stream_skips_reasoning_and_collects_visible_text(self):
        fixture = io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning":"hidden"},"finish_reason":null}]}\n'
            b'data: {"choices":[{"delta":{"content":"abc"},"finish_reason":null}]}\n'
            b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n'
        )
        output, first, total = collect_stream(fixture, "groq", monotonic())
        self.assertEqual(output, "abc")
        self.assertLessEqual(first, total)

    def test_truncated_result_cannot_be_committed(self):
        stream = io.BytesIO(
            b'data: {"candidates":[{"content":{"parts":[{"text":"partial"}]},"finishReason":"MAX_TOKENS"}]}\n'
        )
        with self.assertRaises(ModelUnavailable):
            collect_stream(stream, "gemini", monotonic())

    def test_key_is_a_header(self):
        request = request_for(
            "gemini", "gemini-3.5-flash-lite", "placeholder", [{"content": "system"}, {"content": "player"}]
        )
        self.assertNotIn("placeholder", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "placeholder")

    def test_flash_38_uses_supported_low_thinking(self):
        model = "gemini-3.8-flash"
        req = request_for("gemini", model, "test-key", [{"content": "s"}, {"content": "p"}])
        self.assertIn(model, req.full_url)
        self.assertEqual(json.loads(req.data)["generationConfig"]["thinkingConfig"]["thinkingLevel"], "low")

    def test_retries_once_on_transient_503_before_succeeding(self):
        from urllib.error import HTTPError

        attempts = []
        sse_payload = json.dumps(
            {
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"narration": "Tamam."})}]}, "finishReason": "STOP"}
                ]
            }
        )
        stream = io.BytesIO(f"data: {sse_payload}\n".encode())

        class FakeOpener:
            def open(self, _req, timeout=12):
                attempts.append(timeout)
                if len(attempts) == 1:
                    raise HTTPError("https://example.invalid", 503, "Service Unavailable", None, None)
                return stream

        metrics = []
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini", metrics=metrics)
            out = chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(len(attempts), 2)
        sleep_mock.assert_called_once()
        self.assertIn("Tamam.", out["message"]["content"])

    def test_does_not_retry_non_transient_401(self):
        from urllib.error import HTTPError

        attempts = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                attempts.append(timeout)
                raise HTTPError("https://example.invalid", 401, "Unauthorized", None, None)

        metrics = []
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini", metrics=metrics)
            with self.assertRaises(ModelUnavailable):
                chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(len(attempts), 1)
        sleep_mock.assert_not_called()
        self.assertEqual(metrics[-1]["http_status"], 401)

    def _sse_ok_stream(self):
        sse_payload = json.dumps(
            {
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"narration": "Tamam."})}]}, "finishReason": "STOP"}
                ]
            }
        )
        return io.BytesIO(f"data: {sse_payload}\n".encode())

    def test_429_respects_retry_after_header(self):
        from urllib.error import HTTPError

        attempts = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                attempts.append(timeout)
                if len(attempts) == 1:
                    raise HTTPError(
                        "https://example.invalid",
                        429,
                        "Too Many Requests",
                        {"Retry-After": "1.5"},
                        io.BytesIO(b'{"error":{"message":"Slow down"}}'),
                    )
                return self._stream

        opener = FakeOpener()
        opener._stream = self._sse_ok_stream()

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=opener),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini")
            out = chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(len(attempts), 2)
        sleep_mock.assert_called_once_with(1.5)
        self.assertIn("Tamam.", out["message"]["content"])

    def test_429_without_retry_after_uses_bounded_backoff(self):
        from urllib.error import HTTPError

        attempts = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                attempts.append(timeout)
                if len(attempts) == 1:
                    raise HTTPError(
                        "https://example.invalid",
                        429,
                        "Too Many Requests",
                        {},
                        io.BytesIO(b'{"error":{"message":"Temporary burst"}}'),
                    )
                return self._stream

        opener = FakeOpener()
        opener._stream = self._sse_ok_stream()

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=opener),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini")
            chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(len(attempts), 2)
        sleep_mock.assert_called_once_with(1.0)

    def test_429_with_excessive_retry_after_does_not_retry(self):
        from urllib.error import HTTPError

        attempts = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                attempts.append(timeout)
                raise HTTPError(
                    "https://example.invalid",
                    429,
                    "Too Many Requests",
                    {"Retry-After": "30"},
                    io.BytesIO(b'{"error":{"message":"Try later"}}'),
                )

        metrics = []
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini", metrics=metrics)
            with self.assertRaises(ModelUnavailable):
                chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(len(attempts), 1)
        sleep_mock.assert_not_called()
        self.assertEqual(metrics[-1]["http_status"], 429)

    def test_429_with_quota_exhaustion_does_not_retry(self):
        from urllib.error import HTTPError

        attempts = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                attempts.append(timeout)
                raise HTTPError(
                    "https://example.invalid",
                    429,
                    "Too Many Requests",
                    {"Retry-After": "1"},
                    io.BytesIO(b'{"error":{"message":"Quota exceeded for GenerateRequestsPerDay"}}'),
                )

        metrics = []
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini", metrics=metrics)
            with self.assertRaises(ModelUnavailable):
                chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(len(attempts), 1)
        sleep_mock.assert_not_called()
        self.assertEqual(metrics[-1]["http_status"], 429)

    def test_stream_error_records_safe_code_status_and_retry_in_metrics(self):
        payload = json.dumps(
            {
                "error": {
                    "code": 503,
                    "status": "UNAVAILABLE",
                    "message": "Upstream overloaded",
                    "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "2.5s"}],
                }
            }
        )
        metrics = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                return io.BytesIO(f"data: {payload}\n".encode())

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
            patch("cloud_dm.sleep") as sleep_mock,
        ):
            _model, chat = cloud_chat("gemini", metrics=metrics)
            with self.assertRaises(ModelUnavailable) as ctx:
                chat({"messages": [{"content": "s"}, {"content": "p"}]})
        self.assertEqual(str(ctx.exception), "Provider stream failed")
        # The in-stream 503 is retried with the provider's own delay hint.
        self.assertEqual([call.args[0] for call in sleep_mock.call_args_list], [2.5, 2.5])
        self.assertEqual(metrics[-1]["stream_error_code"], 503)
        self.assertEqual(metrics[-1]["stream_error_status"], "UNAVAILABLE")
        self.assertEqual(metrics[-1]["stream_retry_after"], 2.5)
        self.assertNotIn("Upstream overloaded", str(metrics[-1]))

    def test_stream_error_handles_missing_fields_safely(self):
        for raw_error in ({}, "opaque error", None):
            payload = json.dumps({"error": raw_error})
            stream = io.BytesIO(f"data: {payload}\n".encode())
            metrics = []

            class FakeOpener:
                def open(self, _req, timeout=12):
                    return stream

            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
                patch("cloud_dm.build_opener", return_value=FakeOpener()),
            ):
                _model, chat = cloud_chat("gemini", metrics=metrics)
                with self.assertRaises(ModelUnavailable) as ctx:
                    chat({"messages": [{"content": "s"}, {"content": "p"}]})
            self.assertEqual(str(ctx.exception), "Provider stream failed")
            self.assertEqual(metrics[-1]["stream_failure"], "Provider stream failed")
            self.assertNotIn("stream_error_code", metrics[-1])
            self.assertNotIn("stream_error_status", metrics[-1])
            self.assertNotIn("stream_retry_after", metrics[-1])

    def test_stream_error_drops_sensitive_message_and_unsafe_status(self):
        secret_key = "SUPER_SECRET_API_KEY_123"
        lore = "Vael-Keth gizli DM promptu"
        payload = json.dumps(
            {
                "error": {
                    "code": True,
                    "status": f"BAD {secret_key}",
                    "message": f"{secret_key} {lore}",
                    "retry_after": "invalid",
                }
            }
        )
        stream = io.BytesIO(f"data: {payload}\n".encode())
        metrics = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                return stream

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": secret_key, "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
        ):
            _model, chat = cloud_chat("gemini", metrics=metrics)
            with self.assertRaises(ModelUnavailable) as ctx:
                chat({"messages": [{"content": "s"}, {"content": "p"}]})
        rendered = json.dumps(metrics[-1], ensure_ascii=False)
        self.assertEqual(str(ctx.exception), "Provider stream failed")
        self.assertNotIn(secret_key, rendered)
        self.assertNotIn(lore, rendered)
        self.assertNotIn("stream_error_code", metrics[-1])
        self.assertNotIn("stream_error_status", metrics[-1])
        self.assertNotIn("stream_retry_after", metrics[-1])
