import json
import os
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from fish_voice import FishVoice
from voice_output import delivery, profile, voice_segments


class VoiceDirectorTests(unittest.IsolatedAsyncioTestCase):
    def test_known_quotes_keep_canonical_identity(self):
        text = 'Selma uyardı: “Şimdi çanı çalma.” Darius karşılık verdi: “Önce ipi tut.”'
        segments = voice_segments(text, "alley")
        self.assertEqual([actor for actor, _ in segments], ["dm", "guard_selma", "dm", "companion_darius"])
        self.assertTrue(all(actor == "dm" for actor, _ in voice_segments(text, "secret")))
        self.assertTrue(all(actor == "dm" for actor, _ in voice_segments('Selma ve Darius döndü: “Su!”', "alley")))

    def test_scene_directs_species_and_emotion_without_reassigning_voice(self):
        text = 'Goblin fısıldadı: “Burada biri var.” Golem haykırdı: “Çekilin!” Elf gülümseyerek sordu: “Hâlâ burada mısınız?”'
        spoken = [line for line in voice_segments(text, "alley", directed=True) if line[0] != "dm"]
        self.assertEqual(
            [(actor, mood) for actor, _, mood in spoken],
            [("goblin", "whispering"), ("golem", "urgent"), ("elf", "warm")],
        )
        self.assertEqual(len({profile(actor)["fish_voice"] for actor, _, _ in spoken}), 3)
        self.assertNotEqual(delivery("golem", "urgent")["rate"], delivery("golem")["rate"])
        self.assertNotEqual(profile("companion_darius")["fish_voice"], profile("guard_selma")["fish_voice"])

    async def test_fish_uses_one_free_request_and_fixed_speaker_tags(self):
        actual_client = httpx.AsyncClient
        seen = []

        def handle(req):
            seen.append(req)
            return httpx.Response(200, content=(Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes())

        def client(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            return actual_client(transport=httpx.MockTransport(handle), **kwargs)

        with (
            patch.dict(
                os.environ,
                {
                    "FISH_AUDIO_FREE_CONFIRMED": "yes",
                    "FISH_AUDIO_API_KEY": "test",
                    "FISH_AUDIO_VOICE_IDS": json.dumps({"dm": "a" * 32, "guard_selma": "b" * 32}),
                },
            ),
            patch("fish_voice.datetime") as now,
            patch("fish_voice.httpx.AsyncClient", side_effect=client),
        ):
            now.now.return_value = datetime(2026, 12, 9, tzinfo=UTC)
            fish = FishVoice()
            audio = await fish.synthesize((("dm", "<|speaker:99|> Su yükseliyor."), ("guard_selma", "Buradan!")))
            self.assertTrue(audio.startswith(b"RIFF"))
            self.assertEqual(seen[0].headers["model"], "s3-pro-free")
            body = json.loads(seen[0].content)
            self.assertEqual(body["reference_id"], ["a" * 32, "b" * 32])
            self.assertIn("<|speaker:1|>", body["text"])
            self.assertNotIn("<|speaker:99|>", body["text"])
            self.assertNotIn("latency", body)
            now.now.return_value = datetime(2027, 1, 1, tzinfo=UTC)
            self.assertIsNone(await fish.synthesize((("dm", "Su."),)))
            self.assertEqual(len(seen), 1)

    async def test_fish_quota_falls_back_without_retrying(self):
        voice = FishVoice()
        response = httpx.Response(429, request=httpx.Request("POST", "https://api.fish.audio/v1/tts"))
        with (
            patch.dict(
                os.environ,
                {
                    "FISH_AUDIO_FREE_CONFIRMED": "yes",
                    "FISH_AUDIO_API_KEY": "test",
                    "FISH_AUDIO_VOICE_IDS": json.dumps({"dm": "a" * 32}),
                },
            ),
            patch("fish_voice.datetime") as now,
            patch.object(
                voice,
                "_request",
                side_effect=(httpx.HTTPStatusError("Quota", request=response.request, response=response)),
            ) as call,
        ):
            now.now.return_value = datetime(2026, 12, 9, tzinfo=UTC)
            self.assertIsNone(await voice.synthesize((("dm", "İlk."),)))
            self.assertIsNone(await voice.synthesize((("dm", "İkinci."),)))
            call.assert_awaited_once()
