"""Dövüş yalnız konuşarak baştan sona oynanır: istek diliyle söylenen hamle, ölüm zarı, durum sorusu, yenilgi. DM sahte."""

import json
import random
from pathlib import Path

import pytest
from combat_intent import busy_move, combat_order, offers_mercy, status_asked
from player_intent import scene_entities
from rules_room import FRESH
from test_busy_turns import RIVAL, foe, lucan  # noqa: F401
from test_story_after import Table

ENTITIES = scene_entities("alley", False)
ALONE = {"potion", "shove", "second_wind", "action_surge"}
SAID = json.loads((Path(__file__).parent / "data" / "dovus_sozleri.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("order", "text"), [(order, text) for order, texts in SAID.items() for text in texts])
def test_natural_words_become_the_move(order, text):
    known = ALONE | ({"help"} if order == "help" else set())
    assert (combat_order(text, ENTITIES, "opponent_bandit", known) or "none") == order


@pytest.mark.parametrize("text", ["Bütün gücümle kılıcımı indiriyorum!", "Yeter artık, saldırıyorum!"])
def test_a_blow_is_never_heard_as_mercy(text):
    assert not offers_mercy(text, ENTITIES)
    assert combat_order(text, ENTITIES, "opponent_bandit", ALONE) == "attack"


def test_lowering_the_blade_still_ends_it():
    assert offers_mercy("Kılıcımı indiriyorum.", ENTITIES)


def test_a_suggestion_to_a_friend_is_not_a_move():
    beside = ALONE | {"help"}
    for text in ("Kaçalım!", "Saldıralım", "Vur ona!"):
        assert combat_order(text, ENTITIES, "opponent_bandit", beside) is None
        assert not busy_move(text, ENTITIES)


@pytest.mark.parametrize(
    ("text", "asked"),
    [
        ("Ne yapabilirim?", "moves"),
        ("Canım ne kadar kaldı", "health"),
        ("Sıra kimde?", "turn"),
        ("Haydut ne durumda?", "foe"),
        ("Selma ne yapıyor?", None),
        ("Hayduda saldırıyorum", None),
    ],
)
def test_state_questions(text, asked):
    assert status_asked(text, "Haydut") == asked


def rules(table, seat="onur"):
    return table.view(seat)["rules"]


def drop(table, hp=0):
    engine = table.store.rules
    with table.store._transaction(write=True) as db:
        fight, party = engine._load(db, table.scene), engine._party(db, table.scene)
        fight["index"], fight["death_roll"] = fight["order"].index("onur"), False
        fight["declared"] = {}
        party["onur"]["hp"] = hp
        engine._save(db, table.scene, fight, party)


@pytest.fixture
def fight(tmp_path):
    table = Table(tmp_path, dm=lambda turn: "Yağmur taşlara vuruyor.")
    table.die = 2
    table.say("Hayduda saldırıyorum!")
    return table


def test_again_repeats_the_last_blow(fight):
    fight.post("/rules/strike", {}).raise_for_status()
    assert fight.say("Bir daha!")["roll_note"] == "Zarını at." and rules(fight)["strike"]


def test_the_fallen_player_goes_on_with_one_die(fight):
    drop(fight)
    now = rules(fight)
    assert (now["dying"], now["strike"], now["strike_with"], now["death_saves"]) == (True, True, "Ölüm zarı", [0, 0])
    calls = now["strike_calls"]
    asked = len(fight.turns)
    assert "Ölüm zarını at" in fight.say("Ayağa kalkmaya çalışıyorum.")["roll_note"]
    assert rules(fight)["strike_calls"] > calls and len(fight.turns) == asked
    fight.next = [12]
    result = fight.post("/rules/strike", {}).json()
    assert result["success"] and result["roll"]["die"] == 12 and "İlk başarı" in result["text"]
    assert len(fight.turns) == asked  # model beklenmez
    now = rules(fight)
    assert now["dying"] and now["round"] == 2 and now["death_saves"] == [1, 0]  # sıra kendiliğinden döndü
    fight.next = [20]
    fight.post("/rules/strike", {}).raise_for_status()
    now = rules(fight)
    assert (now["own_hp"], now["turn"], now["dying"], now["acted"]) == (1, "onur", False, False)


def test_a_lost_first_fight_says_so_and_can_be_tried_again(fight):
    drop(fight)
    for _ in range(3):
        fight.next = [15]
        text = fight.post("/rules/strike", {}).json()["text"]
    now = rules(fight)
    assert not now["combat"] and now["retreated"] and "kaybettiniz ama yaşıyorsunuz" in text
    fight.say("Hayduda saldırıyorum!")
    assert rules(fight)["combat"]


def test_questions_are_answered_without_the_model_or_the_turn(fight):
    before = rules(fight)
    asked = len(fight.turns)
    for text, answer in (
        ("Canım ne kadar?", "Canın"),
        ("Haydut ne durumda?", "yara almadı"),
        ("Ne yapabilirim?", "aklına geleni söyle"),
        ("Sıra kimde?", "Sıra sende"),
    ):
        fight.say(text)
        assert answer in fight.heard()[-1]
    assert len(fight.turns) == asked and rules(fight)["round"] == before["round"] and rules(fight)["strike"]


def test_a_fresh_group_meets_a_rival_who_stops_holding_back(lucan):  # noqa: F811
    store, _ = lucan
    half = foe(store)["checkpoint_hp"] // 2
    for health, angry in ((1.0, True), (FRESH / 2, False)):
        with store._transaction(write=True) as db:
            fight, party = store.rules._load(db, RIVAL), store.rules._party(db, RIVAL)
            fight.update(action=False, braced=None, fury=False, index=fight["order"].index("onur"), enemy_prone=False)
            for pc in party.values():
                pc["hp"] = max(1, int(pc["max_hp"] * health))
            store.rules._save(db, RIVAL, fight, party)
        foe(store, hp=half + 1)
        store.rules.act(RIVAL, "onur", f"a{health}", "attack")
        with store._transaction() as db:
            assert bool(store.rules._load(db, RIVAL).get("fury")) is angry


@pytest.mark.parametrize("seats", [("onur",), ("onur", "guest")])
@pytest.mark.parametrize("seed", range(3))
def test_a_fight_played_by_voice_never_stalls(tmp_path, seats, seed):
    dice = random.Random(seed)
    table = Table(
        tmp_path, seats=seats, dm=lambda turn: f"Yağmur taşlara vuruyor. {'Çan inliyor. ' * dice.randint(1, 4)}"
    )
    table.store.rules.d20 = lambda: dice.randint(1, 20)
    table.store.rules.die = lambda sides: dice.randint(1, sides)
    pool = [*SAID["attack"], *SAID["dodge"], *SAID["potion"], "Haydudun gözüne kum atıyorum.", "Ne yapabilirim?"]
    table.say("Hayduda saldırıyorum!")
    for _ in range(150):
        now = rules(table)
        if not now["combat"]:
            return
        seat = now["turn"]
        own = rules(table, seat)
        if own["strike"] or own["check"]:
            table.post("/rules/strike" if own["strike"] else "/rules/check", {}, seat).raise_for_status()
            continue
        said = dice.choice(pool)
        lines = len(table.view(seat)["messages"])
        reply = table.say(said, seat)
        spoke = any(line["author"] == "dm" for line in table.view(seat)["messages"][lines:])
        assert reply.get("roll_note") or spoke, said
    raise AssertionError("dövüş bitmedi")
