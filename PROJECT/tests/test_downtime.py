"""DX15/LB31: between sessions a player may pursue their own hook once, to roll
their personal clock back one slice. Fixed hidden difficulty (K31); failure costs
nothing; only the seat itself sees the outcome; the DM's reason never leaks."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from character_memory import PURSUE_DC
from fastapi.testclient import TestClient

from game_store import GameStore
from room_app import create_app, scene_for

ORIGIN = {"origin": "http://localhost"}
LEAVE = "Yüksek yola çekiliyorum."
REASON = "Severin borcu satın aldı."


class Table:
    """A two-seat AI DM table whose guest has a personal clock."""

    def table(self, roll):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = GameStore(Path(directory.name) / "d.sqlite", roll_d20=lambda: roll)
        app = create_app(self.store, {"onur": "lead", "guest": "side"})
        self.host = TestClient(app, base_url="http://localhost").__enter__()
        self.guest = TestClient(app, base_url="http://localhost").__enter__()
        for client in (self.host, self.guest):
            self.addCleanup(client.__exit__, None, None, None)
        self.host.post("/?menu=start", headers=ORIGIN, follow_redirects=False)
        info = self.host.get("/api/state").json()["local_room"]
        self.guest.post("/?menu=join", headers=ORIGIN, data={"code": info["room_code"]}, follow_redirects=False)
        self.seat = self.guest.get("/api/state").json()["player"]
        self.headers = {**ORIGIN, "x-vaelthar-seat": f"{info['id']}/{self.seat}"}
        self.scene = scene_for("alley")._replace(campaign_id="masa-" + info["id"], session_id="karanlik-gecit")
        self.store.characters.save_backstory(self.scene, self.seat, hook="Alacaklı geliyor.")
        self.store.characters.manage_clock(self.scene, "dm", self.seat, "set", name="Alacaklı yaklaşıyor",
                                           detail=REASON)
        self.store.characters.manage_clock(self.scene, "dm", self.seat, "tick")

    def pursue(self, client=None, headers=None, activity="pursue_hook", **extra):
        return (client or self.guest).post("/api/downtime", headers=headers or self.headers,
                                           json={"activity": activity, **extra})

    def end_session(self):
        for client, key in ((self.host, "w1"), (self.guest, "w2")):
            client.post("/api/scenes/alley/table", json={"request_key": key, "text": LEAVE}).raise_for_status()

    def mine(self):
        return self.guest.get("/api/state").json()["lobby"]["mine"]



class DowntimeTests(Table, unittest.TestCase):
    def test_closed_until_the_session_ends(self):
        self.table(PURSUE_DC)
        self.assertFalse(self.mine()["downtime"]["open"])
        self.assertEqual(self.pursue().status_code, 409)

    def test_success_rolls_the_clock_back_once_and_shows_no_numbers(self):
        self.table(PURSUE_DC)
        self.end_session()
        filled = self.mine()["character"]["clock"]["filled"]  # 1 set + 1 session-end tick = 2
        self.assertTrue(self.mine()["downtime"]["open"])
        response = self.pursue()
        self.assertEqual({k: response.json()[k] for k in ("success", "filled")}, {"success": True, "filled": filled - 1})
        mine = self.mine()
        self.assertEqual(mine["character"]["clock"]["filled"], filled - 1)
        self.assertEqual(mine["downtime"]["choice"]["activity"], "pursue_hook")
        self.assertIn("geri aldın", mine["downtime"]["choice"]["detail"])
        self.assertEqual(self.pursue().status_code, 422, "one activity per session")
        dump = json.dumps(self.guest.get("/api/state").json(), ensure_ascii=False)
        self.assertNotIn(REASON, dump)
        self.assertNotIn("roll", json.dumps(mine["downtime"]))

    def test_failure_costs_nothing(self):
        self.table(PURSUE_DC - 1)
        self.end_session()
        filled = self.mine()["character"]["clock"]["filled"]
        self.assertFalse(self.pursue().json()["success"])
        self.assertEqual(self.mine()["character"]["clock"]["filled"], filled)

    def test_only_the_seat_itself_and_never_the_dm(self):
        self.table(PURSUE_DC)
        self.end_session()
        host_headers = {**self.headers, "x-vaelthar-seat": self.headers["x-vaelthar-seat"].rsplit("/", 1)[0] + "/onur"}
        refused = self.pursue(self.host, host_headers)
        self.assertEqual(refused.status_code, 422, "the host has no clock to pursue")
        self.pursue().raise_for_status()
        host_view = self.host.get("/api/state").json()
        self.assertIsNone(host_view["lobby"]["mine"]["downtime"]["choice"])
        self.assertNotIn("geri aldın", json.dumps(host_view, ensure_ascii=False))
        self.assertEqual(self.pursue(headers=ORIGIN).status_code, 403)

    def test_empty_clock_has_nothing_to_pursue(self):
        self.table(PURSUE_DC)
        self.store.characters.manage_clock(self.scene, "dm", self.seat, "intervene")
        self.store.characters.manage_clock(self.scene, "dm", self.seat, "clear")
        self.end_session()
        self.assertEqual(self.pursue().status_code, 422)


class OtherActivitiesTests(Table, unittest.TestCase):
    """LB32: work, research, bond, recover; and the DM tells it at the next opening."""

    def test_work_pays_into_the_card_when_there_is_one(self):
        self.table(PURSUE_DC)
        self.end_session()
        result = self.pursue(activity="work").json()
        self.assertTrue(result["success"])
        self.assertIn("2 mark", result["detail"])
        self.assertNotIn("roll", result)
        self.assertEqual(self.pursue(activity="recover").status_code, 422, "one activity per session")

    def test_bond_needs_a_known_npc_and_success_builds_trust_only_for_the_seat(self):
        self.table(PURSUE_DC)
        self.end_session()
        self.assertEqual(self.pursue(activity="bond").status_code, 422)
        self.assertEqual(self.pursue(activity="bond", npc="korvath").status_code, 422)
        self.assertEqual(self.pursue(activity="bond", npc="mirela_secret").status_code, 422)
        result = self.pursue(activity="bond", npc="orrin_pike").json()
        self.assertIn("Orrin Pike", result["detail"])
        self.assertEqual(self.store.memory.relationship_states(self.scene, self.seat, (self.seat,)),
                         {"orrin_pike": "trust"})
        self.assertEqual(self.store.memory.relationship_states(self.scene, self.seat, (self.seat, "onur")), {})

    def test_recover_always_works_and_does_not_create_a_sheet(self):
        self.table(PURSUE_DC - 5)
        self.end_session()
        self.assertTrue(self.pursue(activity="recover").json()["success"])
        with self.store._transaction() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM rules_characters WHERE player=?", (self.seat,)).fetchone())

    def test_options_are_offered_only_while_open(self):
        self.table(PURSUE_DC)
        self.assertNotIn("options", self.mine()["downtime"])
        self.end_session()
        ids = [item["id"] for item in self.mine()["downtime"]["options"]["activities"]]
        self.assertEqual(ids, ["pursue_hook", "work", "research", "bond", "recover"])
        npcs = [npc["id"] for npc in self.mine()["downtime"]["options"]["npcs"]]
        self.assertNotIn("korvath", npcs)

    def test_dm_tells_it_once_at_the_next_opening(self):
        self.table(PURSUE_DC)
        self.end_session()
        detail = self.pursue(activity="research").json()["detail"]
        same = self.store.characters.dm_context(self.scene, self.seat, (self.seat,))
        self.assertNotIn("between_sessions", same, "not in the session it was chosen")
        nxt = self.scene._replace(session_id="oturum-2")
        context = self.store.characters.dm_context(nxt, self.seat, (self.seat, "onur"))
        self.assertEqual(context["between_sessions"],
                         [{"seat": self.seat, "activity": "research", "outcome": detail}])
        self.assertNotIn("between_sessions", self.store.characters.dm_context(nxt, self.seat, (self.seat,)))


if __name__ == "__main__":
    unittest.main()
