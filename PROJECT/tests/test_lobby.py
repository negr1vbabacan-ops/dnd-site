"""Lobby acceptance tests (DX09: 4 koltuk, 2 kişiyle başlanabilir).

Pins the promises of the waiting room in front of the shared table:
    A. oda kodu     one shareable room code seats up to four people, each in their
                    own chair; a fifth is refused; the same browser never takes two
    B. hazır        ready flags, host-only start, at least two ready seated players
    C. yeniden bağlanma
                    a dropped socket keeps the chair, ready flag and notes; an
                    explicit leave frees the chair for the next person
    D. gizlilik     a seat's secret, lines and veils reach that seat and the DM
                    only: not other seats' state, not the websocket fan-out
"""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

import seats as seat_model
from game_store import GameStore
from local_rooms import ROOM_COOKIE, LocalRooms, TableFull, lobby_code, normalize_lobby
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}
SEATS4 = ("onur", "guest", "p3", "p4")


class Room:
    def __init__(self, case, seats=4):
        directory = TemporaryDirectory()
        case.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "room.sqlite"
        self.app = create_app(GameStore(self.path, roll_d20=lambda: 17),
                              {"onur": "lead", "guest": "peer"})
        self.stack = ExitStack()
        case.addCleanup(self.stack.close)
        self.case = case
        self.host = self.client()
        start = self.host.post(f"/?menu=start&seats={seats}", headers=ORIGIN, follow_redirects=False)
        case.assertEqual(start.status_code, 303)
        self.state = self.host.get("/api/state").json()
        self.code = self.state["local_room"]["room_code"]
        self.clients = {"onur": self.host}

    def client(self):
        return self.stack.enter_context(TestClient(self.app, base_url="http://localhost"))

    def enter(self, code=None, client=None):
        client = client or self.client()
        response = client.post("/?menu=join", headers=ORIGIN, data={"code": code or self.code},
                               follow_redirects=False)
        self.case.assertEqual(response.status_code, 303)
        return client, response.headers["location"]

    def seat(self, code=None):
        client, location = self.enter(code)
        self.case.assertTrue(location.startswith("/?play=1"), location)
        view = client.get("/api/state").json()
        self.clients[view["player"]] = client
        return view["player"], client

    def headers(self, seat):
        room = self.state["local_room"]["id"]
        return {**ORIGIN, "x-vaelthar-seat": f"{room}/{seat}"}

    def post(self, seat, path, body=None):
        return self.clients[seat].post(path, headers=self.headers(seat), json=body or {})

    def view(self, seat):
        return self.clients[seat].get("/api/state").json()


class RoomCodeTests(unittest.TestCase):
    """A. Oda kodu."""

    def setUp(self):
        self.room = Room(self)

    def test_room_code_is_short_and_host_only(self):
        self.assertRegex(self.room.code, r"^[A-Z2-9]{3}-[A-Z2-9]{3}$")
        self.assertEqual(normalize_lobby(self.room.code.lower().replace("-", " ")),
                         self.room.code.replace("-", ""))
        _, guest = self.room.seat()
        self.assertNotIn("room_code", guest.get("/api/state").json()["local_room"])
        self.assertNotIn("host_code", guest.get("/api/state").json()["local_room"])

    def test_three_friends_fill_four_seats_in_order(self):
        seated = [self.room.seat()[0] for _ in range(3)]
        self.assertEqual(seated, ["guest", "p3", "p4"])
        for seat in SEATS4:
            view = self.room.view(seat)
            self.assertEqual(view["player"], seat)
            self.assertEqual([item["id"] for item in view["lobby"]["seats"] if item["you"]], [seat])
            self.assertEqual(view["lobby"]["free"], 0)

    def test_lowercase_and_spaced_code_works(self):
        seat, _ = self.room.seat(self.room.code.lower().replace("-", " "))
        self.assertEqual(seat, "guest")

    def test_fifth_player_is_refused_and_gets_nothing(self):
        for _ in range(3):
            self.room.seat()
        extra, location = self.room.enter()
        self.assertEqual(location, "/?menu=room-full")
        self.assertNotIn(ROOM_COOKIE, extra.cookies)
        self.assertEqual(extra.get("/api/state").status_code, 401)
        view = self.room.view("onur")
        self.assertEqual([item["id"] for item in view["seats"]], list(SEATS4))
        self.assertEqual(view["capacity"]["joined"], 4)

    def test_same_browser_entering_twice_keeps_one_seat(self):
        seat, client = self.room.seat()
        _, location = self.room.enter(client=client)
        self.assertTrue(location.startswith("/?play=1"))
        self.assertEqual(client.get("/api/state").json()["player"], seat)
        self.assertEqual(self.room.view("onur")["lobby"]["free"], 2)

    def test_two_seat_table_takes_one_friend(self):
        room = Room(self, seats=2)
        self.assertEqual(room.seat()[0], "guest")
        self.assertEqual(room.enter()[1], "/?menu=room-full")

    def test_wrong_room_code_is_invalid(self):
        wrong = "AAA-AAA" if self.room.code != "AAA-AAA" else "BBB-BBB"
        _, location = self.room.enter(wrong)
        self.assertEqual(location, "/?menu=invalid")

    def test_host_shared_seat_code_still_works_and_takes_that_seat(self):
        codes = self.room.state["local_room"]["seat_codes"]
        client, _ = self.room.enter(codes["p4"])
        self.assertEqual(client.get("/api/state").json()["player"], "p4")
        # The room code now skips the taken fourth chair.
        self.assertEqual([self.room.seat()[0] for _ in range(2)], ["guest", "p3"])
        self.assertEqual(self.room.enter()[1], "/?menu=room-full")


class ClaimRaceTests(unittest.TestCase):
    def test_claims_never_share_a_chair(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = GameStore(Path(directory.name) / "r.sqlite")
        rooms = LocalRooms(store._transaction)
        host = rooms.start()
        code = lobby_code(host)
        seats = [rooms.claim(code)[2] for _ in range(3)]
        self.assertEqual(seats, ["guest", "p3", "p4"])
        with self.assertRaises(TableFull):
            rooms.claim(code)
        self.assertIsNone(rooms.claim("ZZZ"))


class ReadyTests(unittest.TestCase):
    """B. Hazır durumu ve masayı açma."""

    def setUp(self):
        self.room = Room(self)

    def test_host_alone_cannot_open_the_table(self):
        self.room.post("onur", "/api/lobby/ready", {"ready": True}).raise_for_status()
        lobby = self.room.view("onur")["lobby"]
        self.assertFalse(lobby["can_start"])
        self.assertIn("en az 2", lobby["start_blocker"])
        self.assertEqual(self.room.post("onur", "/api/lobby/start").status_code, 409)

    def test_everyone_present_must_be_ready(self):
        guest, _ = self.room.seat()
        self.room.post("onur", "/api/lobby/ready", {"ready": True}).raise_for_status()
        lobby = self.room.view("onur")["lobby"]
        self.assertFalse(lobby["can_start"])
        self.assertIn("Yol arkadaşı", lobby["start_blocker"])
        self.room.post(guest, "/api/lobby/ready", {"ready": True}).raise_for_status()
        lobby = self.room.view("onur")["lobby"]
        self.assertTrue(lobby["can_start"])
        self.assertEqual([seat["ready"] for seat in lobby["seats"]], [True, True, False, False])

    def test_only_host_opens_and_table_moves_to_playing(self):
        guest, _ = self.room.seat()
        for seat in ("onur", guest):
            self.room.post(seat, "/api/lobby/ready", {"ready": True}).raise_for_status()
        self.assertEqual(self.room.post(guest, "/api/lobby/start").status_code, 403)
        self.assertNotIn("can_start", self.room.view(guest)["lobby"])
        self.assertEqual(self.room.post("onur", "/api/lobby/start").json(), {"phase": "playing"})
        self.assertEqual(self.room.view(guest)["lobby"]["phase"], "playing")
        # Drop-in: a free seat can still be taken while the table plays.
        late, _ = self.room.seat()
        self.assertEqual(late, "p3")
        self.assertEqual(self.room.view(late)["lobby"]["phase"], "playing")

    def test_ready_needs_the_seat_header(self):
        response = self.room.host.post("/api/lobby/ready", headers=ORIGIN, json={"ready": True})
        self.assertEqual(response.status_code, 403)


class ReconnectTests(unittest.TestCase):
    """C. Yeniden bağlanma."""

    def setUp(self):
        self.room = Room(self)

    def test_dropped_socket_keeps_seat_ready_and_notes(self):
        seat, client = self.room.seat()
        self.room.post(seat, "/api/lobby/ready", {"ready": True}).raise_for_status()
        self.room.post(seat, "/api/lobby/private", {"secret": "Kardeşimi ben sattım."}).raise_for_status()
        cookie = client.cookies[ROOM_COOKIE]
        with client.websocket_connect("ws://localhost/api/ws",
                                      headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={cookie}"}):
            connected = {item["id"]: item for item in self.room.view("onur")["lobby"]["seats"]}
            self.assertTrue(connected[seat]["connected"])
        after = {item["id"]: item for item in self.room.view("onur")["lobby"]["seats"]}
        self.assertTrue(after[seat]["taken"])
        self.assertTrue(after[seat]["present"])
        self.assertFalse(after[seat]["connected"])
        self.assertTrue(after[seat]["ready"])
        # Same cookie on a fresh socket: same chair, same notes.
        with client.websocket_connect("ws://localhost/api/ws",
                                      headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={cookie}"}):
            view = client.get("/api/state").json()
        self.assertEqual(view["player"], seat)
        self.assertEqual(view["lobby"]["mine"]["secret"], "Kardeşimi ben sattım.")
        self.assertTrue(view["lobby"]["mine"]["ready"])

    def test_return_credential_works_from_another_device(self):
        seat, client = self.room.seat()
        credential = client.cookies[ROOM_COOKIE]
        other, _ = self.room.enter(credential)
        self.assertEqual(other.get("/api/state").json()["player"], seat)

    def test_second_live_socket_on_a_seat_is_refused(self):
        seat, client = self.room.seat()
        cookie = {**ORIGIN, "cookie": f"{ROOM_COOKIE}={client.cookies[ROOM_COOKIE]}"}
        with client.websocket_connect("ws://localhost/api/ws", headers=cookie):
            with self.assertRaises(Exception):
                with client.websocket_connect("ws://localhost/api/ws", headers=cookie) as twin:
                    twin.receive_json()

    def test_leave_frees_the_chair_and_voids_the_credential(self):
        seat, client = self.room.seat()
        credential = client.cookies[ROOM_COOKIE]
        self.room.post(seat, "/api/lobby/ready", {"ready": True}).raise_for_status()
        client.post("/api/leave", headers=self.room.headers(seat)).raise_for_status()
        self.assertEqual(self.room.view("onur")["lobby"]["free"], 3)
        _, location = self.room.enter(credential)
        self.assertEqual(location, "/?menu=invalid")
        newcomer, _ = self.room.seat()
        self.assertEqual(newcomer, seat)
        self.assertFalse(self.room.view(newcomer)["lobby"]["mine"]["ready"])


class PrivacyTests(unittest.TestCase):
    """D. Her oyuncuya ayrı görünürlük."""

    SECRETS = {"onur": "Tacı ben çaldım.", "guest": "Ölü bir tanrıya borçluyum.",
               "p3": "Gerçek adım Caerwen.", "p4": "Lonca beni izliyor."}

    def setUp(self):
        self.room = Room(self)
        for _ in range(3):
            self.room.seat()
        for seat, secret in self.SECRETS.items():
            self.room.post(seat, "/api/lobby/private",
                           {"secret": secret, "lines": f"{seat} çizgi", "veils": f"{seat} perde"}
                           ).raise_for_status()

    def test_each_seat_sees_only_its_own_notes(self):
        for seat in SEATS4:
            view = self.room.view(seat)
            mine = view["lobby"]["mine"]
            self.assertEqual(mine["secret"], self.SECRETS[seat])
            self.assertNotIn("private", view["lobby"])
            raw = json.dumps(view, ensure_ascii=False)
            for other, secret in self.SECRETS.items():
                if other != seat:
                    self.assertNotIn(secret, raw, f"{seat} must not see {other}'s secret")
                    self.assertNotIn(f"{other} çizgi", raw)
                    self.assertNotIn(f"{other} perde", raw)
            # Others only learn *that* a secret exists.
            self.assertTrue(all(item["has_secret"] for item in view["lobby"]["seats"]))

    def test_dm_observer_sees_every_seats_notes(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = create_app(GameStore(Path(directory.name) / "dm.sqlite"),
                         {"onur": "lead", "guest": "peer", "dm": "watch"}, self_service=False)
        with TestClient(app, base_url="http://localhost") as host, \
                TestClient(app, base_url="http://localhost") as dm:
            host.post("/api/join", json={"code": "lead"}).raise_for_status()
            host.post("/api/lobby/private", headers={**ORIGIN, "x-vaelthar-seat": "fixed/onur"},
                      json={"secret": "Tacı ben çaldım."}).raise_for_status()
            dm.post("/api/join", json={"code": "watch"}).raise_for_status()
            lobby = dm.get("/api/state").json()["lobby"]
            self.assertEqual(lobby["private"]["onur"]["secret"], "Tacı ben çaldım.")
            self.assertNotIn("mine", lobby)
            self.assertEqual(dm.post("/api/lobby/ready", headers={**ORIGIN, "x-vaelthar-seat": "fixed/dm"},
                                     json={"ready": True}).status_code, 403)

    def test_websocket_frames_carry_no_private_text(self):
        guest = self.room.clients["guest"]
        cookie = {**ORIGIN, "cookie": f"{ROOM_COOKIE}={guest.cookies[ROOM_COOKIE]}"}
        with guest.websocket_connect("ws://localhost/api/ws", headers=cookie) as socket:
            self.room.post("p3", "/api/lobby/private", {"secret": "Yeni ve çok gizli."}).raise_for_status()
            frame = socket.receive_json()
        self.assertEqual(frame, {"type": "lobby", "scene_id": "alley"})

    def test_notes_are_validated(self):
        too_long = self.room.post("guest", "/api/lobby/private", {"secret": "x" * 501})
        self.assertEqual(too_long.status_code, 422)
        unknown = self.room.post("guest", "/api/lobby/private", {"hp": "99"})
        self.assertEqual(unknown.status_code, 422)
        control = self.room.post("guest", "/api/lobby/private", {"secret": "a\x00b"})
        self.assertEqual(control.status_code, 422)

    def test_private_scene_suffix_belongs_to_that_seat_only(self):
        self.assertEqual(seat_model.audience("secret", SEATS4), ("onur",))
        self.assertEqual(seat_model.audience("secret-p3", SEATS4), ("p3",))
        self.assertEqual(seat_model.audience("secret-p9", SEATS4), ())
        self.assertEqual(seat_model.audience("secretive", SEATS4), ())


if __name__ == "__main__":
    unittest.main()
