"""DM araya girip zar atar: ne zaman, kaç, ne sonuç. Sahte modelle; gerçek model denenmedi."""

import json

import cloud_dm
import interludes
import pytest
from adventure import StoryState
from interludes import CLAIM, CLASH, FAME, FREE, NOISE, ROAD, SEQUEL, band, clean_question, occasion
from ollama_dm import ModelUnavailable, make_dm
from openings import load_openings
from player_intent import resolve, scene_entities
from test_party import Party
from test_plain_questions import play

ENTITIES = scene_entities("alley", False)
COVER = "Selma, bizim goblinin kusuruna bakma, baltaları satılıktır, onları satmak için geldik."


def when(text, *, others=(), log=(), since=9, known=False, people=("guard_selma",), walked=0):
    others = [(line, resolve(line, ENTITIES)) for line in others]
    return occasion(
        text, resolve(text, ENTITIES), others, people=people, known_name=known, log=log, since=since, walked=walked
    )


def held(kind=CLASH, roll=4, weight="orta"):
    return {"id": 7, "kind": kind, "roll": roll, "weight": weight}


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Selma, mal satmaya geldik efendim.", CLAIM),
        ("Biz sadece fakir tüccarlarız.", CLAIM),
        ("Darius'a bağırıyorum: kes sesini!", NOISE),
        ("SENİN YÜZÜNDEN BU HALDEYİZ", NOISE),
        ("Selma, seni gebertirim.", NOISE),
        ("Koşarak merdivene gidiyorum.", ROAD),
        ("Merdivene doğru yürüyorum.", None),
    ],
)
def test_dm_dogru_anda_araya_girer(text, kind):
    assert when(text) == kind


def test_arkadasini_yalanlamak_celiskidir():
    assert when("Baltalarım satılık değil.", others=[COVER], since=1) == CLASH
    assert when("Yalan söylüyor, ona bakma.", others=[COVER], since=1) == CLASH
    assert when("Baltamı omzuma alıyorum.", others=[COVER], since=1) != CLASH
    asked = "Selma, bu kapağı neden sen tutuyorsun?"
    assert when("Selma'ya yalan söylediğini düşündüğümü söylüyorum.", others=[asked], since=1) != CLASH
    assert when("Hava soğuk değil.", others=[COVER], since=1) != CLASH


@pytest.mark.parametrize(
    "text",
    [
        "Insight zarı atmak istiyorum",
        "Gizlenmek için hangi zarı atmam gerekir?",
        "Selma, buraya ne için geldin?",
        "Selma'ya saldırıyorum!",
        "Kapıyı zorluyorum.",
        "Acaba bağırsam mı?",
    ],
)
def test_oyuncunun_zari_ve_sorusu_bolunmez(text):
    assert when(text) is None


def test_fisilti_gurultu_degildir_ve_ara_ust_uste_gelmez():
    assert when("Darius'un kulağına fısıldıyorum: bağırma.") != NOISE
    assert when("Koşarak merdivene gidiyorum.", since=2) is None
    assert when("Darius'a bağırıyorum: kes sesini!", since=1) is None


def test_rastlantinin_devami_gelir_ve_nam_donusumlu():
    walked = {**held(ROAD, 18), "near": ["onur"], "asked": "x", "told": "y"}
    kid = "Çocuğa elimi uzatıyorum."
    assert when(kid, log=[walked], since=2) == SEQUEL
    assert when(kid, log=[walked], since=1) is None  # iki zar art arda gelmez
    assert when("Kimsin sen çocuk?", log=[walked], since=2) is None  # soruya cevap verilir, zar atılmaz
    assert when("Etrafa bakıyorum, kim var burada?", log=[walked], since=2) is None
    assert when("Kılıcımı çekiyorum, bırak o silahı!", log=[walked], since=2) != SEQUEL
    assert when(kid, log=[{**walked, "roll": 10}], since=2) is None
    assert when(kid, log=[{**walked, "kind": SEQUEL}], since=2) is None
    assert when("Koşarak merdivene gidiyorum.", log=[walked], known=True) == FAME


def test_bantlar_ve_metinler_tam():
    assert [band(roll) for roll in (1, 2, 6, 7, 13, 14, 19, 20)] == [0, 1, 1, 2, 2, 3, 3, 4]
    for kind, book in interludes.load().items():
        assert len(book["bantlar"]) == 5
        assert kind == FREE or len(book["yerel"]) == 5 and all(map(clean_question, book["sorular"]))


def test_soru_temizlenir():
    assert clean_question("yürürken neresine çarptın diye zar atıyorum.") == "Yürürken neresine çarptın"
    assert clean_question("ince ses ne kadar gidiyor?") == "İnce ses ne kadar gidiyor"
    for bad in ("", "none", "DC 15 geçer mi", 'Selma "gel" dedi mi', "x" * 200, None):
        assert clean_question(bad) is None


@pytest.mark.parametrize("roll", range(1, 21))
def test_acilis_okunur_ve_gecmisten_silinir(roll):
    text = f"{interludes.opening(roll, 'Sesin ne kadar yükseliyor', roll)}\nSelma dönüyor."
    assert interludes.without_opening(text) == "Selma dönüyor."
    assert not any(char.isdigit() for char in text)


def test_model_zari_ve_ciddiyeti_gorur_sorusunu_kendi_yazar():
    line = 'Selma elini kemerine indiriyor. "Hanginiz doğru söylüyor?"'
    decision, seen = play(
        "Selma, baltalarım satılık değil.",
        {"narration": line, "araya_giris": "Bu iki söz Selma'nın kulağında nasıl çınlıyor?"},
        intent="npc_speech",
        target="guard_selma",
        adventure=StoryState(),
        interlude=held(),
    )
    assert decision.interlude == "Bu iki söz Selma'nın kulağında nasıl çınlıyor" and len(seen) == 1
    note = seen[0]["dm_zari"]
    assert note["sonuc"] == interludes.load()[CLASH]["bantlar"][1] and note["ciddiyet"] == "orta"
    assert "4" not in str(note)  # zar yüzünü model değil sunucu söyler
    text, _ = interludes.stage(held(), decision.narration, decision.interlude, local=False)
    assert "Zar atıyorum… Dört.\nSelma" in text


def test_zarsiz_hamlede_model_araya_giremez():
    decision, seen = play(
        "Kapağa bakıyorum.", {"narration": "Kapak titriyor, su sızıyor.", "araya_giris": "Neye çarptın"}
    )
    assert decision.interlude is None and "dm_zari" not in seen[0]


def test_oyuncu_kellesi_alinmaz_tehdit_serbest():
    assert interludes.kills_player("Kılıç iniyor, kellen yere düşüyor.")
    assert not interludes.kills_player('Selma bağırıyor. "Alın kellelerini, boynun kopacak!"')
    assert not interludes.kills_player("Darius'un kellesi yere düşüyor.")
    bad, good = "Balta iniyor ve kellen kopuyor.", "Selma kapıyı gösteriyor, bir daha dönmemeni istiyor."
    decision, seen = play("Kapıda dikiliyorum.", bad, good, adventure=StoryState(), interlude=held(), intent="action")
    assert decision.narration == good and len(seen) == 2


def test_serbest_anda_model_istemezse_zar_yok():
    assert interludes.stage(held(FREE), "Rüzgâr esiyor.", "", local=False) is None
    assert interludes.stage(held(FREE), "Rüzgâr esiyor.", None, local=True) is None
    text, _ = interludes.stage(held(NOISE, 20), "Kapak titriyor.", None, local=True)
    assert "Yirmi.\nYankı" in text and text.endswith("Kapak titriyor.")


# ------------------------------------------------------------------ gerçek uçlarla, sahte modelle


class Gate(Party):
    """İki oyuncu Karanlık Geçit'te; model her çağrıda sıradaki cevabı verir."""

    def __init__(self, path, *replies):
        self.replies, self.contexts = list(replies), []

        def chat(payload):
            context = json.loads(payload["messages"][1]["content"])
            self.contexts.append(context)
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            base = {"intent": context["intent"], "target_id": context["target_id"], "allow_attack": False}
            return {"message": {"content": json.dumps({**base, **reply}, ensure_ascii=False)}}

        super().__init__(path, size=2, decide=make_dm("sahte", chat), session="karanlik-gecit")

    def rolls(self, *values):
        values = list(values)
        self.store.dice.d20 = lambda: values.pop(0)

    def log(self, seat="onur"):
        return self.store.interludes.own(self.scene, seat)


@pytest.fixture
def gate(tmp_path):
    def make(*replies):
        return Gate(tmp_path, *replies)

    return make


TRADE = "Selma, biz mal satmaya geldik efendim."
AXES = "Selma, yalan söylüyor; baltalarım satılık değil."


def test_tuccar_yalani_ve_goblinin_baltasi(gate):
    table = gate(
        {"narration": 'Selma gözlerini kısıyor. "Ne malıymış bu?"', "araya_giris": "Bu söz ne kadar inandırıcı"},
        {"narration": 'Selma mızrağını indiriyor. "Buradan gidin, bir daha görmeyeyim."', "check_skill": "deception"},
        {"narration": 'Selma sırtını dönüyor. "Sözüm söz."'},
    )
    table.rolls(9, 3)
    table.say("onur", TRADE)
    assert table.last("onur").endswith('Zar atıyorum… Dokuz.\nSelma gözlerini kısıyor. "Ne malıymış bu?"')
    note = table.say("guest", AXES)
    assert "Zar atıyorum… Üç.\nSelma mızrağını" in table.last("guest") and table.last("guest") == table.last("onur")
    assert "roll_note" not in note and not table.view("guest")["rules"].get("pending")
    # Yalanlanan kişi soğur; kovulma sonraki sözde DM'in önünde durur, eski zar cümlesi durmaz.
    mood = table.store.rules.projection(table.scene, "guest")["npcs"]
    assert [entry["id"] for entry in mood] == ["guard_selma"]
    table.say("guest", "Selma, bizi affet?")
    seen = table.contexts[-1]
    assert "bir daha görmeyeyim" in seen["onceki_araya_girisler"][-1]["olan"]
    assert "Zar atıyorum" not in str(seen["recent_in_scene_dialogue"])
    assert [entry["kind"] for entry in table.log("guest")] == [CLASH]


def test_yeniden_denenen_hamlede_zar_degismez(gate):
    ok = {"narration": 'Selma kaşını kaldırıyor. "Devam et."'}
    table = gate(ModelUnavailable("yok"), ok)
    table.rolls(14, 2)
    body = {"request_key": "ayni", "text": TRADE}
    assert table.seats["onur"].post("/api/scenes/alley/table", json=body).status_code == 503
    assert table.seats["onur"].post("/api/scenes/alley/table", json=body).status_code == 200
    assert "On dört." in table.last("onur") and [e["roll"] for e in table.log()] == [14]


def test_yerel_anlatici_da_araya_girer(gate):
    table = gate(ModelUnavailable("yok"), ModelUnavailable("yok"))
    table.rolls(20)
    body = {"request_key": "ayni", "text": "Darius'a bağırıyorum: kes sesini!"}
    for _ in range(2):
        answer = table.seats["onur"].post("/api/scenes/alley/table", json=body)
    assert answer.status_code == 200
    assert "Yirmi.\nYankı bitmek bilmiyor." in table.last("onur")


def test_ayrilan_oyuncunun_kaydi_yenisine_gecmez(gate):
    table = gate({"narration": 'Selma gözlerini kısıyor. "Ne malıymış bu?"'})
    table.rolls(1)
    table.say("onur", TRADE)
    table.store.vision.retire(table.scene, "onur", "giden:1", erase=True)
    assert table.log() == [] and table.log("giden:1") == []


@pytest.mark.parametrize("session", load_openings())
def test_zarli_istem_groq_sinirina_sigar(tmp_path, monkeypatch, session):
    """En dolu hâl: her hamlede araya girilir; zarın sonucu kısa istemde de kalır."""
    monkeypatch.setattr(interludes, "occasion", lambda *args, **kwargs: CLASH)
    seen = []

    def chat(payload):
        seen.append(payload["messages"])
        reply = {"narration": "Taş zemin ıslak. Su sesi büyüyor.", "intent": "open", "target_id": None}
        return {"message": {"content": json.dumps({**reply, "allow_attack": False})}}

    table = Party(tmp_path, size=2, decide=make_dm("sahte", chat), session=session)
    for index, text in enumerate(
        ("Etrafıma bakıyorum, ne görüyorum?", "Muhafız, dün gece kim geçti?", "İniyorum.") * 2
    ):
        body = {"request_key": f"g{index}", "text": text}
        table.seats["onur"].post("/api/scenes/alley/table", json=body)
    assert seen
    for messages in seen:
        kept = json.loads(cloud_dm._groq_messages(messages)[-1]["content"])  # sığmazsa ModelUnavailable
        if "dm_zari" in json.loads(messages[-1]["content"]):  # bekleyen zar varken araya girilmez
            assert kept["dm_zari"]["sonuc"] in interludes.load()[CLASH]["bantlar"]
