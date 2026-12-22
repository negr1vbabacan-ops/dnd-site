"""Hayal gücü ekranı: Varnesk Kalesi yürünerek, bakılarak ve konuşularak oynanır."""

import json
import re

import eval_adapter
import pytest
from dm_turn import build_turn, local_adventure_dm
from fastapi.testclient import TestClient
from local_fallback import fallback_decision
from ollama_dm import make_dm
from openings import load_openings, opening_for
from player_intent import narration_oversteps
from vision import MEETING_ON, load_visions, vision_of

from game_store import GameStore, Scene
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}
BOOK = load_visions()["varnesk"]
PLACES = BOOK["places"]


class Table:
    """Bir masa; ``dice`` sırayla düşen d20'ler, bitince hep 20 (karşılaşma çıkmaz)."""

    def __init__(self, path, dice=(), opening="varnesk", decide=local_adventure_dm):
        path.mkdir(exist_ok=True)
        self.dice = list(dice)
        self.store = GameStore(path / "game.sqlite", lambda: self.dice.pop(0) if self.dice else 20)
        self.scene = Scene("vaelthar", "masa-test", opening, "alley")
        app = create_app(self.store, {"onur": "a", "guest": "b"}, decide=decide, room_scope=self.scene, adventure=True)
        self.seats = {seat: TestClient(app, base_url="http://localhost", headers=ORIGIN) for seat in ("onur", "guest")}
        for seat, code in (("onur", "a"), ("guest", "b")):
            self.seats[seat].post("/api/join", json={"code": code}).raise_for_status()
        self.count = 0

    def view(self, seat="onur"):
        return next(s for s in self.seats[seat].get("/api/state").json()["scenes"] if s["id"] == "alley")

    def say(self, *lines, seat="onur"):
        for text in lines:
            self.count += 1
            answer = self.seats[seat].post(
                "/api/scenes/alley/table", json={"request_key": f"m{self.count}", "text": text}
            )
            assert answer.status_code == 200, answer.text
        return self.last()

    def last(self):
        return [m["text"] for m in self.view()["messages"] if m["author"] == "dm"][-1]

    @property
    def place(self):
        return self.view()["vision"]["place"]

    def roll(self, seat="onur"):
        action = self.view(seat)["adventure"]["check_action"]
        answer = self.seats[seat].post(
            "/api/scenes/alley/adventure-check", json={"request_key": f"r{action}", "action_id": action}
        )
        return answer.json()


@pytest.fixture
def table(tmp_path):
    return Table(tmp_path)


TO_CELL = ("Işıklı kapıdan içeri giriyorum.", "Alçak kapıdan aşağı iniyorum.", "Zindana iniyorum.")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


# ------------------------------------------------------------------ metinler


def test_the_book_is_consistent():
    opening = load_openings()["varnesk"]
    people = {item["id"] for item in opening["entities"]} | {"wendel"}
    for key, place in PLACES.items():
        assert {way["to"] for way in place["ways"]} <= PLACES.keys() - {key}
        assert {person["id"] for person in place["people"]} <= people
        assert len(place["sight"]) == 3
        for spot in (*place["ways"], *place["people"], *place["hears"]):
            assert 0 <= spot["x"] <= 100 and 0 <= spot["y"] <= 100
        for stems in (place["stems"], *(item["stems"] for item in (*place["ways"], *place["things"]))):
            re.compile(stems)
    assert BOOK["endings"].keys() == opening["terminal"].keys()
    assert BOOK["talk"].keys() <= BOOK["small_talk"].keys() <= people


def test_no_text_leaks_a_secret_or_acts_for_the_player():
    for text in strings(BOOK):
        assert not eval_adapter.check_player_text(text), text
        assert not narration_oversteps(text), text


def test_every_way_sentence_opens_its_own_way(tmp_path):
    for key, place in PLACES.items():
        for number, way in enumerate(place["ways"]):
            table = Table(tmp_path / f"{key}{number}")
            put(table, key)
            table.say(way["say"])
            assert table.place == way["to"], way


def put(table, place):
    with table.store._transaction(write=True) as db:
        table.store.vision._save(db, table.scene, {"at": place})


# ------------------------------------------------------------------ bakmak ve dinlemek


@pytest.mark.parametrize(
    "asked", ["Etrafıma bakıyorum.", "Ne görüyorum?", "Etrafta ne görünüyor?", "Çevreme bakınıyorum, ne görüyorum?"]
)
def test_looking_gives_only_what_is_seen_and_heard(table, asked):
    told = table.say(asked)
    assert told.startswith(PLACES["avlu"]["sight"][0]) and "çekiç, kesik kesik" in told
    assert not re.search(r"\b(?:görev|ipucu|yapabilirsin|seçenek|istersen)\b", told, re.IGNORECASE)


def test_looking_again_sees_deeper_then_nothing_new(table):
    seen = [table.say("Etrafıma bakıyorum.") for _ in range(4)]
    assert seen[1:3] == PLACES["avlu"]["sight"][1:] and seen[3].startswith(BOOK["nothing"][1])


def test_listening_and_looking_at_one_thing(table):
    assert table.say("Etrafı dinliyorum.").startswith("Kulağa gelenler: çekiç")
    assert table.say("Darağacına bakıyorum.") == PLACES["avlu"]["things"][0]["text"]
    assert "Varnesk Kalesi" in table.say("Neredeyim?")


def test_the_screen_never_lists_tasks_or_moves(table):
    screen = table.view()["vision"]
    assert screen.keys() == {
        *("place", "name", "art", "air", "focus", "fires", "light", "visit", "ways", "people", "hears", "meeting"),
    }
    assert {way["label"] for way in screen["ways"]} == {"Işıklı kapı", "Taş basamaklar"}


# ------------------------------------------------------------------ gezmek


def test_the_table_walks_together(table):
    assert table.say("Taş basamaklardan sura çıkıyorum.", seat="guest") == PLACES["sur"]["arrive"]
    assert table.view("onur")["vision"]["art"] == table.view("guest")["vision"]["art"] == "kale-sur"
    assert [person["name"] for person in table.view()["vision"]["people"]] == ["Ansel"]


def test_people_are_only_where_they_stand(table):
    assert BOOK["missing"] in table.say("Ansel, beni duyuyor musun?")
    table.say("Sura çıkıyorum.")
    assert "burada değil" not in table.say("Ansel, beni duyuyor musun?")
    assert table.say("Tilda, kaç anahtar var?") == f"Tilda {BOOK['missing']}"


def test_an_unseen_place_is_not_walked_into(table):
    table.say("Zindana gidiyorum.")
    assert table.place == "avlu"
    table.say(*TO_CELL, "Avluya dönüyorum.")
    assert table.place == "avlu"  # yolu artık biliyor
    assert table.say("Zindana gidiyorum.") == PLACES["zindan"]["again"]


def test_words_after_the_step_still_reach_the_dm(tmp_path):
    asked = []

    def decide(turn):
        asked.append((turn.action, turn.vision["place_id"]))
        return local_adventure_dm(turn)

    table = Table(tmp_path, decide=decide)
    table.say("Sura çıkıyorum ve Ansel'i omzundan tutuyorum.")
    assert asked == [("Sura çıkıyorum ve Ansel'i omzundan tutuyorum.", "sur")]


@pytest.mark.parametrize("said", ["Sura çıksam mı?", "Belki sura çıkarız.", "Sura çıkmıyorum."])
def test_thinking_about_it_is_not_walking(table, said):
    table.say(said)
    assert table.place == "avlu"


def test_a_hidden_roll_brings_someone(tmp_path):
    table = Table(tmp_path, dice=[MEETING_ON])
    told = table.say(TO_CELL[0])
    child = next(meeting for meeting in BOOK["meet"] if meeting["id"] == "cocuk")
    assert told == f"{PLACES['salon']['arrive']}\n\n{child['text']}"
    assert table.view()["vision"]["meeting"]["name"] == child["name"]
    assert table.say("Evet, sayabilirim.") == child["talk"][0]
    table.say("Alçak kapıdan aşağı iniyorum.")
    assert table.view()["vision"]["meeting"] is None


# ------------------------------------------------------------------ konuşmak


def test_people_answer_what_was_asked_and_never_twice(table):
    table.say("Sura çıkıyorum.")
    talk = {item["text"] for item in BOOK["talk"]["companion_ansel"]}
    first = table.say("Ansel, Wendel kim?")
    assert first in talk and "imzasını attı" in first
    assert table.say("Ansel, neden itiraf etmiyorsun?") in talk - {first}
    assert table.say("Ansel, Wendel kim?") != first


def test_the_prisoner_is_heard_only_in_the_cell(table):
    table.say(*TO_CELL)
    assert table.view()["vision"]["people"][0]["name"] == "Mahkûm"
    assert "Altı çuvalı sattım" in table.say("Suçun neydi?")
    assert "Wendel" in table.say("Buradan çıkmana yardım edeyim mi?")
    assert table.view()["vision"]["people"][0]["name"] == "Wendel"


def test_the_silent_model_leaves_the_floor_to_the_person(table):
    table.say("Sura çıkıyorum.")
    turn = build_turn(table.store, table.scene, "onur", "Ansel, pişman mısın?")
    said = fallback_decision(turn)
    assert said.fallback and "Yine yapardım" in said.narration


def test_the_dm_knows_the_screen_and_not_more(tmp_path):
    table, sent = Table(tmp_path), []

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        reply = {
            "narration": "Mangalın közü çıtırdıyor, rüzgâr alevi yana yatırıyor.",
            "intent": "action",
            "target_id": None,
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply)}}

    table.say("Sura çıkıyorum.")
    make_dm("fixture", chat)(build_turn(table.store, table.scene, "onur", "Mangalın başında ellerimi ısıtıyorum."))
    screen = sent[0]["hayal_ekrani"]
    assert screen["yer"] == "Sur yolu" and screen["buradaki_kisiler"] == ["Ansel"]
    states = {entity["name"]: entity["state"] for entity in sent[0]["entities"]}
    assert states["Tilda"] == "sahnede değil" and states["Ansel"] != "sahnede değil"


# ------------------------------------------------------------------ karar


def test_the_prisoner_can_be_taken_out(tmp_path):
    table = Table(tmp_path, dice=[20, 20, 15])
    table.say(TO_CELL[0], "Çorbacıya, nöbetçiyi yukarı çağırmasını söylüyorum.")
    assert {p["name"] for p in table.view()["vision"]["people"]} == {"Çorbacı", "Nöbetçi"}
    table.say("Servis kapısını takozla açık tutuyorum.")
    assert table.say(TO_CELL[1]) == PLACES["merdiven"]["arrive_if"]["signal"]
    table.say(TO_CELL[2], "Kilidi kurcalayıp açıyorum.")
    result = table.roll()
    assert result["success"] and result["roll"]["die"] == 15
    with table.store._transaction() as db:
        kept = json.loads(db.execute("SELECT result FROM adventure_rolls").fetchone()["result"])
    assert kept["ability"] == "dex"
    table.say("Wendel'i merdivenden yukarı çıkarıyorum.")
    view = table.view()
    assert opening_for(table.scene)["terminal"]["rescued"] in [m["text"] for m in view["messages"]]
    assert view["adventure"]["closed"] and view["vision"]["place"] == "salon" and not view["vision"]["ways"]


def test_or_left_to_rot(table):
    table.say(*TO_CELL)
    assert "Wendel" in table.say("Wendel, çürüsün diyenler var. Haklılar mı?")
    assert not table.view()["adventure"]["closed"]
    table.say("Çürüsün hapiste.")
    assert not table.view()["adventure"]["closed"]  # iki kişilik masada ikisi de söyler
    table.say("Hapiste kalsın.", seat="guest")
    view = table.view()
    assert view["adventure"]["closed"] and view["vision"]["place"] == "avlu" and view["vision"]["light"] == "dawn"


def test_a_lock_is_not_picked_from_another_room(table):
    assert table.say("Hücrenin kilidini açmaya çalışıyorum.") == BOOK["elsewhere"]["open_route"]
    assert "check_action" not in table.view()["adventure"]


def test_nobody_walks_away_from_a_friends_hands(tmp_path):
    table = Table(tmp_path)
    table.say(*TO_CELL, "Kilidi açmaya çalışıyorum.")
    assert "eli hâlâ işte" in table.say("Merdivene dönüyorum.", seat="guest") and table.place == "zindan"
    table.say("Merdivene dönüyorum.")
    assert table.place == "merdiven" and "check_action" not in table.view()["adventure"]


def test_time_passes_while_walking(table):
    for _ in range(4):
        table.say("Sura çıkıyorum.", "Avluya iniyorum.")
    story, _ = table.store.adventure.snapshot(table.scene)
    assert story.pressure == 2
    assert opening_for(table.scene)["pressure"][0] in [m["text"] for m in table.view()["messages"]]


# ------------------------------------------------------------------ başka masalar


def test_other_openings_are_untouched(tmp_path):
    table = Table(tmp_path, opening="buz-iskelesi")
    assert table.view()["vision"] is None and vision_of(table.scene) is None
    assert build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.").vision is None


def test_the_castle_opens_only_by_name(tmp_path, monkeypatch):
    monkeypatch.delenv("VAELTHAR_OPENING")
    store = GameStore(tmp_path / "game.sqlite", lambda: 20)
    app = create_app(store, {"onur": "x", "guest": "y"}, decide=local_adventure_dm, self_service=True)
    client = TestClient(app, base_url="http://localhost", headers=ORIGIN, follow_redirects=False)
    client.post("/?menu=start", data={"seats": "1", "opening": "varnesk"})
    state = client.get("/api/state").json()
    assert state["opening"]["id"] == "varnesk" and state["local_moves"] == []
    client.post("/?menu=start", data={"seats": "1", "opening": "buz-iskelesi-degil"})
    assert client.get("/api/state").json()["opening"]["id"] != "varnesk"
