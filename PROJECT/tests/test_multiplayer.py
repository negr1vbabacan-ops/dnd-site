"""Multiplayer (2-4 seats) acceptance tests.

Each test names the promise it pins, so a future change that quietly breaks the
two-player table, the seat boundary or the private scene fails here instead of in
a friend's session. Everything runs against temporary SQLite files; nothing here
opens, writes or even knows about a live user database.

Coverage map (task VAELTHAR-MULTIPLAYER-003):
    A. oturum        four seats join independently, fifth refused, no takeover,
                     leave/reconnect distinct, two-seat room unchanged
    B. gizlilik      private scene denied over HTTP, over the websocket fan-out and
                     over the reconnect/history path; spoofed seat header rejected
    C. ses           one table floor, the holder is recorded, private floor is not
                     fanned out to other seats
    D. arayüz/veri   four seats in the party + initiative, per-seat characters,
                     a two-seat room widened to four keeps its rows
"""

import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from local_rooms import ROOM_COOKIE

import seats as seat_model
from game_store import GameStore
from room_app import create_app, scene_for

ORIGIN = {"origin": "http://localhost"}
SEATS4 = ("onur", "guest", "p3", "p4")


class Table:
    """A four-seat self-service room plus one client per seat."""

    def __init__(self, case, seats=4, decide=None):
        directory = TemporaryDirectory()
        case.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "room.sqlite"
        self.app = create_app(
            GameStore(self.path, roll_d20=lambda: 17), {"onur": "lead", "guest": "peer"}, decide=decide
        )
        # Every client keeps the app's lifespan open: the websocket fan-out schedules
        # on the loop the lifespan created, and a request-scoped loop would be dead.
        self.stack = ExitStack()
        case.addCleanup(self.stack.close)
        self.host = self.stack.enter_context(TestClient(self.app, base_url="http://localhost"))
        status = self.host.post(f"/?menu=start&seats={seats}", headers=ORIGIN, follow_redirects=False)
        case.assertEqual(status.status_code, 303)
        self.state = self.host.get("/api/state").json()
        self.room = self.state["local_room"]
        self.clients = {"onur": self.host}

    def code(self, seat):
        return self.room["seat_codes"][seat]

    def join(self, case, seat):
        client = self.stack.enter_context(TestClient(self.app, base_url="http://localhost"))
        response = client.post("/?menu=join", headers=ORIGIN, data={"code": self.code(seat)}, follow_redirects=False)
        case.assertEqual(response.status_code, 303)
        case.assertEqual(response.headers["location"].split("?")[0], "/")
        self.clients[seat] = client
        # A browser lands on the table right after joining; that read is what marks
        # the seat present.
        case.assertEqual(client.get("/api/state").status_code, 200)
        return client

    def state_of(self, seat):
        return self.clients[seat].get("/api/state").json()


class SeatSessionTests(unittest.TestCase):
    """A. Oda ve oturum."""

    def setUp(self):
        self.table = Table(self)

    def test_four_seats_join_independently(self):
        for seat in SEATS4[1:]:
            self.table.join(self, seat)
        for seat in SEATS4:
            view = self.table.state_of(seat)
            self.assertEqual(view["player"], seat, f"{seat} must hold its own seat")
            self.assertEqual([item["id"] for item in view["seats"]], list(SEATS4))
            self.assertEqual([item["id"] for item in view["seats"] if item["you"]], [seat])
            self.assertEqual(view["capacity"], {"seats": 4, "max": 4, "joined": 4})
            # One shared table: every seat sees the same "alley" scene. The private
            # scene exists for the host alone, so nobody else's list shows it.
            expected = ["alley", "secret"] if seat == "onur" else ["alley"]
            self.assertEqual([scene["id"] for scene in view["scenes"]], expected)
            party = view["scenes"][0]["rules"]["party"]
            self.assertEqual([member["id"] for member in party], list(SEATS4))
            self.assertEqual([member["present"] for member in party], [True] * 4)
            self.assertEqual(party[0]["name"], "Öncü")

    def test_each_seat_keeps_its_own_character(self):
        for seat in SEATS4[1:]:
            self.table.join(self, seat)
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
        saved = self.table.clients["p3"].post("/", headers=ORIGIN, data=form, follow_redirects=False)
        self.assertEqual(saved.headers["location"], "/?character=saved")
        party = self.table.state_of("p4")["scenes"][0]["rules"]["party"]
        self.assertEqual(party[2]["name"], "Mira")
        self.assertEqual(party[3]["name"], "Maceracı 4")
        # A filled seat cannot be filled again from another seat's screen.
        third = self.table.state_of("p3")["scenes"][0]["rules"]
        self.assertIsNone(third["creator"], "a created character must not be re-offered")

    def test_fifth_player_is_refused_safely(self):
        for seat in SEATS4[1:]:
            self.table.join(self, seat)
        # The room has four seats, so it has four codes. A fifth code resolves to
        # nothing: it is not "queued", it gets no cookie and no seat.
        with TestClient(self.table.app, base_url="http://localhost") as extra:
            for code in ("p5", self.table.room["host_code"] + "-5", "x" * 24):
                self.assertEqual(
                    extra.post("/?menu=join", headers=ORIGIN, data={"code": code}, follow_redirects=False).headers[
                        "location"
                    ],
                    "/?menu=invalid",
                )
                self.assertEqual(extra.post("/api/join", json={"code": code}).status_code, 401)
            self.assertNotIn(ROOM_COOKIE, extra.cookies)
            self.assertEqual(extra.get("/api/state").status_code, 401)
        # Nothing was added: the table still has its four seats and four players.
        view = self.table.state_of("onur")
        self.assertEqual([item["id"] for item in view["seats"]], list(SEATS4))
        self.assertEqual(view["capacity"]["joined"], 4)

    def test_a_fifth_seat_cannot_be_created_or_requested(self):
        with self.assertRaises(ValueError):
            seat_model.roster(("onur", "guest", "p3", "p4", "p5"))
        with self.assertRaises(ValueError):
            seat_model.roster(("onur",))
        with self.assertRaises(ValueError):
            seat_model.roster(("onur", "onur", "guest"))
        # The room endpoint rejects an out-of-range width instead of clamping it.
        with TestClient(self.table.app, base_url="http://localhost") as client:
            for width in ("1", "5", "0", "-2", "four"):
                location = client.post(f"/?menu=start&seats={width}", headers=ORIGIN, follow_redirects=False).headers[
                    "location"
                ]
                self.assertEqual(location, "/?menu=invalid-seats")

    def test_a_seat_can_never_become_another_seat(self):
        for seat in SEATS4[1:]:
            self.table.join(self, seat)
        p3 = self.table.clients["p3"]
        # 1. The seat header is a consistency check: naming another seat is refused.
        for other in ("onur", "guest", "p4"):
            response = p3.post(
                "/api/scenes/alley/table",
                json={"text": "Merhaba.", "request_key": "spoof"},
                headers={"X-Vaelthar-Seat": self.table.room["id"] + "/" + other},
            )
            self.assertEqual(response.status_code, 409)
        # 2. Another seat's cookie cannot be pasted into a fresh client either.
        with TestClient(self.table.app, base_url="http://localhost") as stranger:
            stranger.cookies.set(ROOM_COOKIE, "not-a-code")
            self.assertEqual(stranger.get("/api/state").status_code, 401)
        # 3. The seat id cannot be named in a request body (models forbid extras).
        response = p3.post("/api/scenes/alley/table", json={"text": "Merhaba.", "request_key": "body", "seat": "onur"})
        self.assertEqual(response.status_code, 422)

    def test_leave_and_reconnect_are_separate_steps(self):
        p3 = self.table.join(self, "p3")
        p3.post("/api/scenes/alley/table", json={"text": "Kapıya bakıyorum.", "request_key": "peek"}).raise_for_status()
        before = self.table.state_of("p3")
        self.assertGreaterEqual(len(before["scenes"][0]["messages"]), 1)
        left = p3.post("/api/leave")
        self.assertEqual(left.status_code, 200)
        self.assertEqual(left.json()["label"], "Maceracı 3")
        # Leaving ends the session (401) but does not erase the seat's history.
        self.assertEqual(p3.get("/api/state").status_code, 401)
        self.assertFalse([item for item in self.table.state_of("onur")["seats"] if item["id"] == "p3"][0]["present"])
        self.table.join(self, "p3")
        after = self.table.state_of("p3")
        self.assertEqual(after["player"], "p3")
        self.assertEqual(
            [message["text"] for message in after["scenes"][0]["messages"]],
            [message["text"] for message in before["scenes"][0]["messages"]],
        )
        self.assertTrue([item for item in after["seats"] if item["id"] == "p3"][0]["present"])


class TwoSeatCompatibilityTests(unittest.TestCase):
    """A + D. Mevcut iki oyunculu kullanım bozulmaz."""

    def test_default_room_is_still_two_seats(self):
        table = Table(self, seats=2)
        self.assertEqual([item["id"] for item in table.state["seats"]], ["onur", "guest"])
        self.assertEqual(table.state["capacity"], {"seats": 2, "max": 4, "joined": 1})
        self.assertEqual(sorted(table.room["seat_codes"]), ["guest", "onur"])
        guest = table.join(self, "guest")
        view = guest.get("/api/state").json()
        self.assertEqual(view["player"], "guest")
        self.assertEqual([scene["id"] for scene in view["scenes"]], ["alley"])
        self.assertEqual([member["id"] for member in view["scenes"][0]["rules"]["party"]], ["onur", "guest"])
        self.assertEqual(view["scenes"][0]["rules"]["party"][1]["name"], "Yol arkadaşı")

    def test_each_width_two_three_four_has_its_own_party(self):
        """2, 3 and 4 seats are three real table sizes, not one size with placeholders."""
        for width in (2, 3, 4):
            with self.subTest(width=width):
                table = Table(self, seats=width)
                names = list(seat_model.SEAT_ORDER[:width])
                self.assertEqual([item["id"] for item in table.state["seats"]], names)
                self.assertEqual(table.state["capacity"], {"seats": width, "max": 4, "joined": 1})
                self.assertEqual(sorted(table.room["seat_codes"]), sorted(names))
                for seat in names[1:]:
                    table.join(self, seat)
                for seat in names:
                    view = table.state_of(seat)
                    self.assertEqual([member["id"] for member in view["scenes"][0]["rules"]["party"]], names)
                    self.assertEqual(view["capacity"]["joined"], width)
                self.assertEqual(len({code for code in table.room["seat_codes"].values()}), width)

    def test_a_two_seat_room_widens_to_four_without_losing_rows(self):
        """The 2 -> 4 migration: additive, keeps every message, never narrows."""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "room.sqlite"
            narrow = create_app(GameStore(path, roll_d20=lambda: 17), {"onur": "lead", "guest": "peer"})
            with (
                TestClient(narrow, base_url="http://localhost") as host,
                TestClient(narrow, base_url="http://localhost") as peer,
            ):
                host.post("/api/join", json={"code": "lead"}).raise_for_status()
                peer.post("/api/join", json={"code": "peer"}).raise_for_status()
                host.post(
                    "/api/scenes/alley/table", json={"text": "Uyarı çanını çalıyorum.", "request_key": "bell"}
                ).raise_for_status()
                peer.post(
                    "/api/scenes/alley/table", json={"text": "Arkana bakıyorum.", "request_key": "look"}
                ).raise_for_status()
                before = [message["text"] for message in host.get("/api/state").json()["scenes"][0]["messages"]]
            self.assertGreaterEqual(len(before), 2)
            self.assertEqual(set(GameStore(path).scene_seats(scene_for("alley"))), {"onur", "guest"})

            # Same database and campaign, opened as a four-seat table.
            widened = create_app(
                GameStore(path, roll_d20=lambda: 17), {"onur": "lead", "guest": "peer", "p3": "third", "p4": "fourth"}
            )
            with (
                TestClient(widened, base_url="http://localhost") as host,
                TestClient(widened, base_url="http://localhost") as third,
            ):
                host.post("/api/join", json={"code": "lead"}).raise_for_status()
                third.post("/api/join", json={"code": "third"}).raise_for_status()
                host_view = host.get("/api/state").json()
                third_view = third.get("/api/state").json()
                self.assertEqual(third.get("/api/scenes/secret/dialogue").status_code, 404)
                store = GameStore(path)
                self.assertEqual(store.scene_seats(scene_for("secret")), ("onur",))
                self.assertEqual(set(store.scene_seats(scene_for("alley"))), set(SEATS4))
        self.assertEqual([item["id"] for item in host_view["seats"]], list(SEATS4))
        self.assertEqual([member["id"] for member in third_view["scenes"][0]["rules"]["party"]], list(SEATS4))
        # Every message written before the widening is still on the table...
        self.assertEqual([message["text"] for message in third_view["scenes"][0]["messages"]], before)
        # ...and the private scene did not widen with it.
        self.assertEqual([scene["id"] for scene in third_view["scenes"]], ["alley"])


class PrivacyTests(unittest.TestCase):
    """B. Gizlilik ve yetkilendirme — sunucu tarafında."""

    def setUp(self):
        self.table = Table(self)
        for seat in SEATS4[1:]:
            self.table.join(self, seat)
        self.table.host.post(
            "/api/scenes/secret/table", json={"text": "Yalnızca bana söyle.", "request_key": "whisper"}
        ).raise_for_status()

    def test_private_scene_is_denied_to_every_other_seat_over_http(self):
        for seat in ("guest", "p3", "p4"):
            client = self.table.clients[seat]
            view = client.get("/api/state").json()
            self.assertEqual(
                [scene["id"] for scene in view["scenes"]],
                ["alley"],
                f"{seat} must not even see that a private scene exists",
            )
            for path, body in (
                ("/table", {"text": "Ben de görüyorum.", "request_key": "x"}),
                ("/voice-floor", {}),
                ("/memory", {}),
                ("/utterance", {"text": "merhaba", "request_key": "u"}),
            ):
                method = client.get if not body else client.post
                response = (
                    method(f"/api/scenes/secret{path}", json=body) if body else method(f"/api/scenes/secret{path}")
                )
                self.assertEqual(response.status_code, 404, f"{seat} reached {path}")
            self.assertEqual(client.get("/api/scenes/secret/dialogue").status_code, 404)
            self.assertEqual(client.get("/api/scenes/secret/narration/1.wav").status_code, 404)
            self.assertEqual(client.get("/api/scenes/secret/voice/dm.wav").status_code, 404)
        # ...and the host still has it.
        host_view = self.table.state_of("onur")
        self.assertIn("secret", [scene["id"] for scene in host_view["scenes"]])

    def test_the_private_reply_is_not_in_another_seats_history(self):
        for seat in ("guest", "p3", "p4"):
            texts = [message["text"] for message in self.table.state_of(seat)["scenes"][0]["messages"]]
            self.assertNotIn("Yalnızca bana söyle.", texts)
        histories = self.table.state_of("onur")
        secret = next(scene for scene in histories["scenes"] if scene["id"] == "secret")
        self.assertIn("Yalnızca bana söyle.", [message["text"] for message in secret["messages"]])

    def test_private_scene_frames_are_not_fanned_out(self):
        """The websocket fan-out uses the same audience rule as the HTTP routes.

        The proof is order, not a missing timeout: the third seat's queue is drained
        of shared-scene frames first, then a private frame is produced and the next
        frame the third seat sees is another shared one — never the private one.
        """
        with (
            self.table.host.websocket_connect(
                "ws://localhost/api/ws",
                headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={self.table.code('p3')}"},
            ) as third,
            self.table.host.websocket_connect(
                "ws://localhost/api/ws",
                headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={self.table.room['host_code']}"},
            ) as host,
        ):
            self.table.host.post("/api/scenes/alley/voice-floor").raise_for_status()
            self.assertEqual(third.receive_json()["scene_id"], "alley")
            self.assertEqual(host.receive_json()["scene_id"], "alley")

            self.table.host.post("/api/scenes/secret/voice-floor").raise_for_status()
            secret_frame = host.receive_json()
            self.assertEqual(secret_frame["scene_id"], "secret")

            self.table.host.post("/api/scenes/alley/voice-floor").raise_for_status()
            self.assertEqual(third.receive_json()["scene_id"], "alley")

    def test_unauthenticated_requests_get_nothing(self):
        with TestClient(self.table.app, base_url="http://localhost") as stranger:
            for path in (
                "/api/state",
                "/api/scenes/alley/dialogue",
                "/api/scenes/secret/dialogue",
                "/api/scenes/alley/narration/999.wav",
                "/api/stt",
                "/api/voice/narrator",
            ):
                self.assertEqual(stranger.get(path).status_code, 401, path)
            self.assertEqual(
                stranger.post("/api/scenes/alley/table", json={"text": "a", "request_key": "b"}).status_code, 401
            )


class VoiceLoopTests(unittest.TestCase):
    """C. Ses döngüsü — koltuklar birbirini yanlışlıkla etkilemez."""

    def setUp(self):
        self.table = Table(self)
        for seat in SEATS4[1:]:
            self.table.join(self, seat)

    def test_the_floor_belongs_to_the_table_and_names_its_holder(self):
        before = self.table.state_of("onur")["scenes"][0]["messages"]
        self.table.clients["p3"].post("/api/scenes/alley/voice-floor").raise_for_status()
        floor = self.table.state_of("onur")["scenes"][0]["voice_floor"]
        self.assertEqual(floor["seat"], "p3")
        self.assertEqual(floor["label"], "Maceracı 3")
        token = floor["token"]
        # Another seat taking the floor replaces the holder instead of deadlocking,
        # and the previous token is no longer the live one.
        self.table.clients["p4"].post("/api/scenes/alley/voice-floor").raise_for_status()
        newer = self.table.state_of("onur")["scenes"][0]["voice_floor"]
        self.assertEqual(newer["seat"], "p4")
        self.assertNotEqual(newer["token"], token)
        # Taking the floor is not a turn: no seat's story text changed because of it.
        for seat in SEATS4:
            self.assertEqual(self.table.state_of(seat)["scenes"][0]["messages"], before)

    def test_voice_floor_waiters_are_woken_per_table(self):
        waiter = self.table.state_of("guest")["scenes"][0]["voice_floor"] or {}
        response = self.table.clients["guest"].get(
            "/api/scenes/alley/voice-floor", params={"after": waiter.get("token", "")}
        )
        self.assertEqual(response.status_code, 200)
        self.table.clients["p4"].post("/api/scenes/alley/voice-floor").raise_for_status()
        self.assertEqual(self.table.state_of("guest")["scenes"][0]["voice_floor"]["seat"], "p4")

    def test_reconnecting_a_seat_does_not_disturb_the_floor(self):
        self.table.clients["p3"].post("/api/scenes/alley/voice-floor").raise_for_status()
        token = self.table.state_of("onur")["scenes"][0]["voice_floor"]["token"]
        with self.table.clients["p4"].websocket_connect(
            "ws://localhost/api/ws",
            headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={self.table.code('p4')}"},
        ):
            pass
        self.assertEqual(self.table.state_of("onur")["scenes"][0]["voice_floor"]["token"], token)

    def test_two_seats_speaking_keep_their_own_turns(self):
        """Two players acting at the same moment must not share a turn record.

        The same request key from two seats is two messages, and each seat keeps its
        own sheet: a duplicated key from the *same* seat is still deduplicated.
        """
        third = self.table.clients["p3"]
        fourth = self.table.clients["p4"]
        third.post(
            "/api/scenes/alley/table", json={"text": "Kapıya bakıyorum.", "request_key": "same"}
        ).raise_for_status()
        fourth.post(
            "/api/scenes/alley/table", json={"text": "Feneri kaldırıyorum.", "request_key": "same"}
        ).raise_for_status()
        # The same seat repeating its own key is a retry, not a new line.
        third.post(
            "/api/scenes/alley/table", json={"text": "Kapıya bakıyorum.", "request_key": "same"}
        ).raise_for_status()
        messages = self.table.state_of("p3")["scenes"][0]["messages"]
        mine = [message for message in messages if message["author"] == "p3"]
        theirs = [message for message in messages if message["author"] == "p4"]
        self.assertEqual([message["text"] for message in mine], ["Kapıya bakıyorum."])
        self.assertEqual([message["text"] for message in theirs], ["Feneri kaldırıyorum."])
        self.assertEqual(mine[0]["speaker"], "Maceracı 3")
        self.assertEqual(theirs[0]["speaker"], "Maceracı 4")
        # Each seat is shown its own sheet only.
        self.assertEqual(self.table.state_of("p3")["scenes"][0]["rules"]["sheet"]["max_hp"], 11)
        self.assertEqual(self.table.state_of("p4")["scenes"][0]["rules"]["sheet"]["max_hp"], 9)


class FourSeatRulesTests(unittest.TestCase):
    """D. Dört oyunculu masa kuralları."""

    def setUp(self):
        self.table = Table(self)
        for seat in SEATS4[1:]:
            self.table.join(self, seat)

    def test_four_seat_encounter_orders_all_seats(self):
        start = {"request_key": "fight", "distance": 5}
        self.table.host.post("/api/scenes/alley/rules/start", json=start).raise_for_status()
        rules = self.table.state_of("p4")["scenes"][0]["rules"]
        self.assertTrue(rules["combat"])
        self.assertEqual([member["id"] for member in rules["party"]], list(SEATS4))
        self.assertTrue(all(member["max_hp"] > 0 for member in rules["party"]))
        self.assertIn(rules["turn"], {*SEATS4, "enemy"})
        for seat in SEATS4:
            self.assertIsNotNone(self.table.state_of(seat)["scenes"][0]["rules"]["sheet"])

    def test_only_the_actor_may_take_an_encounter_turn(self):
        self.table.host.post(
            "/api/scenes/alley/rules/start", json={"request_key": "fight", "distance": 5}
        ).raise_for_status()
        turn = self.table.state_of("onur")["scenes"][0]["rules"]["turn"]
        if turn == "enemy":
            self.skipTest("initiative put the enemy first; covered by the rules suite")
        wrong = [seat for seat in SEATS4 if seat != turn]
        response = self.table.clients[wrong[0]].post(
            "/api/scenes/alley/rules/action", json={"request_key": "swing", "action": "attack"}
        )
        self.assertEqual(response.status_code, 409)
        self.table.clients[turn].post(
            "/api/scenes/alley/rules/action", json={"request_key": "swing", "action": "attack"}
        ).raise_for_status()


if __name__ == "__main__":
    unittest.main()
