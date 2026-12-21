"""DM screen acceptance: Session 0 packages on one board and the personal clocks.

A. erişim      only the DM desk credential opens the board or touches a clock;
               a seat (host included, DX09) gets 403, a stranger 401
B. içerik      every seat's hook, secret, NPC bond and clock with its reason,
               bonds, merged unattributed lines/veils, a clock name from the hook
C. clock       set / tick / intervene / clear through the endpoint; set needs a
               hook; the player sees the name and slices, never the reason
D. AI masası   opening the table seeds a clock from each hook (LB23), never
               overwriting one the DM set
"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from lobby import CLOCK_SUGGESTIONS, clock_suggestion

from game_store import GameStore
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}
ONUR = {**ORIGIN, "x-vaelthar-seat": "fixed/onur"}
GUEST = {**ORIGIN, "x-vaelthar-seat": "fixed/guest"}
DM = {**ORIGIN, "x-vaelthar-seat": "fixed/dm"}
REASON = "Severin borcu satın aldı ve üç gün içinde tahsil edecek."


class DmBoardTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = create_app(
            GameStore(Path(directory.name) / "dm.sqlite"),
            {"onur": "lead", "guest": "peer", "dm": "watch-desk"},
            self_service=False,
        )
        self.host = TestClient(app, base_url="http://localhost").__enter__()
        self.dm = TestClient(app, base_url="http://localhost").__enter__()
        self.stranger = TestClient(app, base_url="http://localhost").__enter__()
        # Son açılan istemcinin döngüsü sunucunun yayın döngüsü olur; soketi guest dinlediği için
        # en son o açılır. Yoksa çerçeve başka döngüden gider ve test ara sıra sonsuza dek bekler.
        self.guest = TestClient(app, base_url="http://localhost").__enter__()
        for client in (self.host, self.guest, self.dm, self.stranger):
            self.addCleanup(client.__exit__, None, None, None)
        self.host.post("/api/join", json={"code": "lead"}).raise_for_status()
        self.guest.post("/api/join", json={"code": "peer"}).raise_for_status()
        self.dm.post("/api/join", json={"code": "watch-desk"}).raise_for_status()
        self.host.get("/api/state").raise_for_status()
        self.guest.get("/api/state").raise_for_status()

    def clock(self, body, client=None, headers=DM):
        return (client or self.dm).post("/api/dm/clock", headers=headers, json=body)

    def board(self):
        response = self.dm.get("/api/dm/session-zero")
        response.raise_for_status()
        return {seat["id"]: seat for seat in response.json()["seats"]}, response.json()

    # A ------------------------------------------------------------------
    def test_only_the_dm_opens_the_board(self):
        self.assertEqual(self.host.get("/api/dm/session-zero").status_code, 403)
        self.assertEqual(self.guest.get("/api/dm/session-zero").status_code, 403)
        self.assertEqual(self.stranger.get("/api/dm/session-zero").status_code, 401)
        self.assertEqual(self.dm.get("/api/dm/session-zero").status_code, 200)

    def test_only_the_dm_touches_a_clock(self):
        self.guest.post("/api/lobby/character", headers=GUEST, json={"hook": "Alacaklı geliyor."}).raise_for_status()
        body = {"seat": "guest", "op": "set", "name": "Alacaklı yaklaşıyor"}
        self.assertEqual(self.clock(body, self.host, ONUR).status_code, 403)
        self.assertEqual(self.clock(body, self.guest, GUEST).status_code, 403)
        self.assertEqual(self.clock(body, self.stranger, ORIGIN).status_code, 401)
        # The DM's write still needs the same-origin seat header (CSRF guard).
        self.assertEqual(self.clock(body, headers={}).status_code, 403)
        self.assertEqual(self.clock(body).status_code, 200)

    # B ------------------------------------------------------------------
    def test_board_shows_every_package_bonds_and_unattributed_safety(self):
        self.host.post(
            "/api/lobby/character",
            headers=ONUR,
            json={
                "hook": "Sump'taki ustam kayboldu.",
                "secret": "Tacı ben çaldım.",
                "npc_bond": {"npc": "severin_vask", "kind": "borçlu", "text": "Defterinde adım var."},
            },
        ).raise_for_status()
        self.guest.post("/api/lobby/character", headers=GUEST, json={"secret": "Adım sahte."}).raise_for_status()
        self.guest.post(
            "/api/lobby/bond", headers=GUEST, json={"asker": "onur", "question": 0, "answer": "Köprüde."}
        ).raise_for_status()
        self.host.post("/api/lobby/private", headers=ONUR, json={"lines": "Örümcek yok."}).raise_for_status()
        seats, board = self.board()
        self.assertEqual(seats["onur"]["secret"], "Tacı ben çaldım.")
        self.assertEqual(seats["onur"]["npc_bond"]["npc_name"], "Severin Vask")
        self.assertEqual(seats["onur"]["npc_bond"]["kind_label"], "Ona borçluyum")
        self.assertEqual(seats["onur"]["clock_suggestion"], CLOCK_SUGGESTIONS["Sump'taki ustam kayboldu."])
        self.assertEqual(seats["onur"]["missing"], ["clock"])
        self.assertEqual(seats["guest"]["missing"], ["hook", "npc_bond", "clock"])
        self.assertIsNone(seats["guest"]["clock_suggestion"])
        self.assertEqual(board["bonds"][0]["answer"], "Köprüde.")
        self.assertEqual(board["safety"], {"lines": ["Örümcek yok."]})
        self.assertNotIn("onur", json.dumps(board["safety"]))

    def test_clock_suggestion_from_any_hook(self):
        self.assertEqual(clock_suggestion("Kısa bir hook."), "Kısa bir hook")
        long = "Kardeşimi satan adam bu kış Korvath limanına gelecek ve onu bulmadan önce beni bulmalı."
        name = clock_suggestion(long)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.endswith("…"))

    # C ------------------------------------------------------------------
    def test_clock_lifecycle_and_player_sees_no_reason(self):
        self.guest.post("/api/lobby/character", headers=GUEST, json={"hook": "Alacaklı geliyor."}).raise_for_status()
        self.clock({"seat": "guest", "op": "set", "name": "Alacaklı yaklaşıyor", "detail": REASON}).raise_for_status()
        for _ in range(5):
            self.clock({"seat": "guest", "op": "tick"}).raise_for_status()
        seats, _ = self.board()
        self.assertEqual(
            seats["guest"]["clock"], {"name": "Alacaklı yaklaşıyor", "detail": REASON, "filled": 4, "size": 4}
        )
        self.assertEqual(self.clock({"seat": "guest", "op": "intervene"}).json()["filled"], 3)
        guest_view = self.guest.get("/api/state").json()
        self.assertEqual(
            guest_view["lobby"]["mine"]["character"]["clock"], {"name": "Alacaklı yaklaşıyor", "filled": 3, "size": 4}
        )
        host_view = self.host.get("/api/state").json()
        for view in (guest_view, host_view):
            self.assertNotIn(REASON, json.dumps(view, ensure_ascii=False))
        self.assertNotIn("Alacaklı yaklaşıyor", json.dumps(host_view, ensure_ascii=False))
        self.clock({"seat": "guest", "op": "clear"}).raise_for_status()
        self.assertIsNone(self.guest.get("/api/state").json()["lobby"]["mine"]["character"]["clock"])

    def test_websocket_frame_for_a_clock_carries_no_text(self):
        self.guest.post("/api/lobby/character", headers=GUEST, json={"hook": "Alacaklı geliyor."}).raise_for_status()
        with self.guest.websocket_connect("ws://localhost/api/ws", headers=ORIGIN) as socket:
            self.clock(
                {"seat": "guest", "op": "set", "name": "Alacaklı yaklaşıyor", "detail": REASON}
            ).raise_for_status()
            for _ in range(4):
                frame = socket.receive_json()
                if frame.get("type") == "lobby":
                    break
        self.assertEqual(frame, {"type": "lobby", "scene_id": "alley"})

    def test_set_needs_a_hook_and_valid_input(self):
        self.assertEqual(self.clock({"seat": "guest", "op": "set", "name": "X"}).status_code, 422)
        self.guest.post("/api/lobby/character", headers=GUEST, json={"secret": "Sır."}).raise_for_status()
        refused = self.clock({"seat": "guest", "op": "set", "name": "X"})
        self.assertEqual(refused.status_code, 422)
        self.assertIn("hook", refused.json()["detail"])
        self.guest.post("/api/lobby/character", headers=GUEST, json={"hook": "Alacaklı geliyor."}).raise_for_status()
        self.assertEqual(self.clock({"seat": "guest", "op": "set", "name": "   "}).status_code, 422)
        self.assertEqual(self.clock({"seat": "guest", "op": "set", "name": "x" * 61}).status_code, 422)
        self.assertEqual(self.clock({"seat": "guest", "op": "tick"}).status_code, 422)  # no clock yet
        self.assertEqual(self.clock({"seat": "p9", "op": "tick"}).status_code, 422)
        self.assertEqual(self.clock({"seat": "dm", "op": "tick"}).status_code, 422)
        self.assertEqual(self.clock({"seat": "guest", "op": "explode"}).status_code, 422)
        self.assertEqual(self.clock({"seat": "guest", "op": "tick", "extra": 1}).status_code, 422)

    def test_opening_the_table_seeds_clocks_from_hooks_without_touching_dm_clocks(self):
        self.host.post(
            "/api/lobby/character", headers=ONUR, json={"hook": "Sump'taki ustam kayboldu."}
        ).raise_for_status()
        self.guest.post("/api/lobby/character", headers=GUEST, json={"hook": "Alacaklı geliyor."}).raise_for_status()
        self.clock({"seat": "guest", "op": "set", "name": "DM'in clock'u", "detail": REASON}).raise_for_status()
        self.clock({"seat": "guest", "op": "tick"}).raise_for_status()
        for client, headers in ((self.host, ONUR), (self.guest, GUEST)):
            client.post("/api/lobby/ready", headers=headers, json={"ready": True}).raise_for_status()
        self.host.post("/api/lobby/start", headers=ONUR).raise_for_status()
        seats, board = self.board()
        self.assertEqual(board["phase"], "playing")
        self.assertEqual(
            seats["onur"]["clock"], {"name": "Ustanın izi soğuyor", "detail": None, "filled": 0, "size": 4}
        )
        self.assertEqual(seats["guest"]["clock"]["name"], "DM'in clock'u")
        self.assertEqual(seats["guest"]["clock"]["filled"], 1)


if __name__ == "__main__":
    unittest.main()
