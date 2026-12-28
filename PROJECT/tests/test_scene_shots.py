"""Masa başka yere geçince resim değişir: sözü DM'in anlatımı doğrular, emin olunamazsa sahnenin resmi durur."""

import pytest
from elsewhere import TERRAINS
from scene_shots import shot


def table(*lines, region="Veradan", arrivals=(), opening=""):
    """Satırlar sırayla; "DM:" ile başlayan DM'indir."""
    messages = [
        {"id": n, "author": "dm" if line.startswith("DM:") else "onur", "text": line.removeprefix("DM:").strip()}
        for n, line in enumerate(lines, 1)
    ]
    return (shot(messages, region, frozenset(arrivals), opening) or {}).get("art")


@pytest.mark.parametrize(
    ("said", "told", "expected"),
    [
        ("Dama tırmanıyorum.", "Kiremitler ayağının altında kayıyor, bacadan duman yükseliyor.", "dis-dam"),
        ("Mahzene iniyoruz.", "Mahzenin havası ağır; fıçılar duvar boyunca dizili.", "dis-mahzen"),
        ("Dama tırmanıyorum.", "Merdiven ıslak, Selma kolundan tutup seni geri çekiyor.", None),
        ("Dama tırmansam ne olur?", "Dam ıslak, düşebilirsin.", None),
        ("Mahzende ne var?", "Mahzende fıçılar var.", None),
        ("“Mezarlığa gidiyorum” dedi babam.", "Mezarlık sözü Darius'u susturuyor.", None),
        ("Selma'yı takip ediyorum.", "Selma önden yürüyor. Dar bir sokağa sapıyorsunuz.", "dis-sokak"),
        ("Onunla yürüyorum.", "Merdivenin sonunda mahzenin içine iniyorsunuz.", "dis-mahzen"),
        ("Bekliyorum.", "Selma, “Mahzene iniyorsunuz, sessiz olun” diyor.", None),
        ("Bekliyorum.", "Mahzene mi iniyorsunuz?", None),
    ],
)
def test_the_picture_follows_the_story(said, told, expected):
    assert table(said, "DM: " + told) == expected


def test_the_picture_waits_for_the_answer_and_stays_until_the_table_leaves():
    down = ("Mahzene iniyorum.", "DM: Mahzen karanlık.")
    assert table("Mahzene iniyorum.") is None
    assert table(*down, "Fıçıya bakıyorum.", "DM: İçi boş.") == "dis-mahzen"
    assert table(*down, "Mahzenden çıkıyorum.", "DM: Yağmur yüzüne vuruyor.") is None
    assert table(*down, "Geri dönüyorum.", "DM: Selma kapıda bekliyor.") is None
    assert table(*down, "Dama çıkıyorum.", "DM: Damın üstü rüzgârlı.") == "dis-dam"


def test_a_new_chapter_ends_the_detour():
    lines = ("Mahzene iniyorum.", "DM: Mahzen karanlık.", "DM: Yol üç gün sürdü.")
    assert table(*lines, arrivals=(3,)) is None


def test_a_land_without_that_picture_keeps_its_own():
    assert table("Ormana giriyorum.", "DM: Ağaçlar sıklaşıyor.", region="Mirzahar") is None


@pytest.mark.parametrize(
    ("going", "told", "region", "opening"),
    [
        ("Dama tırmanıyorum.", "Dam ıslak.", "Veradan", "karanlik-gecit"),  # değirmenin damından kent görünmez
        ("Avluya çıkıyorum.", "Avlu ıslak.", "Veradan", "karanlik-gecit"),
        ("Kıyıya iniyorum.", "Kıyı çamurlu.", "Veradan", ""),  # resimde kar ve fiyort var
        ("Mağaraya giriyorum.", "Mağara kuru.", "Drael", "kul-firtinasi"),  # resimde şelale var
        ("Mezarlığa gidiyorum.", "Mezarlık karlı.", "Skarvheim", "buz-iskelesi"),
    ],
)
def test_a_picture_with_the_wrong_weather_or_place_never_shows(going, told, region, opening):
    assert table(going, "DM: " + told, region=region, opening=opening) is None


def test_camels_only_in_the_desert_land():
    assert {land for t in TERRAINS for land, art in t.lands.items() if art == "dis-avlu"} == {"Mirzahar"}
    assert "dis-avlu" not in {t.art for t in TERRAINS}


def test_opening_texts_do_not_move_the_table():
    from openings import load_openings, opening_text

    for opening in load_openings().values():
        assert shot([{"id": 1, "author": "dm", "text": opening_text(opening)}], opening["region"]) is None
