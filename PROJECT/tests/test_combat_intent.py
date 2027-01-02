"""Açık saldırı sözü savaşı başlatır; belirsiz, şaka, soru, geçmiş ve masa dışı söz başlatmaz."""

import json
import unittest

import pytest
from combat_intent import fight_target
from dm_turn import Decision, build_turn, local_dm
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
    assert fight_target(text, ENTITIES) == "opponent_bandit"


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
    assert fight_target(text, ENTITIES) is None


def test_a_scene_without_the_bandit_has_no_one_to_fight():
    assert fight_target("Saldırıyorum!", scene_entities("secret", False)) is None


@pytest.mark.parametrize(
    ("text", "target"),
    [
        ("Darius'a saldırıyorum.", "companion_darius"),
        ("Dariusa saldırıyorum", "companion_darius"),
        ("Yoldaşa kılıcımla vuruyorum.", "companion_darius"),
        ("Darius'u yumrukluyorum.", "companion_darius"),
        ("SELMA'YA SALDIRIYORUM!", "guard_selma"),
        ("Muhafıza saldırıyoruz!", "guard_selma"),
        ("Selma'ya kılıcımı çekip saldırıyorum.", "guard_selma"),
        ("Selma'ya doğru koşup vuruyorum.", "guard_selma"),
        ("Selma'nın suratına yumruk atıyorum.", "guard_selma"),
        ("Selma'ya ok atıyorum.", "guard_selma"),
        ("Selma'yı öldürüyorum.", "guard_selma"),
        ("Selma'nın üzerine atlıyorum.", "guard_selma"),
        ("Haydutla birlikte Selma'ya saldırıyorum.", "guard_selma"),
        ("İşçiye saldırıyorum.", "worker_mill"),
        ("Değirmen işçisine tekme atıyorum.", "worker_mill"),
        ("Değirmen işçisinin karnına vuruyorum.", "worker_mill"),
    ],
)
def test_a_clear_attack_on_a_person_names_them(text, target):
    assert fight_target(text, ENTITIES) == target


@pytest.mark.parametrize(
    "text",
    [
        "Selma'nın omzuna vuruyorum.",
        "Darius'un sırtına vuruyorum.",
        "Selma'ya kılıcımı atıyorum.",
        "Selma'ya yardım için saldırıyorum.",
        "Selma'ya bakıp saldırıyorum.",
        "Selma'yla birlikte saldırıyorum.",
        "Selma'ya mı saldırıyorum?",
        "Selma'ya saldırıyormuş gibi yapıyorum.",
        "Selma'ya saldırmıyorum.",
        "Darius'a ve Selma'ya saldırıyorum.",
        "Selma, saldırıyorum!",
        "OOC Selma'ya saldırıyorum",
        "Selma'ya saldırmak istiyorum.",
        "Selma'ya halatı atıyorum.",
        "Haydut Selma'ya saldırıyor.",
    ],
)
def test_friendly_or_unclear_words_never_turn_on_a_person(text):
    assert fight_target(text, ENTITIES) not in ("guard_selma", "companion_darius", "worker_mill")


class TableCase(unittest.TestCase):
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


class AttackStartsFightTests(TableCase):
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
        self.assertEqual(again["roll_note"], "Zarını at.")
        scene, now = self.fight()
        # Yalnız gerçekten yeniden söylenen söz sayılır (zar ekranı açılsın diye); yinelenen istek değil.
        self.assertEqual((now.pop("calls"), now.pop("last")), ({"onur": 1}, {"onur": "attack"}))
        self.assertEqual((scene, now), before)

    def test_unclear_and_off_table_lines_leave_the_scene_calm(self):
        self.say("Saldırıyorum!", key="1", channel="table")
        self.say("Belki hayduda saldırırım.", key="2")
        self.assertIsNone(self.fight())

    def test_microphone_must_hear_the_same_attack_in_every_alternative(self):
        self.say("Saldırıyorum", key="1", spoken=True, alternatives=["Saldırmıyorum"])
        self.assertIsNone(self.fight())
        self.say("Saldırıyorum", key="2", spoken=True, alternatives=["saldırıyorum", "Hayduda saldırıyorum"])
        self.assertIsNotNone(self.fight())
        self.assertNotIn("Kimi hedefliyorsun", self.alley()["messages"][-1]["text"])

    def test_an_open_check_is_named_as_the_reason_and_the_next_try_works(self):
        self.say("Haydudun adımlarını dinliyorum, Perception zarı atmak istiyorum.", key="1")
        note = self.say("Hayduda saldırıyorum.", key="2")["roll_note"]
        self.assertEqual(note, "Savaş başlamadı. Masada bekleyen bir zar var. Önce o atılmalı.")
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

    def test_the_dm_is_not_waited_for_and_no_second_die_is_offered(self):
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
        self.assertEqual(len(seen), 1)  # saldırı sözü modeli beklemez, zar hemen gelir
        alley = self.alley()
        self.assertEqual((alley["rules"]["strike"], alley["can_attack"]), (True, False))
        self.say("Darius, geri çekil!", key="3")
        self.assertEqual(seen[-1][0], True)  # DM savaşı bilir

    def test_bare_attack_is_not_aimed_at_the_friend_just_spoken_to(self):
        self.say("Darius, hazır mısın?", key="1")
        self.say("Saldırıyorum!", key="2")
        turn = build_turn(self.store, self.fight()[0], "onur", "Saldırıyorum!")
        self.assertEqual(turn.intent.target_id, "opponent_bandit")


class AttackOnPersonTests(TableCase):
    """Selma, Darius ve işçiye saldırı da sıralı savaştır (KR16); onlar bu dövüşü istemez."""

    def act(self, action, key, seat="onur", **more):
        return self.store.rules.act(self.fight()[0], seat, key, action, **more)["text"]

    def rules(self):
        return self.alley()["rules"]

    def member(self, seat="onur"):
        return next(m for m in self.rules()["party"] if m["id"] == seat)

    def health(self):
        return self.store.combat_status(self.fight()[0], "onur")

    def test_the_named_person_is_the_one_in_the_fight(self):
        self.assertEqual(self.say("Selma'ya saldırıyorum!")["roll_note"], "Savaş başladı. Sıra sende.")
        rules = self.rules()
        self.assertEqual((rules["combat"], rules["foe"], rules["foe_name"]), (True, "guard_selma", "Selma"))
        before = self.health()
        self.assertIn("Selma", self.act("attack", "a"))
        after = self.health()
        self.assertEqual([target for target in before if after[target] < before[target]], ["guard_selma"])
        self.assertIn({"id": "guard_selma", "state": "huzursuz"}, self.rules()["npcs"])

    def test_they_wait_for_the_first_blow_and_answer_only_the_attacker(self):
        friend, _ = self.room.seat()
        self.say("Darius'a saldırıyorum!")
        while (turn := self.rules()["turn"]) != "onur":
            self.act("end", "pass-" + turn, turn)
        before = {seat: self.member(seat)["hp"] for seat in ("onur", friend)}
        self.act("attack", "a")
        self.act("end", "e")
        while (turn := self.rules()["turn"]) != "onur":
            self.act("end", "pass2-" + turn, turn)
        self.assertLess(self.member("onur")["hp"], before["onur"])
        self.assertEqual(self.member(friend)["hp"], before[friend])

    def test_a_round_without_an_attack_ends_it(self):
        self.say("Selma'ya saldırıyorum!")
        text = self.act("end", "e")
        self.assertIn("Selma saldırı durunca silahını indirdi", text)
        self.assertFalse(self.rules()["combat"])
        self.assertEqual(self.member()["hp"], self.member()["max_hp"])

    def test_they_knock_out_but_never_kill(self):
        self.say("Selma'ya saldırıyorum!")
        scene, _ = self.fight()
        with self.store._transaction(write=True) as db:
            fight, party = self.store.rules._load(db, scene), self.store.rules._party(db, scene)
            party["onur"].update(hp=1)
            self.store.rules._save(db, scene, fight, party)
        self.act("attack", "a")
        ended = self.act("end", "e")
        self.assertIn("Selma son darbeyi indirmedi", ended)
        self.assertIn("güçlükle kendine geldi", ended)  # dövüş bitti; oyuncu 0 HP'de takılı kalmaz
        me = self.member()
        self.assertEqual((me["hp"], me["stable"], me["dead"]), (1, False, False))
        self.assertFalse(self.rules()["combat"])

    def test_the_worker_runs_instead_of_fighting(self):
        self.say("İşçiye saldırıyorum!")
        self.act("shove", "a")
        self.assertIn("Değirmen işçisi dövüşmedi", self.act("end", "e"))
        self.assertFalse(self.rules()["combat"])
        self.assertEqual(self.member()["hp"], self.member()["max_hp"])

    def test_afterwards_the_same_person_or_the_bandit_can_still_be_fought(self):
        for number, (line, foe) in enumerate(
            [("Selma'ya saldırıyorum!", "guard_selma")] * 2 + [("Hayduda saldırıyorum!", "opponent_bandit")]
        ):
            self.say(line, key=f"k{number}")
            self.assertEqual((self.rules()["combat"], self.rules()["foe"]), (True, foe))
            if foe != "opponent_bandit":
                self.act("end", f"e{number}")
                self.assertFalse(self.rules()["combat"])

    def test_killing_them_is_remembered_and_starts_nothing_again(self):
        self.say("Selma'yı öldürüyorum!")
        scene, _ = self.fight()
        with self.store._transaction(write=True) as db:
            db.execute("UPDATE combat_targets SET hp=1 WHERE target_id='guard_selma'")
        self.assertIn("Karşılaşma bitti.", self.act("attack", "a"))
        self.assertIn("guard_selma", self.store.known_deaths(scene, ("onur",)))
        self.assertNotIn("roll_note", self.say("Selma'ya saldırıyorum!", key="k2"))
        self.assertFalse(self.rules()["combat"])

    def test_microphone_must_hear_the_same_person(self):
        self.say("Selma'ya saldırıyorum", key="1", spoken=True, alternatives=["Hayduda saldırıyorum"])
        self.assertIsNone(self.fight())

    def test_the_dm_knows_who_the_fight_is_with(self):
        self.say("Selma'ya saldırıyorum!")
        turn = build_turn(self.store, self.fight()[0], "onur", "Selma'ya saldırıyorum!")
        self.assertEqual((turn.combat, turn.foe, turn.intent.target_id), (True, "guard_selma", "guard_selma"))
        self.assertIn("Selma", local_dm(turn).narration)

    def test_a_fight_saved_before_this_change_is_still_with_the_bandit(self):
        self.say("Hayduda saldırıyorum!")
        with self.store._transaction(write=True) as db:
            db.execute("UPDATE rules_encounters SET data=json_remove(data,'$.foe','$.provoked')")
        self.assertEqual(self.rules()["foe_name"], "Haydut")
        self.act("attack", "a")
        self.act("end", "e")
        self.assertLess(self.member()["hp"], self.member()["max_hp"])


if __name__ == "__main__":
    unittest.main()
