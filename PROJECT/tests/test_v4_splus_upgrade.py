import json
import sqlite3
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))


class DummyStore:
    def __init__(self, with_table=True):
        self.conn = sqlite3.connect(":memory:")
        if with_table:
            self.conn.execute("CREATE TABLE v4_campaign(scope TEXT PRIMARY KEY, data TEXT NOT NULL)")

    @contextmanager
    def _transaction(self, write=False):
        yield self.conn
        if write:
            self.conn.commit()


class V4SPlusUpgradeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import types

        for mod_name, attrs in [
            ('player_intent', {'scene_entities': lambda *a, **k: []}),
            ('reflex', {'words': lambda s: s.lower()}),
            ('rules_room', {'SHEETS': {}}),
        ]:
            try:
                __import__(mod_name)
            except ModuleNotFoundError:
                sys.modules[mod_name] = types.SimpleNamespace(**attrs)

    def test_v4_markdown_has_no_s16_secret_names(self):
        v4_md = PROJECT_DIR.parent / "docs" / "Vaelthar_Dunya_Tasarimi_V4.md"
        if v4_md.exists():
            txt = v4_md.read_text(encoding="utf-8")
            for name in ("Pell", "Aksel", "Oswin", "Livia"):
                self.assertNotIn(name, txt)

    def test_ollama_dm_contains_splus_rules(self):
        odm_src = (PROJECT_DIR / "ollama_dm.py").read_text(encoding="utf-8")
        self.assertIn("sessiz kalabilir veya kendi işine dönebilir", odm_src)
        self.assertIn("yanlış bir çıkarım veya teori kurarsa", odm_src)
        self.assertIn('context["v4_public_context"]', odm_src)

    def test_public_context_without_table_returns_none(self):
        import types

        # Minimal stub for v4_campaign imports not needed for public_context
        sys.modules.setdefault("player_intent", types.SimpleNamespace(scene_entities=lambda *a, **k: []))
        sys.modules.setdefault("reflex", types.SimpleNamespace(words=lambda s: s.lower()))
        sys.modules.setdefault("rules_room", types.SimpleNamespace(SHEETS={}))
        import v4_campaign

        store = DummyStore(with_table=False)
        self.assertIsNone(v4_campaign.public_context(store, ("w1", "c1", "s1")))

    def test_public_context_hides_dm_notes_and_unverified_clues(self):
        import v4_campaign

        # Seed minimal canon
        canon = v4_campaign.Canon(
            [
                {
                    "id": "char_1",
                    "type": "character",
                    "visibility": "dm",
                    "name": "Test NPC",
                    "past": "secret past",
                    "disclosures": "secret disc",
                    "connections": "secret conn",
                    "pitch": "secret pitch",
                    "clues": [
                        {
                            "id": "clue_open",
                            "kind": "belge",
                            "text": "Açık ipucu",
                            "revealed": False,
                            "visibility": "dm",
                        },
                        {
                            "id": "clue_closed",
                            "kind": "kişi",
                            "text": "Gizli ipucu",
                            "revealed": False,
                            "visibility": "dm",
                        },
                        {
                            "id": "clue_tampered",
                            "kind": "mekan_nesne",
                            "text": "Sahte ipucu",
                            "revealed": False,
                            "visibility": "dm",
                        },
                    ],
                },
                {"id": "rum_1", "type": "rumor", "visibility": "player", "text": "Limanda çanlar sustu."},
                {
                    "id": "clk_1",
                    "type": "clock",
                    "visibility": "dm",
                    "scope": "campaign",
                    "size": 6,
                    "label": "Gizli Saat",
                },
            ]
        )
        orig_load = v4_campaign.load_canon
        v4_campaign.load_canon = lambda: canon
        try:
            store = DummyStore(with_table=True)
            payload = {
                "site": "inn",
                "known": ["rum_1"],
                "revealed": ["clue_open", "clue_tampered"],
                "release_hashes": {
                    "clue_open": canon.stamp("clue_open"),
                    "clue_tampered": "bad_hash",
                },
                "notes": {"char_1": "TOP SECRET DM NOTE"},
                "ticks": {"clk_1": 3},
                "beliefs": {"char_1": "rum_1"},
            }
            store.conn.execute(
                "INSERT INTO v4_campaign VALUES (?, ?)",
                (json.dumps(["w1", "c1"]), json.dumps(payload)),
            )
            ctx = v4_campaign.public_context(store, ("w1", "c1", "s1"))
            self.assertEqual(ctx["site"], "Han")
            self.assertEqual(ctx["known_rumors"], ["Limanda çanlar sustu."])
            self.assertEqual(ctx["revealed_clues"], [{"kind": "belge", "text": "Açık ipucu"}])
            serialized = json.dumps(ctx, ensure_ascii=False)
            self.assertNotIn("TOP SECRET DM NOTE", serialized)
            self.assertNotIn("Gizli ipucu", serialized)
            self.assertNotIn("Sahte ipucu", serialized)
            self.assertNotIn("Gizli Saat", serialized)
        finally:
            v4_campaign.load_canon = orig_load

    def test_public_context_exposes_closed_npcs_for_active_session(self):
        import v4_campaign

        canon = v4_campaign.Canon([])
        orig_load = v4_campaign.load_canon
        v4_campaign.load_canon = lambda: canon
        try:
            store = DummyStore(with_table=True)
            payload = {
                "site": "road",
                "known": [],
                "revealed": [],
                "release_hashes": {},
                "notes": {},
                "closed": {"s1": {"alley": ["guard_selma"]}},
            }
            store.conn.execute(
                "INSERT INTO v4_campaign VALUES (?, ?)",
                (json.dumps(["w1", "c1"]), json.dumps(payload)),
            )
            ctx = v4_campaign.public_context(
                store,
                type(
                    "S",
                    (),
                    {
                        "world_id": "w1",
                        "campaign_id": "c1",
                        "session_id": "s1",
                        "scene_id": "alley",
                        "__getitem__": lambda self, i: ("w1", "c1", "s1", "alley")[i],
                    },
                )(),
            )
            self.assertEqual(ctx["closed_npcs"], ["guard_selma"])
        finally:
            v4_campaign.load_canon = orig_load

    def test_natural_orders_and_currency_helpers(self):
        import v4_turn

        self.assertEqual(v4_turn.match_order("Handa uzun dinleniyorum."), "rest")
        self.assertEqual(v4_turn.match_order("Bir tüfek kiralıyorum."), "rent")
        self.assertEqual(v4_turn.match_order("Tabanca satın alıyorum."), "buy")
        self.assertEqual(v4_turn.match_order("Tanrıma dua ediyorum."), "pray")
        self.assertEqual(v4_turn.format_currency(125), "1 sovrel, 2 mark, 5 chime")
        self.assertEqual(v4_turn.format_currency(0), "0 chime")
        card = {"chime": 150}
        ok, msg = v4_turn.spend(card, 100)
        self.assertTrue(ok)
        self.assertEqual(card["chime"], 50)
        self.assertIn("1 sovrel", msg)

    def test_v4_world_lore_calendar_and_zero_leaks(self):
        import v4_world_lore

        self.assertEqual(len(v4_world_lore.MONTHS), 12)
        self.assertEqual(sum(m["days"] for m in v4_world_lore.MONTHS), 360)
        self.assertIn("Frostwake 1", v4_world_lore.format_vaelthar_date(0))
        self.assertIn("Sealfast", v4_world_lore.format_vaelthar_date(130))
        # KN01 / DX01: günümüz 1328 KS, Solan Taçlar Çağı'nın 82. yılı.
        self.assertEqual(v4_world_lore.format_vaelthar_date(0), "1328 KS · Kış · Frostwake 1")
        self.assertEqual(v4_world_lore.format_vaelthar_era(0), "Solan Taçlar Çağı 82. yıl")
        self.assertTrue(v4_world_lore.format_vaelthar_date(360).startswith("1329 KS"))
        self.assertEqual(v4_world_lore.format_vaelthar_era(360), "Solan Taçlar Çağı 83. yıl")
        self.assertNotIn("212", v4_world_lore.format_vaelthar_date(0))
        # KN04–KN06: Korvath çevresindeki başlangıç yerleri Veradan'dadır.
        regions = {loc["id"]: loc["region"] for loc in v4_world_lore.PUBLIC_LOCATIONS}
        for loc_id in ("loc_saltholm", "loc_marrowfen", "loc_hallwyn"):
            self.assertEqual(regions[loc_id], "Veradan")
        hits = v4_world_lore.search_public_lore("saltholm")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "Saltholm")

        blob = json.dumps(
            {
                "months": v4_world_lore.MONTHS,
                "festivals": v4_world_lore.FESTIVALS,
                "locations": v4_world_lore.PUBLIC_LOCATIONS,
            },
            ensure_ascii=False,
        ).lower()
        for forbidden in (
            "velutan",
            "eliar",
            "aldor",
            "valdrek",
            "valdren",
            "elarwyn",
            "aldwyn",
            "pell",
            "aksel",
            "oswin",
            "livia",
            "vael-keth",
        ):
            self.assertNotIn(forbidden, blob)


if __name__ == "__main__":
    unittest.main()
