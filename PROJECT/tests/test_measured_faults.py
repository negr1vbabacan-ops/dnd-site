"""23.12 gerçek DM ölçümünde çıkan altı hata (Gemini, 18 hamle). Sahte modelle yeniden kurulur."""

import re
from types import SimpleNamespace

import pytest
from adventure import StoryState
from bargain import true_prices
from dm_turn import told_to
from npc_profiles import _worn_topics
from ollama_dm import deed_notes, gives_up_hider, repeated_sentences, told_answer, without_notes, without_script
from player_intent import scene_entities
from roll_intent import detect, rule_question
from test_plain_questions import play
from turn_notes import strolls

ENTITIES = scene_entities("alley", False)
SELMA = {"intent": "npc_speech", "target": "guard_selma"}
TOLD = ("Selma, kardeşimin adı Ilgın, onu bu yolda kaybettim.",)


def test_kisi_kendisine_soyleneni_hatirlar():
    talk = [("onur", TOLD[0]), ("dm", 'Selma: "Başın sağ olsun."'), ("onur", "Darius, sen nerelisin?")]
    talk += [("onur", f"Taşlara bakıyorum {n}.") for n in range(40)]
    assert told_to(talk, "guard_selma", ENTITIES, "kardeşimin adı neydi") == TOLD
    ask = "Selma, kardeşimin adı neydi, hatırlıyor musun?"
    good = 'Selma başını eğiyor. "Kardeşin Ilgın\'dı."'
    decision, seen = play(ask, good, told_to=TOLD, **SELMA)
    assert decision.narration == good and seen[0]["muhataba_soylenenler"] == list(TOLD)
    assert seen[0]["kisinin_hatirladigi"] == "Ilgın demiştin."  # doğru cevap ilk istekte
    assert "kisinin_hatirladigi" not in play("Selma, kapağı kim açtı?", good, told_to=TOLD, **SELMA)[1][0]


def test_adsiz_devam_sozu_de_ayni_kisiye_soylenmistir():
    talk = [("onur", "Selma sen iyi misin"), ("onur", "Kardeşim bu yolda kayboldu"), ("onur", "Kapağa bakıyorum")]
    talk += [("onur", "Bu taş çok eski")]
    assert told_to(talk, "guard_selma", ENTITIES, "") == ("Selma sen iyi misin", "Kardeşim bu yolda kayboldu")


@pytest.mark.parametrize(
    ("ask", "roll"),
    [
        ("Burada gizlenmek için hangi zarı atmam gerekir?", "Stealth"),
        ("kapıyı kırmak için ne zarı atıcam", "Athletics"),
        ("ikna için zar atmam gerekir mi?", "Persuasion"),
    ],
)
def test_kural_sorusu_cevaplanir_zar_acmaz(ask, roll):
    assert detect(ask) is None and roll in rule_question(ask)
    decision, seen = play(ask)
    assert roll in decision.narration and decision.check is None and not seen


@pytest.mark.parametrize(
    "ask", ["Insight zarı atmak istiyorum", "algı zarı atayım", "Stealth atıyorum", "zar atıyorum"]
)
def test_zar_istegi_hala_zar_acar(ask):
    assert rule_question(ask) is None and detect(ask).explicit


@pytest.mark.parametrize(
    "line",
    ["Bu kapıya zarar vermem gerekir mi?", "Selma ne yetenekli biri", "ne kontrol ediyorsun sen", "ne zararı var"],
)
def test_zar_gibi_duran_soz_kural_sorusu_degildir(line):
    assert rule_question(line) is None


def test_gizlenmeyi_dogrulayan_olumsuz_soz_reddedilmez():
    for text in ("Haydut irkilmiyor bile.", "Kimse sana bakmıyor.", "Haydut sana bakmadan taş sayıyor."):
        assert not gives_up_hider(text)
    assert gives_up_hider("Haydut kılıcını kavrıyor.") and gives_up_hider("Biri sana dönüyor.")


def test_basarili_gizlenmede_kimse_irkilmez():
    good = "Gölge omuzlarına kapanıyor; haydut taş saymayı sürdürüyor."
    bad = "Haydut irkilip kılıcını kavrıyor."
    won = {"label": "Stealth (Dexterity)", "success": True}
    decision, seen = play("Stealth kontrolümün sonucu.", bad, good, intent="open", resolved_check=won)
    assert decision.narration == good and len(seen) == 2
    lost = {**won, "success": False}
    assert play("Stealth kontrolümün sonucu.", bad, intent="open", resolved_check=lost)[0].narration == bad


def test_yurumek_gecit_zari_acmaz():
    reply = {
        "narration": "Basamaklar ayağının altında kayıyor.",
        "adventure_move": "open_route",
        "adventure_risk": "risky",
    }
    decision, _ = play("Merdivenden indim.", reply, intent="action", adventure=StoryState())
    assert decision.adventure_move is None and decision.check is None
    decision, _ = play("Kalası kaldırıp geçidi açıyorum.", reply, intent="action", adventure=StoryState())
    assert decision.adventure_move[0] == "open_route"
    assert strolls("Sola dönüp merdivenden iniyorum") and not strolls("Taşları itiyorum")
    assert not strolls("geçidi açıp içeri giriyorum")


def test_sistem_dili_ve_senaryo_bicimi_masaya_ulasmaz():
    reply = {"narration": "Duvarın dibinde ince bir çatlak var.", "check_skill": "investigation"}
    for reason, kept in (("Dikkatli inceleme gerekiyor.", False), ("Fener titriyor, çatlak gölgede kalıyor.", True)):
        told = play("Duvarı inceliyorum", {**reply, "check_reason": reason}, intent="action")[0]
        assert told.check[0] == "investigation" and (reason in told.narration) is kept
    assert without_script('Kapı gıcırdıyor. Wendel: "Gel."') == 'Kapı gıcırdıyor. "Gel." diyor Wendel.'
    assert without_script('Selma dönüyor. "Şunu yaz: "') == 'Selma dönüyor. "Şunu yaz: "'
    for whole in (
        'Selma fısıldıyor: "Sus."',
        'Duvarda şu yazıyor: "Dön."',
        'Kapı açık. Yaşlı kadın gülümsüyor: "Gel."',
    ):
        assert without_script(whole) == whole


def test_ayni_konuya_uc_kez_donulmez():
    said = ["Kapağı tutuyorum, konuş.", "Kapağı bırakamam."]
    assert "kapagi" in _worn_topics(said) and _worn_topics(said[:1]) == ""


# ------------------------------------------------------------------ ikinci ölçüm (76d038e)

ASKED = "Selma, kardeşimin adı neydi, hatırlıyor musun?"
DENIALS = ('Selma sana bakıyor. "Adını bilmem, kapağı tut."', 'Selma dönüyor. "Kapak kayıyor, sonra konuşuruz."')


@pytest.mark.parametrize("denial", DENIALS)
def test_model_inkar_ederse_oyuncu_ne_inkari_duyar_ne_bekler(denial):
    decision, seen = play(ASKED, denial, told_to=TOLD, **SELMA)
    assert decision.narration == 'Selma başını sallıyor. "Ilgın demiştin."' and len(seen) == 1


def test_gecersiz_cevaplardan_sonra_da_kisi_hatirlar():
    broken = {"narration": "", "target_id": "guard_selma"}
    decision, _ = play(ASKED, broken, broken, told_to=TOLD, **SELMA)
    assert "Ilgın" in decision.narration


@pytest.mark.parametrize(
    ("ask", "told", "answer"),
    [
        ("Kardeşimin adını hatırlıyor musun?", ("Kardeşim Ilgın bu yolda kayboldu.",), "Ilgın demiştin."),
        ("Benim adım neydi?", ("Selma, benim adım Mira.",), "Mira demiştin."),
        ("Annemin adı neydi?", ("Kardeşimin adı Ilgın.",), None),
        ("Kardeşimin adı neydi?", ("Kardeşimin adı neydi?",), None),
        ("Kardeşimin adı Ilgın, unutma.", TOLD, None),
        ("Kapağı kim açtı?", TOLD, None),
    ],
)
def test_yalniz_soylenmis_olan_hatirlanir(ask, told, answer):
    found = told_answer(ask, told)
    assert (found and found[0]) == answer


def test_soylenmemis_seyi_bilmemek_gecerli_cevaptir():
    text = 'Selma omuz silkiyor. "Onu bana söylemedin."'
    decision, seen = play("Selma, annemin adı neydi?", text, told_to=TOLD, **SELMA)
    assert decision.narration == text and len(seen) == 1


def test_oyun_ici_soru_masa_disina_atilmaz():
    good = "Buradan yalnız yağmur görünüyor."
    bad = "Masanın dışındasın; burası oyun masası değil."
    decision, seen = play("Surda ne var?", bad, good, intent="out_of_character")
    assert decision.narration == good and len(seen) == 2


@pytest.mark.parametrize("step", ["open_route", "secure"])
def test_fener_yakip_bakmak_macera_zari_acmaz(step):
    reply = {
        "narration": "Alev titreyip tutuyor; aşağıda su parlıyor.",
        "adventure_move": step,
        "adventure_risk": "risky",
    }
    decision, _ = play("Feneri yakıyorum sonra aşağı bakıyorum.", reply, intent="action", adventure=StoryState())
    assert decision.adventure_move is None and decision.check is None
    assert not strolls("Adamı yakalıyorum")


def test_ayni_cevapta_iki_fiyat_olmaz():
    told = 'Baldomar gülüyor. "Beş marktan aşağısı kâr değil. Üç mark mı dedin?"'
    fixed = true_prices(told, "dört mark", [40, 30])
    assert "dört marktan" in fixed and "Üç mark mı" in fixed and "Beş" not in fixed
    assert true_prices("Beş marka olur.", "iki mark beş chime", [25]) == "iki mark beş chime'a olur."
    assert true_prices("Beş markalı kese.", "dört mark", [40]) == "Beş markalı kese."


# ------------------------------------------------------------------ üçüncü deneme (8107917)


@pytest.mark.parametrize(
    "ask",
    [
        "Selma, bu yolda kimi kaybettiğimi sana söylemiştim, kimdi?",
        "Selma sana ne demiştim",
        "Selma, ben bu yolda kimi kaybettim?",
        "Selma, bu yolda kimi kaybettiğimi biliyor musun?",
    ],
)
def test_baska_turlu_sorulan_eski_soz_de_hatirlanir(ask):
    dodge = 'Selma halkayı yokluyor. "Ölülerin hesabını tutmuyorum, halka sağlam, sen suya bak."'
    good = 'Selma başını eğiyor. "Kardeşini, Ilgın\'ı."'
    assert play(ask, good, told_to=TOLD, **SELMA)[0].narration == good
    decision, seen = play(ask, dodge, told_to=TOLD, **SELMA)
    assert '"Unutmadım. Kardeşimin adı Ilgın, onu bu yolda kaybettim, demiştin."' in decision.narration
    assert "Ölülerin" not in decision.narration and len(seen) == 1


@pytest.mark.parametrize(
    "ask",
    ["Selma, bu yolu biliyor musun?", "Selma, sen kimdin?", "Selma, kapağı kim açtı?", "Selma, kardeşimi unutma."],
)
def test_yeni_soru_eski_sozu_geri_okutmaz(ask):
    assert told_answer(ask, TOLD) is None


HIDE = "Çalıların arasından haydudun arkasına sessizce sızıyorum, Stealth zarı atıyorum."
WAITS = {"label": "Stealth (Dexterity)", "origin": "player"}


def test_gizlenme_zarindan_once_sonuc_soylenmez():
    bad = (
        "Islak dallar koluna sürtünüyor. Haydut sesin geldiği yöne doğru başını çeviriyor. "
        '"Geçidin bedeli ödenmeden adım atmak usulden değildir," diyor.'
    )
    good = "Islak dallar koluna sürtünüyor, çamur ayağının altında çöküyor."
    decision, seen = play(HIDE, good, intent="action", pending_check=WAITS)
    assert decision.narration == good and "kimse dönmesin" in seen[0]["check_scope"]
    # Geriye anlamlı bir cümle kalıyorsa oyuncu ikinci çağrıyı beklemez.
    decision, seen = play(HIDE, bad, intent="action", pending_check=WAITS)
    assert decision.narration == "Islak dallar koluna sürtünüyor." and len(seen) == 1
    unaware = "Haydut senin varlığından haberi yok, taş sayıyor."
    assert "haber" not in play(HIDE, unaware, unaware, intent="action", pending_check=WAITS)[0].narration


def test_modelin_istedigi_gizlenme_zari_da_sonucu_beklemez():
    bad = {"narration": "Haydut irkilip sana dönüyor.", "check_skill": "stealth"}
    good = {"narration": "Çamur ayağının altında sessizce çöküyor.", "check_skill": "stealth"}
    decision, _ = play("Sessizce haydudun arkasına geçiyorum.", bad, good, intent="action")
    assert decision.narration == good["narration"] and decision.check[0] == "stealth"


@pytest.mark.parametrize(
    "line",
    [
        'Selma alçak sesle: "Sus."',
        'Selma sana doğru: "Gel."',
        "Selma’nın cevabı kısa: “Sıkıştı.”",
        'Kapıdaki levhada: "Girme."',
        'Levhada: "Girme."',
        'Sonra: "Koş!"',
    ],
)
def test_yalniz_kisi_adi_tiyatro_bicimidir(line):
    assert without_script(line, ["Selma", "Yaralı Yolcu"]) == line
    assert without_script('Yaralı yolcu: "Su."', ["Selma", "Yaralı Yolcu"]) == '"Su." diyor Yaralı yolcu.'


@pytest.mark.parametrize(
    ("text", "stuck"),
    [
        ("Tak. Tak. Tak. Kapının ardında biri vuruyor.", False),
        ("Hayır. Hayır. Hayır.", False),
        ("Çıtırtı. Çıtırtı. Sonra sessizlik.", False),
        ("Kapı kapalı. Kapı kapalı. Kapı kapalı.", True),
        ("Kapı açık. Kapı açık. Kapı açık. Kapı açık.", True),
        ("Kapı kilitli. Selma bakıyor. Kapı kilitli.", True),
        ("Su soğuk. Su soğuk.", True),
        ("Bekliyor. Bekliyor.", True),
        ("Tak. Tak. Tak. Tak. Tak. Tak.", True),
        ("Selma bekliyor. Kapı gıcırdıyor. Selma bekliyor.", True),
        ("Kapı kapalı. Su soğuk. Kapı kapalı. Su soğuk.", True),
        ("Selma kapıyı açtı. Selma kapıyı açtı.", True),
    ],
)
def test_ses_yinelemesi_takilma_degildir(text, stuck):
    assert repeated_sentences(text) is stuck


NOTES = ("kişi fark etti", "kişi fark etmedi", "kişi bunu bilmiyor", "sözünden döndü, kişi bunu bilmiyor")


@pytest.mark.parametrize("note", NOTES)
@pytest.mark.parametrize(
    "form",
    [
        "Selma başını kaldırıyor. [{}]",
        "Selma başını kaldırıyor [{}].",
        'Selma başını kaldırıyor. "Kese nerede? [{}]"',
        "[{}] Selma başını kaldırıyor.",
        "Selma başını kaldırıyor. ({})",
        "Selma başını kaldırıyor; {}.",
    ],
)
def test_ic_not_oyuncuya_cikmaz(form, note):
    speech = '"' in form
    extra = {"intent": "npc_speech", "target": "guard_selma"} if speech else {"intent": "action"}
    action = "Selma, kesen nerede?" if speech else "Ateşe yaklaşıyorum."
    decision, seen = play(action, *[form.format(note)] * 2, adventure=StoryState(), **extra)
    assert not re.search(r"[\[\]()]|kişi|döndü", decision.narration) and len(seen) == 1
    assert decision.narration.startswith("Selma başını kaldırıyor.")
    assert ("Kese nerede?" in decision.narration) is speech


def test_alan_adi_ve_bozuk_ayrac_atilir_siradan_cumle_kalir():
    for leak in ("Kayıt soz_ve_izler diyor.", "kisi_farkinda: false.", '{"durum": "acik"}', "[kişi fark etmedi"):
        assert without_notes(f"Kapı gıcırdıyor. {leak}", fields=True) == "Kapı gıcırdıyor."
    for whole in (
        "İki kişi fark etti seni; biri döndü.",
        "Selma bunu bilmiyor. Kapıda bir kişi daha var.",
        'Selma fısıldıyor: "Kimse fark etmedi."',
        "Eski sandık (kapağı kırık) köşede duruyor.",
        "Yaşlı bir kişi kapıya yaklaşıyor.",
    ):
        assert without_notes(whole, fields=True) == whole


def test_kisinin_ne_bildigi_dm_isteminde_ayri_alandir():
    said = "Selma'nın kesesini çalıyorum."
    base = {"npc": "guard_selma", "player": "onur", "kind": "zarar", "act": "theft", "said": said, "state": "acik"}
    for known in ("fark etti", "fark etmedi", "bilmiyor", None):
        turn = SimpleNamespace(deeds={"now": None, "records": [{**base, "bilgi": known, "secret": False}]})
        note = deed_notes(turn, ENTITIES)["kayitlar"][0]
        assert note["oyuncunun_sozu"] == said and note.get("kisi_bilgisi") == known
        assert ("kisi_bilgisi" in note) is (known is not None)
        for leak in (f"kisi_bilgisi: {known}.", f"Bilgi: {known}.", f"(kisi_bilgisi={known})"):
            if known:
                assert without_notes(f"Selma halatı topluyor. {leak}", fields=True) == "Selma halatı topluyor."
