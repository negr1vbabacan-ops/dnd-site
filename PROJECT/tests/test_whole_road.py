"""Ayrı ayrı yazılan işler tek oyunda: class güçleri, sözle bağışlama ve yarım bırakılan yer Aurelion'da da işler."""

import pytest
from chapter_book import load_journey
from test_class_powers import KIT
from test_journey import CLOSING, SEALED, at_aurelion, close_first, settle_rival, solve, solve_aurelion
from test_srd52 import CLASSES, form
from test_story_after import Table

HALLWYN, AURELION = (load_journey()[key] for key in ("hallwyn", "aurelion"))
LUCAN = AURELION["foe"]["id"]


def seated(path, klass):
    table = Table(path)
    count, options = CLASSES[klass]["skills"]
    free = [skill for skill in options if skill not in ("athletics", "intimidation")][:count]
    picks = {f"class_skill_{index}": skill for index, skill in enumerate(free, 1)}
    table.store.rules.create_character(table.scene, "onur", form(archetype=klass, equipment=KIT[klass]) | picks)
    return table


@pytest.mark.parametrize(
    ("klass", "said", "power"),
    [("fighter", "Action Surge kullanıyorum!", "action_surge"), ("paladin", "Lucan'a Divine Smite!", "divine_smite")],
)
def test_a_power_shakes_the_watchman_and_a_word_spares_him(tmp_path, klass, said, power):
    table = at_aurelion(tmp_path, end="oldu", table=seated(tmp_path, klass))
    solve_aurelion(table)
    table.say(SEALED["kir"])
    table.say(SEALED["kir"])
    left = lambda: next(own["left"] for own in table.view()["rules"]["powers"] if own["id"] == power)  # noqa: E731
    full = None
    for _ in range(12):
        rules = table.view()["rules"]
        assert rules["combat"] and rules["foe"] == LUCAN
        if table.store.rules.shaken(table.scene):
            break
        table.die = 2
        if rules["turn"] == "onur":
            ready = {own["id"] for own in rules["powers"] if own["left"]}
            full = full or (left() if power in ready else None)
            table.say(said if power in ready else "Lucan'a saldırıyorum!")
        else:
            table.say("Lucan'a saldırıyorum!", rules["turn"])
        table.next = [15]
        table.post("/rules/strike", {}, rules["turn"])
    assert full and left() < full  # güç gerçekten harcandı
    turn = table.view()["rules"]["turn"]
    table.say("Lucan, canını bağışlıyorum, çekil.", turn)
    assert not table.view()["rules"]["combat"]
    assert table.heard()[-1] == AURELION["foe"]["yields"]
    table.say(SEALED["kir"])
    assert table.store.chapters.state(table.scene)["choice"] == "kir"


def test_hallwyn_can_be_left_undecided_for_aurelion(tmp_path):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    solve(table)
    settle_rival(table, CLOSING["yak"])
    table.say(CLOSING["yak"])
    table.go("Manastıra doğru yola çıkıyoruz.")
    table.say("Açık duran deftere bakıyorum.")
    table.say("Aurelion'a gidelim.")
    assert "yol açık" in table.heard()[-1]
    table.go("Aurelion'a gidelim.")
    state = table.store.chapters.state(table.scene)
    assert state["book"] == "aurelion" and AURELION["arrival"] in table.heard()[-1]
    solve_aurelion(table)
    assert "turned" in state or table.store.chapters.state(table.scene)["turned"]
