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
        stream = io.BytesIO(b'data: {"candidates":[{"content":{"parts":[{"text":"partial"}]},"finishReason":"MAX_TOKENS"}]}\n')
        with self.assertRaises(ModelUnavailable):
            collect_stream(stream, "gemini", monotonic())

    def test_key_is_a_header(self):
        request = request_for("gemini", "gemini-3.5-flash-lite", "placeholder",
                              [{"content": "system"}, {"content": "player"}])
        self.assertNotIn("placeholder", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "placeholder")

    def test_flash_38_uses_supported_low_thinking(self):
        model = "gemini-3.8-flash"
        req = request_for("gemini", model, "test-key", [{"content": "s"}, {"content": "p"}])
        self.assertIn(model, req.full_url)
        self.assertEqual(json.loads(req.data)["generationConfig"]["thinkingConfig"]["thinkingLevel"], "low")
