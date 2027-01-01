"""Aksiyon tuşları: her tuşun sözü, söylenince aynı hamleyi yapar ve görünen hiçbir tuş reddedilmez. DM sahte."""

import json
import sqlite3

import class_powers
import moves
import pytest
from combat_intent import combat_order, healed, hits_and_leaves, strikes_a_pose
from dm_turn import Decision
from player_intent import scene_entities
from roll_intent import detect, only_roll
from srd52 import CLASSES, SKILLS
from test_levels import KIT
from test_roll_intent import BASE, say
from test_roll_intent import table as roll_table  # noqa: F401
from test_srd52 import form
from test_story_after import Table

ENTITIES = scene_entities("alley", False)
FOE = "opponent_bandit"
COMMON = {
    "potion",
    "shove",
    "help",
    "stand",
    "disengage",
    "fire_bolt",
    "eldritch_blast",
    "cure_wounds",
    "breath_weapon",
}


def known(move):
    who = class_powers.POWERS.get(move, {}).get("who", ("",))
    return [COMMON | {key for key, power in class_powers.POWERS.items() if klass in power["who"]} for klass in who]


@pytest.mark.parametrize(
    "move", [key for key in (*moves.LABELS, *class_powers.POWERS) if key not in ("move", "death_save")]
)
def test_a_key_says_what_it_does(move):
    does = "attack" if move == "hit_run" else move
    for powers in known(move):
        assert combat_order(moves.said(move), ENTITIES, FOE, powers) == does
        if move in moves.AIDED:
            said = f"Kaya Demir için {moves.said(move)}"
            assert combat_order(said, ENTITIES, FOE, powers) == does
            assert healed(said, {"guest": "Kaya Demir", "p3": "Ada"}) == ("guest", True)
    assert hits_and_leaves(moves.said(move)) is (move == "hit_run")


def test_every_skill_has_a_key_that_asks_only_for_its_die():
    keys = moves.rolls(dict.fromkeys(SKILLS, 0), set(), facing=True)
    assert {key["id"] for key in keys} == set(SKILLS)
    for key in keys:
        wanted = detect(key["say"])
        assert wanted.explicit and wanted.key == key["id"] and only_roll(key["say"])
    assert not only_roll("Selma'ya bakıyorum, Insight zarı atıyorum")
    assert not only_roll("Perception zarı nedir")
    assert not {"insight", "persuasion"} & {k["id"] for k in moves.rolls(dict.fromkeys(SKILLS, 0), set(), facing=False)}


@pytest.mark.parametrize(
    ("text", "pose", "order"),
    [
        ("Battle stance alıyorum", True, None),
        ("Dövüş duruşu alıyorum", True, None),
        ("Savunma duruşu alıyorum", False, "dodge"),
        ("Battle stance alıp saldırıyorum", False, "attack"),
        ("Haydudun duruşuna bakıyorum", False, None),
        ("Battle stance ne işe yarar?", False, None),
    ],
)
def test_battle_stance_costs_nothing_and_guarding_is_dodge(text, pose, order):
    assert strikes_a_pose(text) is pose
    assert combat_order(text, ENTITIES, FOE, COMMON) == order


def seated(tmp_path, archetype, level, seats=("onur", "guest")):
    """İki kişilik dövüş: sıra onur'da, ikisi de yaralı, rakip dibinde ve düşmeyecek kadar canlı."""
    table = Table(tmp_path, dm=lambda turn: "Yağmur taşlara vuruyor.", seats=seats)
    rules, scene = table.store.rules, table.scene
    count, options = CLASSES[archetype]["skills"]
    free = [skill for skill in options if skill not in ("athletics", "intimidation")][:count]
    picks = {f"class_skill_{index}": skill for index, skill in enumerate(free, 1)}
    rules.create_character(scene, "onur", form(archetype=archetype, equipment=KIT[archetype]) | picks)
    with table.store._transaction(write=True) as db:
        rules.advance_party(db, scene, level)
    table.die = 2
    table.say("Hayduda saldırıyorum!")
    with table.store._transaction(write=True) as db:
        db.execute("UPDATE scenes SET hp=400, checkpoint_hp=400")
        fight, party = rules._load(db, scene), rules._party(db, scene)
        fight.update(index=fight["order"].index("onur"), declared={}, action=False, bonus=False, distance=30)
        fight["position"] = {seat: 0 for seat in fight["position"]} | {"enemy": 5}
        for seat in seats:
            party[seat]["hp"] = max(1, party[seat]["max_hp"] // 3)
            party[seat]["potion"] = 1
        rules._save(db, scene, fight, party)
    return table


def rules_of(table):
    return table.view()["rules"]


def snapshot(table):
    with table.store._transaction() as db:
        return json.dumps(table.store.rules._load(db, table.scene)), json.dumps(
            table.store.rules._party(db, table.scene)
        )


@pytest.mark.parametrize("level", [1, 4])
@pytest.mark.parametrize("archetype", sorted(CLASSES))
def test_no_visible_key_is_ever_refused(tmp_path, archetype, level):
    table = seated(tmp_path, archetype, level)
    keep = sqlite3.connect(":memory:")
    path = str(tmp_path / "game.sqlite")
    with sqlite3.connect(path) as db:
        db.backup(keep)
    tiles = rules_of(table)["moves"]
    assert {"attack", "dodge", "shove", "help", "potion", "retreat", "end"} <= {tile["id"] for tile in tiles}
    for tile in tiles:
        for said in [one["say"] for one in tile.get("to", ())] or [tile["say"]]:
            if said is None:
                continue
            with sqlite3.connect(path) as db:
                keep.backup(db)
            before, asked = snapshot(table), len(table.turns)
            note = table.say(said).get("roll_note")
            now = rules_of(table)
            assert note in (None, "Zarını at."), (said, note)
            assert snapshot(table) != before, said
            # DM yalnız biten hamlenin sonucunu anlatır; tuşun sözünü yorumlamaz.
            assert all(turn.resolved_action for turn in table.turns[asked:]), said
            if now["strike"]:
                assert now["moves"], said
                table.strike()


def test_spent_and_impossible_moves_leave_the_screen(tmp_path):
    table = seated(tmp_path, "barbarian", 1, seats=("onur",))
    shown = lambda: {tile["id"] for tile in rules_of(table)["moves"]}  # noqa: E731
    assert "rage" in shown() and "help" not in shown() and "stand" not in shown()
    table.say("Rage kullanıyorum.")
    assert not {"rage", "potion"} & shown() and "attack" in shown()
    table.say("Sıramı bitiriyorum.")
    assert "rage" not in shown()


def test_standing_up_by_voice_really_stands(tmp_path):
    table = seated(tmp_path, "fighter", 1, seats=("onur",))
    with table.store._transaction(write=True) as db:
        fight, party = table.store.rules._load(db, table.scene), table.store.rules._party(db, table.scene)
        party["onur"]["prone"] = True
        table.store.rules._save(db, table.scene, fight, party)
    assert "retreat" not in {tile["id"] for tile in rules_of(table)["moves"]}
    table.say("Ayağa kalkıyorum.")
    now = rules_of(table)
    assert not now["prone"] and now["turn"] == "onur" and not now["acted"]


def test_hit_and_run_leaves_after_the_blow(tmp_path):
    table = seated(tmp_path, "rogue", 2)
    table.say("Vurup geri çekiliyorum.")
    hp = table.store.combat_status(table.scene, "onur")[FOE]
    table.strike()
    assert table.store.combat_status(table.scene, "onur")[FOE] < hp
    assert "onur" in rules_of(table)["withdrawn"]


def test_battle_stance_keeps_the_turn(tmp_path):
    table = seated(tmp_path, "fighter", 1, seats=("onur",))
    before = snapshot(table)
    assert "savunma duruşuna" in table.say("Battle stance alıyorum")["roll_note"]
    assert snapshot(table) == before


def keys(table):
    return {key["id"]: key for key in table.view()["rolls"]}


def test_the_perception_key_requires_a_goal_and_dm_approval(roll_table):  # noqa: F811
    host, _, _, _, lines, turns = roll_table

    def view():
        return next(scene for scene in host.get("/api/state").json()["scenes"] if scene["id"] == "alley")

    key = next(item for item in view()["rolls"] if item["id"] == "perception")
    assert say(host, "bare", key["say"])["kind"] == "ignored"
    assert not turns and not view()["rules"]["check"]
    lines.append(Decision("Dinlemek için duruyorsun.", check=("perception", "medium")))
    say(host, "ask", key["say"], roll_target="Kapı", roll_goal="arkadaki sesleri ayırt etmek")
    assert len(turns) == 1 and turns[0].roll_request.skill == "perception"
    now = view()
    assert now["rules"]["check"] and now["rules"]["check_label"].startswith("Perception")
    assert sum(part["value"] for part in now["rules"]["check_parts"]) == key["bonus"]
    assert now["rolls"] == []
    host.post(BASE + "/rules/check", json={"request_key": "roll"}).raise_for_status()
    assert len(turns) == 2  # sonucu DM anlatır
    after = {item["id"]: item for item in view()["rolls"]}
    assert after["perception"]["tired"] and not after["stealth"]["tired"]


def test_a_spoken_line_with_more_in_it_still_reaches_the_dm(tmp_path):
    table = Table(tmp_path, dm=lambda turn: "Yağmur taşlara vuruyor.")
    table.say("Selma'nın yüzüne bakıyorum, Insight zarı atıyorum")
    assert table.turns and table.view()["rules"]["check"]


def test_roll_keys_wait_for_the_turn_in_a_fight(tmp_path):
    table = seated(tmp_path, "fighter", 1)
    assert keys(table)
    assert table.view("guest")["rolls"] == [] and table.view("guest")["rules"]["moves"] == []
