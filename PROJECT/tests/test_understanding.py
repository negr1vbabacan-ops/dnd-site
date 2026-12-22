"""Oyuncunun sözünü anlama: söz setleri, yanlış tetiklenmeyen sözler ve mikrofon karşılaştırması. Model çağrısı yok."""

import sqlite3
import sys
from pathlib import Path

import pytest
from combat_intent import fight_target
from player_intent import declared_echoes, narration_oversteps, resolve, scene_entities
from reflex import words
from test_plain_questions import play
from turkish_speech import moves_in

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import mic_report  # noqa: E402
from understanding_report import CONTROL, CORPUS, lines, understood  # noqa: E402

ENTITIES = scene_entities("alley", False)
EVERY = [pair for path in (CORPUS, CONTROL, mic_report.SPOKEN) for pair in lines(path)]


@pytest.mark.parametrize(("meaning", "said"), EVERY)
def test_oyun_sozu_dogru_anlar(meaning, said):
    right, got = understood(meaning, said)
    assert right, got


@pytest.mark.parametrize(
    "said",
    [
        *("Yardım edin", "Adım Kaan", "Hazırım", "Artık yeter", "evdeydim", "Selma'nın gözleri kızarmış"),
        *("Kapağın altındaki adam", "İnmedim", "Kimse yok galiba", "Haydut kaçıyor"),
    ],
)
def test_hamle_olmayan_soz_hamle_sayilmaz(said):
    intent = resolve(said, ENTITIES)
    assert intent.kind == "open" and not intent.attack and fight_target(said, ENTITIES) is None


@pytest.mark.parametrize(
    "said", ["Selma'ya bakıyorum", "Selma'nın verdiği haritaya bakıyorum", "Selma'ya su verdim", "Kendime yumruk attım"]
)
def test_kisi_anilan_hamle_ne_konusma_ne_saldiri(said):
    assert resolve(said, ENTITIES).kind == "action" and fight_target(said, ENTITIES) is None


def test_gecmis_zamanli_hamle_geri_anlatilabilir_baskasi_eklenemez():
    echoes = declared_echoes("Merdivenden indim, kapağa baktım")
    assert not narration_oversteps("Merdivenden iniyorsun; kapağa bakıyorsun.", echoes=echoes)
    assert narration_oversteps("Çanın ipini çekiyorsun.", echoes=echoes)


def test_iki_hamle_dm_e_soylenir():
    both = "Feneri yakıyorum sonra aşağı bakıyorum"
    assert moves_in(words(both)) == 2 and moves_in(words("Aşağı bakıyorum")) == 1
    _, seen = play(both, "Fitil tutuşuyor, aşağıda su parlıyor.", intent="action")
    assert "sirali_hamle_kapsami" in seen[0]
    _, seen = play("Aşağı bakıyorum", "Aşağıda kara su parlıyor.", intent="action")
    assert "sirali_hamle_kapsami" not in seen[0]


def test_mikrofon_raporu_kaydi_yalniz_okur(tmp_path, capsys):
    path = tmp_path / "oyun.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE table_messages (id INTEGER PRIMARY KEY, author TEXT, text TEXT)")
        said = [
            "Feneri kaldırıp kapının arkasına bakıyorum",
            "Burası neresi etrafta kim var",
            "Su neden bu kadar yüksek",
        ]
        db.executemany("INSERT INTO table_messages(author,text) VALUES ('onur',?)", [(line,) for line in said])
        db.execute("INSERT INTO table_messages(author,text) VALUES ('dm','Acaba geri mi dönsek?')")
    before = path.read_bytes()
    assert mic_report.main(["--db", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Kayda geçen cümle : 3/10" in out and "Doğru anlaşılan   : 3/10" in out and "sözcük 4/5" in out
    assert path.read_bytes() == before
    assert mic_report.main(["--db", str(tmp_path / "yok.sqlite")]) == 1
