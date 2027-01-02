"""Aktarılan, şartlı veya geri alınmış sözler kalıcı NPC izi bırakmaz."""

import pytest
from deeds import HARM, PROMISE, TRAPPED, read
from dm_turn import build_turn
from ollama_dm import deed_notes
from player_intent import resolve
from test_party import TO_CELL, VOW, Party
from test_story_after import Table


@pytest.mark.parametrize(
    "line",
    [
        "Darius, ‘Seni kurtaracağım’ dedi.",
        "Seni kurtaracağım diyen ben değildim.",
        "Biri sana söz veriyor.",
        "Kapı açılırsa seni kurtaracağım.",
        "Seni kurtaracağım demiyorum.",
        "Seni kurtaracağım mı",
        "Seni kurtaracağım sanıyordum ama vazgeçtim.",
        "Bence geri geleceğim.",
        "Selma, ‘Keseyi çaldım’ dedi.",
        "Keseyi çaldım demiyorum.",
    ],
)
def test_no_false_deed(line):
    assert read(line, resolve(line, ())) is None


@pytest.mark.parametrize(
    "line,kind",
    [
        ("Seni kurtaracağım.", PROMISE),
        ("'Seni kurtaracağım' diyorum.", PROMISE),
        ("Seni bırakmayacağım.", PROMISE),
        ("Keseyi çaldım.", HARM),
    ],
)
def test_own_deed(line, kind):
    assert read(line, resolve(line, ())) == kind


def test_only_a_real_promise_survives_reopening(tmp_path):
    party = Party(tmp_path)
    party.say("onur", *TO_CELL, "Darius, ‘Seni kurtaracağım’ dedi.", "Kapı açılırsa seni kurtaracağım.", VOW)
    reopened = Party(tmp_path)
    assert [(d["seat"], d["said"]) for d in reopened.deeds()] == [("onur", VOW)]
    assert not reopened.store.deeds.traces(reopened.scene, "guest")


@pytest.mark.parametrize(
    "line,kind",
    [
        ("Ne olursa olsun seni kurtaracağım.", PROMISE),
        ("Kim ne derse desin seni bırakmayacağım.", PROMISE),
        ("Dedim ya, seni kurtaracağım.", PROMISE),
        ("Dediğim gibi, sana söz veriyorum.", PROMISE),
        ("Gerekirse seni sırtımda taşıyıp çıkaracağım.", PROMISE),
        ("Akşam geri geleceğim.", PROMISE),
        ("Dediğim gibi, keseyi çalıyorum.", HARM),
        ("Cebinden keseyi alıyorum.", HARM),
        ("Keseyi çalıp kaçıyorum.", HARM),
        ("Altın verirsen seni kurtaracağım.", None),
        ("Kim gelirse gelsin seni bırakmam.", PROMISE),
        ("Ne kadar sürerse sürsün seni kurtaracağım.", PROMISE),
        ("Nerede olursa olsun kardeşini bulacağım, söz veriyorum.", PROMISE),
        ("Söz veriyorum, ne istersen yapacağım.", PROMISE),
        ("Ölsem bile seni kurtaracağım.", PROMISE),
        ("Seni kurtaracağım dedim, kurtaracağım.", PROMISE),
        ("Seni kurtaracağım, duydun mu beni!", PROMISE),
        ("Ne zaman altın verirsen seni kurtaracağım.", None),
        ("Saz evindeki parayı çalıyorum.", HARM),
        ("Lirayı çalıyorum.", HARM),
        ("Davul çalıyorum.", None),
        ("Eski bir ut çalıyorum.", None),
        ("Kapıyı hızlı çalıyorum.", None),
        ("Flütümü çalıyorum.", None),
        ("Bir melodi çalıyorum.", None),
    ],
)
def test_emphasis_is_not_a_condition_and_music_is_not_theft(line, kind):
    assert read(line, resolve(line, ())) == kind


def notes(party, text="Tilda, iyi geceler.", message_id=None):
    turn = build_turn(party.store, party.scene, "onur", text, current_message_id=message_id)
    return deed_notes(turn, turn.entities())


def test_an_open_promise_is_not_pushed_out_by_later_quarrels(tmp_path):
    party = Party(tmp_path)
    party.say("onur", "Tilda, sana söz veriyorum, kapını onaracağım.")
    for _ in range(4):
        party.say("onur", "Tilda, aptalsın.", "Tilda, özür dilerim.")
    kept = notes(party)["kayitlar"]
    assert len(kept) == 6 and kept[0]["ne"] == "söz verdi" and "kapını" in kept[0]["oyuncunun_sozu"]


def test_theft_waits_for_the_die_and_mercy_is_named(tmp_path):
    party, steal = Party(tmp_path), "Tilda'nın kesesini çalıyorum."
    party.say("onur", steal)
    now = notes(party, steal, int(party.deeds()[0]["key"].removeprefix("say:")))
    assert now["su_an"] is None and "zar tutmadıysa" in now["kayitlar"][0]["ne"]
    party.store.deeds.mercy(party.scene, "onur", "guard_tilda", 999)
    assert notes(party)["kayitlar"][-1]["ne"] == "canını bağışladı"


def test_a_vow_shouted_inside_is_not_the_companions(tmp_path):
    table = Table(tmp_path)
    table.say("Darius, hazır mısın?")
    table.say("Seni oradan çıkaracağım, söz veriyorum!")
    with table.store._transaction() as db:
        assert [d["npc"] for d in table.store.deeds._load(db, table.scene)] == [TRAPPED]
