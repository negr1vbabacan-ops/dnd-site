"""Lobby acceptance tests (DX09: 4 koltuk, tek kişiyle de başlanabilir).

Pins the promises of the waiting room in front of the shared table:
    A. oda kodu     one shareable room code seats up to four people, each in their
                    own chair; a fifth is refused; the same browser never takes two
    B. hazır        ready flags, host-only start, at least one ready seated player (solo play allowed)
    C. yeniden bağlanma
                    a dropped socket keeps the chair, ready flag and notes; an
                    explicit leave frees the chair for the next person
    D. gizlilik     a seat's hook, secret, NPC bond, lines and veils reach that seat
                    and the DM only: not other seats' state, not the websocket fan-out
    E. Session 0    the character package lives in character_memory alone (one
                    source); the lobby writes and reads it there; bonds are public
"""

import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from local_rooms import ROOM_COOKIE, LocalRooms, TableFull, lobby_code, normalize_lobby

import seats as seat_model
from game_store import GameStore, Scene
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}
SEATS4 = ("onur", "guest", "p3", "p4")


class Room:
    def __init__(self, case, seats=4, die=None):
        directory = TemporaryDirectory()
        case.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "room.sqlite"
        self.app = create_app(
            GameStore(self.path, roll_d20=lambda: 17, roll_die=die), {"onur": "lead", "guest": "peer"}
        )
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
        response = client.post("/?menu=join", headers=ORIGIN, data={"code": code or self.code}, follow_redirects=False)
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
        self.assertEqual(normalize_lobby(self.room.code.lower().replace("-", " ")), self.room.code.replace("-", ""))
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

    def test_host_alone_can_open_the_table_once_ready(self):
        """Tek kişi de oynayabilir: tek hazır oyuncu masayı açar."""
        lobby = self.room.view("onur")["lobby"]
        self.assertFalse(lobby["can_start"])
        self.assertIn("Hazır olmayan", lobby["start_blocker"])
        self.assertEqual(self.room.post("onur", "/api/lobby/start").status_code, 409)
        self.room.post("onur", "/api/lobby/ready", {"ready": True}).raise_for_status()
        lobby = self.room.view("onur")["lobby"]
        self.assertTrue(lobby["can_start"])
        self.assertEqual(lobby["min"], 1)
        self.assertEqual(self.room.post("onur", "/api/lobby/start").json(), {"phase": "playing"})
        self.assertEqual(self.room.view("onur")["lobby"]["phase"], "playing")
        # The empty chair stays free: a friend can still drop in.
        late, _ = self.room.seat()
        self.assertEqual(late, "guest")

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
        self.room.post(seat, "/api/lobby/character", {"secret": "Kardeşimi ben sattım."}).raise_for_status()
        cookie = client.cookies[ROOM_COOKIE]
        with client.websocket_connect("ws://localhost/api/ws", headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={cookie}"}):
            connected = {item["id"]: item for item in self.room.view("onur")["lobby"]["seats"]}
            self.assertTrue(connected[seat]["connected"])
        after = {item["id"]: item for item in self.room.view("onur")["lobby"]["seats"]}
        self.assertTrue(after[seat]["taken"])
        self.assertTrue(after[seat]["present"])
        self.assertFalse(after[seat]["connected"])
        self.assertTrue(after[seat]["ready"])
        # Same cookie on a fresh socket: same chair, same notes.
        with client.websocket_connect("ws://localhost/api/ws", headers={**ORIGIN, "cookie": f"{ROOM_COOKIE}={cookie}"}):
            view = client.get("/api/state").json()
        self.assertEqual(view["player"], seat)
        self.assertEqual(view["lobby"]["mine"]["character"]["secret"], "Kardeşimi ben sattım.")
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
        self.room.post(seat, "/api/lobby/character", {"hook": "Eski kanca.", "secret": "Eski sır."}).raise_for_status()
        self.room.post(seat, "/api/lobby/private", {"lines": "Eski çizgi"}).raise_for_status()
        client.post("/api/leave", headers=self.room.headers(seat)).raise_for_status()
        self.assertEqual(self.room.view("onur")["lobby"]["free"], 3)
        _, location = self.room.enter(credential)
        self.assertEqual(location, "/?menu=invalid")
        newcomer, _ = self.room.seat()
        self.assertEqual(newcomer, seat)
        mine = self.room.view(newcomer)["lobby"]["mine"]
        self.assertFalse(mine["ready"])
        # The next holder of the chair inherits nobody's secret, hook or notes.
        self.assertIsNone(mine["character"])
        self.assertEqual(mine["lines"], "")
        self.assertNotIn("Eski sır.", json.dumps(self.room.view("onur"), ensure_ascii=False))


class PrivacyTests(unittest.TestCase):
    """D. Her oyuncuya ayrı görünürlük."""

    SECRETS = {
        "onur": "Tacı ben çaldım.",
        "guest": "Ölü bir tanrıya borçluyum.",
        "p3": "Gerçek adım Caerwen.",
        "p4": "Lonca beni izliyor.",
    }

    def setUp(self):
        self.room = Room(self)
        for _ in range(3):
            self.room.seat()
        for seat, secret in self.SECRETS.items():
            self.room.post(
                seat,
                "/api/lobby/character",
                {
                    "hook": f"{seat} kanca",
                    "secret": secret,
                    "npc_bond": {"npc": "severin_vask", "kind": "borçlu", "text": f"{seat} borç"},
                },
            ).raise_for_status()
            self.room.post(
                seat, "/api/lobby/private", {"lines": f"{seat} çizgi", "veils": f"{seat} perde"}
            ).raise_for_status()

    def test_each_seat_sees_only_its_own_notes(self):
        for seat in SEATS4:
            view = self.room.view(seat)
            mine = view["lobby"]["mine"]
            self.assertEqual(mine["character"]["secret"], self.SECRETS[seat])
            self.assertEqual(mine["character"]["hook"], f"{seat} kanca")
            self.assertNotIn("private", view["lobby"])
            self.assertNotIn("characters", view["lobby"])
            raw = json.dumps(view, ensure_ascii=False)
            for other, secret in self.SECRETS.items():
                if other != seat:
                    self.assertNotIn(secret, raw, f"{seat} must not see {other}'s secret")
                    self.assertNotIn(f"{other} çizgi", raw)
                    self.assertNotIn(f"{other} perde", raw)
                    self.assertNotIn(f"{other} kanca", raw)
                    self.assertNotIn(f"{other} borç", raw)
            # Others only learn *that* a hook and a secret exist.
            self.assertTrue(all(item["has_secret"] and item["has_hook"] for item in view["lobby"]["seats"]))

    def test_dm_observer_sees_packages_and_unattributed_safety(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = create_app(
            GameStore(Path(directory.name) / "dm.sqlite"),
            {"onur": "lead", "guest": "peer", "dm": "watch"},
            self_service=False,
        )
        with TestClient(app, base_url="http://localhost") as host, TestClient(app, base_url="http://localhost") as dm:
            host.post("/api/join", json={"code": "lead"}).raise_for_status()
            seat = {**ORIGIN, "x-vaelthar-seat": "fixed/onur"}
            host.post("/api/lobby/character", headers=seat, json={"secret": "Tacı ben çaldım."}).raise_for_status()
            host.post("/api/lobby/private", headers=seat, json={"lines": "Örümcek yok."}).raise_for_status()
            dm.post("/api/join", json={"code": "watch"}).raise_for_status()
            lobby = dm.get("/api/state").json()["lobby"]
            self.assertEqual(lobby["characters"]["onur"]["secret"], "Tacı ben çaldım.")
            # LB25: merged and without names, never seat by seat.
            self.assertEqual(lobby["safety"], {"lines": ["Örümcek yok."]})
            self.assertNotIn("private", lobby)
            self.assertNotIn("mine", lobby)
            self.assertEqual(
                dm.post(
                    "/api/lobby/ready", headers={**ORIGIN, "x-vaelthar-seat": "fixed/dm"}, json={"ready": True}
                ).status_code,
                403,
            )

    def test_websocket_frames_carry_no_private_text(self):
        # Oda, yayını ilk isteğin (öncünün) döngüsünden yapar; her test istemcisinin döngüsü ayrıdır.
        # Soketi başka istemci dinlerse çerçeve döngü dışından gelir ve test ara sıra sonsuza dek bekler.
        host = self.room.host
        cookie = {**ORIGIN, "cookie": f"{ROOM_COOKIE}={host.cookies[ROOM_COOKIE]}"}
        with host.websocket_connect("ws://localhost/api/ws", headers=cookie) as socket:
            self.room.post("p3", "/api/lobby/character", {"secret": "Yeni ve çok gizli."}).raise_for_status()
            frame = socket.receive_json()
        self.assertEqual(frame, {"type": "lobby", "scene_id": "alley"})

    def test_notes_are_validated(self):
        too_long = self.room.post("guest", "/api/lobby/private", {"lines": "x" * 301})
        self.assertEqual(too_long.status_code, 422)
        unknown = self.room.post("guest", "/api/lobby/private", {"hp": "99"})
        self.assertEqual(unknown.status_code, 422)
        # The secret is no longer a lobby note: it has one home, the character package.
        moved = self.room.post("guest", "/api/lobby/private", {"secret": "Sır"})
        self.assertEqual(moved.status_code, 422)
        control = self.room.post("guest", "/api/lobby/character", {"secret": "a\x00b"})
        self.assertEqual(control.status_code, 422)
        long_secret = self.room.post("guest", "/api/lobby/character", {"secret": "x" * 241})
        self.assertEqual(long_secret.status_code, 422)

    def test_private_scene_suffix_belongs_to_that_seat_only(self):
        self.assertEqual(seat_model.audience("secret", SEATS4), ("onur",))
        self.assertEqual(seat_model.audience("secret-p3", SEATS4), ("p3",))
        self.assertEqual(seat_model.audience("secret-p9", SEATS4), ())
        self.assertEqual(seat_model.audience("secretive", SEATS4), ())


class SessionZeroTests(unittest.TestCase):
    """E. Session 0 karakter paketi tek kaynakta."""

    def setUp(self):
        self.room = Room(self)
        for _ in range(2):
            self.room.seat()

    def test_screen_opens_with_the_first_line_and_public_choices_only(self):
        zero = self.room.view("guest")["lobby"]["session_zero"]
        self.assertEqual(zero["first_line"], "Dünyayı ayakta tutan şey, kimsenin bilmediği bir bedel.")
        self.assertEqual(len(zero["bond_questions"]), 4)
        self.assertIn("severin_vask", [npc["id"] for npc in zero["npcs"]])
        self.assertEqual(len(zero["hook_suggestions"]), 5)
        self.assertTrue(all(len(ideas) == 3 for ideas in zero["hook_suggestions"].values()))

    def test_character_package_round_trip_and_newlines_collapse(self):
        self.room.post(
            "guest",
            "/api/lobby/character",
            {
                "hook": "Borcumu tahsil eden adam\nKorvath'a geliyor.",
                "secret": "Kardeşimi sattım.",
                "npc_bond": {"npc": "orrin_pike", "kind": "korkuyor", "text": "Çanı benim için çaldı."},
            },
        ).raise_for_status()
        own = self.room.view("guest")["lobby"]["mine"]["character"]
        self.assertEqual(own["hook"], "Borcumu tahsil eden adam Korvath'a geliyor.")
        self.assertEqual(own["npc_bond"], {"npc": "orrin_pike", "kind": "korkuyor", "text": "Çanı benim için çaldı."})
        # Empty fields clear (the form is the whole package).
        self.room.post("guest", "/api/lobby/character", {"hook": "Yeni kanca.", "secret": ""}).raise_for_status()
        own = self.room.view("guest")["lobby"]["mine"]["character"]
        self.assertIsNone(own["secret"])
        self.assertIsNone(own["npc_bond"])

    def test_lobby_writes_into_character_memory_the_dm_turn_reads(self):
        self.room.post(
            "guest", "/api/lobby/character", {"hook": "Ustam kayboldu.", "secret": "Ustamı ben sattım."}
        ).raise_for_status()
        store = GameStore(self.room.path)
        room = self.room.state["local_room"]["id"]
        rows = store._transaction
        with rows() as db:
            row = db.execute(
                "SELECT world_id, campaign_id, hook, secret FROM character_backstories WHERE seat='guest'"
            ).fetchone()
            lobby_cols = [r["name"] for r in db.execute("PRAGMA table_info(table_lobby)")]
        self.assertEqual((row["hook"], row["secret"]), ("Ustam kayboldu.", "Ustamı ben sattım."))
        self.assertNotIn("secret", lobby_cols)
        scene = Scene(row["world_id"], row["campaign_id"], "s", "alley")
        # Private scene: the secret reaches the DM context; a shared one keeps only pressure.
        alone = store.characters.dm_context(scene, "guest", ("guest",))
        self.assertEqual(alone["current_character"]["secret"], "Ustamı ben sattım.")
        shared = store.characters.dm_context(scene, "guest", ("guest", "onur"))
        self.assertNotIn("secret", shared["current_character"])
        self.assertEqual(shared["current_character"]["hook"], "Ustam kayboldu.")
        self.assertTrue(room)

    def test_npc_bond_only_with_public_people(self):
        hidden = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "oren_vask", "kind": "borçlu", "text": "x"}}
        )
        self.assertEqual(hidden.status_code, 422)
        # LB34: the relation is the player's own words, not a fixed list.
        kind = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "orrell", "kind": "nefret", "text": "x"}}
        )
        self.assertEqual(kind.status_code, 200)
        blank_kind = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "orrell", "kind": "  ", "text": "x"}}
        )
        self.assertEqual(blank_kind.status_code, 422)
        empty = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "orrell", "kind": "borçlu", "text": "  "}}
        )
        self.assertEqual(empty.status_code, 422)

    def test_bond_round_ring_and_bonds_are_public(self):
        # Seated: onur, guest, p3 → onur asks guest, guest asks p3, p3 asks onur.
        self.assertEqual(self.room.view("guest")["lobby"]["mine"]["asked_by"], "onur")
        self.assertEqual(self.room.view("onur")["lobby"]["mine"]["asked_by"], "p3")
        self.room.post(
            "guest", "/api/lobby/bond", {"asker": "onur", "question": 0, "answer": "Köprüde ipini tuttum."}
        ).raise_for_status()
        for seat in ("onur", "guest", "p3"):
            bonds = self.room.view(seat)["lobby"]["bonds"]
            self.assertEqual(len(bonds), 1)
            self.assertEqual(bonds[0]["between"], ["onur", "guest"])
            self.assertEqual(bonds[0]["answer"], "Köprüde ipini tuttum.")
        self_bond = self.room.post("guest", "/api/lobby/bond", {"asker": "guest", "question": 0, "answer": "x"})
        self.assertEqual(self_bond.status_code, 422)
        stranger = self.room.post("guest", "/api/lobby/bond", {"asker": "p9", "question": 0, "answer": "x"})
        self.assertEqual(stranger.status_code, 422)
        bad_question = self.room.post("guest", "/api/lobby/bond", {"asker": "onur", "question": 4, "answer": "x"})
        self.assertEqual(bad_question.status_code, 422)

    def test_personal_clock_shows_name_and_slices_not_reason(self):
        self.room.post("guest", "/api/lobby/character", {"hook": "Alacaklı geliyor."}).raise_for_status()
        store = GameStore(self.room.path)
        with store._transaction() as db:
            row = db.execute("SELECT world_id, campaign_id FROM character_backstories WHERE seat='guest'").fetchone()
        scene = Scene(row["world_id"], row["campaign_id"], "s", "alley")
        store.characters.manage_clock(
            scene, "dm", "guest", "set", name="Alacaklı yaklaşıyor", detail="Severin borcu satın aldı."
        )
        store.characters.manage_clock(scene, "dm", "guest", "tick")
        view = self.room.view("guest")
        self.assertEqual(
            view["lobby"]["mine"]["character"]["clock"], {"name": "Alacaklı yaklaşıyor", "filled": 1, "size": 4}
        )
        self.assertNotIn("Severin borcu satın aldı.", json.dumps(view, ensure_ascii=False))


class SheetStepTests(unittest.TestCase):
    """Session 0 step 1: the mechanical sheet names the seat; leaving before play clears it."""

    FORM = {
        "name": "Ysra",
        "species": "human",
        "archetype": "fighter",
        "background": "soldier",
        "equipment": "heavy",
        "str": 15,
        "dex": 14,
        "con": 13,
        "int": 10,
        "wis": 12,
        "cha": 8,
        "boost": "str",
        "minor": "con",
    }

    def setUp(self):
        self.room = Room(self)
        self.seat, self.client = self.room.seat()
        creator = self.room.view(self.seat)["scenes"][0]["rules"]["creator"]
        form = dict(self.FORM, species=next(iter(creator["species"])), archetype=next(iter(creator["classes"])))
        form["background"] = next(iter(creator["backgrounds"]))
        choices = creator["backgrounds"][form["background"]][1]
        form["boost"], form["minor"] = choices[0], choices[1]
        form["equipment"] = next(
            key for key, (archetype, _) in creator["equipment"].items() if archetype == form["archetype"]
        )
        # SRD 5.2.1 choices the first species/class/background ask for.
        species = creator["species_rules"][form["species"]]
        if species["lineage"]:
            form["lineage"] = next(iter(species["lineage"]))
        taken = set(creator["background_rules"][form["background"]]["skills"])
        count, options = creator["class_rules"][form["archetype"]]["skills"]
        for index, skill in enumerate([skill for skill in options if skill not in taken][:count], 1):
            form[f"class_skill_{index}"] = skill
        feat = creator["background_rules"][form["background"]]["feat"]
        if feat.startswith("magic_initiate_"):
            name = feat.rsplit("_", 1)[1]
            cantrips = list(creator["spell_lists"][name]["cantrips"])
            form.update(
                {
                    f"mi_{name}_cantrip_1": cantrips[0],
                    f"mi_{name}_cantrip_2": cantrips[1],
                    f"mi_{name}_spell": next(iter(creator["spell_lists"][name]["level1"])),
                    f"mi_{name}_ability": "wis",
                }
            )
        self.form = form

    def create(self):
        response = self.client.post("/", headers=ORIGIN, data=self.form, follow_redirects=False)
        self.assertEqual(response.headers["location"], "/?character=saved", response.headers["location"])

    def test_seat_shows_character_name_after_the_sheet(self):
        before = {item["id"]: item for item in self.room.view("onur")["lobby"]["seats"]}
        self.assertFalse(before[self.seat]["has_sheet"])
        self.create()
        after = {item["id"]: item for item in self.room.view("onur")["lobby"]["seats"]}
        self.assertTrue(after[self.seat]["has_sheet"])
        self.assertEqual(after[self.seat]["name"], "Ysra")

    def test_leaving_before_play_frees_the_sheet_for_the_next_holder(self):
        self.create()
        self.client.post("/api/leave", headers=self.room.headers(self.seat)).raise_for_status()
        newcomer, _ = self.room.seat()
        self.assertEqual(newcomer, self.seat)
        view = self.room.view(newcomer)
        mine = next(item for item in view["lobby"]["seats"] if item["you"])
        self.assertFalse(mine["has_sheet"])
        self.assertIsNotNone(view["scenes"][0]["rules"]["creator"])


class TableSafetyTests(unittest.TestCase):
    """DX16: lines & veils reach the DM turn merged and without names."""

    def test_safety_reaches_the_dm_turn_unattributed(self):
        captured = []

        def decide(turn):
            captured.append(turn.table_safety)
            raise RuntimeError("stop after capture")

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = create_app(
            GameStore(Path(directory.name) / "s.sqlite", roll_d20=lambda: 17),
            {"onur": "lead", "guest": "peer"},
            decide=decide,
            self_service=False,
        )
        with (
            TestClient(app, base_url="http://localhost", raise_server_exceptions=False) as host,
            TestClient(app, base_url="http://localhost", raise_server_exceptions=False) as guest,
        ):
            host.post("/api/join", json={"code": "lead"}).raise_for_status()
            guest.post("/api/join", json={"code": "peer"}).raise_for_status()
            for client, seat, lines in ((host, "onur", "Örümcek yok."), (guest, "guest", "Çocuklara şiddet yok.")):
                client.post(
                    "/api/lobby/private",
                    headers={**ORIGIN, "x-vaelthar-seat": f"fixed/{seat}"},
                    json={"lines": lines, "veils": "İşkence sahne dışı." if seat == "guest" else ""},
                ).raise_for_status()
            host.post(
                "/api/scenes/alley/table",
                headers={**ORIGIN, "x-vaelthar-seat": "fixed/onur"},
                json={"request_key": "k1", "text": "Kapıya bakıyorum."},
            )
        self.assertTrue(captured, "DM turn was not built")
        self.assertEqual(
            captured[0], {"lines": ["Çocuklara şiddet yok.", "Örümcek yok."], "veils": ["İşkence sahne dışı."]}
        )
        self.assertNotIn("guest", json.dumps(captured[0]))


if __name__ == "__main__":
    unittest.main()


class CreatorWizardTests(unittest.TestCase):
    """LB33–LB36: long story, free bonds, any people, the table's own width."""

    def setUp(self):
        self.room = Room(self, seats=2)
        self.guest, _ = self.room.seat()

    def test_count_uses_the_table_width(self):
        lobby = self.room.view("onur")["lobby"]
        self.assertEqual(lobby["max"], 2)
        self.assertEqual(lobby["free"], 0)

    def test_same_browser_cannot_take_a_second_seat(self):
        room = Room(self, seats=3)
        cookie = {**ORIGIN, "cookie": f"{ROOM_COOKIE}={room.host.cookies[ROOM_COOKIE]}"}
        with room.host.websocket_connect("ws://localhost/api/ws", headers=cookie):
            if True:
                response = room.host.post(
                    "/?menu=join", headers=ORIGIN, data={"code": room.code}, follow_redirects=False
                )
                self.assertEqual(response.headers["location"], "/?menu=same-browser")

    def test_story_traits_and_bond_with_a_table_character(self):
        body = {
            "hook": "Ustam kayboldu.",
            "secret": "Ben sattım.",
            "story": "Sazlıkta doğdum.\n\nUstam beni büyüttü.",
            "traits": {"look": "Kül rengi gözler", "flaw": "Kimseye güvenmem"},
            "npc_bond": {
                "npc": "seat:onur",
                "kind": "Hayatımı kurtardı",
                "text": "Köprüde elimi tuttu.",
                "name": "Uydurma ad",
                "quest": "Can borcumu ödemeliyim.",
            },
        }
        self.room.post("guest", "/api/lobby/character", body).raise_for_status()
        mine = self.room.view("guest")["lobby"]["mine"]["character"]
        self.assertEqual(mine["story"], "Sazlıkta doğdum.\n\nUstam beni büyüttü.")
        self.assertEqual(mine["traits"], {"look": "Kül rengi gözler", "flaw": "Kimseye güvenmem"})
        self.assertEqual(mine["npc_bond"]["kind"], "Hayatımı kurtardı")
        self.assertEqual(mine["npc_bond"]["quest"], "Can borcumu ödemeliyim.")
        # The other character's name comes from the table, never from the request.
        self.assertEqual(mine["npc_bond"]["name"], "Öncü")
        # Saving without story keeps it (the lobby may post only hook and secret).
        self.room.post("guest", "/api/lobby/character", {"hook": "Yeni hook."}).raise_for_status()
        self.assertEqual(
            self.room.view("guest")["lobby"]["mine"]["character"]["story"], "Sazlıkta doğdum.\n\nUstam beni büyüttü."
        )
        # Nobody else sees the story.
        self.assertIsNone(self.room.view("onur")["lobby"]["mine"]["character"])

    def test_bond_rules(self):
        own_seat = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "seat:guest", "kind": "x", "text": "y"}}
        )
        self.assertEqual(own_seat.status_code, 422)
        absent = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "seat:p4", "kind": "x", "text": "y"}}
        )
        self.assertEqual(absent.status_code, 422)
        nameless = self.room.post(
            "guest", "/api/lobby/character", {"npc_bond": {"npc": "custom", "kind": "Ablam", "text": "Beni bekliyor."}}
        )
        self.assertEqual(nameless.status_code, 422)
        named = self.room.post(
            "guest",
            "/api/lobby/character",
            {"npc_bond": {"npc": "custom", "kind": "Ablam", "text": "Beni bekliyor.", "name": "Mirela"}},
        )
        self.assertEqual(named.status_code, 200)
        self.assertEqual(self.room.view("guest")["lobby"]["mine"]["character"]["npc_bond"]["name"], "Mirela")
        too_long = self.room.post("guest", "/api/lobby/character", {"story": "a" * 6001})
        self.assertEqual(too_long.status_code, 422)

    def test_custom_people_keeps_srd_rules(self):
        form = {
            "name": "Mirr",
            "species": "elf",
            "lineage": "wood",
            "species_custom": "Kedi halkı",
            "species_note": "Meraklı gezginler.",
            "archetype": "rogue",
            "background": "criminal",
            "equipment": "rogue_leather",
            "method": "standard_array",
            "bonus_mode": "2-1",
            "str": "8",
            "dex": "15",
            "con": "14",
            "int": "12",
            "wis": "13",
            "cha": "10",
            "boost": "dex",
            "minor": "con",
            "class_skill_1": "acrobatics",
            "class_skill_2": "perception",
            "class_skill_3": "insight",
            "class_skill_4": "investigation",
            "species_skill": "survival",
        }
        response = self.room.clients["guest"].post("/", headers=ORIGIN, data=form, follow_redirects=False)
        self.assertEqual(response.headers["location"], "/?character=saved", response.headers["location"])
        sheet = self.room.view("guest")["scenes"][0]["rules"]["sheet"]
        self.assertEqual(sheet["species"], "Kedi halkı (temel: Elf)")
        self.assertEqual(sheet["species_note"], "Meraklı gezginler.")
        # LB40: no rarity sent → "nadir", and the DM gets how strangers react.
        self.assertEqual(sheet["species_rarity"], "nadir")
        self.assertIn("NPC", sheet["species_reaction"])
        # LB43: a preset people also brings its public first reactions and rumour.
        self.assertEqual(sheet["species_lore"]["where"], "Korvath liman şehri")


class PregenAndRarityTests(unittest.TestCase):
    """LB40–LB41: hazır karakterler sunucu kurallarından geçer; nadir halk DM'e tepki notu taşır."""

    def _pregens(self):
        import json
        import re

        text = (Path(__file__).resolve().parents[1] / "room-creator-data.js").read_text(encoding="utf-8")
        block = re.search(r"/\* PREGENS-JSON \*/(.*?)/\* /PREGENS-JSON \*/", text, re.S)
        self.assertIsNotNone(block)
        return json.loads(block.group(1))

    def test_every_pregen_builds_a_legal_sheet(self):
        from srd52 import build_character

        pregens = self._pregens()
        self.assertGreaterEqual(len(pregens), 4)
        for pregen in pregens:
            with self.subTest(pregen["id"]):
                sheet = build_character(dict(pregen["values"]))
                self.assertEqual(sheet["name"], pregen["values"]["name"])
                for key in ("hook", "look", "personality"):
                    self.assertTrue(pregen["story"][key].strip())

    def test_rarity_is_kept_and_checked(self):
        from srd52 import SPECIES_RARITY, CharacterError, build_character

        base = dict(self._pregens()[0]["values"], species_custom="Minotor halkı")
        sheet = build_character(dict(base, species_rarity="çok nadir"))
        self.assertEqual(sheet["species_rarity"], "çok nadir")
        self.assertIn("çok nadir", SPECIES_RARITY)
        self.assertEqual(build_character(dict(base))["species_rarity"], "nadir")
        self.assertNotIn("species_rarity", build_character(dict(base, species_custom="")))
        with self.assertRaises(CharacterError):
            build_character(dict(base, species_rarity="efsane"))


class PeoplesLoreTests(unittest.TestCase):
    """LB43: Gemini taslağından düzeltilen 24 halk tepkisi; DM sırrına dokunan söylenti yok."""

    def test_every_preset_has_lore_and_no_secret_faction_rumour(self):
        import re

        from rules_room import peoples_lore

        lore = peoples_lore()
        text = (Path(__file__).resolve().parents[1] / "room-creator-data.js").read_text(encoding="utf-8")
        names = set(re.findall(r'\{name: "([^"]+)"', text))
        self.assertEqual(set(lore), names)
        for name, row in lore.items():
            with self.subTest(name):
                for key in ("where", "esnaf", "muhafiz", "rumor"):
                    self.assertTrue(row[key].strip())
                self.assertTrue(row["rahip"]["inanc"] and row["rahip"]["soz"])
                # Tuz Ortaklığı'nın defterleri DM tarafında; oyuncu söylentisi ona dokunmaz.
                self.assertNotIn("Tuz Ortaklığı", row["rumor"])
                self.assertLessEqual(len(row["rumor"].split()), 25)
