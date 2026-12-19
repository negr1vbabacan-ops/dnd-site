"""Server STT endpoint contract: routing, validation, provider failure."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from dm_turn import Decision
from game_store import GameStore
from room_app import create_app
from server_stt import STTNoSpeech, STTUnavailable, MAX_AUDIO_BYTES

CLIP = b"RIFF" + bytes(1200)
ORIGIN = {"origin": "http://localhost"}


class SttEndpointTests(unittest.TestCase):
    def room(self, tmp, decide=lambda turn: Decision("Yağmur yağıyor.")):
        return create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=decide)

    def test_a_seat_is_required(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                self.assertEqual(client.get("/api/stt").status_code, 401)
                self.assertEqual(client.post("/api/stt", content=CLIP).status_code, 401)

    def test_the_client_is_told_whether_server_recognition_exists(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with patch.dict(os.environ, {}, clear=True):
                    body = client.get("/api/stt").json()
                    self.assertFalse(body["available"])
                with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True):
                    body = client.get("/api/stt").json()
                    self.assertTrue(body["available"])
                    self.assertEqual(body["model"], "whisper-large-v3-turbo")
                    self.assertEqual(body["language"], "tr")

    def test_only_audio_from_this_table_is_accepted(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True):
                    wrong_type = client.post("/api/stt", content=b"{}", headers={**ORIGIN,
                                             "content-type": "application/json"})
                    self.assertEqual(wrong_type.status_code, 415)
                    no_origin = client.post("/api/stt", content=CLIP,
                                            headers={"content-type": "audio/webm"})
                    self.assertEqual(no_origin.status_code, 403)
                    # Length rules live in the adapter so there is one source of truth;
                    # the client still receives the specific reason.
                    tiny = client.post("/api/stt", content=b"RIFF", headers={**ORIGIN,
                                       "content-type": "audio/webm"})
                    self.assertEqual(tiny.status_code, 503)
                    self.assertIn("kısa", tiny.json()["detail"])
                    too_long = client.post("/api/stt", content=b"\0" * (MAX_AUDIO_BYTES + 1),
                                           headers={**ORIGIN, "content-type": "audio/webm"})
                    self.assertEqual(too_long.status_code, 413)

    def test_a_transcript_comes_back_with_its_latency(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True), \
                     patch("room_app.transcribe_clip", return_value="Mağaranın ağzından soğuk hava geliyor.") as call:
                    result = client.post("/api/stt", content=CLIP,
                                         headers={**ORIGIN, "content-type": "audio/webm;codecs=opus"})
                    self.assertEqual(result.status_code, 200)
                    body = result.json()
                    self.assertEqual(body["text"], "Mağaranın ağzından soğuk hava geliyor.")
                    self.assertEqual(body["provider"], "groq")
                    self.assertGreaterEqual(body["seconds"], 0)
                    # The raw MediaRecorder type reaches the adapter unchanged.
                    self.assertEqual(call.call_args[0][1], "audio/webm;codecs=opus")

    def test_a_provider_failure_is_reported_not_swallowed(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True), \
                     patch("room_app.transcribe_clip", side_effect=STTUnavailable("Ses kaydı çok kısa; cümleyi tekrar söyle.")):
                    result = client.post("/api/stt", content=CLIP,
                                         headers={**ORIGIN, "content-type": "audio/webm"})
                    self.assertEqual(result.status_code, 503)
                    self.assertIn("tekrar söyle", result.json()["detail"])


class SttNoSpeechTests(unittest.TestCase):
    """A silent clip must not become a table turn."""

    def adapter(self, payload, status=200):
        import httpx
        from server_stt import transcribe
        actual = httpx.Client

        def fake(**kwargs):
            return actual(transport=httpx.MockTransport(
                lambda request: httpx.Response(status, json=payload)), **kwargs)

        with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True), \
             patch("server_stt.http_client", side_effect=fake):
            return transcribe(CLIP, "audio/webm")

    def test_whisper_silence_artefact_is_refused(self):
        from server_stt import STTNoSpeech
        with self.assertRaises(STTNoSpeech):
            self.adapter({"text": " Altyazı M.K.", "segments": [{"no_speech_prob": 0.0,
                                                                 "text": " Altyazı M.K."}]})

    def test_a_high_no_speech_probability_is_refused(self):
        from server_stt import STTNoSpeech
        with self.assertRaises(STTNoSpeech):
            self.adapter({"text": " hmm", "segments": [{"no_speech_prob": 0.81, "text": " hmm"}]})

    def test_a_real_sentence_survives_the_guard(self):
        text = self.adapter({"text": " Mağaranın ağzından soğuk bir hava geliyor.",
                             "segments": [{"no_speech_prob": 0.0,
                                           "text": " Mağaranın ağzından soğuk bir hava geliyor."}]})
        self.assertEqual(text, "Mağaranın ağzından soğuk bir hava geliyor.")

    def test_the_endpoint_answers_422_not_503_for_silence(self):
        with TemporaryDirectory() as tmp:
            app = create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"},
                             decide=lambda turn: Decision("Yağmur yağıyor."))
            with TestClient(app, base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True), \
                     patch("room_app.transcribe_clip", side_effect=STTNoSpeech("Ses geldi ama konuşma yok.")):
                    result = client.post("/api/stt", content=CLIP,
                                         headers={**ORIGIN, "content-type": "audio/webm"})
                    self.assertEqual(result.status_code, 422)
                    self.assertIn("konuşma yok", result.json()["detail"])


class SttAdapterTests(unittest.TestCase):
    """The adapter never needs the network to prove its own guards."""

    def test_missing_key_is_a_plain_refusal(self):
        from server_stt import transcribe
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(STTUnavailable):
                transcribe(CLIP, "audio/webm")

    def test_unknown_container_is_refused_before_upload(self):
        from server_stt import transcribe
        with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True):
            with self.assertRaises(STTUnavailable):
                transcribe(CLIP, "application/x-msdownload")

    def test_space_noise_is_collapsed(self):
        from server_stt import clean
        self.assertEqual(clean("  Mağaranın   ağzından\n soğuk hava.  "), "Mağaranın ağzından soğuk hava.")
