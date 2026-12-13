import json
import unittest
from dataclasses import replace
from fractions import Fraction

from d20_odds import AttackOdds
from dm_turn import TurnContext
from game_store import Scene
from ollama_dm import ModelUnavailable, make_dm


class OllamaDMTests(unittest.TestCase):
    def turn(self, action):
        return TurnContext("Bu duruma göre şu an ne yapılmalı?", Scene("vaelthar", "camp", "session", "alley"),
                           action, False, AttackOdds(Fraction(1, 2), Fraction(1, 20)), ())

    def test_three_unexpected_plans_get_context_without_authorizing_attacks(self):
        plans = {
            "Çanı çalıp Selma ile geçici tahliye anlaşması öneriyorum.": "Selma çanı inceleyip uyarıyı üstlenebileceğini söylüyor.",
            "Feneri söndürüp dere yatağını dinliyorum.": "Karanlıkta dere yatağından boğuk bir çınlama geliyor.",
            "Darius'u halkı uyarmaya gönderip ana kapıyı açık tutmayı öneriyorum.": "Darius uyarıya razı, Selma ise kapının güvenliğini soruyor.",
        }
        def chat(request):
            context = json.loads(request["messages"][1]["content"])
            self.assertIn("Darius", request["messages"][0]["content"])
            self.assertEqual(context["question"], "Bu duruma göre şu an ne yapılmalı?")
            self.assertIsNone(context["attack_odds_for_dm"])
            return {"message": {"content": json.dumps({
                "narration": plans[context["player_action"]], "allow_attack": True,
                "intent": context["intent"], "target_id": context["target_id"],
            })}}
        decide = make_dm("test-model", chat)
        for action, reply in plans.items():
            with self.subTest(action=action):
                decision = decide(self.turn(action))
                self.assertEqual(decision.narration, reply)
                self.assertFalse(decision.allow_attack)

    def test_rejects_invalid_output_and_numeric_narration(self):
        for raw in ("wrong", '{"narration":"HP 4","allow_attack":true}'):
            decide = make_dm("test", lambda _payload: {"message": {"content": raw}})
            with self.assertRaises(ModelUnavailable):
                decide(self.turn("Hedefe saldırıyorum"))

    def test_spoken_turn_keeps_addressee_as_context_and_table_reply_has_no_action(self):
        turn = replace(self.turn("Orayı bi daha anlatır mısın?"), spoken=True, player="onur",
                       recent_dialogue=(("onur", "Darius, ipi nerede buldun?"), ("dm", "Darius ipi gösteriyor.")))
        def chat(request):
            context = json.loads(request["messages"][1]["content"])
            self.assertEqual(context["previous_explicit_addressee"], "companion_darius")
            return {"message": {"content": json.dumps({
                "narration": "Darius ipin yerini gösterdi.", "intent": "out_of_character",
                "target_id": None, "allow_attack": False, "adventure_move": "signal",
            })}}
        result = make_dm("test", chat)(turn)
        self.assertFalse(result.allow_attack)
        self.assertIsNone(result.adventure_move)

    def test_spoken_question_asks_before_assigning_an_unaddressed_npc(self):
        for text in ("Bunu nasıl çözüyorsunuz, biraz açar mısın?", "Çanı niye tutmuyor, biraz anlatır mısın?", "Şey, biz dereye..."):
            turn = replace(self.turn(text), spoken=True, player="onur")
            for kind, target in (("question", "companion_darius"), ("out_of_character", None)):
                with self.subTest(text=text, kind=kind):
                    reply = {
                        "narration": "Darius öne eğiliyor. “Düğümü ben çözerim.”",
                        "intent": kind, "target_id": target, "allow_attack": False,
                    }
                    decision = make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(turn)
                    self.assertTrue(decision.narration.endswith("?"))
                    self.assertFalse(decision.allow_attack)
                    self.assertIsNone(decision.adventure_move)

    def test_spoken_followup_can_keep_an_established_npc_and_dm_can_quote_history(self):
        history = (("onur", "Darius, tünel güvenli mi?"), ("dm", "Darius, “Su çok hızlı.” diyor."))
        turn = replace(self.turn("Peki niye?"), spoken=True, player="onur", recent_dialogue=history)
        for kind, target, narration in (
            ("question", "companion_darius", "Darius, “Yağmur çok şiddetli.” diye açıklıyor."),
            ("out_of_character", None, "Darius az önce “Su çok hızlı.” dedi."),
        ):
            with self.subTest(kind=kind):
                reply = {"narration": narration, "intent": kind, "target_id": target, "allow_attack": False}
                # The repeated quote is allowed even without an established NPC addressee.
                current = replace(turn, recent_dialogue=history[1:]) if kind == "out_of_character" else turn
                decision = make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(current)
                self.assertEqual(decision.narration, narration)

    def test_dm_prompt_does_not_request_a_hearing_confirmation_for_every_table_reply(self):
        turn = replace(self.turn("DM, geçitten hangi ses geliyor?"), spoken=True)

        def chat(request):
            self.assertNotIn("Oyuncuyu duyduğunu", request["messages"][0]["content"])
            reply = {"narration": "Geçitten suyun sesi geliyor.", "intent": "out_of_character",
                     "target_id": None, "allow_attack": False}
            return {"message": {"content": json.dumps(reply)}}

        self.assertEqual(make_dm("fixture", chat)(turn).narration, "Geçitten suyun sesi geliyor.")

    def test_scene_questions_distinguish_established_facts_from_improvisation(self):
        captured = []

        def chat(request):
            captured.append(json.loads(request["messages"][1]["content"]))
            return {"message": {"content": json.dumps({
                "narration": "İçeride bir yolcu var.", "intent": "question",
                "target_id": None, "allow_attack": False,
            })}}

        decide = make_dm("fixture", chat)
        decide(replace(self.turn("Anlatıcı, içerideki ses kime ait?"), spoken=True))
        decide(self.turn("Fenerimi söndürüp dereye yaklaşıyorum."))
        self.assertIn("doğrulanmış", captured[0]["answer_scope"])
        self.assertIn("henüz bilinmediğini", captured[0]["answer_scope"])
        self.assertNotIn("answer_scope", captured[1])

    def test_invalid_spoken_correction_asks_without_committing(self):
        turn = replace(self.turn("Yok yok, şunu demek istedim..."), spoken=True)
        result = make_dm("test", lambda _: {"message": {"content": "{}"}})(turn)
        self.assertTrue(result.narration.endswith("?"))
        self.assertFalse(result.allow_attack)
        self.assertIsNone(result.adventure_move)

    def test_bystander_may_react_to_scene_without_becoming_defender(self):
        def decision(narration):
            reply = {"narration": narration, "intent": "action", "target_id": "opponent_bandit", "allow_attack": True}
            return make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(
                self.turn("Hayduda saldırıyorum.")
            )
        safe = decision("Haydut bıçağını sıkıca kavrıyor. Selma yükselen suya doğru bir adım atıyor.")
        self.assertTrue(safe.allow_attack)
        self.assertEqual(safe.target_id, "opponent_bandit")
        with self.assertRaises(ModelUnavailable):
            decision("Haydut geri adım atıyor. Selma saldırıyı karşılamak için kılıcını kaldırıyor.")
