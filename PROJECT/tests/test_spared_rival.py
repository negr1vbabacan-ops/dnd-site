"""Canı bağışlanan rakip sonraki yerde yeniden çıkar (``JOURNEY.json`` ``returns``)."""

import pytest
from chapter_book import guest_back, load_chapters
from dm_turn import build_turn
from ollama_dm import chapter_note
from player_intent import DEFAULT_TARGET, narration_oversteps
from recap import facts
from test_journey import BOOK, CLOSING, close_first, settle_rival, solve
from test_story_after import Table

VARRA = "worker_varra"


def saltholm(path, key="karanlik-gecit", said="Saldırıyorum!", table=None):
    table = table or Table(path, key)
    if said:
        table.fight(said)
    close_first(path, key, table=table)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    return table


def hallwyn(path, end):
    """Saltholm'u kapatıp Hallwyn'e varır; ``end`` Varra'nın sonunu belirler."""
    table = saltholm(path, said=None)
    solve(table)
    end(table)
    table.say(CLOSING["yak"])
    table.go("Manastıra doğru yola çıkıyoruz.")
    return table


def beat(table, foe, blow="{foe}'ya saldırıyorum!"):
    for _ in range(15):
        if not (rules := table.view()["rules"])["combat"]:
            return
        seat, table.die, table.next = rules["turn"], 2, [20]
        table.say(blow.format(foe=foe), seat)
        table.post("/rules/strike", {}, seat).raise_for_status()
    raise AssertionError("dövüş bitmedi")


def people(table):
    return table.store.vision.present(table.scene, "onur")


@pytest.mark.parametrize("key", load_chapters())
def test_a_spared_foe_returns_on_every_road(tmp_path, key):
    guest = guest_back("saltholm", key)
    table = saltholm(tmp_path, key)
    assert DEFAULT_TARGET not in people(table) and guest["after"]["spared"] not in table.heard()
    table.say("Kara tahtaya bakıyorum.")
    assert table.heard()[-1] == guest["after"]["spared"] and DEFAULT_TARGET in people(table)
    turn = build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.")
    here = next(e for e in turn.entities() if e.id == DEFAULT_TARGET)
    assert here.state == guest["state"] and here.location == guest["location"]
    note = chapter_note(key, turn.stage.chapter)
    assert "## Geri dönen" in note and here.name in note and "None" not in note
    table.say("Terazinin kefesini inceliyorum.")
    table.check(20)
    assert table.heard()[-2:] == [BOOK["foe"]["enters"], guest["stands"]]
    for text in (guest["after"]["spared"], guest["stands"], guest["goal"], guest["state"]):
        assert not any(c.isdigit() for c in text) and not narration_oversteps(text), text
    assert f"diyor {here.name}" in guest["after"]["spared"] and f"diyor {here.name}" in guest["stands"]


@pytest.mark.parametrize("said", [None, "Haydudu öldürüyorum!"])
def test_nobody_returns_when_there_was_no_mercy(tmp_path, said):
    table = saltholm(tmp_path, said=said)
    solve(table)
    assert "back" not in table.store.chapters.state(table.scene) and DEFAULT_TARGET not in people(table)
    assert table.heard()[-1] == BOOK["foe"]["enters"]


def test_a_captive_walks_with_the_party_and_does_not_return(tmp_path):
    table = Table(tmp_path)
    table.fight()
    table.say("Haydudun ellerini bağlıyorum.")
    assert table.held()[DEFAULT_TARGET]["bound"]
    saltholm(tmp_path, said=None, table=table)
    solve(table)
    assert "back" not in table.store.chapters.state(table.scene) and table.held()[DEFAULT_TARGET]["bound"]


def test_the_returned_foe_helps_the_plea_and_is_not_hit_by_mistake(tmp_path):
    table = saltholm(tmp_path)
    solve(table)
    table.say("Varra, vazgeç, buna gerek yok.")
    assert table.store.rules.pending_check(table.scene)["advantage"]
    table.check(1)
    table.say("Saldırıyorum!")
    assert not table.view()["rules"]["combat"]  # kime olduğu söylenmedi
    table.say("Hayduda saldırıyorum!")
    rules = table.view()["rules"]
    assert rules["combat"] and rules["foe"] == DEFAULT_TARGET
    beat(table, "Haydut", "Hayduda saldırıyorum!")
    assert table.held()[DEFAULT_TARGET]["down"]
    assert table.store.chapters.stage(table.scene).back is None
    table.say("Varra, vazgeç, buna gerek yok.")
    assert not table.store.rules.pending_check(table.scene)["advantage"]


def test_varra_returns_in_hallwyn_after_she_was_talked_down(tmp_path):
    guest = guest_back("hallwyn", "karanlik-gecit")
    table = hallwyn(tmp_path, lambda t: settle_rival(t, CLOSING["yak"]))
    assert VARRA not in people(table)
    table.say("Deftere bakıyorum.")
    assert table.heard()[-1] == guest["after"]["yielded"] and VARRA in people(table)
    card = build_turn(table.store, table.scene, "onur", "Varra, neden geldin?").npc_context["profiles"][VARRA]
    assert card["goal"] == guest["goal"] and "misbelief" not in card
    seen = next(p for p in table.view()["vision"]["people"] if p["name"] == "Varra Thane")
    assert (seen["x"], seen["y"]) == (guest["x"], guest["y"])
    table.say("Mezarlara bakıyorum.")
    table.check(20)
    assert table.heard()[-1] == guest["stands"]
    told = facts(table.store, table.scene, "onur")
    assert guest["after"]["yielded"] in told


def test_varra_returns_healed_after_she_was_knocked_out(tmp_path):
    def knock(table):
        table.say(CLOSING["yak"])
        table.say(CLOSING["yak"])
        beat(table, "Varra")

    table = hallwyn(tmp_path, knock)
    table.say("Deftere bakıyorum.")
    assert table.heard()[-1] == guest_back("hallwyn", "karanlik-gecit")["after"]["spared"]
    assert VARRA in people(table) and table.store.combat_status(table.scene, "onur")[VARRA] > 1
    table.say("Varra'ya saldırıyorum!")
    assert table.view()["rules"]["foe"] == VARRA and table.view()["rules"]["combat"]
