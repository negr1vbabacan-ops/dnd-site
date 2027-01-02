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


def speak(table, text, spoken, seat="onur", **extra):
    reply = table.post("/table", {"text": text, "spoken": spoken, **extra}, seat)
    reply.raise_for_status()
    return reply.json()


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


def test_teyit_yalniz_sahnenin_kendi_sozleriyle_gecer():
    for key, text in DECIDED.items():
        scene = Scene("vaelthar", "camp", key, "alley")
        assert chooses(text, scene, sworn=True) == "do"
        assert chooses(f"Evet, galiba {text}", scene, sworn=True) == "again"
    assert chooses("Kesemi arıyorum.", HARBOR, sworn=True) is None
    assert chooses("Halatı kesersem ne olur?", HARBOR, sworn=True) == "again"
    assert chooses("Evet, kapıyı kesiyorum.", HARBOR, sworn=True) == "again"
    assert chooses("Evet, halatçıyı kesiyorum.", HARBOR, sworn=True) == "again"


def test_bekle_teyidi_dusurur(tmp_path):
    table = table_at(tmp_path)
    table.say("Halatı kesiyorum.")
    table.say("Evet ama önce bekle.")
    table.say("Evet.")
    assert not story(table).vow and not story(table).ending


@pytest.mark.parametrize("spoken", [False, True])
def test_ayni_istek_teyit_olmaz(tmp_path, spoken):
    table = table_at(tmp_path)
    body = {"request_key": "ilk", "text": "Halatı kesiyorum", "spoken": spoken}
    first = table.post("/table", body)
    assert first.status_code == 200 and table.heard()[-1] == plot_for(HARBOR)["choice"]["asks"]
    before, heard = story(table), table.heard()
    assert table.post("/table", body).json() == first.json()
    assert story(table) == before and table.heard() == heard and not table.turns
    speak(table, "Evet", spoken)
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


@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize(
    ("key", "text"),
    [
        *((key, text) for key in DECIDED for text in ("Yine de…", "Biliyorum, farkındayım.")),
        ("buz-iskelesi", "Zinciri değil, çantayı kaldırıyorum"),
        ("buz-iskelesi", "Zinciri bırakıp çantamı kaldırıyorum."),
        ("kok-kapisi", "Kapıyı bağla diye seslendi."),
        ("yanan-rihtim", "‘Evet’"),
        ("yanan-rihtim", "«Evet»"),
        ("yanan-rihtim", "'Evet'"),
        ("yanan-rihtim", "Evet, “kesiyorum”."),
        ("yanan-rihtim", "Evet seni duyuyorum."),
        ("yanan-rihtim", "Evet?"),
        ("yanan-rihtim", "Belki. Kesiyorum."),
        ("yanan-rihtim", "Biliyor musun? Kesiyorum."),
        ("yanan-rihtim", "Halatı kesiyorum değil mi"),
        ("yanan-rihtim", "Neden halatı kesiyorum"),
    ],
)
def test_belirsiz_sozde_teyit_yeniden_sorulur(tmp_path, key, text, spoken):
    table = table_at(tmp_path, key)
    speak(table, DECIDED[key], spoken)
    before = story(table)
    speak(table, text, spoken, request_key="belirsiz")
    assert story(table) == before and before.pending_vows == ("onur",)
    heard = table.heard()
    assert heard[-1] == "Emin misin?" and not table.turns
    speak(table, text, spoken, request_key="belirsiz")
    assert table.heard() == heard
    speak(table, "Evet.", spoken)
    assert story(table).ending == "withdrawn"


@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("kirik-mercek", "Kepenkleri indiriyorum… iptal!"),
        ("kirik-mercek", "Kepenkleri indiriyorum, hayır, indirmeyeceğim."),
        ("yanan-rihtim", "Halatı kesmeni istemiyorum."),
        ("yanan-rihtim", "Hayır. Kesiyorum."),
        ("yanan-rihtim", "Vazgeçtim."),
        ("yanan-rihtim", "Kesme!"),
    ],
)
def test_ret_teyidi_siler(tmp_path, key, text, spoken):
    table = table_at(tmp_path, key)
    speak(table, DECIDED[key], spoken)
    speak(table, text, spoken)
    assert not story(table).ending and not story(table).vow
    speak(table, "Evet", spoken)
    assert not story(table).ending


@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize(
    ("key", "text"),
    [
        *((key, "Onay veriyorum.") for key in DECIDED),
        *((key, f"Evet, eminim ve {line.split()[-1]}") for key, line in DECIDED.items()),
        ("yanan-rihtim", "Biliyorum, yine de kesiyorum."),
        ("yanan-rihtim", "Farkındayım ve onay veriyorum."),
        ("kok-kapisi", "Evet, ben bağlıyorum"),
        ("kok-kapisi", "Evet, onaylıyorum"),
        ("buz-iskelesi", "Tabii, kaldırıyorum."),
        ("kul-firtinasi", "Evet, kesinlikle kapatıyorum."),
        ("yanan-rihtim", "Evet, kesiyorum."),
        ("yanan-rihtim", "Tamam."),
    ],
)
def test_acik_teyit_gecer(tmp_path, key, text, spoken):
    table = table_at(tmp_path, key)
    speak(table, DECIDED[key], spoken)
    speak(table, text, spoken)
    assert story(table).ending == "withdrawn"


@pytest.mark.parametrize("key", DECIDED)
@pytest.mark.parametrize("spoken", [False, True])
def test_eski_evet_yeni_karari_teyit_etmez(tmp_path, key, spoken):
    table = table_at(tmp_path, key)
    table.sit("guest")
    speak(table, DECIDED[key], spoken)
    first = speak(table, "Evet", spoken, "guest", request_key="eski")
    if spoken:
        assert first["kind"] == "ignored"
    speak(table, DECIDED[key], spoken, "guest")
    before, heard = story(table), table.heard()
    assert "guest" in before.pending_vows
    assert speak(table, "Evet", spoken, "guest", request_key="eski") == first
    assert story(table) == before and table.heard() == heard
    speak(table, "Evet", spoken, "guest")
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
@pytest.mark.parametrize("spoken", [False, True])
def test_asil_karar_once_bedelini_gosterir_sonra_olur(tmp_path, key, spoken):
    table, rule = table_at(tmp_path, key), plot_for(Scene("vaelthar", "camp", key, "alley"))["choice"]
    table.sit("guest")
    speak(table, DECIDED[key], spoken)
    assert table.heard()[-1] == rule["asks"] and not story(table).ending and not table.turns
    friend = speak(table, "Evet", spoken, "guest")
    assert story(table).pending_vows == ("onur",)
    if spoken:
        assert friend["kind"] == "ignored"
        assert speak(table, "Hmm", spoken)["kind"] == "ignored"
    assert speak(table, "Evet", spoken)["kind"] != "ignored"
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


@pytest.mark.parametrize("seat", ["onur", "guest"])
def test_restart_does_not_revive_ignored_answer(tmp_path, seat):
    table = table_at(tmp_path)
    table.sit("guest")
    ignored = speak(table, "Evet", True, seat, request_key="old")
    assert ignored["kind"] == "ignored"
    speak(table, "Halatı kesiyorum.", True, seat)
    before = story(table)
    assert seat in before.pending_vows
    restored = table_at(tmp_path)
    restored.sit("guest")
    assert speak(restored, "Evet", True, seat, request_key="old") == ignored
    assert story(restored) == before
    speak(restored, "Evet, kesiyorum.", True, seat, request_key="fresh")
    assert story(restored).ending == "withdrawn"


@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize("text", ["Evet, onu biliyorum.", "Evet, biliyorum. Yine de…", "Peki, şimdi…"])
def test_acknowledgement_is_not_a_choice(tmp_path, spoken, text):
    table = table_at(tmp_path)
    speak(table, "Halatı kesiyorum.", spoken)
    before = story(table)
    speak(table, text, spoken)
    assert story(table) == before and table.heard()[-1] == "Emin misin?"
    speak(table, "Evet, kesiyorum.", spoken)
    assert story(table).ending == "withdrawn"
