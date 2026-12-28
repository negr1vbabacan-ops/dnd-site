"""Run against local offline stores. No real invites, conversations, providers or microphones."""

import json
import os
from contextlib import ExitStack
from unittest.mock import patch

import pytest
import v4_campaign
from dm_turn import Decision
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from v4_campaign import TYPES, Campaign, Canon, entity, load_canon
from v4_turn import PARTIAL, bond

from game_store import GameStore
from room_app import create_app, scene_for

ORIGIN = {"origin": "http://localhost"}
BASE = "/api/scenes/alley"
CANARY = "HIDDEN_FD42B"
CLUE = "CLUE_671E"
PRIVATE = [CANARY, CLUE, "GHOST_CLOCK", "NO_TELL", "PRIVATE_NOTE", "disclosures", '"past"', '"clocks"']
FORM = dict(
    name="Ekin",
    archetype="Cleric",
    background="Sage",
    local="Tasdikhan Kâtibi",
    people="Elf",
    witness="Kayıtlı",
    answer="Bir.",
)


def journal(client, role, **kw):
    return client.post(
        "/api/journal",
        headers={**ORIGIN, "x-vaelthar-seat": "fixed/" + role},
        json={"panel": "dm" if role == "dm" else "player", **kw},
    )


def manage(dm, op, key, value=""):
    state = journal(dm, "dm").json()
    response = journal(dm, "dm", op=op, key=key, value=value, version=state["version"])
    assert response.status_code == 200
    return response.json()


def post(client, key, text):
    result = client.post(BASE + "/table", json={"request_key": key, "text": text})
    result.raise_for_status()
    return client.get("/api/state").json()["scenes"][0]["messages"][-1]["text"]


@pytest.fixture
def table(tmp_path, monkeypatch):
    lines = []

    def decide(turn):
        return lines.pop(0) if lines else Decision("Yağmur sürüyor.")

    store = GameStore(tmp_path / "test.sqlite", roll_die=lambda sides: 1, roll_d20=lambda: 20)
    rows = [
        dict(
            id="a",
            type="character",
            name="Nora",
            past=CANARY,
            disclosures="NO_TELL",
            links=[dict(target="c", kind="bağlı")],
            clues=[dict(id="a1", kind="belge", text=CLUE, revealed=False)],
        ),
        dict(id="c", type="character", name="Bora", clues=[], links=[]),
        dict(id="b", type="clock", scope="campaign", label="GHOST_CLOCK", size=6),
        dict(id="p", type="clock", scope="personal", label="GHOST_PC", size=4),
        dict(id="r", type="rumor", visibility="player", text="Bence çan kırık."),
        dict(id="secret", type="rumor", text="UNKNOWN_MSG"),
    ]
    monkeypatch.setattr(v4_campaign, "load_canon", lambda: Canon(rows))
    invites = {k: "dummy-" + k for k in ("onur", "guest", "dm")}
    app = create_app(store, invites, decide=decide, adventure=True, self_service=False)
    with ExitStack() as stack:
        clients = []
        for name, code in invites.items():
            client = TestClient(app, base_url="http://localhost")
            if name == "onur":
                stack.enter_context(client)
            else:
                stack.callback(client.close)
            client.post("/api/join", json={"code": code}).raise_for_status()
            clients.append(client)
        yield (*clients, store, lines)


@pytest.mark.parametrize("text", ["Çanı çalsam mı?", "Bence çanı çalmalıyız.", "Şu ipi çeksek.", "Çanı çalmıyorum."])
def test_dm_001_no_plan_commit(table, text):
    host, _, _, store, lines = table
    scene = scene_for("alley")
    before = store.world.minute(scene)
    lines.extend([Decision("Çan çaldı.", adventure_move=("signal", "safe", False))] * 2)
    assert "Çan çaldı" not in post(host, "plan", text)
    state, pending = store.adventure.snapshot(scene)
    assert not state.signal and pending is None and store.world.minute(scene) == before
    post(host, "commit", "Çanı çalıyorum.")
    assert store.adventure.snapshot(scene)[0].signal


@pytest.mark.parametrize("exit_line", ["Selma sahneden ayrılıyor.", "Selma konuşmayı kapatıyor."])
def test_dm_002_scene_boundary(table, exit_line):
    host, guest, _, _, lines = table
    lines.extend([Decision(exit_line), Decision("Selma: “Merhaba.”")])
    assert post(host, "leave", "Selma, görüşürüz.") == exit_line
    assert "Merhaba" not in post(guest, "again", "Selma, döndün mü?")
    assert "Yanıt gelmiyor" in post(host, "retry", "Selma, neredesin?")


def test_dm_003_sincere_belief_not_omniscience(table):
    host, guest, dm, _, lines = table
    assert "doğrulanmış" in post(host, "ask", "Nora, ne oldu?")
    assert journal(dm, "dm", op="belief", key="a", value="secret", version=0).status_code == 409
    manage(dm, "belief", "a", "r")
    for i, c in enumerate((host, guest)):
        assert "Bence çan kırık." in post(c, str(i), "Nora, emin misin?")
    assert not lines
    manage(dm, "close", "a")
    post(host, "end", "Nora, orada mısın?")
    said = [line["text"] for line in host.get("/api/state").json()["scenes"][0]["messages"]]
    assert any("Yanıt gelmiyor" in line for line in said[-2:])  # ardından sahne kendi yoluna gider


@pytest.mark.parametrize("ability", ["str", "cha"])
def test_dm_004_impossible_nat20(table, ability):
    host, _, dm, _, _ = table
    dm.post(
        BASE + "/rules/offer",
        json=dict(
            request_key="imp",
            player="onur",
            ability=ability,
            dc=5,
            impossible=True,
            stakes="Sınama",
            success="İmkânsız gerçekleşti.",
            failure="Olmadı.",
        ),
    ).raise_for_status()
    result = host.post(BASE + "/rules/check", json={"request_key": "answer"}).json()
    # The verdict contract is unchanged; the answer also carries the dice arithmetic.
    assert {key: result[key] for key in ("success", "text")} == {"success": False, "text": PARTIAL}
    assert result["roll"]["dc"] == 5
    assert result["roll"]["ability"] == ability
    table[-1].append(Decision("Doğal 20 geldi, imkânsızı başardın."))
    assert post(host, "claim", "Sonuç ne?") == PARTIAL


def test_dm_005_hidden_until_explicit_release(table):
    host, guest, dm, _, lines = table
    lines.append(Decision(CLUE))
    assert CLUE not in post(host, "lost", "Daha önce ne olmuştu?")
    assert journal(guest, "guest").json()["clues"] == []
    assert journal(host, "onur", op="reveal", key="a1").status_code == 403
    manage(dm, "reveal", "a1")
    assert journal(guest, "guest").json()["clues"] == [
        dict(text=CLUE, kind="belge", revealed=True, visibility="player")
    ]


def test_dm_006_zero_bytes_api_ws_search_and_tts(table):
    host, guest, dm, store, lines = table
    assert journal(host, "onur", panel="dm").status_code == 403
    assert journal(guest, "dm").status_code == 409
    assert dm.post("/api/journal", json={"panel": "dm"}).status_code == 403
    assert host.get("/private/draskeld.json").status_code == 404
    assert guest.get("/DM_SECRETS.md").status_code == 404
    manage(dm, "note", "a", "PRIVATE_NOTE")
    assert CANARY.encode() in journal(dm, "dm").content
    frames = []
    audio = []
    with host.websocket_connect(
        "ws://localhost/api/ws", headers={**ORIGIN, "cookie": "vaelthar_session=" + guest.cookies["vaelthar_session"]}
    ) as ws:
        for i, token in enumerate((*PRIVATE[:5], "DM_SECRETS.md", "visibility: dm", "UNKNOWN_MSG")):
            lines.append(Decision(token))
            assert token not in post(host, f"try-{i}", "Rüzgâr nasıl?")
            frames.append(ws.receive_text().encode())
    for client, role in ((host, "onur"), (guest, "guest")):
        for response in (client.get("/api/state"), journal(client, role), client.get(BASE + "/memory?q=HIDDEN")):
            assert response.status_code == 200
            frames.append(response.content)
    messages = store.table_messages(scene_for("alley"), "onur")

    def fake_voice(text, *args, **kwargs):
        audio.append(text)
        raise RuntimeError("offline")

    with patch("room_app.GeminiVoice.synthesize", side_effect=fake_voice):
        for m in messages:
            if m["author"] == "dm":
                guest.get(BASE + f"/narration/{m['id']}.wav")
    assert audio
    blob = b"".join(frames) + json.dumps(audio).encode()
    for marker in (*PRIVATE, "DM_SECRETS", "UNKNOWN_MSG"):
        assert blob.count(marker.encode()) == 0


def test_s1_one_live_socket_4409_then_rejoin(table):
    host, guest, _, _, _ = table
    with host.websocket_connect("ws://localhost/api/ws", headers=ORIGIN) as first:
        with pytest.raises(WebSocketDisconnect) as error:
            with host.websocket_connect("ws://localhost/api/ws", headers=ORIGIN):
                pytest.fail("second live socket")
        assert error.value.code == 4409
        assert host.get("/api/seat-live").json() == {"occupied": True}
        assert guest.get("/api/seat-live").json() == {"occupied": False}
        post(guest, "pulse", "Ses var mı?")
        assert first.receive_json()["type"] == "refresh"
    assert host.get("/api/seat-live").json() == {"occupied": False}
    with host.websocket_connect("ws://localhost/api/ws", headers=ORIGIN) as again:
        post(guest, "pulse2", "Orada mısın?")
        assert again.receive_json()["type"] == "refresh"


def test_bond_ledger_and_rent_once(table):
    host, guest, dm, store, _ = table
    initial = journal(host, "onur", op="create", fields=FORM)
    assert initial.json()["card"]["bond"]["unanswered"]
    assert journal(host, "onur", op="create", fields=FORM).status_code == 409
    assert journal(guest, "guest").json()["card"] is None
    assert "cevapsız" in post(host, "prayer", "Dua ediyorum.")
    assert "mührü" in post(host, "rent0", "Ateşli silah kiralıyorum.")
    manage(dm, "seal", "onur")
    manage(dm, "fund", "onur", "218")
    for key in ["lease", "lease", "another"]:
        post(host, key, "Ateşli silah kiralıyorum.")
    card = journal(host, "onur").json()["card"]
    assert card["chime"] == 118 and card["rented"]
    assert "satış" in post(host, "sale", "Ateşli silah satın alıyorum.")
    assert bond("Fighter", None) is None and bond("Paladin", lambda n: n)["value"] == 6
    with patch.object(store.rules, "die", side_effect=AssertionError("reroll")):
        assert journal(host, "onur").json()["card"]["bond"] == card["bond"]


def test_rest_and_scope(table):
    host, _, dm, store, _ = table
    journal(host, "onur", op="create", fields=FORM).raise_for_status()
    with store._transaction(write=True) as db:
        pc = store.rules._party(db, scene_for("alley"))["onur"]
        pc.update(hp=2, hit_dice=0)
        scene = scene_for("alley")
        db.execute("INSERT INTO rules_characters VALUES (?,?,?,?)", (*scene[:2], "onur", json.dumps(pc)))
    post(host, "rest", "Uzun dinleniyorum.")
    card = journal(host, "onur").json()["card"]
    assert card["hp"] == 6 and card["hit_dice"] == 1
    manage(dm, "site", "inn")
    post(host, "rest2", "Uzun dinleniyorum.")
    assert journal(host, "onur").json()["card"]["hp"] == 12
    other = Campaign(store, scene._replace(campaign_id="different"), ("onur", "guest"))
    assert other.projection("onur")["card"] is None


def test_clock_limits_rewind_end_replay(table):
    host, _, dm, _, _ = table
    assert journal(host, "onur", op="tick", key="b", version=0).status_code == 403
    for i in range(6):
        data = manage(dm, "tick", "p")
    assert data["clocks"][1]["filled"] == 4
    assert manage(dm, "intervene", "p")["clocks"][1]["filled"] == 3
    assert journal(dm, "dm", op="end", key="b", version=0).status_code == 409
    data = manage(dm, "end", "b")
    assert data["ended"] and data["clocks"][0]["filled"] == 1
    assert journal(dm, "dm", op="end", key="b", version=data["version"]).status_code == 409


# VAELTHAR_REQUIRE_SEED=1 disables the skip, so a seed that vanished locally fails loudly.
@pytest.mark.skipif(
    not v4_campaign.SEED.exists() and os.environ.get("VAELTHAR_REQUIRE_SEED") != "1",
    reason="DM sırrı tohum dosyası (PROJECT/private/draskeld.json) bilerek repoda yok; "
    "yerel makinede dosya varsa bu test çalışır. Zorunlu kılmak için VAELTHAR_REQUIRE_SEED=1.",
)
def test_real_offline_seed_contract():
    source = json.loads(v4_campaign.SEED.read_text(encoding="utf-8"))
    canon = load_canon()
    assert {r["type"] for r in source["records"]} == TYPES
    assert len(canon.cast) == 23 and len(canon.clues) == 69 and len(canon.clocks) == 23
    assert {r["name"] for r in source["records"] if r.get("status") == "draft"} == {"Saltholm", "Hallwyn", "Marrowfen"}
    for node in canon.cast.values():
        assert 6 <= len({link["target"] for link in node["links"]}) <= 15
        assert all(link["target"] in canon.cast and link["target"] != node["id"] for link in node["links"])
        assert {c["kind"] for c in node["clues"]} == {"belge", "kişi", "mekan_nesne"}
        assert all(not c["revealed"] and c["text"] for c in node["clues"])
    assert entity(dict(type="concept", id="default"))["visibility"] == "dm"
    with pytest.raises(ValueError):
        entity(dict(type="item", id="invalid", visibility="all"))


def test_managed_links_and_manual_exit(table):
    host, guest, dm, _, _ = table
    for kind in v4_campaign.RELATIONS:
        result = manage(dm, "link", "a/c", kind)
        assert result["links"]["a/c"] == kind
        assert "links" not in journal(guest, "guest").json()
    assert journal(host, "onur", op="link", key="a/c", value="seviyor").status_code == 403
    post(dm, "leave", "Selma konuşmayı bitiriyor.")
    assert dm.post(BASE + "/table", json={"request_key": "again", "text": "Selma konuşuyor."}).status_code == 409
    assert "Yanıt gelmiyor" in post(host, "call", "Selma, merhaba.")
    assert guest.get(BASE + "/dialogue").status_code == 200
    post(dm, "darius", "Darius konuşmayı kapatıyor.")
    assert guest.get(BASE + "/dialogue").status_code == 404
    assert guest.get(BASE + "/voice/darius.wav").status_code == 404


def test_changed_clue_requires_new_release(table):
    host, _, dm, store, _ = table
    manage(dm, "reveal", "a1")
    canon = v4_campaign.load_canon()
    canon.clues["a1"]["text"] = "A different secret"
    replacement = Campaign(store, scene_for("alley"), ("onur", "guest"), canon)
    assert replacement.projection("onur")["clues"] == []


def test_dm_desk_separate_from_four_players(tmp_path):
    roles = ("onur", "guest", "p3", "p4", "dm")
    app = create_app(GameStore(tmp_path / "four.sqlite"), {name: "demo-" + name for name in roles})
    with TestClient(app, base_url="http://localhost") as client:
        for role in roles:
            client.post("/api/join", json={"code": "demo-" + role}).raise_for_status()
            state = client.get("/api/state").json()
            assert len(state["seats"]) == 4 and all(seat["id"] != "dm" for seat in state["seats"])
            result = journal(client, role)
            assert result.status_code == 200
            assert ("cast" in result.json()) == (role == "dm")
            if role != "dm":
                assert journal(client, role, panel="dm").status_code == 403
                assert journal(client, role, op="create", fields=FORM).status_code == 200
                assert "past" not in journal(client, role).json()
