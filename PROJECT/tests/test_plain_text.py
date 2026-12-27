"""Hiç D&D oynamamış oyuncunun gördüğü yazıda geliştirici notu, iç kod ya da hata kodu bulunmaz."""

import re
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
PAGES = sorted((PROJECT / "site").rglob("*.html"))
NOTES = re.compile(
    r"\(öneri|\(yorum|kanon|\b(?:DX|KN|YH|LB)\d|\bTTS\b|\.py\b|DM kapsam|oyuncuya kapalı|Bu sayfaya bağlananlar", re.I
)
JARGON = re.compile(r"\(OOC\)|sunucu tanıması|tarayıcı tanıması|sağlayıcı|istek anahtarı|büyü yuvası|\bRMS\b", re.I)
STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"')


def visible(page):
    text = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", page.read_text(encoding="utf-8"), flags=re.S)
    return re.sub(r"<[^>]+>", " ", text)


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(PROJECT).as_posix())
def test_world_pages_carry_no_developer_notes(page):
    assert not NOTES.search(visible(page))


@pytest.mark.parametrize("name", ["room.js", "room-mic.js", "room-voice.js", "room-stage.js", "room-record.js"])
def test_table_messages_carry_no_internal_words(name):
    source = (PROJECT / name).read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith(("//", "/*", "*")))
    assert [text for text in STRING.findall(code) if JARGON.search(text)] == []


def test_table_page_carries_no_internal_words():
    assert not JARGON.search(visible(PROJECT / "room.html"))
