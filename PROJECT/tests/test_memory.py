import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from dm_turn import build_turn, local_dm
from fastapi.testclient import TestClient
from memory_store import EntityRef, estimated_tokens

from game_store import GameStore, Scene
from room_app import create_app

SOURCE = Scene("world", "campaign", "first", "alley")
LATER = SOURCE._replace(session_id="second")
PEOPLE = ("onur", "guest")
DARIUS = EntityRef("npc", "companion_darius")


class MemoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "game.sqlite"
        self.store = GameStore(self.path, roll_d20=lambda: 17)
        self.memory = self.store.memory

    def remember(self, key, *, scene=SOURCE, **fields):
        defaults = {
            "level": 3,
            "kind": "fact",
            "content": "Darius köprüde balmumu haritasını getirmeyi vaat etti.",
            "subjects": (DARIUS,),
            "audience": PEOPLE,
            "known_by": (DARIUS.id,),
        }
        return self.memory.remember(scene, key, **(defaults | fields))

    def read(self, scene=LATER, query="köprüdeki harita", **fields):
        return self.memory.retrieve(scene, query, **({"viewers": PEOPLE, "speakers": (DARIUS.id,)} | fields))

    def create_scene(self, scene, visible=PEOPLE):
        self.store.create_scene(
            scene, visible_to=visible, active_player="onur", hp=8, armor_class=15, attack_modifier=3, damage_on_hit=4
        )

    def test_previous_session_promise_survives_restart_and_background_index(self):
        ident = self.remember("promise")
        restarted = GameStore(self.path)
        self.memory = restarted.memory
        self.assertEqual([r.id for r in self.read()], [ident])
        self.assertEqual(self.memory.index_pending(), 1)
        self.assertEqual(self.memory.index_pending(), 0)
        (record,) = self.read()
        self.assertEqual((record.session_id, record.subjects), ("first", (DARIUS,)))
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            terms, excerpt = db.execute("SELECT terms, excerpt FROM memory_records").fetchone()
        self.assertIn("haritasini", terms)
        self.assertIn("balmumu", excerpt)

    def test_scope_levels_and_explicit_public_world_record(self):
        keys = {}
        for level in range(6):
            kwargs = {"audience": ()} if level == 5 else {}
            keys[level] = self.remember(str(level), level=level, **kwargs)
        world = self.remember("world", level=4, audience=None, known_by=None, world_shared=True)
        self.assertEqual({r.id for r in self.read(SOURCE)}, {keys[n] for n in range(5)} | {world})
        self.assertEqual(
            {r.id for r in self.read(SOURCE._replace(scene_id="elsewhere"))}, {keys[2], keys[3], keys[4], world}
        )
        self.assertEqual({r.id for r in self.read()}, {keys[3], keys[4], world})
        self.assertEqual([r.id for r in self.read(LATER._replace(campaign_id="other"))], [world])
        self.assertEqual(self.read(LATER._replace(world_id="other")), [])
        self.assertIn(keys[5], {r.id for r in self.read(local_dm=True)})

    def test_audience_is_separate_from_npc_witnesses(self):
        ident = self.remember("witness")
        private = self.remember("private", audience=("onur",), known_by=None)
        hidden = self.remember("hidden", level=5, audience=())
        self.assertEqual([r.id for r in self.read()], [ident])
        self.assertEqual(self.read(speakers=("guard_selma",)), [])
        self.assertEqual(self.read(speakers=(DARIUS.id, "guard_selma")), [])
        self.assertEqual({r.id for r in self.read(viewers=("onur",))}, {ident, private})
        self.assertNotIn(hidden, {r.id for r in self.read(viewers=("onur",))})
        self.assertEqual([r.id for r in self.read(viewers=("guest",))], [ident])

    def test_rumor_belief_and_false_do_not_overwrite_immutable_canon(self):
        fact = self.remember("canon", canon_key="bridge.promise")
        rumor = self.remember("rumor", kind="rumor")
        belief = self.remember("belief", kind="belief")
        false = self.remember("false", kind="false")
        with self.assertRaises(ValueError):
            self.remember("rewrite", scene=LATER, content="Darius başka söz verdi.", canon_key="bridge.promise")
        with self.assertRaises(ValueError):
            self.remember("promotion", kind="rumor", canon_key="bridge.promise")
        self.assertEqual(
            {r.id: r.kind for r in self.read()},
            {
                fact: "fact",
                rumor: "rumor",
                belief: "belief",
                false: "false",
            },
        )

    def test_same_request_and_campaign_event_are_idempotent_even_after_restart(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(lambda _: self.remember("arrival", event_key="bridge-arrival"), range(2))
        self.assertEqual(a, b)
        self.memory = GameStore(self.path).memory
        self.assertEqual(self.remember("replay-other-session", scene=LATER, event_key="bridge-arrival"), a)
        with self.assertRaises(ValueError):
            self.remember("arrival", content="Farklı içerik.")
        with self.assertRaises(ValueError):
            self.remember("conflict", scene=LATER, event_key="bridge-arrival", content="Başka olay.")
        self.assertEqual([r.id for r in self.read()], [a])

    def test_silent_memory_and_budget(self):
        self.remember("unrelated")
        self.assertEqual(self.read(query="volkan duman kükürt", subjects=(DARIUS,)), [])
        for index in range(18):
            self.remember(f"record-{index}", content=("Köprüdeki harita onarımı için tahta ve ip seçildi. " * 12))
        result = self.read(budget=650)
        self.assertGreater(len(result), 1)
        self.assertLessEqual(estimated_tokens([record.context() for record in result]), 650)
        self.assertLess(len(result), 19)

    def test_canon_death_blocks_attacks_and_speech_across_sessions_and_preserves_isolation(self):
        self.create_scene(SOURCE, visible=("onur",))
        self.create_scene(LATER)
        other = LATER._replace(campaign_id="other")
        self.create_scene(other)
        profiles = {"companion_darius": (4, 14)}
        for scene in (SOURCE, LATER, other):
            self.store.register_combat_targets(scene, profiles)
        message = self.store.post_table_message(SOURCE, "onur", "target", "Darius'a saldırıyorum.")
        self.store.record_dm_decision(SOURCE, "onur", message["id"], "Darius savunmaya geçer.", DARIUS.id)
        attack = self.store.attack(SOURCE, "onur", "swing", require_approval=True)
        self.assertEqual(attack["hp"], 0)
        reopened = GameStore(self.path)
        self.assertEqual(reopened.attack(SOURCE, "onur", "swing", require_approval=True), attack)
        self.assertFalse(reopened.npc_can_speak(LATER, DARIUS.id))
        self.assertTrue(reopened.npc_can_speak(other, DARIUS.id))
        turn = build_turn(reopened, LATER, "guest", "Darius, ne oldu?")
        self.assertIn(DARIUS.id, turn.fallen_npcs)
        self.assertNotIn(DARIUS.id, turn.known_fallen_npcs)
        self.assertIn("burada yok", local_dm(turn).narration)
        visible = build_turn(reopened, SOURCE, "onur", "Darius, ne oldu?")
        self.assertIn("yerde hareketsiz", local_dm(visible).narration)
        self.assertIsNone(build_turn(reopened, LATER, "onur", "Darius'a saldırıyorum.").attack_odds)
        self.assertEqual(len(reopened.view(SOURCE, "onur")["events"]), 1)

    def test_existing_combat_log_backfills_canonical_death(self):
        self.create_scene(SOURCE)
        self.create_scene(LATER)
        self.store.attack(SOURCE, "onur", "first")
        self.store.attack(SOURCE, "onur", "second")
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("DROP TABLE campaign_deaths")
        reopened = GameStore(self.path)
        self.assertFalse(reopened.npc_can_speak(LATER))
        with self.assertRaises(ValueError):
            reopened.attack(LATER, "onur", "should-not-roll")

    def test_room_api_allows_only_dm_writes_and_filters_player_reads(self):
        app = create_app(self.store, {"onur": "owner", "guest": "guest", "dm": "guide"}, decide=local_dm)
        with TestClient(app, base_url="http://localhost") as client:
            endpoint = "/api/scenes/alley/memory"
            data = {
                "request_key": "private-note",
                "level": 3,
                "kind": "belief",
                "content": "Sadece Öncü'nün bildiği çan işareti.",
                "audience": ["onur"],
            }
            client.post("/api/join", json={"code": "guest"}).raise_for_status()
            self.assertEqual(client.post(endpoint, json=data).status_code, 403)
            client.post("/api/join", json={"code": "guide"}).raise_for_status()
            client.post(endpoint, json=data).raise_for_status()
            self.assertEqual(client.get(endpoint).json()[0]["kind"], "belief")
            client.post("/api/join", json={"code": "guest"}).raise_for_status()
            self.assertEqual(client.get(endpoint, params={"q": "işareti"}).json(), [])
            client.post("/api/join", json={"code": "owner"}).raise_for_status()
            self.assertEqual(client.get(endpoint, params={"q": "işareti"}).json()[0]["content"], data["content"])

    def test_real_room_scope_switch_retrieves_only_the_matching_campaign(self):
        from dm_turn import Decision

        seen = []

        def decide(turn):
            seen.append(turn)
            return Decision("Darius gözlerini köprüye doğru çeviriyor.")

        codes = {"onur": "owner", "guest": "guest", "dm": "guide"}
        endpoint = "/api/scenes/alley/memory"
        root_app = create_app(self.store, codes, room_scope=SOURCE)
        with TestClient(root_app, base_url="http://localhost") as client:
            client.post("/api/join", json={"code": "guide"}).raise_for_status()
            result = client.post(
                endpoint,
                json={
                    "request_key": "vow",
                    "level": 3,
                    "kind": "fact",
                    "content": "Darius köprüde mavi haritayı teslim etmeye söz verdi.",
                    "audience": ["onur", "guest"],
                    "known_by": ["companion_darius"],
                },
            )
            result.raise_for_status()
        for scope in (LATER, LATER._replace(campaign_id="other")):
            app = create_app(GameStore(self.path), codes, decide=decide, room_scope=scope)
            with TestClient(app, base_url="http://localhost") as client:
                client.post("/api/join", json={"code": "owner"}).raise_for_status()
                client.post(
                    "/api/scenes/alley/table",
                    json={"request_key": "ask", "text": "Darius, haritayı teslim edecek miydin?"},
                ).raise_for_status()
        self.assertEqual(len(seen[0].memories), 1)
        self.assertEqual(seen[1].memories, ())

    def test_unguarded_model_cannot_speak_as_uninformed_npc(self):
        from ollama_dm import make_dm

        self.create_scene(LATER)
        self.remember("positive")
        turn = build_turn(self.store, LATER, "onur", "Selma, eski köprüde verilen sözün konusu neydi?")
        self.assertEqual(turn.memories, ())

        def no_call(_payload):
            self.fail("An uninformed NPC must not improvise a past fact.")

        decision = make_dm("fixture", no_call)(turn)
        self.assertIn("Selma", decision.narration)
        self.assertIn("söyleyebileceği bir şey olmadığını", decision.narration)
        self.assertNotIn("harita", decision.narration)
