"""TTS fallback chain: Gemini -> Fish Audio -> local Windows voice.

The chain used to fall straight through to the local voice because Fish was silently
disabled by a configuration flag, cancelled by a 1.3 s timeout and rejected by the
WAV validator (Fish streams a placeholder chunk size). These tests pin the order and
the measured Fish behaviour without any live request.
"""

import json
import os
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import AsyncMock, patch

import fish_voice
import httpx
from dm_turn import Decision
from fastapi.testclient import TestClient
from fish_voice import FishVoice
from voice_output import playable_wav, trim_silence, voice_presets

from game_store import GameStore
from room_app import create_app

WAV = trim_silence((Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes())  # served clips are trimmed
CONFIG = {"GEMINI_API_KEY": "fixture", "VAELTHAR_CHARON": "yes", "VAELTHAR_FREE_TIER": "gemini"}
FISH = {"FISH_AUDIO_API_KEY": "fixture"}


def streamed(wav: bytes) -> bytes:
    """The same clip with the placeholder sizes the live provider streams."""
    body = bytearray(wav)
    body[4:8] = b"\x24\xff\xff\xff"
    start = body.index(b"data") + 4
    body[start : start + 4] = b"\x00\xff\xff\xff"
    return bytes(body)


PLACEHOLDER = streamed(WAV)


class Narration:
    """A decide fixture that narrates a different sentence every turn."""

    def __init__(self):
        self.count = 0

    def __call__(self, turn):
        self.count += 1
        return Decision(f"Karanlık geçitte {self.count}. fener titriyor.")


def open_room(tmp, client):
    client.post("/api/join", json={"code": "lead"}).raise_for_status()


def narration_url(client, text):
    client.post("/api/scenes/alley/table", json={"text": text, "request_key": text}).raise_for_status()
    message = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
    return f"/api/scenes/alley/narration/{message}.wav"


class FallbackChainTests(unittest.TestCase):
    def test_gemini_quota_falls_to_fish_and_never_to_the_local_voice(self):
        quota = httpx.HTTPStatusError(
            "quota",
            request=httpx.Request("POST", "https://test.invalid"),
            response=httpx.Response(429, request=httpx.Request("POST", "https://test.invalid")),
        )
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {**CONFIG, **FISH}, clear=True):
            app = create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=Narration())
            with TestClient(app, base_url="http://localhost") as client:
                open_room(tmp, client)
                first = narration_url(client, "İlk bakış.")
                second = narration_url(client, "İkinci bakış.")
                with (
                    patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=quota)) as gemini,
                    patch("gemini_voice.GeminiVoice.stream", AsyncMock(return_value=False)),
                    patch("fish_voice.FishVoice.stream", AsyncMock(return_value=False)),
                    patch("fish_voice.FishVoice.synthesize", AsyncMock(return_value=WAV)) as fish,
                    patch("room_app.speak_turkish", AsyncMock(return_value=WAV)) as local,
                ):
                    self.assertEqual(client.get(first).status_code, 200)
                    one = client.get(first)
                    self.assertEqual(one.headers["x-voice-provider"], "fish")
                    self.assertEqual(one.content, WAV)
                    # The 429 cooldown suppresses Gemini only. Fish keeps working,
                    # which is exactly what the table needs after three clips a minute.
                    two = client.get(second)
                    self.assertEqual(two.status_code, 200)
                    self.assertEqual(two.headers["x-voice-provider"], "fish")
                    self.assertEqual(two.content, WAV)
                    self.assertEqual(gemini.await_count, 1)
                    self.assertEqual(fish.await_count, 2)
                    local.assert_not_awaited()

    def test_the_private_scene_also_uses_the_cloud_narrator(self):
        # The chain was gated on scene_id == "alley", so "ÖZEL SAHNE · YALNIZ SEN" skipped
        # Gemini and Fish and spoke with the local Windows voice (Microsoft Tolga).
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {**CONFIG, **FISH}, clear=True):
            app = create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=Narration())
            with TestClient(app, base_url="http://localhost") as client:
                open_room(tmp, client)
                client.post(
                    "/api/scenes/secret/table",
                    json={
                        "text": "beni duyuyorsan merhaba de",
                        "spoken": True,
                        "request_key": "secret-1",
                    },
                ).raise_for_status()
                scene = next(item for item in client.get("/api/state").json()["scenes"] if item["id"] == "secret")
                url = f"/api/scenes/secret/narration/{scene['messages'][-1]['id']}.wav"
                with (
                    patch("gemini_voice.GeminiVoice.stream", AsyncMock(return_value=False)),
                    patch("fish_voice.FishVoice.stream", AsyncMock(return_value=False)),
                    patch("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=WAV)) as gemini,
                    patch("fish_voice.FishVoice.synthesize", AsyncMock(return_value=None)) as fish,
                    patch("room_app.speak_turkish", AsyncMock(return_value=WAV)) as local,
                ):
                    result = client.get(url)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.headers["x-voice-provider"], "charon")
                    self.assertEqual(gemini.await_count, 1)
                    fish.assert_not_awaited()
                    local.assert_not_awaited()

    def test_local_voice_stays_the_last_resort(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, CONFIG, clear=True):
            app = create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=Narration())
            with TestClient(app, base_url="http://localhost") as client:
                open_room(tmp, client)
                url = narration_url(client, "Bakış.")
                with (
                    patch("gemini_voice.GeminiVoice.stream", AsyncMock(return_value=False)),
                    patch("fish_voice.FishVoice.stream", AsyncMock(return_value=False)),
                    patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=TimeoutError())),
                    patch("fish_voice.FishVoice.synthesize", AsyncMock(return_value=None)) as fish,
                    patch("room_app.speak_turkish", AsyncMock(return_value=WAV)) as local,
                ):
                    result = client.get(url)
                    self.assertEqual(result.headers["x-voice-provider"], "local")
                    self.assertEqual(result.content, WAV)
                    self.assertEqual(fish.await_count, 1)
                    self.assertEqual(local.await_count, 1)


class FishCooldownTests(unittest.IsolatedAsyncioTestCase):
    """A timeout says nothing about the account, so it must not mute Fish for minutes."""

    async def pause_after(self, error):
        voice = FishVoice()
        with (
            patch.dict(os.environ, FISH, clear=True),
            patch("fish_voice.datetime") as now,
            patch.object(FishVoice, "_request", AsyncMock(side_effect=error)),
        ):
            now.now.return_value = datetime(2026, 12, 14, tzinfo=UTC)
            started = monotonic()
            self.assertIsNone(await voice.synthesize((("dm", "Su yükseliyor."),)))
        return voice.retry_after - started

    async def test_a_timeout_only_pauses_for_a_moment(self):
        pause = await self.pause_after(TimeoutError())
        self.assertGreater(pause, 0)
        self.assertLessEqual(pause, fish_voice.TRANSIENT_COOLDOWN + 0.5)

    async def test_a_server_error_is_transient_too(self):
        error = httpx.HTTPStatusError(
            "boom",
            request=httpx.Request("POST", "https://test.invalid"),
            response=httpx.Response(503, request=httpx.Request("POST", "https://test.invalid")),
        )
        pause = await self.pause_after(error)
        self.assertLessEqual(pause, fish_voice.TRANSIENT_COOLDOWN + 0.5)

    async def test_a_quota_answer_pauses_for_the_quota_window(self):
        error = httpx.HTTPStatusError(
            "quota",
            request=httpx.Request("POST", "https://test.invalid"),
            response=httpx.Response(429, request=httpx.Request("POST", "https://test.invalid")),
        )
        pause = await self.pause_after(error)
        self.assertGreaterEqual(pause, fish_voice.QUOTA_COOLDOWN - 0.5)

    async def test_a_voice_removed_by_its_owner_does_not_mute_the_service(self):
        voice = fish_voice.FishVoice()
        line = (("guard_selma", "Dur."),)
        with (
            patch.dict("os.environ", {"FISH_AUDIO_API_KEY": "fixture"}, clear=True),
            patch("fish_voice.datetime") as clock,
        ):
            clock.now.return_value = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
            _, body = voice._request_for(line)
            request = httpx.Request("POST", "https://test.invalid")
            voice._failed(
                httpx.HTTPStatusError("x", request=request, response=httpx.Response(404, request=request)), body
            )
            again = voice._request_for(line)
        self.assertIsNotNone(again)
        self.assertNotEqual(again[1]["reference_id"], body["reference_id"])

    async def test_a_rejected_request_keeps_the_long_pause(self):
        error = httpx.HTTPStatusError(
            "bad",
            request=httpx.Request("POST", "https://test.invalid"),
            response=httpx.Response(400, request=httpx.Request("POST", "https://test.invalid")),
        )
        pause = await self.pause_after(error)
        self.assertGreaterEqual(pause, fish_voice.FAILURE_COOLDOWN - 0.5)


class FishAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_key_alone_enables_the_free_model(self):
        seen = []

        def handle(request):
            seen.append(request)
            return httpx.Response(200, content=PLACEHOLDER)

        actual = httpx.AsyncClient

        def client(**kwargs):
            return actual(transport=httpx.MockTransport(handle), **kwargs)

        with (
            patch.dict(os.environ, FISH, clear=True),
            patch("fish_voice.datetime") as now,
            patch("fish_voice.httpx.AsyncClient", side_effect=client),
        ):
            now.now.return_value = datetime(2026, 12, 14, tzinfo=UTC)
            audio = await FishVoice().synthesize((("dm", "Su yükseliyor."),))
        self.assertTrue(audio and audio.startswith(b"RIFF"))
        self.assertEqual(seen[0].headers["model"], "s3-pro-free")
        body = json.loads(seen[0].content)
        # The preset ref is sent as one reference id, not as a list.
        self.assertEqual(body["reference_id"], voice_presets()["dm"]["fish_voice"].rsplit("/", 1)[-1])
        self.assertEqual(body["language"], "tr")

    async def test_streamed_placeholder_header_is_repaired(self):
        # Measured on the live provider: `data` says 0xFFFFFF and the frame count is
        # 2147483520, so the raw body is correctly rejected until the sizes are fixed.
        self.assertFalse(playable_wav(PLACEHOLDER))
        actual = httpx.AsyncClient

        def client(**kwargs):
            return actual(
                transport=httpx.MockTransport(lambda request: httpx.Response(200, content=PLACEHOLDER)), **kwargs
            )

        with (
            patch.dict(os.environ, FISH, clear=True),
            patch("fish_voice.datetime") as now,
            patch("fish_voice.httpx.AsyncClient", side_effect=client),
        ):
            now.now.return_value = datetime(2026, 12, 14, tzinfo=UTC)
            audio = await FishVoice().synthesize((("dm", "Su yükseliyor."),))
        self.assertTrue(playable_wav(audio))
        self.assertEqual(len(audio), len(PLACEHOLDER))

    async def test_a_stale_reference_still_speaks_with_the_default_voice(self):
        seen = []

        def handle(request):
            seen.append(request)
            return httpx.Response(200, content=PLACEHOLDER)

        actual = httpx.AsyncClient

        def client(**kwargs):
            return actual(transport=httpx.MockTransport(handle), **kwargs)

        with (
            patch.dict(os.environ, {**FISH, "FISH_AUDIO_VOICE_IDS": json.dumps({"dm": "not-a-model-id"})}, clear=True),
            patch("fish_voice.datetime") as now,
            patch("fish_voice.httpx.AsyncClient", side_effect=client),
        ):
            now.now.return_value = datetime(2026, 12, 14, tzinfo=UTC)
            audio = await FishVoice().synthesize((("dm", "Su yükseliyor."),))
        self.assertTrue(playable_wav(audio))
        self.assertNotIn("reference_id", json.loads(seen[0].content))
