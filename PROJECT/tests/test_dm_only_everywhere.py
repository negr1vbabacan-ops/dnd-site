""" "Yalnız DM" sözünden türeyen hiçbir iz arkadaşa gitmez: söz, DM'in cevabı, zarın türü, yol olayı, anlatım.

Her DM cevabı kendi parolasını taşır; düğme açıkken üretilen cevapların hiçbiri arkadaşın okuyabildiği metinde geçemez.
Zar adı arkadaşın kendi tuşlarında zaten yazar; o alanlar dışında yeni bir zar adı belirmesi sızıntıdır."""

import json
import re

import pytest
import recap
from dm_turn import Decision
from fastapi.testclient import TestClient
from srd52 import SKILLS
from test_dm_only import SECRET, post, quiet_voice  # noqa: F401
from test_npc_memory import BOTH
from test_party import ORIGIN, Party
from test_story_after import Table

BOTH_WAYS = [BOTH, BOTH[::-1]]
KINDS = re.compile("|".join(label for label, _ in SKILLS.values()) + "|Strength|Dexterity|Constitution|Wisdom|Charisma")
#: Arkadaşın kendi karakterinin tuşları ve kâğıdı.
OWN_KEYS = {"creator", "rolls", "moves", "powers", "spells", "skill_reasons", "sheet", "goods", "own", "selves"}


class Teller:
    """Her cevaba ayrı parola yazar; düğme açıkken yazdıklarını ayrıca tutar."""

    def __init__(self):
        self.private, self.hidden, self.count, self.ask = False, [], 0, None

    def __call__(self, turn):
        self.count += 1
        word = f"Cevapsir{self.count}x"
        if self.private:
            self.hidden.append(word)
        asked = f"Yolda {word} mi var" if turn.interlude else None
        check, self.ask = self.ask, None
        told = f"Taş sessiz, {word}. {' '.join(sorted(set(SECRET.findall(repr(turn)))))}"
        return Decision(told, interlude=asked, check=check)


def own(value):
    """Ekran verisi, oyuncunun kendi tuşları çıkarılmış."""
    if isinstance(value, dict):
        return {key: own(one) for key, one in value.items() if key not in OWN_KEYS}
    return [own(one) for one in value] if isinstance(value, list) else value


class Watch:
    def __init__(self, path, monkeypatch, *, session="karanlik-gecit", owner="onur", other="guest", wander=False, **kw):
        monkeypatch.setattr("interludes.odds", lambda *args, **kwargs: 100 if wander else 0)
        self.dm, self.owner, self.other = Teller(), owner, other
        self.party = Party(path, 2, decide=self.dm, session=session, **kw)
        # İkinci sekme aynı koltuğun başka bir istemcisidir.
        self.second = TestClient(self.party.app, base_url="http://localhost", headers=ORIGIN)
        self.second.post("/api/join", json={"code": other + "-kod"}).raise_for_status()
        self.kinds = self.seen_kinds()

    def rules(self, seat=None):
        return self.party.view(seat or self.owner)["rules"]

    def reads(self):
        """Arkadaşın iki sekmesine ve dosyalarına giden her şey."""
        tabs = [client.get("/api/state").json() for client in (self.party.seats[self.other], self.second)]
        paths = ("/api/me/export", "/api/me/export?format=md", "/api/campaign/export")
        return tabs, [self.second.get(path).text for path in paths]

    def seen_kinds(self):
        tabs, files = self.reads()
        shown = json.dumps([own(tab) for tab in tabs], ensure_ascii=False)
        return set(KINDS.findall(shown)), {at: set(KINDS.findall(text)) for at, text in enumerate(files)}

    def tell(self, text, flag=True, **extra):
        self.dm.private = flag
        sent = post(self.party, self.owner, text, flag, **extra)
        self.dm.private = False
        assert sent.status_code == 200, sent.text
        return sent.json()

    def act(self, path, **body):
        self.dm.private = True
        self.party.count += 1
        body = {"json": {"request_key": f"z{self.party.count}", **body}} if body is not None else {}
        sent = self.party.seats[self.owner].post("/api/scenes/alley/" + path, **body)
        self.dm.private = False
        return sent

    def check(self):
        if self.rules()["check"]:
            return self.act("rules/check").status_code == 200
        return False

    def clean(self, note=""):
        tabs, files = self.reads()
        everything = json.dumps(tabs, ensure_ascii=False) + " ".join(files)
        assert not SECRET.findall(everything), note
        assert not [word for word in self.dm.hidden if re.search(rf"{word}\b", everything)], note
        state, exported = self.seen_kinds()
        assert state <= self.kinds[0], (note, state - self.kinds[0])
        assert all(exported[at] <= self.kinds[1][at] for at in exported), note


def fight(watch):
    """Açık sözle başlayan dövüşte sırayı söz sahibine getirir."""
    watch.tell("Selma'ya saldırıyorum!", False)
    party = watch.party
    for _ in range(6):
        now = watch.rules()
        if not now["combat"] or now["turn"] == watch.owner:
            return now["combat"]
        post(party, watch.other, "Sıramı bitiriyorum.", False).raise_for_status()
    return False


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
@pytest.mark.parametrize("way", ["oyuncu", "DM", "dövüş"])
def test_every_kind_of_roll_stays_with_its_owner(tmp_path, monkeypatch, owner, other, way):
    rolled = 0
    for at, (skill, (label, _)) in enumerate(SKILLS.items()):
        (tmp_path / str(at)).mkdir()
        watch = Watch(tmp_path / str(at), monkeypatch, owner=owner, other=other, dice=[10] * 4)
        if way == "dövüş":
            assert fight(watch)
        watch.party.dice[:] = [1 if at % 2 else 20, 5, 5, 5]
        if way == "DM":
            watch.dm.ask = (skill, "medium")
            watch.tell("Selma'nın önündeki Kelzimkapi ile uğraşıyorum.")
        else:
            watch.tell(f"{label} zarı atıyorum, Kelzimkapi için.")
        watch.clean(f"{label} beklerken")
        rolled += watch.check()
        watch.clean(f"{label} atılınca")
        post(watch.party, other, "Selma, hava nasıl?", False).raise_for_status()
        watch.clean(f"{label} sonrası")
    assert rolled >= 15


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
@pytest.mark.parametrize("fighting", [False, True])
@pytest.mark.parametrize("way", ["düğme", "söz", "açık söz"])
def test_a_taken_back_roll_leaves_no_trace(tmp_path, monkeypatch, owner, other, fighting, way):
    watch = Watch(tmp_path, monkeypatch, owner=owner, other=other, dice=[10] * 4)
    if fighting:
        assert fight(watch)
    watch.tell("Perception zarı atıyorum, Kelzimkapi arıyorum.")
    assert watch.rules()["check"]
    if way == "düğme":
        watch.act("rules/check/cancel").raise_for_status()
    else:
        watch.tell("Zarı iptal et.", way == "söz")
    assert not watch.rules()["check"]
    watch.clean(way)


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
@pytest.mark.parametrize("session", ["varnesk", "karanlik-gecit", "tuz-pazari"])
def test_a_road_event_is_drawn_on_its_owners_map_only(tmp_path, monkeypatch, owner, other, session):
    watch = Watch(tmp_path, monkeypatch, session=session, owner=owner, other=other, wander=True)
    for text in ("Etrafta geziniyorum.", "Etrafta geziniyorum, Kelzimduvar yanından.", "Yolda ilerliyorum, Kelzimyol."):
        watch.tell(text)
        watch.clean(text)
    store, scene = watch.party.store, watch.party.scene
    if session == "karanlik-gecit":
        assert store.interludes.trail(scene, owner)
    assert not store.interludes.trail(scene, other)
    for seat in (other, owner):  # sonraki ortak cevabın istemine de girmez
        post(watch.party, seat, "Selma, hava nasıl?", False).raise_for_status()
        watch.clean(seat)


def test_an_open_road_event_is_still_shared(tmp_path, monkeypatch):
    watch = Watch(tmp_path, monkeypatch, wander=True)
    watch.tell("Etrafta geziniyorum.", False)
    watch.tell("Etrafta geziniyorum, duvara bakıyorum.", False)
    store, scene = watch.party.store, watch.party.scene
    assert store.interludes.trail(scene, "guest") == store.interludes.trail(scene, "onur") != []


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
@pytest.mark.parametrize("opens", [True, False])
def test_a_private_fight_shares_only_what_the_engine_decided(tmp_path, monkeypatch, owner, other, opens):
    watch = Watch(tmp_path, monkeypatch, owner=owner, other=other, dice=[10, 9, 8])
    party = watch.party
    if opens:
        watch.tell("Selma'ya saldırıyorum!")
    else:
        assert fight(watch)
    assert watch.rules()["combat"] and watch.rules(other)["combat"]
    said = ["Selma'ya Fire Bolt atıyorum!", "Selma'ya saldırıyorum!", "Selma, Kelzimsoz hakkında ne dersin?"]
    said += ["Selma'yı yere itiyorum.", "Savunma duruşuna geçiyorum.", "Selma'ya saldırıyorum!"]
    struck = 0
    for turn in range(14):
        now = watch.rules()
        if not now["combat"]:
            break
        if now["turn"] == owner:
            party.dice[:] = [12, 3, 3, 3]
            watch.tell(said[turn % len(said)])
            if watch.rules()["strike"]:
                before = len(party.heard(other))
                assert watch.act("rules/strike").status_code == 200
                struck += 1
                shared = party.heard(other)[before:]
                assert shared and not any("Cevapsir" in line for line in shared)  # sade sonuç yine ortak
                assert watch.dm.hidden and any(watch.dm.hidden[-1] in line for line in party.heard(owner))
            watch.clean(f"tur {turn}")
            if watch.rules()["combat"] and watch.rules()["turn"] == owner and not watch.rules()["strike"]:
                watch.tell("Sıramı bitiriyorum.")
        else:
            party.dice[:] = [2, 3, 3, 3]
            post(party, other, "Savunma duruşuna geçiyorum.", False).raise_for_status()
            post(party, other, "Sıramı bitiriyorum.", False)
        watch.clean(f"tur {turn} sonu")
    assert struck


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
def test_the_hall_holds_its_breath_in_secret(tmp_path, monkeypatch, owner, other):
    monkeypatch.setenv("VAELTHAR_GATHERING", "on")
    watch = Watch(tmp_path, monkeypatch, owner=owner, other=other)
    store, scene = watch.party.store, watch.party.scene
    assert store.adventure.gather(scene)
    for text in ("Etrafıma bakıyorum, Kelzimsalon.", "Kavga eden adamın koluna Kelzimkol diye yapışıyorum."):
        watch.tell(text)
        watch.clean(text)
        watch.check()
        watch.clean(text + " zar")


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
def test_the_recap_and_the_socket_carry_no_trace(tmp_path, monkeypatch, owner, other):
    watch = Watch(tmp_path, monkeypatch, owner=owner, other=other, wander=True)
    friend = watch.party.seats[other]
    with friend, friend.websocket_connect("ws://localhost/api/ws", headers={"origin": "http://localhost"}) as socket:
        for text in ("Etrafta geziniyorum, Kelzimbir.", "Selma, Kelzimiki nerede?", "Selma'ya saldırıyorum!"):
            watch.tell(text)
        if watch.rules()["strike"]:
            watch.act("rules/strike")
        friend.post("/api/scenes/alley/voice-floor").raise_for_status()
        frames = []
        while not frames or frames[-1]["type"] != "voice_floor":
            frames.append(socket.receive_json())
    sent = json.dumps(frames, ensure_ascii=False)
    assert not SECRET.search(sent) and not any(word in sent for word in watch.dm.hidden) and not KINDS.search(sent)
    due = iter([99])
    monkeypatch.setattr(recap, "claim", lambda *args, **kwargs: next(due, None))
    friend.get("/api/state").raise_for_status()
    watch.clean("özet")


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
def test_a_private_departure_is_announced_to_its_owner_only(tmp_path, monkeypatch, owner, other):
    table = Table(tmp_path)
    table.finish_opening()
    table.sit("guest") if "guest" not in table.players else None
    before = {seat: [m["text"] for m in table.view(seat)["messages"]] for seat in BOTH}
    table.post("/table", {"text": "Yola çıkıyorum.", "dm_only": True}, owner).raise_for_status()
    assert any("Yola çıkmak için beklenen" in m["text"] for m in table.view(owner)["messages"])
    assert [m["text"] for m in table.view(other)["messages"]] == before[other]
    assert "Yola çıkmak" not in table.players[other].get("/api/state").text
    # Arkadaşı kendi açık sözüyle de hazır olunca yol ikisine birden açılır.
    table.post("/table", {"text": "Yola çıkıyorum.", "dm_only": False}, other).raise_for_status()
    assert table.store.chapters.state(table.scene)["there"]
    assert table.view(owner)["messages"][-1]["text"] == table.view(other)["messages"][-1]["text"]


def test_an_open_departure_is_still_announced_to_both(tmp_path):
    table = Table(tmp_path)
    table.finish_opening()
    table.sit("guest") if "guest" not in table.players else None
    table.post("/table", {"text": "Yola çıkıyorum.", "dm_only": False}, "onur").raise_for_status()
    assert all(any("beklenen" in m["text"] for m in table.view(seat)["messages"]) for seat in BOTH)


@pytest.mark.parametrize("first", [True, False])
def test_a_resent_line_says_how_it_was_kept(tmp_path, monkeypatch, first):
    watch = Watch(tmp_path, monkeypatch)
    text = "Cebimde Kelzimtas var."
    watch.tell(text, first, key="ayni")
    again = watch.tell(text, not first, key="ayni")
    assert again.get("dm_only", False) is first  # ekran düğmeye değil kayda bakar
    assert ("Kelzimtas" in watch.second.get("/api/state").text) is not first


@pytest.mark.parametrize("alone", [True, False])
@pytest.mark.parametrize("way", ["söz", "mikrofon"])
def test_a_private_stop_silences_its_owner_only(tmp_path, monkeypatch, alone, way):
    watch = Watch(tmp_path, monkeypatch)
    if way == "söz":
        watch.tell("DM dur.", alone)
    else:
        path = "/api/scenes/alley/voice-floor" + ("?dm_only=true" if alone else "")
        watch.party.seats["onur"].post(path).raise_for_status()
    assert watch.party.view("onur")["voice_floor"]
    assert bool(watch.party.view("guest")["voice_floor"]) is not alone


@pytest.mark.parametrize("fighting", [False, True])
def test_an_open_roll_is_told_to_both_as_before(tmp_path, monkeypatch, fighting):
    watch = Watch(tmp_path, monkeypatch, dice=[10] * 4)
    if fighting:
        assert fight(watch)
    watch.party.dice[:] = [20, 5, 5, 5]
    watch.tell("Insight zarı atıyorum, yalan var mı?", False)
    assert "Insight" in (watch.rules("guest")["proposed_stakes"] or "")
    assert watch.check()
    assert watch.party.heard("guest") == watch.party.heard("onur")


@pytest.mark.parametrize("owner,other", BOTH_WAYS)
@pytest.mark.parametrize("die", [1, 20])
def test_a_later_open_roll_says_nothing_of_a_private_theft(tmp_path, monkeypatch, owner, other, die):
    watch = Watch(tmp_path, monkeypatch, session="varnesk", owner=owner, other=other)
    watch.tell("Tilda'nın Kelzimkese kesesini çalıyorum.")
    watch.party.dice[:] = [die] * 3
    watch.dm.ask = ("sleight_of_hand", "medium")
    watch.tell("Parayı parmaklarımda döndürüp numara yapıyorum.", False)
    watch.party.asked.clear()
    party = watch.party
    sent = party.seats[owner].post("/api/scenes/alley/rules/check", json={"request_key": "acik"})
    assert sent.status_code == 200 and watch.party.deeds()[0]["noticed"] is None
    (asked,) = watch.party.asked
    assert "sonuc" not in asked.resolved_check and not asked.deeds
    watch.clean("ilgisiz açık zar")
