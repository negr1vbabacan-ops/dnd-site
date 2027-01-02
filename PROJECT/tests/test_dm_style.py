import json
import unittest

from dm_turn import TurnContext
from memory_store import MemoryRecord
from ollama_dm import make_dm, repeated_phrases

from game_store import Scene


class DMStyleTests(unittest.TestCase):
    def test_repetition_requires_distinct_dm_messages_and_has_small_budget(self):
        dialogue = (
            ("onur", "Güneş yerinde hiç durmuyor."),
            ("dm", "Yapraklar taş basamaklara dökülüyor. Sessiz bir gün sona eriyor."),
            ("dm", "Yapraklar taş basamaklara dökülüyor. Sessiz bir gün sona eriyor."),
        )
        self.assertEqual(repeated_phrases(dialogue[:2]), [])
        cues = repeated_phrases(dialogue)
        self.assertEqual(len(cues), 2)
        self.assertTrue(all(len(cue.split()) == 4 for cue in cues))
        self.assertFalse(any("gunes" in cue for cue in cues))

    def test_style_guidance_shares_the_single_request_and_never_bans_text(self):
        calls = []
        repeated = "Selma başını iki yana sallıyor."

        def chat(payload):
            calls.append(json.loads(payload["messages"][1]["content"]))
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": repeated,
                            "intent": "npc_speech",
                            "target_id": "guard_selma",
                            "allow_attack": False,
                        }
                    )
                }
            }

        turn = TurnContext(
            "Ne olur?",
            Scene("world", "campaign", "session", "alley"),
            "Selma, hazır mısın?",
            False,
            None,
            (("dm", repeated), ("dm", repeated)),
        )
        self.assertEqual(make_dm("fixture", chat)(turn).narration, repeated)
        # Aynı kalıp bir kez uyarıyla yeniden sorulur; ikinci yanıt yine aynıysa kabul edilir (döngü yok).
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0]["recent_narrator_repetitions"])
        self.assertIn("retry_note", calls[1])

    def test_single_verified_recall_does_not_invent_the_items_location(self):
        fact = "Darius eski bir harita getireceğine söz verdi."
        turn = TurnContext(
            "Ne olur?",
            Scene("world", "campaign", "session", "alley"),
            "Darius, önceki oturumda neye söz vermiştin?",
            False,
            None,
            (),
            memories=(MemoryRecord(1, "fact", fact, 3, (), "earlier", "alley", 1),),
        )
        decision = make_dm("fixture", lambda _: self.fail("Recall should use the verified record"))(turn)
        self.assertTrue(decision.narration.endswith(fact))
        self.assertFalse(decision.allow_attack)

    def test_social_success_does_not_override_the_npcs_will_or_server_outcome(self):
        calls = []

        def chat(payload):
            calls.append(json.loads(payload["messages"][1]["content"]))
            reply = {"narration": "Selma kapıyı aralıyor.", "intent": "open", "allow_attack": False, "target_id": None}
            return {"message": {"content": json.dumps(reply)}}

        for skill in ("Persuasion", "Intimidation", "Deception"):
            result = {"label": f"{skill} (Charisma)", "success": True, "natural": 20, "sonuc": "Selma kapıyı aralıyor."}
            turn = TurnContext(
                "Ne olur?",
                Scene("world", "campaign", "session", "alley"),
                f"{skill} kontrolümün sonucu.",
                False,
                None,
                (),
                resolved_check=result,
            )
            make_dm("fixture", chat)(turn)
            scope = calls[-1]["check_scope"]
            self.assertEqual(calls[-1]["resolved_check"], result)
            self.assertIn("NPC", scope)
            self.assertIn("sonuc alanı", scope)
            self.assertNotIn("hamle tam olarak işe yarasın", scope)
            self.assertNotIn("gizlenen", scope)
