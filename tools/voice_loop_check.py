"""Offline two-seat HTTPS/WSS check. Local DM, fixture WAV, no real microphone or API."""

import json
import socket
import ssl
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))
from dm_turn import local_dm
from rehearsal_launcher import ensure_tls

from game_store import GameStore
from room_app import create_app


def measured(rows, key, start):
    rows[key] = round(1000 * (time.perf_counter() - start), 3)


def exercise(origin, trust):
    def client():
        return httpx.Client(base_url=origin, verify=trust, trust_env=False, timeout=5, headers={"Origin": origin})

    with client() as host, client() as peer:
        assert host.post("/?menu=start").status_code == 303
        room = host.get("/api/state").raise_for_status().json()["local_room"]
        assert peer.post("/?menu=join", data={"code": room["guest_code"]}).status_code == 303
        other = peer.get("/api/state").raise_for_status().json()["local_room"]
        assert other["seat"] == "guest" and other["id"] == room["id"]
        cookie = peer.build_request("GET", "/api/ws").headers["cookie"]
        url = "/api/scenes/alley"
        last = 0
        rows = []
        for batch in range(2):
            with connect(
                origin.replace("https:", "wss:") + "/api/ws",
                origin=origin,
                ssl=trust,
                proxy=None,
                additional_headers={"Cookie": cookie},
                open_timeout=5,
                close_timeout=2,
            ) as ws:
                for i in range(10):
                    row = {}
                    start = time.perf_counter()
                    host.post(url + "/voice-floor", params={"through": last}).raise_for_status()
                    floor = json.loads(ws.recv(timeout=5))
                    measured(row, "floor_roundtrip", start)
                    assert floor["type"] == "voice_floor" and floor["scene_id"] == "alley"
                    assert floor["floor"]["after"] >= last
                    start = time.perf_counter()
                    host.post(
                        url + "/table",
                        json={"spoken": True, "text": "Geçit nerede?", "request_key": f"voice-{batch}-{i}"},
                    ).raise_for_status()
                    measured(row, "table", start)
                    assert json.loads(ws.recv(timeout=5))["type"] == "refresh"
                    start = time.perf_counter()
                    scenes = peer.get("/api/state").raise_for_status().json()["scenes"]
                    measured(row, "peer_state", start)
                    assert len(scenes) == 1 and scenes[0]["id"] == "alley"
                    reply = scenes[0]["messages"][-1]
                    assert reply["author"] == "dm" and reply["id"] > last
                    last = reply["id"]
                    start = time.perf_counter()
                    clip = peer.get(f"{url}/narration/{last}.wav?part=0").raise_for_status()
                    measured(row, "fixture_wav", start)
                    assert clip.content.startswith(b"RIFF") and clip.headers["X-Voice-Provider"] == "local"
                    rows.append(row)
        print(json.dumps(rows))
        print("PASS 20 turns, 2 HTTPS clients, WSS reconnect, local DM + stub WAV")


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with (
        tempfile.TemporaryDirectory() as tmp,
        socket.socket() as sock,
        patch("room_app.GeminiVoice.synthesize", return_value=None),
        patch("room_app.FishVoice.synthesize", return_value=None),
        patch("room_app.speak_turkish", return_value=(ROOT / "PROJECT/audio/dm.wav").read_bytes()),
    ):
        tls = Path(tmp)
        addr = "127.0.0.1"
        ensure_tls(addr, tls, tls / "test.cer")
        trust = ssl.create_default_context(cafile=str(tls / "ca.pem"))
        app = create_app(GameStore(tls / "check.sqlite"), {"onur": "one", "guest": "two"}, decide=local_dm, lan_ip=addr)
        sock.bind((addr, 0))
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_level="error",
                access_log=False,
                ssl_keyfile=str(tls / "server-key.pem"),
                ssl_certfile=str(tls / "server.pem"),
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            assert server.started
            exercise("https://" + addr + ":" + str(sock.getsockname()[1]), trust)
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
