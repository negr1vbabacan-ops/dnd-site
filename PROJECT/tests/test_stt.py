"""Server STT endpoint contract: routing, validation, provider failure."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dm_turn import Decision
from fastapi.testclient import TestClient
from server_stt import MAX_AUDIO_BYTES, Heard, STTNoSpeech, STTUnavailable

from game_store import GameStore
from room_app import create_app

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
                    self.assertEqual(body["model"], "whisper-large-v3")
                    self.assertEqual(body["language"], "tr")

    def test_only_audio_from_this_table_is_accepted(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True):
                    wrong_type = client.post(
                        "/api/stt", content=b"{}", headers={**ORIGIN, "content-type": "application/json"}
                    )
                    self.assertEqual(wrong_type.status_code, 415)
                    no_origin = client.post("/api/stt", content=CLIP, headers={"content-type": "audio/webm"})
                    self.assertEqual(no_origin.status_code, 403)
                    # Length rules live in the adapter so there is one source of truth;
                    # the client still receives the specific reason.
                    tiny = client.post("/api/stt", content=b"RIFF", headers={**ORIGIN, "content-type": "audio/webm"})
                    self.assertEqual(tiny.status_code, 503)
                    self.assertIn("kısa", tiny.json()["detail"])
                    too_long = client.post(
                        "/api/stt",
                        content=b"\0" * (MAX_AUDIO_BYTES + 1),
                        headers={**ORIGIN, "content-type": "audio/webm"},
                    )
                    self.assertEqual(too_long.status_code, 413)

    def test_a_transcript_comes_back_with_its_latency(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with (
                    patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True),
                    patch("room_app.hear_clip", return_value=Heard("Mağaranın ağzından soğuk hava geliyor.")) as call,
                ):
                    result = client.post(
                        "/api/stt", content=CLIP, headers={**ORIGIN, "content-type": "audio/webm;codecs=opus"}
                    )
                    self.assertEqual(result.status_code, 200)
                    body = result.json()
                    self.assertEqual(body["text"], "Mağaranın ağzından soğuk hava geliyor.")
                    self.assertTrue(body["sure"])
                    self.assertGreaterEqual(body["seconds"], 0)
                    # The raw MediaRecorder type reaches the adapter unchanged.
                    self.assertEqual(call.call_args[0][1], "audio/webm;codecs=opus")

    def test_a_provider_failure_is_reported_not_swallowed(self):
        with TemporaryDirectory() as tmp:
            with TestClient(self.room(tmp), base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with (
                    patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True),
                    patch(
                        "room_app.hear_clip",
                        side_effect=STTUnavailable("Ses kaydı çok kısa; cümleyi tekrar söyle."),
                    ),
                ):
                    result = client.post("/api/stt", content=CLIP, headers={**ORIGIN, "content-type": "audio/webm"})
                    self.assertEqual(result.status_code, 503)
                    self.assertIn("tekrar söyle", result.json()["detail"])


class SttNoSpeechTests(unittest.TestCase):
    """A silent clip must not become a table turn."""

    def adapter(self, payload, status=200):
        import httpx
        from server_stt import hear

        actual = httpx.Client

        def fake(**kwargs):
            return actual(transport=httpx.MockTransport(lambda request: httpx.Response(status, json=payload)), **kwargs)

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True),
            patch("server_stt.http_client", side_effect=fake),
        ):
            return hear(CLIP, "audio/webm").text

    def test_whisper_silence_artefact_is_refused(self):
        from server_stt import STTNoSpeech

        with self.assertRaises(STTNoSpeech):
            self.adapter({"text": " Altyazı M.K.", "segments": [{"no_speech_prob": 0.0, "text": " Altyazı M.K."}]})

    def test_a_high_no_speech_probability_is_refused(self):
        from server_stt import STTNoSpeech

        with self.assertRaises(STTNoSpeech):
            self.adapter({"text": " hmm", "segments": [{"no_speech_prob": 0.81, "text": " hmm"}]})

    def test_a_real_sentence_survives_the_guard(self):
        text = self.adapter(
            {
                "text": " Mağaranın ağzından soğuk bir hava geliyor.",
                "segments": [{"no_speech_prob": 0.0, "text": " Mağaranın ağzından soğuk bir hava geliyor."}],
            }
        )
        self.assertEqual(text, "Mağaranın ağzından soğuk bir hava geliyor.")

    def test_the_endpoint_answers_422_not_503_for_silence(self):
        with TemporaryDirectory() as tmp:
            app = create_app(
                GameStore(Path(tmp) / "room.db"),
                {"onur": "lead", "guest": "side"},
                decide=lambda turn: Decision("Yağmur yağıyor."),
            )
            with TestClient(app, base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                with (
                    patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True),
                    patch("room_app.hear_clip", side_effect=STTNoSpeech("Ses geldi ama konuşma yok.")),
                ):
                    result = client.post("/api/stt", content=CLIP, headers={**ORIGIN, "content-type": "audio/webm"})
                    self.assertEqual(result.status_code, 422)
                    self.assertIn("konuşma yok", result.json()["detail"])


class SttAdapterTests(unittest.TestCase):
    """The adapter never needs the network to prove its own guards."""

    def test_missing_key_is_a_plain_refusal(self):
        from server_stt import hear

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(STTUnavailable):
                hear(CLIP, "audio/webm")

    def test_unknown_container_is_refused_before_upload(self):
        from server_stt import hear

        with patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True):
            with self.assertRaises(STTUnavailable):
                hear(CLIP, "application/x-msdownload")

    def test_space_noise_is_collapsed(self):
        from server_stt import clean

        self.assertEqual(clean("  Mağaranın   ağzından\n soğuk hava.  "), "Mağaranın ağzından soğuk hava.")


class SttQualityTests(unittest.TestCase):
    """Prompt biasing, segment guard, term repair and the free-quota lanes."""

    def setUp(self):
        from server_stt import LANES

        LANES.reset()

    def run_clip(self, handler):
        import httpx
        from server_stt import hear

        actual = httpx.Client
        calls = []

        def fake(**kwargs):
            def wrapped(request):
                calls.append(request)
                return handler(request)

            return actual(transport=httpx.MockTransport(wrapped), **kwargs)

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True),
            patch("server_stt.http_client", side_effect=fake),
        ):
            try:
                return hear(CLIP, "audio/webm").text, calls
            except Exception as error:  # the tests inspect the error and the calls
                return error, calls

    def test_the_request_carries_language_and_vocabulary_prompt(self):
        import httpx

        body = {
            "text": "Insight zarı atıyorum.",
            "segments": [
                {
                    "text": "Insight zarı atıyorum.",
                    "no_speech_prob": 0.01,
                    "avg_logprob": -0.2,
                    "compression_ratio": 1.1,
                }
            ],
        }
        text, calls = self.run_clip(lambda request: httpx.Response(200, json=body))
        self.assertEqual(text, "Insight zarı atıyorum.")
        raw = calls[0].content.decode("utf-8", "ignore")
        self.assertIn('name="language"', raw)
        self.assertIn("Perception", raw)
        self.assertIn("whisper-large-v3", raw)

    def test_a_hallucinated_outro_is_cut_off_a_real_sentence(self):
        import httpx

        body = {
            "text": "x",
            "segments": [
                {
                    "text": " Kapıyı yavaşça açıyorum.",
                    "no_speech_prob": 0.02,
                    "avg_logprob": -0.3,
                    "compression_ratio": 1.2,
                },
                {
                    "text": " İzlediğiniz için teşekkürler.",
                    "no_speech_prob": 0.3,
                    "avg_logprob": -0.5,
                    "compression_ratio": 1.0,
                },
            ],
        }
        text, _ = self.run_clip(lambda request: httpx.Response(200, json=body))
        self.assertEqual(text, "Kapıyı yavaşça açıyorum.")

    def test_garbage_segments_are_dropped_and_an_empty_result_is_no_speech(self):
        import httpx
        from server_stt import STTNoSpeech

        body = {
            "text": "alo diyem",
            "segments": [{"text": "alo diyem", "no_speech_prob": 0.45, "avg_logprob": -1.2, "compression_ratio": 1.0}],
        }
        result, _ = self.run_clip(lambda request: httpx.Response(200, json=body))
        self.assertIsInstance(result, STTNoSpeech)

    def test_the_prompt_read_back_on_an_empty_clip_is_refused(self):
        import httpx
        from server_stt import STTNoSpeech, build_prompt

        echo = "Insight, Perception, Investigation"
        self.assertIn(echo, build_prompt())
        body = {
            "text": echo,
            "segments": [{"text": echo, "no_speech_prob": 0.1, "avg_logprob": -0.4, "compression_ratio": 1.0}],
        }
        result, _ = self.run_clip(lambda request: httpx.Response(200, json=body))
        self.assertIsInstance(result, STTNoSpeech)

    def test_the_shuffled_prompt_from_the_first_real_game_is_cut_out(self):
        from server_stt import build_prompt, trusted_text

        prompt = build_prompt(("Orlim", "Nesvar"))
        heard = "O'lim ve Nesvar konuşuyor. Terimler ve Nesvar konuşuyor. Yükünü kurtarmana yardım edeceğim, Orlim."
        self.assertEqual(trusted_text(heard, [], prompt), "Yükünü kurtarmana yardım edeceğim, Orlim.")
        self.assertEqual(trusted_text("Terimler ve Nesvar konuşuyor.", [], prompt), "")
        for spoken in (
            "Nesvar ile Orlim konuşuyor mu?",
            "Insight zarı atıyorum.",
            "Orlim, Nesvar'a bak.",
            "Orlim, Nesvar",
        ):
            self.assertEqual(trusted_text(spoken, [], prompt), spoken)

    def test_phonetic_dnd_terms_are_repaired(self):
        from server_stt import repair_terms

        self.assertEqual(repair_terms("insajt zaratmak istiyorum"), "Insight zar atmak istiyorum")
        self.assertEqual(repair_terms("pörsepşın kontrolü"), "Perception kontrolü")
        self.assertEqual(repair_terms("d yirmi atıyorum"), "d20 atıyorum")
        self.assertEqual(repair_terms("Selma kapıyı açtı"), "Selma kapıyı açtı")

    def test_a_429_falls_to_the_second_lane_then_to_the_browser_engine(self):
        import httpx
        from server_stt import LANES, STTQuota

        ok = {"text": "Tamam.", "segments": [{"text": "Tamam.", "no_speech_prob": 0.0, "avg_logprob": -0.2}]}

        def only_turbo(request):
            if b"whisper-large-v3-turbo" in request.content:
                return httpx.Response(200, json=ok)
            return httpx.Response(429, headers={"retry-after": "120"}, json={})

        text, calls = self.run_clip(only_turbo)
        self.assertEqual(text, "Tamam.")
        self.assertEqual(len(calls), 2)
        self.assertFalse(LANES.ready("whisper-large-v3"))
        # The cooled lane is skipped without spending a request.
        text, calls = self.run_clip(only_turbo)
        self.assertEqual(len(calls), 1)
        result, _ = self.run_clip(lambda request: httpx.Response(429, json={}))
        self.assertEqual(text, "Tamam.")
        LANES.reset()
        result, _ = self.run_clip(lambda request: httpx.Response(429, json={}))
        self.assertIsInstance(result, STTQuota)


class SecondEarTests(unittest.TestCase):
    """Emin olunmayan söz: ikinci motor, tarayıcının yazısı ve oyuncuya sorma kararı."""

    KEYS = {"GROQ_API_KEY": "fixture", "GEMINI_API_KEY": "fixture", "VAELTHAR_FREE_TIER": "gemini"}

    def setUp(self):
        from server_stt import LANES

        LANES.reset()
        self.addCleanup(LANES.reset)

    def hear(self, whisper, logprob=-0.2, gemini="", status=200, gemini_status=200, env=None, **fields):
        import httpx
        from server_stt import hear

        self.asked = []

        def answer(request):
            if "generativelanguage" in request.url.host:
                self.asked.append(("gemini", json.loads(request.content)))
                return httpx.Response(gemini_status, json={"steps": [{"content": [{"type": "text", "text": gemini}]}]})
            self.asked.append(("whisper", request.content.decode("utf-8", "ignore")))
            segment = {"text": whisper, "no_speech_prob": 0.0, "avg_logprob": logprob, "compression_ratio": 1.0}
            return httpx.Response(status, json={"text": whisper, "segments": [segment]})

        client = httpx.Client(transport=httpx.MockTransport(answer))
        with (
            patch.dict(os.environ, self.KEYS if env is None else env, clear=True),
            patch("server_stt.http_client", return_value=client),
        ):
            return hear(CLIP, "audio/webm", **fields)

    def test_a_clear_sentence_costs_one_request_and_is_not_asked(self):
        heard = self.hear("Kapıyı açıyorum.")
        self.assertEqual((heard.text, heard.sure), ("Kapıyı açıyorum.", True))
        self.assertEqual([name for name, _ in self.asked], ["whisper"])

    def test_the_doubtful_sentence_of_the_real_game_is_asked_with_the_better_reading_first(self):
        heard = self.hear("A Venom'u kesme.", -0.9, gemini="Efendim mi?")
        self.assertEqual(heard.text, "Efendim mi?")
        self.assertFalse(heard.sure)
        self.assertEqual(heard.options, ("A Venom'u kesme.",))

    def test_two_ears_that_agree_settle_it_without_a_question(self):
        self.assertTrue(self.hear("Efendim mi", -0.9, gemini="Efendim mi?").sure)
        settled = self.hear("A Venom'u kesme.", -0.9, gemini="Efendim mi?", second="efendim mi")
        self.assertEqual((settled.text, settled.sure), ("Efendim mi?", True))
        agreed = self.hear("Kapıyı aç", -0.9, second="kapıyı aç")
        self.assertTrue(agreed.sure)
        self.assertEqual([name for name, _ in self.asked], ["whisper"], "tarayıcı aynı şeyi duyduysa istek harcanmaz")

    def test_a_reading_with_the_opposite_meaning_is_asked(self):
        heard = self.hear("Tekneden giniyorum.", -0.40, gemini="Tekneye biniyorum.")
        self.assertEqual((heard.text, heard.sure), ("Tekneye biniyorum.", False))
        self.assertFalse(self.hear("İnmiyorum aşağı.", -0.40, gemini="İniyorum aşağı.").sure)
        for wrong, right in (  # ölçümde turbo'nun yazdıkları ve doğruları
            ("Efendimi?", "Efendim mi?"),
            ("Şu an neredeyiz de hemen?", "Şu an neredeyiz DM?"),
            ("Kimo?", "Kim o?"),
            ("Selma, St. Kimson,", "Selma, sen kimsin?"),
            ("Perceptions are atabili me.", "Perception zarı atabilir miyim?"),
        ):
            self.setUp()
            heard = self.hear(wrong, -0.40, gemini=right)
            self.assertEqual((heard.text, heard.sure), (right, True), wrong)

    def test_a_short_plain_answer_is_never_questioned(self):
        self.assertTrue(self.hear("Hayır.", -0.67).sure)
        self.assertEqual(len(self.asked), 1)

    def test_gemini_is_not_asked_more_than_its_minute_allows(self):
        for _ in range(4):
            heard = self.hear("Kapıya gidiyorum", -0.6, gemini="Kapıya gidiyorum.")
        self.assertEqual([name for name, _ in self.asked], ["whisper"])
        self.assertFalse(heard.sure)

    def test_gemini_is_only_used_when_its_free_plan_is_confirmed(self):
        heard = self.hear("A Venom'u kesme.", -0.9, gemini="x", env={"GROQ_API_KEY": "k", "GEMINI_API_KEY": "k"})
        self.assertEqual([name for name, _ in self.asked], ["whisper"])
        self.assertFalse(heard.sure)

    def test_gemini_takes_over_when_whisper_has_no_quota_left(self):
        heard = self.hear("", status=429, gemini="Kapıyı açıyorum.")
        self.assertEqual((heard.text, heard.sure), ("Kapıyı açıyorum.", True))

    def test_a_failing_second_ear_never_blocks_the_table(self):
        heard = self.hear("Kapıya gidiyorum.", -0.9, gemini_status=400)
        self.assertEqual((heard.text, heard.sure), ("Kapıya gidiyorum.", False))

    def test_names_on_the_stage_reach_both_engines(self):
        self.hear("Nesfar'a bakıyorum.", -0.9, gemini="Nesvar'a bakıyorum.", names=["Nesvar", "Yanan Rıhtım"])
        whisper, gemini = (sent for _, sent in self.asked)
        self.assertIn("DM, Nesvar, Yanan Rıhtım", whisper)
        words = gemini["generation_config"]["transcription_config"]["custom_vocabulary"]
        self.assertEqual(words[:3], ["DM", "Nesvar", "Yanan Rıhtım"])

    def test_misheard_names_and_dm_are_put_back(self):
        from server_stt import repair_names, repair_terms

        names = ("Nesvar", "Orlim", "Selma", "Varra")
        for said, right in (
            ("Nesfar'a güvenmiyorum.", "Nesvar'a güvenmiyorum."),
            ("Bana bak Nezvar.", "Bana bak Nesvar."),
            ("Varsa bana ver.", "Varsa bana ver."),
            ("Selam Selma!", "Selam Selma!"),
        ):
            self.assertEqual(repair_names(said, names), right)
        for said, right in (
            ("Şu an neredeyiz diyeyim.", "Şu an neredeyiz, DM."),
            ("Diyem kardeşim.", "DM kardeşim."),
            ("Çallıkların arasına gidiyorum.", "Çalılıkların arasına gidiyorum."),
            ("Ona nerede olduğunu diyeyim.", "Ona nerede olduğunu diyeyim."),
            ("Selma'ya nasılsın diyeyim.", "Selma'ya nasılsın diyeyim."),
            ("Ne diyeyim?", "Ne diyeyim?"),
            ("Nasıl diyeyim", "Nasıl diyeyim"),
        ):
            self.assertEqual(repair_terms(said), right)

    def test_the_clip_carries_only_names_this_player_already_sees(self):
        room = SttEndpointTests().room
        with TemporaryDirectory() as tmp, TestClient(room(tmp), base_url="http://localhost") as client:
            client.post("/api/join", json={"code": "lead"}).raise_for_status()
            with (
                patch.dict(os.environ, {"GROQ_API_KEY": "fixture"}, clear=True),
                patch("room_app.hear_clip", return_value=Heard("Efendim mi?", False, ("A Venom'u kesme.",))) as call,
            ):
                headers = {**ORIGIN, "content-type": "audio/webm", "x-vaelthar-heard": "efendim%20mi"}
                body = client.post("/api/stt", content=CLIP, headers=headers).json()
        self.assertEqual((body["sure"], body["options"]), (False, ["A Venom'u kesme."]))
        self.assertEqual(call.call_args.kwargs["second"], "efendim mi")
        names = call.call_args.kwargs["names"]
        self.assertIn("Darius", names)
        self.assertNotIn("Wenna", names)  # ikinci bölümün insanı; henüz tanışılmadı


def test_the_raw_words_of_every_engine_are_kept(monkeypatch):
    import server_stt

    monkeypatch.setattr(server_stt, "available", lambda: True)
    monkeypatch.setattr(server_stt, "_whisper", lambda *args: ("Şu an neredeyiz diyeyim?", -0.9, "whisper"))
    monkeypatch.setattr(server_stt, "_gemini", lambda *args: "Şu an neredeyiz, di em?")
    heard = server_stt.hear(b"\0" * 4000, "audio/webm", second="şu an neredeyiz")
    assert heard.raw == {
        "browser": "şu an neredeyiz",
        "whisper": "Şu an neredeyiz diyeyim?",
        "gemini": "Şu an neredeyiz, di em?",
    }
