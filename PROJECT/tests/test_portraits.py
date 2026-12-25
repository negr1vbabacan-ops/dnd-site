"""Karakter yüzü: yalnız listedeki resim seçilir, dosyası vardır ve sunulur."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from portraits import FACE_SPECIES, PORTRAITS, art_file, fits

from game_store import GameStore, Scene
from room_app import FOE_ART_FILES, ITEM_ART_FILES, create_app


def test_her_yuz_ve_her_yeni_resim_sunulur(tmp_path):
    app = create_app(GameStore(tmp_path / "room.sqlite"), {"onur": "alpha-join", "guest": "bravo-join"})
    client = TestClient(app, base_url="http://localhost")
    for name in (*map(art_file, PORTRAITS), *ITEM_ART_FILES, *FOE_ART_FILES):
        answer = client.get("/art/" + name)
        assert answer.status_code == 200 and answer.headers["content-type"].startswith("image/"), name
        assert (Path(__file__).parents[1] / "art" / name).with_suffix(".webp").is_file(), name


@pytest.mark.parametrize("key", ["", None, "../.env", "npc-darius"])
def test_listede_olmayan_yuz_dosya_adi_olmaz(key):
    assert art_file(key) is None


def test_bir_halkin_yuzu_baska_halka_verilmez():
    from srd52 import SPECIES

    assert FACE_SPECIES.keys() == PORTRAITS.keys()
    for species in SPECIES:
        assert any(fits(face, species) for face in PORTRAITS), species
        assert fits("pc-ork", species) is (species == "orc")
        assert fits("img-11", species) is (species == "elf")
        assert fits("img-06", species) is (species == "tiefling")
    assert not fits("pc-defterli", "orc") and fits("pc-defterli", "human")
    # "Kurt halkı" ork kurallarıyla oynar ama ork değildir.
    assert not fits("pc-ork", "orc", "Kurt halkı") and fits("pc-defterli", "orc", "Kurt halkı")


def test_sunucu_halka_uymayan_yuzu_kaydetmez(tmp_path):
    from rules_room import CharacterError
    from test_srd52 import form

    store = GameStore(tmp_path / "game.sqlite")
    scene = Scene("vaelthar", "masa", "karanlik-gecit", "alley")
    with pytest.raises(CharacterError, match="halkına uymuyor"):
        store.rules.create_character(scene, "onur", form(portrait="pc-ork"))
