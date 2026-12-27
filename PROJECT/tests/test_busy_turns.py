"""Dövüşte dövüş dışı hamle sırayı harcar, rakip karşılık verir; söz ve hareket bedavadır. DM sahte."""

import json

import pytest
from combat_intent import busy_move
from dm_turn import Decision
from fastapi.testclient import TestClient
from player_intent import scene_entities
from rules_room import RIVAL_HP

from game_store import GameStore, Scene
from room_app import create_app, scene_for

BASE = "/api/scenes/alley"
ENTITIES = scene_entities("alley", False)


@pytest.mark.parametrize(
    ("text", "busy"),
    [
        ("Masayı devirip arkasına saklanıyorum.", True),
        ("Haydudun gözüne kum atıyorum.", True),
        ("Kapıyı kilitliyorum.", True),
        ("Halatı kestim.", True),
        ("Kılıcımı çekiyorum.", False),
        ("Etrafa bakıyorum.", False),
        ("Hayduda doğru koşuyorum.", False),
        ("Hayduda bağırıyorum: teslim ol!", False),
        ("Çok korkuyorum.", False),
        ("Kapıyı kapatmıyorum.", False),
        ("Seni öldürmeyeceğim.", False),
        ("Kapıyı kilitlesem mi?", False),
        ("Birazdan kapıyı kilitleyeceğim.", False),
        ("Selma, arkana bak!", False),
    ],
)
def test_what_fills_a_turn(text, busy):
    assert busy_move(text, ENTITIES) is busy


class Table:
    def __init__(self, path, answer=None, d20=15):
        self.dice = {"d20": d20}
        self.asked = []

        def decide(turn):
            self.asked.append(turn)
            return answer(turn) if answer else Decision("Toz kalkıyor, meşalenin ışığı titriyor.")

        self.store = GameStore(path / "g.sqlite", roll_die=lambda sides: 1, roll_d20=lambda: self.dice["d20"])
        app = create_app(self.store, {"onur": "a", "guest": "b"}, decide=decide, adventure=True)
        self.host = TestClient(app, base_url="http://localhost")
        self.host.post("/api/join", json={"code": "a"}).raise_for_status()
        self.friend = TestClient(app, base_url="http://localhost")
        self.friend.post("/api/join", json={"code": "b"}).raise_for_status()
        self.count = 0
        self.say("Hayduda saldırıyorum!")
        self.scene = scene_for("alley")
        while self.rules()["turn"] != "onur":
            self.store.rules.act(self.scene, self.rules()["turn"], f"p{self.count}", "end")
            self.count += 1

    def say(self, text):
        self.count += 1
        reply = self.host.post(BASE + "/table", json={"request_key": f"k{self.count}", "text": text})
        reply.raise_for_status()
        return reply.json()

    def view(self):
        return self.host.get("/api/state").json()["scenes"][0]

    def rules(self):
        return self.view()["rules"]


def test_a_plain_deed_passes_the_turn(tmp_path):
    table = Table(tmp_path)
    note = table.say("Kapıyı kilitliyorum.")["roll_note"]
    assert len(table.asked) == 1 and note.startswith("Hamlen sıranı aldı.")
    assert table.rules()["turn"] == "guest"


def test_the_foe_answers_a_plain_deed(tmp_path):
    table = Table(tmp_path)
    with table.store._transaction(write=True) as db:
        fight = table.store.rules._load(db, table.scene)
        fight.update(order=["onur", "enemy", "guest"], index=0, action=False)
        table.store.rules._save(db, table.scene, fight, table.store.rules._party(db, table.scene))
    before = len(table.view()["messages"])
    table.say("Kapıyı kilitliyorum.")
    lines = [line["text"] for line in table.view()["messages"][before:] if line["author"] == "dm"]
    assert len(lines) == 2 and lines[0].startswith("Toz kalkıyor")


def test_talking_costs_nothing(tmp_path):
    table = Table(tmp_path)
    table.say("Haydut, seninle konuşmak istiyorum, dur!")
    table.say("Etrafa bakıyorum.")
    assert table.rules()["turn"] == "onur"


def test_a_deed_out_of_turn_waits_and_spares_the_model(tmp_path):
    table = Table(tmp_path)
    table.store.rules.act(table.scene, "onur", "e", "end")
    assert table.rules()["turn"] == "guest"
    note = table.say("Kapıyı kilitliyorum.")["roll_note"]
    assert "kendi sıranda" in note and not table.asked


def test_a_won_check_opens_the_foe_and_passes_the_turn(tmp_path):
    def answer(turn):
        return Decision("Avucun kumla dolu.", check=None if turn.resolved_check else ("sleight_of_hand", "easy"))

    table = Table(tmp_path, answer)
    table.say("Haydudun gözüne kum atıyorum.")
    assert table.rules()["check"] and table.rules()["turn"] == "onur"  # zar atılmadan sıra geçmez
    result = table.host.post(BASE + "/rules/check", json={"request_key": "c"}).json()
    assert result["success"] and "reply" not in result
    with table.store._transaction() as db:
        fight = table.store.rules._load(db, table.scene)
    assert fight["edge"].get("any") and table.rules()["turn"] == "guest"
    said = [line["text"] for line in table.view()["messages"]]
    assert any("savunmasında açık" in line for line in said)
    dice = iter([2, 18])  # arkadaşın vuruşu Advantage alır
    table.store.rules.d20 = lambda: next(dice, 2)
    assert table.store.rules.act(table.scene, "guest", "a", "attack")["success"]


def test_medicine_steadies_a_fallen_friend(tmp_path):
    table = Table(tmp_path)
    rules = table.store.rules
    with table.store._transaction(write=True) as db:
        party = rules._party(db, table.scene)
        party["guest"].update(hp=0, failures=2)
        rules._save(db, table.scene, rules._load(db, table.scene), party)
    rules.offer_auto(table.scene, "onur", "medicine", "m", dc=10, origin="dm")
    rules.resolve_check(table.scene, "onur", "r")
    with table.store._transaction() as db:
        assert rules._party(db, table.scene)["guest"]["stable"]


RIVAL = Scene("vaelthar", "rakip", "karanlik-gecit", "alley")


@pytest.fixture
def lucan(tmp_path):
    from player_intent import local_stats

    dice = {"d20": 19, "die": 8}
    store = GameStore(
        tmp_path / "l.sqlite", roll_d20=lambda: dice["d20"], roll_die=lambda sides: min(sides, dice["die"])
    )
    store.create_scene(
        RIVAL, visible_to=("onur", "guest"), active_player="onur", hp=8, armor_class=12, attack_modifier=2,
        damage_on_hit=3,
    )  # fmt: skip
    store.register_combat_targets(RIVAL, {"worker_lucan": local_stats("worker_lucan")})
    store.rules.start(RIVAL, "b", 5, foe="worker_lucan")
    return store, dice


def foe(store, **values):
    with store._transaction(write=True) as db:
        if values:
            db.execute("UPDATE combat_targets SET hp=? WHERE target_id='worker_lucan'", (values["hp"],))
        return dict(store.rules._enemy(db, RIVAL, "worker_lucan"))


def test_the_rival_stops_the_blow_that_would_halve_him_once(lucan):
    store, dice = lucan
    top = foe(store)["checkpoint_hp"]
    assert top == 2 * RIVAL_HP
    foe(store, hp=top // 2 + 1)
    seat = store.rules.projection(RIVAL, "onur")["turn"]
    text = store.rules.act(RIVAL, seat, "a", "attack")["facts"]
    assert foe(store)["hp"] == top // 2 and "düşmedi" in text
    dice["d20"] = 2  # rakibin karşılığı ıskalar
    store.rules.act(RIVAL, seat, "e", "end")
    dice["d20"] = 19
    seat = store.rules.projection(RIVAL, "onur")["turn"]
    store.rules.act(RIVAL, seat, "a2", "attack")
    assert foe(store)["hp"] < top // 2  # ikinci kez durduramaz


def test_a_party_that_flees_and_rests_finds_a_rested_rival(lucan):
    store, dice = lucan
    top = foe(store)["checkpoint_hp"]
    seat = store.rules.projection(RIVAL, "onur")["turn"]
    store.rules.act(RIVAL, seat, "a", "attack")
    store.rules.act(RIVAL, seat, "e", "end")
    dice["d20"] = 2
    with store._transaction(write=True) as db:  # rakibin ilk darbesi kimseyi düşürmüş olmasın
        party = store.rules._party(db, RIVAL)
        for pc in party.values():
            pc.update(hp=pc["max_hp"], prone=False, dead=False)
        store.rules._save(db, RIVAL, store.rules._load(db, RIVAL), party)
    for index in range(2):
        store.rules.act(RIVAL, store.rules.projection(RIVAL, "onur")["turn"], f"r{index}", "retreat")
    with store._transaction() as db:
        assert json.loads(json.dumps(store.rules._load(db, RIVAL)))["retreated"]
    assert foe(store)["hp"] < top
    store.rules.long_rest(RIVAL, "z")
    assert foe(store)["hp"] == top
