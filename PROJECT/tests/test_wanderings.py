"""Gezerken yolda çıkan küçük olaylar ve haritadaki küçük yerler. Sahte modelle; gerçek model denenmedi."""

import json

import cloud_dm
import interludes
import journey_map
import pytest
from dm_turn import Decision
from interludes import WANDER, wanderings
from ollama_dm import make_dm
from openings import load_openings
from test_interludes import Gate, when
from test_journey import close_first
from test_party import Party
from test_story_after import Table

REAL_ODDS = interludes.odds
WALK = "Merdivene doğru yürüyorum."


@pytest.fixture
def always(monkeypatch):
    monkeypatch.setattr(interludes, "odds", lambda *args, **kwargs: 100)


@pytest.mark.parametrize(
    ("text", "roams"),
    [
        ("Etrafı geziyorum.", True),
        ("Sokaklarda dolaşıyorum.", True),
        ("Ormanda gezintiye çıkıyoruz.", True),
        ("Köprüye yürüyorum.", False),
        ("Etrafı dolaşıp kapıyı açıyorum.", False),
        ("Adamı dolandırıyorum.", False),
        ("Gezmek istemiyorum.", False),
    ],
)
def test_gezmek_ve_yurumek_ayrilir(text, roams):
    assert interludes.roams(text) is roams


def test_yurumek_ve_gezmek_olay_firsatidir():
    assert when(WALK, walked=2) == when("Etrafı geziyorum.", walked=2) == WANDER
    assert when(WALK, walked=1) is None  # iki olay art arda gelmez
    assert when("Selma'ya doğru yürüyorum.", walked=9) is None  # birinin yanına giden bölünmez
    assert when("Selma, burada geziyor musun?", walked=9) != WANDER


def test_gezmek_yurumekten_cok_olay_getirir_ve_bos_yuruyus_ihtimali_buyutur():
    roam, walk = "Etrafı geziyorum.", "Köprüye yürüyorum."
    assert REAL_ODDS(roam, danger=False, missed=0) == 75 and REAL_ODDS(walk, danger=False, missed=0) == 45
    assert REAL_ODDS(roam, danger=True, missed=0) == 40 and REAL_ODDS(walk, danger=True, missed=0) == 20
    assert REAL_ODDS(roam, danger=False, missed=2) == 100


def test_olaylar_tekrar_etmez_ve_tehlikede_yalniz_kucukleri_gelir():
    seen = []
    for _ in wanderings():
        seen.append(interludes.pick(10, seen, danger=False, die=lambda sides: 1))
    assert sorted(seen) == sorted(wanderings())
    assert interludes.pick(10, seen, danger=False, die=lambda sides: sides) in wanderings()
    for roll in (1, 10, 20):
        assert wanderings()[interludes.pick(roll, (), danger=True, die=lambda sides: sides)]["her_yerde"]
    assert wanderings()[interludes.pick(3, (), danger=False, die=lambda sides: 1)]["ton"] == "kotu"


def test_model_olayi_anlatir_zar_duyulmaz_ve_haritada_iz_kalir(tmp_path, always):
    said = "Merdivenin başında topal bir köpek duruyor. Boynundaki levha sallanıyor."
    table = Gate(
        tmp_path,
        {"narration": said, "araya_giris": "Topal bir köpek yolda bekliyor."},
        {"narration": "Köpek kuyruğunu bir kez sallıyor."},
    )
    table.say("onur", WALK)
    first = table.contexts[0]
    assert first["yol_olayi"]["olay"] in {event["olay"] for event in wanderings().values()}
    assert "yer_degisimi" in first and "dm_zari" not in first  # yol kapalıysa DM yine "Dur" diyebilir
    assert table.last("onur") == said
    trail = table.view("onur")["map"]["places"][0]["trail"]
    assert trail == ["Topal bir köpek yolda bekliyor"]
    table.say("onur", "Köpeğe elimi uzatıyorum.")
    assert table.contexts[-1]["onceki_araya_girisler"][-1]["olay"] == trail[0]
    assert {"kind": WANDER, "told": trail[0]} not in table.log()  # aynı olay dökümde iki kez yazmaz
    assert [entry["kind"] for entry in table.log()] == [WANDER]


def test_model_olayi_atlarsa_iz_kalmaz(tmp_path, always):
    table = Gate(tmp_path, {"narration": "Dur, merdiven suyun öte yanında. Suya mı giriyorsun?", "araya_giris": ""})
    table.say("onur", WALK)
    assert table.last("onur").startswith("Dur,") and table.log() == []
    assert table.view("onur")["map"]["places"][0]["trail"] == []


def test_bos_yuruyus_sayilir_ayni_soz_yeniden_zar_atmaz(tmp_path):
    table = Table(tmp_path)
    table.say(WALK)
    store = table.store
    with store._transaction() as db:
        missed = store.interludes._load(db, table.scene)["missed"]["onur"]
    assert missed["count"] == 1
    assert store.interludes.prepare(table.scene, "onur", missed["id"], WALK) is None
    with store._transaction() as db:
        assert store.interludes._load(db, table.scene)["missed"]["onur"] == missed


def test_yanindan_ayrilanin_izi_yenisine_gecmez(tmp_path, always):
    table = Table(tmp_path)
    table.say(WALK)
    assert table.store.interludes.trail(table.scene, "onur")
    table.store.vision.retire(table.scene, "onur", "giden:1", erase=True)
    assert not table.store.interludes.trail(table.scene, "onur")


# ------------------------------------------------------------------ küçük yerler


def test_kucuk_yerler_gidilen_yerin_cevresinde_durur():
    names = [mark["ad"] for mark in journey_map.landmarks().values()]
    assert len(set(names)) == len(names) and not set(names) & {place["ad"] for place in journey_map.places().values()}
    used = {*journey_map.OPENING_SPOTS.values(), *journey_map.BOOK_SPOTS.values()}
    around = {spot: journey_map._around(spot) for spot in used}
    assert all(len(marks) >= 3 for marks in around.values()), {spot: len(marks) for spot, marks in around.items()}
    assert {mark["id"] for marks in around.values() for mark in marks} == set(journey_map.landmarks())


def test_kucuk_yer_yalniz_oraya_varinca_gorunur(tmp_path):
    table = Table(tmp_path)
    seen = table.view()["map"]
    assert "Değirmen Köprüsü" in [mark["ad"] for mark in seen["marks"]]
    assert "Yalnız Çiftlik" not in str(seen) and [sheet["land"] for sheet in seen["sheets"]] == ["Veradan"]
    table = close_first(tmp_path, table=table)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    seen = table.view()["map"]
    assert "Yalnız Çiftlik" in str(seen["marks"]) and seen["way"] == ["karanlik-gecit", "korvath", "saltholm"]


def test_dm_haritadaki_kucuk_yeri_bilir(tmp_path):
    table = Gate(tmp_path, {"narration": "Köprünün taşları ıslak, ortası çukur."})
    table.say("onur", "Değirmen Köprüsü'ne yürüyorum.")
    context = table.contexts[0]
    assert context["haritadaki_kucuk_yerler"][0]["ad"] == "Değirmen Köprüsü"
    assert context["yer_degisimi"]["sahnede_gecmeyen_yer"] == []


@pytest.mark.parametrize("session", load_openings())
def test_yol_olayi_groq_sinirina_sigar(tmp_path, always, session):
    seen = []

    def chat(payload):
        seen.append(payload["messages"])
        reply = {"narration": "Taş zemin ıslak. Su sesi büyüyor.", "intent": "open", "target_id": None}
        return {"message": {"content": json.dumps({**reply, "allow_attack": False})}}

    table = Party(tmp_path, size=2, decide=make_dm("sahte", chat), session=session)
    for index, text in enumerate(("Etrafı geziyorum.", "Bekliyorum.", "Biraz dolaşıyorum.") * 2):
        table.seats["onur"].post("/api/scenes/alley/table", json={"request_key": f"g{index}", "text": text})
    events = [messages for messages in seen if "yol_olayi" in json.loads(messages[-1]["content"])]
    assert events or session == "varnesk"
    for messages in seen:
        kept = json.loads(cloud_dm._groq_messages(messages)[-1]["content"])  # sığmazsa ModelUnavailable
        assert ("yol_olayi" in kept) is (messages in events)


@pytest.mark.parametrize("owner,other", [("onur", "guest"), ("guest", "onur")])
@pytest.mark.parametrize(
    "lines",
    [
        ("DM, sana bir şey fısıldayacağım.", "Etrafta geziniyorum.", "DM, sana bir şey fısıldayacağım.", WALK),
        ("DM, kimse duymasın, etrafta geziniyorum.", "Fısıldıyorum: etrafta geziniyorum."),
    ],
)
def test_fisildanan_yuruyusun_olayi_arkadasin_haritasina_dusmez(tmp_path, always, owner, other, lines):
    told = lambda turn: Decision("Taş sessiz.", interlude="Topal Kelzim peşine takıldı" if turn.interlude else None)  # noqa: E731
    party = Party(tmp_path, 2, decide=told, session="karanlik-gecit")
    party.say(owner, *lines)
    trail = party.store.interludes.trail
    assert trail(party.scene, owner) and not trail(party.scene, other)
    assert "Kelzim" in json.dumps(party.view(owner)["map"]) and "Kelzim" not in json.dumps(party.view(other))
    with party.store._transaction() as db:
        log = party.store.interludes._load(db, party.scene)["log"]
    assert log and all(entry["near"] == [owner] for entry in log)
