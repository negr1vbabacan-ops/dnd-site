"""Isolated transport tests. No real providers, credentials or campaign data."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dm_turn import Decision
from fastapi.testclient import TestClient

from game_store import GameStore
from room_app import create_app

PUBLIC = "/api/scenes/alley"
PRIVATE = "/api/scenes/secret"


class VoiceLoop(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.calls = []

        def decide(turn):
            self.calls.append(turn.scene.scene_id)
            return Decision("Test yanıtı.")

        app = create_app(
            GameStore(Path(temp.name) / "voice.sqlite"),
            {"onur": "first", "guest": "other"},
            decide=decide,
            adventure=True,
        )
        self.host, self.peer = [
            TestClient(app, base_url="http://localhost", headers={"Origin": "http://localhost"}) for _ in range(2)
        ]
        for client, code in ((self.host, "first"), (self.peer, "other")):
            self.addCleanup(client.close)
            client.post("/api/join", json={"code": code}).raise_for_status()

    def turn(self, path, key):
        payload = {"text": "Kapı nerede?", "spoken": True, "request_key": str(key)}
        self.host.post(path + "/table", json=payload).raise_for_status()
        view = self.host.get("/api/state").json()["scenes"]
        return next(s for s in view if path.endswith("/" + s["id"]))["messages"][-1]["id"]

    def test_late_floor_cannot_interrupt_a_newer_reply(self):
        previous = self.turn(PUBLIC, 1)
        latest = self.turn(PUBLIC, 2)
        self.assertGreater(latest, previous)
        url = PUBLIC + "/voice-floor"
        self.peer.post(url, params={"through": previous}).raise_for_status()
        floor = self.host.get(url).json()["floor"]
        self.assertEqual(floor["after"], previous)
        self.peer.post(url).raise_for_status()
        current = self.host.get(url).json()["floor"]
        self.assertEqual(current["after"], latest)
        self.peer.post(url, params={"through": previous}).raise_for_status()
        self.assertEqual(self.host.get(url).json()["floor"], current)
        self.assertEqual(self.peer.post(url, params={"through": -1}).status_code, 422)

    def test_private_voice_and_repeat_turns(self):
        for n in range(5):
            self.assertEqual(self.turn(PUBLIC, n), self.turn(PUBLIC, n))
        final = self.turn(PRIVATE, "private")
        self.assertEqual(self.calls, ["alley"] * 5 + ["secret"])
        self.assertEqual(self.peer.post(PRIVATE + "/voice-floor?through=1").status_code, 404)
        self.assertEqual([s["id"] for s in self.peer.get("/api/state").json()["scenes"]], ["alley"])
        url = PRIVATE + f"/narration/{final}.wav"
        from voice_output import trim_silence

        wav = trim_silence((Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes())
        with (
            patch("room_app.GeminiVoice.synthesize", return_value=None) as gemini,
            patch("room_app.FishVoice.synthesize", return_value=None) as fish,
            patch("room_app.speak_turkish", return_value=wav) as local,
        ):
            self.assertEqual(self.host.get(url).content, wav)
            self.assertEqual(self.peer.get(url).status_code, 404)
            gemini.assert_awaited_once()
            fish.assert_awaited_once()
            local.assert_awaited_once()

    def test_stale_sender_cannot_post_to_a_different_cookie_room(self):
        self.assertEqual(self.host.post("/?menu=start", follow_redirects=False).status_code, 303)
        old = self.host.get("/api/state").json()["local_room"]["id"]
        self.assertEqual(self.host.post("/?menu=start", follow_redirects=False).status_code, 303)
        state = self.host.get("/api/state").json()
        self.assertNotEqual(state["local_room"]["id"], old)
        for path, body in (("/voice-floor", {}), ("/table", {"text": "Test", "spoken": True, "request_key": "one"})):
            result = self.host.post(PUBLIC + path, json=body, headers={"X-Vaelthar-Seat": old + "/onur"})
            self.assertEqual(result.status_code, 409)
        result = self.host.post("/api/stt", content=b"invalid", headers={"X-Vaelthar-Seat": old + "/onur"})
        self.assertEqual(result.status_code, 409)
        current = self.host.get("/api/state").json()["scenes"][0]
        self.assertEqual(current["messages"], state["scenes"][0]["messages"])
        self.assertIsNone(current["voice_floor"])

    def test_joining_twice_does_not_allocate_a_third_player(self):
        self.assertEqual(self.host.post("/?menu=start", follow_redirects=False).status_code, 303)
        host = self.host.get("/api/state").json()["local_room"]
        self.assertEqual(host["seat"], "onur")
        with TestClient(self.host.app, base_url="http://localhost", headers={"Origin": "http://localhost"}) as extra:
            for client in (self.peer, extra):
                joined = client.post("/?menu=join", data={"code": host["guest_code"]}, follow_redirects=False)
                self.assertEqual(joined.status_code, 303)
                view = client.get("/api/state").json()
                self.assertEqual(view["local_room"], {"id": host["id"], "seat": "guest"})
                self.assertEqual([s["id"] for s in view["scenes"]], ["alley"])


def test_trim_silence_closes_padding_between_parts():
    import array
    import io
    import wave

    from voice_output import trim_silence

    rate = 22050
    tone = array.array("h", (int(9000 * (1 if (i // 40) % 2 else -1)) for i in range(rate // 2)))
    padded = array.array("h", bytes(2 * rate // 10)) + tone + array.array("h", bytes(2 * rate))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes(padded.tobytes())
    out = trim_silence(buffer.getvalue())
    with wave.open(io.BytesIO(out)) as wav:
        frames = wav.getnframes()
    assert frames < len(padded) * 0.6
    assert frames > len(tone)  # the voiced part and a short tail survive
    silent = trim_silence(_silent := buffer.getvalue()[:44] + bytes(2000))
    assert silent == _silent or len(silent) <= len(_silent)
    assert trim_silence(b"not a wav") == b"not a wav"
