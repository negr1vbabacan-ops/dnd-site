"""Ayrılınan şey yer değil sözse, kararsa ya da fikirse oyuncu yerinden kıpırdamaz."""

import pytest
from test_party import Party

FIGURATIVE = [
    "Sözümden dönüyorum.",
    "Tilda, sana verdiğim sözden dönüyorum.",
    "Yeminimden dönüyorum.",
    "Kararımdan vazgeçip dönüyorum.",
    "Kararımdan döndüm artık.",
    "Dönüyorum sözümden.",
    "Bu fikirden hemen çıkıyorum.",
    "Anlaşmamızdan çekilip çıkıyorum.",
    "Yola çıkma kararımdan dönüyorum.",
    "Eski planıma dönüyorum.",
    "Asıl konuya geçiyorum.",
    "Derin düşüncelere dalıyorum.",
    "Seninle iddiaya giriyorum.",
    "Uykuya dalıyorum.",
    "Arkadaşıma verdiğim sözden dönüyorum.",
]
WALKS = [
    "Işıklı kapıdan içeri giriyorum.",
    "Taş basamaklardan sura çıkıyorum.",
    "Sura çıkıyorum.",
    "Salona giriyorum.",
    "Ormana giriyorum.",
    "Kaleden çıkıyorum.",
    "Kaleden ayrılıyorum.",
    "Köprüden geçiyorum.",
    "Köye gidiyorum.",
    "Çalıların arasından süzülüyorum.",
    "Karanlığa karışıyorum.",
    "Bataklıktan geçiyorum.",
    "Ağaçlıktan geçip gidiyorum.",
    "Nehirden karşıya geçiyorum.",
    "Dışarı çıkıyorum.",
    "Yola devam ediyorum.",
    "Tepeye tırmanıyorum.",
    "Kuzeye yürüyorum.",
    "Pencereden atlıyorum.",
    "Sözümden dönüyorum ve sura çıkıyorum.",
    "Sözümden dönüp sura çıkıyorum.",
    "Kararımdan vazgeçip sura çıkıyorum.",
    "Planımızı bırakıp ormana giriyorum.",
    "Sözümü tutup sura çıkıyorum.",
    "Ansel'in yanına gidiyorum.",
    "Ben sura çıkıyorum, sözümden dönmüyorum.",
    "Sura çıkıyorum sözümden dönmüyorum.",
    "Sözümden dönmüyorum, sura çıkıyorum.",
]


def after(path, line):
    """Sözden sonra oyuncunun yeri: (yer, kendi yolu)."""
    party = Party(path, 2)
    party.say("onur", line)
    with party.store._transaction() as db:
        own = party.store.vision._state(db, party.scene).get("where", {}).get("onur", {})
    return own.get("at", "avlu"), bool(own.get("off"))


@pytest.mark.parametrize("line", FIGURATIVE)
def test_leaving_a_promise_is_not_leaving_the_place(tmp_path, line):
    assert after(tmp_path, line) == ("avlu", False)


@pytest.mark.parametrize("line", WALKS)
def test_real_walks_still_walk(tmp_path, line):
    assert after(tmp_path, line) != ("avlu", False)


@pytest.mark.parametrize("line", [line for line in WALKS if "sura çık" in line.lower()])
def test_a_walk_beside_a_broken_word_reaches_its_place(tmp_path, line):
    assert after(tmp_path, line) == ("sur", False)


def test_the_friend_elsewhere_is_not_joined_by_breaking_a_word(tmp_path):
    party = Party(tmp_path, 2)
    party.say("guest", "Sura çıkıyorum.")
    party.say("onur", "Arkadaşıma verdiğim sözden dönüyorum.")
    assert party.place("onur") == "avlu"
