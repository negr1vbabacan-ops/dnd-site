"""Level ilerlemesi: kapanan bölüm grubu güçlendirir, sonradan gelen karakter o level'da başlar."""

import json

import pytest
from chapter_book import load_journey
from class_powers import features
from srd52 import CLASSES, EQUIPMENT, LEVEL_CAP, at_level, build_character
from test_journey import CLOSING, close_first, settle_rival, solve
from test_srd52 import form
from test_story_after import Table

KIT = {value["class"]: key for key, value in EQUIPMENT.items()}


def sheet_of(archetype, level):
    klass = CLASSES[archetype]
    count, options = klass["skills"]
    taken = [skill for skill in options if skill not in ("athletics", "intimidation")][:count]
    picks = {f"class_skill_{index}": skill for index, skill in enumerate(taken, 1)}
    return at_level(build_character(form(archetype=archetype, equipment=KIT[archetype]) | picks), level)


@pytest.mark.parametrize("archetype", CLASSES)
def test_each_class_grows_by_the_srd_table(archetype):
    first, third = sheet_of(archetype, 1), sheet_of(archetype, 9)
    assert (first["level"], third["level"], LEVEL_CAP) == (1, 3, 3)
    per_level = CLASSES[archetype]["die"] // 2 + 1 + first["stats"][2] + (first["species"] == "dwarf")
    assert third["hp"] == first["hp"] + 2 * per_level + 3 * (archetype == "sorcerer")  # Draconic Resilience
    assert third["slots"] >= first["slots"] and (third["slots"] > 0) == (first["slots"] > 0)
    assert third["proficiency"] == 2
    grown = [name for name, _ in features(third)]
    assert len(grown) == len(set(grown)) and len(grown) > len(features(first))
    assert at_level(third, 1) is third  # geri inilmez


def stored(table):
    with table.store._transaction() as db:
        return {
            row["player"]: json.loads(row["data"]) for row in db.execute("SELECT player,data FROM rules_characters")
        }


def test_a_closed_chapter_raises_the_party_once(tmp_path):
    table = Table(tmp_path)
    table.store.rules.create_character(table.scene, "onur", form(name="Asel"))
    first = stored(table)["onur"]
    # Aynı masa, aynı karakter: ikinci bölümün kararı level 2, Saltholm'un kararı level 3 getirir.
    table = close_first(tmp_path, table=table)
    second = stored(table)["onur"]
    assert second["build"]["level"] == 2 and second["max_hp"] > first["max_hp"]
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    assert stored(table)["onur"]["max_hp"] == second["max_hp"]  # yol tekrar yükseltmez
    solve(table)
    assert "Üstünde Asel yazıyor." in " ".join(table.heard())
    settle_rival(table, CLOSING["yak"])
    table.say(CLOSING["yak"])
    last = stored(table)
    assert last["onur"]["build"]["level"] == 3
    # Hazır karakterin class'ı yok; o da geride kalmaz.
    assert last["guest"]["level"] == 3 and last["guest"]["max_hp"] == 10 + 12
    assert table.view()["rules"]["sheet"]["level"] == 3
    assert table.heard()[-1].startswith(load_journey()["saltholm"]["choices"][0]["text"])


def test_a_new_character_starts_where_the_party_stands(tmp_path):
    table = close_first(tmp_path)
    rules = table.store.rules
    rules.retire_character(table.scene, "onur", "onur.1", name="Asel", died=True)
    rules.create_character(table.scene, "onur", form(name="Bora"))
    pc = stored(table)["onur"]
    assert pc["build"]["level"] == 2 and pc["hp"] == pc["max_hp"] == pc["build"]["hp"]


def test_the_dead_do_not_level_and_the_unconscious_do_not_wake(tmp_path):
    table = Table(tmp_path)
    rules, scene = table.store.rules, table.scene
    rules.create_character(scene, "onur", form(name="Asel"))
    with table.store._transaction(write=True) as db:
        pc = rules._party(db, scene)["onur"]
        for changed, level in ((pc | {"hp": 0}, 2), (pc | {"hp": 0, "dead": True}, 1)):
            db.execute("UPDATE rules_characters SET data=? WHERE player='onur'", (json.dumps(changed),))
            rules.advance_party(db, scene, 2)
            after = rules._party(db, scene)["onur"]
            assert (after["hp"], after["build"]["level"]) == (0, level)


def test_class_gains_change_the_dice():
    from rules_room import RulesRoom

    parts = RulesRoom._check_parts
    bard = sheet_of("bard", 2)
    unknown = next(skill for skill in ("arcana", "survival", "medicine", "nature") if skill not in bard["skills"])
    offer = {"ability": "int", "skill": unknown, "proficient": False}
    assert parts(bard, offer)[1] == 1 and parts(sheet_of("bard", 1), offer)[1] == 0
    assert parts(bard, {"ability": "str", "save": True, "proficient": False})[1] == 0
    assert sheet_of("monk", 2)["speed"] == sheet_of("monk", 1)["speed"] + 10
    assert sheet_of("fighter", 3)["crit"] and "crit" not in sheet_of("fighter", 2)
