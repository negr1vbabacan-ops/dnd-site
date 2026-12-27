"""LB49: ekibin yollarının nasıl kesiştiğini DM seçer."""

import json
from random import Random

import meeting
from fastapi.testclient import TestClient
from meeting import CROSSINGS, Meeting, acceptable, material
from ollama_dm import narration_oversteps
from openings import load_openings, opening_text
from test_intro import SECRET, Room, person, reply

OPENING = load_openings()["yanan-rihtim"]
CAST = [person(), person("Doran", "Güç arıyorum.", ())]
MET = (
    "Ysra ile Doran aynı kayığa iki ayrı yalanla binmişti. Kayıkçı ikisine de inanmayınca kürekleri birlikte çektiler "
    "ve o günden beri yol ayrılmadı."
)


def test_without_a_model_the_dm_still_picks_a_crossing_at_random():
    told = {Meeting(rng=Random(n)).text(OPENING, CAST) for n in range(20)}
    assert len(told) > 2 and all("Ysra ve Doran" in text for text in told)
    assert "eskiden tanıyor" in Meeting().text(OPENING, CAST, ["Doran, Ysra hakkında: S? Köprüde."])
    assert Meeting().text(OPENING, CAST[:1]) == "" and Meeting().text(OPENING, []) == ""
    for line in CROSSINGS:
        assert not narration_oversteps(line.format(names="Ysra ve Doran"), uncommitted=True)


def test_the_models_paragraph_is_told_or_dropped():
    given = material(OPENING, CAST)
    assert acceptable(MET, given, CAST) == MET
    for bad in (
        None,
        "Kısa.",
        MET.replace("Doran", "arkadaşı"),
        MET + " Onları Kızıl Karga'nın adamları kovalıyordu.",
        MET + " Ysra o gece Lenos'u uçurumdan ittiğini söylemedi.",
        MET + ' "Gel," dedi.',
    ):
        assert acceptable(bad, given, CAST) is None
    assert Meeting(lambda payload: reply(MET)).text(OPENING, CAST) == MET
    assert Meeting(lambda payload: reply("Kısa.")).text(OPENING, CAST) != MET


def test_the_paragraph_sits_between_the_place_and_the_people():
    parts = opening_text(OPENING, "", MET).split("\n\n")
    assert parts[1] == MET and parts[2].startswith(OPENING["start"]["companion"])


def test_the_table_hears_how_the_party_met_and_no_secret_is_sent(tmp_path):
    seen = []

    def tell(payload):
        seen.append(payload)
        return reply(MET if "tanisiklik" in payload["messages"][1]["content"] else "bozuk")

    room = Room(tmp_path / "a.sqlite", tell=tell, seats=2)
    guest = TestClient(room.app, base_url="http://localhost", headers={"origin": "http://localhost"})
    code = room.host.get("/api/state").json()["local_room"]["room_code"]
    guest.post("/?menu=join", data={"code": code}, follow_redirects=False)
    Room.join(guest)
    room.character(room.host, "Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.", secret=SECRET)
    room.character(guest, "Doran", hook="Güç arıyorum.")
    alley = room.start(guest, room.host)
    assert MET in alley["messages"][0]["text"]
    assert "uçurum" not in json.dumps(seen, ensure_ascii=False)
    # Aynı karakterler için modele bir kez sorulur.
    assert sum("tanisiklik" in payload["messages"][1]["content"] for payload in seen) == 1


def test_a_lone_traveller_gets_a_reason_instead(tmp_path):
    why = "Ysra kardeşinin izini üç limanda sordu ve hepsi güneyi gösterdi. Son parasını da bu yolculuğa verdi, dönecek yeri kalmadı."
    room = Room(tmp_path / "a.sqlite", tell=lambda payload: reply(why))
    room.character(room.host, "Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.")
    text = room.start()["messages"][0]["text"]
    assert why in text and "bir adı daha var" not in text
    assert meeting.ALONE not in text
