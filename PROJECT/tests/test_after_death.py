"""Ölümden sonrası: ölü konuşamaz, oyuncu masadan kalkmadan yeni karakterle sürdürür; baygın kalan ayılır."""

import json
import unittest

from dm_turn import build_turn
from rules_room import SHEETS
from test_story_after import Table
from tests.test_lobby import Room
from tests.test_srd52 import form

from game_store import GameStore, Scene

NAME = "Kaan"


def sheet_of(store, scene, seat):
    with store._transaction() as db:
        return store.rules._party(db, scene)[seat]


def change(store, scene, seat, **fields):
    with store._transaction(write=True) as db:
        pc = store.rules._party(db, scene)[seat] | fields
        db.execute(
            "INSERT INTO rules_characters VALUES (?,?,?,?) "
            "ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data",
            (scene.world_id, scene.campaign_id, seat, json.dumps(pc)),
        )


class NextCharacterTests(unittest.TestCase):
    def setUp(self):
        self.room = Room(self, die=lambda sides: sides)
        self.seat, _ = self.room.seat()
        self.store = GameStore(self.room.path)
        room = self.room.state["local_room"]["id"]
        self.scene = Scene("vaelthar", "masa-" + room, "karanlik-gecit", "alley")
        for seat in ("onur", self.seat):
            self.store.rules.create_character(self.scene, seat, form(name=NAME if seat == "onur" else "Ece"))
        self.room.post("onur", "/api/lobby/private", {"lines": "Örümcek yok."}).raise_for_status()
        self.room.post("onur", "/api/lobby/character", {"hook": "Kardeşini arıyor."}).raise_for_status()
        with self.store._transaction(write=True) as db:
            db.execute("UPDATE table_lobby_phase SET phase='playing'")

    def next(self, seat="onur"):
        return self.room.post(seat, "/api/lobby/next-character")

    def say(self, text, seat="onur", key="s1", **extra):
        reply = self.room.post(seat, "/api/scenes/alley/table", {"request_key": key, "text": text, **extra})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_only_the_dead_move_on(self):
        self.assertEqual(self.next().status_code, 409)
        self.assertEqual(sheet_of(self.store, self.scene, "onur")["build"]["name"], NAME)

    def test_dead_cannot_act_in_the_story_but_can_talk_off_table(self):
        change(self.store, self.scene, "onur", hp=0, dead=True)
        before = len(self.store.table_messages(self.scene, "onur"))
        said = self.say("Kapıyı açıyorum.")
        self.assertEqual(said["kind"], "ignored")
        self.assertIn("öldü", said["message"])
        self.assertEqual(len(self.store.table_messages(self.scene, "onur")), before)
        self.assertTrue(self.say("Yazık oldu.", key="s2", channel="table")["outside"])
        for path in ("attack", "rules/check"):
            self.assertEqual(self.room.post("onur", f"/api/scenes/alley/{path}", {"request_key": "z"}).status_code, 409)

    def test_the_host_starts_over_without_leaving_the_chair(self):
        change(self.store, self.scene, "onur", hp=0, dead=True)
        self.next().raise_for_status()
        view = self.room.view("onur")
        rules = next(scene for scene in view["scenes"] if scene["id"] == "alley")["rules"]
        self.assertIsNotNone(rules["creator"])
        self.assertFalse(next(m for m in rules["party"] if m["id"] == "onur")["dead"])
        self.assertEqual(view["lobby"]["mine"]["lines"], "Örümcek yok.")
        self.assertIsNone(view["lobby"]["mine"]["character"])
        self.store.rules.create_character(self.scene, "onur", form(name="Toprak"))
        self.assertEqual(self.store.rules.fallen(self.scene), {"onur.r1": NAME})
        turn = build_turn(self.store, self.scene, "onur", "Merhaba.")
        self.assertIn(NAME, turn.player_character["predecessor"])
        self.assertNotIn("predecessor", build_turn(self.store, self.scene, self.seat, "Selam.").player_character)
        self.assertEqual(self.next().status_code, 409)


def test_a_fallen_fighter_comes_round_when_the_fight_ends(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    change(table.store, table.scene, "guest", hp=0, stable=True, prone=True, failures=2)
    said = table.fight()
    assert "güçlükle kendine geldi" in said
    pc = sheet_of(table.store, table.scene, "guest")
    assert (pc["hp"], pc["stable"], pc["prone"], pc["failures"], pc["dead"]) == (1, False, False, 0, False)


def test_the_dead_do_not_come_round(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    change(table.store, table.scene, "guest", hp=0, dead=True)
    table.fight()
    assert sheet_of(table.store, table.scene, "guest")["dead"]


def test_the_dm_knows_who_is_down(tmp_path):
    table = Table(tmp_path)
    table.store.rules.create_character(table.scene, "onur", form(name=NAME))
    assert "condition" not in build_turn(table.store, table.scene, "onur", "Bakıyorum.").player_character
    change(table.store, table.scene, "onur", hp=0)
    assert "baygın" in build_turn(table.store, table.scene, "onur", "Bakıyorum.").player_character["condition"]


def test_a_rest_between_sessions_gives_spell_slots_back(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    change(table.store, table.scene, "guest", hp=1, slots=0, prone=True, failures=1)
    table.store.rules.rest_alone(table.scene, "guest")
    pc = sheet_of(table.store, table.scene, "guest")
    assert (pc["hp"], pc["slots"], pc["prone"], pc["failures"]) == (pc["max_hp"], SHEETS["guest"]["slots"], False, 0)
    change(table.store, table.scene, "guest", hp=0, dead=True)
    table.store.rules.rest_alone(table.scene, "guest")
    assert sheet_of(table.store, table.scene, "guest")["hp"] == 0


def test_the_skull_is_served_to_the_portrait(tmp_path):
    reply = Table(tmp_path).players["onur"].get("/skull.svg")
    assert reply.headers["content-type"].startswith("image/svg+xml") and reply.text.endswith("</svg>")
