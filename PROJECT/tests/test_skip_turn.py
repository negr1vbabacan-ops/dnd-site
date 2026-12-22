"""A dropped player's turn can be skipped by the host; a player who is here never loses theirs."""

import json
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from tests.test_lobby import ORIGIN, Room

import seats as seat_model
from game_store import GameStore, Scene
from room_app import SKIP_GRACE, create_app, scene_for

RULES = "/api/scenes/alley/rules"


class SkipTurnTests(unittest.TestCase):
    def setUp(self):
        self.room = Room(self)
        self.store = GameStore(self.room.path, roll_d20=lambda: 17, roll_die=lambda sides: 1)
        self.late = 0
        clock = patch.object(seat_model, "monotonic", lambda: time.monotonic() + self.late)
        clock.start()
        self.addCleanup(clock.stop)

    def rules(self, seat="onur"):
        return next(s for s in self.room.view(seat)["scenes"] if s["id"] == "alley")["rules"]

    def fight_on_friends_turn(self, seats=1):
        """Far enough apart that the bandit cannot reach anyone during these turns."""
        friends = [self.room.seat()[0] for _ in range(seats)]
        self.room.post("onur", RULES + "/start", {"request_key": "start", "distance": 120}).raise_for_status()
        while (turn := self.rules()["turn"]) != friends[0]:
            self.room.post(turn, RULES + "/action", {"request_key": "end-" + turn, "action": "end"}).raise_for_status()
        return friends

    def skip(self, seat, *, by="onur", key="skip", number=None):
        body = {"request_key": key, "player": seat, "round": number or self.rules()["round"]}
        return self.room.post(by, RULES + "/skip", body)

    def edit(self, change):
        with self.store._transaction(write=True) as db:
            row = db.execute("SELECT scope, data FROM rules_encounters").fetchone()
            fight, scene = json.loads(row["data"]), Scene(*json.loads(row["scope"]))
            party = self.store.rules._party(db, scene)
            change(fight, party)
            self.store.rules._save(db, scene, fight, party)
        return scene

    def member(self, seat):
        return next(m for m in self.rules()["party"] if m["id"] == seat)

    def test_host_skips_a_player_who_never_came_back(self):
        (seat,) = self.fight_on_friends_turn()
        self.assertIsNone(self.rules()["stalled"])
        self.late = SKIP_GRACE + 1
        stalled = self.rules()["stalled"]
        self.assertEqual((stalled["player"], stalled["wait"], stalled["can_skip"]), (seat, 0, True))
        answer = self.skip(seat)
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertIn("sırası geçti", answer.json()["text"])
        self.assertEqual(self.rules()["turn"], "onur")
        self.assertTrue(self.member(seat)["dodge"])
        self.assertIsNone(self.rules()["stalled"])

    def test_skipped_player_keeps_their_seat_and_plays_the_next_round(self):
        (seat,) = self.fight_on_friends_turn()
        self.late = SKIP_GRACE + 1
        self.skip(seat).raise_for_status()
        self.room.post("onur", RULES + "/action", {"request_key": "e2", "action": "end"}).raise_for_status()
        self.assertEqual(self.rules(seat)["turn"], seat)
        self.assertIsNone(self.rules()["stalled"])
        self.room.post(seat, RULES + "/action", {"request_key": "back", "action": "end"}).raise_for_status()

    def test_waiting_table_sees_who_it_waits_for_before_the_grace_ends(self):
        seat, other = self.fight_on_friends_turn(seats=2)
        self.late = SKIP_GRACE / 2
        for viewer, allowed in (("onur", True), (other, False)):
            stalled = self.rules(viewer)["stalled"]
            self.assertEqual((stalled["player"], stalled["can_skip"]), (seat, allowed))
            self.assertGreater(stalled["wait"], 0)
        self.assertEqual(self.skip(seat).status_code, 409)
        self.assertEqual(self.rules()["turn"], seat)

    def test_a_player_with_a_live_socket_is_never_skipped(self):
        (seat,) = self.fight_on_friends_turn()
        with self.room.clients[seat].websocket_connect("ws://localhost/api/ws", headers=ORIGIN):
            self.late = SKIP_GRACE * 100  # thinking for an hour is still their turn
            self.assertIsNone(self.rules()["stalled"])
            self.assertEqual(self.skip(seat).status_code, 409)
            self.assertEqual(self.rules()["turn"], seat)

    def test_a_player_whose_browser_still_polls_is_never_skipped(self):
        (seat,) = self.fight_on_friends_turn()
        self.late = SKIP_GRACE * 2
        self.room.view(seat)  # no socket, but the page is alive
        self.assertIsNone(self.rules()["stalled"])
        self.assertEqual(self.skip(seat).status_code, 409)

    def test_only_the_host_may_skip(self):
        seat, other = self.fight_on_friends_turn(seats=2)
        self.late = SKIP_GRACE + 1
        self.assertEqual(self.skip(seat, by=other).status_code, 403)
        self.assertEqual(self.rules()["turn"], seat)

    def fight_on_hosts_turn(self, seats=1):
        friends = self.fight_on_friends_turn(seats)
        while (turn := self.rules()["turn"]) != "onur":
            self.room.post(turn, RULES + "/action", {"request_key": "o-" + turn, "action": "end"}).raise_for_status()
        return friends

    def test_a_friend_skips_the_host_who_never_came_back(self):
        (seat,) = self.fight_on_hosts_turn()
        number = self.rules()["round"]
        self.late = SKIP_GRACE / 2
        stalled = self.rules(seat)["stalled"]
        self.assertEqual((stalled["player"], stalled["can_skip"]), ("onur", True))
        self.assertGreater(stalled["wait"], 0)
        self.assertEqual(self.skip("onur", by=seat, number=number).status_code, 403)
        self.late = SKIP_GRACE + 1
        self.assertEqual(self.rules(seat)["stalled"]["wait"], 0)
        self.skip("onur", by=seat, number=number).raise_for_status()
        self.assertEqual(self.rules(seat)["turn"], seat)

    def test_the_host_plays_on_after_coming_back(self):
        (seat,) = self.fight_on_hosts_turn()
        number = self.rules()["round"]
        self.late = SKIP_GRACE + 1
        self.skip("onur", by=seat, number=number).raise_for_status()
        self.room.post(seat, RULES + "/action", {"request_key": "e2", "action": "end"}).raise_for_status()
        self.assertEqual(self.rules()["turn"], "onur")
        self.room.post("onur", RULES + "/action", {"request_key": "back", "action": "end"}).raise_for_status()

    def test_a_host_who_is_here_is_never_skipped_by_a_friend(self):
        (seat,) = self.fight_on_hosts_turn()
        self.late = SKIP_GRACE * 2
        number = self.rules()["round"]  # the host's page just asked for something
        self.assertIsNone(self.rules(seat)["stalled"])
        self.assertEqual(self.skip("onur", by=seat, number=number).status_code, 403)
        self.assertEqual(self.rules()["turn"], "onur")

    def test_with_the_host_gone_a_friend_passes_another_absent_friend(self):
        seat, other = self.fight_on_friends_turn(seats=2)
        number = self.rules()["round"]
        self.late = SKIP_GRACE + 1
        self.assertTrue(self.rules(other)["stalled"]["can_skip"])
        self.skip(seat, by=other, number=number).raise_for_status()
        self.assertNotEqual(self.rules(other)["turn"], seat)

    def test_double_click_and_late_click_skip_one_turn_only(self):
        seat, other = self.fight_on_friends_turn(seats=2)
        number = self.rules()["round"]
        self.late = SKIP_GRACE + 1
        first = self.skip(seat, number=number)
        after = self.rules()["turn"]
        self.assertNotEqual(after, seat)
        self.assertEqual(self.skip(seat, number=number).json(), first.json())  # same request, same answer
        self.assertEqual(self.skip(seat, key="second", number=number).status_code, 409)
        self.assertEqual(self.rules()["turn"], after)

    def test_enemy_or_unknown_seat_cannot_be_skipped(self):
        self.fight_on_friends_turn()
        self.late = SKIP_GRACE + 1
        self.assertEqual(self.skip("enemy").status_code, 422)
        self.assertEqual(self.skip("p4").status_code, 409)

    def test_dying_player_is_passed_without_a_death_save(self):
        (seat,) = self.fight_on_friends_turn()
        self.edit(lambda fight, party: party[seat].update(hp=0, failures=2, prone=True))
        self.late = SKIP_GRACE + 1
        self.skip(seat).raise_for_status()
        self.assertEqual(self.rules()["turn"], "onur")
        member = self.member(seat)
        self.assertEqual((member["dead"], member["stable"], member["dodge"]), (False, False, False))

    def test_skip_clears_the_open_check_of_the_absent_player(self):
        (seat,) = self.fight_on_friends_turn()
        scene = self.edit(lambda fight, party: None)
        with self.store._transaction(write=True) as db:
            db.execute(
                "INSERT INTO rules_checks VALUES (?,?)",
                (json.dumps(scene), json.dumps({"player": seat, "stakes": "Denge"})),
            )
        self.late = SKIP_GRACE + 1
        self.skip(seat).raise_for_status()
        self.assertIsNone(self.store.rules.pending_check(scene))

    def test_dm_desk_of_a_fixed_table_may_skip_too(self):
        store = GameStore(self.room.path.parent / "fixed.sqlite", roll_d20=lambda: 10, roll_die=lambda sides: 1)
        app = create_app(store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)
        clients = {}
        for code in ("lead", "side", "guide"):
            clients[code] = client = TestClient(app, base_url="http://localhost")
            client.post("/api/join", json={"code": code}).raise_for_status()
            client.get("/api/state").raise_for_status()
        desk = clients["guide"]
        desk.post(RULES + "/start", json={"request_key": "s", "distance": 60}).raise_for_status()
        view = store.rules.projection(scene_for("alley"), "dm")
        body = {"request_key": "k", "player": view["turn"], "round": view["round"]}
        self.assertEqual(desk.post(RULES + "/skip", json=body).status_code, 409)
        self.late = SKIP_GRACE + 1
        desk.post(RULES + "/skip", json=body).raise_for_status()
        self.assertNotEqual(store.rules.projection(scene_for("alley"), "dm")["turn"], view["turn"])


if __name__ == "__main__":
    unittest.main()
