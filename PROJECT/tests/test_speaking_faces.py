"""Konuşan yüzler: yalnız sözü duyulmuş ve yanında olan kişi, yalnız bilinen tavır ve kendi sözlerin."""

import json

import speaking_faces
from chapter_book import all_books
from npc_profiles import PRIVATE_KEYS, load_profiles
from test_journey import close_first
from test_spared_rival import saltholm
from test_story_after import Table
from voice_output import voice_segments

from game_store import Scene


def faces(table, seat="onur"):
    messages = table.store.table_messages(table.scene, seat)
    return speaking_faces.projection(table.store, table.scene, seat, messages, {"npc-guard_selma.jpg"}.__contains__)


def test_the_first_face_is_the_one_who_speaks_in_the_opening(tmp_path):
    table = Table(tmp_path)
    assert table.view()["faces"]["people"][0]["name"] == "Selma"
    selma = faces(table)["people"][0]
    assert selma["art"] == "npc-guard_selma.jpg" and selma["entrance"] == "plain"
    assert selma["mood"] is None and selma["deeds"] == []  # bilinmeyen ekranda "?" olur


def test_people_left_behind_leave_the_stage(tmp_path):
    table = close_first(tmp_path)
    assert "guard_selma" not in {person["id"] for person in faces(table)["people"]}


def test_card_secrets_never_reach_the_screen(tmp_path):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    view = faces(table)
    assert view["people"], "Saltholm'da konuşan kişi görünmeli"
    shown = json.dumps(view, ensure_ascii=False)
    for person in view["people"]:
        card = load_profiles()[person["id"]]
        assert not [key for key in PRIVATE_KEYS if card.get(key) and card[key] in shown]


def test_voice_parts_name_the_speaker_of_each_stretch(tmp_path):
    table = Table(tmp_path)
    parts = faces(table)["parts"]
    assert any(actor == "guard_selma" for part in parts for actor, *_ in part)
    assert all(length > 0 for part in parts for _, length, _ in part)


def test_a_simile_about_somebody_does_not_hide_the_speaker():
    """ "Birinin şaşkınlığı" ve "Sesi titremiyor" yeni bir kişi değildir: söz adı geçen kişinindir."""
    scene = Scene("vaelthar", "m", "karanlik-gecit", "alley")
    arrival = voice_segments(all_books()["hallwyn"]["arrival"], scene)
    assert ("worker_osanna", "Bu gece çan çalacaktık,") in arrival
    told = voice_segments('Selma ayağa kalkıyor. Sesi titremiyor. "Gidin."', scene)
    assert ("guard_selma", "Gidin.") in told
    stranger = voice_segments('Selma susuyor. İçeriden birinin sesi geliyor: "Buradayım!"', scene)
    assert ("dm", "Buradayım!") in stranger


def face_of(table, npc, seat="onur"):
    return next(person for person in faces(table, seat)["people"] if person["id"] == npc)


def test_the_dead_turn_black_and_the_unconscious_only_fade(tmp_path):
    for folder, said, dead in (("a", "Haydudu öldürüyorum!", True), ("b", "Saldırıyorum!", False)):
        (tmp_path / folder).mkdir()
        table = Table(tmp_path / folder)
        table.fight(said)
        bandit = face_of(table, "opponent_bandit")
        assert (bandit["down"], bandit["dead"]) == (True, dead)
        assert bandit["entrance"] is None  # adsız haydut büyük girmez, konuşmaya katılır


def test_only_the_powerful_enter_like_a_boss():
    grand = {key for key, card in load_profiles().items() if card.get("tier") == "onemli"}
    assert {"worker_cassim", "npc_severin_vask"} <= grand and "guard_selma" not in grand


def test_a_spared_rival_remembers_you_when_you_meet_again(tmp_path):
    table = saltholm(tmp_path)
    table.say("Kara tahtaya bakıyorum.")
    assert face_of(table, "opponent_bandit")["recalls"] == {"what": "Zarar verdin", "said": None}
    assert all(person["recalls"] is None for person in faces(table)["people"] if person["id"] != "opponent_bandit")
    table.say("Terazinin kefesini inceliyorum.")
    table.check(20)
    assert face_of(table, "opponent_bandit")["recalls"] is None  # az önce konuştu, yeniden hatırlatmaz


def told(*ids):
    return [{"id": i, "author": "dm"} for i in ids]


def test_an_open_promise_is_remembered_before_an_old_favour():
    promise = {"at": 1, "kind": "soz", "said": "Döneceğim.", "state": "acik"}
    favour = {"at": 2, "kind": "iyilik", "said": None, "state": "tutuldu"}
    recall = lambda spoke, told_: speaking_faces._recalled([promise, favour], told_, spoke)  # noqa: E731
    assert recall([1, 9], told(*range(1, 10))) == {"what": "Söz verdin", "said": "Döneceğim."}
    assert recall([1, 8, 9], told(*range(1, 10))) is None  # konuşma sürüyor
    assert recall([1], told(*range(1, 10))) is None  # şu an konuşan o değil


def test_a_whisper_brings_only_its_listener_close(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    assert faces(table)["whisper"] is None
    table.say("Selma'nın kulağına fısıldıyorum: ona güvenme.")
    assert faces(table)["whisper"] == "guard_selma"
    assert faces(table, "guest")["whisper"] is None
    table.say("Kapıya gizlice yürüyorum.")
    assert faces(table)["whisper"] is None


def test_a_heavy_word_weighs_on_whoever_heard_it(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    table.say("Suya bakıyorum.")
    assert faces(table)["weight"] == 0
    table.say("Selma, söz veriyorum seni bırakmayacağım.")
    heavy = faces(table)["weight"]
    assert heavy > 0 and faces(table, "guest")["weight"] == heavy
    table.say("Selma'nın kulağına fısıldıyorum: söz veriyorum, kardeşini bulacağım, seni bırakmayacağım.")
    assert faces(table)["weight"] > heavy and faces(table, "guest")["weight"] == heavy
