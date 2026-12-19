"""LB24: on an AI DM table every seated character's personal clock ticks once when
the session's adventure reaches an ending. Idempotent per session; a table with a
human DM desk keeps the clocks in the DM's hands."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from dm_turn import local_adventure_dm
from game_store import GameStore
from room_app import create_app, scene_for

ORIGIN = {"origin": "http://localhost"}
LEAVE = "Yüksek yola çekiliyorum."


class SessionEndTickTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "clock.sqlite"

    def clocks(self, store, scene):
        packages = store.characters.projection(scene, "dm")["characters"]
        return {seat: (package["clock"] or {}).get("filled") for seat, package in packages.items()}

    def test_ai_table_ticks_each_clock_once_at_the_ending(self):
        store = GameStore(self.path, roll_d20=lambda: 17)
        app = create_app(store, {"onur": "lead", "guest": "side"})
        with TestClient(app, base_url="http://localhost") as host, \
                TestClient(app, base_url="http://localhost") as guest:
            host.post("/?menu=start", headers=ORIGIN, follow_redirects=False)
            info = host.get("/api/state").json()["local_room"]
            guest.post("/?menu=join", headers=ORIGIN, data={"code": info["room_code"]}, follow_redirects=False)
            guest_seat = guest.get("/api/state").json()["player"]
            for client, seat in ((host, "onur"), (guest, guest_seat)):
                headers = {**ORIGIN, "x-vaelthar-seat": f"{info['id']}/{seat}"}
                client.post("/api/lobby/character", headers=headers,
                            json={"hook": "Sump'taki ustam kayboldu."}).raise_for_status()
                client.post("/api/lobby/ready", headers=headers, json={"ready": True}).raise_for_status()
            host.post("/api/lobby/start", headers={**ORIGIN, "x-vaelthar-seat": f"{info['id']}/onur"}
                      ).raise_for_status()
            scene = scene_for("alley")._replace(campaign_id="masa-" + info["id"], session_id="karanlik-gecit")
            self.assertEqual(self.clocks(store, scene), {"onur": 0, guest_seat: 0})
            host.post("/api/scenes/alley/table", json={"request_key": "w1", "text": LEAVE}).raise_for_status()
            self.assertEqual(self.clocks(store, scene), {"onur": 0, guest_seat: 0}, "no ending yet")
            guest.post("/api/scenes/alley/table", json={"request_key": "w2", "text": LEAVE}).raise_for_status()
            self.assertTrue(guest.get("/api/state").json()["scenes"][0]["adventure"]["closed"])
            self.assertEqual(self.clocks(store, scene), {"onur": 1, guest_seat: 1})
            # Talking to NPCs after the ending does not tick again in the same session.
            host.post("/api/scenes/alley/table", json={"request_key": "w3", "text": "Selma, iyi misin?"})
            self.assertEqual(self.clocks(store, scene), {"onur": 1, guest_seat: 1})
            mine = guest.get("/api/state").json()["lobby"]["mine"]["character"]["clock"]
            self.assertEqual(mine, {"name": "Ustanın izi soğuyor", "filled": 1, "size": 4})

    def test_domain_rule_is_idempotent_and_never_overflows(self):
        store = GameStore(self.path)
        scene = scene_for("alley")
        store.characters.save_backstory(scene, "onur", hook="Alacaklı geliyor.")
        store.characters.save_backstory(scene, "guest", hook="Ustam kayboldu.")
        store.characters.manage_clock(scene, "dm", "onur", "set", name="Alacaklı yaklaşıyor")
        for _ in range(4):
            store.characters.manage_clock(scene, "dm", "onur", "tick")
        self.assertEqual(store.characters.session_end_tick(scene, ["onur", "guest"]), {"onur": 4})
        self.assertEqual(store.characters.session_end_tick(scene, ["onur", "guest"]), {})
        next_session = scene._replace(session_id="oturum-2")
        store.characters.manage_clock(scene, "dm", "onur", "intervene")
        self.assertEqual(store.characters.session_end_tick(next_session, ["onur"]), {"onur": 4})

    def test_absent_seats_do_not_tick(self):
        store = GameStore(self.path)
        scene = scene_for("alley")
        store.characters.save_backstory(scene, "guest", hook="Ustam kayboldu.")
        store.characters.manage_clock(scene, "dm", "guest", "set", name="Ustanın izi")
        self.assertEqual(store.characters.session_end_tick(scene, ["onur"]), {})
        self.assertEqual(self.clocks(store, scene), {"guest": 0})

    def test_dm_desk_table_keeps_clocks_manual(self):
        store = GameStore(self.path, roll_d20=lambda: 17)
        app = create_app(store, {"onur": "lead", "guest": "side", "dm": "guide-desk"},
                         decide=local_adventure_dm, adventure=True, self_service=False)
        scene = scene_for("alley")
        with TestClient(app, base_url="http://localhost") as host, \
                TestClient(app, base_url="http://localhost") as guest:
            for client, code, seat in ((host, "lead", "onur"), (guest, "side", "guest")):
                client.post("/api/join", json={"code": code}).raise_for_status()
                client.post("/api/lobby/character", headers={**ORIGIN, "x-vaelthar-seat": f"fixed/{seat}"},
                            json={"hook": "Ustam kayboldu."}).raise_for_status()
                store.characters.manage_clock(scene, "dm", seat, "set", name="Ustanın izi")
            for client, key in ((host, "w1"), (guest, "w2")):
                client.post("/api/scenes/alley/table", json={"request_key": key, "text": LEAVE}).raise_for_status()
            self.assertTrue(guest.get("/api/state").json()["scenes"][0]["adventure"]["closed"])
        self.assertEqual(self.clocks(store, scene), {"onur": 0, "guest": 0})


if __name__ == "__main__":
    unittest.main()
