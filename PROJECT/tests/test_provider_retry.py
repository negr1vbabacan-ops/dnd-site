"""Gemini HTTP 503 inside a turn: discarded attempt, bounded backoff, "sağlayıcı hatası".

Every provider call is faked; no test sends a live request or sleeps for real.
"""

import asyncio
import base64
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError

import cloud_dm
import httpx
from cloud_dm import cloud_chat
from dm_turn import Decision
from fastapi.testclient import TestClient
from gemini_voice import GeminiVoice
from ollama_dm import PROVIDER_RETRY_LISTENER, ModelUnavailable, ProviderUnavailable

from game_store import GameStore
from room_app import PROVIDER_RETRY_AFTER_SECONDS, create_app

ENV = {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}
WAV = (Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes()
PAYLOAD = {"messages": [{"content": "s"}, {"content": "p"}]}


def ok_stream(text="Tamam."):
    data = json.dumps(
        {"candidates": [{"content": {"parts": [{"text": json.dumps({"narration": text})}]}, "finishReason": "STOP"}]}
    )
    return io.BytesIO(f"data: {data}\n".encode())


def http_503():
    return HTTPError("https://example.invalid", 503, "Service Unavailable", {}, io.BytesIO(b"{}"))


class ScriptedOpener:
    """Replays a script of responses: an exception instance is raised, a stream returned."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = 0

    def open(self, _request, timeout=12):
        self.calls += 1
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def run_chat(opener, metrics=None, listener=None):
    with (
        patch.dict(os.environ, ENV, clear=True),
        patch("cloud_dm.build_opener", return_value=opener),
        patch("cloud_dm.sleep") as sleep_mock,
        patch("cloud_dm.uniform", return_value=0.0),
    ):
        _model, chat = cloud_chat("gemini", metrics=metrics)
        token = PROVIDER_RETRY_LISTENER.set(listener)
        try:
            return chat(PAYLOAD), sleep_mock
        except ModelUnavailable as error:
            return error, sleep_mock
        finally:
            PROVIDER_RETRY_LISTENER.reset(token)


class CloudRetryTests(unittest.TestCase):
    def test_503_twice_then_success_uses_exponential_backoff_and_discards_attempts(self):
        metrics, heard = [], []
        opener = ScriptedOpener(http_503(), http_503(), ok_stream("Çan çalıyor."))
        result, sleep_mock = run_chat(opener, metrics, lambda *args: heard.append(args))
        self.assertEqual(json.loads(result["message"]["content"])["narration"], "Çan çalıyor.")
        self.assertEqual(opener.calls, 3)
        self.assertEqual([c.args[0] for c in sleep_mock.call_args_list], [0.5, 1.0])
        discarded = [m for m in metrics if m.get("discarded")]
        self.assertEqual(len(discarded), 2)
        self.assertTrue(all(m["provider_error"] == "sağlayıcı hatası (503)" for m in discarded))
        self.assertTrue(all("raw_reply" not in m for m in discarded))
        self.assertEqual(metrics[-1]["attempts"], 3)
        self.assertEqual([(a, total, status) for a, total, _delay, status in heard], [(2, 3, 503), (3, 3, 503)])

    def test_persistent_503_stops_after_three_attempts_with_provider_error(self):
        metrics = []
        opener = ScriptedOpener(http_503(), http_503(), http_503(), ok_stream())
        error, sleep_mock = run_chat(opener, metrics)
        self.assertIsInstance(error, ProviderUnavailable)
        self.assertEqual((error.status, error.attempts), (503, 3))
        self.assertEqual(opener.calls, 3)
        self.assertEqual(sleep_mock.call_count, 2)
        self.assertEqual(metrics[-1]["provider_error"], "sağlayıcı hatası (503)")
        self.assertEqual(metrics[-1]["attempts"], 3)

    def test_in_stream_unavailable_frame_is_retried_and_partial_text_is_dropped(self):
        broken = json.dumps({"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}})
        partial = json.dumps({"candidates": [{"content": {"parts": [{"text": "{\"narr"}]}}]})
        opener = ScriptedOpener(io.BytesIO(f"data: {partial}\ndata: {broken}\n".encode()), ok_stream("Temiz."))
        result, sleep_mock = run_chat(opener, [])
        self.assertEqual(json.loads(result["message"]["content"]), {"narration": "Temiz."})
        sleep_mock.assert_called_once_with(0.5)

    def test_retry_budget_prevents_an_endless_wait(self):
        opener = ScriptedOpener(http_503(), ok_stream())
        with patch("cloud_dm.monotonic", side_effect=[0.0, cloud_dm.RETRY_BUDGET_SECONDS, 99.0]):
            error, sleep_mock = run_chat(opener, [])
        self.assertIsInstance(error, ProviderUnavailable)
        self.assertEqual(opener.calls, 1)
        sleep_mock.assert_not_called()

    def test_listener_failure_never_breaks_the_turn(self):
        def broken(*_args):
            raise RuntimeError("ui gone")

        result, _ = run_chat(ScriptedOpener(http_503(), ok_stream()), None, broken)
        self.assertIn("Tamam.", result["message"]["content"])

    def test_429_keeps_its_single_retry(self):
        too_many = lambda: HTTPError("https://example.invalid", 429, "Too Many", {}, io.BytesIO(b"{}"))
        opener = ScriptedOpener(too_many(), too_many(), ok_stream())
        error, sleep_mock = run_chat(opener, [])
        self.assertIsInstance(error, ProviderUnavailable)
        self.assertEqual(opener.calls, 2)
        sleep_mock.assert_called_once_with(1.0)


class RoomProviderErrorTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "room.sqlite"

    def test_room_reports_turkish_wait_and_resumes_with_the_same_key(self):
        outcomes = iter(["503", "ok"])

        def decide(_turn):
            listener = PROVIDER_RETRY_LISTENER.get()
            self.assertIsNotNone(listener)  # the room installs it for every DM decision
            if next(outcomes) == "503":
                listener(2, 3, 0.5, 503)
                raise ProviderUnavailable("RAW Gemini 503 body", status=503, attempts=3)
            return Decision("Çanın sesi vadide yankılanıyor.")

        app = create_app(GameStore(self.path), {"onur": "lead", "guest": "peer"}, decide=decide)
        with (
            TestClient(app, base_url="http://localhost") as client,
            self.assertLogs("vaelthar.room", level="WARNING") as logs,
        ):
            client.post("/api/join", json={"code": "lead"}).raise_for_status()
            body = {"text": "Çanı çalıyorum.", "request_key": "provider-503"}
            failed = client.post("/api/scenes/alley/table", json=body)
            self.assertEqual(failed.status_code, 503)
            self.assertEqual(failed.headers["retry-after"], str(PROVIDER_RETRY_AFTER_SECONDS))
            self.assertIn("DM'in cevabı gecikti", failed.json()["detail"])
            self.assertIn("yeniden denenecek", failed.json()["detail"])
            self.assertNotIn("RAW", failed.text)
            pending = client.get("/api/state").json()["scenes"][0]
            self.assertEqual(len(pending["messages"]), 1)  # the invalid turn left nothing behind
            self.assertEqual(pending["events"], [])
            again = client.post("/api/scenes/alley/table", json=body)
            self.assertEqual(again.status_code, 200)
            scene = client.get("/api/state").json()["scenes"][0]
            self.assertEqual(scene["messages"][-1]["text"], "Çanın sesi vadide yankılanıyor.")
            self.assertEqual(len(scene["messages"]), 2)
        self.assertIn("sağlayıcı hatası status=503 attempts=3", logs.output[0])
        self.assertIsNone(PROVIDER_RETRY_LISTENER.get())


class GeminiVoiceRetryTests(unittest.TestCase):
    CONFIG = {"GEMINI_API_KEY": "fixture", "VAELTHAR_CHARON": "yes", "VAELTHAR_FREE_TIER": "gemini"}

    @staticmethod
    def response(status, body=None):
        return httpx.Response(status, json=body or {}, request=httpx.Request("POST", "https://test.invalid"))

    def test_fast_503_is_retried_once_then_audio_plays(self):
        audio = {"outputs": [{"mime_type": "audio/wav", "data": base64.b64encode(WAV).decode()}]}
        post = AsyncMock(side_effect=[self.response(503), self.response(200, audio)])
        with (
            patch.dict(os.environ, self.CONFIG, clear=True),
            patch.object(httpx.AsyncClient, "post", post),
            patch("gemini_voice.sleep", AsyncMock()) as pause,
        ):
            result = asyncio.run(GeminiVoice().synthesize((("dm", "Selam.", ""),)))
        self.assertEqual(result, WAV)
        self.assertEqual(post.await_count, 2)
        pause.assert_awaited_once()

    def test_second_503_falls_through_to_cooldown(self):
        post = AsyncMock(side_effect=[self.response(503), self.response(503), self.response(200)])
        voice = GeminiVoice()
        with (
            patch.dict(os.environ, self.CONFIG, clear=True),
            patch.object(httpx.AsyncClient, "post", post),
            patch("gemini_voice.sleep", AsyncMock()),
        ):
            self.assertIsNone(asyncio.run(voice.synthesize((("dm", "Selam.", ""),))))
        self.assertEqual(post.await_count, 2)
        self.assertGreater(voice.retry_after, 0)


if __name__ == "__main__":
    unittest.main()
