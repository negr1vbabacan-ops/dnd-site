"""Offline provider order, speaker identity and expiry checks."""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from dm_turn import Decision
from fastapi.testclient import TestClient
from fish_voice import FishVoice
from voice_output import voice_runs

from game_store import GameStore
from room_app import create_app

DM = ("dm", "Yağmur yağıyor.")
DARIUS = ("companion_darius", "Bekliyorum.")
SELMA = ("guard_selma", "Dur.")


@pytest.fixture
def confirmed(monkeypatch):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fixture")
    monkeypatch.setenv("FISH_AUDIO_FREE_CONFIRMED", "yes")
    with patch("fish_voice.datetime") as clock:
        clock.now.return_value = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
        yield clock


def test_priority_preserves_cast_and_separates_other_speakers(confirmed):
    fish = FishVoice()
    preferred = fish.preferred_actors()
    assert preferred == {"dm", "companion_darius"}
    assert voice_runs((DM, DARIUS, SELMA, DM), preferred) == [(DM, DARIUS), (SELMA,), (DM,)]
    assert fish._request_for((DM, DARIUS))[1]["reference_id"] == [
        "256661d57dac41e49d2e2e584f0532b4",
        "8ee27f84226c4a15881fa68e7b9a2b2a",
    ]


@pytest.mark.parametrize("key", ["FISH_AUDIO_API_KEY", "FISH_AUDIO_FREE_CONFIRMED", "FISH_AUDIO_ORIGINALS"])
def test_missing_key_attestation_or_opt_out_disables_priority(confirmed, monkeypatch, key):
    monkeypatch.setenv(key, "" if key.endswith("KEY") else "no")
    assert not FishVoice().preferred_actors()


@pytest.mark.parametrize("value", ["no", " NO ", "false", "0", "off", "unknown", "hayir", '"no"', "", "  ", "true"])
def test_explicit_refusal_blocks_fallback_requests(confirmed, monkeypatch, value):
    monkeypatch.setenv("FISH_AUDIO_FREE_CONFIRMED", value)
    fish = FishVoice()
    assert not fish.preferred_actors()
    assert fish._request_for((DM, DARIUS)) is None


def test_explicit_confirmation_normalizes_case_and_spaces(confirmed, monkeypatch):
    monkeypatch.setenv("FISH_AUDIO_FREE_CONFIRMED", " YeS ")
    assert FishVoice()._request_for((DM, DARIUS)) is not None


def test_missing_confirmation_keeps_legacy_fallback_only(confirmed, monkeypatch):
    monkeypatch.delenv("FISH_AUDIO_FREE_CONFIRMED")
    fish = FishVoice()
    assert not fish.preferred_actors()
    assert fish._request_for((DARIUS,)) is not None


def test_expiry_cooldown_and_custom_voice(confirmed, monkeypatch):
    fish = FishVoice()
    monkeypatch.setenv("FISH_AUDIO_VOICE_IDS", '{"dm": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}')
    assert fish.preferred_actors() == {"companion_darius"}
    fish.retry_after = float("inf")
    assert not fish.preferred_actors()
    fish.retry_after = 0
    confirmed.now.return_value = datetime(2027, 1, 1, tzinfo=UTC)
    assert not fish.preferred_actors()
    assert fish._request_for((DARIUS,)) is None


@pytest.mark.parametrize("failure", [False, True])
def test_room_prefers_original_then_recovers_with_gemini(confirmed, tmp_path, failure):
    app = create_app(
        GameStore(tmp_path / "room.db"), {"onur": "lead", "guest": "side"}, decide=lambda turn: Decision(DM[1])
    )
    with (
        TestClient(app, base_url="http://localhost") as client,
        patch.object(FishVoice, "stream", return_value=False),
        patch.object(FishVoice, "synthesize", return_value=None if failure else b"fish") as fish,
        patch("gemini_voice.GeminiVoice.stream", return_value=False) as live,
        patch("gemini_voice.GeminiVoice.synthesize", return_value=b"gemini") as gemini,
    ):
        client.post("/api/join", json={"code": "lead"}).raise_for_status()
        assert client.get("/api/voice/narrator").json()["engine"]["available"]
        base = "/api/scenes/alley"
        client.post(base + "/table", json={"text": "Hava nasıl?", "request_key": "t"}).raise_for_status()
        msg = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
        result = client.get(f"{base}/narration/{msg}.wav")
        assert result.headers["x-voice-provider"] == ("charon" if failure else "fish")
        fish.assert_awaited_once()
        live.assert_not_awaited()
        assert gemini.await_count == int(failure)
