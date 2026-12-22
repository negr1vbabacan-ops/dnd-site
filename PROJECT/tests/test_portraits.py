"""Karakter yüzü: yalnız listedeki resim seçilir, dosyası vardır ve sunulur."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from portraits import PORTRAITS, art_file

from game_store import GameStore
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
