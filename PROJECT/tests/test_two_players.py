"""İki kişilik oyunu durduran hâller: kopan bağlantı, ölen ya da karakter yaratan arkadaş, atılmamış zar."""

import pytest
from starlette.websockets import WebSocketDisconnect
from test_after_death import change, sheet_of
from test_journey import CLOSING, close_first, settle_rival, solve
from test_lobby import Room
from test_srd52 import form
from test_story_after import BANDIT, Table

import seats as seat_model

SOCKET = {"origin": "http://localhost"}


@pytest.fixture
def pair(tmp_path):
    return Table(tmp_path, seats=("onur", "guest"))


def bury(table, seat="guest", name="Ece"):
    """Oyuncu "Yeni karakterini yarat"a bastı; henüz kaydetmedi."""
    change(table.store, table.scene, seat, hp=0, dead=True)
    table.store.rules.retire_character(table.scene, seat, seat + ".r1", name=name, died=True)


# ------------------------------------------------------------------ kopan bağlantı


def test_the_same_tab_replaces_its_dead_socket(tmp_path):
    table = Table(tmp_path)
    host = table.players["onur"]
    live = lambda: host.get("/api/seat-live").json()["occupied"]  # noqa: E731
    with host:
        with host.websocket_connect("ws://localhost/api/ws?tab=a", headers=SOCKET) as old:
            with host.websocket_connect("ws://localhost/api/ws?tab=a", headers=SOCKET):
                with pytest.raises(WebSocketDisconnect) as closed:
                    old.receive_json()
                assert closed.value.code == 4409
                old.close()
                assert live()  # eskinin kapanması yeninin koltuğunu boşaltmaz
                for other in ("ws://localhost/api/ws?tab=b", "ws://localhost/api/ws", "ws://localhost/api/ws?tab="):
                    with pytest.raises(WebSocketDisconnect) as refused:
                        with host.websocket_connect(other, headers=SOCKET):
                            pass
                    assert refused.value.code == 4409
        assert not live()


def test_two_unnamed_sockets_still_share_no_chair(tmp_path):
    host = Table(tmp_path).players["onur"]
    with host, host.websocket_connect("ws://localhost/api/ws", headers=SOCKET):
        with pytest.raises(WebSocketDisconnect), host.websocket_connect("ws://localhost/api/ws", headers=SOCKET):
            pass


# ------------------------------------------------------------------ yol kimi bekler


def test_the_road_waits_for_the_living_only(pair):
    pair.finish_opening()
    pair.say("Korvath kapısına gidiyoruz.")
    assert not pair.store.chapters.state(pair.scene).get("there")
    change(pair.store, pair.scene, "guest", hp=0, dead=True)
    pair.say("Korvath kapısına gidiyoruz.")
    assert pair.store.chapters.state(pair.scene)["there"]


def test_a_dropped_friend_does_not_hold_the_road(monkeypatch):
    class Case:
        """``Room`` için küçük bir unittest karşılığı."""

        def __init__(self):
            self.undo = []

        def addCleanup(self, call):
            self.undo.append(call)

        def assertEqual(self, one, two):
            assert one == two

        def assertTrue(self, value, note=None):
            assert value, note

    case = Case()
    try:
        room = Room(case)
        seat, _ = room.seat()
        table = "masa-" + room.state["local_room"]["id"]
        from game_store import GameStore, Scene

        store = GameStore(room.path)
        scene = Scene("vaelthar", table, "karanlik-gecit", "alley")

        def waited():
            with store._transaction() as db:
                return store.adventure._seated(db, scene, ("onur", "guest", "p3", "p4"))

        assert waited() == {"onur", seat}
        away = seat_model.away_seconds
        monkeypatch.setattr(seat_model, "away_seconds", lambda key, who: 61 if who == seat else away(key, who))
        assert waited() == {"onur"}
    finally:
        for call in reversed(case.undo):
            call()


# ------------------------------------------------------------------ karakterini yaratan arkadaş


def test_a_chapter_closing_keeps_the_wizard_open(tmp_path):
    table = close_first(tmp_path)
    bury(table)
    table.say("Saltholm'a doğru yola çıkıyoruz.")  # yaratmakta olan beklenmez
    solve(table)
    settle_rival(table, CLOSING["yak"])
    table.say(CLOSING["yak"])
    assert table.view("guest")["rules"]["creator"]
    table.store.rules.create_character(table.scene, "guest", form(name="Toprak"))
    pc = sheet_of(table.store, table.scene, "guest")
    assert (pc["build"]["name"], pc["build"]["level"], pc["hp"]) == ("Toprak", 3, pc["max_hp"])
    assert table.view("guest")["rules"]["creator"] is None
    with pytest.raises(ValueError):  # gerçek karakterin üstüne yazılmaz
        table.store.rules.create_character(table.scene, "guest", form(name="Başka"))


def test_a_rest_keeps_the_wizard_open(pair):
    pair.post("/rules/rest", {})
    pair.store.rules.long_rest(pair.scene, "r1")
    pair.store.rules.create_character(pair.scene, "guest", form(name="Toprak"))
    assert sheet_of(pair.store, pair.scene, "guest")["build"]["name"] == "Toprak"


def test_a_fight_does_not_draft_the_player_in_the_wizard(pair):
    bury(pair)
    pair.say(f"{BANDIT} üstüne saldırıyorum!")
    assert "guest" not in pair.view()["rules"]["order"]


def test_going_on_with_the_ready_character_joins_the_next_fight(pair):
    bury(pair)
    pair.say("Etrafa bakıyorum.", "guest")
    pair.say(f"{BANDIT} üstüne saldırıyorum!")
    assert "guest" in pair.view()["rules"]["order"]


def test_a_wounded_ready_character_is_not_swapped_mid_fight(pair):
    pair.say(f"{BANDIT} üstüne saldırıyorum!")
    change(pair.store, pair.scene, "guest", hp=1)
    with pytest.raises(ValueError):
        pair.store.rules.create_character(pair.scene, "guest", form())


# ------------------------------------------------------------------ atılmamış zar


def test_an_open_die_names_its_owner_and_a_dropped_player_loses_it(pair, monkeypatch):
    reply = pair.post(
        "/table",
        {"text": "Perception zarı atmak istiyorum.", "roll_target": "Yol", "roll_goal": "ayak seslerini dinlemek"},
        "guest",
    )
    assert reply.status_code == 200, reply.text
    assert pair.view("guest")["rules"]["check"]
    note = pair.say(f"{BANDIT} üstüne saldırıyorum!")["roll_note"]
    assert "Yol arkadaşı" in note and not pair.view()["rules"]["combat"]
    monkeypatch.setattr(seat_model, "away_seconds", lambda key, who: 61 if who == "guest" else None)
    pair.say(f"{BANDIT} üstüne saldırıyorum!")
    assert pair.view()["rules"]["combat"]
