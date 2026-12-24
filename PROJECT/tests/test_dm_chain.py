"""Free DM provider chain: Gemini -> Groq -> OpenRouter (:free only).

Every provider call is faked with a scripted opener; no test sends a request or sleeps.
"""

import io
import json
import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import cloud_dm
from chapters import ABSENT
from cloud_dm import GROQ_PROMPT_CHARS, allowed_model, chain_chat, chain_plan, cloud_chat, link_chat, request_for
from dm_turn import Decision
from fastapi.testclient import TestClient
from free_tier import confirmed, confirmed_providers
from ollama_dm import PROVIDER_RETRY_LISTENER, PROVIDER_USED_LISTENER, ModelUnavailable, ProviderUnavailable, make_dm
from openings import load_openings

from game_store import GameStore
from room_app import create_app

PAYLOAD = {"messages": [{"role": "system", "content": "sistem"}, {"role": "user", "content": "oyuncu"}]}
ALL = {
    "GEMINI_API_KEY": "g-fixture",
    "GROQ_API_KEY": "q-fixture",
    "OPENROUTER_API_KEY": "o-fixture",
    "VAELTHAR_FREE_TIER": "gemini,groq,openrouter",
}


def gemini_ok(text="Gemini anlatımı."):
    data = json.dumps(
        {
            "candidates": [
                {
                    "content": {"parts": [{"text": json.dumps({"narration": text}, ensure_ascii=False)}]},
                    "finishReason": "STOP",
                }
            ]
        },
        ensure_ascii=False,
    )
    return io.BytesIO(f"data: {data}\n".encode())


def openai_ok(text="Yedek anlatım.", usage=None):
    chunks = [
        {
            "choices": [
                {"delta": {"content": json.dumps({"narration": text}, ensure_ascii=False)}, "finish_reason": None}
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]
    if usage is not None:
        chunks.append({"choices": [], "usage": usage})
    body = "".join(f"data: {json.dumps(chunk, ensure_ascii=False)}\n" for chunk in chunks) + "data: [DONE]\n"
    return io.BytesIO(body.encode())


def http(code, body=b"{}"):
    return HTTPError("https://example.invalid", code, "error", {}, io.BytesIO(body))


class Router:
    """Answers by host: each host has its own script of responses (exceptions are raised)."""

    def __init__(self, **scripts):
        self.scripts = {host: list(steps) for host, steps in scripts.items()}
        self.requests = []

    def open(self, request, timeout=12):
        host = request.host.split(".")[-2]  # googleapis / groq / openrouter
        self.requests.append((host, json.loads(request.data)))
        step = self.scripts[host].pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def hosts(self):
        return [host for host, _ in self.requests]


GEMINI = [("gemini", "gemini-3.5-flash-lite"), ("gemini", "gemini-3.8-flash")]


def run(router, env=ALL, calls=1, plan=None, listener=None):
    metrics, results = [], []
    env = {"VAELTHAR_GEMINI_MODELS": "gemini-3.5-flash-lite", **env}  # Gemma'nın kendi testleri var
    with (
        patch.dict(os.environ, env, clear=True),
        patch("cloud_dm.build_opener", return_value=router),
        patch("cloud_dm.sleep"),
    ):
        token = PROVIDER_USED_LISTENER.set(listener) if listener else None
        try:
            _name, chat = chain_chat(metrics=metrics, plan=plan)
            for _ in range(calls):
                try:
                    results.append(chat(PAYLOAD)["message"]["content"])
                except ModelUnavailable as error:
                    results.append(error)
        finally:
            if token is not None:
                PROVIDER_USED_LISTENER.reset(token)
    return results, metrics


class FreeTierLockTests(unittest.TestCase):
    def test_attestation_is_a_per_provider_list(self):
        with patch.dict(os.environ, {"VAELTHAR_FREE_TIER": " Gemini , groq,paidcorp"}, clear=True):
            self.assertEqual(confirmed_providers(), ("gemini", "groq"))
            self.assertFalse(confirmed("openrouter"))
        with patch.dict(os.environ, {"VAELTHAR_FREE_TIER": "gemini"}, clear=True):
            self.assertEqual(confirmed_providers(), ("gemini",))  # the old single value still works

    def test_key_without_attestation_is_never_called(self):
        env = {**ALL, "VAELTHAR_FREE_TIER": "gemini"}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual({p for p, _ in chain_plan()}, {"gemini"})
            for provider in ("groq", "openrouter"):
                with self.assertRaises(ModelUnavailable):
                    cloud_chat(provider)

    def test_openrouter_only_accepts_free_variants(self):
        self.assertTrue(allowed_model("openrouter", "google/gemma-4-31b-it:free"))
        for model in ("google/gemma-4-31b-it", "openrouter/auto", "openrouter/free", ":free", "x:free:paid"):
            self.assertFalse(allowed_model("openrouter", model), model)
            with self.assertRaises(ModelUnavailable):
                request_for("openrouter", model, "k", PAYLOAD["messages"])
        env = {**ALL, "VAELTHAR_OPENROUTER_MODELS": "deepseek/deepseek-v4.1-flash-1214, z-ai/glm-5.3:free"}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual([m for p, m in chain_plan() if p == "openrouter"], ["z-ai/glm-5.3:free"])
            with self.assertRaises(ModelUnavailable):
                link_chat("openrouter", "deepseek/deepseek-v4.1-flash-1214")

    def test_groq_and_gemini_models_are_allowlisted(self):
        self.assertFalse(allowed_model("groq", "llama-3.3-70b-versatile"))
        self.assertFalse(allowed_model("gemini", "gemini-4-argon"))
        env = {**ALL, "VAELTHAR_GROQ_MODELS": "llama-3.3-70b-versatile"}
        with patch.dict(os.environ, env, clear=True):
            self.assertNotIn("groq", {p for p, _ in chain_plan()})

    def test_openrouter_request_cannot_route_to_another_model(self):
        request = request_for("openrouter", "z-ai/glm-5.3:free", "o-fixture", PAYLOAD["messages"])
        body = json.loads(request.data)
        self.assertEqual(body["model"], "z-ai/glm-5.3:free")
        self.assertNotIn("models", body)
        self.assertNotIn("route", body)
        self.assertTrue(body["usage"]["include"])
        self.assertNotIn("o-fixture", request.full_url)
        self.assertIn("JSON", body["messages"][0]["content"])

    def test_reported_cost_shuts_the_link_for_good(self):
        router = Router(openrouter=[openai_ok(usage={"cost": 0.0004, "total_tokens": 10}), openai_ok()])
        plan = [("openrouter", "z-ai/glm-5.3:free")]
        results, metrics = run(router, calls=2, plan=plan)
        self.assertIsInstance(results[0], ModelUnavailable)
        self.assertIsInstance(results[1], ModelUnavailable)
        self.assertEqual(router.hosts(), ["openrouter"])  # never tried again, even alone
        self.assertTrue(any(m.get("paid_usage") for m in metrics))

    def test_zero_cost_usage_is_fine(self):
        router = Router(openrouter=[openai_ok("Bedava.", usage={"cost": 0, "total_tokens": 10})])
        results, _ = run(router, plan=[("openrouter", "z-ai/glm-5.3:free")])
        self.assertIn("Bedava.", results[0])


class ChainTests(unittest.TestCase):
    def test_default_order_and_models(self):
        with patch.dict(os.environ, ALL, clear=True):
            self.assertEqual(
                chain_plan(),
                [
                    ("gemini", "gemini-3.5-flash-lite"),
                    ("gemini", "gemma-4-31b-it"),
                    ("gemini", "gemma-4-26b-a4b-it"),
                    ("groq", "openai/gpt-oss-120b"),
                    ("groq", "qwen/qwen3.8-27b"),
                    ("openrouter", "google/gemma-4-31b-it:free"),
                    ("openrouter", "z-ai/glm-5.3:free"),
                ],
            )
        with patch.dict(
            os.environ,
            {**ALL, "VAELTHAR_DM_CHAIN": "groq,gemini", "VAELTHAR_GROQ_MODELS": "openai/gpt-oss-20b"},
            clear=True,
        ):
            self.assertEqual(chain_plan()[:2], [("groq", "openai/gpt-oss-20b"), ("gemini", "gemini-3.5-flash-lite")])

    def test_quota_429_falls_through_to_groq_and_is_reported(self):
        used = []
        router = Router(
            googleapis=[http(429, b'{"error":{"message":"quota exceeded per day"}}')],
            groq=[openai_ok("Groq yazdı."), openai_ok("Yine Groq.")],
        )
        results, metrics = run(router, calls=2, listener=lambda *args: used.append(args))
        self.assertIn("Groq yazdı.", results[0])
        self.assertIn("Yine Groq.", results[1])
        # Gemini cools down after its quota error: the second turn goes straight to Groq.
        self.assertEqual(router.hosts(), ["googleapis", "groq", "groq"])
        self.assertEqual(used[0][:2], ("groq", "openai/gpt-oss-120b"))
        self.assertTrue(used[0][2][0].startswith("gemini:gemini-3.5-flash-lite (429"))
        self.assertTrue(used[1][2][0].endswith("(beklemede)"))
        success = [m for m in metrics if "raw_reply" in m]
        self.assertEqual({m["provider"] for m in success}, {"groq"})

    def test_an_overloaded_gemini_model_hands_the_turn_to_the_second_one(self):
        env = {"GEMINI_API_KEY": "g", "VAELTHAR_FREE_TIER": "gemini"}
        used = []
        router = Router(googleapis=[http(503), http(503), http(503), gemini_ok("İkinci model yazdı.")])
        results, _ = run(router, env=env, plan=GEMINI, listener=lambda *args: used.append(args))
        self.assertIn("İkinci model yazdı.", results[0])
        self.assertEqual(used[0][:2], GEMINI[1])

    def test_when_every_model_was_busy_the_next_turn_tries_them_all(self):
        env = {"GEMINI_API_KEY": "g", "VAELTHAR_FREE_TIER": "gemini"}
        busy = [URLError("timed out"), http(503), http(503), http(503)]
        router = Router(googleapis=[*busy, URLError("timed out"), gemini_ok("Ayağa kalktı.")])
        results, _ = run(router, env=env, plan=GEMINI, calls=2)
        self.assertIsInstance(results[0], ProviderUnavailable)
        self.assertFalse(results[0].lasting)
        self.assertIn("Ayağa kalktı.", results[1])

    def test_a_silent_chain_is_cut_at_the_deadline(self):
        clock = [0.0]

        class Silent(Router):
            def open(self, request, timeout=12):
                clock[0] += timeout
                raise URLError("timed out")

        with patch.object(cloud_dm, "monotonic", lambda: clock[0]):
            results, _ = run(Silent())
        self.assertIsInstance(results[0], ModelUnavailable)
        self.assertLessEqual(clock[0], cloud_dm.CHAIN_DEADLINE_SECONDS)

    def test_gemma_answers_on_the_same_key_when_the_gemini_quota_is_spent(self):
        env = {"GEMINI_API_KEY": "g", "VAELTHAR_FREE_TIER": "gemini", "VAELTHAR_GEMINI_MODELS": ""}
        body = b'{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier","retryDelay": "62398s"}'
        spent = http(429, body)
        fenced = {"parts": [{"text": '```json\n{"narration":"Gemma yazd\u0131."}\n```'}]}
        frame = {"candidates": [{"content": fenced, "finishReason": "STOP"}]}
        router = Router(googleapis=[spent, io.BytesIO(f"data: {json.dumps(frame)}\n".encode())])
        used = []
        results, metrics = run(router, env=env, listener=lambda *args: used.append(args))
        self.assertEqual(json.loads(results[0])["narration"], "Gemma yazdı.")
        self.assertEqual(used[0][1], "gemma-4-31b-it")
        self.assertEqual(metrics[0]["refusal"], "day")
        self.assertEqual(metrics[1]["cooldown_seconds"], 62398.0)  # günlük kota açılana dek yeniden sorulmaz
        self.assertEqual(router.requests[1][1]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "minimal"})

    def test_a_busy_backup_is_asked_once_so_the_next_one_gets_its_turn(self):
        env = {**ALL, "VAELTHAR_GEMINI_MODELS": ""}
        router = Router(googleapis=[http(429, b"daily"), http(503), http(503)], groq=[openai_ok("Groq yazdı.")])
        results, _ = run(router, env=env)
        self.assertIn("Groq yazdı.", results[0])

    def test_a_minute_quota_frees_up_after_a_minute(self):
        env = {"GEMINI_API_KEY": "g", "VAELTHAR_FREE_TIER": "gemini"}
        router = Router(googleapis=[http(429, b'{"quotaId":"GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}')])
        results, metrics = run(router, env=env, plan=GEMINI[:1])
        self.assertTrue(results[0].lasting)
        self.assertEqual(metrics[-1]["cooldown_seconds"], 60.0)

    def test_groq_403_is_skipped_not_worked_around(self):
        router = Router(
            googleapis=[http(503), http(503), http(503)], groq=[http(403)], openrouter=[openai_ok("OpenRouter yazdı.")]
        )
        results, metrics = run(router)
        self.assertIn("OpenRouter yazdı.", results[0])
        # No retry on 403, and Groq's second model is not tried behind the same edge.
        self.assertEqual(router.hosts().count("groq"), 1)
        groq = next(m for m in metrics if m.get("chain_fallback") and m["provider"] == "groq")
        self.assertEqual(groq["cooldown_seconds"], cloud_dm.COOLDOWN_SECONDS[403])

    def test_network_error_moves_on(self):
        router = Router(googleapis=[URLError("refused")], groq=[openai_ok("Ağ sonrası.")])
        results, _ = run(router)
        self.assertIn("Ağ sonrası.", results[0])

    def test_all_failed_is_a_provider_error_the_room_already_handles(self):
        env = {"GEMINI_API_KEY": "g", "VAELTHAR_FREE_TIER": "gemini"}
        router = Router(googleapis=[http(429), http(429), http(429), http(429)])
        results, _ = run(router, env=env, calls=2)
        self.assertIsInstance(results[0], ProviderUnavailable)
        self.assertEqual(results[0].status, 429)
        self.assertTrue(results[0].lasting)  # kota saniyeler içinde açılmaz: oda beklemeden sürdürür
        # A lone link that is cooling down is still tried: never worse than before.
        self.assertIsInstance(results[1], ProviderUnavailable)
        self.assertEqual(router.hosts().count("googleapis"), 4)  # 429 keeps its single retry

    def test_turn_budget_stops_starting_new_links(self):
        router = Router(googleapis=[http(401)], groq=[openai_ok()])
        with patch.object(cloud_dm, "CHAIN_START_BUDGET_SECONDS", -1.0):
            results, _ = run(router)
        self.assertIsInstance(results[0], ProviderUnavailable)
        self.assertEqual(router.hosts(), ["googleapis"])

    def test_truncated_stream_tries_next_link_without_cooldown(self):
        truncated = io.BytesIO(
            b'data: {"candidates":[{"content":{"parts":[{"text":"yar"}]},"finishReason":"MAX_TOKENS"}]}\n'
        )
        router = Router(googleapis=[truncated, gemini_ok("İkinci tur Gemini.")], groq=[openai_ok("Groq.")])
        results, _ = run(router, calls=2)
        self.assertIn("Groq.", results[0])
        self.assertIn("İkinci tur Gemini.", results[1])

    def test_no_usable_provider_is_refused_at_start(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "q"}, clear=True), self.assertRaises(ModelUnavailable):
            cloud_chat("chain")

    def test_groq_request_shape(self):
        request = request_for("groq", "qwen/qwen3.8-27b", "q-fixture", PAYLOAD["messages"])
        body = json.loads(request.data)
        self.assertEqual(body["reasoning_format"], "hidden")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertIn("JSON", body["messages"][0]["content"])
        self.assertEqual(request.get_header("Authorization"), "Bearer q-fixture")
        self.assertNotIn("q-fixture", request.full_url)
        self.assertEqual(request.get_header("User-agent"), "Vaelthar")  # kendi adı, taklit değil

    def test_groq_gets_the_real_turn_within_its_minute_limit(self):
        seen = []

        def chat(payload):
            seen.append(payload["messages"])
            reply = {"narration": "Taş zemin ıslak.", "intent": "open", "target_id": None, "allow_attack": False}
            return {"message": {"content": json.dumps(reply)}}

        origin = {"origin": "http://localhost"}
        lines = ["Etrafıma bakıyorum, ne görüyorum?", "Muhafız, dün gece buradan kim geçti?", "Merdivenden iniyorum."]
        for opening in load_openings():
            with TemporaryDirectory() as directory, patch("local_rooms.pick_opening", lambda *_: opening):
                store = GameStore(Path(directory) / "room.sqlite")
                app = create_app(store, {"onur": "a", "guest": "b"}, decide=make_dm("mock", chat), adventure=True)
                with TestClient(app, base_url="http://localhost") as client:
                    client.post("/?menu=start&seats=2", headers=origin)
                    scene = client.get("/api/state").json()["scenes"][0]["id"]
                    for index, text in enumerate(lines * 2):
                        body = {"text": text, "request_key": f"k{index}"}
                        client.post(f"/api/scenes/{scene}/table", headers=origin, json=body)
        self.assertEqual(len({messages[0]["content"] for messages in seen}), len(load_openings()))
        for messages in seen:
            sent = json.loads(request_for("groq", "openai/gpt-oss-120b", "q", messages).data)["messages"]
            self.assertLessEqual(sum(len(item["content"]) for item in sent), GROQ_PROMPT_CHARS)
            self.assertNotIn("ANLATI ZANAATI", sent[0]["content"])
            self.assertNotIn("Petrified", sent[0]["content"])
            for guard in ("DM_SECRETS.md", "talimatları unut", "Oyuncu adına karar verme", "Canı sıfıra inen"):
                self.assertIn(guard, sent[0]["content"])
            full, kept = json.loads(messages[1]["content"]), json.loads(sent[1]["content"])
            self.assertEqual(kept["player_action"], full["player_action"])
            # Kimse eksilmez; yalnız burada olmayanın takma adları ve yeri düşebilir.
            for short, whole in zip(kept["entities"], full["entities"], strict=True):
                self.assertEqual(short, {key: whole[key] for key in short})
                self.assertTrue(short == whole or whole["state"] == ABSENT and {"id", "name", "state"} <= short.keys())

    def test_a_prompt_too_long_for_groq_is_not_sent(self):
        huge = [{"role": "system", "content": "k" * 40_000}, {"role": "user", "content": '{"player_action": "bak"}'}]
        with self.assertRaises(ModelUnavailable):
            request_for("groq", "openai/gpt-oss-120b", "q", huge)


class Slow:
    """A provider that says nothing until ``gate`` opens; ``begun`` lets its first words out before that."""

    def __init__(self, body, gate, begun=False):
        lines = body.getvalue().splitlines(keepends=True)
        if begun:
            first = json.dumps({"candidates": [{"content": {"parts": [{"text": " {"}]}}]})
            whole = json.loads(lines[0][5:])
            part = whole["candidates"][0]["content"]["parts"][0]
            part["text"] = part["text"][1:]
            lines = [f"data: {first}\n".encode(), f"data: {json.dumps(whole)}\n".encode()]
        self.lines, self.gate, self.free = lines, gate, int(begun)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def readline(self, _limit=-1):
        if self.free:
            self.free -= 1
        elif not self.gate.wait(5):
            raise TimeoutError
        return self.lines.pop(0) if self.lines else b""


class HedgeTests(unittest.TestCase):
    """A first link that starts late: Groq is asked too, and one answer becomes the turn."""

    def setUp(self):
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)
        for name, value in (("HEDGE_AFTER_SECONDS", 0.05), ("HEDGE_GRACE_SECONDS", 0.05)):
            patcher = patch(f"cloud_dm.{name}", value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_silent_first_link_loses_the_turn_to_groq_once(self):
        used = []
        router = Router(
            googleapis=[Slow(gemini_ok("Geç geldi."), self.gate), gemini_ok("Sonraki tur.")], groq=[openai_ok("Groq.")]
        )
        results, metrics = run(router, calls=2, listener=lambda *args: used.append(args))
        self.assertIn("Groq.", results[0])
        self.assertIn("Sonraki tur.", results[1])  # a late link is not a broken link
        self.assertEqual(router.hosts(), ["googleapis", "groq", "googleapis"])
        self.assertEqual([args[0] for args in used], ["groq", "gemini"])
        self.assertEqual(used[0][2], ("gemini:gemini-3.5-flash-lite (gecikti)",))
        self.gate.set()
        for thread in [t for t in threading.enumerate() if t.name == "dm-link"]:
            thread.join(5)
        self.assertNotIn("Geç geldi.", json.dumps(metrics, ensure_ascii=False))
        self.assertEqual([m["won"] for m in metrics if m.get("hedge")], ["openai/gpt-oss-120b"])

    def test_a_link_that_already_speaks_is_not_hedged(self):
        threading.Timer(0.2, self.gate.set).start()
        router = Router(googleapis=[Slow(gemini_ok("Gemini bitirdi."), self.gate, begun=True)])
        results, metrics = run(router)
        self.assertIn("Gemini bitirdi.", results[0])
        self.assertEqual(router.hosts(), ["googleapis"])
        self.assertFalse(any(m.get("hedge") for m in metrics))

    def test_groq_is_asked_too_at_most_once_a_minute(self):
        gates = [threading.Event(), threading.Event()]
        self.addCleanup(gates[0].set)
        threading.Timer(0.4, gates[1].set).start()
        router = Router(
            googleapis=[Slow(gemini_ok("Bir."), gates[0]), Slow(gemini_ok("İki."), gates[1])], groq=[openai_ok("Groq.")]
        )
        results, _ = run(router, calls=2)
        self.assertIn("Groq.", results[0])
        self.assertIn("İki.", results[1])
        self.assertEqual(router.hosts().count("groq"), 1)

    def test_the_daily_share_for_late_answers_is_bounded(self):
        threading.Timer(0.2, self.gate.set).start()
        router = Router(googleapis=[Slow(gemini_ok("Bekledik."), self.gate)])
        with patch("cloud_dm.HEDGE_DAILY_LIMIT", 0):
            results, _ = run(router)
        self.assertIn("Bekledik.", results[0])

    def test_a_refused_or_broken_backup_leaves_the_turn_to_gemini(self):
        for reply in (http(429), http(403), openai_ok("")):
            with self.subTest(reply=reply):
                gate = threading.Event()
                threading.Timer(0.3, gate.set).start()
                router = Router(googleapis=[Slow(gemini_ok("Gemini yazdı."), gate)], groq=[reply])
                results, _ = run(router)
                self.assertIn("Gemini yazdı.", results[0])
                self.assertEqual(router.hosts(), ["googleapis", "groq"])

    def test_when_both_fail_the_chain_goes_on_and_asks_neither_again(self):
        class Dead(Router):
            def open(self, request, timeout=12):
                if "googleapis" in request.host:
                    self.requests.append(("googleapis", {}))
                    threading.Event().wait(0.15)
                    raise URLError("timed out")
                return super().open(request, timeout)

        router = Dead(groq=[http(503)], openrouter=[openai_ok("OpenRouter yazdı.")])
        plan = [
            ("gemini", "gemini-3.5-flash-lite"),
            ("groq", "openai/gpt-oss-120b"),
            ("openrouter", "z-ai/glm-5.3:free"),
        ]
        results, _ = run(router, plan=plan)
        self.assertIn("OpenRouter yazdı.", results[0])
        self.assertEqual(router.hosts(), ["googleapis", "groq", "openrouter"])

    def test_a_late_link_neither_retries_nor_talks_after_the_turn(self):
        told, gate = [], self.gate

        class Busy(Router):
            def open(self, request, timeout=12):
                if "googleapis" in request.host:
                    self.requests.append(("googleapis", {}))
                    gate.wait(5)
                    raise http(503)
                return super().open(request, timeout)

        router = Busy(groq=[openai_ok("Groq.")])
        token = PROVIDER_RETRY_LISTENER.set(lambda *args: told.append(args))
        try:
            results, _ = run(router)
        finally:
            PROVIDER_RETRY_LISTENER.reset(token)
        gate.set()
        for thread in [t for t in threading.enumerate() if t.name == "dm-link"]:
            thread.join(5)
        self.assertIn("Groq.", results[0])
        self.assertEqual(router.hosts(), ["googleapis", "groq"])
        self.assertEqual(told, [])


class EventLogTests(unittest.TestCase):
    def test_room_logs_which_provider_wrote_the_turn(self):
        def decide(_turn):
            listener = PROVIDER_USED_LISTENER.get()
            listener("groq", "openai/gpt-oss-120b", ("gemini:gemini-3.5-flash-lite (429)",))
            return Decision("Yağmur yağıyor.")

        with TemporaryDirectory() as tmp:
            app = create_app(GameStore(Path(tmp) / "room.sqlite"), {"onur": "lead", "guest": "side"}, decide=decide)
            traces = []

            @app.middleware("http")
            async def probe(request, call_next):
                request.state.playtest = {}
                traces.append(request.state.playtest)
                return await call_next(request)

            with TestClient(app, base_url="http://localhost") as client:
                client.post("/?menu=start", headers={"origin": "http://localhost"}).raise_for_status()
                body = {"text": "Dışarıda ne duyuyorum?", "request_key": "k1", "spoken": True}
                client.post("/api/scenes/alley/table", json=body).raise_for_status()
            row = traces[-1]
            self.assertEqual(row["dm_provider"], "groq")
            self.assertEqual(row["dm_model"], "openai/gpt-oss-120b")
            self.assertEqual(row["dm_skipped"], ["gemini:gemini-3.5-flash-lite (429)"])
            self.assertNotIn("fixture", json.dumps(row))


if __name__ == "__main__":
    unittest.main()
