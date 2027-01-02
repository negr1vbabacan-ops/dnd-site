"""Sonraki bölümlerde anlatıcı gerçek masa büyüklüğüne seslenir."""

import pytest
from chapter_book import load_journey
from chapters import _solo_prose
from local_rooms import LocalRooms

from game_store import GameStore, Scene


@pytest.mark.parametrize("party", [1, 2, 3, 4])
def test_chapter_arrival_addresses_the_table_without_changing_dialogue(tmp_path, party):
    store = GameStore(tmp_path / "table.sqlite", lambda: 20)
    rooms = LocalRooms(store._transaction)
    code = rooms.start(party=party, opening="karanlik-gecit")
    room_id = rooms.lookup(code)[0]
    scene = Scene("vaelthar", "masa-" + room_id, "karanlik-gecit", "alley")
    raw = load_journey()["saltholm"]["arrival"]
    with store._transaction(write=True) as db:
        line = store.chapters._address(db, scene, raw)
        assert line == (raw.replace("Sıra size", "Sıra sana") if party == 1 else raw)
        quoted = '“Size inanıyorum,” diyor. «Sizin kararınız.» ‘Size’ "Size"'
        assert store.chapters._address(db, scene, quoted) == quoted
        if party == 1:
            assert (
                store.chapters._address(db, scene, "Size dönüyor. Sizin adlarınız yazıyor.")
                == "Sana dönüyor. Senin adın yazıyor."
            )


def test_solo_arrival_is_saved_and_new_member_restores_plural(tmp_path):
    store = GameStore(tmp_path / "solo.sqlite", lambda: 20)
    rooms = LocalRooms(store._transaction)
    code = rooms.start(party=1, opening="karanlik-gecit")
    room_id = rooms.lookup(code)[0]
    scene = Scene("vaelthar", "masa-" + room_id, "karanlik-gecit", "alley")
    store.create_scene(
        scene,
        visible_to=("onur", "guest"),
        active_player="onur",
        hp=14,
        armor_class=14,
        attack_modifier=2,
        damage_on_hit=4,
    )
    with store._transaction(write=True) as db:
        store.chapters._arrive(db, scene, {"book": "saltholm"}, ("onur", "guest"))
        saved = db.execute(
            "SELECT text FROM table_messages WHERE request_key='internal-chapter:saltholm:arrival'"
        ).fetchone()["text"]
        assert "Sıra sana gelince" in saved
        assert "Sıra size gelince" not in saved
    rooms.mark_member(room_id, "guest")
    with store._transaction() as db:
        assert store.chapters._address(db, scene, "Size dönüyor.") == "Size dönüyor."
        assert (
            saved
            == db.execute(
                "SELECT text FROM table_messages WHERE request_key='internal-chapter:saltholm:arrival'"
            ).fetchone()["text"]
        )


def test_solo_prose_changes_only_the_first_letter():
    pit = "Duvarın dibinde taze çukurlar var; sayıları sizin sayınız kadar. Sonuncusu yarım."
    assert _solo_prose(pit) == "Duvarın dibinde yeni kazılmış bir çukur var. Yarım kalmış."
    assert _solo_prose("İzlerinizin ucu. SİZE, Siz, izlerinizin") == "İzlerinin ucu. Sana, Sen, izlerinin"


def test_solo_journey_has_no_plural_left_in_the_told_lines():
    book = load_journey()
    label = _solo_prose(book["kalloros"]["choices"][1]["text"])
    assert "Senin camın masada" in label and "‘Bir gün sen de gülersin.’" in label
    assert _solo_prose(book["ilaurea"]["foe"]["bars"]).startswith("Kürek, defterle arana iniyor.")
    back = book["saltholm"]["returns"]["kok-kapisi"]["after"]["spared"]
    assert "ayak izlerine bakıyor" in _solo_prose(back) and "Siz bıraktınız" in _solo_prose(back)
