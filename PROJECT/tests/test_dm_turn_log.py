"""DM tur kaydı: her karar için model/sağlayıcı, süre, token, yedek ve hata satırı."""

import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import cloud_dm
import dm_turn_log
from dm_turn import Decision
from fastapi.testclient import TestClient
from ollama_dm import ProviderUnavailable

from game_store import GameStore
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}


class FakeMemory:
    def __init__(self, ident):
        self.id = ident


class FakeTurn:
    class scene:
        session_id = "s1"
        scene_id = "alley"

    message_id = 7
    memories = (FakeMemory(3), FakeMemory(9))
    character_memory = {
        "current_character": {"secret": "GİZLİ SIR"},
        "npc_remembers": {"selma": [{"id": 12, "summary": "söz verdi"}]},
        "callback_candidates": [{"id": 4}, {"id": 12}],
    }
    player = "onur"
    spoken = False


class TurnLogTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "logs" / "dm_turns.jsonl"
        self.log = dm_turn_log.TurnLog(self.path)

    def rows(self):
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def test_cloud_turn_records_provider_tokens_attempts_and_timing(self):
        def decide(turn):
            dm_turn_log.METRICS_SINK.append({"http_status": 503, "elapsed_seconds": 0.2})
            dm_turn_log.METRICS_SINK.append(
                {
                    "first_text_seconds": 0.8,
                    "total_seconds": 1.2,
                    "raw_reply": "GİZLİ YANIT",
                    "attempts": 2,
                    "provider": "gemini",
                    "model": "gemini-3.5-flash-lite",
                    "usage": {"promptTokenCount": 900, "candidatesTokenCount": 60, "totalTokenCount": 960},
                }
            )
            return Decision("Sis kalınlaşıyor.")

        recorded = dm_turn_log.record_turns(decide, self.log, configured="cloud:gemini")
        self.assertEqual(recorded(FakeTurn).narration, "Sis kalınlaşıyor.")
        [row] = self.rows()
        self.assertEqual(row["outcome"], "ok")
        self.assertEqual((row["provider"], row["model"]), ("gemini", "gemini-3.5-flash-lite"))
        self.assertEqual(row["tokens"], {"input": 900, "output": 60, "total": 960})
        self.assertEqual(row["attempts"], 2)
        self.assertEqual(row["first_text_ms"], 800.0)
        self.assertEqual(row["provider_failures"], [{"http_status": 503}])
        self.assertEqual((row["session"], row["scene"], row["message"]), ("s1", "alley", 7))
        self.assertGreaterEqual(row["duration_ms"], 0)
        self.assertEqual(row["memory_ids"], [3, 9])
        self.assertEqual(row["decision_ids"], [4, 12])
        self.assertEqual(len(row["prompt_version"]), 12)
        self.assertEqual(len(row["turn"]), 12)
        # Ham model yanıtı ve oyuncu metni kayda girmez.
        logged = self.path.read_text(encoding="utf-8")
        self.assertNotIn("GİZLİ", logged)
        self.assertNotIn("söz verdi", logged)

    def test_real_gemini_transport_fills_the_row_through_the_sink(self):
        from cloud_dm import cloud_chat

        sse = json.dumps(
            {
                "candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 5, "totalTokenCount": 55},
            }
        )
        calls = []

        class FakeOpener:
            def open(self, _req, timeout=12):
                calls.append(1)
                if len(calls) == 1:
                    raise HTTPError("https://example.invalid", 503, "Busy", None, None)
                return io.BytesIO(f"data: {sse}\n".encode())

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VAELTHAR_FREE_TIER": "gemini"}, clear=True),
            patch("cloud_dm.build_opener", return_value=FakeOpener()),
            patch("cloud_dm.sleep"),
        ):
            model, chat = cloud_chat("gemini", metrics=dm_turn_log.METRICS_SINK)

            def decide(turn):
                chat({"messages": [{"content": "s"}, {"content": "p"}]})
                return Decision("Sis.")

            dm_turn_log.record_turns(decide, self.log, configured="cloud:gemini")(FakeTurn)
        [row] = self.rows()
        self.assertEqual(row["tokens"], {"input": 50, "output": 5, "total": 55})
        self.assertEqual(row["attempts"], 2)
        self.assertEqual(row["provider_failures"][0]["http_status"], 503)

    def test_a_raced_chain_answer_reaches_the_table_through_the_sink(self):
        """26.12: yedekli zincirin cevabı kayda yazılırken çöküyordu; oyuncu hiç cevap alamadı."""

        def link(provider, model, _metrics=None):
            def chat(_payload, _started=None, _timeout=0, _tries=1, leg=None):
                leg.metrics.append({"total_seconds": 1.2, "provider": provider, "model": model})
                return {"message": {"content": '{"narration": "Lamba yanıyor."}'}}

            return model, chat

        with patch("cloud_dm.link_chat", link):
            _, chat = cloud_dm.chain_chat(metrics=dm_turn_log.METRICS_SINK, plan=[("gemini", "a"), ("groq", "b")])
        answer = dm_turn_log.record_turns(lambda _turn: chat({}), self.log, configured="cloud:chain")(FakeTurn())
        self.assertIn("Lamba", answer["message"]["content"])
        self.assertEqual([(r["outcome"], r["provider"], r["model"]) for r in self.rows()], [("ok", "gemini", "a")])

    def test_fallback_and_errors_are_recorded_and_errors_still_raise(self):
        recorded = dm_turn_log.record_turns(
            lambda turn: Decision("Yerel.", fallback=True), self.log, configured="cloud:gemini"
        )
        recorded(FakeTurn)

        def broken(turn):
            raise ProviderUnavailable("yoğun", status=503, attempts=3)

        with self.assertRaises(ProviderUnavailable):
            dm_turn_log.record_turns(broken, self.log, configured="cloud:gemini")(FakeTurn)
        fallback, error = self.rows()
        self.assertEqual(fallback["outcome"], "fallback")
        self.assertEqual(
            (error["outcome"], error["error"], error["error_status"], error["error_attempts"]),
            ("error", "ProviderUnavailable", 503, 3),
        )

    def test_metrics_outside_a_turn_are_dropped_and_openai_usage_is_read(self):
        dm_turn_log.METRICS_SINK.append({"total_seconds": 1})  # tur yok: sessizce atılır
        self.assertEqual(
            dm_turn_log.tokens_from({"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}),
            {"input": 5, "output": 2, "total": 7},
        )
        self.assertEqual(dm_turn_log.tokens_from(None), {})

    def test_chain_listener_names_the_link_that_wrote_the_turn(self):
        listener = dm_turn_log._provider_listener()
        if listener is None:
            self.skipTest("Sağlayıcı zinciri (PROVIDER_USED_LISTENER) bu dalda yok")

        def decide(turn):
            listener.get()("groq", "qwen", ("gemini:flash",))
            return Decision("Sis.")

        dm_turn_log.record_turns(decide, self.log, configured="cloud:chain")(FakeTurn)
        [row] = self.rows()
        self.assertEqual((row["provider"], row["model"], row["skipped"]), ("groq", "qwen", ["gemini:flash"]))

    def test_summary_reports_percentiles_tokens_and_rates(self):
        rows = [
            {
                "duration_ms": d,
                "outcome": "ok",
                "provider": "gemini",
                "model": "m",
                "tokens": {"total": 10},
                "attempts": 1,
            }
            for d in (100, 200, 300, 400)
        ]
        rows.append(
            {
                "duration_ms": 5000,
                "outcome": "error",
                "error": "ProviderUnavailable",
                "error_status": 503,
                "configured": "cloud:gemini",
                "attempts": 3,
            }
        )
        summary = dm_turn_log.summarize(rows)
        self.assertEqual(summary["turns"], 5)
        self.assertEqual(summary["duration_ms"]["p50"], 300)
        self.assertEqual(summary["duration_ms"]["max"], 5000)
        self.assertEqual(summary["tokens"], {"total": 40})
        self.assertEqual(summary["errors"], {"ProviderUnavailable(503)": 1})
        self.assertEqual(summary["retried_turns"], 1)

    def test_room_turn_writes_one_row_with_the_table_message_id(self):
        with TemporaryDirectory() as directory:
            decide = dm_turn_log.record_turns(lambda turn: Decision("Yağmur yağıyor."), self.log, configured="local")
            app = create_app(GameStore(Path(directory) / "t.sqlite"), {"onur": "lead", "guest": "side"}, decide=decide)
            with TestClient(app, base_url="http://localhost") as client:
                client.post("/?menu=start", headers=ORIGIN).raise_for_status()
                entry = client.post(
                    "/api/scenes/alley/table", json={"text": "Dışarıda ne duyuyorum?", "request_key": "k1"}
                ).json()
        [row] = self.rows()
        self.assertEqual(row["message"], entry["id"])
        self.assertEqual(row["outcome"], "ok")


if __name__ == "__main__":
    unittest.main()


def test_repetition_retry_is_counted_for_the_metrics_panel(tmp_path):
    """Kalıp tekrarı yeniden denemesi satıra ``repeated`` yazar; denetim reddi sayılmaz."""
    import json as _json

    from ollama_dm import make_dm

    from PROJECT import golden_conversations as golden

    log = dm_turn_log.TurnLog(tmp_path / "dm_turns.jsonl")
    first = {
        "narration": "Fener titriyor, çanın ipi rüzgârda sallanıyor.",
        "intent": "action",
        "target_id": None,
        "allow_attack": False,
    }
    fresh = {
        "narration": "Taşların arasından ince bir ıslık geliyor.",
        "intent": "action",
        "target_id": None,
        "allow_attack": False,
    }
    step = {"player": "Etrafa bakıyorum.", "model_reply": [first, fresh]}
    turn = golden.build_turn(step, [("dm", first["narration"])], {})
    decide = dm_turn_log.record_turns(make_dm("x", golden._scripted_chat([first, fresh], [])), log)
    decide(turn)
    row = log.rows[0]
    assert row["repeated"] is True and "audit" not in row
    assert row["repeat_kinds"] == ["repetition"]
    summary = dm_turn_log.summarize(log.rows)
    assert summary["repeated_turns"] == 1 and summary["audit_retried_turns"] == 0
    assert _json.loads((tmp_path / "dm_turns.jsonl").read_text(encoding="utf-8"))["repeated"] is True
