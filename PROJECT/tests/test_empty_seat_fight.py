"""An empty chair never holds a fight: not at the start, not after someone leaves,
and not in a fight saved before the fix."""

import json
import unittest

from fastapi.testclient import TestClient
from tests.test_lobby import Room

from game_store import GameStore, Scene
from room_app import create_app, scene_for

BASE = "/api/scenes/alley/rules"


class EmptySeatFightTests(unittest.TestCase):
    def setUp(self):
        self.room = Room(self)
        # Same dice as the room: everyone rolls 17, so the order is by modifier.
        self.store = GameStore(self.room.path, roll_d20=lambda: 17, roll_die=lambda sides: 1)

    def rules(self, seat="onur"):
        return next(s for s in self.room.view(seat)["scenes"] if s["id"] == "alley")["rules"]

    def start(self):
        self.room.post("onur", BASE + "/start", {"request_key": "start", "distance": 120}).raise_for_status()

    def act(self, seat, key, action="end", **extra):
        return self.room.post(seat, BASE + "/action", {"request_key": key, "action": action, **extra})

    def fight(self):
        with self.store._transaction() as db:
            row = db.execute("SELECT scope, data FROM rules_encounters").fetchone()
        return Scene(*json.loads(row["scope"])), json.loads(row["data"])

    def test_solo_table_comes_back_to_the_player_every_round(self):
        self.start()
        self.assertEqual(sorted(self.fight()[1]["order"]), ["enemy", "onur"])
        for turn in range(2):
            self.assertEqual(self.rules()["turn"], "onur")
            self.act("onur", f"end-{turn}").raise_for_status()
        self.assertEqual((self.rules()["turn"], self.rules()["round"] >= 2), ("onur", True))

    def test_only_taken_chairs_fight_and_a_dropped_friend_keeps_theirs(self):
        seat, client = self.room.seat()
        client.close()  # a lost connection is not a leave (LB06)
        self.start()
        self.assertEqual(sorted(self.fight()[1]["order"]), sorted(["enemy", "onur", seat]))

    def test_friend_leaving_on_their_turn_hands_it_on(self):
        for playing in (False, True):
            with self.subTest(playing=playing):
                self.room = Room(self)
                self.store = GameStore(self.room.path)
                seat, client = self.room.seat()
                if playing:
                    for who in ("onur", seat):
                        self.room.post(who, "/api/lobby/ready", {"ready": True}).raise_for_status()
                    self.room.post("onur", "/api/lobby/start").raise_for_status()
                self.start()
                if self.rules()["turn"] == "onur":
                    self.act("onur", "end").raise_for_status()
                self.assertEqual(self.rules()["turn"], seat)
                self.room.post(seat, "/api/leave").raise_for_status()
                self.assertEqual(self.rules()["turn"], "onur")
                self.assertNotIn(seat, self.fight()[1]["position"])

    def test_host_leaving_does_not_hold_the_friend_and_solo_host_can_return(self):
        seat, _ = self.room.seat()
        self.start()
        if self.rules(seat)["turn"] == seat:
            self.act(seat, "end").raise_for_status()
        self.assertEqual(self.rules(seat)["turn"], "onur")
        self.room.post("onur", "/api/leave").raise_for_status()
        self.assertEqual(self.rules(seat)["turn"], seat)

        self.room = Room(self)
        self.store = GameStore(self.room.path)
        host_code = self.room.state["local_room"]["host_code"]
        self.start()
        self.room.post("onur", "/api/leave").raise_for_status()
        self.room.clients["onur"], _ = self.room.enter(host_code)
        self.assertEqual(self.rules()["turn"], "onur")

    def test_a_fight_already_stuck_on_an_empty_chair_opens_on_refresh(self):
        self.start()
        scene, fight = self.fight()
        fight["order"].insert(0, "guest")
        fight["position"]["guest"] = 0
        fight["index"] = 0
        with self.store._transaction(write=True) as db:
            db.execute("UPDATE rules_encounters SET data=?", (json.dumps(fight),))
        self.assertEqual(self.store.rules.projection(scene, "onur")["turn"], "guest")
        self.assertEqual(self.rules()["turn"], "onur")
        self.assertNotIn("guest", self.fight()[1]["order"])
        self.act("onur", "end").raise_for_status()

    def test_leaver_takes_their_open_check_along(self):
        seat, _ = self.room.seat()
        self.start()
        scene, fight = self.fight()
        with self.store._transaction(write=True) as db:
            db.execute("INSERT INTO rules_checks VALUES (?,?)", (json.dumps(scene), json.dumps({"player": seat})))
        self.room.post(seat, "/api/leave").raise_for_status()
        self.assertIsNone(self.store.rules.pending_check(scene))

    def test_fixed_table_leaver_frees_the_turn_and_keeps_their_sheet(self):
        store = GameStore(self.room.path.parent / "fixed.sqlite", roll_d20=lambda: 10, roll_die=lambda sides: 1)
        app = create_app(store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)
        clients = {}
        for code in ("lead", "side", "guide"):
            clients[code] = client = TestClient(app, base_url="http://localhost")
            client.post("/api/join", json={"code": code}).raise_for_status()
        clients["guide"].post(BASE + "/start", json={"request_key": "s", "distance": 60}).raise_for_status()
        scene = scene_for("alley")
        first = store.rules.projection(scene, "onur")["turn"]
        other = "guest" if first == "onur" else "onur"
        clients["lead" if first == "onur" else "side"].post("/api/leave").raise_for_status()
        view = store.rules.projection(scene, other)
        self.assertEqual((view["turn"], view["combat"]), (other, True))
        self.assertEqual(store.rules.projection(scene, first)["sheet"]["hp"], 12 if first == "onur" else 10)


if __name__ == "__main__":
    unittest.main()
