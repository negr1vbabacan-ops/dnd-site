"""Akan DM sesi: paketleme, sağlayıcı akışları ve oda. Canlı sağlayıcı isteği yok."""

import asyncio
import base64
import io
import json
import math
import os
import struct
import sys
import unittest
import wave
from array import array
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import gemini_voice
import httpx
from dm_turn import Decision
from fastapi.testclient import TestClient
from fish_voice import FishVoice
from gemini_voice import QUOTA_COOLDOWN, QUOTA_COOLDOWN_MAX, GeminiVoice
from voice_output import trim_silence
from voice_stream import _CRC16, FRAME, FlacPacker, LiveClip, SilenceGate, StreamFormatError, WavReader

from game_store import GameStore
from room_app import create_app

DM = (("dm", "Yağmur yağıyor."),)
TWO = (("dm", "Selma döner."), ("companion_selma", "Dur."))
ENV = {
    "GEMINI_API_KEY": "fixture",
    "VAELTHAR_CHARON": "yes",
    "VAELTHAR_FREE_TIER": "gemini",
    "FISH_AUDIO_API_KEY": "fixture",
}


def pcm(seconds, rate=24000, level=9000):
    return array("h", (int(level * math.sin(n * 0.05)) for n in range(int(rate * seconds)))).tobytes()


def wav(body, rate=24000, size=None, channels=1):
    size = len(body) if size is None else size
    return (
        b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * 2 * channels, 2 * channels, 16)
        + b"data" + struct.pack("<I", size) + body
    )  # fmt: skip


def unpack(flac):
    """(hız, pcm): FlacPacker'ın yazdığı akışın çerçevelerini okur, sağlamalarını denetler."""
    assert flac[:8] == b"fLaC\x80\x00\x00\x22"
    rate, at, out, number = int.from_bytes(flac[18:26], "big") >> 44, 42, b"", 0
    while at < len(flac):
        assert flac[at : at + 2] == b"\xff\xf8"
        code = chr(number).encode()
        assert flac[at + 4 : at + 4 + len(code)] == code
        body = at + 4 + len(code) + 2 + 1 + 1
        end = body + FRAME * 2 + 2
        crc = 0
        for byte in flac[at:end]:
            crc = ((crc << 8) & 0xFFFF) ^ _CRC16[(crc >> 8) ^ byte]
        assert crc == 0
        samples = array("h", flac[body : end - 2])
        if sys.byteorder == "little":
            samples.byteswap()
        out, at, number = out + samples.tobytes(), end, number + 1
    return rate, out


def client_for(*answers):
    """Sırayla verilen cevapları dönen istemci ve gelen istekler."""
    seen, left = [], list(answers)

    def handle(request):
        seen.append(json.loads(request.content))
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return client, seen


def sse(*events):
    return httpx.Response(200, text="".join(f"event: x\ndata: {json.dumps(event)}\n\n" for event in events))


def audio_event(body, mime="audio/l16; rate=24000; channels=1"):
    data = base64.b64encode(body).decode()
    return {"event_type": "step.delta", "index": 0, "delta": {"type": "audio", "mime_type": mime, "data": data}}


class PackingTests(unittest.TestCase):
    def test_flac_carries_the_same_samples_in_any_split(self):
        body = pcm(0.4)
        for size in (2, 1000, 1024, 9999, len(body)):
            packer = FlacPacker(24000)
            flac = packer.head() + b"".join(packer.push(body[n : n + size]) for n in range(0, len(body), size))
            rate, out = unpack(flac + packer.finish())
            self.assertEqual(rate, 24000)
            self.assertEqual(out[: len(body)], body)
            self.assertFalse(any(out[len(body) :]))

    def test_frame_numbers_survive_a_long_clip(self):
        packer = FlacPacker(44100)
        rate, out = unpack(packer.head() + packer.push(bytes(FRAME * 2 * 2100)))
        self.assertEqual((rate, len(out)), (44100, FRAME * 2 * 2100))

    def test_wav_header_is_read_across_chunks_with_a_placeholder_size(self):
        body = pcm(0.05, 44100)
        data = wav(body, 44100, size=0xFFFFFF)
        reader = WavReader()
        self.assertEqual(b"".join(reader.push(data[n : n + 7]) for n in range(0, len(data), 7)), body)
        self.assertEqual(reader.rate, 44100)

    def test_unplayable_formats_are_named(self):
        for bad in (b"<html>no audio</html>", wav(pcm(0.01), channels=2)):
            with self.assertRaises(StreamFormatError):
                WavReader().push(bad)

    def test_only_dead_air_at_the_ends_is_dropped(self):
        rate, quiet = 24000, bytes(24000 * 2 // 2)  # yarım saniye
        body = quiet + pcm(0.3) + quiet + pcm(0.3) + quiet + quiet
        for size in (2, 1111, 48000):
            gate = SilenceGate(rate)
            out = b"".join(gate.push(body[n : n + size]) for n in range(0, len(body), size)) + gate.finish()
            seconds = len(out) / 2 / rate
            self.assertAlmostEqual(seconds, 0.03 + 0.3 + 0.5 + 0.3 + 0.11, delta=0.02)
        with wave.open(io.BytesIO(trim_silence(wav(body))), "rb") as whole:
            self.assertAlmostEqual(whole.getnframes() / rate, seconds, delta=0.02)


class LiveClipTests(unittest.IsolatedAsyncioTestCase):
    async def test_listeners_hear_the_start_before_the_end_exists(self):
        clip = LiveClip()
        waiting = asyncio.create_task(clip.ready())
        clip.feed("charon", 24000, bytes(4800))
        await asyncio.sleep(0)
        self.assertFalse(waiting.done())  # sessizlik ses sayılmaz
        clip.feed("charon", 24000, pcm(0.2))
        self.assertTrue(await waiting)
        early, late = clip.listen(), clip.listen()
        first = await anext(early)
        self.assertTrue(first.startswith(b"fLaC"))
        rest = asyncio.create_task(anext(early))
        await asyncio.sleep(0)
        self.assertFalse(rest.done())
        clip.feed("charon", 24000, pcm(0.2))
        whole = clip.wav()
        clip.close()
        heard = first + await rest + b"".join([part async for part in early])
        self.assertEqual(heard, b"".join([part async for part in late]))
        with wave.open(io.BytesIO(whole), "rb") as out:
            self.assertEqual(unpack(heard)[1][: out.getnframes() * 2], out.readframes(out.getnframes()))

    async def test_a_silent_clip_is_not_ready(self):
        clip = LiveClip()
        clip.feed("charon", 24000, bytes(9600))
        clip.close()
        self.assertFalse(await clip.ready())


class ProviderStreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(os.environ, ENV, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.heard = []

    def feed(self, rate, body):
        self.heard.append((rate, body))

    async def gemini(self, voice, *answers, cues=DM):
        client, seen = client_for(*answers)
        with patch("gemini_voice.pooled_client", return_value=client):
            done = await voice.stream(cues, {"dm": "Charon", "companion_selma": "Kore"}, self.feed)
        return done, seen

    async def test_gemini_parts_arrive_in_order(self):
        one, two = pcm(0.1), pcm(0.2)
        done, seen = await self.gemini(
            GeminiVoice(), sse({"event_type": "step.start"}, audio_event(one), audio_event(two), {"event_type": "done"})
        )
        self.assertTrue(done)
        self.assertEqual(self.heard, [(24000, one), (24000, two)])
        self.assertIs(seen[0]["stream"], True)
        self.assertNotIn("mime_type", seen[0]["response_format"])

    async def test_an_error_event_after_sound_marks_the_clip_as_cut(self):
        voice = GeminiVoice()
        done, _ = await self.gemini(
            voice, sse(audio_event(pcm(0.1)), {"event_type": "error", "error": {"code": "gateway_timeout"}})
        )
        self.assertFalse(done)
        self.assertEqual(len(self.heard), 1)
        self.assertFalse(voice.status()["available"])

    async def test_a_refused_stream_leaves_the_whole_answer_usable(self):
        voice = GeminiVoice()
        for answer, cues, left in ((httpx.Response(503), DM, 2), (httpx.Response(400), TWO, 1), (sse({}), DM, 0)):
            done, _ = await self.gemini(voice, answer, cues=cues)
            self.assertFalse(done)
            self.assertTrue(voice.status()["available"])  # bekleme yok: aynı söz bütün hâlde istenebilir
            self.assertEqual(voice.stream_speakers, left)
        done, seen = await self.gemini(voice)
        self.assertEqual((done, seen), (False, []))

    async def test_a_spent_daily_quota_is_asked_less_and_less(self):
        voice, now, pauses = GeminiVoice(), 1000.0, []
        with patch.object(gemini_voice, "monotonic", lambda: now):
            for _ in range(8):
                await self.gemini(voice, httpx.Response(429))
                voice._failed(
                    httpx.HTTPStatusError("", request=None, response=httpx.Response(429))
                )  # aynı andaki parça
                pauses.append(voice.retry_after - now)
                now = voice.retry_after
            self.assertEqual(pauses[:3], [QUOTA_COOLDOWN, QUOTA_COOLDOWN * 2, QUOTA_COOLDOWN * 4])
            self.assertEqual(pauses[-1], QUOTA_COOLDOWN_MAX)
            await self.gemini(voice, sse(audio_event(pcm(0.1))))
            await self.gemini(voice, httpx.Response(429))
            self.assertEqual(voice.retry_after - now, QUOTA_COOLDOWN)

    async def test_expired_fish_never_opens_a_stream(self):
        with patch("fish_voice.pooled_client") as client, patch("fish_voice.datetime") as clock:
            clock.now.return_value = datetime(2027, 1, 1, tzinfo=UTC)
            self.assertFalse(await FishVoice().stream(DM, self.feed))
            client.assert_not_called()
        self.assertEqual(self.heard, [])

    async def test_fish_streams_its_wav_body(self):
        body = pcm(0.3, 44100)
        client, seen = client_for(httpx.Response(200, content=wav(body, 44100, size=0xFFFFFF)))
        with patch("fish_voice.pooled_client", return_value=client), patch("fish_voice.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
            self.assertTrue(await FishVoice().stream(DM, self.feed))
        self.assertEqual(b"".join(part for _, part in self.heard), body)
        self.assertEqual(self.heard[0][0], 44100)
        self.assertEqual(len(seen), 1)

    async def test_fish_in_another_format_is_asked_whole_without_a_pause(self):
        fish = FishVoice()
        client, _ = client_for(httpx.Response(200, content=wav(pcm(0.1), channels=2)))
        with patch("fish_voice.pooled_client", return_value=client), patch("fish_voice.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
            self.assertFalse(await fish.stream(DM, self.feed))
        self.assertEqual((fish.streams, fish.retry_after, self.heard), (False, 0, []))


class RoomTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        app = create_app(
            GameStore(Path(folder.name) / "room.db"),
            {"onur": "lead", "guest": "side"},
            decide=lambda turn: Decision("Yağmur yağıyor."),
        )
        self.client = TestClient(app, base_url="http://localhost")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.post("/api/join", json={"code": "lead"}).raise_for_status()
        self.client.post("/api/scenes/alley/table", json={"text": "Hava nasıl?", "request_key": "t"}).raise_for_status()
        message = self.client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
        self.url = f"/api/scenes/alley/narration/{message}.wav"

    def speak(self, whole=True):
        async def stream(voice, segments, feed):
            feed(24000, pcm(0.2))
            await asyncio.sleep(0.01)
            feed(24000, pcm(0.2))
            return whole

        return patch("fish_voice.FishVoice.stream", autospec=True, side_effect=stream)

    def test_the_live_answer_and_the_saved_one_share_one_request(self):
        with self.speak() as fish:
            live = self.client.get(self.url + "?live=1")
            self.assertEqual((live.status_code, live.headers["content-type"]), (200, "audio/flac"))
            self.assertEqual(live.headers["x-voice-provider"], "fish")
            saved = self.client.get(self.url)
            self.assertEqual(saved.headers["content-type"], "audio/wav")
            with wave.open(io.BytesIO(saved.content), "rb") as out:
                self.assertEqual(unpack(live.content)[1][: out.getnframes() * 2], out.readframes(out.getnframes()))
            self.assertEqual(self.client.get(self.url + "?live=1").content, saved.content)
            self.assertEqual(fish.call_count, 1)

    def test_charon_keeps_its_voice_when_only_the_stream_fails(self):
        sample = trim_silence(wav(pcm(0.3)))
        with (
            patch.dict(os.environ, ENV),
            patch("gemini_voice.GeminiVoice.stream", AsyncMock(return_value=False)),
            patch("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=sample)),
            self.speak() as fish,
        ):
            answer = self.client.get(self.url + "?live=1")
        self.assertEqual((answer.headers["x-voice-provider"], answer.content), ("charon", sample))
        fish.assert_not_called()

    def test_a_cut_clip_is_asked_again_on_replay(self):
        with self.speak(whole=False) as fish:
            self.client.get(self.url + "?live=1")
            self.client.get(self.url + "?live=1")
            self.assertEqual(fish.call_count, 2)

    def test_live_falls_back_to_the_local_voice(self):
        sample = trim_silence(wav(pcm(0.3)))
        with patch("room_app.speak_turkish", AsyncMock(return_value=sample)):
            answer = self.client.get(self.url + "?live=1")
        self.assertEqual((answer.headers["x-voice-provider"], answer.headers["content-type"]), ("local", "audio/wav"))
        self.assertEqual(answer.content, sample)

    def test_a_silent_engine_is_still_a_503(self):
        with patch("room_app.speak_turkish", AsyncMock(side_effect=OSError("WinRT"))):
            self.assertEqual(self.client.get(self.url + "?live=1").status_code, 503)


if __name__ == "__main__":
    unittest.main()
