import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import rules_room
from fastapi.testclient import TestClient
from rules_room import SHEETS, Report, RulesRoom, death_save, hurt, mode_roll
from v4_turn import bounded_check

from game_store import GameStore
from room_app import create_app, scene_for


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
        form = dict(
            name="Ada",
            species="elf",
            archetype="fighter",
            background="soldier",
            lineage="high",
            species_skill="perception",
            class_skill_1="acrobatics",
            class_skill_2="survival",
            equipment="light",
            boost="str",
            minor="con",
            str="8",
            dex="15",
            con="14",
            int="10",
            wis="13",
            cha="12",
        )
        with TestClient(app, base_url="http://localhost") as player:
            self.assertEqual(
                player.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False).status_code,
                401,
            )
            player.post("/api/join", json={"code": "lead"}).raise_for_status()
            saved = player.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False)
            self.assertEqual(saved.headers.get("location"), "/?character=saved")
            declined = player.post(
                "/", headers={"origin": "http://localhost"}, data={**form, "name": "Bora"}, follow_redirects=False
            )
            self.assertNotEqual(declined.headers.get("location"), "/?character=saved")
        sheet = GameStore(self.path).rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["name"], sheet["armor"], sheet["scores"][1]), ("Ada", 15, 15))  # 14 + Defense
        self.assertEqual(store.rules.projection(self.scene, "guest")["sheet"]["hp"], 10)
        store.rules.start(self.scene, "start", 5)
        store.rules.act(self.scene, "onur", "strike", "attack")
        reopened = GameStore(self.path)
        hit = reopened.view(self.scene, "onur")["events"][0]
        # Soldier's Savage Attacker rolls the weapon die twice and keeps the higher total.
        self.assertEqual((dice, hit["hit"], hit["damage"]), ([6, 6], True, 5))
        self.assertEqual(reopened.rules.projection(self.scene, "onur")["sheet"]["name"], "Ada")

    def test_wizard_rejects_wrong_gear_and_uses_intelligence_with_fire_bolt(self):
        store, app = self.room([18, 8, 2, 11], lambda sides: 5 if sides == 10 else 0)
        form = dict(
            name="Mira",
            species="human",
            archetype="wizard",
            background="sage",
            species_skill="insight",
            species_feat="magic_initiate_druid",
            class_skill_1="investigation",
            class_skill_2="religion",
            mi_wizard_cantrip_1="light",
            mi_wizard_cantrip_2="mage_hand",
            mi_wizard_spell="shield",
            mi_wizard_ability="int",
            mi_druid_cantrip_1="druidcraft",
            mi_druid_cantrip_2="guidance",
            mi_druid_spell="goodberry",
            mi_druid_ability="wis",
            equipment="staff",
            boost="int",
            minor="con",
            str="8",
            dex="14",
            con="13",
            int="15",
            wis="10",
            cha="12",
        )
        with TestClient(app, base_url="http://localhost") as player:
            player.post("/api/join", json={"code": "lead"}).raise_for_status()
            for invalid in ({"equipment": "heavy"}, {"wis": "15"}, {"minor": "int"}):
                res = player.post(
                    "/", headers={"origin": "http://localhost"}, data={**form, **invalid}, follow_redirects=False
                )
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

    @patch.dict(rules_room.FOE_HP, {2: 9})  # ikinci darbede düşsün
    def test_close_fight_critical_then_fire_bolt_at_disadvantage(self):
        store, app = self.room([20, 12, 5, 20, 17, 10], lambda sides: 2)
        with (
            TestClient(app, base_url="http://localhost") as dm,
            TestClient(app, base_url="http://localhost") as first,
            TestClient(app, base_url="http://localhost") as second,
        ):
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

        store, _ = self.room([2, 5, 19, 18, 2], die)  # rakip iki oyuncuya da vurur, ikincisini ıskalar
        store.rules.start(self.scene, "start", 5)
        self.assertEqual(store.rules.projection(self.scene, "guest")["own_hp"], 5)
        store.rules.act(self.scene, "guest", "cast", "cure_wounds")
        store.rules.act(self.scene, "guest", "drink", "potion")
        self.assertEqual(dice, [6, 8, 8, 4, 4])
        view = GameStore(self.path).rules.projection(self.scene, "guest")
        self.assertEqual((view["own_hp"], view["slots"], view["potions"]), (10, 1, 0))
        with self.assertRaises(ValueError):
            store.rules.act(self.scene, "guest", "second-potion", "potion")

    def test_the_opponent_meets_the_size_of_the_group(self):
        store, _ = self.room([18, 12, 2], lambda sides: 2)
        store.rules.start(self.scene, "start", 5)
        self.assertEqual(self.foe_hp(store), rules_room.FOE_HP[2])
        self.assertEqual(store.rules.projection(self.scene, "onur")["foe_health"]["step"], rules_room.HEALTH_STEPS)

    def test_one_player_meets_a_lighter_opponent(self):
        store, _ = self.room([18, 2], lambda sides: 2)
        store.rules.start(self.scene, "start", 5, seated={"onur"})
        self.assertEqual(self.foe_hp(store), rules_room.FOE_HP[1])

    def test_a_second_blow_reaches_only_someone_close(self):
        for near, wounded in ((True, 2), (False, 1)):
            with self.subTest(near=near):
                self.setUp()
                store, _ = self.room([20, 19, 1, 15, 15], lambda sides: 2)
                store.rules.start(self.scene, "start", 5)
                if not near:
                    store.rules.act(self.scene, "guest", "slip", "disengage")
                    store.rules.act(self.scene, "guest", "back", "move", feet=-20)
                for seat in ("guest", "onur"):
                    store.rules.act(self.scene, seat, "end-" + seat, "end")
                party = store.rules.projection(self.scene, "onur")["party"]
                self.assertEqual(sum(member["hp"] < member["max_hp"] for member in party), wounded)

    def foe_hp(self, store):
        with store._transaction() as db:
            return store.rules._enemy(db, self.scene, rules_room.DEFAULT_TARGET)["hp"]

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
            store.create_scene(
                scene,
                visible_to=("onur", "guest"),
                active_player="onur",
                hp=9,
                armor_class=15,
                attack_modifier=5,
                damage_on_hit=4,
            )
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
        store.record_dm_decision(
            self.scene, "onur", turn["id"], "İp rüzgârda sallanıyor.", None, ("signal", "safe", False)
        )
        self.assertEqual(store.adventure.snapshot(self.scene), before)
        self.assertTrue(store.has_table_reply(self.scene, f"internal-turn:{turn['id']}"))

    def test_creative_check_preserves_stakes_and_ignores_automatic_nat_one_failure(self):
        store, app = self.room([1], lambda sides: 1)
        base = "/api/scenes/alley/rules"
        offer = {
            "request_key": "offer",
            "player": "onur",
            "ability": "str",
            "dc": 6,
            "proficient": True,
            "advantage": True,
            "disadvantage": True,
            "stakes": "Kepenk kayabilir.",
            "success": "Kepenk sağlam kaldı.",
            "failure": "Kepenk suya düştü.",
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
            "request_key": "offer",
            "player": "onur",
            "ability": "str",
            "dc": 10,
            "proficient": False,
            "advantage": False,
            "disadvantage": False,
            "stakes": "Kapı gıcırdar.",
            "success": "Kapı sessiz açıldı.",
            "failure": "Kapı gıcırdadı.",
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

    def _create(self, app, code, form):
        client = TestClient(app, base_url="http://localhost")
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        client.post("/api/join", json={"code": code}).raise_for_status()
        saved = client.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False)
        self.assertEqual(saved.headers["location"], "/?character=saved", saved.headers["location"])
        return client

    HALFLING_ROGUE = dict(
        name="Pip",
        species="halfling",
        archetype="rogue",
        background="criminal",
        equipment="rogue_leather",
        boost="dex",
        minor="int",
        class_skill_1="perception",
        class_skill_2="deception",
        class_skill_3="acrobatics",
        class_skill_4="investigation",
        str="8",
        dex="15",
        con="14",
        int="13",
        wis="12",
        cha="10",
    )

    def test_named_skill_takes_proficiency_from_the_sheet_and_luck_rerolls_a_one(self):
        # d20 sequence: the check rolls 1 (Luck rerolls) then 9.
        store, app = self.room([1, 9, 1, 9, 5, 5], lambda sides: 1)
        player = self._create(app, "lead", self.HALFLING_ROGUE)
        dm = TestClient(app, base_url="http://localhost")
        with dm:
            dm.post("/api/join", json={"code": "guide"}).raise_for_status()
            base = "/api/scenes/alley/rules"
            offer = {
                "request_key": "offer",
                "player": "onur",
                "ability": "dex",
                "dc": 14,
                "skill": "stealth",
                "proficient": False,
                "advantage": False,
                "disadvantage": False,
                "stakes": "Nöbetçi döner.",
                "success": "Görünmeden geçtin.",
                "failure": "Nöbetçi seni gördü.",
            }
            dm.post(base + "/offer", json=offer).raise_for_status()
            roll = player.post(base + "/check", json={"request_key": "check"}).json()["roll"]
            parts = {part["label"]: part["value"] for part in roll["parts"]}
            # Criminal gives Stealth, Rogue Expertise doubles its PB although the offer said "not proficient".
            self.assertEqual((roll["die"], parts["Temel"], parts["Ustalık"]), (9, 3, 4))
            dm.post(
                base + "/offer",
                json={**offer, "request_key": "offer-2", "skill": "athletics", "ability": "str", "proficient": True},
            ).raise_for_status()
            roll = player.post(base + "/check", json={"request_key": "check-2"}).json()["roll"]
            self.assertEqual({part["label"]: part["value"] for part in roll["parts"]}["Ustalık"], 0)
            # Saving throws: Rogue is proficient in Dex and Int saves, not Wis.
            for key, ability, expected in (("save-dex", "dex", 2), ("save-wis", "wis", 0)):
                dm.post(
                    base + "/offer",
                    json={
                        **offer,
                        "request_key": "offer-" + key,
                        "skill": None,
                        "save": True,
                        "ability": ability,
                        "proficient": not expected,
                    },
                ).raise_for_status()
                roll = player.post(base + "/check", json={"request_key": key}).json()["roll"]
                self.assertEqual({part["label"]: part["value"] for part in roll["parts"]}["Ustalık"], expected)

    def test_alert_adds_proficiency_to_initiative(self):
        # Criminal → Alert. Initiative: Pip rolls 10 (+3 Dex +2 Alert = 15), the preset
        # guest 2 (+2), the bandit 13 (+1 = 14). Without Alert Pip would act after the bandit.
        store, app = self.room([10, 2, 13], lambda sides: 1)
        self._create(app, "lead", self.HALFLING_ROGUE)
        store.rules.start(self.scene, "start", 30)
        self.assertEqual(store.rules.projection(self.scene, "onur")["turn"], "onur")

    def test_created_cleric_casts_cure_wounds_with_wisdom(self):
        store, app = self.room([20, 1, 1], lambda sides: 4)
        cleric = dict(
            name="Ekin",
            species="dwarf",
            archetype="cleric",
            background="acolyte",
            mi_cleric_cantrip_1="guidance",
            mi_cleric_cantrip_2="light",
            mi_cleric_spell="bless",
            mi_cleric_ability="wis",
            equipment="cleric_chain_shirt",
            boost="wis",
            minor="cha",
            class_skill_1="medicine",
            class_skill_2="history",
            str="14",
            dex="12",
            con="13",
            int="8",
            wis="15",
            cha="10",
        )
        self._create(app, "lead", cleric)
        sheet = store.rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["armor"], sheet["slots"], sheet["hp"]), (13 + 1 + 2, 2, 8 + 1 + 1))
        self.assertIn("cure_wounds", store.rules.projection(self.scene, "onur")["spells"])
        self.assertIn("Insight", sheet["skills"])
        self.assertEqual(sheet["feats"], ["Magic Initiate (Cleric)"])

    def test_server_rolls_4d6_once_and_the_sheet_must_use_those_scores(self):
        # Each score: four d6, lowest dropped. die() always 4 → six 12s.
        store, app = self.room([], lambda sides: 4)
        player = self._create_client(app, "lead")
        base = "/api/scenes/alley/rules"
        first = player.post(base + "/roll-scores").json()["scores"]
        self.assertEqual(first, [12] * 6)
        self.assertEqual(player.post(base + "/roll-scores").json()["scores"], first, "no reroll")
        self.assertEqual(player.get("/api/state").json()["scenes"][0]["rules"]["creator"]["rolled"], first)
        form = dict(self.HALFLING_ROGUE, method="rolled", str="12", dex="12", con="12", int="12", wis="12", cha="12")
        bad = player.post(
            "/", headers={"origin": "http://localhost"}, data={**form, "dex": "15"}, follow_redirects=False
        )
        self.assertTrue(bad.headers["location"].startswith("/?character=invalid"))
        saved = player.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False)
        self.assertEqual(saved.headers["location"], "/?character=saved")
        self.assertEqual(store.rules.projection(self.scene, "onur")["sheet"]["scores"][1], 14)  # 12 + Criminal +2

    def _create_client(self, app, code):
        client = TestClient(app, base_url="http://localhost")
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        client.post("/api/join", json={"code": code}).raise_for_status()
        return client

    DRAGONBORN = dict(
        name="Vyr",
        species="dragonborn",
        lineage="red",
        archetype="fighter",
        background="soldier",
        equipment="heavy",
        boost="str",
        minor="con",
        class_skill_1="perception",
        class_skill_2="survival",
        str="15",
        dex="10",
        con="14",
        int="10",
        wis="12",
        cha="10",
    )

    def test_dragonborn_breath_weapon_save_damage_and_uses(self):
        # Initiative: Vyr 20, guest 1, bandit 1. Bandit's Dex save rolls 2 (fails DC 8+2+2=12).
        store, app = self.room([20, 1, 1, 2, 19], lambda sides: 7)
        self._create(app, "lead", self.DRAGONBORN)
        self.assertEqual(store.rules.projection(self.scene, "onur")["sheet"]["breath"], 2)
        store.rules.start(self.scene, "start", 30)
        with self.assertRaises(ValueError):
            store.rules.act(self.scene, "onur", "far", "breath_weapon")  # 30 ft: out of the 15-ft cone
        store.rules.act(self.scene, "onur", "close", "move", feet=15)
        result = store.rules.act(self.scene, "onur", "breath", "breath_weapon")
        self.assertIn("Ateş nefesi", result["text"])
        event = store.view(self.scene, "onur")["events"][-1]
        self.assertEqual((event["damage"], event["critical"]), (7, False))
        sheet = store.rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["breath"], sheet["breath_type"]), (1, "ateş"))

    def test_orc_relentless_endurance_keeps_one_hp_once_and_long_rest_restores_it(self):
        orc = dict(self.DRAGONBORN, name="Grusha", species="orc", lineage="")
        # Every d20 is 19, so the result does not hang on the order of rolls: the bandit
        # wins initiative (19+1 against Grusha's 19+0), hits AC 16 (19+3) for 6+1 and would
        # drop Grusha from 5 HP. The preset guest is down, so the bandit goes for Grusha.
        store = GameStore(self.path, roll_d20=lambda: 19, roll_die=lambda sides: 6)
        app = create_app(store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)
        self._create(app, "lead", orc)
        sheet = store.rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["hp"], sheet["relentless"]), (12, True))
        with store._transaction(write=True) as db:
            party = store.rules._party(db, self.scene)
            party["onur"]["hp"] = 5
            party["guest"].update(hp=0, dead=True)
            for actor in ("onur", "guest"):
                db.execute(
                    """INSERT INTO rules_characters VALUES (?,?,?,?)
                    ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data""",
                    (self.scene.world_id, self.scene.campaign_id, actor, json.dumps(party[actor])),
                )
        result = store.rules.start(self.scene, "start", 5)
        self.assertIn("ayakta kaldı", result["text"])
        sheet = store.rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["hp"], sheet["relentless"]), (1, False))
        with self.assertRaises(ValueError):
            store.rules.long_rest(self.scene, "rest")  # not while the fight runs
        with store._transaction(write=True) as db:
            db.execute("UPDATE rules_encounters SET data=json_set(data,'$.ended',1)")
        store.rules.long_rest(self.scene, "rest")
        sheet = store.rules.projection(self.scene, "onur")["sheet"]
        self.assertEqual((sheet["hp"], sheet["relentless"]), (12, True))

    def test_magic_initiate_cure_wounds_free_cast_then_slots(self):
        fighter = dict(
            self.DRAGONBORN,
            name="Sel",
            species="human",
            lineage="",
            background="acolyte",
            boost="wis",
            minor="cha",
            species_skill="stealth",
            species_feat="alert",
            mi_cleric_cantrip_1="guidance",
            mi_cleric_cantrip_2="light",
            mi_cleric_spell="cure_wounds",
            mi_cleric_ability="wis",
            str="15",
            dex="10",
            con="14",
            int="10",
            wis="13",
            cha="8",
        )
        store, app = self.room([20, 1, 1], lambda sides: 3)
        self._create(app, "lead", fighter)
        rules = store.rules.projection(self.scene, "onur")
        self.assertIn("cure_wounds", rules["spells"])
        self.assertEqual((rules["sheet"]["slots"], rules["sheet"]["free_casts"]), (0, {"cure_wounds": 1}))
        self.assertEqual(rules["sheet"]["magic_initiate"][0]["spell"], "Cure Wounds")
        store.rules.start(self.scene, "start", 30)
        store.rules.act(self.scene, "onur", "heal", "cure_wounds")
        rules = store.rules.projection(self.scene, "onur")
        self.assertEqual(rules["sheet"]["free_casts"], {"cure_wounds": 0})
        store.rules.act(self.scene, "onur", "end", "end")

    def test_bounded_check_without_modifier_keeps_the_old_shape(self):
        check = {"dc": 12, "ability": "dex", "success": "Oldu.", "failure": "Olmadı."}
        self.assertEqual(bounded_check(check, 12, True), {"success": True, "text": "Oldu."})
        self.assertEqual(bounded_check(check, 5, False), {"success": False, "text": "Olmadı."})

    def test_impossible_check_still_reports_the_arithmetic(self):
        check = {"dc": 30, "ability": "str", "impossible": True, "success": "Olur.", "failure": "Olmaz."}
        result = bounded_check(check, 7, False, modifier=1, parts=(("Temel", 1), ("Ustalık", 0)))
        self.assertEqual(result["success"], False)
        self.assertEqual(result["text"], "Olmaz.")
        self.assertEqual(result["roll"]["total"], 8)
        self.assertEqual(result["roll"]["dc"], 30)
        self.assertEqual(result["roll"]["parts"], [{"label": "Temel", "value": 1}, {"label": "Ustalık", "value": 0}])

    def _bare(self, rolls, die=lambda sides: 3):
        stream = iter(rolls)
        store = GameStore(self.path, roll_d20=lambda: next(stream), roll_die=die)
        create_app(store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)
        return store

    def test_fight_ends_when_last_fighter_falls_even_with_a_late_seat_alive(self):
        # A chair that joined mid-fight (not a fighter) must not keep the fight alive:
        # the enemy loop used to spin forever with nobody left to hit.
        class Bounded(Report):
            def append(self, item):
                if len(self) >= 20:
                    raise AssertionError("fight loop does not end")
                super().append(item)

        store = self._bare([1, 1, 20] + [20] * 50, lambda sides: 6)
        store.rules.start(self.scene, "start", 5)
        with store._transaction(write=True) as db:
            rules = store.rules
            fight, party = rules._load(db, self.scene), rules._party(db, self.scene)
            del fight["position"]["onur"]
            fight["order"].remove("onur")
            fight["index"] = 0
            party["guest"].update(hp=1, dead=False, stable=False)
            rules._automatic(db, self.scene, fight, party, Bounded())
            self.assertTrue(fight["ended"])
            self.assertTrue(party["guest"]["dead"])

    def test_standing_up_costs_half_the_characters_speed(self):
        store = self._bare([18, 12, 2])
        with store._transaction(write=True) as db:
            rules = store.rules
            pc = rules._fresh("onur", {**SHEETS["onur"], "speed": 20, "stats": SHEETS["onur"]["stats"]})
            pc["build"] = {**SHEETS["onur"], "speed": 20, "name": "Zırhlı"}
            db.execute(
                "INSERT INTO rules_characters VALUES (?,?,?,?)",
                (self.scene.world_id, self.scene.campaign_id, "onur", json.dumps(pc)),
            )
        store.rules.start(self.scene, "start", 30)
        with store._transaction(write=True) as db:
            fight, party = store.rules._load(db, self.scene), store.rules._party(db, self.scene)
            party["onur"]["prone"], fight["distance"], fight["index"] = True, 10, fight["order"].index("onur")
            store.rules._save(db, self.scene, fight, party)
        # Speed 20 (heavy armour) means standing costs 10 feet, not a flat 15.
        store.rules.act(self.scene, "onur", "stand", "stand")
        with store._transaction() as db:
            self.assertEqual(store.rules._load(db, self.scene)["distance"], 0)

    def test_halfling_luck_rerolls_a_one_on_initiative(self):
        store = self._bare([1, 15, 1, 5, 5])
        with store._transaction(write=True) as db:
            pc = RulesRoom._fresh("onur")
            pc["build"] = {**SHEETS["onur"], "species": "halfling", "edition": 2024, "name": "Pip", "speed": 30}
            db.execute(
                "INSERT INTO rules_characters VALUES (?,?,?,?)",
                (self.scene.world_id, self.scene.campaign_id, "onur", json.dumps(pc)),
            )
        store.rules.start(self.scene, "start", 30)
        with store._transaction() as db:
            fight = store.rules._load(db, self.scene)
        # onur: natural 1 rerolled to 15 (+1 Dex) = 16 beats guest 1+2 and the enemy's 1+1.
        self.assertEqual(fight["order"][0], "onur")

    def test_healing_a_seat_that_joined_mid_fight_does_not_crash(self):
        store = self._bare([18, 12, 2, 18])
        store.rules.start(self.scene, "start", 5)
        with store._transaction(write=True) as db:
            fight, party = store.rules._load(db, self.scene), store.rules._party(db, self.scene)
            del fight["position"]["onur"]
            fight["order"].remove("onur")
            fight["index"] = fight["order"].index("guest")
            fight["action"] = fight["bonus"] = False
            party["onur"]["hp"] = 3
            store.rules._save(db, self.scene, fight, party)
            db.execute(
                "INSERT OR REPLACE INTO rules_characters VALUES (?,?,?,?)",
                (self.scene.world_id, self.scene.campaign_id, "onur", json.dumps(party["onur"])),
            )
        result = store.rules.act(self.scene, "guest", "drink", "potion", target="onur")
        self.assertIn("iyileşti", result["text"])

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
