"""Canı bağışlanan rakip sonraki yerde yeniden çıkar (``JOURNEY.json`` ``returns``)."""

import pytest
from chapter_book import guest_back, load_chapters
from dm_turn import build_turn
from ollama_dm import chapter_note
from player_intent import DEFAULT_TARGET, narration_oversteps
from recap import facts
from test_journey import (
    AURELION,
    BOOK,
    CLOSING,
    ILAUREA,
    KALLOROS,
    at_aurelion,
    at_ilaurea,
    at_kalloros,
    close_first,
    settle_rival,
    solve,
)
from test_story_after import Table

VARRA, CASSIM, LUCAN, IONE = "worker_varra", "worker_cassim", "worker_lucan", "worker_ione"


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
    turn = build_turn(table.store, table.scene, "onur", "Saldırıyorum!")
    assert turn.intent.target_id == VARRA  # adı söylenmeyen saldırı masadan yana durana değil, yolu kesene gider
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
        table.die = 20  # geri dönüş zarı iyi gelsin

    table = hallwyn(tmp_path, knock)
    table.say("Deftere bakıyorum.")
    assert table.heard()[-1] == guest_back("hallwyn", "karanlik-gecit")["after"]["spared"]
    assert VARRA in people(table) and table.store.combat_status(table.scene, "onur")[VARRA] > 1
    table.say("Varra'ya saldırıyorum!")
    assert table.view()["rules"]["foe"] == VARRA and table.view()["rules"]["combat"]


# --- bağışlanıp yine de kötü dönen --------------------------------------------------------------
def grudging(path, key="karanlik-gecit", roll=1):
    """Açılışın rakibini bağışlar; Saltholm'a varırken onun zarı ``roll`` gelir."""
    table = Table(path, key)
    table.fight()
    close_first(path, key, table=table)
    table.die = roll
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    return table


@pytest.mark.parametrize("key", load_chapters())
def test_a_spared_foe_may_come_back_bitter_on_every_road(tmp_path, key):
    kind, bitter = guest_back("saltholm", key), guest_back("saltholm", key, grudge=True)
    table = grudging(tmp_path, key)
    solve(table)
    heard = table.heard()
    assert bitter["after"]["spared"] in heard and kind["after"]["spared"] not in heard
    assert heard[-2:] == [BOOK["foe"]["enters"], bitter["stands"]]
    turn = build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.")
    here = next(e for e in turn.entities() if e.id == DEFAULT_TARGET)
    assert here.state == bitter["state"] and here.location == kind["location"]
    note = chapter_note(key, turn.stage.chapter)
    assert bitter["goal"] in note and "soğuk ve hesapçıdır" in note and "Dostça" not in note
    for text in (bitter["after"]["spared"], bitter["stands"], bitter["goal"], bitter["state"], bitter["label"]):
        assert not any(c.isdigit() for c in text) and not narration_oversteps(text), text
    assert f"diyor {here.name}" in bitter["after"]["spared"] and f"diyor {here.name}" in bitter["stands"]
    table.say("Varra, vazgeç, buna gerek yok.")
    check = table.store.rules.pending_check(table.scene)
    assert check["disadvantage"] and not check["advantage"]


@pytest.mark.parametrize("key", load_chapters())
def test_the_past_leans_the_die_but_never_decides_alone(tmp_path, key):
    lean = guest_back("saltholm", key)["lean"]
    for roll, bitter in ((1, True), (10 - lean, True), (11 - lean, False), (20, False)):
        (tmp_path / str(roll)).mkdir()
        table = grudging(tmp_path / str(roll), key, roll)
        assert ("grudge" in table.store.chapters.state(table.scene)) is bitter, roll


@pytest.mark.parametrize("roll", [20, 1])
def test_cassim_returns_in_aurelion_by_the_same_rule(tmp_path, roll):
    guest = guest_back("aurelion", "karanlik-gecit", grudge=roll == 1)
    table = at_aurelion(tmp_path, before=lambda t: setattr(t, "die", roll))
    assert CASSIM not in people(table)
    table.say("Raflardaki kâğıtlara bakıyorum.")
    assert table.heard()[-1] == guest["after"]["yielded"] and CASSIM in people(table)
    card = build_turn(table.store, table.scene, "onur", "Cassim, neden geldin?").npc_context["profiles"][CASSIM]
    assert card["goal"] == guest["goal"]
    table.say("Masadaki defteri inceliyorum.")
    table.check(20)
    assert table.heard()[-2:] == [AURELION["foe"]["enters"], guest["stands"]]
    table.say("Lucan, vazgeç, kâğıttaki güne bak.")
    check = table.store.rules.pending_check(table.scene)
    assert (check["advantage"], check["disadvantage"]) == (roll == 20, roll == 1)


@pytest.mark.parametrize("roll", [20, 1])
def test_lucan_climbs_the_tower_by_the_same_rule(tmp_path, roll):
    guest = guest_back("kalloros", "karanlik-gecit", grudge=roll == 1)
    table = at_kalloros(tmp_path, before=lambda t: setattr(t, "die", roll))
    assert LUCAN not in people(table)
    table.say("Masadaki camlara bakıyorum.")
    assert table.heard()[-1] == guest["after"]["yielded"] and LUCAN in people(table)
    table.say("Gözlem defterini inceliyorum.")
    table.check(20)
    assert table.heard()[-2:] == [KALLOROS["foe"]["enters"], guest["stands"]]
    table.say("Ione, vazgeç, camını dinle.")
    check = table.store.rules.pending_check(table.scene)
    assert (check["advantage"], check["disadvantage"]) == (roll == 20, roll == 1)


@pytest.mark.parametrize("roll", [20, 1])
def test_ione_sits_at_the_table_by_the_same_rule(tmp_path, roll):
    guest = guest_back("ilaurea", "karanlik-gecit", grudge=roll == 1)
    table = at_ilaurea(tmp_path, before=lambda t: setattr(t, "die", roll))
    assert IONE not in people(table)
    table.say("Sofradaki davetiyelere bakıyorum.")
    assert table.heard()[-1] == guest["after"]["yielded"] and IONE in people(table)
    table.say("Çeşmenin dibini inceliyorum.")
    table.check(20)
    assert table.heard()[-2:] == [ILAUREA["foe"]["enters"], guest["stands"]]
    table.say("Eirik, vazgeç, kupana bir bak.")
    check = table.store.rules.pending_check(table.scene)
    assert (check["advantage"], check["disadvantage"]) == (roll == 20, roll == 1)


def test_every_later_return_is_whole_and_speaks_for_nobody_else():
    for key in ("hallwyn", "aurelion", "kalloros", "ilaurea"):
        guest = guest_back(key, "karanlik-gecit")
        bad = guest["bad"]
        assert guest["lean"].keys() == guest["after"].keys() == {"yielded", "spared"}
        said = [value for value in bad.values() if isinstance(value, str)]  # x ve y metin değildir
        for text in (*guest["after"].values(), *(guest[k] for k in ("stands", "goal", "state")), *said):
            assert not any(c.isdigit() for c in text) and not narration_oversteps(text), text


def test_varra_keeps_her_word_more_often_when_she_was_talked_down():
    guest = guest_back("hallwyn", "karanlik-gecit")
    assert guest["lean"].keys() == guest["after"].keys() and guest["lean"]["yielded"] > guest["lean"]["spared"]
    assert not any(narration_oversteps(guest["bad"][part]) for part in ("after", "stands", "goal", "state"))


def test_varra_may_come_back_bitter_in_hallwyn(tmp_path):
    bitter = guest_back("hallwyn", "karanlik-gecit", grudge=True)

    def end(table):
        settle_rival(table, CLOSING["yak"])
        table.die = 1

    table = hallwyn(tmp_path, end)
    table.say("Deftere bakıyorum.")
    assert table.heard()[-1] == bitter["after"]["yielded"]
    card = build_turn(table.store, table.scene, "onur", "Varra, neden geldin?").npc_context["profiles"][VARRA]
    assert card["goal"] == bitter["goal"]
    table.say("Mezarlara bakıyorum.")
    table.check(20)
    assert table.heard()[-1] == bitter["stands"]
    assert bitter["after"]["yielded"] in facts(table.store, table.scene, "onur")


@pytest.mark.parametrize(("die", "mood"), [(20, "settled"), (1, "hard")])
def test_the_bitter_one_can_be_appeased_once(tmp_path, die, mood):
    table = grudging(tmp_path)
    table.say("Kara tahtaya bakıyorum.")
    table.say("Haydut, canını bağışladık, hatırla.")
    assert table.store.rules.pending_check(table.scene)["topic"] == "back:" + DEFAULT_TARGET
    table.check(die)
    assert table.store.chapters.state(table.scene)["grudge"] == mood
    table.say("Haydut, canını bağışladık, hatırla.")
    assert not (table.store.rules.pending_check(table.scene) or {}).get("topic")
    table.say("Terazinin kefesini inceliyorum.")
    table.check(20)
    stands = guest_back("saltholm", "karanlik-gecit", grudge=True)["stands"]
    assert (table.heard()[-1] == stands) is (mood == "hard")
    table.say("Varra, vazgeç, buna gerek yok.")
    check = table.store.rules.pending_check(table.scene)
    assert check["topic"] == "foe:" + VARRA and check["disadvantage"] is (mood == "hard") and not check["advantage"]


def test_beating_the_bitter_one_ends_the_disadvantage(tmp_path):
    table = grudging(tmp_path)
    solve(table)
    table.say("Hayduda saldırıyorum!")
    beat(table, "Haydut", "Hayduda saldırıyorum!")
    table.say("Varra, vazgeç, buna gerek yok.")
    check = table.store.rules.pending_check(table.scene)
    assert not check["disadvantage"] and not check["advantage"]


def test_the_table_never_sees_the_hidden_roll(tmp_path):
    table = grudging(tmp_path)
    table.say("Kara tahtaya bakıyorum.")
    view = str(table.view())
    assert "grudge" not in view and "lean" not in view and "hesapçı" not in view
