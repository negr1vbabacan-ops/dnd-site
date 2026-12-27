"""Bu bilgisayarda üretilen yedek ses. Model depoda olmadığı için motor sahtedir."""

import asyncio
import math
import struct
from array import array
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import supertonic_voice as home
from dm_turn import Decision
from fastapi.testclient import TestClient
from voice_output import playable_wav, supertonic_library

from game_store import GameStore
from room_app import create_app

RATE = 44100
TONE = array("h", (int(8000 * math.sin(n / 20)) for n in range(RATE // 5))).tobytes()


@pytest.fixture
def model(monkeypatch, tmp_path):
    for name in home.MODEL_FILES:
        (tmp_path / name).touch()
    monkeypatch.setattr(home, "MODEL_DIR", tmp_path)


class Engine:
    """Sahte motor: ne istendiğini yazar, kısa bir ton döner."""

    def __init__(self, error=None):
        self.said, self.loads, self.error = [], 0, error

    def __call__(self):
        self.loads += 1
        if self.error:
            raise self.error
        return self.speak

    def speak(self, text, voice, speed):
        self.said.append((text, voice, round(speed, 2)))
        return RATE, TONE


def test_every_sentence_plays_as_soon_as_it_is_ready(model):
    engine, heard = Engine(), []
    segments = (("dm", "Kapı açılır. <laugh> İçerisi karanlık."), ("guard_selma", "Dur! ..."))
    assert asyncio.run(home.SupertonicVoice(engine).stream(segments, lambda *part: heard.append(part)))
    assert [text for text, *_ in engine.said] == ["Kapı açılır.", "laugh  İçerisi karanlık.", "Dur!"]
    assert len(heard) == 3 and {rate for rate, _ in heard} == {RATE}
    voices = [voice for _, voice, _ in engine.said]
    assert voices[0] == voices[1] == home.catalog()["M5"] != voices[2]


def test_the_whole_clip_is_playable_and_the_model_loads_once(model):
    engine = Engine()
    voice = home.SupertonicVoice(engine)
    for _ in range(2):
        assert playable_wav(asyncio.run(voice.synthesize((("dm", "Bir. İki."),))))
    assert engine.loads == 1


def test_without_the_model_nothing_is_tried():
    engine = Engine()
    assert asyncio.run(home.SupertonicVoice(engine).synthesize((("dm", "Merhaba."),))) is None
    assert engine.loads == 0


def test_a_broken_model_is_left_alone_for_a_while(model):
    engine = Engine(ImportError("sherpa_onnx"))
    voice = home.SupertonicVoice(engine)
    for _ in range(3):
        assert asyncio.run(voice.synthesize((("dm", "Merhaba."),))) is None
    assert engine.loads == 1


def test_two_ready_voices_make_a_third():
    dims = (10, 2, 3, 10, 1, 2)
    first = [float(n) for n in range(60)]  # her sesin altı sayısı var
    second = [float(n) for n in range(20)]
    raw = struct.pack("<6q", *dims) + struct.pack("<80f", *first, *second)
    mixed = home.mixed_voices(raw)
    library = supertonic_library()
    voices = library["female"] + library["male"]
    assert struct.unpack_from("<6q", mixed) == (30, 2, 3, 30, 1, 2) and len(voices) == 30
    table = struct.unpack_from("<180f", mixed, 48)
    at = home.catalog()["F1+F2"]
    assert table[6 * at : 6 * at + 6] == tuple((a + b) / 2 for a, b in zip(first[:6], first[6:12]))
    assert struct.unpack_from("<2f", mixed, 48 + 4 * (180 + 2 * at)) == (1.0, 2.0)
    with pytest.raises(ValueError):
        home.mixed_voices(raw[:-4])


@pytest.mark.parametrize("live", [False, True])
def test_it_speaks_when_both_services_are_silent(model, tmp_path, live):
    async def silent(*_args, **_kwargs):
        raise httpx.ConnectError("kapalı")

    app = create_app(
        GameStore(tmp_path / "room.sqlite"),
        {"onur": "lead", "guest": "side"},
        decide=lambda turn: Decision("Fener titriyor."),
    )
    with (
        TestClient(app, base_url="http://localhost") as client,
        patch("room_app.speak_turkish", AsyncMock(side_effect=silent)) as windows,
        patch.object(home.SupertonicVoice, "_say", lambda self, part: (RATE, TONE)),
    ):
        client.post("/api/join", json={"code": "lead"}).raise_for_status()
        client.post("/api/scenes/alley/table", json={"text": "Bakıyorum.", "request_key": "a"}).raise_for_status()
        message = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
        clip = client.get(f"/api/scenes/alley/narration/{message}.wav" + ("?live=1" if live else ""))
        assert clip.status_code == 200 and clip.headers["x-voice-provider"] == "supertonic"
        windows.assert_not_called()
