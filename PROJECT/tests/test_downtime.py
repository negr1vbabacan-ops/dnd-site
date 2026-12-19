"""DX15/LB31: between sessions a player may pursue their own hook once, to roll
their personal clock back one slice. Fixed hidden difficulty (K31); failure costs
nothing; only the seat itself sees the outcome; the DM's reason never leaks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from character_memory import PURSUE_DC
from game_store import GameStore
from room_app import create_app, scene_for

ORIGIN = {"origin": "http://localhost"}
LEAVE = "Yüksek yola çekiliyorum."
REASON = "Severin borcu satın aldı."


class DowntimeTests(unittest.TestCase):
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

    def pursue(self, client=None, headers=None):
        return (client or self.guest).post("/api/downtime", headers=headers or self.headers,
                                           json={"activity": "pursue_hook"})

    def end_session(self):
        for client, key in ((self.host, "w1"), (self.guest, "w2")):
            client.post("/api/scenes/alley/table", json={"request_key": key, "text": LEAVE}).raise_for_status()

    def mine(self):
        return self.guest.get("/api/state").json()["lobby"]["mine"]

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
        self.assertEqual(response.json(), {"success": True, "filled": filled - 1})
        mine = self.mine()
        self.assertEqual(mine["character"]["clock"]["filled"], filled - 1)
        self.assertEqual(mine["downtime"]["choice"], {"activity": "pursue_hook", "success": True,
                                                      "filled": filled - 1})
        self.assertEqual(self.pursue().status_code, 422, "one activity per session")
        dump = json.dumps(self.guest.get("/api/state").json(), ensure_ascii=False)
        self.assertNotIn(REASON, dump)
        self.assertNotIn("roll", json.dumps(mine["downtime"]))

    def test_failure_costs_nothing(self):
        self.table(PURSUE_DC - 1)
        self.end_session()
        filled = self.mine()["character"]["clock"]["filled"]
        self.assertEqual(self.pursue().json(), {"success": False, "filled": filled})
        self.assertEqual(self.mine()["character"]["clock"]["filled"], filled)

    def test_only_the_seat_itself_and_never_the_dm(self):
        self.table(PURSUE_DC)
        self.end_session()
        host_headers = {**self.headers, "x-vaelthar-seat": self.headers["x-vaelthar-seat"].rsplit("/", 1)[0] + "/onur"}
        refused = self.pursue(self.host, host_headers)
        self.assertEqual(refused.status_code, 422, "the host has no clock to pursue")
        self.pursue().raise_for_status()
        host_view = json.dumps(self.host.get("/api/state").json(), ensure_ascii=False)
        self.assertNotIn("pursue_hook", host_view)
        self.assertEqual(self.pursue(headers=ORIGIN).status_code, 403)

    def test_empty_clock_has_nothing_to_pursue(self):
        self.table(PURSUE_DC)
        self.store.characters.manage_clock(self.scene, "dm", self.seat, "intervene")
        self.store.characters.manage_clock(self.scene, "dm", self.seat, "clear")
        self.end_session()
        self.assertEqual(self.pursue().status_code, 422)


if __name__ == "__main__":
    unittest.main()
