"""27.12: ilk gerçek DM oyunundaki sözler (kişi adları değiştirildi). Söz kime, zar ne zaman, geçmişi kim bilir (simüle)."""

import json

import addressing
import own_past
import pytest
from adventure import StoryState
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from dm_style import rest_worn, worn_things
from ollama_dm import is_clarification, make_dm
from openings import load_openings
from player_intent import resolve, scene_entities
from roll_intent import detect
from test_plain_questions import play
from test_story_after import Table
from turn_notes import just_walks
from v4_turn import departures, still_gone

from game_store import Scene

QUAY = Scene("vaelthar", "camp", "session", "alley")
OWN = {
    "hook": "Komutan Marvek'i arıyorum. Gemiyi neden bıraktığını ona soracağım.",
    "story": "Kıyıda büyüdüm. Kız kardeşim Elira limanda çalışırdı. Son gemim yandı, on iki adamım öldü. "
    "[Ateşi ben yaktım.]",
    "traits": {"joy": "Kardeşim Elira.", "look": "Sol elinde yanık izi var."},
    "secret": "Ateşi ben yaktım.",
}
MINE = own_past.record(OWN, {"name": "Toran"})
PEOPLE = scene_entities(QUAY, False)


# ------------------------------------------------------------------ söz kime, ne kadarı söz


@pytest.mark.parametrize(
    ("text", "seats", "to"),
    [
        ("DM, benim kardeşimin ismini biliyor musun?", ("ada",), addressing.DM),
        ("Benim kılıcımın adı neydi DM?", (), addressing.DM),
        ("Ambarların arasından gidiyorum şu an.", ("ada",), addressing.GAME),
        ("Selma, telefon ne demek?", ("ada",), addressing.GAME),
        ("Kanka şarjım bitiyor.", ("ada",), addressing.TABLE),
        ("Annem çağırıyor, geliyorum.", ("ada",), addressing.TABLE),
        ("Hadi yola çıkalım!", ("ada",), addressing.GAME),
    ],
)
def test_sozun_muhatabi(text, seats, to):
    assert addressing.whom(text, seats=seats, entities=PEOPLE) == to


def test_dolgu_sozu_sira_harcamaz_ve_bozuk_ses_bir_kez_sorulur(tmp_path):
    calls = []
    table = Table(tmp_path, dm=lambda turn: calls.append(turn) or "Lamba titriyor.")

    def spoken(text):
        return table.post("/table", {"text": text, "spoken": True}).json()

    for line in ("Eee...", "Önce,"):
        assert spoken(line)["kind"] == "ignored"
    assert not calls
    decision, seen = play("Yerthar.")
    assert addressing.is_ask_again(decision.narration) and "Yerthar" in decision.narration and not seen
    assert not is_clarification(decision.narration)
    table.dm = decision.narration
    spoken("Yerthar.")
    assert spoken("Yirthar.")["kind"] == "ignored"  # ikinci kez sorulmaz


def test_masa_sohbeti_oyuna_girmez(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"), dm="Lamba titriyor.")
    body = {"text": "Kanka telefonum çalıyor.", "spoken": True}
    reply = table.post("/table", body).json()
    assert reply["outside"] and not table.turns


def test_ekrandaki_soz_ham_dm_e_giden_temiz(tmp_path):
    table = Table(tmp_path, dm="Lamba titriyor.")
    raw = "Sürgünün bir günü var. Hayduda yaklaşıyorum ve bakıyorum."
    table.post("/table", {"text": raw, "spoken": True})
    assert table.turns[0].action == "Hayduda yaklaşıyorum ve bakıyorum."
    assert any(message["text"] == raw for message in table.view()["messages"])


# ------------------------------------------------------------------ DM masadan konuşur


@pytest.mark.parametrize("line", ["Benim kardeşimin ismini biliyor musun?", "DM, kardeşimin adı neydi?"])
def test_ad_sorusunun_cevabi_kayittan_gelir(line):
    decision, seen = play(line, own_record=MINE, to_table=True)
    assert decision.narration == "Kardeşinin adı Elira." and not seen


def test_neden_sorusu_kayitla_ve_yalniz_dm_sesiyle_cevaplanir():
    line = "Ben Marvek'i neden arıyordum?"
    assert own_past.asks(line, MINE)
    good = "Gemiyi neden bıraktığını soracaktın ona; bu yüzden Marvek'in peşindesin."
    names = own_past.names_in(MINE)
    decision, seen = play(line, good, own_record=MINE, to_table=True, names_said=names)
    assert decision.narration == good and "neden bıraktığını" in json.dumps(seen[0], ensure_ascii=False)
    assert "Ateşi ben" not in json.dumps(seen[0], ensure_ascii=False)
    npc = 'Selma omuz silkiyor. "Onu ben bilmem."'
    decision, seen = play(line, npc, npc, own_record=MINE, to_table=True, names_said=names)
    assert len(seen) == 2 and "Komutan Marvek'i arıyorum" in decision.narration and "Selma" not in decision.narration


@pytest.mark.parametrize("line", ["Ne görüyorum?", "Bu kadın kardeşime benziyor mu?", "Selma nerede?"])
def test_sahne_sorusu_gecmis_sorusu_degildir(line):
    assert not own_past.asks(line, MINE)


# ------------------------------------------------------------------ kişiler geçmişi bilmez


def test_kisi_soylenmemis_kardesi_anamaz():
    leak = 'Selma başını çeviriyor. "Kardeşini arıyorsan ateşe bak. Kapağı ben tutuyorum."'
    decision, seen = play("Selma'ya soruyorum, ne oldu burada?", leak, leak, own_record=MINE, target="guard_selma")
    assert len(seen) == 2 and "bilmiyor" in seen[1]["retry_note"]
    assert "ardeşin" not in decision.narration and "Kapağı ben tutuyorum" in decision.narration
    told = "Selma, kardeşimi arıyorum."
    decision, seen = play(
        "Selma'ya soruyorum, gördün mü?", leak, own_record=MINE, said_aloud=told, target="guard_selma"
    )
    assert decision.narration == leak and len(seen) == 1


def test_gecmis_hakkindaki_yalan_zar_acar():
    bluff = {"narration": 'Selma seni süzüyor. "Kimse yoktu demek."', "check_skill": "deception"}
    decision, seen = play(
        "Son gemimde kimse yoktu.", bluff, own_record=MINE, context_target="guard_selma", target=None, intent="open"
    )
    assert "on iki adamım öldü" in " ".join(seen[0]["karakterin_kaydi"]) and "yalan" in seen[0]["gecmis_beyani_kapsami"]
    assert "Ateşi ben" not in json.dumps(seen[0], ensure_ascii=False)
    assert decision.check[0] == "deception"
    assert own_past.claims("Herkes kurtuldu.", ("Biliyor musun? Son gemimde kimse yoktu.",)) and not own_past.claims(
        "Herkes kurtuldu."
    )


# ------------------------------------------------------------------ zar, yürüyüş, "Dur"


@pytest.mark.parametrize(
    "line", ["O zaman gemiye doğru yürüyorum.", "Tekneden iniyorum.", "Ambarların arasından gidiyorum şu an."]
)
def test_yuruyuse_zar_acilmaz(line):
    assert just_walks(line)
    reply = {
        "narration": "Tahtalar ayağının altında gıcırdıyor.",
        "adventure_move": "open_route",
        "adventure_risk": "risky",
    }
    decision, _ = play(line, {**reply, "check_skill": "athletics"}, intent="action", adventure=StoryState())
    assert decision.adventure_move is None and decision.check is None


def test_tehlikeli_yol_ve_baska_is_yuruyus_sayilmaz():
    for line in ("Alevin içinden yürüyorum.", "Gizlice yaklaşıyorum.", "Duvarı inceliyorum.", "Hayduda inanıyorum."):
        assert not just_walks(line), line


def test_atiyorum_ve_diyorum_ki_insight_degildir():
    assert detect("Pelerinimi ıslatıp alevin üzerine atıyorum ve diyorum ki,") is None
    assert detect("Insight zarı atıyorum.").key == "insight"
    assert addressing.cleaned("Yavaşça uzaklaşıyorum ve tekne deniyorum.").endswith("tekneden iniyorum.")


def test_dm_dur_deyip_yeri_sorabilir():
    ask = "Dur, hâlâ geçidin ağzındasın; kuleye buradan yol yok. Geri mi dönüyorsun?"
    decision, seen = play("Kulenin arasından gidiyorum.", ask, intent="action")
    assert (
        decision.narration == ask and len(seen) == 1 and seen[0]["yer_degisimi"]["sahnede_gecmeyen_yer"] == ["Kulenin"]
    )
    _, seen = play(
        "Kulenin arasından gidiyorum.",
        "Taşların arasında rüzgâr dolanıyor.",
        recent_dialogue=(("dm", ask),),
        intent="action",
    )
    assert seen[0]["yer_degisimi"]["zaten_soruldu"]


def test_yanindan_uzaklasilan_kisi_gitmis_sayilmaz():
    names = {"companion_orlim": "Orlim", "guard_nesvar": "Nesvar"}
    wrong = "Orlim'den uzaklaşırken botun halkasına uzanıyorsun."
    assert not departures(wrong, names) and departures("Orlim iskeleden uzaklaşıyor.", names) == {"companion_orlim"}
    assert not still_gone({"companion_orlim"}, [wrong], names)  # eski kayıttaki yanlış kapanış iyileşir


def test_adiyla_seslenilen_kisi_muhataptir():
    vow = "Darius ve Selma konuşuyor. Söz veriyorum, Selma."
    found = resolve(vow, PEOPLE)
    assert (found.kind, found.target_id) == ("npc_speech", "guard_selma")
    assert resolve("Darius'a bakıyorum, kapıyı açıyorum.", PEOPLE).target_id == "companion_darius"


# ------------------------------------------------------------------ tekrar ve hedef satırı


def test_donup_duran_nesne_dinlenir():
    told = [
        ("dm", "Nesvar baltasını omzuna dayıyor."),
        ("dm", "Baltanın sapı kayarken Nesvar sana bakıyor."),
        ("dm", "Nesvar elindeki baltayı indiriyor."),
    ]
    worn = worn_things(told, "Çana bakıyorum.", ["Nesvar"])
    assert worn and worn[0].startswith("balta")
    assert not worn_things(told, "Baltasına bakıyorum.", ["Nesvar"])
    text = 'Nesvar baltasını taşa yaslıyor. "Halatı çözecek bir el lazım, sen gelir misin?" diyor Nesvar.'
    assert rest_worn(text, worn) == '"Halatı çözecek bir el lazım, sen gelir misin?" diyor Nesvar.'
    assert rest_worn("Nesvar baltasını indiriyor.", worn) == "Nesvar baltasını indiriyor."


@pytest.mark.parametrize("key", load_openings())
def test_hedef_satiri_yapilani_gosterir(key):
    opening = load_openings()[key]
    lines = [
        StoryState(**state).public(opening)["message"]
        for state in ({}, {"secure": True}, {"open_route": True}, {"secure": True, "open_route": True})
    ]
    assert len(set(lines)) == 4


def test_islak_pelerin_alevi_bastirir(tmp_path):
    table = Table(tmp_path, "yanan-rihtim")
    seen = {}

    def chat(payload):
        seen["text"] = payload["messages"][1]["content"]
        reply = {"narration": "Pelerin alevin üstüne kapanıyor.", "intent": "action", "target_id": None}
        return {"message": {"content": json.dumps({**reply, "allow_attack": False}, ensure_ascii=False)}}

    from dm_turn import build_turn

    turn = build_turn(table.store, table.scene, "onur", "Pelerinimi ıslatıp alevin üzerine atıyorum.")
    assert make_dm("mock", chat)(turn).adventure_move == ("secure", "safe", False)


# ------------------------------------------------------------------ yedek DM


def test_yedek_dm_sinira_sigar():
    payloads = []

    def chat(payload):
        payloads.append(payload["messages"])
        reply = {"narration": "Lamba titriyor yavaşça.", "intent": "open", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply)}}

    from test_plain_questions import TurnContext

    turn = TurnContext("?", QUAY, "Marvek kimdi DM?", False, None, (), player="onur", own_record=MINE, to_table=True)
    make_dm("mock", chat)(turn)
    backup = _groq_messages(payloads[0])
    assert sum(len(item["content"]) for item in backup) < GROQ_PROMPT_CHARS / 2
    assert "Marvek" in backup[1]["content"]
