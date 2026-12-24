"""Geri çekilme ve Opportunity Attack (SRD 5.2.1). Zarlar sabit, DM modeli yok."""

import json

import pytest

from game_store import GameStore, Scene

SCENE = Scene("vaelthar", "geri", "karanlik-gecit", "alley")


@pytest.fixture
def table(tmp_path):
    dice = {"d20": 15, "die": 2}
    store = GameStore(tmp_path / "g.sqlite", roll_d20=lambda: dice["d20"], roll_die=lambda sides: dice["die"])
    store.create_scene(
        SCENE, visible_to=("onur", "guest"), active_player="onur", hp=8, armor_class=12, attack_modifier=2,
        damage_on_hit=3,
    )  # fmt: skip
    store.rules.start(SCENE, "basla", 5)
    return store, dice


def fight(store):
    with store._transaction() as db:
        return store.rules._load(db, SCENE), store.rules._party(db, SCENE)


def change(store, party=None, **fields):
    with store._transaction(write=True) as db:
        state, members = store.rules._load(db, SCENE), store.rules._party(db, SCENE)
        for seat, values in (party or {}).items():
            members[seat].update(values)
        store.rules._save(db, SCENE, {**state, **fields}, members)


def turn(store):
    return store.rules.projection(SCENE, "onur")["turn"]


def test_walking_out_of_reach_costs_one_blow_a_round(table):
    store, _ = table
    seat = turn(store)
    before = fight(store)[1][seat]["hp"]
    text = store.rules.act(SCENE, seat, "m1", "move", feet=-5)["facts"]
    assert "fırsatı kullandı" in text and fight(store)[1][seat]["hp"] < before
    after = fight(store)[1][seat]["hp"]
    store.rules.act(SCENE, seat, "m2", "move", feet=5)
    store.rules.act(SCENE, seat, "m3", "move", feet=-5)  # tepki harcandı
    assert fight(store)[1][seat]["hp"] == after


def test_disengage_or_staying_close_provokes_nobody(table):
    store, _ = table
    seat = turn(store)
    before = fight(store)[1][seat]["hp"]
    store.rules.act(SCENE, seat, "m0", "move", feet=5)
    store.rules.act(SCENE, seat, "d", "disengage")
    store.rules.act(SCENE, seat, "m1", "move", feet=-10)
    assert fight(store)[1][seat]["hp"] == before
    with pytest.raises(ValueError):
        store.rules.act(SCENE, seat, "a", "attack")  # Disengage eylemdir


def test_the_fallen_mover_stays_where_they_fell(table):
    store, _ = table
    seat = turn(store)
    change(store, party={seat: {"hp": 1}})
    store.rules.act(SCENE, seat, "m1", "move", feet=-5)
    state, party = fight(store)
    assert party[seat]["hp"] == 0 and state["position"][seat] == 0
    store.rules.act(SCENE, seat, "e", "end")


def test_the_fight_ends_when_everybody_standing_has_fallen_back(table):
    store, dice = table
    dice["d20"] = 2
    first = turn(store)
    store.rules.act(SCENE, first, "r1", "retreat")
    second = turn(store)
    assert second not in {first, None}  # biri çekilince savaş sürer
    assert store.rules.projection(SCENE, first)["withdrawn"] == [first]
    text = store.rules.act(SCENE, second, "r2", "retreat")["facts"]
    state, _ = fight(store)
    assert state["ended"] and state["retreated"] and "peşlerinden gelmedi" in text
    # Kazanılmamış dövüş yeniden açılabilir.
    store.rules.start(SCENE, "yeniden", 5)
    assert store.rules.projection(SCENE, "onur")["combat"]


def test_a_fallen_friend_is_carried_out(table):
    store, _ = table
    seat = turn(store)
    other = {"onur": "guest", "guest": "onur"}[seat]
    change(store, party={other: {"hp": 0}})
    store.rules.act(SCENE, seat, "r", "retreat")
    state, party = fight(store)
    assert state["retreated"] and party[other]["hp"] and not party[other]["dead"]


def test_whoever_speaks_an_attack_is_back_in_the_fight(table):
    store, dice = table
    dice["d20"] = 2
    first = turn(store)
    store.rules.act(SCENE, first, "r1", "retreat")
    store.rules.declare(SCENE, first, "attack")
    assert json.loads(json.dumps(fight(store)[0]))["withdrawn"] == []
    store.rules.act(SCENE, turn(store), "e", "end")
    assert turn(store) == first
