"""Karakter geçmişi paketi ve kalıcı karar hafızası (DX10, DX11, DENEYIM-TASARIMI §4-§5)."""

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import cues
from character_memory import BOND_QUESTIONS, migrate
from dm_turn import TurnContext, build_turn
from ollama_dm import make_dm

from game_store import GameStore, Scene

SEATS = ("onur", "guest", "p3", "p4")
S1 = Scene("vaelthar", "korvath", "s1", "alley")
S2, S3, S4 = (S1._replace(session_id=f"s{n}") for n in (2, 3, 4))
PRIVATE = S1._replace(scene_id="secret")


class CharacterMemoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "game.sqlite"
        self.store = GameStore(self.path, roll_d20=lambda: 12)
        self.cm = self.store.characters
        self.scenes = set()

    def scene(self, scene, visible=SEATS):
        if scene not in self.scenes:
            self.store.create_scene(
                scene,
                visible_to=visible,
                active_player="*" if len(visible) > 2 else visible[0],
                hp=8,
                armor_class=12,
                attack_modifier=2,
                damage_on_hit=3,
            )
            self.scenes.add(scene)
        return scene

    def source(self, scene, author="onur", text="Selma'ya söz veriyorum."):
        self.scene(scene)
        message = self.store.post_table_message(scene, author, f"k{len(self.scenes)}-{text}", text)
        return f"message:{message['id']}"

    def decide(self, scene, actor="onur", **fields):
        values = dict(
            kind="söz",
            actor_seats=(actor,),
            summary="Selma'ya evleri koruyacağına söz verdi.",
            witnesses=("npc:selma",),
            target_ref="npc:selma",
            weight=1,
        )
        values.update(fields)
        return self.cm.record(scene, source=self.source(scene, actor), **values)

    # ---------------------------------------------------------------- geçmiş paketi
    def test_secret_and_hook_are_visible_only_to_owner_and_dm(self):
        self.cm.save_backstory(
            S1,
            "onur",
            hook="Borcumu tahsil eden adam Korvath'a geliyor.",
            secret="Ustamı ben ihbar ettim.",
            npc_bond=("selma", "borçlu", "Selma bir gece beni sakladı."),
        )
        own = self.cm.projection(S1, "onur")["own"]
        self.assertEqual(own["secret"], "Ustamı ben ihbar ettim.")
        self.assertEqual(own["npc_bond"]["kind"], "borçlu")
        other = self.cm.projection(S1, "guest")
        self.assertIsNone(other["own"])
        self.assertNotIn("ihbar", json.dumps(other, ensure_ascii=False))
        self.assertNotIn("tahsil", json.dumps(other, ensure_ascii=False))
        self.assertEqual(self.cm.projection(S1, "dm")["characters"]["onur"]["secret_pressure_left"], 2)

    def test_repeated_secret_is_not_a_public_hook_or_another_players_memory(self):
        self.scene(S1, ("onur", "guest"))
        secret = "Kuzgun mührü"
        self.cm.save_backstory(
            S1,
            "onur",
            story="Ben demirciyim.",
            hook="Kuzgun mührü bende.",
            secret=secret,
            npc_bond=("custom", "dost", "Ocakta birlikte çalıştık.", "Ayla", "Kuzgun mührü bulunsun."),
        )
        self.cm.manage_clock(S1, "dm", "onur", "set", name="Kervan", detail="Kuzgun mührü aranıyor.")
        self.cm.save_backstory(S1, "guest", story="Ben gemiciyim.", hook="Yelkenler yırtıldı.")
        shared = self.cm.dm_context(S1, "onur", ("onur", "guest"), count=3)
        self.assertNotIn("Kuzgun", json.dumps(shared, ensure_ascii=False))
        self.assertNotIn("past_touch", shared)
        smith = shared["current_character"]
        self.assertEqual(smith["story"], "Ben demirciyim.")
        self.assertEqual(smith["npc_bond"]["text"], "Ocakta birlikte çalıştık.")
        self.assertEqual(smith["personal_clock"]["name"], "Kervan")
        other = self.cm.dm_context(S1, "guest", ("onur", "guest"), count=3)
        self.assertEqual(other["current_character"]["story"], "Ben gemiciyim.")
        self.assertEqual(other["past_touch"]["parca"], "Yelkenler yırtıldı.")
        self.assertNotIn("Ayla", str(other))
        private = self.cm.dm_context(S1, "onur", ("onur",), count=3)
        self.assertEqual(private["past_touch"]["parca"], "Kuzgun mührü bende.")
        self.assertEqual(private["current_character"]["npc_bond"]["quest"], "Kuzgun mührü bulunsun.")
        self.assertEqual(private["current_character"]["personal_clock"]["detail"], "Kuzgun mührü aranıyor.")

    def test_short_secret_stays_private_when_repeated_in_story_and_traits(self):
        self.scene(S1)
        self.cm.save_backstory(S1, "onur", secret="Mor", story="Parolam MOR.", traits={"joy": "Mor."}, hook="Mor.")
        public = self.cm.dm_context(S1, "onur", SEATS, count=3)
        self.assertNotIn("mor", str(public).lower())
        self.assertNotIn("past_touch", public)
        private = self.cm.dm_context(S1, "onur", ("onur",), count=3)
        self.assertEqual(private["past_touch"]["parca"], "Mor.")

    def test_each_sentence_of_a_secret_is_kept_back_everywhere(self):
        self.scene(S1)
        for secret in (
            "Ben bir vampirim. Gündüz dışarı çıkamam.",
            "Körüm. Sihirle görüyorum.",
            "Mühür bende. Kimseye göstermedim.",
            "Ustamı nehre ben ittim. Herkes kaza sanıyor.",
        ):
            bond = ("custom", "dost", secret, "Ayla", secret)
            self.cm.save_backstory(
                S1,
                "onur",
                secret=secret,
                hook=f"{secret} Yol arıyorum.",
                story=secret,
                traits={"ideal": secret},
                npc_bond=bond,
            )
            self.cm.manage_clock(S1, "dm", "onur", "set", name="Kervan", detail=secret)
            shared = self.cm.dm_context(S1, "onur", SEATS, count=3)
            for part in secret.split(". "):
                self.assertNotIn(part.rstrip("."), json.dumps(shared, ensure_ascii=False))
            self.assertEqual(shared["current_character"]["hook"], "Yol arıyorum.")
            lines, _ = cues.sort({"hook": f"{secret} Yol arıyorum.", "secret": secret})
            self.assertEqual([line.text for line in lines], ["Yol arıyorum."])

    def test_an_ordinary_secretive_word_does_not_empty_the_hook(self):
        self.scene(S1)
        for hook in ("Babamın gizli haritasını arıyorum.", "Casusların yaktığı köyümün hesabını soracağım."):
            self.cm.save_backstory(S1, "onur", secret="Ustamı ben öldürdüm.", hook=hook)
            self.assertEqual(self.cm.dm_context(S1, "onur", SEATS)["current_character"]["hook"], hook)
        self.cm.save_backstory(S1, "onur", secret="Ustamı ben öldürdüm.", hook="Köyüm yandı. Ustamı öldürdüm.")
        self.assertEqual(self.cm.dm_context(S1, "onur", SEATS)["current_character"]["hook"], "Köyüm yandı.")

    def test_personal_clock_has_four_slices_and_hides_its_cause(self):
        self.cm.save_backstory(S1, "guest", hook="Eski adımı bağıran biri iskelede görüldü.")
        with self.assertRaises(PermissionError):
            self.cm.manage_clock(S1, "guest", "guest", "tick")
        self.cm.manage_clock(S1, "dm", "guest", "set", name="Alacaklı", detail="Tollrest'ten üç günlük yolda.")
        for _ in range(6):
            filled = self.cm.manage_clock(S1, "dm", "guest", "tick")
        self.assertEqual(filled, 4)
        self.assertEqual(self.cm.manage_clock(S1, "dm", "guest", "intervene"), 3)
        clock = self.cm.projection(S1, "guest")["own"]["clock"]
        self.assertEqual(clock, {"name": "Alacaklı", "filled": 3, "size": 4})

    def test_player_bonds_are_shared_with_the_table(self):
        self.cm.add_player_bond(S1, "onur", "guest", 0, "Sump'ta seni sudan çektim.")
        with self.assertRaises(ValueError):
            self.cm.add_player_bond(S1, "p3", "p3", 1, "Kendimle.")
        for viewer in ("guest", "p4"):
            bonds = self.cm.projection(S1, viewer)["bonds"]
            self.assertEqual(bonds[0]["question"], BOND_QUESTIONS[0])
            self.assertEqual(bonds[0]["between"], ["onur", "guest"])

    def test_secret_pressure_is_limited_to_two(self):
        self.cm.save_backstory(S1, "p3", secret="Tabutta ölü yoktu.")
        self.cm.use_secret_pressure(S1, "dm", "p3")
        self.cm.use_secret_pressure(S1, "dm", "p3")
        with self.assertRaises(ValueError):
            self.cm.use_secret_pressure(S1, "dm", "p3")

    # ---------------------------------------------------------------- karar kaydı
    def test_decision_without_real_source_is_rejected(self):
        self.scene(S1)
        for source in (None, "", "uydurma", "message:999", "mutation:1"):
            with self.assertRaises(ValueError):
                self.cm.record(S1, kind="söz", actor_seats=("onur",), summary="Söz verdi.", source=source)
        other = self.scene(S1._replace(campaign_id="baska"))
        foreign = self.source(other)
        with self.assertRaises(ValueError):
            self.cm.record(S1, kind="söz", actor_seats=("onur",), summary="Söz verdi.", source=foreign)

    def test_decision_row_keeps_who_what_session_and_witnesses(self):
        ident = self.decide(S1, witnesses=("npc:selma", "npc:darius", "player:guest"))
        row = self.cm.ledger(S1, "dm")[0]
        self.assertEqual(row["id"], ident)
        self.assertEqual(row["actors"], ["onur"])
        self.assertEqual(row["session"], 1)
        self.assertEqual(row["witnesses"], ["npc:darius", "npc:selma", "player:guest", "player:onur"])
        self.assertTrue(row["source"].startswith("message:"))
        self.assertEqual(row["due"], 2)
        # Aynı kaynak ve tür ikinci kez yazılmaz.
        self.assertEqual(
            self.cm.record(S1, kind="söz", actor_seats=("onur",), summary="x", source=row["source"]), ident
        )

    def test_npc_remembers_only_what_it_witnessed_or_heard(self):
        seen = self.decide(S1)
        unseen = self.decide(
            S1, kind="öldürme", summary="Haydudu öldürdü.", witnesses=("npc:darius",), target_ref="npc:haydut"
        )
        self.assertEqual([d["id"] for d in self.cm.npc_recall(S2, "selma", SEATS)], [seen])
        self.assertEqual(self.cm.npc_recall(S2, "selma", SEATS)[0]["known_as"], "tanık")
        self.assertEqual(self.cm.npc_recall(S2, "mirela", SEATS), [])
        self.cm.hear(S1, unseen, "mirela", "darius")
        heard = self.cm.npc_recall(S2, "mirela", SEATS)
        self.assertEqual([(d["id"], d["known_as"]) for d in heard], [(unseen, "söylenti")])

    def test_private_and_dm_decisions_do_not_reach_other_players(self):
        self.decide(S1, actor="guest", visibility="seat:guest", summary="Mührü cebine attı.")
        self.decide(S1, kind="ihanet", visibility="dm", summary="Selma'nın sırrını sattı.")
        self.assertEqual(self.cm.npc_recall(S2, "selma", ("guest",))[0]["summary"], "Mührü cebine attı.")
        self.assertEqual(self.cm.npc_recall(S2, "selma", ("guest", "onur")), [])
        self.assertEqual(self.cm.ledger(S1, "onur"), [])
        self.assertEqual(len(self.cm.ledger(S1, "dm")), 2)

    def test_leaving_seat_turns_its_private_decisions_into_dm_only(self):
        """LB28: the next holder of the chair never inherits a private decision."""
        private = self.decide(S1, actor="guest", visibility="seat:guest", summary="Mührü cebine attı.")
        self.assertIn(private, [d["id"] for d in self.cm.npc_recall(S2, "selma", ("guest",))])
        party = self.decide(S1, actor="guest", kind="kurtarma", summary="Yolcuyu sudan çekti.")
        other = self.decide(S1, actor="onur", kind="bırakma", visibility="seat:onur", summary="Haritayı sakladı.")
        self.cm.forget_backstory(S1, "guest")
        self.assertNotIn(private, [d["id"] for d in self.cm.npc_recall(S2, "selma", ("guest",))])
        self.assertEqual([d["id"] for d in self.cm.ledger(S1, "guest")], [party])
        dm = {d["id"]: d["visibility"] for d in self.cm.ledger(S1, "dm")}
        self.assertEqual(dm[private], "dm")
        self.assertEqual(dm[other], "seat:onur")

    def test_dm_model_weight_three_waits_for_dm_confirmation(self):
        ident = self.decide(S1, weight=3, proposed_by="dm_model")
        self.assertEqual(self.cm.npc_recall(S2, "selma", SEATS), [])
        with self.assertRaises(PermissionError):
            self.cm.confirm(S1, "onur", ident)
        self.cm.confirm(S1, "dm", ident)
        self.assertEqual(len(self.cm.npc_recall(S2, "selma", SEATS)), 1)

    def test_reveal_decision_marks_secret_as_open(self):
        self.cm.save_backstory(S1, "p4", secret="Tasdikhan kaydını ben tahrif ettim.")
        self.decide(S1, actor="p4", kind="ifşa", summary="Kaydı tahrif ettiğini masada söyledi.")
        self.assertEqual(self.cm.projection(S1, "dm")["characters"]["p4"]["secret_pressure_left"], 2)
        with self.assertRaises(ValueError):
            self.cm.save_backstory(S1, "p4", secret="Başka bir şey.")

    # ---------------------------------------------------------------- geri dönüş
    def test_at_most_two_callbacks_per_session_one_per_player(self):
        self.decide(S1, actor="onur", weight=1, target_ref="npc:a")
        self.decide(S1, actor="onur", kind="borç", weight=1, target_ref="npc:b")
        self.decide(S1, actor="guest", weight=1, target_ref="npc:c")
        self.decide(S1, actor="p3", weight=1, target_ref="npc:d")
        self.scene(S2)
        picked = self.cm.callbacks(S2)
        self.assertEqual(len(picked), 2)
        self.assertEqual(len({tuple(c["actors"]) for c in picked}), 2)
        # Seçim oturum içinde sabittir.
        self.assertEqual(self.cm.callbacks(S2), picked)

    def test_weight_three_first_and_due_respected(self):
        heavy = self.decide(S1, actor="guest", kind="kurtarma", weight=3, target_ref="npc:yolcu")
        light = self.decide(S1, actor="onur", weight=1)
        self.assertEqual([c["id"] for c in self.cm.callbacks(S2)], [light])  # ağır olanın vadesi 4
        self.cm.use_callback(S2, "dm", light)
        self.cm.callbacks(S3)
        self.assertEqual([c["id"] for c in self.cm.callbacks(S4)], [heavy])

    def test_unused_callback_slides_and_used_never_returns(self):
        ident = self.decide(S1)
        self.assertEqual([c["id"] for c in self.cm.callbacks(S2)], [ident])
        self.assertEqual([c["id"] for c in self.cm.callbacks(S3)], [ident])
        self.cm.use_callback(S3, "dm", ident)
        self.assertEqual(self.cm.callbacks(S4), [])
        with self.assertRaises(ValueError):
            self.cm.use_callback(S4, "dm", ident)

    def test_same_npc_does_not_carry_callbacks_two_sessions_in_a_row(self):
        first = self.decide(S1, actor="onur")
        second = self.decide(S1, actor="guest", kind="borç")
        picked = self.cm.callbacks(S2)
        self.assertEqual([c["id"] for c in picked], [first])  # aynı NPC tek oturumda bir kez
        self.cm.use_callback(S2, "dm", first)
        self.assertEqual(self.cm.callbacks(S3), [])
        self.assertEqual([c["id"] for c in self.cm.callbacks(S4)], [second])

    def test_starved_player_returns_before_recent_one(self):
        first = self.decide(S1, actor="onur", target_ref="npc:a")
        self.cm.use_callback(S2, "dm", self.cm.callbacks(self.scene(S2))[0]["id"])
        recent = self.decide(S2, actor="onur", target_ref="npc:b")
        guest = self.decide(S2, actor="guest", target_ref="npc:c")
        p3 = self.decide(S2, actor="p3", target_ref="npc:d")
        self.assertLess(first, recent)
        self.assertEqual({c["id"] for c in self.cm.callbacks(self.scene(S3))}, {guest, p3})

    # ---------------------------------------------------------------- göç ve DM bağlamı
    def test_migration_on_old_database_is_idempotent_and_survives_restart(self):
        # Göç öncesi veritabanı: oyun kayıtları var, yeni tablolar yok.
        old = Path(self.path).with_name("old.sqlite")
        legacy = GameStore(old)
        legacy.create_scene(
            S1, visible_to=SEATS, active_player="*", hp=8, armor_class=12, attack_modifier=2, damage_on_hit=3
        )
        legacy.post_table_message(S1, "onur", "eski", "Eski bir hamle.")
        with closing(sqlite3.connect(old)) as db:
            for table in (
                "character_backstories",
                "player_bonds",
                "decisions",
                "decision_callbacks",
                "decision_hearsay",
                "campaign_sessions",
            ):
                db.execute(f"DROP TABLE {table}")
            db.commit()
        GameStore(old)
        restarted = GameStore(old)
        with closing(sqlite3.connect(old)) as db:
            migrate(db)
            names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(
            {
                "character_backstories",
                "player_bonds",
                "decisions",
                "decision_callbacks",
                "decision_hearsay",
                "campaign_sessions",
            }
            <= names
        )
        ident = self.decide(S1)
        self.assertEqual(GameStore(self.path).characters.ledger(S1, "dm")[0]["id"], ident)
        self.assertEqual(restarted.table_messages(S1, "onur")[0]["text"], "Eski bir hamle.")

    def test_build_turn_carries_memory_and_hides_secret_in_shared_scene(self):
        self.cm.save_backstory(S1, "onur", hook="Alacaklı Korvath'a varıyor.", secret="Ustamı ben ihbar ettim.")
        self.decide(S1, witnesses=("npc:companion_darius",))
        shared = build_turn(self.store, self.scene(S2), "onur", "Darius, beni hatırlıyor musun?")
        memory = shared.character_memory
        self.assertEqual(memory["current_character"]["hook"], "Alacaklı Korvath'a varıyor.")
        self.assertNotIn("secret", memory["current_character"])
        self.assertEqual(memory["current_character"]["secret_pressure_left"], 2)
        self.assertEqual(memory["npc_remembers"]["companion_darius"][0]["known_as"], "tanık")
        self.assertEqual(len(memory["callback_candidates"]), 1)
        private = build_turn(self.store, self.scene(PRIVATE, ("onur",)), "onur", "Merhaba.")
        self.assertEqual(private.character_memory["current_character"]["secret"], "Ustamı ben ihbar ettim.")

    def test_dm_prompt_receives_character_memory(self):
        captured = {}

        def chat(payload):
            captured["user"] = payload["messages"][-1]["content"]
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Darius gözlerini kısıyor.",
                            "intent": "npc_speech",
                            "target_id": "companion_darius",
                            "allow_attack": False,
                            "adventure_move": "none",
                        }
                    )
                }
            }

        turn = TurnContext(
            "Ne olur?",
            S2,
            "Darius'a selam veriyorum.",
            False,
            None,
            (),
            player="onur",
            character_memory={"current_character": {"hook": "Alacaklı geliyor."}},
        )
        make_dm("fixture", chat)(turn)
        self.assertIn("Alacaklı geliyor.", captured["user"])
        self.assertIn("character_memory_scope", captured["user"])

    def test_dm_prompt_receives_table_safety(self):
        captured = {}

        def chat(payload):
            captured["user"] = payload["messages"][-1]["content"]
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Darius gözlerini kısıyor.",
                            "intent": "npc_speech",
                            "target_id": "companion_darius",
                            "allow_attack": False,
                            "adventure_move": "none",
                        }
                    )
                }
            }

        turn = TurnContext(
            "Ne olur?",
            S2,
            "Darius'a selam veriyorum.",
            False,
            None,
            (),
            player="onur",
            table_safety={"lines": ["Örümcek yok."]},
        )
        make_dm("fixture", chat)(turn)
        self.assertIn("Örümcek yok.", captured["user"])
        self.assertIn("table_safety_scope", captured["user"])


if __name__ == "__main__":
    unittest.main()
