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
from openings import load_openings
from voice_output import (
    GEMINI_CATALOG,
    fish_cast,
    fish_library,
    gemini_catalog_name,
    join_wavs,
    npc_voice,
    playable_wav,
    profile,
    supertonic_cast,
    supertonic_library,
    supertonic_voice,
    tables,
    voice_cast,
    voice_gender,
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

    def test_every_character_has_an_own_voice_of_their_gender(self):
        cast = voice_cast()
        profiles = load_profiles()
        self.assertEqual(set(cast), set(profiles))
        self.assertNotIn("Charon", cast.values())  # the narrator keeps its own voice
        for npc, voice in cast.items():
            self.assertIn(profiles[npc]["gender"], {"female", "male"}, npc)
            self.assertEqual(voice_gender(voice), profiles[npc]["gender"], npc)
        scene = [cast[npc] for npc in ("guard_selma", "companion_darius", "opponent_bandit", "worker_mill")]
        self.assertEqual(len(scene), len(set(scene)))
        self.assertEqual(npc_voice("guard_selma"), "Kore")
        self.assertIsNotNone(gemini_catalog_name(npc_voice("unknown_npc")))

    def test_nobody_met_in_the_same_game_shares_a_voice(self):
        self.apart(voice_cast())

    def test_the_fallback_provider_keeps_people_apart_too(self):
        cast = fish_cast()
        self.apart(cast)
        shelves = {gender: {voice["id"] for voice in fish_library()[gender]} for gender in ("female", "male")}
        self.assertFalse(shelves["female"] & shelves["male"])
        for npc, record in load_profiles().items():
            self.assertIn(cast[npc], shelves[record["gender"]], npc)
        self.assertNotIn(profile("dm")["fish_voice"].rsplit("/", 1)[-1], cast.values())

    def test_the_voice_made_on_this_computer_keeps_people_apart_too(self):
        cast, library = supertonic_cast(), supertonic_library()
        self.apart(cast)
        for npc, record in load_profiles().items():
            self.assertIn(cast[npc], {voice["id"] for voice in library[record["gender"]]}, npc)
        self.assertNotIn(supertonic_voice("dm"), cast.values())

    def apart(self, cast):
        profiles = load_profiles()
        self.assertGreater(len(tables()), len(load_openings()) - 1)
        for table in tables():
            people = [npc for npc in table if npc in profiles]
            self.assertGreaterEqual(len(people), 5)
            for gender in ("female", "male"):
                heard = [cast[npc] for npc in people if profiles[npc]["gender"] == gender]
                self.assertEqual(len(heard), len(set(heard)), sorted(people))

    def test_a_card_without_a_voice_is_cast_by_gender_and_personality(self):
        cards = {
            "a": {"gender": "female", "delivery": {"direction": "warm"}},
            "b": {"gender": "female", "delivery": {"direction": "warm"}},
            "c": {"gender": "male", "delivery": {"direction": "urgent"}},
            "d": {"gender": "male", "voice_name": "Sulafat", "delivery": {"direction": "calm"}},
        }
        voice_cast.cache_clear()
        self.addCleanup(voice_cast.cache_clear)
        with patch("voice_output.load_profiles", return_value=cards):
            self.assertEqual(voice_cast(), {"a": "Sulafat", "b": "Vindemiatrix", "c": "Sadachbia", "d": "Sadaltager"})
            voice_cast.cache_clear()
            crowd = {f"n{i}": {"gender": "female"} for i in range(20)}
            with patch("voice_output.load_profiles", return_value=crowd):
                self.assertEqual({voice_gender(v) for v in voice_cast().values()}, {"female"})
                self.assertEqual(len(set(voice_cast().values())), 14)

    def test_voice_fields_never_reach_the_dm_prompt(self):
        brief = active_profiles(["guard_selma"])["guard_selma"]
        self.assertFalse({"voice_provider", "voice_name", "fish_voice"} & set(brief))

    def test_one_request_carries_at_most_two_speakers(self):
        selma, darius = ("guard_selma", "b"), ("companion_darius", "c")
        segments = (("dm", "a"), selma, ("dm", "d"), darius, ("dm", "e"))
        self.assertEqual(voice_runs(segments), [segments[:3], segments[3:]])


class SpeakerTests(unittest.TestCase):
    """22.12 provası: Selma'nın sözü anlatıcı sesiyle okunuyordu."""

    def speakers(self, text):
        return [actor for actor, *_ in voice_segments(text, "alley") if actor != "dm"]

    def test_the_way_the_dm_really_writes_dialogue(self):
        for text, expected in (
            ('Selma kaşlarını çatarak taş masaya yaklaşır. "Şarkı söyleme vaktimiz yok."', ["guard_selma"]),
            ("Muhafız Selma kapağı tutuyor. “Bu açık kalırsa dere, evlere dolacak.”", ["guard_selma"]),
            ('"Dur orada," dedi Selma.', ["guard_selma"]),
            ('Darius öne çıkar. "Dur," diye fısıldadı Selma.', ["guard_selma"]),
            ("Selma Darius'a bakar. \"Tut şunu.\"", ["guard_selma"]),
            ('“Gel.” Darius elini uzatır.', ["companion_darius"]),
            ('Selma durur. "Olmaz." Kapağa bakar. "Şimdi değil."', ["guard_selma", "guard_selma"]),
            ('Darius ipi tutar. "Hazırım." Selma başını sallar. "Çek."', ["companion_darius", "guard_selma"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.speakers(text), expected)

    def test_unclear_or_unknown_speakers_stay_with_the_narrator(self):
        for text in (
            "İçeriden bir yolcunun sesi geliyor: “Su yükseliyor!”",
            'Selma kapağı tutar. Bir yolcu bağırır. "İmdat!"',
            'Selma ve Darius döner. "Su!"',
            'Kapı gıcırdar. "Tık" sesi gelir.',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.speakers(text), [])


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

    async def test_narrator_and_npc_share_one_request_with_two_voices(self):
        cues = (("dm", "Selma döner."), ("guard_selma", "Dur."))
        voices = {"dm": "Charon", "guard_selma": "Kore"}
        with (
            patch.dict(os.environ, CONFIG, clear=True),
            patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=self.answer())) as post,
        ):
            self.assertEqual(await GeminiVoice().synthesize(cues, voices), WAV)
            post.assert_awaited_once()
            body = post.await_args.kwargs["json"]
            self.assertEqual(
                body["generation_config"]["speech_config"],
                {"speakers": [{"speaker": "dm", "voice": "Charon"}, {"speaker": "guard_selma", "voice": "Kore"}]},
            )
            turns = [(part["annotations"][0]["speaker"], part["text"]) for part in body["input"][0]["content"]]
            self.assertEqual(turns, [("dm", "Selma döner."), ("guard_selma", "Dur.")])

    async def test_a_refused_dialogue_is_spoken_one_speaker_at_a_time(self):
        refused = httpx.Response(400, request=httpx.Request("POST", "https://test.invalid"))
        cues = (("dm", "Selma döner."), ("guard_selma", "Dur."))
        with (
            patch.dict(os.environ, CONFIG, clear=True),
            patch.object(
                httpx.AsyncClient, "post", AsyncMock(side_effect=[refused, *[self.answer() for _ in range(4)]])
            ) as post,
        ):
            voice = GeminiVoice()
            for _ in range(2):  # the second clip no longer tries the refused form
                self.assertTrue(playable_wav(await voice.synthesize(cues, {"dm": "Charon", "guard_selma": "Kore"})))
            used = [call.kwargs["json"]["generation_config"]["speech_config"] for call in post.await_args_list[1:]]
            self.assertEqual(used, [[{"voice": "Charon"}], [{"voice": "Kore"}]] * 2)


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
                    self.assertEqual(voices, [{"dm": "Charon", "guard_selma": "Kore"}, {"companion_darius": "Algenib"}])
                    fish.assert_not_awaited()

    def test_a_failing_npc_run_falls_back_alone_and_the_scene_still_plays(self):
        async def gemini(self_, cues, voice=None):
            return None if any(cue[0] == "guard_selma" for cue in cues) else WAV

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
                    self.assertEqual(result.headers["x-voice-provider"], "fish+charon")
                    self.assertTrue(playable_wav(result.content))
                    self.assertEqual(fish.await_count, 1)
                    self.assertEqual([s[0] for s in fish.await_args.args[0]], ["dm", "guard_selma", "dm"])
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
                    self.assertEqual(local.await_count, 2)
