"""Konuşan yüzler: yalnız sözü duyulmuş ve yanında olan kişi, yalnız bilinen tavır ve kendi sözlerin."""

import json

import speaking_faces
from chapter_book import all_books
from npc_profiles import PRIVATE_KEYS, load_profiles
from test_journey import close_first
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
