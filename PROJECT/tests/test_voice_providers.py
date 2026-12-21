"""Offline AG005 failure, recovery and cache contracts. No live provider requests."""

import asyncio
import base64
import io
import os
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import httpx
from dm_turn import Decision
from fastapi.testclient import TestClient
from gemini_voice import GeminiVoice
from voice_output import gemini_voice_choices, gemini_voice_name, playable_wav, trim_silence

from game_store import GameStore
from room_app import create_app

# The room trims TTS padding before serving, so the expected clip is the trimmed sample.
WAV = trim_silence((Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes())
DM = (("dm", "Yağmur yağıyor."),)
CONFIG = {"GEMINI_API_KEY": "fixture", "VAELTHAR_CHARON": "yes", "VAELTHAR_FREE_TIER": "gemini"}


def response(data):
    return httpx.Response(
        200,
        request=httpx.Request("POST", "https://test.invalid"),
        json={
            "steps": [{"type": "model_output", "content": [{"type": "audio", "mime_type": "audio/wav", "data": data}]}]
        },
    )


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
            self.assertIsNone(await voice.synthesize((("opponent_bandit", "Dur."),)))
            post.assert_not_called()

    async def test_timeout_quota_and_malformed_audio_back_off(self):
        for failure in (
            TimeoutError(),
            httpx.Response(429, request=httpx.Request("POST", "https://test.invalid")),
            response("%%%"),
            response(base64.b64encode(WAV[:12]).decode()),
        ):
            with (
                self.subTest(failure=type(failure)),
                patch.dict(os.environ, CONFIG),
                patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=[failure])) as post,
            ):
                voice = GeminiVoice()
                self.assertIsNone(await voice.synthesize(DM))
                self.assertIsNone(await voice.synthesize(DM))
                post.assert_awaited_once()

    async def test_charon_payload_and_decoded_response(self):
        with (
            patch.dict(os.environ, CONFIG),
            patch.object(
                httpx.AsyncClient, "post", AsyncMock(return_value=response(base64.b64encode(WAV).decode()))
            ) as post,
        ):
            self.assertEqual(await GeminiVoice().synthesize(DM), WAV)
            body = post.await_args.kwargs["json"]
            self.assertEqual(body["model"], "gemini-3.8-flash-lite-tts")
            self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Charon"}])

    async def test_charon_is_on_without_the_old_opt_in_flag(self):
        env = {"GEMINI_API_KEY": "fixture", "VAELTHAR_FREE_TIER": "gemini"}
        with (
            patch.dict(os.environ, env),
            patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=response(base64.b64encode(WAV).decode()))),
        ):
            os.environ.pop("VAELTHAR_CHARON", None)
            voice = GeminiVoice()
            self.assertTrue(voice.status()["available"])
            self.assertEqual(await voice.synthesize(DM), WAV)
        with patch.dict(os.environ, {**env, "VAELTHAR_CHARON": "no"}):
            voice = GeminiVoice()
            self.assertFalse(voice.status()["available"])
            self.assertIn("VAELTHAR_CHARON", voice.status()["reason"])
            self.assertIsNone(await voice.synthesize(DM))
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertIn("GEMINI_API_KEY", GeminiVoice().status()["reason"])

    def test_narrator_names_resolve_to_supported_voices(self):
        # Gemini TTS rejects "Brian" with 400, so the selector offers catalog voices
        # only and the old saved value survives as an alias instead of erroring.
        self.assertEqual([item["name"] for item in gemini_voice_choices()], ["Charon", "Algenib"])
        for requested, expected in (
            ("Algenib", "Algenib"),
            ("algenib", "Algenib"),
            ("brian", "Algenib"),
            (" BRIAN ", "Algenib"),
            ("Charon", "Charon"),
            ("unknown", "Charon"),
            (None, "Charon"),
        ):
            with self.subTest(requested=requested):
                self.assertEqual(gemini_voice_name(requested), expected)

    async def test_selected_narrator_reaches_the_payload(self):
        with (
            patch.dict(os.environ, CONFIG),
            patch.object(
                httpx.AsyncClient, "post", AsyncMock(return_value=response(base64.b64encode(WAV).decode()))
            ) as post,
        ):
            self.assertEqual(await GeminiVoice().synthesize(DM, "Algenib"), WAV)
            body = post.await_args.kwargs["json"]
            self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Algenib"}])

    async def test_environment_narrator_is_the_fallback(self):
        with (
            patch.dict(os.environ, {**CONFIG, "VAELTHAR_GEMINI_VOICE": "algenib"}),
            patch.object(
                httpx.AsyncClient, "post", AsyncMock(return_value=response(base64.b64encode(WAV).decode()))
            ) as post,
        ):
            self.assertEqual(await GeminiVoice().synthesize(DM), WAV)
            body = post.await_args.kwargs["json"]
            self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Algenib"}])

    async def test_inflight_shared_and_cached_across_listeners(self):
        async def slow(*args):
            await asyncio.sleep(0.05)
            return WAV

        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            app = create_app(
                GameStore(Path(tmp) / "room.db"),
                {"onur": "lead", "guest": "side"},
                decide=lambda turn: Decision("Yağmur yağıyor."),
            )
            async with (
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as a,
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as b,
            ):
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
            app = create_app(
                GameStore(Path(tmp) / "room.db"),
                {"onur": "lead", "guest": "side"},
                decide=lambda turn: Decision("Yağmur yağıyor."),
            )
            with TestClient(app, base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                base = "/api/scenes/alley"
                client.post(base + "/table", json={"text": "Hava nasıl?", "request_key": "t"}).raise_for_status()
                msg = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
                url = f"{base}/narration/{msg}.wav"
                with (
                    patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=TimeoutError())) as post,
                    patch("fish_voice.FishVoice.synthesize", return_value=None) as fish,
                    patch("room_app.speak_turkish", side_effect=[b"", OSError("WinRT"), TimeoutError(), WAV]) as local,
                ):
                    for _ in range(3):
                        self.assertEqual(client.get(url).status_code, 503)
                    result = client.get(url)
                    self.assertEqual(result.headers["x-voice-provider"], "local")
                    self.assertEqual(result.content, WAV)
                    self.assertEqual(client.get(url).content, WAV)
                    self.assertEqual(local.await_count, 4)
                    self.assertEqual(fish.await_count, 4)
                    post.assert_awaited_once()


class NarratorChoiceTests(unittest.TestCase):
    def room(self, tmp):
        return create_app(
            GameStore(Path(tmp) / "room.db"),
            {"onur": "lead", "guest": "side"},
            decide=lambda turn: Decision("Yağmur yağıyor."),
        )

    def test_the_table_can_switch_between_supported_narrators(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                self.assertEqual(client.get("/api/voice/narrator").json()["name"], "Charon")
                switched = client.post("/api/voice/narrator", json={"name": "algenib"})
                self.assertEqual(switched.json()["name"], "Algenib")
                self.assertEqual([item["name"] for item in switched.json()["choices"]], ["Charon", "Algenib"])
                self.assertEqual(client.get("/api/voice/narrator").json()["name"], "Algenib")
                self.assertEqual(client.post("/api/voice/narrator", json={"name": "unknown"}).json()["name"], "Charon")
                self.assertEqual(client.post("/api/voice/narrator", json={"name": ""}).status_code, 422)

    def test_the_endpoint_requires_a_seat(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                self.assertEqual(client.get("/api/voice/narrator").status_code, 401)
                self.assertEqual(client.post("/api/voice/narrator", json={"name": "algenib"}).status_code, 401)


class UserVoiceBindingTests(unittest.TestCase):
    """20.12: kullanıcının Fish Audio'da seçtiği sesler. Ses dosyaları depoya girmez,
    yalnız kamusal model kimlikleri: DM anlatıcısı Charon, Darius Brian."""

    def test_dm_is_charon_and_darius_is_brian(self):
        from voice_output import profile

        self.assertTrue(profile("dm")["fish_voice"].endswith("256661d57dac41e49d2e2e584f0532b4"))
        self.assertTrue(profile("companion_darius")["fish_voice"].endswith("8ee27f84226c4a15881fa68e7b9a2b2a"))
        # Narrator and an ordinary human NPC must not share one voice.
        self.assertNotEqual(profile("dm")["fish_voice"], profile("human")["fish_voice"])
