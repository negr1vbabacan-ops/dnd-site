"""Söz sırası: aynı anda konuşanlar tek tek, birbirini bilerek cevaplanır."""

from threading import Event, Thread
from time import monotonic, sleep

from dm_queue import DMQueue
from ollama_dm import ModelUnavailable
from test_story_after import Table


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
    from dm_turn import build_turn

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
