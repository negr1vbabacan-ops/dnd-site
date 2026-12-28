"""Her yeni kampanya dünyanın başka bir köşesinde açılır; kayıtlı dünyalar menüde görünür."""

import json
import re
from pathlib import Path

import eval_adapter
import openings as openings_module
import pytest
import worlds
from adventure import MOVES, StoryState
from dm_audit import audit
from dm_turn import Decision, TurnContext, build_turn, fight_opening, local_adventure_dm, local_moves, public_outcome
from fastapi.testclient import TestClient
from journey_map import OPENING_SPOTS
from lobby import BOND_NPC_IDS, bond_npcs
from local_rooms import LocalRooms
from npc_profiles import load_profiles, moods
from ollama_dm import adventure_note, localized, make_dm, place_facts, scene_answer
from openings import (
    DEFAULT_OPENING,
    PREVIEW,
    load_openings,
    met,
    opening_for,
    opening_text,
    pick_opening,
    public_opening,
    recap,
)
from player_intent import (
    LOCALS,
    NPC_TARGETS,
    PEDDLER,
    VISITORS,
    card_id,
    combat_targets,
    narration_oversteps,
    resolve,
    scene_entities,
)
from reflex import words
from rules_room import foe_stats
from voice_output import voice_segments
from world_pack import load_pack

from game_store import GameStore, Scene
from room_app import create_app

OPENINGS = load_openings()
ELSEWHERE = [key for key in OPENINGS if key != DEFAULT_OPENING]
#: Yeni kampanyanın sırayla düştüğü köşeler; önizleme açılışı yalnız adıyla açılır.
ROTATION = [key for key in OPENINGS if key not in PREVIEW]
ORIGIN = {"origin": "http://localhost"}


def scene_of(key, name="alley"):
    return Scene("vaelthar", "masa-test", key, name)


# ------------------------------------------------------------------ metinler


def test_there_is_an_opening_in_every_region():
    assert {opening["region"] for opening in OPENINGS.values()} == {
        "Veradan",
        "Skarvheim",
        "Caerwen",
        "Asterion",
        "Mirzahar",
        "Drael",
    }


@pytest.mark.parametrize("key", OPENINGS)
def test_an_opening_is_complete(key):
    opening, default = OPENINGS[key], OPENINGS[DEFAULT_OPENING]
    extra = {"cards", "enemy_card", "dm_note"} if key != DEFAULT_OPENING else set()
    assert set(opening) - {"tames"} == set(default) | extra
    for table in ("results", "failures", "terminal", "terminal_unguarded", "confirm", "news"):
        assert opening[table].keys() == default[table].keys(), table
    assert [move[:2] for move in opening["moves"].values()] == [move[:2] for move in default["moves"].values()]
    assert {move[0] for move in opening["moves"].values()} <= set(MOVES)
    people = {opening["guard"], opening["companion"], opening["worker"]}
    assert people <= {item["id"] for item in opening["entities"]}
    assert set(opening["reactions"]) == people
    assert set(opening["fight"]) == people | {"opponent_bandit", PEDDLER}
    assert {bond["id"] for bond in opening["bonds"]} == {opening["guard"], opening["companion"]} <= BOND_NPC_IDS
    # Ayrı bir giriş metni: önce dünya, sonra oyuncuların önündeki sahne.
    # Sahneden önce yalnız olayın başlangıcı anlatılır; evrenin geri kalanı oyunda çıkar.
    assert len(opening["prologue"]) == 1 and 90 <= len(opening_text(opening).split()) <= 175


@pytest.mark.parametrize("key", load_openings())
def test_the_recap_says_where_who_and_why(key):
    """Oyuncu hikâyeden önce yerini, yanındakileri ve amacını bilir."""
    opening = load_openings()[key]
    text = " ".join(recap(opening, "Ama Ysra için bu yolun bir adı daha var: güç arayışı."))
    assert opening["region"] in text and "Amacınız" in text and text.endswith("güç arayışı.")
    names = {item["id"]: item["name"] for item in opening["entities"]}
    assert names[opening["companion"]] in text
    # Varnesk'te kapıdaki kadının adı ancak tanışınca söylenir (VISIONS.json).
    assert (names[opening["guard"]] in text) == (key != "varnesk")
    assert opening_text(opening).startswith(recap(opening)[0])
    assert met(opening, opening["companion"]) in text and met(opening, "severin_vask") == ""
    # Başka maceranın kişileri buraya karışmaz.
    others = {n for k, o in load_openings().items() if k != key for n in (b["name"].split()[-1] for b in o["bonds"])}
    said = json.dumps([text, public_opening(Scene("vaelthar", "c", key, "alley"))], ensure_ascii=False)
    assert not [name for name in others if name in said]


def test_the_first_screen_pins_the_place_on_the_map():
    places = json.loads((Path(openings_module.__file__).parent / "harita/veri/yerler.json").read_text(encoding="utf-8"))
    spots = {place["id"]: [place["x"], place["y"]] for place in places["yerler"]}
    for key, opening in load_openings().items():
        assert opening["start"]["spot"] == spots.get(OPENING_SPOTS.get(key))


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


@pytest.mark.parametrize("key", OPENINGS)
def test_no_opening_leaks_a_secret_or_moves_the_player(key):
    opening = OPENINGS[key]
    for text in strings(opening):
        assert not eval_adapter.check_player_text(text), text
    assert not narration_oversteps(opening_text(opening), uncommitted=True)
    for group in ("results", "failures", "terminal", "terminal_unguarded"):
        for text in opening[group].values():
            assert not narration_oversteps(text), text


def test_people_do_not_repeat_and_have_their_own_card():
    assert len(NPC_TARGETS) == 3 * len(OPENINGS) + 1 + len(VISITORS) + sum(map(len, LOCALS.values()))
    cards = load_profiles()
    for key in ELSEWHERE:
        ids = {OPENINGS[key]["enemy_card"], *combat_targets(scene_of(key))} - {PEDDLER}
        assert ids == set(OPENINGS[key]["cards"]) and ids <= cards.keys()
        assert all(cards[npc]["gender"] in {"female", "male"} for npc in ids)
        assert all(cards[npc][field] for npc in ids for field in ("cover", "tell", "warm", "cold"))


@pytest.mark.parametrize("key", ELSEWHERE)
def test_the_dm_never_hears_another_tables_people(key):
    note = adventure_note(key) + localized("Selma kapıda. Darius: gel.", key)
    foreign = {person["name"] for other, opening in OPENINGS.items() if other != key for person in opening["bonds"]} | {
        "Haydut",
        "Yolcu",
    }
    assert not {name for name in foreign if re.search(rf"\b{name}", note)}
    assert "## Yapılandırılmış karar" in note and "adventure_risk" in note


# ------------------------------------------------------------------ sahne


def test_an_unknown_or_old_session_is_karanlik_gecit():
    assert opening_for(Scene("w", "c", "masa-denemesi", "alley")) is OPENINGS[DEFAULT_OPENING]
    assert opening_for("alley") is opening_for(None) is OPENINGS[DEFAULT_OPENING]


@pytest.mark.parametrize("key", OPENINGS)
def test_people_are_heard_fought_and_voiced_by_name(key):
    scene, opening = scene_of(key), OPENINGS[key]
    entities = scene_entities(scene, False)
    guard = next(item for item in entities if item.id == opening["guard"])
    assert resolve(f"{guard.name}, burada ne oluyor?", entities).target_id == guard.id
    assert resolve(f"{opening['enemy']['name']} hedefine saldırıyorum", entities).attack
    assert foe_stats(scene, "opponent_bandit")["name"] == opening["enemy"]["name"]
    assert foe_stats(scene, opening["worker"])["temper"] == "flees"
    line = f"{opening['enemy']['name']} sırıtıyor: “Uzak dur.”"
    speaker = [actor for actor, *_ in voice_segments(line, scene) if actor != "dm"]
    assert speaker == [opening.get("enemy_card", "opponent_bandit")]
    fallen = public_outcome({"event_id": 1, "target_id": guard.id, "reaction": "fallen", "hit": True, "hp": 0})
    assert guard.name in fallen["text"]


@pytest.mark.parametrize("key", OPENINGS)
def test_where_am_i_is_answered_from_this_opening(key):
    facts = place_facts(scene_of(key))
    assert facts[0]["ad"] == OPENINGS[key]["title"] and facts[0]["bolge"] == OPENINGS[key]["region"]
    assert OPENINGS[key]["region"] in {fact["ad"] for fact in facts}


@pytest.mark.parametrize("key", ROTATION)  # kalenin tamamı test_vision.py içinde yürünerek oynanır
def test_the_whole_story_can_be_played(key, tmp_path):
    store = GameStore(tmp_path / "game.sqlite", lambda: 20)
    scene, opening = scene_of(key), OPENINGS[key]
    app = create_app(store, {"onur": "a", "guest": "b"}, decide=local_adventure_dm, room_scope=scene, adventure=True)
    client = TestClient(app, base_url="http://localhost")
    client.post("/api/join", json={"code": "a"}, headers=ORIGIN).raise_for_status()
    first = client.get("/api/state").json()
    shared = next(item for item in first["scenes"] if item["id"] == "alley")
    assert first["opening"]["title"] == shared["title"] == opening["title"]
    assert shared["messages"][0]["text"] == opening_text(opening)
    assert shared["adventure"]["message"] == opening["status"]
    steps = [step for step in local_moves(scene) if local_moves(scene)[step][0] != "withdraw"]
    for number, text in enumerate(steps):
        reply = client.post("/api/scenes/alley/table", json={"request_key": f"m{number}", "text": text})
        assert reply.status_code == 200, reply.text
        view = next(item for item in client.get("/api/state").json()["scenes"] if item["id"] == "alley")
        if check := view["adventure"].get("check_action"):
            client.post(
                "/api/scenes/alley/adventure-check", json={"request_key": f"r{number}", "action_id": check}
            ).raise_for_status()
    view = next(item for item in client.get("/api/state").json()["scenes"] if item["id"] == "alley")
    assert view["adventure"]["closed"] and view["adventure"]["message"].startswith(opening["terminal"]["rescued"])
    # Haber dünya saatiyle yola çıkar ve bu köşenin sözleriyle anlatılır.
    store.world.advance(scene, "later", 60)
    known = store.memory.retrieve(
        scene, "haber", viewers=("onur", "guest"), speakers=(opening["companion"],), budget=4000
    )
    assert {opening["news"]["rescued"]} <= {record.content for record in known}


@pytest.mark.parametrize("key", ELSEWHERE)
def test_the_dm_prompt_belongs_to_the_opening(key, tmp_path):
    store = GameStore(tmp_path / "game.sqlite", lambda: 10)
    scene, opening = scene_of(key), OPENINGS[key]
    create_app(store, {"onur": "a", "guest": "b"}, room_scope=scene, adventure=True)
    guard = next(item["name"] for item in opening["entities"] if item["id"] == opening["guard"])
    sent = []

    def chat(payload):
        sent.append(payload)
        reply = {
            "narration": f"{guard} başını kaldırmadan konuşuyor. \"Uzun sürmez.\"",
            "intent": "npc_speech",
            "target_id": opening["guard"],
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    turn = build_turn(store, scene, "onur", f"{guard}, ne kadar vaktimiz var?")
    assert "Uzun sürmez" in make_dm("fixture", chat)(turn).narration
    whole = json.dumps(sent[0]["messages"], ensure_ascii=False)
    assert not re.search(r"\b(?:Selma|Darius)", whole)
    assert opening["dm_note"]["setting"][:60] in sent[0]["messages"][0]["content"]
    context = json.loads(sent[0]["messages"][1]["content"])
    assert context["npc_context"]["profiles"].keys() == {opening["guard"]}


@pytest.mark.parametrize("key", OPENINGS)
def test_the_wandering_peddler_sells_in_every_corner(key, tmp_path):
    store, scene = GameStore(tmp_path / "game.sqlite", lambda: 10), scene_of(key)
    create_app(store, {"onur": "a", "guest": "b"}, room_scope=scene, adventure=True)
    said = "Baldomar, bıçağı alıyorum."
    message = store.post_table_message(scene, "onur", "buy", said)["id"]
    assert "artık sende" in store.goods.turn(scene, "onur", message, said).note
    assert "satıcı" in OPENINGS[key]["scene"]


@pytest.mark.parametrize("key", OPENINGS)
def test_everyone_who_can_be_attacked_opens_a_fight_with_their_own_line(key):
    scene = scene_of(key)
    for foe in {"opponent_bandit", *combat_targets(scene)}:
        assert fight_opening(scene, foe).startswith(foe_stats(scene, foe)["name"])


def test_a_mood_reads_the_card_of_this_openings_enemy():
    scene = scene_of("buz-iskelesi")
    found = moods(["opponent_bandit"], {"opponent_bandit": [{"change": "trust"}]}, lambda npc: card_id(scene, npc))
    assert load_profiles()["opponent_smuggler"]["warm"] in found["opponent_bandit"]["manner"]


def test_the_fallback_answer_names_the_place_of_this_opening():
    scene = scene_of("buz-iskelesi")
    turn = TurnContext("", scene, "Neredeyim?", False, None, (), adventure=StoryState())
    answer = scene_answer(turn, scene_entities(scene, False), place=True)
    assert answer.startswith("Burası ") and "Hrafnvik" in answer
    assert "Karanlık Geçit" not in answer


def test_a_stranger_from_another_opening_is_an_invented_name():
    turn = TurnContext("", scene_of("buz-iskelesi"), "Etrafa bakıyorum.", False, None, (), adventure=StoryState())
    kinds = {issue.kind for issue in audit("Ingrun zinciri bırakıp Selma'ya dönüyor.", turn)}
    assert kinds == {"unknown_name"}
    assert not audit("Ingrun zinciri bırakmadan başını sallıyor.", turn)


def test_bond_people_start_with_the_ones_here():
    assert [item["name"] for item in bond_npcs(scene_of("kul-firtinasi"))][:2] == [
        "Kapı Anası Ysald",
        "Külokur Morrick",
    ]
    assert "Selma" not in {item["name"] for item in bond_npcs(scene_of("kul-firtinasi"))}


def test_opening_places_are_public_canon():
    names = {words(entry["name"]) for entry in load_pack()["entries"] if entry["reveal"] == "public"}
    for opening in OPENINGS.values():
        assert words(opening["region"]) in names


# ------------------------------------------------------------------ seçim


def test_the_next_campaign_is_never_in_the_same_corner(monkeypatch):
    monkeypatch.delenv("VAELTHAR_OPENING")
    played = []
    for _ in range(3 * len(ROTATION)):
        played.append(pick_opening(played))
    assert all(a != b for a, b in zip(played, played[1:]))
    # Bir köşe, diğerleri görülmeden ikinci kez gelmez.
    assert {played.count(key) for key in ROTATION} == {3} and not set(PREVIEW) & set(played)


def test_an_old_table_counts_as_karanlik_gecit(monkeypatch, tmp_path):
    monkeypatch.delenv("VAELTHAR_OPENING")
    store = GameStore(tmp_path / "game.sqlite")
    rooms = LocalRooms(store._transaction)
    old = rooms.lookup(rooms.start())[0]
    with store._transaction(write=True) as db:
        db.execute("DELETE FROM local_room_worlds")
    assert rooms.world(old) == (DEFAULT_OPENING, 4)
    new = {rooms.world(rooms.lookup(rooms.start())[0])[0] for _ in range(len(ROTATION) - 1)}
    assert new == set(ELSEWHERE) - set(PREVIEW)


# ------------------------------------------------------------------ kayıtlı dünyalar


@pytest.fixture
def table(tmp_path, monkeypatch):
    monkeypatch.delenv("VAELTHAR_OPENING")
    store = GameStore(tmp_path / "game.sqlite", lambda: 20)
    app = create_app(store, {"onur": "legacy", "guest": "legacy-2"}, decide=local_adventure_dm, self_service=True)
    return store, app


def browser(app):
    return TestClient(app, base_url="http://localhost", headers=ORIGIN, follow_redirects=False)


def start(client, seats):
    assert client.post("/?menu=start", data={"seats": str(seats)}).headers["location"].startswith("/?play=1")
    return client.get("/api/state").json()


def open_table(host, *friends):
    """Herkes hazır der, öncü masayı açar."""
    for client in (*friends, host):
        room = client.get("/api/state").json()["local_room"]
        client.headers["x-vaelthar-seat"] = room["id"] + "/" + room["seat"]
        client.post("/api/lobby/ready", json={"ready": True}).raise_for_status()
    host.post("/api/lobby/start", json={}).raise_for_status()


def listed(client, codes=()):
    response = client.post("/api/worlds", json={"codes": list(codes)})
    assert response.status_code == 200, response.text
    return response.json()["worlds"]


def test_a_table_is_solo_until_a_friend_sits_down(table):
    _, app = table
    host, friend = browser(app), browser(app)
    assert start(browser(app), 2)["solo"] is False
    room = start(host, 1)
    assert room["solo"] is True
    friend.post("/?menu=join", data={"code": room["local_room"]["room_code"]})
    assert host.get("/api/state").json()["solo"] is False


def test_every_table_is_listed_with_its_size_and_land(table):
    _, app = table
    host = browser(app)
    solo, trio = start(host, 1), start(host, 3)
    assert solo["opening"]["id"] != trio["opening"]["id"]
    rows = listed(host)
    assert [row["id"] for row in rows] == [trio["local_room"]["id"], solo["local_room"]["id"]]
    assert [row["party"] for row in rows] == ["3 kişilik oyun", "Tek kişilik oyun"]
    assert [row["land"] for row in rows] == [state["opening"]["region"] + " toprakları" for state in (trio, solo)]
    assert [row["current"] for row in rows] == [True, False]
    assert {row["status_label"] for row in rows} == {"Hazırlanıyor"}
    # Kodlar içeri girer, dışarı çıkmaz.
    assert solo["local_room"]["host_code"] not in json.dumps(rows)


def test_continuing_a_world_returns_to_the_same_seat_and_place(table):
    _, app = table
    host = browser(app)
    first, second = start(host, 2), start(host, 2)
    answer = host.post("/?menu=resume", data={"world": first["local_room"]["id"]})
    assert answer.headers["location"] == "/?play=1"
    back = host.get("/api/state").json()
    assert back["local_room"]["id"] == first["local_room"]["id"] and back["player"] == "onur"
    assert back["opening"] == first["opening"]
    assert {row["id"] for row in listed(host)} == {first["local_room"]["id"], second["local_room"]["id"]}


def test_a_stranger_sees_and_opens_nothing(table):
    _, app = table
    room = start(browser(app), 2)["local_room"]
    stranger = browser(app)
    assert listed(stranger) == listed(stranger, ["uydurma-kod", room["id"]]) == []
    answer = stranger.post("/?menu=resume", data={"world": room["id"]})
    assert answer.headers["location"] == "/?menu=invalid-world"
    assert stranger.get("/api/state").status_code == 401
    assert (
        stranger.post("/api/worlds", json={"codes": []}, headers={"origin": "http://evil.example"}).status_code == 403
    )


def test_a_return_code_reopens_the_same_seat_in_a_browser_that_lost_its_cookie(table):
    """Bilgisayarın ağ adresi değişince çerez gelmez; dönüş kodu aynı koltuğu açar."""
    _, app = table
    host, friend = browser(app), browser(app)
    room = start(host, 2)["local_room"]
    friend.post("/?menu=join", data={"code": room["room_code"]})
    answer = friend.post("/api/worlds/return-code", json={"world": room["id"]})
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    code = answer.json()["code"]
    assert code != room["host_code"]
    moved = browser(app)
    moved.post("/?menu=join", data={"code": code})
    assert moved.get("/api/state").json()["local_room"] == friend.get("/api/state").json()["local_room"]


def test_a_stranger_gets_no_return_code(table):
    _, app = table
    host = browser(app)
    room = start(host, 2)["local_room"]
    ask = {"json": {"world": room["id"]}}
    assert browser(app).post("/api/worlds/return-code", **ask).status_code == 404
    assert host.post("/api/worlds/return-code", headers={"origin": "http://evil.example"}, **ask).status_code == 403


def test_codes_kept_by_the_old_page_join_the_list(table):
    _, app = table
    code = start(browser(app), 2)["local_room"]["host_code"]
    other = browser(app)
    assert len(listed(other, [code])) == 1
    assert len(listed(other)) == 1  # artık çerezde


def test_the_card_follows_the_party_and_the_story(table, monkeypatch):
    monkeypatch.setenv("VAELTHAR_GATHERING", "off")
    store, app = table
    host, friend = browser(app), browser(app)
    room = start(host, 4)["local_room"]
    friend.post("/?menu=join", data={"code": room["room_code"]})
    assert friend.get("/api/state").json()["local_room"].keys() == {"id", "seat"}
    open_table(host, friend)
    row = listed(host)[0]
    assert (row["party"], row["status"]) == ("2 kişilik oyun", "playing")
    assert listed(friend)[0]["seat"] == "guest"
    leave = next(
        text for text, move in local_moves(scene_of(row_opening(store, room["id"]))).items() if move[0] == "withdraw"
    )
    for key, client in (("a", host), ("b", friend)):
        client.post("/api/scenes/alley/table", json={"request_key": key, "text": leave}).raise_for_status()
    assert listed(host)[0]["status_label"] == "Tamamlandı"


def row_opening(store, room_id):
    return LocalRooms(store._transaction).world(room_id)[0]


def test_a_lone_player_can_withdraw(table, monkeypatch):
    monkeypatch.setenv("VAELTHAR_GATHERING", "off")
    store, app = table
    host = browser(app)
    room = start(host, 1)["local_room"]
    open_table(host)
    opening = OPENINGS[row_opening(store, room["id"])]
    leave = next(text for text, move in opening["moves"].items() if move[0] == "withdraw")
    host.post("/api/scenes/alley/table", json={"request_key": "go", "text": leave}).raise_for_status()
    assert listed(host)[0]["status"] == "ended"


def test_a_deleted_world_leaves_the_list_and_the_database(table):
    store, app = table
    host = browser(app)
    kept, gone = start(host, 2), start(host, 2)
    seat = {"x-vaelthar-seat": gone["local_room"]["id"] + "/onur"}
    host.post("/api/campaign/delete", json={"confirm": "kampanyayı sil"}, headers=seat).raise_for_status()
    assert [row["id"] for row in listed(host)] == [kept["local_room"]["id"]]
    with store._transaction() as db:
        rows = [row["room_id"] for row in db.execute("SELECT room_id FROM local_room_worlds")]
    assert rows == [kept["local_room"]["id"]]


def test_code_list_is_bounded():
    codes = [f"kod{number}" for number in range(40)]
    assert worlds.split_codes(worlds.join_codes([codes[0], *codes])) == codes[: worlds.WORLDS_LIMIT]


def test_local_dm_speaks_about_this_place():
    turn = TurnContext("", scene_of("kok-kapisi"), "Etrafta ne var?", False, None, (), adventure=StoryState())
    assert local_adventure_dm(turn) == Decision(OPENINGS["kok-kapisi"]["question"])
