"""Oturum kaydı (K95): ne yazılır, ne yazılmaz, kim kapatır, kim siler."""

import json

import pytest
from dm_turn import Decision
from fastapi.testclient import TestClient
from server_stt import Heard
from session_transcript import Recorder, TranscriptLog, touches
from tests.test_lobby import ORIGIN
from tests.test_vision import Table

from game_store import GameStore
from room_app import create_app


def test_only_lines_that_touch_a_private_note_are_held_back():
    secret = ["Babamı ben öldürdüm, köyde kimse bilmiyor."]
    assert touches("Aslında babamı ben öldürdüm.", secret)
    assert not touches("Babam bana bu kılıcı verdi.", secret)
    assert not touches("Köyde bir han var mı?", secret)
    limits = ["işkence, çocuklara zarar", "örümcek olmasın"]
    assert touches("Zindanda işkenceye başlıyor.", limits, topics=True)
    assert touches("Kocaman örümcekler tavandan iniyor.", limits, topics=True)
    assert not touches("Çocuk gülerek el sallıyor.", limits, topics=True)
    assert not touches("Kapıyı açıyorum.", limits, topics=True)


class Room:
    """İki oyuncu, odanın kendi uygulaması ve diskteki kayıt."""

    def __init__(self, tmp_path):
        self.path = tmp_path / "PLAYTEST_LOGS" / "transcript.jsonl"
        self.db = tmp_path / "t.sqlite"
        self.keys = 0
        self.open()

    def open(self):
        self.app = create_app(
            GameStore(self.db, roll_d20=lambda: 14),
            {"onur": "lead", "guest": "peer"},
            decide=lambda turn: Decision(
                "Rüzgâr taş kemerin altından geçiyor.",
                check=("perception", "medium")
                if turn.roll_request and turn.roll_request.skill == "perception"
                else None,
            ),
            transcript=TranscriptLog(self.path),
        )

    def sit(self, code):
        client = TestClient(self.app, base_url="http://localhost")
        client.post("/?menu=join", headers=ORIGIN, data={"code": code}, follow_redirects=False)
        client.headers.update({**ORIGIN, "x-vaelthar-seat": client.get("/api/recording").json()["seat"]})
        return client

    def say(self, client, text, **more):
        self.keys += 1
        body = {"request_key": f"k{self.keys}", "text": text, **more}
        client.post("/api/scenes/alley/table", json=body).raise_for_status()

    def rows(self, kind="line"):
        return [row for row in TranscriptLog(self.path).rows() if row["type"] == kind]


@pytest.fixture
def room(tmp_path):
    return Room(tmp_path)


def test_words_answers_and_dice_are_written(room):
    onur = room.sit("lead")
    room.say(onur, "Kemerin altına bakıyorum.")
    room.say(onur, "DM, çok hızlı gidiyoruz.", channel="table")
    room.say(
        onur,
        "Perception zarı atmak istiyorum.",
        roll_target="Kemerin altı",
        roll_goal="rüzgârın nereden geldiğini anlamak",
    )
    onur.post("/api/scenes/alley/rules/check", json={"request_key": "zar"}).raise_for_status()
    rows = room.rows()
    assert rows[0]["seat"] == "onur" and rows[0]["text"] == "Kemerin altına bakıyorum."
    assert any(row["seat"] == "dm" and "Rüzgâr" in row["text"] for row in rows)
    assert [row["text"] for row in rows if row.get("ooc")][0] == "DM, çok hızlı gidiyoruz."
    assert len({row["id"] for row in rows}) == len(rows)
    (roll,) = room.rows("roll")
    assert (roll["seat"], roll["die"]) == ("onur", 14) and "Perception" in roll["text"]


def test_one_player_turns_it_off_for_the_whole_table(room):
    onur, guest = room.sit("lead"), room.sit("peer")
    room.say(onur, "Birinci söz.")
    view = guest.post("/api/recording", json={"on": False}).json()
    assert (view["on"], view["mine"]) == (False, False)
    seen = onur.get("/api/recording").json()
    assert not seen["on"] and seen["mine"] and len(seen["off_by"]) == 1
    onur.post("/api/recording", json={"on": True})  # başkasının seçimini kimse geri alamaz
    room.say(onur, "Kapalıyken söylenen.")
    room.open()  # sunucu yeniden açıldı; seçim duruyor
    onur, guest = room.sit("lead"), room.sit("peer")
    assert not onur.get("/api/recording").json()["on"]
    room.say(guest, "Hâlâ kapalı.")
    assert guest.post("/api/recording", json={"on": True}).json()["on"]
    room.say(onur, "Yeniden açık.")
    text = room.path.read_text(encoding="utf-8")
    assert "Birinci söz." in text and "Yeniden açık." in text
    assert "Kapalıyken" not in text and "Hâlâ" not in text


def test_choice_needs_a_seat_and_the_same_origin(room):
    stranger = TestClient(room.app, base_url="http://localhost")
    assert stranger.get("/api/recording").status_code == 401
    onur = room.sit("lead")
    evil = {"origin": "http://evil.example"}
    assert onur.post("/api/recording", json={"on": False}, headers=evil).status_code == 403


def test_without_a_log_nothing_is_offered_or_written(tmp_path):
    app = create_app(GameStore(tmp_path / "t.sqlite"), {"onur": "lead", "guest": "peer"})
    client = TestClient(app, base_url="http://localhost")
    client.post("/?menu=join", headers=ORIGIN, data={"code": "lead"}, follow_redirects=False)
    assert client.get("/api/recording").json()["enabled"] is False


def test_apart_lines_secrets_and_limits_leave_no_text(tmp_path):
    table = Table(tmp_path)
    log = TranscriptLog(None)
    recorder = Recorder(
        log,
        table.store,
        table.scene,
        "oda",
        roster=("onur", "guest"),
        names=dict,
        safety=lambda: {"lines": ["işkence"]},
    )
    table.store.characters.save_backstory(table.scene, "guest", secret="Babamı ben öldürdüm.")
    post = table.store.post_table_message
    post(table.scene, "guest", "a", "Babamı öldürdüm, evet.")
    post(table.scene, "onur", "b", "İşkence aletlerine bakıyorum.")
    post(table.scene, "onur", "c", "Merdiveni çıkıyorum.")
    post(table.scene, "dm", "d", "Yalnız senin gördüğün bir iz var.", near="onur", private=True)
    recorder.capture()
    rows = [row for row in log.rows() if row["type"] == "line"]
    assert [row.get("hidden") for row in rows] == ["gizli", "gizli", None, "ayrı"]
    packed = json.dumps(rows, ensure_ascii=False)
    assert "öldür" not in packed and "kence" not in packed and "iz var" not in packed


def test_deleting_and_leaving(room):
    onur, guest = room.sit("lead"), room.sit("peer")
    room.say(onur, "Onur konuşuyor.")
    room.say(guest, "Misafir konuşuyor.")
    guest.post("/api/recording", json={"on": False})
    log = TranscriptLog(room.path)
    key = onur.get("/api/recording").json()["seat"].split("/")[0]
    assert [row["text"] for row in guest.get("/api/me/export").json()["oturum_kaydi"]] == ["Misafir konuşuyor."]
    log.forget(room=key, seat="guest")
    text = room.path.read_text(encoding="utf-8")
    assert "Misafir konuşuyor." not in text and "Onur konuşuyor." in text
    assert log.off(key) == {"guest"}  # veri silmek kaydı açmaz
    log.retire(room=key, seat="guest")
    assert log.off(key) == set() and not log.own(room=key, seat="guest")


def test_a_write_error_never_stops_the_game(room, monkeypatch):
    onur = room.sit("lead")

    def broken(self, rows):
        raise OSError("disk dolu")

    monkeypatch.setattr(TranscriptLog, "write", broken)
    room.say(onur, "Yine de oynuyoruz.")
    monkeypatch.undo()
    room.say(onur, "Disk açıldı.")
    assert [row["text"] for row in room.rows() if row["seat"] == "onur"] == ["Yine de oynuyoruz.", "Disk açıldı."]


def test_a_room_opened_from_the_menu_keeps_its_record_and_survey(tmp_path):
    from session_survey import KEYS, SurveyLog

    surveys, log = SurveyLog(tmp_path / "s.jsonl"), TranscriptLog(tmp_path / "t.jsonl")
    app = create_app(
        GameStore(tmp_path / "t.sqlite"), {"onur": "lead", "guest": "peer"}, survey_log=surveys, transcript=log
    )
    with TestClient(app, base_url="http://localhost") as host:
        host.post("/?menu=start&seats=2", headers=ORIGIN, follow_redirects=False)
        view = host.get("/api/recording").json()
        assert view["enabled"] and view["on"]
        host.headers.update({**ORIGIN, "x-vaelthar-seat": view["seat"]})
        said = host.post("/api/scenes/alley/table", json={"request_key": "k", "text": "Etrafa bakıyorum."})
        said.raise_for_status()
        answer = {"scores": {key: 4 for key in KEYS}, "come_back": "yes"}
        host.post("/api/survey", json=answer).raise_for_status()
    rows = log.rows()
    assert rows[0]["seat"] == "dm"  # açılış anlatımı da kayıtta
    assert any(row.get("text") == "Etrafa bakıyorum." for row in rows)
    assert len(surveys.rows()) == 1


STORY = "Marhaal'da bir demircinin yanında büyüdüm. Babamı ben öldürdüm ve kaçtım. Ustam Torvald beni aramadı."


def character(room, client, **fields):
    body = {"hook": "Kayıp çekici arıyorum.", "secret": "Babamı ben öldürdüm.", "story": STORY, **fields}
    client.post("/api/lobby/character", json=body).raise_for_status()


def test_the_character_is_written_without_the_secret_and_shown_to_its_writer(room):
    onur, guest = room.sit("lead"), room.sit("peer")
    character(room, guest)
    character(room, guest, hook="Çekici buldum, sahibini arıyorum.")
    first, second = room.rows("character")
    assert first["seat"] == "guest" and "Torvald" in first["fields"]["story"]
    assert list(second["fields"]) == ["hook"]  # yalnız değişen alan
    assert "öldürdüm" not in room.path.read_text(encoding="utf-8")
    mine = guest.get("/api/recording/mine").json()["story"]
    assert mine["Hook"].startswith("Çekici buldum") and "gizli cümle" in mine["Hikâye"]
    assert onur.get("/api/recording/mine").json()["story"] == {}


def test_a_changed_secret_stays_secret(room):
    guest = room.sit("peer")
    character(room, guest, story="Kısa hikâye.")
    character(room, guest, story="Kısa hikâye.", secret="Aslında bir casusum ben.")
    room.say(guest, "Babamı ben öldürdüm.")
    assert "öldürdüm" not in room.path.read_text(encoding="utf-8")


def test_a_story_written_while_off_or_wiped_is_not_kept(room):
    guest = room.sit("peer")
    guest.post("/api/recording", json={"on": False})
    character(room, guest)
    guest.post("/api/recording", json={"on": True})
    room.say(guest, "Selam.")
    assert not room.rows("character")
    character(room, guest, hook="Yeni hook.")
    assert guest.post("/api/recording/forget").json() == {"story": {}}
    text = room.path.read_text(encoding="utf-8")
    assert "Yeni hook." not in text and "Selam." not in text
    assert guest.get("/api/me/export").json()["background"]["hook"] == "Yeni hook."


def heard_in(room, client, monkeypatch, heard):
    monkeypatch.setattr("room_app.hear_clip", lambda *args, **more: heard)
    client.post("/api/stt", content=b"\0" * 4000, headers={"content-type": "audio/webm"}).raise_for_status()


def test_what_the_microphone_heard_stands_next_to_the_line(room, monkeypatch):
    onur, guest = room.sit("lead"), room.sit("peer")
    raw = {"whisper": "Şu an neredeyiz diyeyim.", "browser": "şu an neredeyiz dm"}
    heard_in(room, onur, monkeypatch, Heard("Şu an neredeyiz DM?", raw=raw))
    heard_in(room, onur, monkeypatch, Heard("Efendim mi?", False, ("A Venom mu?",), raw={"whisper": "A Venom mu?"}))
    room.say(guest, "Şu an neredeyiz DM?")  # yazdı; başkasının mikrofonu ona eklenmez
    room.say(onur, "Şu an neredeyiz DM?")
    room.say(onur, "Şu an neredeyiz DM?")  # bu kez yazdı
    rows = [row for row in room.rows() if row["seat"] != "dm"]
    assert [row.get("heard") for row in rows] == [None, {**raw, "asked": False}, None]
    assert "Venom" not in room.path.read_text(encoding="utf-8")  # gönderilmeyen söz yazılmaz
    room.say(onur, "Efendim mi?")
    assert room.rows()[-2 if room.rows()[-1]["seat"] == "dm" else -1]["heard"]["asked"] is True


def test_a_closed_record_keeps_nothing_the_microphone_heard(room, monkeypatch):
    onur, guest = room.sit("lead"), room.sit("peer")
    guest.post("/api/recording", json={"on": False})
    heard_in(room, onur, monkeypatch, Heard("Kapıyı açıyorum.", raw={"whisper": "Kapalı duyulan."}))
    guest.post("/api/recording", json={"on": True})
    room.say(onur, "Kapıyı açıyorum.")
    assert "Kapalı duyulan" not in room.path.read_text(encoding="utf-8")


def test_a_misheard_secret_is_not_written_either(tmp_path):
    table, log = Table(tmp_path), TranscriptLog(None)
    recorder = Recorder(log, table.store, table.scene, "oda", roster=("onur", "guest"), names=dict, safety=dict)
    table.store.characters.save_backstory(table.scene, "guest", secret="Babamı ben öldürdüm.")
    recorder.hear("guest", Heard("Baharı ben gördüm.", raw={"whisper": "Babamı ben öldürdüm."}))
    table.store.post_table_message(table.scene, "guest", "a", "Baharı ben gördüm.")
    recorder.capture()
    (row,) = (row for row in log.rows() if row["type"] == "line")
    assert row["text"] == "Baharı ben gördüm." and "heard" not in row
