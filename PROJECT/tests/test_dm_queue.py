"""Söz sırası: aynı anda konuşanlar tek tek, birbirini bilerek cevaplanır."""

import json
from threading import Event, Thread
from time import monotonic, sleep

import dm_queue
import joint_turn
import pytest
from dm_queue import DMQueue, Line
from dm_turn import build_turn
from ollama_dm import ModelUnavailable, make_dm
from player_intent import resolve, scene_entities
from test_srd52 import form
from test_story_after import Table

import room_app
from game_store import Scene


def _start(work, *args):
    thread = Thread(target=work, args=args, daemon=True)
    thread.start()
    return thread


def test_neighbours_wait_in_message_order():
    queue, order = DMQueue(), []
    first = queue.take({"onur", "guest"}, 1)

    def speak(ticket):
        key = queue.take({"onur", "guest"}, ticket)
        order.append(ticket)
        queue.give_back(key)

    threads = [_start(speak, 3)]
    sleep(0.05)
    threads.append(_start(speak, 2))
    sleep(0.05)
    assert order == []
    queue.give_back(first)
    for thread in threads:
        thread.join(5)
    assert order == [2, 3]


def test_apart_players_never_wait_and_a_stuck_turn_lets_go():
    queue, waits = DMQueue(wait=0.2), []
    queue.take({"onur"}, 1)
    queue.take({"guest"}, 2, on_wait=lambda: waits.append("guest"))
    assert waits == []
    started = monotonic()
    queue.take({"onur"}, 3, on_wait=lambda: waits.append("onur"))
    assert waits == ["onur"] and monotonic() - started >= 0.2


def test_second_speaker_is_answered_knowing_the_first_answer(tmp_path):
    asked, go = Event(), Event()

    def dm(turn):
        if turn.action == "Kapıyı açıyorum.":
            asked.set()
            assert go.wait(10)
            return "Kapı gıcırdayarak açılıyor, içeriden soğuk bir hava geliyor."
        return "İçerisi karanlık; ilk adımında tahta zemin esniyor."

    table = Table(tmp_path, seats=("onur", "guest"), dm=dm)
    one = _start(table.say, "Kapıyı açıyorum.")
    assert asked.wait(10)
    two = _start(table.say, "İçeriye göz atıyorum.", "guest")
    sleep(0.4)
    assert len(table.turns) == 1  # ikinci söz bekliyor
    assert not any("göz atıyorum" in text for _, text in table.turns[0].recent_dialogue)
    go.set()
    one.join(10)
    two.join(10)
    seen = [text for _, text in table.turns[1].recent_dialogue]
    assert any("Kapı gıcırdayarak" in text for text in seen)


def test_waiting_line_is_not_in_the_earlier_speakers_turn(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    first = table.store.post_table_message(table.scene, "onur", "a1", "Kapıyı dinliyorum.")
    table.store.post_table_message(table.scene, "guest", "a2", "Ben pencereden giriyorum.")
    turn = build_turn(table.store, table.scene, "onur", "Kapıyı dinliyorum.", current_message_id=first["id"])
    assert not any("pencereden" in text for _, text in turn.recent_dialogue)


def test_silent_provider_releases_the_floor(tmp_path):
    def dm(turn):
        if turn.player == "onur":
            raise ModelUnavailable("sustu")
        return "Yağmur çatıdan sızıyor."

    table = Table(tmp_path, seats=("onur", "guest"), dm=dm)
    assert table.post("/table", {"text": "Etrafı dinliyorum."}).status_code == 503
    started = monotonic()
    table.say("Ben de dinliyorum.", "guest")
    assert monotonic() - started < 10


# ------------------------------------------------------------------ birlikte konuşan masa

BOTH = frozenset({"onur", "guest"})


def _line(number, seat, text="söz", alone=False):
    return Line(number, seat, text, alone)


def _floors(queue, *lines, live=BOTH, near=BOTH):
    """Sözler sırayla gelir; her turu alan (yürüten, birlikte cevaplananlar) olarak yazılır."""
    turns = []

    def speak(line):
        floor = queue.take(near, line.id, line=line, live=live)
        if not floor.answered:
            turns.append((line.id, [other.id for other in floor.joined]))
            sleep(0.05)
            queue.give_back(floor, answered=True)

    threads = []
    for line in lines:
        threads.append(_start(speak, line))
        sleep(0.03)
    for thread in threads:
        thread.join(15)
    # Aynı kuyruğu kullanan öbür iş parçacığı sözünü bir an sonra bırakabilir.
    until = monotonic() + 2
    while (queue._waiting or queue._active) and monotonic() < until:
        sleep(0.01)
    assert not any(thread.is_alive() for thread in threads) and not queue._waiting and not queue._active
    return turns


def test_lines_spoken_together_share_one_turn():
    everyone = frozenset({"onur", "guest", "p3", "p4"})
    lines = [_line(1, "onur"), _line(2, "guest"), _line(3, "p3"), _line(4, "p4")]
    assert _floors(DMQueue(), *lines, live=everyone, near=everyone) == [(1, [2, 3, 4])]


def test_a_line_that_needs_a_ruling_leads_and_a_second_one_gets_its_own_turn():
    lines = [_line(1, "onur"), _line(2, "guest", alone=True), _line(3, "p3", alone=True)]
    everyone = frozenset({"onur", "guest", "p3"})
    assert _floors(DMQueue(), *lines, live=everyone, near=everyone) == [(2, [1]), (3, [])]


def test_the_last_words_of_one_player_lead_and_a_resent_line_is_not_told_twice():
    assert _floors(DMQueue(), _line(1, "onur"), _line(2, "guest"), _line(3, "onur")) == [(3, [1, 2])]
    assert _floors(DMQueue(), _line(1, "onur"), _line(1, "onur"), _line(2, "guest")) == [(1, [2])]


def test_nobody_to_listen_to_means_no_wait():
    started = monotonic()
    assert _floors(DMQueue(), _line(1, "onur"), live={"onur"}) == [(1, [])]
    assert monotonic() - started < 0.3


def test_the_dm_waits_for_a_friend_who_is_talking_but_not_forever(monkeypatch):
    queue = DMQueue()
    queue.speaking("guest", True)
    turns = []
    one = _start(lambda: turns.extend(_floors(queue, _line(1, "onur"))))
    sleep(1.0)
    assert turns == []
    assert _floors(queue, _line(2, "guest")) == []  # onur'un turu bunu da cevapladı
    one.join(5)
    assert turns == [(1, [2])]
    assert not queue._waiting and not queue._active  # iki söz de bitmeden bakılırsa öbürünün sözü daha sıradadır

    monkeypatch.setattr(dm_queue, "HOLD_MAX", 0.4)
    queue.speaking("guest", True)
    started = monotonic()
    assert _floors(queue, _line(3, "onur")) == [(3, [])]
    assert 0.35 < monotonic() - started < 1


def test_the_silence_while_the_words_are_written_down_is_not_waited_twice():
    queue = DMQueue()
    queue.speaking("onur", True)
    queue.speaking("onur", False)
    sleep(dm_queue.SETTLE)
    started = monotonic()
    _floors(queue, _line(1, "onur"))
    assert monotonic() - started < 0.3


def test_a_breath_does_not_hold_the_dm():
    queue = DMQueue()
    queue.speaking("guest", True)
    queue.speaking("guest", False)
    started = monotonic()
    _floors(queue, _line(1, "onur"))
    assert monotonic() - started < dm_queue.SETTLE + 0.3


def test_a_line_said_elsewhere_never_joins():
    queue, turns = DMQueue(), []
    held = queue.take({"onur", "guest", "p3"}, 0)
    threads = [
        _start(lambda: turns.append(queue.take({"onur", "guest"}, 1, line=_line(1, "onur"), live={"onur"}))),
        _start(lambda: turns.append(queue.take({"p3"}, 2, line=_line(2, "p3"), live={"p3"}))),
    ]
    sleep(0.1)
    queue.give_back(held)
    for thread in threads:
        thread.join(5)
    assert len(turns) == 2 and not any(floor.joined for floor in turns)


def test_an_unanswered_turn_gives_the_lines_back():
    queue, turns = DMQueue(), []
    lead = _start(lambda: turns.append(queue.take(BOTH, 1, line=_line(1, "onur"), live=BOTH)))
    sleep(0.05)
    friend = _start(lambda: turns.append(queue.take(BOTH, 2, line=_line(2, "guest"), live=BOTH)))
    lead.join(5)
    assert [line.id for line in turns[0].joined] == [2]
    queue.give_back(turns[0])
    friend.join(5)
    assert not turns[1].answered and turns[1].line.id == 2


@pytest.mark.parametrize("covers", [True, False])
def test_one_answer_covers_everyone_who_spoke(tmp_path, covers, monkeypatch):
    """Sahte DM: ilk söz cevaplanırken gelen iki söz ("onur" ve "guest") tek turda cevaplanır."""
    asked, go = Event(), Event()

    def dm(turn):
        if turn.action.startswith("Kapıyı"):
            asked.set()
            assert go.wait(10)
            return "Kapı gıcırdayarak açılıyor."
        return "Yağmur çatıya vuruyor, ikinize de aynı ses geliyor."

    queue = DMQueue()
    monkeypatch.setattr(room_app, "DMQueue", lambda: queue)

    def in_line(count):
        """Söz sıraya girene kadar bekler; sabit süre, yavaş makinede sözü sıraya yetiştirmiyordu."""
        until = monotonic() + 10
        while len(queue._waiting) < count:
            assert monotonic() < until, "söz sıraya girmedi"
            sleep(0.01)

    table = Table(tmp_path, seats=("onur", "guest"), dm=dm, covers=covers)
    first = _start(table.say, "Kapıyı açıyorum.")
    assert asked.wait(10)
    rest = [_start(table.say, "Selma, burası neresi?", "guest")]
    in_line(1)
    rest.append(_start(table.say, "Bence burada bekleyelim.", "onur"))
    in_line(2)
    go.set()
    for thread in (first, *rest):
        thread.join(15)
    joint = table.turns[1]
    assert joint.action == "Selma, burası neresi?"
    assert [(seat, text) for seat, _, text in joint.together] == [("onur", "Bence burada bekleyelim.")]
    assert not any("bekleyelim" in text for _, text in joint.recent_dialogue)  # iki kez söylenmiş görünmez
    assert len(table.turns) == (2 if covers else 3)
    ids = {m["text"]: m["id"] for m in table.store.table_messages(table.scene, "onur")}
    assert all(
        table.store.answered(table.scene, ids[text]) for text in ("Selma, burası neresi?", "Bence burada bekleyelim.")
    )
    assert table.store.answered_together(table.scene) == (
        frozenset({ids["Bence burada bekleyelim."]}) if covers else frozenset()
    )


def test_the_model_hears_every_speaker_by_name(tmp_path):
    table, seen = Table(tmp_path, seats=("onur", "guest")), []
    table.store.rules.create_character(table.scene, "guest", form(name="Bora"))

    def chat(payload):
        seen.append(json.loads(payload["messages"][1]["content"]))
        reply = {"narration": "Yağmur çatıya vuruyor.", "intent": "open", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply)}}

    dm = make_dm("mock", chat)
    turn = build_turn(table.store, table.scene, "onur", "Burada bekleyelim.")
    assert not dm(turn).covers and "birlikte_soylenenler" not in seen[0]
    joint = build_turn(
        table.store, table.scene, "onur", "Burada bekleyelim.", together=(_line(99, "guest", "Bence gidelim."),)
    )
    assert dm(joint).covers
    assert seen[-1]["birlikte_soylenenler"] == [{"oyuncu": "guest", "karakter": "Bora", "soz": "Bence gidelim."}]


@pytest.mark.parametrize(
    ("text", "own"),
    [
        ("Selma, bu gece buradan kim geçti?", False),
        ("Bence acele etmeyelim.", False),
        ("Kapıya doğru yürüyorum.", False),
        ("Gülümsüyorum.", False),
        ("Kapıyı zorluyorum.", True),
        ("Insight zarı atmak istiyorum.", True),
        ("Haydutu itiyorum.", True),
        ("Selma'ya saldırıyorum.", True),
        ("Uzun dinleniyorum.", True),
    ],
)
def test_only_words_that_need_no_ruling_ride_along(text, own):
    scene = Scene("vaelthar", "masa", "karanlik-gecit", "alley")
    assert joint_turn.needs_own_turn(text, resolve(text, scene_entities(scene, False))) is own


@pytest.mark.parametrize(
    ("text", "stops"),
    [
        ("DM dur", True),
        ("DM, sus artık!", True),
        ("Dur DM.", True),
        ("D.M., bekle", True),
        ("DM kes", True),
        ("Dur!", False),
        ("DM, dur, kapı nerede?", False),
    ],
)
def test_only_a_plain_stop_silences_the_dm(tmp_path, text, stops):
    table = Table(tmp_path, seats=("onur", "guest"), dm="Yağmur sürüyor.")
    before = table.view("guest").get("voice_floor")
    assert (table.say(text).get("kind") == "stopped") is stops
    assert (text in [m["text"] for m in table.view()["messages"]]) is not stops
    assert (table.view("guest").get("voice_floor") != before) is stops
