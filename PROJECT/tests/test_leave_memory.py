"""LB29: memory belongs to the character, not to the chair.

Ali sits in the "guest" chair as Ysra, saves Selma, and leaves. Can takes the chair
with the room code. Selma must remember Ysra, and must never treat Can's character
as the one who saved her. A dropped connection is not a leave: Ali coming back is
still Ysra and keeps everything."""
import json
import unittest

from game_store import GameStore, Scene
from memory_store import EntityRef
from tests.test_lobby import Room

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
            db.execute("INSERT OR IGNORE INTO scenes(scope, visible_to) VALUES (?, ?)",
                       (json.dumps(self.scene), json.dumps(["onur", self.seat])))
        memory, seat = self.store.memory, self.seat
        memory.remember(self.scene, "private", level=3, kind="fact", content=PRIVATE,
                        subjects=(EntityRef("npc", "guard_selma"),), audience=(seat,), known_by=("guard_selma",))
        memory.remember(self.scene, "shared", level=3, kind="fact", content=SHARED,
                        subjects=(EntityRef("npc", "guard_selma"),), audience=("onur", seat),
                        known_by=("guard_selma",))
        memory.relationship(self.scene, "rel", "guard_selma", seat, "trust", TRUST,
                            audience=("onur", seat))
        source = self.store.post_table_message(self.scene, seat, "save", "Selma'yı sudan çekiyorum.")
        self.saved = self.store.characters.record(
            self.scene, kind="kurtarma", actor_seats=(seat,), summary="Ysra Selma'yı sudan çekti.",
            source=f"message:{source['id']}", witnesses=("npc:guard_selma", "player:onur"),
            target_ref="npc:guard_selma")

    def seen(self, viewers):
        return {r.content for r in self.store.memory.retrieve(
            self.scene, "Selma mühür kapak güven", viewers=viewers, speakers=("guard_selma",))}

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
