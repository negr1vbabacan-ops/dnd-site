"""Çalma zarının sonucu, ihanet, ihbar ve bozulan söz kalıcı ve doğru iz bırakır."""

import json

import pytest
from deeds import BROKEN, HARM, KEPT, OPEN, PROMISE, TRAPPED, read, seen_state
from dm_turn import Decision, build_turn
from ollama_dm import deed_notes
from player_intent import resolve
from test_dm_only import post
from test_party import Party

STEAL = "Tilda'nın kesesini çalıyorum."
VOW = "Tilda, sana söz veriyorum, kapını onaracağım."


def thief(turn):
    wants = "kesesini" in turn.action
    return Decision("Taş sessiz.", check=("sleight_of_hand", "orta") if wants else None)


def table(path, die=20, **kw):
    return (
        Party(path, 2, dice=(), decide=thief, **kw) if die is None else _loaded(Party(path, 2, decide=thief, **kw), die)
    )


def _loaded(party, die):
    party.store._roll_d20 = lambda: die
    party.store.rules.d20 = lambda: die
    return party


def roll(party, seat="onur", key="zar1"):
    return party.seats[seat].post("/api/scenes/alley/rules/check", json={"request_key": key})


def notes(party, seat="onur", text="Tilda, iyi geceler.", private=False):
    turn = build_turn(party.store, party.scene, seat, text, private=private)
    return deed_notes(turn, turn.entities())["kayitlar"] if turn.deeds else []


def known(party, seat="onur", private=False):
    """Kişinin işten haberi: DM'e giden kaydın ayrı alanı; oyuncunun sözü aynen kalır."""
    found = party.store.deeds.context(party.scene, seat, ["guard_tilda"], private=private)
    return [(record["said"], record["bilgi"]) for record in found["records"]] if found else []


def greeting(party, seat="onur"):
    """Dönüşte Tilda'nın vereceği karşılık; kayda yazılmaz."""
    from vision import vision_of

    with party.store._transaction(write=True) as db:
        return party.store.deeds.greets(db, party.scene, seat, 10**6, "avlu", vision_of(party.scene))


@pytest.mark.parametrize("die,noticed", [(20, False), (1, True)])
def test_the_die_decides_whether_the_victim_knows(tmp_path, die, noticed):
    party = table(tmp_path, die)
    party.say("onur", STEAL)
    assert party.deeds()[0]["noticed"] is None and greeting(party) is None
    assert roll(party).status_code == 200
    deed = party.deeds()[0]
    assert deed["noticed"] is noticed and deed["state"] == (OPEN if noticed else KEPT)
    assert known(party) == [(STEAL, "fark etti" if noticed else "fark etmedi")]
    asked = party.asked[-1]
    assert ("fark etmiyor" in asked.resolved_check["sonuc"]) is not noticed
    assert bool(party.store.deeds.traces(party.scene, "onur")) is noticed
    assert bool(greeting(party)) is noticed
    # Aynı zarın yeniden gönderilmesi ve sunucunun yeniden kurulması sonucu değiştirmez.
    assert roll(party).status_code == 200
    assert Party(tmp_path, 2, decide=thief).deeds()[0]["noticed"] is noticed


def test_a_server_restart_between_the_word_and_the_die(tmp_path):
    table(tmp_path).say("onur", STEAL)
    again = table(tmp_path, 1)
    assert roll(again).status_code == 200 and again.deeds()[0]["noticed"] is True


def test_a_late_resend_of_an_old_die_does_not_settle_the_next_theft(tmp_path):
    party = table(tmp_path, 20)
    party.say("onur", STEAL)
    roll(party)
    party.say("onur", "Tilda'nın kesesini yine çalıyorum.")
    roll(party, key="zar1")
    assert [d["noticed"] for d in party.deeds()] == [False, None]
    _loaded(party, 1)
    roll(party, key="zar2")
    assert [d["noticed"] for d in party.deeds()] == [False, True]


@pytest.mark.parametrize("between", [0, 1])
@pytest.mark.parametrize("die", [1, 20])
@pytest.mark.parametrize("first", ["açık", "düğme", "fısıltı"])
def test_a_later_die_for_something_else_is_not_the_theft(tmp_path, first, die, between):
    """Zarı istenmemiş çalma bekler; sandığın kilidi için atılan zar onun sonucu değildir."""
    party = Party(tmp_path, 2, decide=lambda turn: Decision("Taş sessiz.", check=ask.pop() if ask else None))
    ask = []
    _loaded(party, die)
    line = "Yalnız DM'e fısıldıyorum: " + STEAL if first == "fısıltı" else STEAL
    post(party, "onur", line, first == "düğme").raise_for_status()
    if between:
        post(party, "onur", "Ateşe bakıyorum.", False).raise_for_status()
    ask.append(("sleight_of_hand", "medium"))
    goal = {"roll_target": "Sandık", "roll_goal": "sandığın kilidini açmak"}
    post(party, "onur", "Sleight of Hand zarı atıyorum.", False, **goal).raise_for_status()
    assert roll(party).status_code == 200
    assert party.deeds()[0]["noticed"] is None
    assert "sonuc" not in party.asked[-1].resolved_check
    assert "Tilda" not in party.last("guest")


@pytest.mark.parametrize("die", [1, 20])
def test_a_whispered_theft_keeps_its_outcome_out_of_the_open_turn(tmp_path, die):
    """Fısıltının zarını arkadaş da okur: sonuç kayda yazılır ama açık anlatıma ve yedeğine girmez."""

    def silent(turn):
        if turn.resolved_check:
            return Decision("")
        return thief(turn)

    party = _loaded(Party(tmp_path, 2, decide=silent), die)
    party.say("onur", "Yalnız DM'e fısıldıyorum: " + STEAL)
    assert roll(party).status_code == 200
    assert party.deeds()[0]["noticed"] is (die == 1)
    asked = party.asked[-1]
    assert "sonuc" not in asked.resolved_check and not asked.deeds
    assert "Tilda" not in party.last("guest") and "fark ed" not in party.last("onur")
    assert not known(party) and known(party, private=True)[0][1] == ("fark etti" if die == 1 else "fark etmedi")


def test_a_cancelled_die_leaves_no_outcome(tmp_path):
    party = table(tmp_path)
    party.say("onur", STEAL + " Sleight of Hand atmak istiyorum.")
    assert party.view("onur")["rules"]["check"]
    party.seats["onur"].post("/api/scenes/alley/rules/check/cancel").raise_for_status()
    assert party.deeds()[0]["noticed"] is None and greeting(party) is None
    _loaded(party, 1).say("onur", "Tilda'nın kesesini yine çalıyorum.")
    roll(party)
    assert [deed["noticed"] for deed in party.deeds()] == [None, True]


def test_two_thieves_keep_their_own_outcome(tmp_path):
    party = table(tmp_path, 20)
    party.say("onur", STEAL)
    party.say("guest", STEAL)
    roll(party, "guest")
    _loaded(party, 1)
    roll(party, "onur")
    assert {d["seat"]: d["noticed"] for d in party.deeds()} == {"onur": True, "guest": False}


def test_an_unrelated_die_says_nothing_about_the_theft(tmp_path):
    party = table(tmp_path)
    party.say("onur", STEAL)
    source = party.store.roll_source(party.scene, "onur")
    assert party.store.deeds.rolled(party.scene, "onur", source, {"skill": "perception", "ability": "wis"}, True) == {}
    assert party.deeds()[0]["noticed"] is None


def test_an_old_record_without_an_outcome_reads_as_before(tmp_path):
    party = table(tmp_path)
    party.say("onur", STEAL)
    with party.store._transaction(write=True) as db:
        whole = party.store.chapters._load(db, party.scene)
        for deed in whole["deeds"]:
            deed.pop("noticed"), deed.pop("act")
        party.store.chapters._save(db, party.scene, whole)
    assert "zar tutmadıysa" in notes(party)[0]["ne"] and notes(party)[0]["oyuncunun_sozu"] == STEAL
    assert greeting(party)


@pytest.mark.parametrize("die", [1, 20])
def test_a_private_theft_and_its_outcome_stay_with_the_thief(tmp_path, die):
    party = table(tmp_path, die)
    post(party, "onur", STEAL, True).raise_for_status()
    roll(party)
    assert party.deeds()[0]["noticed"] is (die == 1)
    assert not notes(party, "guest") and not party.store.deeds.traces(party.scene, "guest")
    friend = json.dumps(party.view("guest"), ensure_ascii=False)
    assert "fark et" not in friend and "kese" not in friend
    # Arkadaşın duyacağı açık turda ne iş ne sonucu anılır.
    assert not notes(party) and not known(party)
    assert known(party, private=True) == [(STEAL, "fark etti" if die == 1 else "fark etmedi")]


# ------------------------------------------------------------------ ihanet, ihbar, bozulan söz


@pytest.mark.parametrize(
    "line,npc",
    [
        ("Tilda, sana ihanet ediyorum.", "guard_tilda"),
        ("Tilda'ya ihanet ettim.", "guard_tilda"),
        ("Tilda'yı askerlere ihbar ediyorum.", "guard_tilda"),
        ("Tilda, Ansel'i ihbar ediyorum.", "companion_ansel"),
        ("Ansel'i ele veriyorum.", "companion_ansel"),
    ],
)
def test_betrayal_is_kept_for_the_right_person(tmp_path, line, npc):
    party = Party(tmp_path, 2)
    party.say("onur", line)
    (deed,) = party.deeds()
    assert (deed["npc"], deed["kind"]) == (npc, HARM)
    here = npc in party.store.vision.present(party.scene, "onur")
    assert deed["noticed"] is here


@pytest.mark.parametrize(
    "line",
    [
        "Tilda, sana ihanet edeyim mi?",
        "Tilda'yı ihbar edeceğim.",
        "Yarın Tilda'yı ihbar ediyorum.",
        "Tilda'yı ihbar ediyorum, şaka yapıyorum.",
        "Ansel 'Tilda'yı ihbar ediyorum' dedi.",
        "Ansel'e göre Tilda'yı ele verdim.",
        "Tilda, parayı vermezsen seni ihbar ediyorum.",
        "Tilda, sana ihanet etmiyorum.",
        "Yangını ihbar ediyorum.",
        "Kendimi ele veriyorum.",
        "Arkadaşıma ihanet ediyorum.",
        "Sözümden dönüyorum.",
    ],
)
def test_no_betrayal_in_doubt(tmp_path, line):
    party = Party(tmp_path, 2)
    party.say("onur", line)
    assert party.deeds() == []


def test_a_broken_promise_is_told_once_and_as_broken(tmp_path):
    party = Party(tmp_path, 2)
    party.say("onur", VOW, "Tilda, sözümü bozuyorum.")
    (deed,) = party.deeds()
    assert seen_state(deed, {"onur"}) == BROKEN
    (note,) = notes(party)
    assert (note["ne"], note["durum"]) == ("söz verdi", "tutulmadı")
    assert party.store.deeds.own(party.scene, "onur")[0]["state"] == BROKEN
    assert greeting(party) is None
    party.say("onur", "Tilda, sana söz veriyorum, çatını da onaracağım.")
    assert [n["durum"] for n in notes(party)] == ["tutulmadı", "sürüyor"]


@pytest.mark.parametrize("line", ["Tilda, sözümden dönmüyorum.", "Sözümden dönsem mi?", "Ansel, sözümden dönüyorum."])
def test_the_promise_stands_in_doubt(tmp_path, line):
    party = Party(tmp_path, 2)
    party.say("onur", VOW, line)
    assert [n["durum"] for n in notes(party)] == ["sürüyor"]


def test_a_promise_to_the_stranded_can_be_broken(tmp_path):
    party = Party(tmp_path, 2, session="karanlik-gecit")
    party.say("onur", "Seni oradan çıkaracağım, söz veriyorum!")
    assert party.deeds()[0]["npc"] == TRAPPED
    party.say("onur", "Sözümden dönüyorum.")
    assert seen_state(party.deeds()[0], {"onur"}) == BROKEN


def test_resending_the_line_breaks_nothing_new(tmp_path):
    party = Party(tmp_path, 2)
    party.say("onur", VOW)
    post(party, "onur", "Tilda, sözümü bozuyorum.", False, key="don").raise_for_status()
    party.say("onur", "Tilda, sana söz veriyorum, çatını onaracağım.")
    post(party, "onur", "Tilda, sözümü bozuyorum.", False, key="don").raise_for_status()
    assert [seen_state(d, {"onur"}) for d in party.deeds()] == [BROKEN, OPEN]


def test_a_secretly_broken_promise_looks_kept_to_the_friend(tmp_path):
    party = Party(tmp_path, 2)
    party.say("onur", VOW)
    post(party, "onur", "Tilda, sözümü bozuyorum.", True).raise_for_status()
    assert [d["state"] for d in party.store.deeds.traces(party.scene, "guest")] == [OPEN]
    assert [n["durum"] for n in notes(party, "guest")] == [n["durum"] for n in notes(party)] == ["sürüyor"]
    (own,) = notes(party, private=True)
    assert own["durum"] == "tutulmadı" and known(party, private=True) == [(VOW, "bilmiyor")]


# ------------------------------------------------------------------ günlük söyleyiş


@pytest.mark.parametrize(
    "line,kind",
    [
        ("Seni kurtarıcam.", PROMISE),
        ("Seni buradan kurtarcam.", PROMISE),
        ("Geri dönücem.", PROMISE),
        ("Geri dönecem.", PROMISE),
        ("Yine gelicez.", PROMISE),
        ("Seni bırakmıycam.", PROMISE),
        ("Seni kurtarmıycam.", None),
        ("Geri gelmicem.", None),
        ("Hocam, seni kurtardım.", None),
        ("Amcam seni kurtardı.", None),
        ("Tilda'nın kesesini cebime atıyorum.", HARM),
        ("Çaktırmadan yüzüğü cebime attım.", HARM),
        ("Tezgâhtan elmayı cebime atıyorum.", HARM),
        ("Keseyi yürütüyorum.", HARM),
        ("Anahtarı gizlice yürüttüm.", HARM),
        ("Kesemi cebime atıyorum.", None),
        ("Tilda'nın verdiği anahtarı cebime atıyorum.", None),
        ("Elimi cebime atıyorum.", None),
        ("Projeyi yürütüyorum.", None),
        ("Atı yürütüyorum.", None),
        ("Tilda'nın işini yürütüyorum.", None),
        ("Keseyi yürütüyor muyum", None),
    ],
)
def test_everyday_forms(line, kind):
    assert read(line, resolve(line, ())) == kind
