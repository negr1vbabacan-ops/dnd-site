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
from reflex import words
from vision import MEETING_ON, gives_away, load_visions, vision_of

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

    def last(self, seat="onur"):
        return [m["text"] for m in self.view(seat)["messages"] if m["author"] == "dm"][-1]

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
        assert len(place["sight"]) == 1 and len(place["details"]) == 5
        assert all(person["label"] for person in place["people"])  # tanışılmamış kişi adsız görünür
        for spot in (*place["ways"], *place["people"], *place["hears"], *place["sees"], *place["details"]):
            assert 0 <= spot["x"] <= 100 and 0 <= spot["y"] <= 100
        for stems in (place["stems"], *(item["stems"] for item in (*place["ways"], *place["things"]))):
            re.compile(stems)
    assert BOOK["endings"].keys() == opening["terminal"].keys()
    for after in BOOK["after"].values():
        assert after["places"].keys() == PLACES.keys()
        present = {person["id"] for place in after["places"].values() for person in place["people"]}
        assert after["talk"].keys() <= present
    assert BOOK["after"].keys() == BOOK["endings"].keys()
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


def look(table, seat="onur", said="Etrafıma bakıyorum."):
    """Bakar, açılan zarı atar; masaya yazılan sonuç."""
    table.say(said, seat=seat)
    count = table.count = table.count + 1
    table.seats[seat].post("/api/scenes/alley/rules/check", json={"request_key": f"c{count}"}).raise_for_status()
    return table.last(seat)


@pytest.mark.parametrize(("die", "seen"), [(1, 2), (7, 2), (12, 3), (17, 4), (20, 5)])
def test_the_die_decides_how_much_is_seen(tmp_path, die, seen):
    table, details = Table(tmp_path, dice=[die]), PLACES["avlu"]["details"]
    told = look(table)
    assert not any("kontrolü" in line["text"] for line in table.view()["messages"])
    assert [item["know"] in told for item in details] == [n < seen for n in range(5)]
    assert [item["hint"] in told for item in details] == [n >= seen for n in range(5)]
    # Gözden kaçanın aslı tarayıcıya hiç gitmez, resmin üstüne de yazılmaz.
    sent = json.dumps(table.view(), ensure_ascii=False)
    for item in details[seen:]:
        assert item["know"] not in sent and item["label"] not in sent
    assert {item["label"] for item in details[:seen]} <= {spot["text"] for spot in table.view()["vision"]["sees"]}


def test_the_same_eyes_do_not_roll_twice_but_a_friend_may(tmp_path):
    table = Table(tmp_path, dice=[2, 20])
    look(table)
    left = [d["hint"] for d in PLACES["avlu"]["details"]] + [thing["text"] for thing in PLACES["avlu"]["things"]]
    again = [table.say("Etrafıma bakıyorum.") for _ in range(6)]
    assert set(again) <= {*left, *BOOK["nothing"]} and len(set(again)) == 6  # her bakış başka bir şey
    assert not table.view()["rules"].get("check")
    assert all(item["know"] in look(table, seat="guest") for item in PLACES["avlu"]["details"][:1])
    labels = {d["label"] for d in PLACES["avlu"]["details"]}
    assert labels <= {s["text"] for s in table.view("guest")["vision"]["sees"]}
    assert not labels <= {s["text"] for s in table.view()["vision"]["sees"]}  # gören yalnız odur


def test_following_a_trace_opens_it_without_a_die(tmp_path):
    table, trace = Table(tmp_path, dice=[2]), PLACES["avlu"]["details"][3]
    assert trace["hint"] in look(table) and "çamur" in trace["hint"]
    assert table.say("Çamura bakıyorum.") == trace["know"]


@pytest.mark.parametrize(
    ("said", "skill"),
    [("Etrafıma bakıyorum.", "Perception"), ("Etrafı araştırıyorum.", "Investigation"), ("İz sürüyorum.", "Survival")],
)
def test_how_you_look_picks_the_skill(table, said, skill):
    table.say(said)
    assert table.store.rules.pending_check(table.scene)["label"].startswith(skill)


def test_the_dm_hints_but_never_gives_it_away(tmp_path):
    table = Table(tmp_path, dice=[2])
    look(table)
    turn = build_turn(table.store, table.scene, "onur", "Buralar nasıl görünüyor?")
    assert len(turn.vision["fark_edilen"]) == 2 and len(turn.vision["fark_edilmeyen"]) == 3
    assert gives_away(turn, "Biri buradan sürüklenmiş.")
    assert not gives_away(turn, "Işıklı kapının önündeki çamur biraz karışık.")
    guess = build_turn(table.store, table.scene, "onur", "Biri buradan sürüklenmiş mi?")
    assert not gives_away(guess, "Sürüklenmiş gibi, evet.")
    for place in PLACES.values():
        for item in place["details"]:  # iz kendi aslını ele vermez
            assert not re.search(rf"\b(?:{item['tell']})\b", words(item["hint"])), item["id"]
            assert re.search(rf"\b(?:{item['tell']})\b", words(item["know"])), item["id"]


def test_listening_and_looking_at_one_thing(table):
    assert table.say("Etrafı dinliyorum.").startswith("Kulağa gelenler: çekiç")
    assert table.say("Darağacına bakıyorum.") == PLACES["avlu"]["things"][0]["text"]
    assert "Varnesk Kalesi" in table.say("Neredeyim?")


def test_the_screen_never_lists_tasks_or_moves(table):
    screen = table.view()["vision"]
    assert screen.keys() == {
        *("place", "name", "art", "air", "focus", "fires", "light", "visit", "off", "framed", "door"),
        *("ways", "people", "hears", "sees", "meeting", "beside"),
    }
    assert all("say" not in way and "to" not in way for way in screen["ways"])  # yazı bilgidir, düğme değildir
    assert {way["label"] for way in screen["ways"]} == {"Işıklı kapı", "Taş basamaklar"}


# ------------------------------------------------------------------ gezmek


def test_a_player_walks_only_on_their_own_words_after_returning(table):
    table.say("Taş basamaklardan sura çıkıyorum.", seat="guest")
    assert table.last("guest") == PLACES["sur"]["arrive"]
    assert (table.place, table.view("guest")["vision"]["art"]) == ("avlu", "kale-sur")
    assert [person["name"] for person in table.view("guest")["vision"]["people"]] == ["Ansel"]
    table.say("Avluya iniyorum.", seat="guest")
    table.say("Salona giriyoruz.")  # guest buraya döndüğünden beri susuyor
    assert table.place == "salon" and table.view("guest")["vision"]["place"] == "avlu"
    table.say("Ben de geliyorum.", seat="guest")
    assert table.view("guest")["vision"]["place"] == table.place == "salon"


@pytest.mark.parametrize("said", ["Ben de gelmiyorum, burada kalıyorum.", "Peşinden gitmiyorum."])
def test_declining_to_follow_does_not_move_the_speaker(table, said):
    table.say("Salona giriyoruz.")
    table.say(said, seat="guest")
    assert table.place == "salon" and table.view("guest")["vision"]["place"] == "avlu"
    table.say("Ben de geliyorum.", seat="guest")
    assert table.view("guest")["vision"]["place"] == "salon"


def test_people_are_only_where_they_stand(table):
    assert table.say("Ansel, beni duyuyor musun?") == f"Ansel {BOOK['missing'][0]}"
    table.say("Sura çıkıyorum.")
    assert "burada değil" not in table.say("Ansel, beni duyuyor musun?")
    assert table.say("Tilda, kaç anahtar var?") == f"Tilda {BOOK['missing'][1]}"


def test_a_far_place_is_walked_to_one_door_at_a_time(table):
    assert table.say("Zindana gidiyorum.") == PLACES["salon"]["arrive"]  # aradaki odalar atlanmaz
    table.say("Zindana gidiyorum.", "Zindana gidiyorum.")
    assert table.place == "zindan"
    table.say("Avluya dönüyorum.")
    assert table.place == "avlu"  # yolu artık biliyor
    assert table.say("Zindana gidiyorum.") == PLACES["zindan"]["again"]


@pytest.mark.parametrize(
    ("said", "at"),
    [("Sura çıkıyorum ve Ansel'i omzundan tutuyorum.", "sur"), ('Salona giriyorum ve “Merhaba” diyorum.', "salon")],
)
def test_words_after_the_step_still_reach_the_dm(tmp_path, said, at):
    asked = []

    def decide(turn):
        asked.append((turn.action, turn.vision["place_id"]))
        return local_adventure_dm(turn)

    table = Table(tmp_path, decide=decide)
    table.say(said)
    assert asked == [(said, at)]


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
    assert table.view()["vision"]["people"][0]["name"] == "Dizlerini çekmiş bir adam"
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


@pytest.mark.parametrize("said", ["Sura çıktım.", "sura çıkıcam", "Sura çıkalım", "sura çıkacağım", "sura gidiyom"])
def test_spoken_forms_walk_too(tmp_path, said):
    table = Table(tmp_path)
    table.say(said)
    assert table.place == "sur"


def test_other_verbs_do_not_walk(tmp_path):
    table = Table(tmp_path)
    for said in ("Sana inanıyorum.", "Suru inceliyorum.", "Surdan inmedim."):
        table.say(said)
        assert table.place == "avlu"


# ------------------------------------------------------------------ kararın sonucu


@pytest.mark.parametrize("ending", ["rescued", "withdrawn", "flooded"])
def test_the_choice_is_seen_later_in_every_place(tmp_path, ending):
    table, after = Table(tmp_path), BOOK["after"][ending]["places"]
    finish(table, ending)
    start = BOOK["endings"][ending]["at"]
    assert table.place == start and table.view()["vision"]["light"] == "dawn"
    for to, said in {"avlu": "Avluya dönüyorum.", "sur": "Sura çıkıyorum."}.items():
        if to != table.place:
            assert table.say(said) == after[to]["arrive"]
    ansel = table.say("Ansel, şimdi ne olacak?")
    assert ansel in BOOK["after"][ending]["talk"]["companion_ansel"]
    assert table.say("Etrafıma bakıyorum.").startswith(after["sur"]["sight"][0])
    assert not table.store.rules.pending_check(table.scene)


def finish(table, ending):
    with table.store._transaction(write=True) as db:
        row = db.execute("SELECT scope, state FROM adventure_runs").fetchone()
        state = json.dumps({**json.loads(row["state"]), "ending": ending})
        db.execute("UPDATE adventure_runs SET state=? WHERE scope=?", (state, row["scope"]))


# ------------------------------------------------------------------ kendi yolu


@pytest.mark.parametrize(
    "said",
    [
        "Çalıların arasından gidiyorum.",
        "Ortadan yürüyorum.",
        "Kaleden çıkıp gidiyorum.",
        "Demir kapıdan dışarı çıkıyorum.",
        "Merdivenin arkasından dolanıyorum.",
        "Ormana doğru yürüyorum.",
        "Buradan uzaklaşıyorum.",
        "Çadırların arasından süzülüp aşağı iniyorum.",
    ],
)
def test_an_unlisted_way_is_taken_not_refused(tmp_path, said):
    asked = []

    def decide(turn):
        asked.append(turn.vision)
        return fallback_decision(turn)

    table = Table(tmp_path, decide=decide)
    told, screen = table.say(said), table.view()["vision"]
    wood = any(word in said for word in ("Çalıların", "Ormana"))
    assert screen["off"] and screen["framed"] == wood and screen["name"] == ("Orman içi" if wood else "Yolun dışı")
    assert not (screen["ways"] or screen["people"] or screen["hears"] or screen["sees"])
    assert asked[0]["kendi_yolu"] == said and told in BOOK["off"]["go"]
    assert table.say("Etrafıma bakıyorum.") in BOOK["off"]["stay"]
    table.say("Avluya dönüyorum.")
    screen = table.view()["vision"]
    assert not screen["off"] and screen["place"] == "avlu" and screen["people"]


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ("Kapıdan içeri giriyorum.", "salon"),
        ("Işıklı kapının içinden geçiyorum.", "salon"),
        ("Sola gidiyorum.", "salon"),
        ("Tilda'nın yanından ayrılıp sura çıkıyorum.", "sur"),
        ("Yağmurdan kaçıp içeri giriyorum.", "salon"),
        ("Darağacına doğru yürüyorum.", "avlu"),
        ("Tilda'nın yanına gidiyorum.", "avlu"),
        ("Ateşin başına geçiyorum.", "avlu"),
        ("Burada bekliyorum.", "avlu"),
        ("Gitmiyorum.", "avlu"),
    ],
)
def test_ordinary_steps_stay_on_the_picture(table, said, place):
    table.say(said)
    screen = table.view()["vision"]
    assert not screen["off"] and screen["place"] == place


def test_any_place_can_be_reached_from_off_the_path(table):
    table.say("Çalıların arasından gidiyorum.", "Zindana iniyorum.")
    assert table.place == "zindan" and not table.view()["vision"]["off"]


def test_nobody_from_the_castle_answers_off_the_path(table):
    table.say("Kaleden çıkıp gidiyorum.")
    assert table.say("Tilda, neredesin?") == f"Tilda {BOOK['missing'][0]}"


def test_a_name_comes_after_meeting(table):
    assert "Anahtarlı bir kadın" in {person["name"] for person in table.view()["vision"]["people"]}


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
    assert view["adventure"]["closed"] and view["vision"]["place"] == "salon" and view["vision"]["ways"]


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


def test_a_friends_open_roll_holds_nobody(tmp_path):
    table = Table(tmp_path)
    for line in TO_CELL:
        table.say(line, seat="guest")
    table.say(*TO_CELL, "Kilidi açmaya çalışıyorum.")
    table.say("Merdivene dönüyorum.", seat="guest")
    assert table.view("guest")["vision"]["place"] == "merdiven" and table.place == "zindan"
    assert "check_action" in table.view()["adventure"]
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
