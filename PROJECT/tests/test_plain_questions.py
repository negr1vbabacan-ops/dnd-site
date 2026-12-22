"""22.12 oyun testindeki sözler: düz bir Türkçe söze sahne içinden cevap gelir, "anlamadım" değil."""

import json
from fractions import Fraction
from types import SimpleNamespace

import ollama_dm
import pytest
from d20_odds import AttackOdds
from dm_turn import TurnContext
from npc_profiles import active_profiles
from player_intent import VISITORS, asked_about, resolve, scene_entities, unnamed_addressee
from reflex import words

from game_store import Scene

LOOK = "Etrafıma bakıyorum. Ne görüyorum?"
NEWS = "Yanımdaki bir adama soruyorum. Buralarda en son ne oldu?"
HELP = "Yanımdaki en yakın adama soruyorum ve diyorum ki bana yardım edersen ne istersin?"
KNOW = "Karakterim bu şeye hakkını neler biliyor?"
CITY = "Şu an hangi şehirdeyim? Karakterim bu şehir hakkında neler biliyor?"
PLAYTEST = (LOOK, NEWS, HELP, KNOW, CITY)


def play(action, *replies, spoken=True, intent="question", target=None, **extra):
    """(karar, modele giden bağlamlar). Yanıt metni ya da tam JSON sözlüğü verilebilir."""
    queue, seen = list(replies), []

    def chat(payload):
        seen.append(json.loads(payload["messages"][1]["content"]))
        raw = queue.pop(0)
        base = {"intent": intent, "target_id": target, "allow_attack": False}
        reply = {**base, "narration": raw} if isinstance(raw, str) else {**base, **raw}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    turn = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        extra.pop("scene", None) or Scene("vaelthar", "camp", "session", "alley"),
        action,
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        extra.pop("recent_dialogue", ()),
        player="onur",
        spoken=spoken,
        **extra,
    )
    return ollama_dm.make_dm("fixture", chat)(turn), seen


@pytest.mark.parametrize("line", PLAYTEST[:-1])  # şehir sorusunun cevabı yer olmalı; ayrı testte
@pytest.mark.parametrize("target", ["guard_selma", "companion_darius", None])
@pytest.mark.parametrize("intent", ["question", "npc_speech", "out_of_character"])
def test_npc_cevabi_ilk_cagrida_kabul_edilir(line, target, intent):
    text = 'Selma başıyla dereyi gösteriyor. "Su dünden beri yükseliyor."'
    if intent == "out_of_character" and target:
        target = None
    decision, seen = play(line, text, intent=intent, target=target)
    assert decision.narration == text and len(seen) == 1
    assert not decision.allow_attack and decision.adventure_move is None


def test_oyuncunun_kendi_eylemini_yinelemek_ret_sebebi_degil():
    text = "Etrafına bakıyorsun: kapak titriyor, Selma tüm ağırlığıyla ona yaslanmış."
    decision, seen = play(LOOK, text)
    assert decision.narration == text and len(seen) == 1
    # Söylemediği eylem hâlâ yazılamaz.
    decision, seen = play(LOOK, "Çanın ipini çekiyorsun.", "Çanın ipini çekiyorsun.")
    assert len(seen) == 2 and "çekiyorsun" not in decision.narration


def test_ikinci_yanitin_gecerli_basi_kurtarilir():
    bad = "Çanın ipini çekiyorsun."
    decision, _ = play(LOOK, bad, "Kapağın altından su sızıyor. Çanın ipini çekiyorsun. Ses vadiye yayılıyor.")
    assert decision.narration == "Kapağın altından su sızıyor."


@pytest.mark.parametrize("line", PLAYTEST)
def test_model_iki_kez_bozulsa_da_soruya_sahneden_cevap_gelir(line):
    decision, _ = play(line, {"narration": ""}, {"narration": ""})
    assert decision.narration.startswith(("Yakınında Selma", "Burası Karanlık Geçit"))
    fallen, _ = play(line, {"narration": ""}, {"narration": ""}, fallen_npcs=("guard_selma",))
    assert "Selma" not in fallen.narration


def test_adsiz_kisi_baglami_ve_sozlu_cevap():
    _, seen = play(
        NEWS, "Islak pelerinli bir adam omuz silkiyor.", 'Islak pelerinli bir adam mırıldanıyor. "Su bastı."'
    )
    assert len(seen) == 2  # yalnız jest yetmez
    assert "unnamed_addressee_scope" in seen[0] and "reply_form" in seen[0]
    _, seen = play(LOOK, "Kapağın altından su sızıyor.")
    assert "unnamed_addressee_scope" not in seen[0]


def test_yer_sorusu_kanon_kaydiyla_cevaplanir():
    for line in (CITY, KNOW):
        _, seen = play(line, "Karanlık Geçit'tesin; Korvath yarım gün ötede.")
        assert seen[0]["bulunulan_yer"]["ad"] == "Karanlık Geçit"
        assert {fact["ad"] for fact in seen[0]["yakin_yerler"]} == {"Korvath", "Veradan"}
    _, seen = play("Fenerimi söndürüyorum.", "Karanlık çöküyor, su sesi büyüyor.", intent="action")
    assert "bulunulan_yer" not in seen[0]


def test_sizinti_ve_dusmus_npc_hala_reddedilir():
    for leaked in ("Pell rıhtımda bekliyor.", "Vael-Keth gölgesi geçide düşüyor."):
        decision, _ = play(NEWS, leaked, leaked)
        assert decision.narration != leaked and "pell" not in words(decision.narration)
    spoke = 'Selma başını kaldırıyor. "Buradayım."'
    decision, _ = play(LOOK, spoke, spoke, target="guard_selma", fallen_npcs=("guard_selma",))
    assert decision.narration != spoke


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (NEWS, True),
        (HELP, True),
        ("Oradakilere sesleniyorum: burada ne oldu?", True),
        ("Şu yaşlı kadına selam veriyorum.", True),
        ("Selma'ya yanındaki adamı soruyorum.", False),
        ("Adama saldırıyorum.", False),
        ("masa dışı, birine soruyorum", False),
        ("Kapıya yaslanıyorum.", False),
    ],
)
def test_adsiz_muhatap(line, expected):
    assert unnamed_addressee(line, scene_entities("alley", False)) is expected


# --- bilgi/lore soruları ve küçük ses ya da yazım hataları ---

INFO = (
    "neredeyim",
    "neredeym",
    "Nerdeyiz şu an",
    "Bu şehir hakkında ne biliyorum",
    "ne görüyorum",
    "Selma kimdir",
    "kimdr bu adam",
    "Korvat nasıl bir yer",
)


@pytest.mark.parametrize("line", INFO)
@pytest.mark.parametrize("spoken", [True, False])
def test_bilgi_sorusu_yer_ve_karakter_bilgisiyle_modele_gider(line, spoken):
    sheet = {"name": "Öncü", "background": "Muhafız"}
    text = "Burası Karanlık Geçit; Korvath yarım gün ötede, kapağı muhafız Selma tutuyor."
    decision, seen = play(line, text, spoken=spoken, player_character=sheet)
    assert decision.narration == text and len(seen) == 1
    assert seen[0]["intent"] == "question" and seen[0]["player_character"] == sheet
    assert seen[0]["bulunulan_yer"]["ad"] == "Karanlık Geçit"


@pytest.mark.parametrize("line", INFO)
@pytest.mark.parametrize("spoken", [True, False])
def test_bilgi_sorusu_hicbir_kosulda_ne_kastettigini_sormaz(line, spoken):
    decision, _ = play(line, {"narration": ""}, {"narration": ""}, spoken=spoken)
    assert decision.narration not in ollama_dm.CLARIFICATIONS
    said = (("onur", line), ("dm", decision.narration))
    again, _ = play(line, {"narration": ""}, {"narration": ""}, spoken=spoken, recent_dialogue=said)
    assert again.narration not in ollama_dm.CLARIFICATIONS and again.narration != decision.narration


def test_yanlis_duyulan_ad_ipucu_olur_ama_hedef_degistirmez():
    _, seen = play("Korvat nasıl bir yer?", "Korvath, çanlarıyla ünlü bir liman kenti.")
    assert seen[0]["olasi_dogru_adlar"] == {"Korvat": "Korvath"}
    assert seen[0]["bilinen_dunya_bilgisi"][0]["ad"] == "Korvath"
    _, seen = play("Selna, su ne durumda?", 'Selma kapağa yaslanıyor. "Yükseliyor."')
    assert seen[0]["olasi_dogru_adlar"] == {"Selna": "Selma"} and seen[0]["target_id"] is None
    for plain in ("Selam millet", "Darısı başına", "Kervan geçiyor", "Haydi gidelim"):
        assert ollama_dm.misheard_names(plain, scene_entities("alley", False)) == {}


def test_model_ne_kastettigini_sorarsa_bir_kez_daha_sorulur():
    good = "Kapağın altından su sızıyor, Selma omzuyla bastırıyor."
    decision, seen = play("Kapağa bakıyorum", "Tam anlayamadım, ne demek istedin?", good, intent="action")
    assert decision.narration == good and "küçük hataları düzelt" in seen[1]["retry_note"]
    ask = "Ne demek istedin, onu anlayamadım?"
    decision, seen = play("Şey...", ask, intent="uncertain")
    assert decision.narration == ask and len(seen) == 1


@pytest.mark.parametrize("line", ["Şey...", "ee", "hmm yani", "asdfgh"])
def test_yalniz_anlamsiz_sozde_aciklama_istenir(line):
    decision, _ = play(line, {"narration": ""}, {"narration": ""})
    assert decision.narration in ollama_dm.CLARIFICATIONS


def test_eylem_de_iki_bozuk_yanittan_sonra_sahnede_kalir():
    decision, _ = play("Masanın üstüne çıkıp şarkı söylüyorum", {"narration": ""}, {"narration": ""}, intent="action")
    assert decision.narration not in ollama_dm.CLARIFICATIONS and "Selma" in decision.narration


@pytest.mark.parametrize("line", ["Selma'ya saldırıyorum", "Ne olursa olsun hayduda saldırıyorum"])
def test_soru_kurallari_saldiriyi_yutmaz(line):
    assert resolve(line, scene_entities("alley", False)).attack


@pytest.mark.parametrize("tail", [", guard_selma", " (guard_selma)", " guard_selma"])
def test_kayit_kimligi_oyuncu_metnine_sizmaz(tail):
    # 22.12 canlı ölçümde gerçek model bu biçimde yanıt verdi.
    text = 'Selma geri çekiliyor. "Aklını mı kaçırdın?"'
    decision, _ = play("Selma, ne oldu?", text + tail, intent="npc_speech", target="guard_selma")
    assert decision.narration == text


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Selma kimdir", "Selma"),
        ("Selma hakkında ne biliyorum?", "Selma"),
        ("Bu haydut kimin nesi?", "Haydut"),
        ("Selma, bu adam kimdir?", None),
        ("Selma'ya soruyorum, bu adam kimdir?", None),
        ("Selma, ne görüyorsun?", None),
    ],
)
def test_kisi_sorusu_dm_sesiyle_cevaplanir(line, expected):
    # 22.12 canlı ölçüm: "Selma kimdir" sorusuna iki koşuda da Selma kendisi terslenerek karşılık verdi.
    cards = {"profiles": active_profiles(["guard_selma"]), "current_player": "onur", "relationship_events": {}}
    text = "Selma geçidin muhafızı; kapağı ayakta tutan kişi o."
    _, seen = play(line, text, text, npc_context=cards, target="guard_selma")
    assert seen[0].get("kisi_sorusu", {}).get("ad") == expected
    if expected == "Selma":
        assert "speaker_note" not in seen[0]


INFO_CASES = [
    # (soru, canlı ölçümde gelen kötü yanıt, kayıttan gelen cevapta geçmesi gereken)
    ("neredeym", "Korvath sınırları içinde, dere kıyısındaki bakım geçidindesin.", "Burası Karanlık Geçit."),
    ("Şu an hangi şehirdeyim?", "Korvath, güneybatıdaki kıyı limanıdır.", "Burası Karanlık Geçit."),
    ("Korvat nasıl bir yer", "Taş duvarların arasından yükselen su sesine karşı Selma dikleşiyor.", "Korvath: "),
]


@pytest.mark.parametrize(("line", "bad", "record"), INFO_CASES)
def test_yanlis_ya_da_kacamak_bilgi_cevabi_duzeltilir(line, bad, record):
    good = "Karanlık Geçit'in ağzı burası; Korvath yarım gün ötede."
    decision, seen = play(line, bad, good)
    assert decision.narration == good and "bilgi sorusunu cevaplamadı" in seen[1]["retry_note"]
    decision, seen = play(line, bad, bad)
    assert decision.narration.startswith(record) and len(seen) == 2


def test_kisi_sorusunda_kisi_konusursa_bir_kez_yeniden_denenir():
    good = "Selma geçidin muhafızı; kapağı ayakta tutan kişi o."
    decision, seen = play("Selma kimdir", 'Selma terslenir. "Sana ne?"', good, target="guard_selma")
    assert decision.narration == good and len(seen) == 2
    assert "bilinen_dunya_bilgisi" not in seen[0]  # sahne kişisi kanon kaydı gibi verilmez


def test_sahne_sorusu_yer_adi_istemez():
    text = "İçeriden bir yolcunun sesi geliyor."
    decision, seen = play("Geçitten hangi ses geliyor?", text)
    assert decision.narration == text and len(seen) == 1


def test_adi_ogrenilmemis_yolcu_adiyla_anilmaz():
    ambroz = VISITORS[0]
    for known, expected in ((False, False), (True, True)):
        turn = SimpleNamespace(
            fallen_npcs=(),
            npc_context={"visitor": {"tanisildi": known, "gorunus": "kara şallı biri"}},
            scene=Scene("vaelthar", "camp", "session", "alley"),
            recent_dialogue=(),
        )
        text = ollama_dm.scene_answer(turn, scene_entities("alley", False, visitors=(ambroz,)))
        assert ("Ambroz" in text) is expected
    people = scene_entities("alley", False, visitors=(ambroz,))
    assert asked_about("Ambroz kimdir", people).id == ambroz.id
    assert asked_about("Bu ağıtçı kimdir", people) is None
