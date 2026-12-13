"""Offline AG005 failure, recovery and cache contracts. No live provider requests."""
import asyncio
import base64
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch
import wave

import httpx
from fastapi.testclient import TestClient

from dm_turn import Decision
from game_store import GameStore
from gemini_voice import GeminiVoice
from room_app import create_app
from voice_output import playable_wav

WAV = (Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes()
DM = (("dm", "Yağmur yağıyor."),)
CONFIG = {"GEMINI_API_KEY": "fixture", "VAELTHAR_CHARON": "yes", "VAELTHAR_FREE_TIER": "gemini"}


def response(data):
    return httpx.Response(200, request=httpx.Request("POST", "https://test.invalid"),
                          json={"steps": [{"type": "model_output", "content": [
                              {"type": "audio", "mime_type": "audio/wav", "data": data}]}]})


class VoiceProviderTests(unittest.IsolatedAsyncioTestCase):
    def test_decodable_pcm_only(self):
        self.assertTrue(playable_wav(WAV))
        silent = io.BytesIO()
        with wave.open(silent, "wb") as file:
            file.setparams((1, 2, 24000, 0, "NONE", "NONE"))
            file.writeframes(bytes(4800))
        for bad in (b"", b"RIFF" + bytes(4) + b"WAVE", WAV[:-2], silent.getvalue()):
            self.assertFalse(playable_wav(bad))

    async def test_no_unconfirmed_calls_or_npc_reassignment(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(httpx.AsyncClient, "post") as post:
            voice = GeminiVoice()
            self.assertIsNone(await voice.synthesize(DM))
            os.environ.update(CONFIG, VAELTHAR_FREE_TIER="")
            self.assertIsNone(await voice.synthesize(DM))
            os.environ.update(CONFIG)
            self.assertIsNone(await voice.synthesize((("guard_selma", "Dur."),)))
            post.assert_not_called()

    async def test_timeout_quota_and_malformed_audio_back_off(self):
        for failure in (TimeoutError(), httpx.Response(429, request=httpx.Request("POST", "https://test.invalid")),
                        response("%%%"), response(base64.b64encode(WAV[:12]).decode())):
            with self.subTest(failure=type(failure)), patch.dict(os.environ, CONFIG), patch.object(
                    httpx.AsyncClient, "post", AsyncMock(side_effect=[failure])) as post:
                voice = GeminiVoice()
                self.assertIsNone(await voice.synthesize(DM))
                self.assertIsNone(await voice.synthesize(DM))
                post.assert_awaited_once()

    async def test_charon_payload_and_decoded_response(self):
        with patch.dict(os.environ, CONFIG), patch.object(httpx.AsyncClient, "post",
                AsyncMock(return_value=response(base64.b64encode(WAV).decode()))) as post:
            self.assertEqual(await GeminiVoice().synthesize(DM), WAV)
            body = post.await_args.kwargs["json"]
            self.assertEqual(body["model"], "gemini-3.8-flash-lite-tts")
            self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Charon"}])

    async def test_inflight_shared_and_cached_across_listeners(self):
        async def slow(*args):
            await asyncio.sleep(0.05)
            return WAV

        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            app = create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"},
                             decide=lambda turn: Decision("Yağmur yağıyor."))
            async with (httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as a,
                        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as b):
                for client, code in ((a, "lead"), (b, "side")):
                    (await client.post("/api/join", json={"code": code})).raise_for_status()
                base = "/api/scenes/alley"
                (await a.post(base + "/table", json={"text": "Hava nasıl?", "request_key": "t"})).raise_for_status()
                msg = (await a.get("/api/state")).json()["scenes"][0]["messages"][-1]["id"]
                url = f"{base}/narration/{msg}.wav"
                with patch("room_app.speak_turkish", side_effect=slow) as synth:
                    results = await asyncio.wait_for(asyncio.gather(a.get(url), b.get(url)), timeout=3)
                    self.assertTrue(all(r.status_code == 200 and r.content == WAV for r in results))
                    self.assertEqual((await a.get(url)).content, WAV)
                    synth.assert_awaited_once()


class VoiceRecoveryTests(unittest.TestCase):
    def test_failure_is_not_cached_and_next_request_recovers(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, CONFIG, clear=True):
            app = create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"},
                             decide=lambda turn: Decision("Yağmur yağıyor."))
            with TestClient(app, base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                base = "/api/scenes/alley"
                client.post(base + "/table", json={"text": "Hava nasıl?", "request_key": "t"}).raise_for_status()
                msg = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
                url = f"{base}/narration/{msg}.wav"
                with (patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=TimeoutError())) as post,
                      patch("fish_voice.FishVoice.synthesize", return_value=None) as fish,
                      patch("room_app.speak_turkish", side_effect=[b"", OSError("WinRT"), TimeoutError(), WAV]) as local):
                    for _ in range(3):
                        self.assertEqual(client.get(url).status_code, 503)
                    result = client.get(url)
                    self.assertEqual(result.headers["x-voice-provider"], "local")
                    self.assertEqual(result.content, WAV)
                    self.assertEqual(client.get(url).content, WAV)
                    self.assertEqual(local.await_count, 4)
                    self.assertEqual(fish.await_count, 4)
                    post.assert_awaited_once()
