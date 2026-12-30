"""27.12 akşam: "olay örgüsünü henüz kuramıyor". Asıl karar gerçekten olur, hikâye oyuncuyu bekletmez (simüle)."""

import pytest
from adventure import Adventure, StoryState
from chapter_book import load_chapters, road_ahead
from openings import load_openings, opening_for
from own_past import seeks
from player_intent import narration_oversteps, scene_entities
from plot import beat_every, chooses, direction, load_plots, plot_for
from test_plain_questions import play
from test_story_after import Table

from game_store import Scene

HARBOR = Scene("vaelthar", "camp", "yanan-rihtim", "alley")
CROWD = scene_entities(HARBOR, False)
DECIDED = {
    "karanlik-gecit": "Kapağı kapatıyorum.",
    "buz-iskelesi": "Zinciri kaldırıyorum.",
    "kok-kapisi": "Kapıyı bağlıyorum.",
    "kirik-mercek": "Kepenkleri indiriyorum.",
    "yanan-rihtim": "Halatı kesiyorum.",
    "kul-firtinasi": "Kapıyı kapatıyorum.",
}


def table_at(tmp_path, key="yanan-rihtim"):
    table = Table(tmp_path, key=key, dm=lambda turn: f"Rüzgâr {'yine ' * (len(table.turns) % 5)}esiyor.")
    return table


def story(table):
    return table.store.adventure.snapshot(table.scene)[0]


# ------------------------------------------------------------------ asıl karar


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("Halatı kesiyorum.", "do"),
        ("Halatı kes dedi ama dinlemedim.", None),
        ("Halatı kes diyen kimdi", None),
        ("Halatı kesiyorum demedim", None),
        ("“Halatı kesiyorum”", None),
        ("Halatı kesiyorum yok vazgeçtim", None),
        ("Halatı kesiyorum ama önce bekle", None),
        ("Halatı kesiyor muyum", None),
        ("Halatı kesiyorum doğru mu", None),
        ("Nesvar, ekmeği kes!", None),
        ("Halatı kes diye bağırdı", None),
        ("Halatı kesiyorum, gemi kaçsın diye", "do"),
        ("Halatı kesiyorum, durma", "do"),
        ("Nesvar, halatı kes!", "do"),
        ("Nesvar'a halatı kesmesini söylüyorum.", "do"),
        ("Keselim şu halatı.", "do"),
        ("Halatı kesersem ne olur?", None),
        ("Halatı kesersem tercüman gider.", None),
        ("Halatı kesmeden önce ambara bakıyorum.", None),
        ("Halatı keseyim mi?", None),
        ("Ekmeği kesiyorum.", None),
        ("Halata tutunuyorum.", None),
        ("Halatı kesme!", "hold"),
        ("Nesvar, bekle, tercümanı çıkaracağım.", "hold"),
        ("Orlim, bekle.", None),
    ],
)
def test_karar_sozu_ayrilir(text, what):
    assert chooses(text, HARBOR, CROWD) == what


@pytest.mark.parametrize("text", ["Evet seni duyuyorum", "Evet ama önce bekle", "Ekmeği kesiyorum", "Halatı kes dedi"])
def test_bekleyen_karara_ilgisiz_soz_onay_olmaz(text):
    assert chooses(text, HARBOR, CROWD, sworn=True) != "do"


@pytest.mark.parametrize(
    "text", ["Evet, kesiyorum.", "Kes.", "Kesiyorum işte", "Evet, eminim, kesiyorum", "Evet, istiyorum"]
)
def test_dogal_teyit_nesneyi_yinelemeden_gecer(text):
    assert chooses(text, HARBOR, CROWD, sworn=True) == "do"


def test_bekle_teyidi_dusurur(tmp_path):
    table = table_at(tmp_path)
    table.say("Halatı kesiyorum.")
    table.say("Evet ama önce bekle.")
    table.say("Evet.")
    assert not story(table).vow and not story(table).ending


def test_ayni_istek_teyit_olmaz(tmp_path):
    table = table_at(tmp_path)
    body = {"request_key": "ilk", "text": "Halatı kesiyorum"}
    first = table.post("/table", body)
    assert first.status_code == 200 and table.heard()[-1] == plot_for(HARBOR)["choice"]["asks"]
    before, heard = story(table), table.heard()
    assert table.post("/table", body).json() == first.json()
    assert story(table) == before and table.heard() == heard and not table.turns
    table.say("Evet")
    assert story(table).ending == "withdrawn"
    heard = table.heard()
    assert table.post("/table", body).json() == first.json()
    assert table.heard() == heard and not table.turns


def test_yol_arkadasi_yokken_anlatici_sorar(tmp_path):
    table = table_at(tmp_path, "kul-firtinasi")
    companion = opening_for(table.scene)["companion"]
    table.store.adventure.downed = lambda db, scene: {companion}
    table.say("Kapıyı kapatıyorum")
    assert not story(table).ending and not table.turns
    assert table.heard()[-1] == plot_for(table.scene)["choice"]["truth"] + " Emin misin?"
    table.say("Evet")
    assert story(table).ending == "withdrawn"


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("buz-iskelesi", "Zinciri değil, çantayı kaldırıyorum"),
        ("kirik-mercek", "Kepenkleri indiriyorum… iptal!"),
        ("yanan-rihtim", "«Evet»"),
        ("yanan-rihtim", "Neden halatı kesiyorum"),
    ],
)
def test_kararsiz_soz_teyit_olmaz(tmp_path, key, text):
    table = table_at(tmp_path, key)
    table.say(DECIDED[key])
    table.say(text)
    assert not story(table).ending and not story(table).vow
    assert chooses(text, table.scene) != "do"


@pytest.mark.parametrize("text", ["Evet, ben bağlıyorum", "Evet, onaylıyorum"])
def test_acik_teyit_gecer(tmp_path, text):
    table = table_at(tmp_path, "kok-kapisi")
    table.say("Kapıyı bağlıyorum")
    table.say(text)
    assert story(table).ending == "withdrawn"


def test_eski_karar_yuklenir():
    assert Adventure.read({"state": "{}"}) == StoryState()
    assert Adventure.read({"state": '{"vow": "onur"}'}).vow == "onur"


@pytest.mark.parametrize("seat", ["onur", "guest"])
def test_iki_oyuncu_kendi_kararini_teyit_eder(tmp_path, seat):
    table = table_at(tmp_path)
    table.sit("guest")
    table.say("Halatı kesiyorum.")
    table.say("Evet", "guest")
    assert story(table).vow == "onur" and not story(table).ending
    table.say("Halatı kesiyorum.", "guest")
    assert story(table).vow == "guest" and not story(table).ending
    table.say("Evet, eminim.", seat)
    assert story(table).ending == "withdrawn" and story(table).vow == seat


@pytest.mark.parametrize("text", ["Vazgeçtim.", "Orlim, tercümanın adı ne?"])
def test_baskasinin_teyidi_korunur(tmp_path, text):
    table = table_at(tmp_path)
    table.sit("guest")
    table.say("Halatı kesiyorum.")
    table.say("Halatı kesiyorum.", "guest")
    table.say(text, "guest")
    table.say("Evet", "guest")
    assert not story(table).ending
    table.say("Evet", "onur")
    assert story(table).ending == "withdrawn" and story(table).vow == "onur"


@pytest.mark.parametrize("key", DECIDED)
def test_asil_karar_once_bedelini_gosterir_sonra_olur(tmp_path, key):
    table, rule = table_at(tmp_path, key), plot_for(Scene("vaelthar", "camp", key, "alley"))["choice"]
    table.say(DECIDED[key])
    assert table.heard()[-1] == rule["asks"] and not story(table).ending and not table.turns
    table.say("Evet, eminim.")
    assert story(table).ending == "withdrawn" and any(rule["did"] in line for line in table.heard())
    assert load_chapters()[key]["hook"]["withdrawn"] in story(table).ending_text


def test_vazgecen_oyuncu_sure_kazanir_ama_bir_kez(tmp_path):
    table, rule = table_at(tmp_path), plot_for(HARBOR)["choice"]
    table.say("Halatı kesiyorum.")
    table.say("Hayır, dur.")
    assert table.heard()[-1] == rule["holds"] and not story(table).vow
    table.say("Nesvar, halatı kesme!")
    assert table.heard().count(rule["holds"]) == 1 and len(table.turns) == 1  # ikinci kez DM karşılar


def test_soz_degistiren_oyuncu_karari_vermis_sayilmaz(tmp_path):
    table = table_at(tmp_path)
    table.say("Halatı kesiyorum.")
    table.say("Orlim, tercümanın adı ne?")
    assert not story(table).ending and len(table.turns) == 1
    table.say("Evet")
    assert not story(table).ending and not story(table).vow


# ------------------------------------------------------------------ hikâye oyuncuya gelir


def test_yol_arkadasi_yardim_ister_son_kendiliginden_gelir(tmp_path):
    table, plot = table_at(tmp_path), plot_for(HARBOR)
    limit = beat_every(2, 0) + len(plot["beats"]) * beat_every(2)
    for number in range(limit):
        table.say(f"Duman ne kadar koyu, sayı {number}.")
    heard = "\n".join(table.heard())
    assert [heard.index(line) for line in plot["beats"]] == sorted(heard.index(line) for line in plot["beats"])
    assert story(table).ending == "flooded"
    assert beat_every(1, 0) + 4 * beat_every(1) <= 14  # tek kişilik açılış birkaç dakikada sonuca varır


def test_acilis_bitince_yol_arkadasi_bir_kez_cagirir_evet_yeter(tmp_path):
    table, plot = table_at(tmp_path), plot_for(HARBOR)
    table.say("Halatı kesiyorum.")
    table.say("Evet, eminim.")
    for number in range(3 * beat_every(2, 0)):
        table.say(f"Su ne kadar kara, sayı {number}.")
    assert table.heard().count(plot["lead"]) == 1
    other = table_at(tmp_path / "b") if (tmp_path / "b").mkdir() is None else None
    other.say("Halatı kesiyorum.")
    other.say("Evet, eminim.")
    while plot["lead"] not in other.heard():
        other.say("Su ne kadar kara.")
    other.go("Ben de geliyorum.")
    assert other.store.chapters.state(other.scene).get("there")


def test_bolumde_oyalanan_masaya_ipucu_gelir_karari_kimse_vermez(tmp_path):
    table = table_at(tmp_path)
    table.say("Halatı kesiyorum.")
    table.say("Evet, eminim.")
    table.go("Marhaal kuş çarşısına gidiyoruz.")
    book = load_chapters()["yanan-rihtim"]
    for number in range(6 * beat_every(2)):
        table.say(f"Hava ne kadar serin, sayı {number}.")
    state = table.store.chapters.state(table.scene)
    assert book["turn"] in table.heard() and state["turned"] and not state.get("choice")
    assert sum("Bundan sonrası neye karar verdiğinize bağlı" in line for line in table.heard()) == 1


# ------------------------------------------------------------------ DM'e giden plan


def test_dm_her_turda_sahnenin_isini_bilir():
    told = [direction(HARBOR, StoryState(beat=beat)) for beat in range(5)]
    assert len(set(told)) == 5 and direction(HARBOR, StoryState(vow="onur"), vow=True) not in told
    _, seen = play("Rüzgâr nasıl?", "Rüzgâr denizden esiyor.", scene=HARBOR, adventure=StoryState(beat=2))
    assert seen[0]["gidisat"]["bu_an"] == told[2] and "düz cevap" in seen[0]["gidisat_kapsami"]
    assert not any("sandık" in str(value) for value in seen[0]["gidisat"].values())  # açılmamış olay modele de gitmez


def test_aranan_kisinin_izi_sonraki_yere_baglanir():
    mine = {"name": "Kerem", "bond": "", "bond_npc": None, "lines": ["Köyümü yakan komutan Halvor'u arıyorum."]}
    assert seeks("Halvor adında birini arıyorum, gördün mü?", mine) and not seeks("Halatı arıyorum.", mine)
    _, seen = play(
        "Nesvar, Halvor adında birini arıyorum, gördün mü?",
        'Nesvar listeye bakıyor. "O adı kuş çarşısında duydum."',
        scene=HARBOR,
        intent="npc_speech",
        target="guard_nesvar",
        adventure=StoryState(),
        own_record=mine,
    )
    assert seen[0]["iz_yeri"] == load_chapters()["yanan-rihtim"]["place"]
    assert road_ahead("yanan-rihtim", "yanan-rihtim") == "Saltholm tartı evi"


def test_yazili_metinler_kurallara_uyar():
    for key in load_openings():
        scene = Scene("vaelthar", "camp", key, "alley")
        plot = plot_for(scene)
        if "choice" not in plot:
            continue
        companion = opening_for(scene)["companion"]
        assert companion and not any("{guard}" in str(part) or "{companion}" in str(part) for part in plot.values())
        for line in (*plot["beats"], *(plot["choice"][part] for part in ("asks", "did", "holds")), plot["lead"]):
            assert not any(char.isdigit() for char in line)
            assert not narration_oversteps(line.replace(" ve bunu sen seçtin", ""), uncommitted=True), line
    assert set(DECIDED) == {key for key, plot in load_plots().items() if "choice" in plot}
