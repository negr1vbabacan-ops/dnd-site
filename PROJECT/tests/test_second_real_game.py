"""27.12 öğlen: ikinci gerçek oyundaki sözler. Sorunun her parçası, ilerleyen sahne, Perception zarı (simüle)."""

import json

import pytest
from adventure import StoryState
from npc_profiles import name_note
from openings import load_openings
from player_intent import narration_oversteps, scene_entities
from plot import ROLES, beat_every, completed, corrects, last_way, load_plots, pieces, plot_for, search_only, unsure
from reflex import words
from roll_intent import detect, searches
from test_plain_questions import play
from test_story_after import Table
from voice_output import voice_segments

from game_store import Scene

PASSAGE = Scene("vaelthar", "camp", "karanlik-gecit", "alley")
PEOPLE = scene_entities(PASSAGE, False)
WHO = "Selma sen kimsin? Burada neler oluyor?"


def scene_of(key):
    return Scene("vaelthar", "camp", key, "alley")


# ------------------------------------------------------------------ sorunun her parçası


@pytest.mark.parametrize(
    ("text", "count"),
    [
        (WHO, 2),
        ("Selma sen kimsin burada neler oluyor", 2),  # mikrofon noktalama yazmadı
        ("Adın ne? Ne istiyorsun? Neredeyiz?", 3),
        ("Sen kimsin?", 0),
        ("Feneri alıyorum. Yağmur dindi.", 0),
    ],
)
def test_sozdeki_sorular_ayrilir(text, count):
    assert len(pieces(text)) == count


def test_yalniz_adini_soyleyen_kisi_olani_da_anlatir():
    reply = 'Selma manivelayı rayın dişlisine dayıyor. "Selma benim," der.'
    decision, seen = play(WHO, reply, intent="npc_speech", target="guard_selma", adventure=StoryState())
    assert len(seen) == 1  # tamamlamak ikinci model çağrısı istemez
    assert decision.narration.startswith(reply) and "içeride bir yolcu kaldı" in decision.narration
    assert {actor for actor, *_ in voice_segments(decision.narration, PASSAGE)} == {"dm", "guard_selma"}
    assert seen[0]["sorunun_parcalari"] == ["Selma sen kimsin?", "Burada neler oluyor?"]
    assert "Yalnız adla bitirmez" in name_note("Selma")


def test_olani_zaten_anlatan_cevap_uzatilmaz():
    reply = 'Selma kapağa yaslanıyor. "Ben Selma. Dere taştı, yolcu içeride kaldı, kapağı kapatacağım."'
    decision, _ = play(WHO, reply, intent="npc_speech", target="guard_selma", adventure=StoryState())
    assert decision.narration == reply


def test_dm_e_sorulan_olay_anlatici_sesiyle_tamamlanir():
    decision, seen = play("Neler oluyor burada?", "Yağmur kapağa vuruyor.", adventure=StoryState())
    assert plot_for(PASSAGE)["now"] in decision.narration and '"' not in decision.narration
    assert seen[0]["gidisat"]["wants"].startswith("Selma ")
    again = completed("Yağmur sürüyor.", "Neler oluyor?", PASSAGE, heard=[decision.narration])
    assert again == "Yağmur sürüyor."  # aynı cümle iki kez söylenmez


def test_kisi_yalniz_kendi_bildigini_soyler():
    worker = next(entity for entity in PEOPLE if entity.id == "worker_mill")
    told = completed("İşçi omuz silkiyor.", "Neler oluyor?", PASSAGE, worker)
    assert "bilmiyorum" in told and "boğulur" not in told
    bandit = next(entity for entity in PEOPLE if entity.id.startswith("opponent_"))
    assert completed("Haydut susuyor.", "Neler oluyor?", PASSAGE, bandit) == "Haydut susuyor."


def test_duzeltmeye_rastgele_kisi_degil_dm_karsilik_verir():
    line = "Eski bakım geçidinden değil."
    assert corrects(line, PEOPLE) and not corrects("Selma, o değil.", PEOPLE) and not corrects("Orası değil mi?")
    reply = 'Darius pası siliyor. "Eski geçit değilse bile su kapıya dayanmak üzere."'
    decision, seen = play(line, reply, intent="open", target="companion_darius", adventure=StoryState())
    assert decision.narration == "Tamam, orası değil." and "düzeltiyor" in seen[0]["soz_kapsami"]


def test_gideyim_mi_sorusu_havada_kalmaz():
    assert unsure("Gideyim mi?") and unsure("Kapıyı açayım mı?") and not unsure("Gidiyorum.")
    away = "Elinde fenerle koşan işçi nefes nefese kalıyor."
    decision, seen = play("Gideyim mi?", away, away, adventure=StoryState())
    assert decision.narration == f"Karar senin. {away}" and len(seen) == 2
    good = "Karar sende. Gidersen geçidin sesi arkanda kalır, kalırsan su yaklaşır."
    decision, seen = play("Gideyim mi?", good, adventure=StoryState())
    assert decision.narration == good and len(seen) == 1


def test_oyuncunun_gittigi_yer_unutulmaz():
    way = "Aşağı inmiyorum merdivenlerden, çalılıkların arasına gitmek istiyorum."
    assert last_way([way, "Etrafta canavar var mı?"]) == way and last_way(["Aşağı inmiyorum."]) is None
    _, seen = play(
        "Oradaki şeye dokunuyorum.",
        "Dallar ıslak ve soğuk.",
        intent="action",
        adventure=StoryState(),
        own_lately=(way,),
    )
    assert seen[0]["oyuncunun_son_yeri"] == way


# ------------------------------------------------------------------ olay örgüsü


def test_her_acilisin_gidisati_yazili():
    assert set(load_plots()) == set(load_openings())
    for key in load_openings():
        plot = plot_for(scene_of(key))
        lines = [plot["now"], plot["wants"], plot["else"], *plot["beats"], *plot["says"].values(), plot["found"]]
        assert set(plot["says"]) == set(ROLES) and len(plot["beats"]) == (0 if key == "varnesk" else 3)
        for line in lines:
            assert "{" not in line and not any(char.isdigit() for char in line), line
            assert not narration_oversteps(line, uncommitted=True), line


def test_sahne_oyuncu_yalniz_konussa_da_ilerler(tmp_path):
    table = Table(tmp_path, dm=lambda turn: f"Dal {len(table.turns)} kez çıtırdıyor.")
    plot = plot_for(table.scene)
    for number in range(beat_every(2) - 1):
        table.say(f"Çalıların kokusu güzel, sayı {number}.")
    assert plot["beats"][0] not in table.heard()
    table.say("Yağmur ne kadar da ince.")
    assert table.heard()[-1] == plot["beats"][0]
    assert table.view()["adventure"]["message"] == plot["else"]
    for number in range(2 * beat_every(2)):
        table.say(f"Taşlara bakıyorum, sayı {number}.")
    heard = table.heard()
    pressure = load_openings()["karanlik-gecit"]["pressure"]
    assert heard.index(pressure[0]) < heard.index(plot["beats"][1])
    for number in range(4 * beat_every(2)):
        table.say(f"Buluta bakıyorum, sayı {number}.")
    assert table.store.adventure.snapshot(table.scene)[0].ending == "flooded"


def test_masaya_sorulan_soz_zamani_ilerletmez(tmp_path):
    table = Table(tmp_path, dm="İyiyim, sen nasılsın?")
    for _ in range(6):
        table.say("DM nasılsın?")
    assert table.store.adventure.snapshot(table.scene)[0].idle == 0


def test_eski_kayit_acilir():
    assert StoryState(**json.loads('{"pressure": 1, "tries": 2}')).beat == 0
    assert beat_every(1) < beat_every(2) < beat_every(3)


# ------------------------------------------------------------------ Perception


@pytest.mark.parametrize(
    ("text", "rolls"),
    [
        ("Etrafımızda hiç canavar var mı?", True),
        ("Bizi izleyen biri var mı?", True),
        ("Takip ediliyor muyuz?", True),
        ("Burada tuzak var mı acaba?", True),
        ("Tuzak arıyorum.", True),
        ("Etrafıma bakıyorum. Ne görüyorum?", False),
        ("Burada kimler var?", False),
        ("Bu dünyada canavar var mı?", False),
        ("Canavar gibi açım.", False),
    ],
)
def test_belirsiz_arayis_ile_duz_bakis_ayrilir(text, rolls):
    assert searches(text) == rolls
    if rolls:
        assert detect(text).skill == "perception" and not detect(text).explicit


def test_canavar_sorusu_zari_oyuncunun_onune_getirir(tmp_path):
    lines = ["Yakında yaratık yok. Bir dal çıtırdıyor.", "Çamurda bir çizme izi parlıyor."]
    table = Table(tmp_path, dm=lambda turn: lines[min(len(table.turns), 2) - 1])
    reply = table.say("Etrafımızda hiç canavar var mı?")
    assert "roll_note" not in reply
    assert table.store.rules.pending_check(table.scene, "onur")["skill"] == "perception"
    assert table.turns[0].pending_check
    table.check(18)
    assert table.turns[-1].resolved_check["gercek"] == plot_for(table.scene)["found"]


def test_tutmayan_arayis_yanlis_kanaat_verir(tmp_path):
    table = Table(tmp_path, dm="Dallar sallanıyor.")
    table.say("Bizi izleyen var mı?")
    table.check(2)
    assert table.turns[-1].resolved_check["inanc"] == plot_for(table.scene)["missed"]


@pytest.mark.parametrize("text", ["Selma, burada canavar var mı?", "Etrafıma bakıyorum. Ne görüyorum?"])
def test_kisiye_soru_ve_duz_bakis_zar_acmaz(tmp_path, text):
    table = Table(tmp_path, dm='Selma başını sallıyor. "Görmedim."')
    table.say(text)
    assert table.store.rules.pending_check(table.scene, "onur") is None


def test_zardan_once_sonuc_soylenmez():
    assert search_only("Yakında yaratık yok. Bir dal çıtırdıyor.") == "Bir dal çıtırdıyor."
    assert "zarında" in search_only("Etrafta yalnızca karanlık gölgeler var.")
    decision, _ = play(
        "Etrafımızda hiç canavar var mı?",
        "Çalıların arasında yaratık adına yalnızca karanlık gölgeler var. Bir dal çıtırdıyor.",
        adventure=StoryState(),
        pending_check={"label": "Perception (Wisdom)", "origin": "player"},
    )
    assert words(decision.narration) == "bir dal citirdiyor"
