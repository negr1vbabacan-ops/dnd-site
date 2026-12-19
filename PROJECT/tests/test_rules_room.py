from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from game_store import GameStore
from room_app import create_app, scene_for
from rules_room import RulesRoom, death_save, hurt, mode_roll
from v4_turn import bounded_check


class RulesRoomTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "dnd.sqlite"
        self.scene = scene_for("alley")

    def room(self, rolls, die):
        stream = iter(rolls)
        store = GameStore(self.path, roll_d20=lambda: next(stream), roll_die=die)
        app = create_app(store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)
        return store, app

    def test_created_character_uses_dexterity_and_weapon_and_survives_reopen(self):
        dice = []
        store, app = self.room([18, 12, 2, 11], lambda sides: dice.append(sides) or 3)
        form = dict(name="Ada", species="elf", archetype="fighter", background="guard",
                    equipment="light", boost="str", minor="wis",
                    str="8", dex="15", con="14", int="10", wis="13", cha="12")
        with TestClient(app, base_url="http://localhost") as player:
            self.assertEqual(player.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False).status_code, 401)
            player.post("/api/join", json={"code": "lead"}).raise_for_status()
            saved = player.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False)
            self.assertEqual(saved.headers.get("location"), "/?character=saved")
            declined = player.post("/", headers={"origin": "http://localhost"}, data={**form, "name": "Bora"}, follow_redirects=False)
            self.assertNotEqual(declined.headers.get("location"), "/?character=saved")
        sheet = GameStore(self.path).rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["name"], sheet["armor"], sheet["scores"][1]), ("Ada", 14, 15))
        self.assertEqual(store.rules.projection(self.scene, "guest")["sheet"]["hp"], 10)
        store.rules.start(self.scene, "start", 5)
        store.rules.act(self.scene, "onur", "strike", "attack")
        reopened = GameStore(self.path)
        hit = reopened.view(self.scene, "onur")["events"][0]
        self.assertEqual((dice, hit["hit"], hit["damage"]), ([6], True, 5))
        self.assertEqual(reopened.rules.projection(self.scene, "onur")["sheet"]["name"], "Ada")

    def test_wizard_rejects_wrong_gear_and_uses_intelligence_with_fire_bolt(self):
        store, app = self.room([18, 8, 2, 11], lambda sides: 5 if sides == 10 else 0)
        form = dict(name="Mira", species="human", archetype="wizard", background="sage",
                    equipment="staff", boost="int", minor="con",
                    str="8", dex="14", con="13", int="15", wis="10", cha="12")
        with TestClient(app, base_url="http://localhost") as player:
            player.post("/api/join", json={"code": "lead"}).raise_for_status()
            for invalid in ({"equipment": "heavy"}, {"wis": "15"}, {"minor": "int"}):
                res = player.post("/", headers={"origin": "http://localhost"}, data={**form, **invalid}, follow_redirects=False)
                self.assertTrue(res.headers["location"].startswith("/?character=invalid"))
            res = player.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False)
            self.assertEqual(res.headers["location"], "/?character=saved")
            self.assertEqual(player.get("/api/state").json()["label"], "Mira")
        store.rules.start(self.scene, "start", 20)
        store.rules.act(self.scene, "onur", "spell", "fire_bolt")
        reopened = GameStore(self.path)
        hit = reopened.view(self.scene, "onur")["events"][0]
        self.assertEqual((hit["hit"], hit["damage"]), (True, 5))
        sheet = reopened.rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["hp"], sheet["armor"], sheet["slots"]), (8, 12, 2))

    def test_close_fight_critical_then_fire_bolt_at_disadvantage(self):
        store, app = self.room([20, 12, 5, 20, 17, 10], lambda sides: 2)
        with TestClient(app, base_url="http://localhost") as dm, TestClient(app, base_url="http://localhost") as first, TestClient(app, base_url="http://localhost") as second:
            for client, code in ((dm, "guide"), (first, "lead"), (second, "side")):
                client.post("/api/join", json={"code": code}).raise_for_status()
            base = "/api/scenes/alley/rules"
            start = {"request_key": "start", "distance": 5}
            self.assertEqual(first.post(base + "/start", json=start).status_code, 403)
            dm.post(base + "/start", json=start).raise_for_status()
            strike = {"request_key": "hit", "action": "attack"}
            self.assertEqual(second.post(base + "/action", json=strike).status_code, 409)
            answer = first.post(base + "/action", json=strike)
            answer.raise_for_status()
            self.assertEqual(first.post(base + "/action", json=strike).json(), answer.json())
            self.assertEqual(first.post(base + "/action", json={**strike, "request_key": "extra"}).status_code, 409)
            first.post(base + "/action", json={"request_key": "end", "action": "end"}).raise_for_status()
            second.post(base + "/action", json={"request_key": "fire", "action": "fire_bolt"}).raise_for_status()
        reopened = GameStore(self.path)
        first_hit, second_hit = reopened.view(self.scene, "guest")["events"]
        self.assertEqual((first_hit["critical"], first_hit["damage"]), (True, 7))
        self.assertEqual((second_hit["roll"], second_hit["hp"]), (10, 0))
        self.assertFalse(reopened.npc_can_speak(self.scene))
        self.assertFalse(reopened.rules.projection(self.scene, "onur")["combat"])

    def test_opening_enemy_hit_healing_spell_slot_and_bonus_potion(self):
        dice = []
        def die(sides):
            dice.append(sides)
            return 4
        store, _ = self.room([2, 5, 19, 18], die)
        store.rules.start(self.scene, "start", 5)
        self.assertEqual(store.rules.projection(self.scene, "guest")["own_hp"], 5)
        store.rules.act(self.scene, "guest", "cast", "cure_wounds")
        store.rules.act(self.scene, "guest", "drink", "potion")
        self.assertEqual(dice, [6, 8, 8, 4, 4])
        view = GameStore(self.path).rules.projection(self.scene, "guest")
        self.assertEqual((view["own_hp"], view["slots"], view["potions"]), (10, 1, 0))
        with self.assertRaises(ValueError):
            store.rules.act(self.scene, "guest", "second-potion", "potion")

    def test_distance_shove_and_prone_advance(self):
        store, _ = self.room([18, 12, 2, 1], lambda sides: 2)
        store.rules.start(self.scene, "start", 20)
        with self.assertRaises(ValueError):
            store.rules.act(self.scene, "onur", "too-far", "attack")
        store.rules.act(self.scene, "onur", "approach", "move", feet=15)
        result = store.rules.act(self.scene, "onur", "trip", "shove")
        self.assertIn("düşürüldü", result["text"])
        with self.assertRaises(ValueError):
            store.rules.act(self.scene, "onur", "extra", "attack")

    def test_campaign_rejects_parallel_fights_but_allows_another_campaign(self):
        store, _ = self.room([18, 12, 2, 18, 12, 2], lambda sides: 2)
        other_scene = self.scene._replace(scene_id="other")
        other_campaign = other_scene._replace(campaign_id="other")
        for scene in (other_scene, other_campaign):
            store.create_scene(scene, visible_to=("onur", "guest"), active_player="onur",
                               hp=9, armor_class=15, attack_modifier=5, damage_on_hit=4)
        store.rules.start(self.scene, "start", 5)
        with self.assertRaisesRegex(ValueError, "sürmekte olan"):
            store.rules.start(other_scene, "start", 5)
        store.rules.start(other_campaign, "start", 5)
        self.assertTrue(store.rules.projection(other_campaign, "onur")["combat"])

    def test_provider_suggestion_cannot_mutate_active_adventure(self):
        store, _ = self.room([18, 12, 2], lambda sides: 2)
        store.rules.start(self.scene, "start", 5)
        before = store.adventure.snapshot(self.scene)
        turn = store.post_table_message(self.scene, "onur", "idea", "Çanın ipine asılıyorum.")
        store.record_dm_decision(self.scene, "onur", turn["id"], "İp rüzgârda sallanıyor.",
                                 None, ("signal", "safe", False))
        self.assertEqual(store.adventure.snapshot(self.scene), before)
        self.assertTrue(store.has_table_reply(self.scene, f"internal-turn:{turn['id']}"))

    def test_creative_check_preserves_stakes_and_ignores_automatic_nat_one_failure(self):
        store, app = self.room([1], lambda sides: 1)
        base = "/api/scenes/alley/rules"
        offer = {
            "request_key": "offer", "player": "onur", "ability": "str", "dc": 6,
            "proficient": True, "advantage": True, "disadvantage": True,
            "stakes": "Kepenk kayabilir.", "success": "Kepenk sağlam kaldı.", "failure": "Kepenk suya düştü.",
        }
        with TestClient(app, base_url="http://localhost") as dm, TestClient(app, base_url="http://localhost") as first:
            dm.post("/api/join", json={"code": "guide"}).raise_for_status()
            first.post("/api/join", json={"code": "lead"}).raise_for_status()
            dm.post(base + "/offer", json=offer).raise_for_status()
            state = first.get("/api/state").json()["scenes"][0]["rules"]
            self.assertNotIn("dc", state)
            self.assertEqual(state["proposed_stakes"], offer["stakes"])
            body = {"request_key": "check"}
            payload = first.post(base + "/check", json=body).json()
            # The original contract is untouched.
            self.assertEqual(payload["success"], True)
            self.assertEqual(payload["text"], offer["success"])
            # The answer now also carries the arithmetic behind the verdict.
            roll = payload["roll"]
            self.assertEqual(roll["die"], 1)
            self.assertEqual(roll["dc"], 6)
            self.assertEqual(roll["ability"], "str")
            self.assertEqual(roll["mode"], "normal")
            self.assertEqual(roll["total"], roll["die"] + roll["modifier"])
            self.assertEqual(sum(part["value"] for part in roll["parts"]), roll["modifier"])
            self.assertEqual(roll["total"] >= roll["dc"], payload["success"])
            # Replaying the same request key returns the identical payload.
            self.assertEqual(first.post(base + "/check", json=body).json(), payload)
        self.assertFalse(store.rules.projection(self.scene, "onur")["check"])

    def test_check_payload_breaks_the_modifier_down_without_proficiency(self):
        store, app = self.room([12, 3], lambda sides: 1)
        base = "/api/scenes/alley/rules"
        offer = {
            "request_key": "offer", "player": "onur", "ability": "str", "dc": 10,
            "proficient": False, "advantage": False, "disadvantage": False,
            "stakes": "Kapı gıcırdar.", "success": "Kapı sessiz açıldı.", "failure": "Kapı gıcırdadı.",
        }
        with TestClient(app, base_url="http://localhost") as dm, TestClient(app, base_url="http://localhost") as first:
            dm.post("/api/join", json={"code": "guide"}).raise_for_status()
            first.post("/api/join", json={"code": "lead"}).raise_for_status()
            dm.post(base + "/offer", json=offer).raise_for_status()
            roll = first.post(base + "/check", json={"request_key": "check"}).json()["roll"]
        parts = {part["label"]: part["value"] for part in roll["parts"]}
        self.assertEqual(parts["Ustalık"], 0, "ustalık yoksa kırılımda 0 görünür")
        self.assertEqual(parts["Temel"], roll["modifier"], "ustalıksız değiştirici tabana eşit")
        self.assertEqual(roll["die"], 12)
        self.assertEqual(roll["total"], 12 + roll["modifier"])
        self.assertEqual(roll["mode"], "normal")
        self.assertEqual(roll["dc"], 10)

    def test_bounded_check_without_modifier_keeps_the_old_shape(self):
        check = {"dc": 12, "ability": "dex", "success": "Oldu.", "failure": "Olmadı."}
        self.assertEqual(bounded_check(check, 12, True), {"success": True, "text": "Oldu."})
        self.assertEqual(bounded_check(check, 5, False), {"success": False, "text": "Olmadı."})

    def test_impossible_check_still_reports_the_arithmetic(self):
        check = {"dc": 30, "ability": "str", "impossible": True,
                 "success": "Olur.", "failure": "Olmaz."}
        result = bounded_check(check, 7, False, modifier=1, parts=(("Temel", 1), ("Ustalık", 0)))
        self.assertEqual(result["success"], False)
        self.assertEqual(result["text"], "Olmaz.")
        self.assertEqual(result["roll"]["total"], 8)
        self.assertEqual(result["roll"]["dc"], 30)
        self.assertEqual(result["roll"]["parts"], [{"label": "Temel", "value": 1},
                                                   {"label": "Ustalık", "value": 0}])

    def test_death_save_and_massive_damage(self):
        pc = RulesRoom._fresh("onur")
        hurt(pc, 12)
        self.assertTrue(pc["prone"])
        death_save(pc, 1)
        self.assertEqual(pc["failures"], 2)
        death_save(pc, 20)
        self.assertEqual((pc["hp"], pc["failures"]), (1, 0))
        hurt(pc, 13)
        self.assertTrue(pc["dead"])
        for expected in (False, False, True):
            if expected is False and pc["dead"]:
                pc = RulesRoom._fresh("onur")
                hurt(pc, 12)
            death_save(pc, 10)
            self.assertEqual(pc["stable"], expected)

    def test_roll_mode_uses_one_die_when_both_apply(self):
        rolls = iter([2, 19])
        self.assertEqual(mode_roll(lambda: next(rolls), True, True), 2)
        self.assertEqual(next(rolls), 19)
