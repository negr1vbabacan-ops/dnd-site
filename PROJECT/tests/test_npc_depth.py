import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dm_turn import build_turn
from fastapi.testclient import TestClient

from game_store import GameStore
from room_app import create_app, scene_for


class NPCDepthTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "npc.sqlite"
        self.store = GameStore(self.path, roll_d20=lambda: 17)
        self.codes = {"onur": "lead", "guest": "side", "dm": "guide"}
        self.scene = scene_for("alley")
        self.app = create_app(self.store, self.codes, adventure=True)

    def test_actor_npc_visibility_and_scope(self):
        record = self.store.memory.relationship
        for key, npc, player, audience in (
            ("helped", "companion_darius", "onur", ("onur", "guest")),
            ("kept-distance", "companion_darius", "guest", ("onur", "guest")),
            ("private-event", "companion_darius", "onur", ("onur",)),
            ("different-npc", "guard_selma", "onur", ("onur", "guest")),
        ):
            self.assertEqual(
                record(self.scene, key, npc, player, "trust", key, audience=audience),
                record(self.scene, key, npc, player, "trust", key, audience=audience),
            )
        fresh = GameStore(self.path)
        turn = build_turn(fresh, self.scene, "onur", "Darius, halatı kim tutmalı?")
        self.assertEqual(set(turn.npc_context["profiles"]), {"companion_darius"})
        self.assertEqual(
            turn.npc_context["relationship_events"], {"companion_darius": [{"change": "trust", "event": "helped"}]}
        )
        self.assertEqual(
            fresh.memory.relationship_context(
                self.scene._replace(campaign_id="other"), ("companion_darius",), "onur", ("onur", "guest")
            ),
            {},
        )
        self.assertEqual(turn.memories, ())

    def test_committed_attack_creates_strain_once(self):
        scene = self.scene
        entry = self.store.post_table_message(scene, "guest", "declare", "Darius'a saldırıyorum.")
        self.store.record_dm_decision(scene, "guest", entry["id"], "Darius savunmaya hazırlanıyor.", "companion_darius")
        first = self.store.attack(scene, "guest", "strike", require_approval=True)
        self.assertEqual(self.store.attack(scene, "guest", "strike", require_approval=True), first)
        relations = GameStore(self.path).memory.relationship_context(
            scene, ("companion_darius",), "guest", ("onur", "guest")
        )
        self.assertEqual([item["change"] for item in relations["companion_darius"]], ["strain"])

    def test_relationship_write_requires_dm(self):
        payload = {
            "request_key": "r",
            "level": 3,
            "kind": "fact",
            "content": "Yardım etti.",
            "audience": ["onur", "guest"],
            "relationship": {"npc_id": "companion_darius", "player_id": "onur", "change": "trust"},
        }
        with TestClient(self.app, base_url="http://localhost") as client:
            client.post("/api/join", json={"code": "lead"}).raise_for_status()
            route = "/api/scenes/alley/memory"
            self.assertEqual(client.post(route, json=payload).status_code, 403)
            client.post("/api/join", json={"code": "guide"}).raise_for_status()
            client.post(route, json=payload).raise_for_status()
            self.assertEqual(client.post(route, json={**payload, "content": "Olayı değiştir."}).status_code, 422)
