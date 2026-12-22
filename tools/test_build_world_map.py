"""Harita sayfalarda güncel, iki harita aynı adları kullanıyor ve bağlantılar gerçek sayfalara gidiyor."""

import json
import re

import build_world_map as world_map
from world_map_places import JOURNEYS, LANDS, PLACES

PROJECT = world_map.PROJECT


def test_pages_hold_the_current_map():
    for path, page in world_map.PAGES.items():
        assert world_map.build(page) in path.read_text(encoding="utf-8"), path.name


def test_both_maps_read_the_current_places():
    assert (world_map.DATA / "yerler.json").read_text(encoding="utf-8") == world_map.data()


def test_every_land_links_to_its_section():
    regions = (PROJECT / "site" / "bolgeler.html").read_text(encoding="utf-8")
    links = re.findall(r'<a href="#(\w+)"', world_map.build(""))
    assert len(links) == 6
    assert all(f'id="{name}"' in regions for name in links)


def test_every_place_has_its_wiki_page():
    wiki = PROJECT / "site" / "wiki" / "mekanlar"
    keys = [place[0] for place in PLACES]
    assert len(keys) == len(set(keys))
    for key in [*keys, *(name.lower() for name in LANDS)]:
        if key.startswith("~"):
            continue
        page = (wiki / f"{key}.html").read_text(encoding="utf-8")
        assert re.search(rf'href="/harita/#(yer-)?{key}"', page), key
    assert all(place[2] in LANDS for place in PLACES)
    assert {end for journey in JOURNEYS for end in journey[:2]} <= set(keys)


def test_each_close_up_names_every_place_of_its_land():
    views = json.loads(world_map.data())["cizim"]
    for land in LANDS:
        named = {label["id"] for label in views[land.lower()]["adlar"]}
        # kıyıdan uzak adalar kendi toprağının yakın planına sığmayabilir; bütün kıtada görünürler
        missing = {p[0] for p in PLACES if p[2] == land} - named
        assert not missing, (land, missing)


def test_map_art_is_present():
    for view in json.loads(world_map.data())["cizim"].values():
        assert (PROJECT / "art" / view["resim"]).stat().st_size > 100_000
