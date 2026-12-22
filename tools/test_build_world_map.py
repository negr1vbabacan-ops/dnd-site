"""Harita sayfalarda güncel ve bağlantıları gerçek bölümlere gidiyor."""

import re

import build_world_map as world_map


def test_pages_hold_the_current_map():
    for path, page in world_map.PAGES.items():
        assert world_map.build(page) in path.read_text(encoding="utf-8"), path.name


def test_every_land_links_to_its_section():
    regions = (world_map.PROJECT / "site" / "bolgeler.html").read_text(encoding="utf-8")
    links = re.findall(r'<a href="#(\w+)"', world_map.build(""))
    assert len(links) == 6
    assert all(f'id="{name}"' in regions for name in links)


def test_map_art_is_present_and_served():
    assert (world_map.PROJECT / "art" / "world-map.jpg").stat().st_size > 100_000
    assert '"world-map.jpg"' in (world_map.PROJECT / "room_app.py").read_text(encoding="utf-8")
