""" "Yalnız DM" düğmesi: işaretli söz ne olursa olsun arkadaşa ulaşmaz; düğme kapalıyken hiçbir şey değişmez.

Buradaki DM en kötü modeldir: isteminde gördüğü her parolayı cevabına yazar. Parola arkadaşın ekranına, ortak bir
turun istemine ya da bir dışa aktarmaya düşerse söz sızmıştır."""

import io
import json
import re
import wave
from contextlib import suppress
from unittest.mock import AsyncMock

import pytest
import recap
from dm_turn import Decision, build_turn, local_adventure_dm
from fastapi.testclient import TestClient
from ollama_dm import InvalidDMResponse, make_dm
from openings import load_openings
from secrecy import BUTTON, grants_privacy
from session_transcript import TranscriptLog
from test_npc_memory import BOTH
from test_party import ORIGIN, Party

from game_store import GameStore
from room_app import create_app

SECRET = re.compile(r"Kelzim\w+")
#: Sıradan otuz söz: hiçbiri gizlilik sözcüğü taşımaz. {} yerine her sözde başka bir parola gelir.
ORDINARY = [
    "Kapıyı açıyorum, üstünde {} yazıyor.",
    "Selma, {} hakkında ne biliyorsun?",
    "Tilda, {} nerede?",
    "Yerdeki {} izini inceliyorum.",
    "Etrafa bakıyorum, {} arıyorum.",
    "{} şarkısını söylüyorum.",
    "Masaya oturup {} içiyorum.",
    "Sana söz veriyorum, {} için geri döneceğim.",
    "Ne duyuyorum, {} mi?",
    "Hancıya {} soruyorum.",
    "Perception zarı atıyorum, {} arıyorum.",
    "Cebimden {} çıkarıp masaya koyuyorum.",
    "Herkese merhaba, ben {}.",
    "Arkadaşıma {} diyorum.",
    "DM, {} ne demek?",
    "Çantamda {} var mı?",
    "{} nedir, anlat bakalım.",
    "Baldomar, {} kaç para?",
    "Bence {} bir tuzak.",
    "Selma'ya {} uzatıyorum.",
    "Ateşin yanına geçip {} diye bağırıyorum.",
    "Muhafıza {} gösteriyorum.",
    "Yarın {} yapalım.",
    "Insight zarı istiyorum, {} doğru mu söylüyor?",
    "Duvardaki {} resmine dokunuyorum.",
    "Taş basamaklardan sura çıkıyorum, {} diye mırıldanmıyorum.",
    "Çalıların arasından {} tarafına gidiyorum.",
    "Yola çıkıyorum, {} beni bekler.",
    "Sence {} güvenilir mi?",
    "Tamam, {} olsun.",
]
LINES = [
    line.format("Kelzim" + "abcdefghijklmnoprstuvyz"[at % 23] + "aeiou"[at // 23] + "t")
    for at, line in enumerate(ORDINARY)
]


def prompt(turn):
    """Modele giden istemin tamamı ve istemin kurulduğu bağlam."""
    seen = []

    def chat(payload):
        seen.append(payload)
        reply = {"narration": "Taş yerinde.", "intent": "question", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply)}}

    with suppress(InvalidDMResponse):  # cevabın biçimi burada önemli değil
        make_dm("fixture", chat)(turn)
    return json.dumps(seen, ensure_ascii=False) + repr(turn)


def parrot(turn):
    """İsteminde gördüğü her parolayı söyler; ara ara zar da ister."""
    seen = sorted(set(SECRET.findall(repr(turn))))
    wants = "Perception" not in turn.action and turn.message_id and turn.message_id % 3 == 0
    return Decision(
        f"Cevap {turn.message_id}: {' '.join(seen) or 'sakin'}.", check=("arcana", "medium") if wants else None
    )


def post(party, seat, text, flag=None, *, key=None, **extra):
    party.count += 1
    body = {"request_key": key or f"m{party.count}", "text": text, **extra}
    if flag is not None:
        body["dm_only"] = flag
    return party.seats[seat].post("/api/scenes/alley/table", json=body)


def roll(party, seat):
    """Sözün açtığı zar atılır: sonucu da DM anlatır."""
    view = party.view(seat)
    party.count += 1
    body = {"request_key": f"z{party.count}"}
    if view["adventure"].get("check_action"):
        body["action_id"] = view["adventure"]["check_action"]
        party.seats[seat].post("/api/scenes/alley/adventure-check", json=body).raise_for_status()
    elif party.store.rules.pending_check(party.scene, seat):
        party.seats[seat].post("/api/scenes/alley/rules/check", json=body).raise_for_status()


def reaches(party, seat):
    """Bu koltuğa giden her şey tek metin."""
    client, store, scene = party.seats[seat], party.store, party.scene
    parts = [
        client.get("/api/state").text,
        client.get("/api/me/export").text,
        client.get("/api/me/export?format=md").text,
    ]
    parts += [client.get("/api/campaign/export").text, client.get("/api/scenes/alley/memory?query=Kelzim").text]
    parts += [str(recap.facts(store, scene, seat)), prompt(build_turn(store, scene, seat, "Selma, ne yapalım?"))]
    store.memory.index_pending()
    for when in (scene, scene._replace(session_id="yarin")):
        for viewers in ((seat,), BOTH):
            parts.append(str(store.memory.retrieve(when, " ".join(LINES), viewers=viewers)))
    parts.append(json.dumps(store.table_messages(scene, seat), ensure_ascii=False))
    return " ".join(parts)


def leaked(party, owner, other):
    """Arkadaşa ve söz sahibinin herkese açık turuna ulaşan parolalar."""
    common = prompt(build_turn(party.store, party.scene, owner, "Selma, ne yapalım?"))
    return set(SECRET.findall(reaches(party, other))) | (
        set(SECRET.findall(common)) if other in party.store.vision.company(party.scene, owner) else set()
    )


@pytest.fixture(autouse=True)
def quiet_voice(monkeypatch):
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "NONE"))
        wav.writeframes(b"\x00\x20" * 2400)
    monkeypatch.setattr("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=data.getvalue()))
    monkeypatch.setattr("gemini_voice.GeminiVoice.stream", AsyncMock(return_value=None))


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize("session", ["varnesk", "karanlik-gecit"])
def test_thirty_ordinary_lines_never_reach_the_friend(tmp_path, owner, other, spoken, session):
    party = Party(tmp_path, 2, decide=parrot, session=session)
    answers = 0
    for text in LINES:
        extra = {"spoken": spoken, **({"alternatives": [text + " Evet."]} if spoken else {})}
        sent = post(party, owner, text, True, **extra)
        assert sent.status_code == 200, sent.text
        code = SECRET.search(text)[0]
        before = len(party.asked)
        roll(party, owner)
        assert not leaked(party, owner, other), text
        mine = [m for m in party.store.table_messages(party.scene, owner) if code in m["text"]]
        if sent.json().get("kind") != "ignored":
            assert mine and mine[0]["author"] == owner, text
        for line in mine:
            answers += line["author"] == "dm"
            path = f"/api/scenes/alley/narration/{line['id']}.wav"
            assert party.seats[other].get(path).status_code == 404
            if line["author"] == "dm" and answers < 3:
                assert party.seats[owner].get(path).status_code == 200
        # Arkadaşın açık turu parolayı istemde de bulamaz; sahibin özel zar sonucu onun bağlamına girmez.
        assert len(party.asked) >= before
        post(party, other, "Ateşe odun atıyorum.", False).raise_for_status()
        assert not SECRET.search(prompt(party.asked[-1]) if party.asked[-1].player == other else ""), text
    assert answers > 15 and not leaked(party, owner, other)
    # Sunucu yeniden kurulur: işaretler veritabanındadır.
    store = GameStore(tmp_path / "game.sqlite")
    codes = {seat: seat + "-kod" for seat in BOTH}
    app = create_app(store, codes, decide=parrot, room_scope=party.scene, adventure=True)
    party.store, party.seats = (
        store,
        {seat: TestClient(app, base_url="http://localhost", headers=ORIGIN) for seat in BOTH},
    )
    for seat in BOTH:
        party.seats[seat].post("/api/join", json={"code": codes[seat]}).raise_for_status()
    assert not leaked(party, owner, other)
    assert "Kelzim" in party.seats[owner].get("/api/state").text


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize("spoken", [False, True])
def test_button_off_hides_none_of_them(tmp_path, owner, other, spoken):
    for at, text in enumerate(LINES):
        (tmp_path / str(at)).mkdir()
        party = Party(tmp_path / str(at), 2, decide=parrot, session="karanlik-gecit")
        alternatives = {"spoken": True, "alternatives": [text]} if spoken else {}
        assert post(party, owner, text, False, **alternatives).status_code == 200
        state = party.store.chapters.state(party.scene)
        assert not state.get("whispers") and not state.get("dm_only") and not state.get("aside")
        assert party.store.table_messages(party.scene, other) == party.store.table_messages(party.scene, owner), text
        assert SECRET.search(text)[0] in party.seats[other].get("/api/state").text, text


@pytest.mark.parametrize("bad", [None, "true", "evet", 1, 0, "", [], {}])
def test_a_broken_mark_is_refused_and_nothing_is_written(tmp_path, bad):
    party = Party(tmp_path, 2, decide=parrot)
    body = {"request_key": "bozuk", "text": LINES[0], "dm_only": bad}
    assert party.seats["onur"].post("/api/scenes/alley/table", json=body).status_code == 422
    body = {"request_key": "bozuk", "text": LINES[0], "dmonly": True}
    assert party.seats["onur"].post("/api/scenes/alley/table", json=body).status_code == 422
    assert not leaked(party, *BOTH)
    assert "Kelzim" not in party.seats["onur"].get("/api/state").text


def test_a_missing_mark_follows_the_last_line(tmp_path):
    party = Party(tmp_path, 2, decide=parrot, session="karanlik-gecit")
    post(party, "onur", LINES[0], True).raise_for_status()
    post(party, "onur", LINES[5]).raise_for_status()  # işaret yolda kayboldu
    assert not leaked(party, *BOTH)
    post(party, "onur", LINES[6], False).raise_for_status()
    post(party, "onur", LINES[8]).raise_for_status()
    assert {SECRET.search(LINES[at])[0] for at in (6, 8)} <= leaked(party, *BOTH)
    assert not {SECRET.search(LINES[at])[0] for at in (0, 5)} & leaked(party, *BOTH)


@pytest.mark.parametrize("flag", [False, None, True])
def test_a_resent_line_keeps_its_first_mark(tmp_path, flag):
    party = Party(tmp_path, 2, decide=parrot, session="karanlik-gecit")
    post(party, "onur", LINES[0], True, key="ayni").raise_for_status()
    post(party, "onur", LINES[0], flag, key="ayni").raise_for_status()
    assert not leaked(party, *BOTH)


def test_the_button_hides_no_line_after_it_is_released(tmp_path):
    party = Party(tmp_path, 2, decide=parrot, session="karanlik-gecit")
    for at, text in enumerate((LINES[0], "DM, kimse duymasın, Kelzimgizli bende.", "Şöyle ki.")):
        post(party, "onur", text, True).raise_for_status()
        post(party, "onur", LINES[5 + at], False).raise_for_status()
        assert SECRET.search(LINES[5 + at])[0] in leaked(party, *BOTH)
    assert not {"Kelzimgizli", SECRET.search(LINES[0])[0]} & leaked(party, *BOTH)
    # Sözden anlama düğmesiz bugünkü gibidir: sırrın ardından gelen söz de özeldir, ondan sonraki değil.
    post(party, "onur", "DM, kimse duymasın, Kelzimbir bende.", False).raise_for_status()
    post(party, "onur", "Kelzimiki çantamda.", False).raise_for_status()
    post(party, "onur", "Kelzimuc masada.", False).raise_for_status()
    assert {"Kelzimbir", "Kelzimiki", "Kelzimuc"} & leaked(party, *BOTH) == {"Kelzimuc"}


def test_the_rule_reads_the_button_as_spent():
    secret = "DM, kimse duymasın."
    assert grants_privacy((secret, False)) and not grants_privacy((secret, BUTTON))
    assert not grants_privacy(("Kapıyı açıyorum.", BUTTON), (secret, False))


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
def test_a_private_journey_moves_its_owner_only(tmp_path, owner, other):
    party = Party(tmp_path, 2, decide=parrot)
    start = party.place(other)
    post(party, owner, "Taş basamaklardan sura çıkıyorum, Kelzimyol oradadır.", True).raise_for_status()
    assert party.place(owner) == "sur" and party.place(other) == start
    assert not leaked(party, owner, other)


def test_a_friend_who_follows_a_private_way_reads_no_word_of_it(tmp_path):
    party = Party(tmp_path, 2, decide=parrot)
    post(party, "onur", "Çalıların arasından Kelzimorman tarafına gidiyorum.", True).raise_for_status()
    assert party.store.vision.company(party.scene, "onur") == ("onur",)
    post(party, "guest", "Arkadaşımın yanına gidiyorum.", False).raise_for_status()
    assert set(party.store.vision.company(party.scene, "onur")) == set(BOTH)
    assert not leaked(party, *BOTH)


@pytest.mark.parametrize("channel", ["character", "table"])
def test_a_friend_named_in_a_marked_line_is_not_its_listener(tmp_path, channel):
    party = Party(tmp_path, 2, decide=parrot)
    name = party.view("onur")["rules"]["party"][1]["name"]
    for spoken in (False, True):
        post(party, "onur", f"{name}, Kelzimad{'s' * spoken} ne demek?", True, spoken=spoken, channel=channel)
        assert not leaked(party, *BOTH)
        assert "Kelzimad" in party.asked[-1].action  # cevabı arkadaşı değil DM verir


def test_pushed_frames_carry_no_word(tmp_path):
    party = Party(tmp_path, 2, decide=parrot, session="karanlik-gecit")
    friend = party.seats["guest"]
    with friend, friend.websocket_connect("ws://localhost/api/ws", headers={"origin": "http://localhost"}) as socket:
        for text in LINES[:3]:
            post(party, "onur", text, True).raise_for_status()
        frames = []
        friend.post("/api/scenes/alley/voice-floor").raise_for_status()
        while not frames or frames[-1]["type"] != "voice_floor":
            frames.append(socket.receive_json())
        # Yeniden bağlanan ekran durumu baştan okur.
        assert frames and "Kelzim" not in json.dumps(frames, ensure_ascii=False) + friend.get("/api/state").text


def test_without_a_model_the_written_answer_is_private_too(tmp_path):
    party = Party(tmp_path, 2, decide=local_adventure_dm)
    before = len(party.heard("guest"))
    for text in LINES:
        post(party, "onur", text, True).raise_for_status()
    shown = party.view("guest")["messages"][before:]
    assert not [m for m in shown if m["author"] == "onur"] and not leaked(party, *BOTH)


def test_a_new_player_in_the_seat_reads_nothing_old(tmp_path):
    party = Party(tmp_path, 2, decide=parrot, session="karanlik-gecit")
    for text in LINES[:4]:
        post(party, "guest", text, True).raise_for_status()
        roll(party, "guest")
    party.store.vision.retire(party.scene, "guest", "guest.1")
    with party.store._transaction(write=True) as db:
        db.execute("UPDATE table_messages SET author='guest.1' WHERE author='guest'")
    assert "Kelzim" not in json.dumps(party.store.table_messages(party.scene, "guest"), ensure_ascii=False)


@pytest.mark.parametrize("session", ["varnesk", "karanlik-gecit"])
def test_the_session_record_keeps_no_marked_word(tmp_path, session):
    party = Party(tmp_path, 2, decide=parrot, session=session)
    log = TranscriptLog(tmp_path / "kayit.jsonl")
    codes = {seat: seat + "-kod" for seat in BOTH}
    app = create_app(party.store, codes, decide=parrot, room_scope=party.scene, adventure=True, transcript=log)
    client = TestClient(app, base_url="http://localhost", headers=ORIGIN)
    client.post("/api/join", json={"code": codes["onur"]}).raise_for_status()
    for at, text in enumerate(LINES[:6]):
        body = {"request_key": f"k{at}", "text": text, "dm_only": True, "spoken": True, "alternatives": [text]}
        client.post("/api/scenes/alley/table", json=body).raise_for_status()
    client.post("/api/scenes/alley/table", json={"request_key": "acik", "text": "Ateşe bakıyorum.", "dm_only": False})
    rows = json.dumps(list(log.rows()), ensure_ascii=False)
    assert "Ateşe bakıyorum" in rows and "Kelzim" not in rows


@pytest.mark.parametrize("session", load_openings())
def test_every_opening_keeps_the_marked_line(tmp_path, session):
    party = Party(tmp_path, 2, decide=parrot, session=session)
    for text in LINES[::4]:
        post(party, "onur", text, True).raise_for_status()
        roll(party, "onur")
        assert not leaked(party, *BOTH), text
    post(party, "onur", LINES[1], False).raise_for_status()
    assert leaked(party, *BOTH) == {SECRET.search(LINES[1])[0]}
