import json
import unittest
from dataclasses import replace
from fractions import Fraction

from d20_odds import AttackOdds
from dm_turn import TurnContext
from ollama_dm import ModelUnavailable, make_dm

from game_store import Scene


class OllamaDMTests(unittest.TestCase):
    def turn(self, action):
        return TurnContext(
            "Bu duruma göre şu an ne yapılmalı?",
            Scene("vaelthar", "camp", "session", "alley"),
            action,
            False,
            AttackOdds(Fraction(1, 2), Fraction(1, 20)),
            (),
        )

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
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": plans[context["player_action"]],
                            "allow_attack": True,
                            "intent": context["intent"],
                            "target_id": context["target_id"],
                        }
                    )
                }
            }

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
        turn = replace(
            self.turn("Orayı bi daha anlatır mısın?"),
            spoken=True,
            player="onur",
            recent_dialogue=(("onur", "Darius, ipi nerede buldun?"), ("dm", "Darius ipi gösteriyor.")),
        )

        def chat(request):
            context = json.loads(request["messages"][1]["content"])
            self.assertEqual(context["previous_explicit_addressee"], "companion_darius")
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Darius ipin yerini gösterdi.",
                            "intent": "out_of_character",
                            "target_id": None,
                            "allow_attack": False,
                            "adventure_move": "signal",
                        }
                    )
                }
            }

        result = make_dm("test", chat)(turn)
        self.assertFalse(result.allow_attack)
        self.assertIsNone(result.adventure_move)

    def test_spoken_question_without_addressee_keeps_the_npc_answer(self):
        # 22.12 oyun testi: bu yanıtlar iki kez atılıyor, oyuncu "yanlış anlamayayım" görüyordu.
        for text in ("Bunu nasıl çözüyorsunuz, biraz açar mısın?", "Çanı niye tutmuyor, biraz anlatır mısın?"):
            for kind, target in (("question", "companion_darius"), ("out_of_character", None)):
                with self.subTest(text=text, kind=kind):
                    calls = []
                    reply = {
                        "narration": "Darius öne eğiliyor. “Düğümü ben çözerim.”",
                        "intent": kind,
                        "target_id": target,
                        "allow_attack": False,
                        "adventure_move": "signal",
                    }

                    def chat(payload, reply=reply, calls=calls):
                        calls.append(payload)
                        return {"message": {"content": json.dumps(reply)}}

                    decision = make_dm("fixture", chat)(replace(self.turn(text), spoken=True, player="onur"))
                    self.assertEqual((decision.narration, len(calls)), (reply["narration"], 1))
                    self.assertFalse(decision.allow_attack)
                    self.assertIsNone(decision.adventure_move)

    def test_unfinished_speech_asks_before_assigning_an_npc(self):
        for text in ("Şey, biz dereye...",):
            turn = replace(self.turn(text), spoken=True, player="onur")
            for kind, target in (("question", "companion_darius"), ("out_of_character", None)):
                with self.subTest(text=text, kind=kind):
                    reply = {
                        "narration": "Darius öne eğiliyor. “Düğümü ben çözerim.”",
                        "intent": kind,
                        "target_id": target,
                        "allow_attack": False,
                    }
                    decision = make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(turn)
                    self.assertTrue(decision.narration.endswith(("?", '?"')))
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
            reply = {
                "narration": "Geçitten suyun sesi geliyor.",
                "intent": "out_of_character",
                "target_id": None,
                "allow_attack": False,
            }
            return {"message": {"content": json.dumps(reply)}}

        self.assertEqual(make_dm("fixture", chat)(turn).narration, "Geçitten suyun sesi geliyor.")

    def test_scene_questions_distinguish_established_facts_from_improvisation(self):
        captured = []

        def chat(request):
            captured.append(json.loads(request["messages"][1]["content"]))
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "İçeride bir yolcu var.",
                            "intent": "question",
                            "target_id": None,
                            "allow_attack": False,
                        }
                    )
                }
            }

        decide = make_dm("fixture", chat)
        decide(replace(self.turn("Anlatıcı, içerideki ses kime ait?"), spoken=True))
        decide(self.turn("Fenerimi söndürüp dereye yaklaşıyorum."))
        self.assertIn("doğrulanmış", captured[0]["answer_scope"])
        self.assertIn("henüz bilinmediğini", captured[0]["answer_scope"])
        self.assertNotIn("answer_scope", captured[1])

    def test_invalid_spoken_correction_asks_without_committing(self):
        turn = replace(self.turn("Yok yok, şunu demek istedim..."), spoken=True)
        result = make_dm("test", lambda _: {"message": {"content": "{}"}})(turn)
        self.assertTrue(result.narration.endswith(("?", '?"')))
        self.assertFalse(result.allow_attack)
        self.assertIsNone(result.adventure_move)

    def test_clarification_does_not_repeat_the_same_sentence_in_a_row(self):
        said = []
        for _ in range(4):
            turn = replace(self.turn("Sonday."), spoken=True, recent_dialogue=tuple(("dm", line) for line in said))
            said.append(make_dm("test", lambda _: {"message": {"content": "{}"}})(turn).narration)
        self.assertEqual(len(set(said[:3])), 3, said)
        self.assertEqual(said[3], said[2])  # hepsi söylendiyse en yol gösterici olan kalır
        self.assertNotIn("masa dışı", " ".join(said).lower())  # oyuncuyu sahneden çıkarmaz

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

    def test_closed_npc_short_circuits_without_calling_model(self):
        turn = replace(
            self.turn("Selma, kapıyı açar mısın?"),
            v4_public_context={"closed_npcs": ["guard_selma"]},
        )
        decision = make_dm("fixture", lambda _: self.fail("Closed NPC should not call model"))(turn)
        self.assertEqual(decision.narration, "Konuşma sona erdi. Yanıt gelmiyor.")
        self.assertFalse(decision.allow_attack)
        self.assertIsNone(decision.adventure_move)

    def test_closed_or_fallen_npc_cannot_speak_in_model_narration(self):
        captured = []

        def chat(payload):
            captured.append(json.loads(payload["messages"][1]["content"]))
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": 'Selma "Buradayım." diye sesleniyor.',
                            "intent": "action",
                            "target_id": None,
                            "allow_attack": False,
                        }
                    )
                }
            }

        turn = replace(
            self.turn("Etrafa bakıyorum."),
            v4_public_context={"closed_npcs": ["guard_selma"]},
        )
        with self.assertRaises(ModelUnavailable):
            make_dm("fixture", chat)(turn)
        self.assertEqual(captured[0]["closed_npcs"], ["guard_selma"])
        self.assertIn("guard_selma", captured[0]["inactive_npcs"])

    def test_rejects_velutan_and_dm_secrets_leaks(self):
        for leaked in ("Pell rıhtımda bekliyor.", "Vael-Keth gölgesi geçide düşüyor.", "Velutan haritası ıslanmış."):
            reply = {"narration": leaked, "intent": "action", "target_id": None, "allow_attack": False}
            with self.assertRaises(ModelUnavailable):
                make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(
                    self.turn("Etrafa bakıyorum.")
                )

    def test_direct_attack_authorizes_even_if_model_hesitates_on_allow_attack(self):
        reply = {
            "narration": "Haydut bıçağını çekip geri sıçrıyor.",
            "intent": "action",
            "target_id": "opponent_bandit",
            "allow_attack": False,
        }
        decision = make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(
            self.turn("Hayduda saldırıyorum.")
        )
        self.assertTrue(decision.allow_attack)
        self.assertEqual(decision.target_id, "opponent_bandit")

    def test_uncommitted_hedged_action_never_commits_adventure_move(self):
        from adventure import StoryState

        reply = {
            "narration": "Çanın ipi rüzgârda hafifçe sallanıyor.",
            "intent": "action",
            "target_id": None,
            "allow_attack": False,
            "adventure_move": "signal",
            "adventure_risk": "safe",
        }
        turn = replace(
            self.turn("Belki çanı çalarım."),
            adventure=StoryState(False, False, False, 0, False, "", ""),
        )
        decision = make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(turn)
        self.assertIsNone(decision.adventure_move)

    def test_ambiguous_or_hedged_attack_never_authorizes_even_if_model_returns_action(self):
        for action, target in (("Belki saldırırım?", None), ("Hayduda belki saldırırım?", "opponent_bandit")):
            reply = {
                "narration": "Haydut elini kabzaya götürüp bekliyor.",
                "intent": "action",
                "target_id": target,
                "allow_attack": True,
            }
            with self.subTest(action=action):
                decision = make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(self.turn(action))
                self.assertFalse(decision.allow_attack)

    def test_v4_public_context_strips_dm_only_keys_and_leaks(self):
        captured = []

        def chat(payload):
            captured.append(json.loads(payload["messages"][1]["content"]))
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Sis rıhtım taşlarının arasından yükseliyor.",
                            "intent": "action",
                            "target_id": None,
                            "allow_attack": False,
                        }
                    )
                }
            }

        dirty_ctx = {
            "site": "Korvath",
            "notes": {"dm": "Gizli not"},
            "beliefs": ["NPC inancı"],
            "clocks": [{"id": "clk_1"}],
            "cast": [{"id": "npc_1"}],
            "clues": [
                {"id": "c1", "visibility": "dm", "revealed": True, "text": "Gizli ipucu"},
                {"id": "c2", "visibility": "player", "revealed": False, "text": "Açılmamış ipucu"},
                {"id": "c3", "visibility": "player", "revealed": True, "text": "Rıhtımda tuz izleri var."},
            ],
            "known_rumors": ["Pell dün gece geldi.", "Kuzey kapısı kilitli."],
            "revealed_clues": [
                {"kind": "fact", "text": "Vael-Keth mührü bulundu."},
                {"kind": "fact", "text": "Kasa anahtarı kayıp."},
            ],
        }
        turn = replace(self.turn("Etrafa bakıyorum."), v4_public_context=dirty_ctx)
        make_dm("fixture", chat)(turn)
        sent = captured[0]["v4_public_context"]
        for forbidden_key in ("notes", "beliefs", "clocks", "cast"):
            self.assertNotIn(forbidden_key, sent)
        self.assertEqual([c["id"] for c in sent["clues"]], ["c3"])
        self.assertEqual(sent["known_rumors"], ["Kuzey kapısı kilitli."])
        self.assertEqual([c["text"] for c in sent["revealed_clues"]], ["Kasa anahtarı kayıp."])

    def test_stale_previous_addressee_dropped_when_npc_closed_or_fallen(self):
        captured = []

        def chat(payload):
            captured.append(json.loads(payload["messages"][1]["content"]))
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Geçitte yalnızca suyun sesi yankılanıyor.",
                            "intent": "question",
                            "target_id": None,
                            "allow_attack": False,
                        }
                    )
                }
            }

        turn = replace(
            self.turn("Peki şimdi ne olacak?"),
            spoken=True,
            player="onur",
            recent_dialogue=(("onur", "Selma, kapıyı açar mısın?"), ("dm", "Selma uzaklaştı.")),
            v4_public_context={"closed_npcs": ["guard_selma"]},
        )
        make_dm("fixture", chat)(turn)
        self.assertNotIn("previous_explicit_addressee", captured[0])

    def test_out_of_character_reply_rejects_velutan_and_dm_secrets_leaks(self):
        reply = {
            "narration": "Az önce Pell ve Vael-Keth hakkında konuşmuştuk.",
            "intent": "out_of_character",
            "target_id": None,
            "allow_attack": False,
        }
        with self.assertRaises(ModelUnavailable):
            make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(self.turn("Etrafa bakıyorum."))

    def test_model_cannot_target_closed_or_fallen_npc_when_player_omits_target(self):
        reply = {
            "narration": "Geçitteki taşlar ıslak görünüyor.",
            "intent": "action",
            "target_id": "guard_selma",
            "allow_attack": False,
        }
        turn = replace(
            self.turn("Etrafa bakıyorum."),
            v4_public_context={"closed_npcs": ["guard_selma"]},
        )
        with self.assertRaises(ModelUnavailable):
            make_dm("fixture", lambda _: {"message": {"content": json.dumps(reply)}})(turn)
