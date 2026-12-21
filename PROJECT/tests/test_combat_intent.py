"""Açık saldırı sözü savaşı başlatır; belirsiz, şaka, soru, geçmiş ve masa dışı söz başlatmaz."""

import json
import unittest

import pytest
from combat_intent import opens_fight
from dm_turn import Decision, build_turn
from player_intent import scene_entities
from tests.test_lobby import Room

from game_store import GameStore, Scene
from room_app import create_app

ENTITIES = scene_entities("alley", False)
BASE = "/api/scenes/alley"


@pytest.mark.parametrize(
    "text",
    [
        "Saldırıyorum",
        "SALDIRIYORUM!",
        "saldırıyom",
        "Kılıcımı çekip saldırıyorum.",
        "Öfkeyle saldırıyorum!",
        "Ona saldırıyorum.",
        "Düşmana saldırıyorum.",
        "Hayduda saldırıyorum.",
        "Haydut'a saldırıyoruz!",
        "Silahlı hayduda saldırıyorum.",
        "Haydutlara saldırıyorum.",
        "Hedefe saldırıyorum",
        "Hayduda doğru koşup kılıcımla vuruyorum.",
        "Haydudun kafasına vuruyorum.",
        "Haydudun suratına yumruk atıyorum.",
        "Hayduda ok atıyorum.",
        "Hayduda kılıcımı savuruyorum.",
        "Haydudun karnına hançerimi saplıyorum.",
        "Haydudun üzerine atlıyorum.",
        "Hayduda Fire Bolt atıyorum.",
        "Saldırıya geçiyorum!",
        "Selma'yı korumak için hayduda saldırıyorum.",
        "Darius'la birlikte hayduda saldırıyorum.",
        "Savaşı başlatıyorum.",
    ],
)
def test_clear_attack_opens_the_fight(text):
    assert opens_fight(text, ENTITIES)


@pytest.mark.parametrize(
    "text",
    [
        # masa dışı
        "OOC hayduda saldırıyorum",
        "Masa dışı: saldırıyorum",
        # soru
        "Hayduda saldırıyorum mu?",
        "Saldırsam ne olur?",
        "Hayduda nasıl saldırıyorum",
        "Hayduda mı Selma'ya mı saldırıyorum?",
        # plan, koşul, istek
        "Belki hayduda saldırırım.",
        "Saldırmak istiyorum.",
        "Hayduda saldırmayı düşünüyorum.",
        "Hayduda saldıracağım.",
        "Haydut kaçarsa saldırıyorum.",
        "Sen işaret verince saldırıyorum.",
        "Yarın hayduda saldırıyorum.",
        "Bence hayduda saldırıyoruz.",
        # vazgeçme
        "Saldırmıyorum.",
        "Hayduda saldırıyorum… yok, vazgeçtim.",
        # şaka, rol yapma, aktarma
        "Şaka şaka, hayduda saldırıyorum.",
        "Hahaha saldırıyorum",
        "Hayduda saldırıyormuş gibi yapıyorum.",
        "“Saldırıyorum!” diye bağırıyorum.",
        "Saldırıyorum diye bağırıyorum.",
        "Saldırıyorum dedim sadece.",
        # geçmiş
        "Geçen oturumda hayduda saldırıyorum, kaçıyor.",
        "Dün hayduda saldırdım.",
        "Hayduda saldırmıştım.",
        "Rüyamda hayduda saldırıyorum.",
        # başka hedef, belirsiz hedef, başka özne
        "Darius'a saldırıyorum.",
        "Haydutla birlikte Selma'ya saldırıyorum.",
        "Hayduda ve Selma'ya saldırıyorum.",
        "Selma'ya ve hayduda saldırıyorum.",
        "Hancıya saldırıyorum.",
        "Yemeğe saldırıyorum.",
        "Kapıya vuruyorum.",
        "Haydudun kapısına vuruyorum.",
        "Haydudun önüne ok atıyorum.",
        "Vuruyorum.",
        "Haydut bize saldırıyor.",
        "Haydudu izliyorum.",
        "Hayduda bıçağımı veriyorum.",
    ],
)
def test_anything_less_than_a_clear_attack_does_not(text):
    assert not opens_fight(text, ENTITIES)


def test_a_scene_without_the_bandit_has_no_one_to_fight():
    assert not opens_fight("Saldırıyorum!", scene_entities("secret", False))


class AttackStartsFightTests(unittest.TestCase):
    def setUp(self):
        self.room = Room(self)
        self.store = GameStore(self.room.path, roll_d20=lambda: 17, roll_die=lambda sides: 1)

    def say(self, text, key="k", seat="onur", **extra):
        response = self.room.post(seat, BASE + "/table", {"request_key": key, "text": text, **extra})
        response.raise_for_status()
        return response.json()

    def alley(self):
        return next(s for s in self.room.view("onur")["scenes"] if s["id"] == "alley")

    def fight(self):
        with self.store._transaction() as db:
            row = db.execute("SELECT scope, data FROM rules_encounters").fetchone()
        return (Scene(*json.loads(row["scope"])), json.loads(row["data"])) if row else None

    def test_saying_it_starts_initiative_with_only_taken_seats(self):
        reply = self.say("Hayduda saldırıyorum!")
        self.assertEqual(reply["roll_note"], "Savaş başladı. Sıra sende.")
        self.assertEqual(sorted(self.fight()[1]["order"]), ["enemy", "onur"])
        alley = self.alley()
        self.assertEqual((alley["rules"]["combat"], alley["rules"]["turn"], alley["can_attack"]), (True, "onur", False))
        # Sırası gelen oyuncu hamlesini savaş panelinden yapabiliyor.
        self.room.post("onur", BASE + "/rules/action", {"request_key": "a", "action": "attack"}).raise_for_status()

    def test_a_friend_who_is_not_the_host_can_start_it_too(self):
        seat, _ = self.room.seat()
        self.say("Saldırıyorum!", seat=seat)
        self.assertEqual(sorted(self.fight()[1]["order"]), sorted(["enemy", "onur", seat]))

    def test_resending_or_repeating_does_not_restart_it(self):
        self.say("Saldırıyorum!")
        before = self.fight()
        self.say("Saldırıyorum!")
        again = self.say("Saldırıyorum!", key="k2")
        self.assertNotIn("roll_note", again)
        self.assertEqual(self.fight(), before)

    def test_unclear_and_off_table_lines_leave_the_scene_calm(self):
        self.say("Saldırıyorum!", key="1", channel="table")
        self.say("Belki hayduda saldırırım.", key="2")
        self.say("Darius'a saldırıyorum.", key="3")
        self.assertIsNone(self.fight())

    def test_microphone_must_hear_the_same_attack_in_every_alternative(self):
        self.say("Saldırıyorum", key="1", spoken=True, alternatives=["Saldırmıyorum"])
        self.assertIsNone(self.fight())
        self.say("Saldırıyorum", key="2", spoken=True, alternatives=["saldırıyorum", "Hayduda saldırıyorum"])
        self.assertIsNotNone(self.fight())
        self.assertNotIn("Kimi hedefliyorsun", self.alley()["messages"][-1]["text"])

    def test_an_open_check_is_named_as_the_reason_and_the_next_try_works(self):
        self.say("Perception zarı atmak istiyorum.", key="1")
        note = self.say("Hayduda saldırıyorum.", key="2")["roll_note"]
        self.assertEqual(note, "Savaş başlamadı. Önce masadaki açık kontrolü çöz.")
        self.room.post("onur", BASE + "/rules/check/cancel", {"request_key": "c"}).raise_for_status()
        self.say("Hayduda saldırıyorum.", key="3")
        self.assertIsNotNone(self.fight())

    def test_a_fallen_bandit_starts_nothing(self):
        self.say("Saldırıyorum!")
        scene, _ = self.fight()
        with self.store._transaction(write=True) as db:
            db.execute("DELETE FROM rules_encounters")
            db.execute("UPDATE scenes SET hp=0 WHERE scope=?", (json.dumps(scene),))
        self.assertNotIn("roll_note", self.say("Hayduda saldırıyorum.", key="2"))
        self.assertIsNone(self.fight())

    def test_the_dm_already_knows_the_fight_is_on_and_who_the_target_is(self):
        seen = []

        def decide(turn):
            seen.append((turn.combat, turn.intent.target_id, turn.attack_odds))
            return Decision("Haydut silahını kaldırıyor.", True, "opponent_bandit")

        self.room.app = create_app(self.store, {"onur": "lead", "guest": "peer"}, decide=decide)
        self.room.host = self.room.client()
        start = self.room.host.post("/?menu=start&seats=4", headers={"origin": "http://localhost"})
        self.assertEqual(start.status_code, 200)
        self.room.state = self.room.host.get("/api/state").json()
        self.room.clients["onur"] = self.room.host
        self.say("Darius, hazır mısın?", key="1")
        self.say("Saldırıyorum!", key="2")
        self.assertEqual(seen[-1], (True, "opponent_bandit", None))
        self.assertFalse(self.alley()["can_attack"])  # ikinci, sıra dışı bir zar açılmaz

    def test_bare_attack_is_not_aimed_at_the_friend_just_spoken_to(self):
        self.say("Darius, hazır mısın?", key="1")
        self.say("Saldırıyorum!", key="2")
        turn = build_turn(self.store, self.fight()[0], "onur", "Saldırıyorum!")
        self.assertEqual(turn.intent.target_id, "opponent_bandit")


if __name__ == "__main__":
    unittest.main()
