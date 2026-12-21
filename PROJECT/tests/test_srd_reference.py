"""DM başvurusu: veri bütünlüğü, arama, yalnız-DM erişimi, AI DM özeti.

A. veri      15 durum, 12 aksiyon, DC merdiveni 5..30, death save sayıları, tüm bölümler dolu
B. arama     AND araması, büyük/küçük harf yok sayılır
C. erişim    yalnız DM kimliği veri alır (oyuncu 403, yabancı 401); oyuncu durumunda başvuru yok
D. AI DM     özet istemde durur, sayı ya da DC içermez
"""

import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import srd_reference
from fastapi.testclient import TestClient
from ollama_dm import RULES

from game_store import GameStore
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}


class DataTests(unittest.TestCase):
    def test_conditions_are_the_srd_fifteen(self):
        names = {c["name"] for c in srd_reference.CONDITIONS}
        self.assertEqual(
            names,
            {
                "Blinded",
                "Charmed",
                "Deafened",
                "Exhaustion",
                "Frightened",
                "Grappled",
                "Incapacitated",
                "Invisible",
                "Paralyzed",
                "Petrified",
                "Poisoned",
                "Prone",
                "Restrained",
                "Stunned",
                "Unconscious",
            },
        )
        self.assertTrue(all(c["lines"] and c["ai"] for c in srd_reference.CONDITIONS))

    def test_twelve_actions_and_dc_ladder(self):
        self.assertEqual(len(srd_reference.ACTIONS), 12)
        self.assertEqual([dc for _, dc, _ in srd_reference.DC_LADDER], [5, 10, 15, 20, 25, 30])

    def test_sections_are_complete_and_ids_unique(self):
        data = srd_reference.reference()
        self.assertEqual([s["id"] for s in data["sections"]], list(srd_reference.SECTION_ORDER))
        ids = [e["id"] for s in data["sections"] for e in s["entries"]]
        self.assertEqual(len(ids), len(set(ids)))
        for section in data["sections"]:
            self.assertTrue(section["entries"], section["id"])
        self.assertIn("Creative Commons", data["attribution"])

    def test_monsters_have_xp_matching_cr(self):
        xp = {cr: value for cr, value, _ in srd_reference.XP_BY_CR}
        for monster in srd_reference.MONSTERS:
            self.assertEqual(monster["xp"], xp[monster["cr"]], monster["name"])
            self.assertTrue(monster["atk"])

    def test_death_save_rules_carry_the_numbers(self):
        text = " ".join(srd_reference.DEATH_RULES)
        for fragment in ("3 başarı", "3 başarısızlık", "Natural 20", "Natural 1", "DC 10"):
            self.assertIn(fragment, text)

    def test_reference_returns_a_fresh_copy(self):
        first = srd_reference.reference()
        first["sections"][0]["entries"].clear()
        self.assertTrue(srd_reference.reference()["sections"][0]["entries"])

    def test_names_are_not_canon_npcs(self):
        canon = {"severin", "darius", "ilse", "hadrek", "wren", "maelis", "calder", "marit", "tobren", "tyber"}
        given = {n.casefold() for n in srd_reference.NAMES["given"]}
        self.assertFalse(given & canon)


class SearchTests(unittest.TestCase):
    def test_search_finds_condition_and_monster(self):
        self.assertIn("cond-prone", [h["id"] for h in srd_reference.search("PRONE")])
        self.assertIn("mon-wolf", [h["id"] for h in srd_reference.search("wolf")])

    def test_search_needs_every_term(self):
        hits = srd_reference.search("wolf prone")
        self.assertIn("mon-wolf", [h["id"] for h in hits])
        self.assertEqual(srd_reference.search("wolf zzzzqq"), [])

    def test_empty_query_returns_nothing(self):
        self.assertEqual(srd_reference.search("  "), [])

    def test_dc_numbers_are_searchable(self):
        self.assertIn("dc-ladder", [h["id"] for h in srd_reference.search("hard 20")])


class AccessTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = create_app(
            GameStore(Path(directory.name) / "ref.sqlite"),
            {"onur": "lead", "guest": "peer", "dm": "watch-desk"},
            self_service=False,
        )
        self.clients = {}
        for name, code in (("host", "lead"), ("guest", "peer"), ("dm", "watch-desk"), ("stranger", None)):
            client = TestClient(app, base_url="http://localhost").__enter__()
            self.addCleanup(client.__exit__, None, None, None)
            if code:
                client.post("/api/join", json={"code": code}).raise_for_status()
            self.clients[name] = client

    def test_only_dm_reads_the_reference(self):
        self.assertEqual(self.clients["host"].get("/api/dm/reference").status_code, 403)
        self.assertEqual(self.clients["guest"].get("/api/dm/reference").status_code, 403)
        self.assertEqual(self.clients["stranger"].get("/api/dm/reference").status_code, 401)
        response = self.clients["dm"].get("/api/dm/reference")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("conditions", [s["id"] for s in response.json()["sections"]])

    def test_player_state_never_carries_reference_data(self):
        for name in ("host", "guest"):
            body = self.clients[name].get("/api/state").text
            self.assertNotIn("Death saves", body)
            self.assertNotIn("Giant Spider", body)

    def test_script_ships_no_rules_text(self):
        js = self.clients["host"].get("/room-reference.js")
        self.assertEqual(js.status_code, 200)
        self.assertNotIn("Paralyzed", js.text)


class AiDigestTests(unittest.TestCase):
    def test_digest_is_in_the_prompt_and_has_no_numbers(self):
        digest = srd_reference.ai_digest()
        self.assertIn(digest, RULES)
        self.assertIn("Prone", digest)
        self.assertIsNone(re.search(r"\d|\bDC\b", digest))

    def test_digest_keeps_the_table_free_of_game_ui(self):
        digest = srd_reference.ai_digest()
        self.assertIn("menü", digest)
        self.assertIn("hayal gücü", digest)

    def test_digest_stays_short(self):
        self.assertLess(len(srd_reference.ai_digest()), 1800)
