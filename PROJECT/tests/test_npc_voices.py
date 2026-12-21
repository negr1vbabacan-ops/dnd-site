"""One voice per NPC: saved in the profile, Gemini first, Fish and the local voice behind it."""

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
from npc_profiles import active_profiles, load_profiles
from voice_output import (
    GEMINI_CATALOG,
    gemini_catalog_name,
    join_wavs,
    npc_voice,
    playable_wav,
    voice_runs,
    voice_segments,
)

from game_store import GameStore
from room_app import create_app

WAV = (Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes()
CONFIG = {"GEMINI_API_KEY": "fixture", "VAELTHAR_FREE_TIER": "gemini"}
FISH = {"FISH_AUDIO_API_KEY": "fixture"}
TEXT = 'Selma uyardı: “Şimdi çanı çalma.” Sis çöktü. Darius karşılık verdi: “Önce ipi tut.”'


def wav_at(rate: int, seconds: float = 0.2) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes(
            b"".join((1000 * (i % 50 - 25)).to_bytes(2, "little", signed=True) for i in range(int(rate * seconds)))
        )
    return out.getvalue()


class ProfileTests(unittest.TestCase):
    def test_catalog_has_thirty_voices_and_rejects_unknown_names(self):
        self.assertEqual(len(GEMINI_CATALOG), 30)
        self.assertEqual(gemini_catalog_name(" kore "), "Kore")
        self.assertIsNone(gemini_catalog_name("Brian"))
        self.assertIsNone(gemini_catalog_name(None))

    def test_every_profile_has_a_permanent_voice_and_main_cast_is_distinct(self):
        profiles = load_profiles()
        for npc, record in profiles.items():
            self.assertIn(record["voice_provider"], {"gemini", "fish"}, npc)
            self.assertTrue(record["voice_name"], npc)
            if record["voice_provider"] == "gemini":
                self.assertIsNotNone(gemini_catalog_name(record["voice_name"]), npc)
        gemini = [r["voice_name"] for r in profiles.values() if r["voice_provider"] == "gemini"]
        self.assertGreaterEqual(len(gemini), 2)
        self.assertEqual(len(gemini), len(set(gemini)))
        self.assertNotIn("Charon", gemini)  # the narrator keeps its own voice

    def test_same_npc_always_gets_the_same_voice(self):
        self.assertEqual(npc_voice("guard_selma"), npc_voice("guard_selma"))
        self.assertEqual(npc_voice("guard_selma"), {"provider": "gemini", "name": "Kore"})
        self.assertEqual(npc_voice("opponent_bandit")["provider"], "fish")
        self.assertEqual(npc_voice("unknown_npc")["provider"], "fish")

    def test_table_override_wins_and_cannot_replace_the_narrator(self):
        self.assertEqual(npc_voice("guard_selma", {"guard_selma": "puck"}), {"provider": "gemini", "name": "Puck"})
        self.assertEqual(npc_voice("opponent_bandit", {"opponent_bandit": "Fenrir"})["name"], "Fenrir")
        self.assertEqual(npc_voice("guard_selma", {"guard_selma": "nonsense"})["name"], "Kore")
        self.assertEqual(npc_voice("dm", {"dm": "puck"})["provider"], "fish")

    def test_voice_fields_never_reach_the_dm_prompt(self):
        brief = active_profiles(["guard_selma"])["guard_selma"]
        self.assertFalse({"voice_provider", "voice_name", "fish_voice"} & set(brief))

    def test_runs_split_by_voice_and_keep_fish_npcs_together(self):
        segments = (
            ("dm", "a"),
            ("guard_selma", "b"),
            ("guard_selma", "c"),
            ("dm", "d"),
            ("opponent_bandit", "e"),
            ("worker_mill", "f"),
        )
        runs = voice_runs(segments)
        self.assertEqual(
            [key for key, _ in runs], [("gemini", "dm"), ("gemini", "guard_selma"), ("gemini", "dm"), ("fish", "")]
        )
        self.assertEqual(runs[1][1], (("guard_selma", "b"), ("guard_selma", "c")))
        self.assertEqual(len(runs[3][1]), 2)


class JoinTests(unittest.TestCase):
    def test_mixed_sample_rates_become_one_playable_clip(self):
        joined = join_wavs([wav_at(24000), wav_at(44100)])
        self.assertTrue(playable_wav(joined))
        with wave.open(io.BytesIO(joined)) as wav:
            self.assertEqual(wav.getframerate(), 44100)
            expected = int(44100 * 0.2) * 2 + int(44100 * 0.075)
            self.assertAlmostEqual(wav.getnframes(), expected, delta=50)

    def test_unsupported_format_raises_instead_of_producing_noise(self):
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setparams((1, 1, 8000, 0, "NONE", "NONE"))
            wav.writeframes(bytes([1, 200] * 100))
        with self.assertRaises(ValueError):
            join_wavs([out.getvalue(), WAV])


class GeminiNpcTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def answer():
        return httpx.Response(
            200,
            json={"outputs": [{"mime_type": "audio/wav", "data": base64.b64encode(WAV).decode()}]},
            request=httpx.Request("POST", "https://test.invalid"),
        )

    async def test_npc_is_sent_with_its_own_voice_and_style(self):
        with (
            patch.dict(os.environ, CONFIG, clear=True),
            patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=self.answer())) as post,
        ):
            self.assertEqual(await GeminiVoice().synthesize((("guard_selma", "Dur.", "urgent"),), "Kore"), WAV)
            body = post.await_args.kwargs["json"]
            self.assertEqual(body["generation_config"]["speech_config"], [{"voice": "Kore"}])
            style = body["input"][0]["content"][0]["annotations"][0]["style"]
            self.assertIn("firm", style)

    async def test_npc_without_a_catalog_voice_or_with_mixed_speakers_never_calls_gemini(self):
        with patch.dict(os.environ, CONFIG, clear=True), patch.object(httpx.AsyncClient, "post") as post:
            voice = GeminiVoice()
            self.assertIsNone(await voice.synthesize((("opponent_bandit", "Dur."),), None))
            self.assertIsNone(await voice.synthesize((("opponent_bandit", "Dur."),), "Brian"))
            self.assertIsNone(await voice.synthesize((("dm", "a"), ("guard_selma", "b")), "Kore"))
            post.assert_not_called()


class Narrate:
    def __call__(self, turn):
        return Decision(TEXT)


def narration_url(client):
    client.post("/api/scenes/alley/table", json={"text": "bak", "request_key": "k1"}).raise_for_status()
    message = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
    return f"/api/scenes/alley/narration/{message}.wav"


class RoomTests(unittest.TestCase):
    def room(self, tmp):
        return create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=Narrate())

    def test_each_speaker_gets_their_own_gemini_voice_in_one_clip(self):
        self.assertEqual([s[0] for s in voice_segments(TEXT, "alley")], ["dm", "guard_selma", "dm", "companion_darius"])
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {**CONFIG, **FISH}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                url = narration_url(client)
                with (
                    patch("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=WAV)) as gemini,
                    patch("fish_voice.FishVoice.synthesize", AsyncMock(return_value=None)) as fish,
                ):
                    result = client.get(url)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.headers["x-voice-provider"], "charon")
                    voices = [call.args[1] for call in gemini.await_args_list]
                    self.assertEqual(voices, ["Charon", "Kore", "Charon", "Sulafat"])
                    fish.assert_not_awaited()

    def test_a_failing_npc_run_falls_back_alone_and_the_scene_still_plays(self):
        async def gemini(self_, cues, voice=None):
            return None if cues[0][0] == "guard_selma" else WAV

        with TemporaryDirectory() as tmp, patch.dict(os.environ, {**CONFIG, **FISH}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                url = narration_url(client)
                with (
                    patch("gemini_voice.GeminiVoice.synthesize", gemini),
                    patch("fish_voice.FishVoice.synthesize", AsyncMock(return_value=wav_at(44100))) as fish,
                    patch("room_app.speak_turkish", AsyncMock(return_value=WAV)) as local,
                ):
                    result = client.get(url)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.headers["x-voice-provider"], "charon+fish")
                    self.assertTrue(playable_wav(result.content))
                    self.assertEqual(fish.await_count, 1)
                    self.assertEqual([s[0] for s in fish.await_args.args[0]], ["guard_selma"])
                    local.assert_not_awaited()

    def test_everything_down_still_ends_on_the_local_voice(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {**CONFIG, **FISH}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                url = narration_url(client)
                with (
                    patch("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=None)),
                    patch("fish_voice.FishVoice.synthesize", AsyncMock(return_value=None)),
                    patch("room_app.speak_turkish", AsyncMock(return_value=WAV)) as local,
                ):
                    result = client.get(url)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.headers["x-voice-provider"], "local")
                    self.assertEqual(local.await_count, 4)

    def test_table_can_assign_and_reset_an_npc_voice(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {**CONFIG, **FISH}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                listing = client.get("/api/voice/npcs").json()
                selma = next(row for row in listing["npcs"] if row["id"] == "guard_selma")
                self.assertEqual((selma["voice"], selma["auto"]), ("Kore", True))
                self.assertEqual(len(listing["choices"]), 30)
                changed = client.post("/api/voice/npcs", json={"npc": "guard_selma", "voice": "puck"}).json()
                selma = next(row for row in changed["npcs"] if row["id"] == "guard_selma")
                self.assertEqual((selma["voice"], selma["auto"]), ("Puck", False))
                url = narration_url(client)
                with patch("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=WAV)) as gemini:
                    client.get(url).raise_for_status()
                    self.assertIn("Puck", [call.args[1] for call in gemini.await_args_list])
                reset = client.post("/api/voice/npcs", json={"npc": "guard_selma", "voice": "auto"}).json()
                self.assertTrue(next(row for row in reset["npcs"] if row["id"] == "guard_selma")["auto"])
                self.assertEqual(
                    client.post("/api/voice/npcs", json={"npc": "nobody", "voice": "puck"}).status_code, 404
                )
                self.assertEqual(
                    client.post("/api/voice/npcs", json={"npc": "guard_selma", "voice": "brian"}).status_code, 422
                )
