"""Yolun dışındaki resim: oyuncunun sözü önce gelir, emin olunamazsa resim seçilmez."""

import pytest
from elsewhere import ARTS, picture

from room_app import SCENE_ART_FILES


def art(said, told="", region="Veradan"):
    return (picture(said, told, region) or {}).get("art")


@pytest.mark.parametrize(
    ("said", "region", "expected"),
    [
        ("dama tırmanıyorum", "Veradan", "dis-dam"),
        ("ormana dalıyorum", "Skarvheim", "dis-kis-orman"),
        ("arka sokağa sapıyorum", "Mirzahar", "dis-avlu"),
        ("sokaktan geçip mahzene iniyorum", "Veradan", "dis-mahzen"),
        ("çatıya çıkmaya çalışıyorum", "Veradan", "dis-dam"),
        ("ormana giriyorum", "Mirzahar", None),
        ("pencereden atlıyorum", "Veradan", None),
    ],
)
def test_the_players_own_word_comes_first(said, region, expected):
    assert art(said, region=region) == expected


def test_the_place_left_behind_is_not_the_picture():
    assert art("ormandan çıkıyorum") is None
    assert art("ormandan çıkıyorum", "Tarlalar başlıyor. Ovanın ucunda bir ışık var.") == "dis-kir"


def test_one_passing_word_or_a_tie_is_not_enough():
    assert art("gidiyorum", "Aşağıda bir sokak var.") is None
    assert art("gidiyorum", "Sokak dar, kaldırım ıslak. Ağaçlar ve yapraklar kıpırdıyor.") is None


def test_the_players_word_beats_the_dms():
    assert art("mezarlığa gidiyorum", "Sokak, meydan, kaldırım, sokak.") == "dis-mezarlik"


def test_every_picture_is_served():
    assert {f"scene-{name}.jpg" for name in ARTS} <= set(SCENE_ART_FILES)
