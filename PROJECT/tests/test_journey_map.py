"""Sisli harita: gidilen yer açılır, adı duyulan yer yalnız ad olarak görünür (journey_map)."""

import journey_map
import pytest
from chapter_book import all_books
from goods import SELLER, wares
from openings import load_openings, opening_for
from srd52 import BACKGROUNDS
from test_journey import close_first
from test_srd52 import form
from test_story_after import Table

from game_store import Scene
from room_app import SCENE_ART_FILES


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
    journey_map.choose(table.store, table.scene, "off")
    assert table.view()["map"] is None and table.view()["map_off"] is True
    table = close_first(tmp_path, table=table)
    assert table.view()["map"] is None  # seçim yeni bölümde de sürer
    journey_map.choose(table.store, table.scene, "open")
    assert table.view()["map"]["here"] == "korvath" and table.view()["map_off"] is False


def test_the_castle_has_no_map():
    assert journey_map.projection(Scene("vaelthar", "m", "varnesk", "alley"), {}, ["Korvath"]) is None


def has_map(view):
    return any(item["name"] == "Yol haritası" for item in view["goods"]["items"])


def searching(tmp_path, key="karanlik-gecit", seats=("onur", "guest")):
    """Haritanın bulunacağı masa."""
    table = Table(tmp_path, key, seats=seats)
    journey_map.choose(table.store, table.scene, "found")
    view = table.view()
    assert view["map"] is None and view["map_off"] is True and not has_map(view)
    return table


@pytest.mark.parametrize("key", journey_map.OPENING_SPOTS)
def test_the_rescued_person_hands_over_the_map(tmp_path, key):
    table = searching(tmp_path, key)
    table.finish_opening()
    view = table.view()
    assert has_map(view) and view["map"]["here"] == journey_map.OPENING_SPOTS[key] and not view["map_off"]
    said = [message["text"] for message in view["messages"] if wares()["road_map"]["given"][key] in message["text"]]
    assert len(said) == 1
    friend = table.view("guest")
    assert friend["map"] and not has_map(friend)  # biri taşır, masa birlikte bakar
    assert "taşıyor" in table.store.goods.context(table.scene, "guest", None)["yol_haritasi"]
    assert "yol_haritasi" not in table.store.goods.context(table.scene, "onur", None)


def test_the_fallen_foe_carries_a_map_too(tmp_path):
    table = searching(tmp_path, seats=("onur",))
    table.fight()
    table.say("Haydudun üstünü arıyorum.")
    view = table.view()
    assert view["map"] and has_map(view)
    assert "Kemik düdük" in [item["name"] for item in view["goods"]["items"]]


def test_the_peddler_sells_a_map_only_where_one_is_wanted(tmp_path):
    table = searching(tmp_path)
    table.say("Baldomar, haritan var mı?")
    assert "Yol haritası" in str(table.store.goods.context(table.scene, "onur", last_said(table), near=(SELLER,)))
    table.say("Baldomar, haritayı alıyorum.")
    assert has_map(table.view()) and table.view()["map"] and table.view()["goods"]["purse"].startswith("5 ")
    table.say("Haritayı yere bırakıyorum.")
    assert table.view()["map"] is None  # elden çıkan harita ekrandan da gider

    (tmp_path / "open").mkdir()
    table = Table(tmp_path / "open")
    table.say("Baldomar, haritan var mı?")
    assert "Yol haritası" not in str(table.store.goods.context(table.scene, "onur", last_said(table), near=(SELLER,)))
    table.say("Baldomar, haritayı alıyorum.")
    assert not has_map(table.view())


def last_said(table):
    own = [message["id"] for message in table.store.table_messages(table.scene, "onur") if message["author"] == "onur"]
    return own[-1]


@pytest.mark.parametrize(("background", "carries"), [("iskele_tayfasi", True), ("soldier", False)])
def test_a_pathfinder_starts_with_the_map(tmp_path, background, carries):
    table = Table(tmp_path, seats=("onur", "guest"))
    boost, minor, _ = BACKGROUNDS[background]["abilities"]
    asked = form(name="Asel", background=background, boost=boost, minor=minor, class_skill_1="history")
    table.store.rules.create_character(table.scene, "onur", asked)
    journey_map.choose(table.store, table.scene, "found")
    assert has_map(table.view()) is carries and bool(table.view("guest")["map"]) is carries


def test_a_pathfinder_who_joins_later_brings_the_map(tmp_path):
    table = searching(tmp_path)
    boost, minor, _ = BACKGROUNDS["iskele_tayfasi"]["abilities"]
    asked = form(name="Asel", background="iskele_tayfasi", boost=boost, minor=minor, class_skill_1="history")
    table.store.rules.create_character(table.scene, "guest", asked)
    assert has_map(table.view("guest")) and table.view()["map"]


def test_the_map_stays_at_the_table_when_its_carrier_leaves(tmp_path):
    table = searching(tmp_path)
    table.finish_opening()
    table.store.rules.retire_character(table.scene, "onur", "retired-1")
    assert has_map(table.view("guest")) and table.view("guest")["map"]


def test_old_tables_keep_the_map_they_had():
    assert journey_map.mode({}) == "open" and journey_map.mode({"nomap": True}) == "off"
    assert journey_map.mode({"nomap": False}) == "open"


def test_only_a_place_you_reached_is_described(tmp_path):
    """Tıklanınca açılan metin: gidilen yerin açıklaması gelir, duyulanınki tarayıcıya hiç gitmez."""
    table = close_first(tmp_path)
    known = {place["id"]: place for place in table.view()["map"]["places"]}
    assert "liman kenti" in known["korvath"]["about"] and known["korvath"]["land"] == "Veradan"
    assert known["korvath"]["art"] == "scene-korvath.jpg"
    heard = known["saltholm"]
    assert not {"about", "land", "art"} & set(heard) and "Saltholm" in heard["heard"]
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    reached = next(place for place in table.view()["map"]["places"] if place["id"] == "saltholm")
    assert "tuz ocakları" in reached["about"]


def test_the_journal_no_longer_lists_the_world(tmp_path):
    table = Table(tmp_path)
    reply = table.players["onur"].post(
        "/api/journal",
        json={"panel": "player"},
        headers={"Origin": "http://localhost", "X-Vaelthar-Seat": "fixed/onur"},
    )
    assert reply.status_code == 200, reply.text
    journal = reply.json()
    assert "world_locations" not in journal and "Hollowspire" not in str(journal)


def test_a_heard_place_quotes_only_the_sentence_that_named_it():
    told = ["Yağmur dindi. Selma başını kaldırdı: Hargate'e giden yol kapalı. Sonra sustu.", "Hargate uzak."]
    assert journey_map._about("hargate", False, told) == {"heard": "Selma başını kaldırdı: Hargate'e giden yol kapalı."}
    assert journey_map._about("hargate", False, []) == {"heard": ""}
    long = "Hargate " + "çok uzak " * 60
    assert len(journey_map._about("hargate", False, [long])["heard"]) <= journey_map.SAID_MOST + 1


def test_every_reachable_place_has_a_description():
    for spot in {*journey_map.OPENING_SPOTS.values(), *journey_map.BOOK_SPOTS.values()}:
        shown = journey_map._about(spot, True, [])
        assert shown["about"] and shown["art"] in SCENE_ART_FILES, spot
