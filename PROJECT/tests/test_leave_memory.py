"""LB29: memory belongs to the character, not to the chair.

Ali sits in the "guest" chair as Ysra, saves Selma, and leaves. Can takes the chair
with the room code. Selma must remember Ysra, and must never treat Can's character
as the one who saved her. A dropped connection is not a leave: Ali coming back is
still Ysra and keeps everything."""

import json
import unittest

from memory_store import EntityRef
from tests.test_lobby import Room

from game_store import GameStore, Scene

PRIVATE = "Selma ona mührün yerini fısıldadı."
SHARED = "Selma kapağı herkesin önünde kapattı."
TRUST = "Selma ona güveniyor."


class CharacterIdentityTests(unittest.TestCase):
    def setUp(self):
        self.room = Room(self)
        self.seat, self.client = self.room.seat()
        self.room.post(self.seat, "/api/lobby/character", {"hook": "Alacaklı geliyor."}).raise_for_status()
        self.store = GameStore(self.room.path)
        with self.store._transaction() as db:
            row = db.execute("SELECT world_id, campaign_id FROM character_backstories").fetchone()
        self.scene = Scene(row["world_id"], row["campaign_id"], "karanlik-gecit", "alley")
        with self.store._transaction(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO scenes(scope, visible_to) VALUES (?, ?)",
                (json.dumps(self.scene), json.dumps(["onur", self.seat])),
            )
        memory, seat = self.store.memory, self.seat
        memory.remember(
            self.scene,
            "private",
            level=3,
            kind="fact",
            content=PRIVATE,
            subjects=(EntityRef("npc", "guard_selma"),),
            audience=(seat,),
            known_by=("guard_selma",),
        )
        memory.remember(
            self.scene,
            "shared",
            level=3,
            kind="fact",
            content=SHARED,
            subjects=(EntityRef("npc", "guard_selma"),),
            audience=("onur", seat),
            known_by=("guard_selma",),
        )
        memory.relationship(self.scene, "rel", "guard_selma", seat, "trust", TRUST, audience=("onur", seat))
        source = self.store.post_table_message(self.scene, seat, "save", "Selma'yı sudan çekiyorum.")
        self.saved = self.store.characters.record(
            self.scene,
            kind="kurtarma",
            actor_seats=(seat,),
            summary="Ysra Selma'yı sudan çekti.",
            source=f"message:{source['id']}",
            witnesses=("npc:guard_selma", "player:onur"),
            target_ref="npc:guard_selma",
        )

    def seen(self, viewers):
        return {
            r.content
            for r in self.store.memory.retrieve(
                self.scene, "Selma mühür kapak güven", viewers=viewers, speakers=("guard_selma",)
            )
        }

    def leave_and_replace(self):
        self.client.post("/api/leave", headers=self.room.headers(self.seat)).raise_for_status()
        newcomer, _ = self.room.seat()
        self.assertEqual(newcomer, self.seat)

    def test_before_leaving_the_chair_holder_has_it_all(self):
        self.assertEqual(self.seen((self.seat,)), {PRIVATE, SHARED, TRUST})
        self.assertTrue(self.store.memory.relationship_states(self.scene, self.seat, (self.seat,)))

    def test_newcomer_inherits_nothing_from_the_departed_character(self):
        self.leave_and_replace()
        seat = self.seat
        # Can sees neither Ali's private memory nor what Ali saw with Onur.
        self.assertEqual(self.seen((seat,)), set())
        self.assertEqual(self.seen((seat, "onur")), set())
        self.assertEqual(self.store.memory.relationship_states(self.scene, seat, (seat,)), {})
        # Selma's memory of the rescue is about the departed character now.
        decision = next(d for d in self.store.characters.ledger(self.scene, "dm") if d["id"] == self.saved)
        self.assertEqual(decision["actors"], [seat + ".r1"])
        self.assertNotIn(seat, decision["actors"])

    def test_the_others_who_were_there_still_remember(self):
        self.leave_and_replace()
        self.assertEqual(self.seen(("onur",)), {SHARED, TRUST})
        recall = self.store.characters.npc_recall(self.scene._replace(session_id="s2"), "guard_selma", ("onur",))
        self.assertIn(self.saved, [d["id"] for d in recall])
        dm = {r.content for r in self.store.memory.retrieve(self.scene, "Selma mühür kapak", local_dm=True)}
        self.assertTrue({PRIVATE, SHARED} <= dm)

    def test_a_second_departure_gets_its_own_retired_id(self):
        self.leave_and_replace()
        self.assertEqual(self.store.characters.retire_seat(self.scene, self.seat), self.seat + ".r2")

    def test_reconnecting_is_not_leaving(self):
        # A dropped connection keeps the chair: nothing is retired.
        self.room.view(self.seat)
        self.assertEqual(self.seen((self.seat,)), {PRIVATE, SHARED, TRUST})
        with self.store._transaction() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM character_retirements").fetchone())


if __name__ == "__main__":
    unittest.main()


class RetiredSheetTests(unittest.TestCase):
    """After play the sheet stays in the story, but under the departed character."""

    def test_newcomer_after_play_creates_their_own_character(self):
        from tests.test_lobby import ORIGIN, SheetStepTests

        helper = SheetStepTests("test_seat_shows_character_name_after_the_sheet")
        helper.addCleanup = self.addCleanup
        helper.setUp()
        room, seat, client = helper.room, helper.seat, helper.client
        client.post("/", headers=ORIGIN, data=helper.form, follow_redirects=False)
        for who in ("onur", seat):
            room.post(who, "/api/lobby/ready", {"ready": True}).raise_for_status()
        room.post("onur", "/api/lobby/start").raise_for_status()
        self.assertEqual(next(s for s in room.view(seat)["lobby"]["seats"] if s["you"])["name"], "Ysra")
        client.post("/api/leave", headers=room.headers(seat)).raise_for_status()
        newcomer, _ = room.seat()
        self.assertEqual(newcomer, seat)
        view = room.view(newcomer)
        self.assertIsNotNone(view["scenes"][0]["rules"]["creator"], "newcomer may create a character")
        self.assertNotIn("Ysra", [member["name"] for member in view["scenes"][0]["rules"]["party"]])
        store = GameStore(room.path)
        with store._transaction() as db:
            players = {row["player"] for row in db.execute("SELECT player FROM rules_characters")}
        self.assertIn(seat + ".r1", players)


class RetiredNamesAndFightTests(unittest.TestCase):
    """LB30: the DM context names a departed character; a fight lets them go."""

    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from room_app import create_app, scene_for

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fight.sqlite"
        self.scene = scene_for("alley")
        self.store = GameStore(self.path, roll_d20=lambda: 10, roll_die=lambda sides: 1)
        self.app = create_app(self.store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)

    def test_dm_context_shows_the_departed_by_name(self):
        from fastapi.testclient import TestClient

        with TestClient(self.app, base_url="http://localhost") as client:
            client.post("/api/join", json={"code": "lead"}).raise_for_status()
        source = self.store.post_table_message(self.scene, "guest", "save", "Selma'yı sudan çekiyorum.")
        saved = self.store.characters.record(
            self.scene,
            kind="kurtarma",
            actor_seats=("guest",),
            summary="Selma'yı sudan çekti.",
            source=f"message:{source['id']}",
            witnesses=("npc:guard_selma",),
            target_ref="npc:guard_selma",
        )
        alias = self.store.characters.retire_seat(self.scene, "guest", name="Ysra")
        later = self.scene._replace(session_id="s2")
        context = self.store.characters.dm_context(later, "onur", ("onur",), npcs=("guard_selma",))
        remembered = next(d for d in context["npc_remembers"]["guard_selma"] if d["id"] == saved)
        self.assertEqual(remembered["actors"], ["Ysra (masadan ayrıldı)"])
        self.assertNotIn(alias, json.dumps(context, ensure_ascii=False))
        self.assertEqual(self.store.characters.retire_seat(self.scene, "guest"), "guest.r2")
        self.assertEqual(
            self.store.characters.retired_names(self.scene)["guest.r2"], "Bir yol arkadaşı (masadan ayrıldı)"
        )

    def test_departed_character_leaves_the_fight_and_the_newcomer_is_not_in_it(self):
        from fastapi.testclient import TestClient

        with TestClient(self.app, base_url="http://localhost") as client:
            for code in ("lead", "side"):
                client.post("/api/join", json={"code": code}).raise_for_status()
        self.store.rules.start(self.scene, "start", 5)
        with self.store._transaction() as db:
            before = self.store.rules._load(db, self.scene)
        self.assertIn("guest", before["order"])
        self.store.rules.retire_character(self.scene, "guest", "guest.r1", name="Ysra")
        with self.store._transaction() as db:
            fight = self.store.rules._load(db, self.scene)
            players = {row["player"] for row in db.execute("SELECT player FROM rules_characters")}
        self.assertNotIn("guest", fight["order"])
        self.assertNotIn("guest", fight["position"])
        self.assertIn("guest.r1", players)
        self.assertNotIn("guest", players, "the next holder's sheet is not written by the fight")
        self.assertIn(self.store.rules._current(fight), fight["order"])
        with self.store._transaction() as db:
            said = [row["text"] for row in db.execute("SELECT text FROM table_messages WHERE author='dm'")]
        self.assertIn("Ysra savaştan çekildi.", " ".join(said))
        # The enemy never targets the empty chair.
