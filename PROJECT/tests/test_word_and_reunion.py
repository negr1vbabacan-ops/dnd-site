"""Tutulmamış sözün haberi, ayrılan arkadaşların buluşması ve karşılıksız kalmayan küçük sözler."""

import pytest
from chapter_book import load_chapters
from deeds import BROKEN, KEPT, TRAPPED
from dm_turn import local_moves
from openings import opening_for
from player_intent import narration_oversteps
from table_rules import RULES, table_rule
from test_party import BOOK, TO_CELL, VOW, Party
from test_story_after import Table

CHAPTERS = load_chapters()
LINGER = [f"Yağmuru dinliyorum, {n}." for n in ("bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz")]


def leave(table, said):
    """Söz verilir, sonra masa mahsur kişiyi bırakıp gider."""
    if said:
        table.say(said)
    away = next(text for text, move in local_moves(table.scene).items() if move[0] == "withdraw")
    table.go(away)
    assert table.store.adventure.snapshot(table.scene)[0].ending == "withdrawn"


def deeds(table):
    with table.store._transaction() as db:
        return table.store.deeds._load(db, table.scene)


# ------------------------------------------------------------------ haber


@pytest.mark.parametrize("key", CHAPTERS)
def test_a_broken_promise_reaches_the_next_place(tmp_path, key):
    table = Table(tmp_path, key)
    leave(table, "Seni oradan çıkaracağım, söz veriyorum!")
    assert [(deed["npc"], deed["state"]) for deed in deeds(table)] == [(TRAPPED, BROKEN)]
    for line in LINGER:
        table.say(line)
    table.go("Yola çıkıyorum.")
    word = CHAPTERS[key]["word"]
    assert table.heard().count(word["text"]) == 1
    assert word["by"] in {person["id"] for person in CHAPTERS[key]["people"]}
    assert not narration_oversteps(word["text"])


@pytest.mark.parametrize(
    ("said", "linger", "courier"),
    [
        (None, True, True),  # söz verilmedi
        ("Seni oradan çıkaracağım, söz veriyorum, diye fısıldıyorum.", True, True),  # duyan yok
        ("Seni oradan çıkaracağım, söz veriyorum!", False, True),  # masa haberden hızlı
        ("Seni oradan çıkaracağım, söz veriyorum!", True, False),  # taşıyan yok
    ],
)
def test_the_word_needs_a_witness_a_carrier_and_time(tmp_path, said, linger, courier):
    table = Table(tmp_path)
    if not courier:
        table.store.world.downed = lambda db, scene: {opening_for(scene)["worker"]}
    leave(table, said)
    for line in LINGER if linger else ():
        table.say(line)
    table.go("Yola çıkıyorum.")
    assert table.view()["title"] == CHAPTERS["karanlik-gecit"]["title"]
    assert CHAPTERS["karanlik-gecit"]["word"]["text"] not in table.heard()


def test_the_word_can_catch_up_later(tmp_path):
    table = Table(tmp_path)
    leave(table, "Seni oradan çıkaracağım, söz veriyorum!")
    table.go("Yola çıkıyorum.")
    word = CHAPTERS["karanlik-gecit"]["word"]["text"]
    assert word not in table.heard()
    for line in LINGER:
        table.say(line)
    table.say("Yazıcının defterine bakıyorum.")
    assert word in table.heard()


def test_a_kept_promise_is_no_news(tmp_path):
    table = Table(tmp_path)
    table.say("Seni oradan çıkaracağım, söz veriyorum!")
    table.finish_opening()
    assert deeds(table)[0]["state"] == KEPT
    for line in LINGER:
        table.say(line)
    table.go("Yola çıkıyorum.")
    assert CHAPTERS["karanlik-gecit"]["word"]["text"] not in table.heard()


@pytest.mark.parametrize("lived", [True, False])
def test_the_castle_knows_in_the_morning_only_if_his_sister_did(tmp_path, lived):
    party = Party(tmp_path, 2)
    party.say("onur", *TO_CELL, VOW)
    if lived:
        party.say("onur", *["Yağmuru dinliyorum."] * 5)
    for seat in ("guest", "onur"):
        party.say(seat, "Wendel'i hücrede bırakıp gidiyorum.")
    assert party.store.adventure.snapshot(party.scene)[0].ending == "withdrawn"
    party.say("onur", "Salona giriyorum.")
    word = BOOK["deeds"]["wendel"]["word"]["salon"]
    assert (word in party.heard("onur")) is lived
    assert word not in party.heard("guest")


# ------------------------------------------------------------------ buluşma


def apart_and_back(party):
    party.say("guest", "Tilda, kaç anahtar var?")
    party.say("onur", *TO_CELL, VOW, "Merdivene dönüyorum.", "Salona çıkıyorum.")
    party.say("onur", "Avluya çıkıyorum.")


def reunions(party, seat):
    return [line for line in party.heard(seat) if "yine yanında" in line]


def test_friends_who_meet_again_get_only_their_own_memory(tmp_path):
    party = Party(tmp_path, 2)
    apart_and_back(party)
    [mine], [theirs] = reunions(party, "onur"), reunions(party, "guest")
    assert "zindan" in mine and BOOK["reunion"]["vow"] in mine
    everything = " ".join(party.heard("guest")).lower()
    assert "zindan" not in theirs.lower() and "Verdiğin söz" not in theirs
    assert "wendel" not in everything and VOW not in " ".join(party.heard("guest"))


def test_a_short_step_away_is_not_a_reunion(tmp_path):
    party = Party(tmp_path, 2)
    party.say("guest", "Tilda, kaç anahtar var?")
    party.say("onur", "Işıklı kapıdan içeri giriyorum.", "Avluya çıkıyorum.")
    assert not reunions(party, "onur") and not reunions(party, "guest")


def test_the_dm_stays_out_of_the_friends_talk(tmp_path):
    party = Party(tmp_path, 2)
    apart_and_back(party)
    before, asked = len(party.heard("guest")), len(party.asked)
    party.say("guest", "Ne gördün?")
    party.say("onur", "Zindanda bir adam gördüm.")
    assert party.heard("guest")[before:] == ["Ne gördün?", "Zindanda bir adam gördüm."]
    assert len(party.asked) == asked
    party.say("onur", "Tilda, kaç anahtar var?")
    assert party.heard("onur")[-1] != "Tilda, kaç anahtar var?"  # kişiye söylenen yine cevap alır


# ------------------------------------------------------------------ karşılıksız söz


@pytest.mark.parametrize(
    "said", ["Horoz gibi ötüyorum.", "Sıkıldım.", "evet", "...", "Parmaklarımı şıklatıyorum.", "Acıktım."]
)
def test_a_small_act_gets_its_own_answer(tmp_path, said):
    party = Party(tmp_path, 2)
    party.say("onur", said)
    answers = {line for places in BOOK["gestures"].values() for line in places["avlu"]}
    assert party.last("onur") in answers


def test_every_gesture_has_a_line_in_every_place():
    assert all(set(places) == set(BOOK["places"]) for places in BOOK["gestures"].values())


@pytest.mark.parametrize(
    ("asked", "part"),
    [
        ("Bir turda iki kere hareket edebilir miyim?", "Dash"),
        ("Kritik vuruş ne yapıyor?", "iki kez"),
        ("Advantage iki kere sayılır mı?", "binmezler"),
        ("Can sıfıra inerse ne olur?", "Üç"),
    ],
)
def test_a_rule_question_gets_the_rule(asked, part):
    assert part in table_rule(asked)


@pytest.mark.parametrize(
    "said", ["Kapıya yürüyorum.", "Wendel, canın sıkılıyor mu?", "Ansel, kaç kişi var?", "Kaç kere söyledim?"]
)
def test_ordinary_talk_is_not_a_rule_question(said):
    assert table_rule(said) is None


def test_rules_never_advise():
    assert not any(word in answer for *_, answer in RULES for word in ("öneri", "en iyi", "daha iyi"))
