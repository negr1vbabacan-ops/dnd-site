"""Düşman can çubuğu: tarayıcıya yalnız kaba kademe gider, gerçek can ve hasar gitmez."""

import json

import pytest
from fastapi.testclient import TestClient
from player_intent import NPC_TARGETS
from rules_room import HEALTH_STEPS, health_step

from game_store import GameStore
from room_app import DEMO_HP, create_app, scene_for

SCENE = scene_for("alley")


@pytest.fixture
def table(tmp_path):
    store = GameStore(tmp_path / "foe.sqlite", roll_d20=lambda: 10)
    app = create_app(store, {"onur": "lead", "guest": "side"}, adventure=True)
    client = TestClient(app, base_url="http://localhost")
    assert client.post("/api/join", json={"code": "lead"}).status_code == 200
    return store, client


def strike(store, damage, key):
    with store._transaction(write=True) as db:
        row = store._load_scene(db, json.dumps(SCENE))
        target = store._load_combat_target(db, SCENE, row, "opponent_bandit")
        store._commit_npc_strike(db, SCENE, "onur", key, row, "opponent_bandit", target, 15, damage > 0, damage)


def seen(client):
    return next(s for s in client.get("/api/state").json()["scenes"] if s["id"] == "alley")


def test_ilk_yara_gorunur_ama_ayaktaki_rakip_sifirlanmaz():
    assert health_step(40, 40) == HEALTH_STEPS
    assert health_step(40, 39) == HEALTH_STEPS - 1
    assert health_step(40, 1) == 1
    assert health_step(40, 0) == 0


def test_kademe_gercek_cani_ele_vermez():
    # Aynı kademeye birden çok can değeri düşer; en zayıf rakipte (6 can) bile.
    for start in (DEMO_HP, *(hp for hp, _ in NPC_TARGETS.values())):
        steps = [health_step(start, now) for now in range(1, start)]
        assert len(set(steps)) < len(steps)


def test_savastan_once_cubuk_yok_vurulunca_azalir_dusunce_sifir(table):
    store, client = table
    assert seen(client)["rules"]["foe_health"] is None
    store.rules.start(SCENE, "fight", 5)
    assert seen(client)["rules"]["foe_health"]["step"] == HEALTH_STEPS
    strike(store, 0, "miss")
    assert seen(client)["rules"]["foe_health"]["step"] == HEALTH_STEPS
    strike(store, 1, "graze")
    assert seen(client)["rules"]["foe_health"]["step"] == HEALTH_STEPS - 1
    strike(store, 999, "kill")
    assert seen(client)["rules"]["foe_health"]["step"] == 0


def test_yanit_gercek_can_ve_hasar_tasimaz(table):
    store, client = table
    store.rules.start(SCENE, "fight", 5)
    strike(store, 3, "hit")
    scene = seen(client)
    assert set(scene["rules"]["foe_health"]) == {"id", "name", "step", "steps", "hits"}
    text = json.dumps(scene["events"]) + json.dumps(scene["rules"]["foe_health"])
    assert not any(field in text for field in ("hp", "damage", "armor"))


def test_savasi_birakan_rakibin_cubugu_kalkar(table):
    store, client = table
    store.rules.start(SCENE, "fight", 5, foe="guard_selma")
    assert seen(client)["rules"]["foe_health"]["name"] == "Selma"
    with store._transaction(write=True) as db:
        fight = store.rules._load(db, SCENE) | {"ended": True}
        store.rules._save(db, SCENE, fight, store.rules._party(db, SCENE))
    assert seen(client)["rules"]["foe_health"] is None
