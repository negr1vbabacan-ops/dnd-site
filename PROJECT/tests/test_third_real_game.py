"""27.12 akşam: üçüncü gerçek oyundaki sözler. Masa dışı sohbet, yinelenen hareket, akıl veren DM, ters sebep (simüle)."""

import addressing
import pytest
from adventure import StoryState
from ollama_dm import invents_choice
from player_intent import scene_entities
from plot import ROLL_LINES, load_plots, plot_for, rested, straightened, twisted, without_advice
from test_plain_questions import play
from test_story_after import Table
from voice_output import voice_segments

from game_store import Scene

HARBOR = Scene("vaelthar", "camp", "yanan-rihtim", "alley")
DOME = Scene("vaelthar", "camp", "kirik-mercek", "alley")
CROWD = scene_entities(HARBOR, False)
AXE = 'Nesvar baltasını indirip rıhtımın taşlarına basar. "Gecikmeye gelir mi sanıyorsun?" diye söylenir.'
CHAT = [
    "Ama bir de seni şeye götüreceğiz sınav yerine götürecek hayır götürmeyin ben kendim yani hayır hayır sınav yerini "
    "gösterecek nerede her gün her gün gidiyoruz zaten aynısın abi",
    "Evet aynı yeri iyi ezberle bir hafta sonra yapıyorum burayı oraya gidip orada bir şey yapıp mı yapamazsın saat 5'ten "
    "önce mi sonra mı bir kuralı var saat 5'ten önce yapabiliyorsunuz",
    "Kapanıyor kapanmıyor evet gerçek normal bir araba hiç görmedim orada parkur yaparken",
    "Böyle sonda ise dur yani Her seferinde biraz daha azaltırsın onu şu desen 4 deseydin be",
]


# ------------------------------------------------------------------ masa dışı sohbet


@pytest.mark.parametrize("line", CHAT)
def test_gunluk_hayat_sohbeti_masa_disidir(line):
    assert addressing.beside(line, recent=[AXE], entities=CROWD)


@pytest.mark.parametrize(
    "line",
    [
        "Halatı kesiyorum.",
        "Canavar var mı?",
        "Nesvar, saat 5'ten önce buradan çıkalım abi.",
        "Arabanın arkasına saklanıyorum.",
        "Arabayı ateşten uzağa çekiyorum.",
        "DM, sınav ne demek?",
        "Ben küçükken babam bana balık tutmayı öğretmişti, sonra köyümüz yandı ve herkes dağıldı.",
        "Dumanın içinden bir ses geliyor mu diye dinliyorum",
        "Şu rıhtımın taşlarına dikkat edin be, birazdan 3 kişi buradan geçecek hepsi ağır",
        "Yavaş ol lan!",
    ],
)
def test_oyun_sozu_masa_disina_atilmaz(line):
    assert not addressing.beside(line, recent=[AXE], entities=CROWD)


def test_sahnede_gecen_sinav_oyunundur():
    assert not addressing.beside("Akademide sınavı geçememiştim.", recent=["Kapıda sınav için sıra bekleyenler var."])


def test_sohbet_surerken_belirsiz_soz_de_sohbettir():
    line = "Orada biraz bekletiyorlar zaten herkesi öyle"
    assert addressing.beside(line, after_chat=True) and not addressing.beside(line)


def test_sohbet_dm_e_gitmez_yinelenen_soz_oyuna_girer(tmp_path):
    table = Table(tmp_path, key="yanan-rihtim", dm="Duman kabarıyor.")

    def spoken(text):
        return table.post("/table", {"text": text, "spoken": True}).json()

    assert spoken(CHAT[2])["outside"] and not table.turns
    assert not spoken("Halata tutunuyorum.").get("outside") and len(table.turns) == 1
    assert spoken(CHAT[3])["outside"]
    assert not spoken(CHAT[3]).get("outside") and len(table.turns) == 2


# ------------------------------------------------------------------ yinelenen hareket


def test_yinelenen_hareket_duser_soz_ayni_kisinin_kalir():
    lines = [("dm", AXE)]
    for reply, kept in (
        (
            'Nesvar baltasını indirip dişlerinin arasından "Ne o, kalmayacak mısın?" diye tıslar.',
            "Ne o, kalmayacak mısın?",
        ),
        ('Nesvar baltanın sapını sıkarken dişlerinin arasından "Şu halat kesilecek mi?" diye söyleniyor.', "Şu halat"),
        ('Nesvar baltanın demir yüzünü yoklar. "Duman dibe çöktü," diyor.', "Duman dibe çöktü."),
    ):
        text = rested(reply, lines, CROWD)
        assert "balta" not in text and "diş" not in text and kept in text
        assert "guard_nesvar" in {actor for actor, *_ in voice_segments(text, HARBOR)}
        lines.append(("dm", reply))


def test_yeni_hareket_ve_oyuncunun_andigi_sey_kalir():
    fresh = 'Nesvar dumanın arkasına bakıyor. "Çabuk ol."'
    assert rested(fresh, [("dm", AXE)], CROWD) == fresh
    asked = 'Nesvar baltasını indirip sana uzatıyor. "Al."'
    assert rested(asked, [("dm", AXE)], CROWD, "Nesvar, baltanı indirip bana ver.") == asked
    mixed = 'Kıvılcımlar halata sıçrıyor. Nesvar baltasını indirip taşlara basar. "Çabuk ol."'
    assert rested(mixed, [("dm", AXE)], CROWD) == 'Kıvılcımlar halata sıçrıyor. "Çabuk ol." diyor Nesvar.'


# ------------------------------------------------------------------ "Canavar var mı?"


def test_canavar_sorusunda_dm_bekletmeden_zari_verir(tmp_path):
    table = Table(tmp_path, key="kirik-mercek", dm="Kâğıtların altında bir iz parlıyor.")
    table.say("Canavar var mı?")
    assert not table.turns and table.store.rules.pending_check(table.scene, "onur")["skill"] == "perception"
    assert [line["text"] for line in table.store.table_messages(table.scene, "onur")][-1] in ROLL_LINES
    table.check(18)
    assert table.turns[-1].resolved_check["gercek"] == plot_for(table.scene)["found"]


# ------------------------------------------------------------------ akıl verme ve ters sebep

GROQ = (
    "Kepenk kolu hâlâ Kallis'in elinde, ışık zemini kavuruyor. Şu an kepenkleri indirmek en acil iş. Eğer kepenkler "
    "indirilirse ışık raflara değip arşivi yakar; indirilmezse kâtip içeride kalır ama arşiv korunur. Bu yüzden Kallis'e "
    "kepenkleri indirmesini söyleyebilir, Melara'ya da kâtibin yanına gitmesini isteyebilirsin."
)


def test_dm_ne_yapacagini_soylemez_sebebi_dogru_anlatir():
    decision, seen = play("Işık nereye değiyor?", GROQ, scene=DOME, adventure=StoryState())
    text = decision.narration
    assert "acil" not in text and "bilirsin" not in text and len(seen) == 1
    assert plot_for(DOME)["choice"]["truth"] in text and "korunur" not in text


def test_oyuncu_sorunca_yapabilirsin_kalir():
    decision, _ = play(
        "Merdivenden inebilir miyim?",
        "Basamaklar sağlam duruyor, oradan aşağı inebilirsin.",
        scene=DOME,
        adventure=StoryState(),
    )
    assert decision.narration == "Basamaklar sağlam duruyor, oradan aşağı inebilirsin."
    assert without_advice("Buradan rafları görebilirsin.") == "Buradan rafları görebilirsin."
    npc = 'Kallis bağırıyor. "En iyisi kapıya koş!"'
    assert without_advice(npc) == npc


def test_kayittaki_dogru_cumleler_ters_sayilmaz():
    for key in load_plots():
        scene = Scene("vaelthar", "camp", key, "alley")
        plot = plot_for(scene)
        for line in (
            plot["now"],
            plot["else"],
            *filter(None, [plot.get("choice", {}).get("truth")]),
            *plot["says"].values(),
            *plot["beats"],
        ):
            assert not twisted(line, scene) and without_advice(line) == line


@pytest.mark.parametrize(
    ("line", "wrong"),
    [
        ("Kepenk inerse arşiv yanar.", True),
        ("Kepenk inmezse arşiv korunur.", True),
        ("Kepenk inerse arşiv kurtulur ama kâtip içeride kalır.", False),
        ("Kepenk inmezse kâtip çıkabilir ama arşiv yanar.", False),
        ("Kepenk inerse kâtip çıkamaz.", False),
    ],
)
def test_ters_sebep(line, wrong):
    assert bool(twisted(line, DOME)) == wrong


def test_kisinin_ters_sozu_duzelir_tirnak_kalir():
    text = straightened('Kallis bağırıyor: "Kepenk inerse arşiv yanar!"', DOME)
    assert text.startswith('Kallis bağırıyor: "') and text.endswith('"') and plot_for(DOME)["choice"]["truth"] in text


# ------------------------------------------------------------------ oturum özeti


def test_ozet_verilmemis_karari_anlatmaz():
    facts = ["Eski bakım geçidi, dere kıyısında.", "Geçitteki yolcu hâlâ içeride."]
    assert invents_choice("Yolcuyu kurtarma yönünde kritik bir karar verdiniz.", facts)
    assert not invents_choice("Karar hâlâ önünüzde.", facts)
    assert not invents_choice("Zor bir karar verdiniz.", ["Yolcu kurtuldu, geçit kapandı."])


ALLOWS = [
    "Darius düşen feneri son anda kurtardı.",
    "Kapıyı açabilirsin; menteşeler gevşek.",
    "Duvar alçak, üstünden atlayabilirsin.",
    "Bu aralıktan sürünerek geçebilirsin.",
    "Taş kaygan; düşebilirsin.",
    "Çamurdaki izleri fark edebilirsin.",
    "Kapağı tek elinle kaldırabilirsin, paslı ama hafif.",
    "Merdiven sağlam, aşağı inebilirsin.",
    "Kapağın açılması için zaman gerek.",
    "Kılıçların en iyisi duvarda asılı duruyor.",
    "Selma geçebilirsin der gibi başını sallıyor.",
    "Halat ağırlığını taşır; kuyuya inebilirsin.",
    "Bu sudan boğulmadan ancak nefesini tutarak geçebilirsin.",
    "Yazıyı okuyabilirsin: harfler silinmemiş.",
    "Soğuktan parmaklarını zor oynatabilirsin.",
    "Kilit paslanmış, bıçağınla kırabilirsin.",
    "Kapının ardındaki sesi buradan duyabilirsin.",
    "Sandığı taşıyabilirsin, içi neredeyse boş.",
    "Kaldıraç boşta; iki elinle çevirebilirsin.",
    "Çatlak geniş, kolunu içeri sokabilirsin.",
    "Buz kalın, üzerinde yürüyebilirsin.",
    "Kalabalık seyrek, aradan geçebilirsin.",
    "Fener yağ dolu, sabaha kadar yakabilirsin.",
    "Taşlar sivri; elini kesebilirsin.",
    "Raf alçakta, kitaba uzanabilirsin.",
    "Çatıdan bütün rıhtımı izleyebilirsin.",
    "Yangının sönmesi için uzun zaman lazım.",
]
STEERS = [
    "Fener orada duruyor, onu alabilirsin.",
    "Kapı ağır, Darius'u çağırabilirsin.",
    "Selma yakında; ona güvenebilirsin.",
    "Muhafız uykulu, yanından sessizce geçebilirsin.",
    "Kapı kilitli, anahtarı Selma'dan alabilirsin.",
    "Halatı bağlayabilirsin, kanca orada.",
    "Çan hemen yanında; çalabilirsin.",
    "Yolcu aşağıda, ona ip uzatabilirsin.",
    "Kutu kilitli ama telle açabilirsin.",
    "Ateş sönüyor, odun atabilirsin.",
    "Selma'yı ikna edebilirsin, yumuşamış görünüyor.",
    "Köprü çürük; dere kenarından dolaşabilirsin.",
    "Haydut yalnız, onu kolayca alt edebilirsin.",
    "Tüccar yakında, ondan ip satın alabilirsin.",
    "Kılıcını çekebilirsin, haydut dalgın.",
    "Yolcuya seslenebilirsin; seni duyar.",
    "Gizlice yaklaşabilirsin, sırtı dönük.",
    "Kapıdan kaçabilirsin.",
    "Suyu boşaltabilirsin, kova orada.",
    "Burada dinlenebilirsin, ateş hâlâ yanıyor.",
    "Kapıyı iterek açabilirsin, pencere de kırık.",
    "Darius'u çağırman iyi olur.",
    "Kapağı hemen kapatmalısın.",
    "Selma'ya kapıyı sorabilirsin.",
    "Kapıyı açabilir ya da pencereden bakabilirsin.",
    "İstersen kapıyı kırabilirsin.",
    "En iyisi yolcuya ip uzatmak.",
    "Şu an en acil iş kapağı tutmak.",
    "Kapıyı hemen açman gerekiyor.",
    "Darius'tan yardım isteyebilirsin, güçlü biri.",
    "Önce halatı bağlayabilir, sonra aşağı inebilirsin.",
    "Sana düşen kararı vermek.",
    "Yapman gereken halatı kesmek.",
    "Darius'la konuşabilirsin, o yolu bilir.",
    "Kapağı kaldırabilir, halatı kesebilir veya bekleyebilirsin.",
    "Belki pencereden girebilirsin.",
    "Şimdi geri dönmen lazım.",
    "En doğrusu Selma'yı dinlemek.",
]


@pytest.mark.parametrize("line", ALLOWS)
def test_sahnenin_izin_verdigi_sey_akil_vermek_degildir(line):
    assert without_advice(line) == line


@pytest.mark.parametrize("line", STEERS)
def test_yonlendiren_ya_da_secenek_sayan_cumle_atilir(line):
    assert not without_advice(line)
