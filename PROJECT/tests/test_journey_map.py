"""Sisli harita: gidilen yer açılır, adı duyulan yer yalnız ad olarak görünür (journey_map)."""

import journey_map
import pytest
from chapter_book import all_books
from openings import load_openings, opening_for
from test_journey import close_first
from test_story_after import Table

from game_store import Scene


def spots(view, seen):
    return {place["id"] for place in view["map"]["places"] if place["seen"] is seen}


def test_every_written_place_is_on_the_map():
    assert set(journey_map.BOOK_SPOTS) == set(all_books())
    used = {*journey_map.OPENING_SPOTS.values(), *journey_map.BOOK_SPOTS.values()}
    assert used <= set(journey_map.places())
    for key, spot in journey_map.OPENING_SPOTS.items():
        land = opening_for(Scene("vaelthar", "m", key, "alley"))["region"]
        assert journey_map.places()[spot]["toprak"] == land
    assert set(load_openings()) - set(journey_map.OPENING_SPOTS) == {"varnesk"}


@pytest.mark.parametrize(
    ("said", "known"),
    [
        ("Korvath'a gidelim.", {"korvath"}),
        ("Hallwyn'den gelen bir merhem.", {"hallwyn-manastiri"}),
        ("Karanlık bir oda, dev bir kapı, geçit yok.", set()),
        ("Karanlık Geçit'ten çıktık.", {"karanlik-gecit"}),
        ("Rasathaneye çıkan bir merdiven var.", set()),
        ("Essedeki değil, Esse Adaları.", {"~esse"}),
    ],
)
def test_a_name_is_known_once_it_is_said(said, known):
    assert journey_map._heard(said) == known


def test_the_map_opens_as_the_party_travels(tmp_path):
    table = Table(tmp_path)
    view = table.view()
    assert view["map"]["here"] == "karanlik-gecit" and spots(view, True) == {"karanlik-gecit"}
    assert "saltholm" not in spots(view, False)
    table = close_first(tmp_path, table=table)
    view = table.view()
    assert view["map"]["here"] == "korvath" and spots(view, True) == {"karanlik-gecit", "korvath"}
    assert "saltholm" in spots(view, False)  # izi okudular, oraya henüz gitmediler
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    view = table.view()
    assert view["map"]["here"] == "saltholm" and "saltholm" in spots(view, True)


def test_a_table_from_the_north_reads_the_land_it_stands_in(tmp_path):
    table = close_first(tmp_path, "buz-iskelesi")
    assert not table.view().get("land")
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    assert table.view()["land"] == "Veradan"


def test_a_table_may_start_without_a_map(tmp_path):
    table = Table(tmp_path)
    journey_map.choose(table.store, table.scene, False)
    assert table.view()["map"] is None and table.view()["map_off"] is True
    table = close_first(tmp_path, table=table)
    assert table.view()["map"] is None  # seçim yeni bölümde de sürer
    journey_map.choose(table.store, table.scene, True)
    assert table.view()["map"]["here"] == "korvath" and table.view()["map_off"] is False


def test_the_castle_has_no_map():
    assert journey_map.projection(Scene("vaelthar", "m", "varnesk", "alley"), {}, ["Korvath"]) is None
