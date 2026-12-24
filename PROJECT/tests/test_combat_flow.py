"""KR18: söylenen saldırı sırayı, zarı, sonucu ve karşılığı akıtır; DM sonucu tek seferde anlatır."""

import json

import pytest
from combat_intent import combat_order, heard_once
from dm_audit import event_claims
from dm_turn import Decision
from fastapi.testclient import TestClient
from ollama_dm import make_dm
from player_intent import scene_entities, visitor_for
from tests.test_combat_intent import TableCase
from tests.test_lobby import Room

from game_store import GameStore, Scene
from room_app import create_app, scene_for

BASE = "/api/scenes/alley"
ENTITIES = scene_entities("alley", False)


@pytest.mark.parametrize(
    ("text", "foe", "order"),
    [
        ("Selma'ya saldırıyorum!", "guard_selma", "attack"),
        ("Tekrar saldırıyorum.", "guard_selma", "attack"),
        ("Vuruyorum!", "guard_selma", "attack"),
        ("Suratına tokat attım.", "guard_selma", "attack"),
        ("Kılıcımı savuruyorum.", "opponent_bandit", "attack"),
        ("Fire Bolt atıyorum.", "opponent_bandit", "fire_bolt"),
        ("Savunmaya geçiyorum.", "guard_selma", "dodge"),
        ("Silahımı indiriyorum.", "guard_selma", "end"),
        ("Sıramı bitiriyorum.", "opponent_bandit", "end"),
        ("Geri çekiliyorum.", "opponent_bandit", "retreat"),
        ("Dövüşten çekiliyorum.", "guard_selma", "retreat"),
        ("Arkamı dönüp kaçıyorum!", "opponent_bandit", "retreat"),
        ("Geri çekilelim mi?", "opponent_bandit", None),
        ("Bir adım geri atıyorum.", "opponent_bandit", None),
        ("Geri çekilmiyorum.", "opponent_bandit", None),
        # başka hedef, soru, plan, vazgeçme: hamle değil
        ("Darius'a saldırıyorum.", "guard_selma", None),
        ("Hayduda saldırıyorum.", "guard_selma", None),
        ("Saldırıyorum mu?", "guard_selma", None),
        ("Belki saldırırım.", "guard_selma", None),
        ("Saldırmıyorum.", "guard_selma", None),
        ("Kapıya vuruyorum.", "guard_selma", None),
        ("Selma, dur artık!", "guard_selma", None),
        ("Selma'yı savunuyorum.", "opponent_bandit", None),
    ],
)
def test_what_is_said_in_a_fight_becomes_a_move(text, foe, order):
    assert combat_order(text, ENTITIES, foe) == order


def test_a_garbled_hearing_does_not_block_a_clear_one():
    assert heard_once(["attack", None], ["action", "open"]) == "attack"
    assert heard_once(["attack", None], ["action", "correction"]) is None
    assert heard_once(["attack", None], ["action", "action"]) is None
    assert heard_once(["guard_selma", "opponent_bandit"], ["action", "action"]) is None
    assert heard_once([None, "attack"], ["open", "action"]) is None


class FlowTests(TableCase):
    def setUp(self):
        # Sunucunun hasar zarı da sabit: rastgele yüksek hasar haydudu düşürüp savaşı erken bitirebilir.
        self.room = Room(self, die=lambda sides: 1)
        self.store = GameStore(self.room.path, roll_d20=lambda: 17, roll_die=lambda sides: 1)

    def strike(self, key="s", seat="onur"):
        return self.room.post(seat, BASE + "/rules/strike", {"request_key": key})

    def rules(self):
        return self.alley()["rules"]

    def test_attack_roll_reply_and_turn_flow_in_one_go(self):
        self.say("Selma'ya saldırıyorum!")
        self.assertTrue(self.rules()["strike"])
        before = self.rules()
        result = self.strike().json()
        self.assertEqual(result["success"], True)
        self.assertEqual(result["roll"]["die"], 17)
        self.assertEqual(result["roll"]["total"], 17 + result["roll"]["modifier"])
        self.assertNotIn("dc", result["roll"])  # hedefin zırhı oyuncuya gitmez
        self.assertNotIn("Hamle isabet etti", result["text"])  # kuru kayıt masaya gitmez
        self.assertIn("Selma", result["text"])  # karşılık aynı akışta
        after = self.rules()
        self.assertEqual((after["turn"], after["round"], after["strike"]), ("onur", before["round"] + 1, False))
        # Tekrar gönderilen istek ikinci darbe değildir.
        health = self.store.combat_status(self.fight()[0], "onur")
        self.assertEqual(self.strike().json(), result)
        self.assertEqual(self.store.combat_status(self.fight()[0], "onur"), health)
        self.assertEqual(self.strike("s2").status_code, 409)

    def test_the_attack_button_answers_with_its_die_too(self):
        self.say("Selma'ya saldırıyorum!")
        self.strike()
        body = {"request_key": "b", "action": "attack"}
        result = self.room.post("onur", BASE + "/rules/action", body).json()
        self.assertEqual((result["success"], result["roll"]["die"]), (True, 17))
        self.assertEqual(result["roll"]["total"], 17 + result["roll"]["modifier"])
        self.assertEqual(set(result["roll"]), {"die", "modifier", "total"})  # hedefin zırhı gitmez
        self.assertEqual(self.room.post("onur", BASE + "/rules/action", body).json(), result)
        end = self.room.post("onur", BASE + "/rules/action", {"request_key": "e", "action": "end"}).json()
        self.assertEqual(set(end), {"text"})

    def test_the_next_blow_only_needs_saying(self):
        self.say("Selma'ya saldırıyorum!")
        self.strike()
        self.assertEqual(self.say("Bir daha vuruyorum!", key="k2")["roll_note"], "Zarını at.")
        self.assertEqual(self.strike("s2").status_code, 200)
        self.say("Bir daha vuruyorum!", key="k2")  # aynı satırın yeniden gönderimi yeni zar açmaz
        self.assertFalse(self.rules()["strike"])

    def test_an_attack_said_early_waits_for_its_turn(self):
        friend, _ = self.room.seat()
        self.say("Hayduda saldırıyorum!")
        first = self.rules()["turn"]
        other = friend if first == "onur" else "onur"
        if first != "onur":
            self.assertFalse(self.rules()["strike"])
        else:
            self.assertIn("sıranı bekliyor", self.say("Hayduda saldırıyorum!", "f", friend)["roll_note"])
        self.assertEqual(self.strike("early", other).status_code, 409)
        self.room.post(first, BASE + "/rules/action", {"request_key": "e", "action": "end"}).raise_for_status()
        self.assertEqual(self.strike("now", other).status_code, 200)

    def test_changing_your_mind_or_ending_the_turn_drops_it(self):
        self.say("Selma'ya saldırıyorum!")
        self.say("Vazgeçtim, saldırmıyorum.", key="k2")
        self.assertFalse(self.rules()["strike"])
        self.say("Saldırıyorum!", key="k3")
        self.assertTrue(self.rules()["strike"])
        self.say("Silahımı indiriyorum.", key="k4")
        self.assertFalse(self.rules()["combat"])  # kimse vurmadı: Selma da silahını indirdi
        self.assertEqual(self.strike().status_code, 409)

    def test_dodge_is_said_and_the_turn_moves_on(self):
        self.say("Hayduda saldırıyorum!")
        self.strike()
        turn = self.rules()["round"]
        self.say("Savunmaya geçiyorum.", key="k2")
        self.assertEqual(self.rules()["round"], turn + 1)

    def test_far_away_the_attacker_closes_in_first(self):
        self.say("Hayduda saldırıyorum!")
        scene, _ = self.fight()
        for distance, reached in ((25, True), (90, False)):
            with self.store._transaction(write=True) as db:
                fight, party = self.store.rules._load(db, scene), self.store.rules._party(db, scene)
                fight["position"].update(onur=0, enemy=distance)
                fight.update(declared={"onur": "attack"}, action=False, distance=30, ended=False)
                fight["index"] = fight["order"].index("onur")
                party["onur"].update(hp=party["onur"]["max_hp"])
                self.store.rules._save(db, scene, fight, party)
            result = self.strike(f"far{distance}").json()
            self.assertEqual("roll" in result, reached, result)
            self.assertEqual("yetişemiyor" in result["text"], not reached)

    def test_the_passing_visitor_can_be_attacked_and_runs(self):
        self.say("Selma, merhaba.", key="k0")
        with self.store._transaction() as db:
            scope = db.execute("SELECT scope FROM adventure_runs").fetchone()["scope"]
        visitor = visitor_for(Scene(*json.loads(scope)))
        self.say(f"{visitor.name}'a saldırıyorum!")
        self.assertEqual((self.rules()["foe"], self.rules()["strike"]), (visitor.id, True))
        self.assertIn(f"{visitor.name} dövüşmedi", self.strike().json()["text"])

    def test_a_panel_attack_replaces_the_spoken_one(self):
        self.say("Hayduda saldırıyorum!")
        self.room.post("onur", BASE + "/rules/action", {"request_key": "a", "action": "attack"}).raise_for_status()
        self.assertFalse(self.rules()["strike"])


def table(tmp_path, decide, d20=lambda: 17):
    store = GameStore(tmp_path / "flow.sqlite", roll_die=lambda sides: 1, roll_d20=d20)
    app = create_app(store, {"onur": "a", "guest": "b"}, decide=decide, adventure=True)
    return store, TestClient(app, base_url="http://localhost")


def lines(client):
    return [m["text"] for m in client.get("/api/state").json()["scenes"][0]["messages"] if m["author"] == "dm"]


def test_the_model_narrates_the_resolved_exchange_once_and_after_the_roll(tmp_path):
    contexts = []

    def chat(payload):
        contexts.append(json.loads(payload["messages"][1]["content"]))
        narration = "Selma omzunu tutup dişlerini sıkıyor. \"Bunu yapma!\" Kılıcı artık havada."
        answer = {"narration": narration, "intent": "action", "target_id": "guard_selma", "allow_attack": False}
        return {"message": {"content": json.dumps(answer)}}

    store, client = table(tmp_path, make_dm("mock", chat))
    with client as host:
        host.post("/api/join", json={"code": "a"}).raise_for_status()
        host.post(BASE + "/table", json={"request_key": "1", "text": "Selma'ya saldırıyorum!"}).raise_for_status()
        assert contexts == []  # zar modeli beklemez
        rules = host.get("/api/state").json()["scenes"][0]["rules"]
        if rules["turn"] == "guest":
            store.rules.act(scene_for("alley"), "guest", "pass", "end")
        result = host.post(BASE + "/rules/strike", json={"request_key": "s"}).json()
        assert len(contexts) == 1
        assert contexts[0]["resolved_action"].startswith("Hamle isabet etti.") and "facts" not in result
        assert "Selma" in contexts[0]["rakip"]
        assert "combat_scope" not in contexts[0]
        assert lines(host)[-1].startswith("Selma omzunu tutup")
        host.post(BASE + "/rules/strike", json={"request_key": "s"}).raise_for_status()
        assert len(contexts) == 1  # yeniden gönderim ikinci anlatım üretmez


def test_a_risky_move_is_narrated_after_its_roll(tmp_path):
    seen = []

    def decide(turn):
        seen.append(turn.resolved_action)
        if turn.resolved_action:
            return Decision("Taşlar gıcırdayıp aralanıyor; yolcunun sesi yaklaşıyor.")
        return Decision("Geçidin taşları suyun altında oynuyor.", adventure_move=("open_route", "risky", False))

    store, client = table(tmp_path, decide)
    with client as host:
        host.post("/api/join", json={"code": "a"}).raise_for_status()
        spoken = {"request_key": "1", "text": "Bakım geçidini açıyorum.", "spoken": True, "alternatives": []}
        host.post(BASE + "/table", json=spoken).raise_for_status()
        adventure = host.get("/api/state").json()["scenes"][0]["adventure"]
        assert adventure["confirm"] is False  # net duyulan söz ayrıca onay istemez
        body = {"request_key": "r", "action_id": adventure["check_action"]}
        for _ in range(2):
            host.post(BASE + "/adventure-check", json=body).raise_for_status()
        assert len(seen) == 2 and "güzergâh açılıyor" in seen[1]
        assert lines(host)[-1].startswith("Taşlar gıcırdayıp")


def test_audit_lets_the_dm_say_only_what_really_happened():
    class Turn:
        resolved_check = None
        resolved_action = "Hamle ıskaladı. Selma gard aldı."

    assert not event_claims("Kılıcın boşluğu yarıyor, ıskaladın.", Turn)
    assert event_claims("Omzuna isabet ettin.", Turn)
