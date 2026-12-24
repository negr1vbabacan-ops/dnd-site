"""Başka evdeki arkadaş: sunucu ev ağıyla birlikte Tailscale adresini de dinler, başka adresi dinlemez."""

import socket
import sys
import threading
import time
from unittest.mock import patch

import pytest
import uvicorn
from fastapi.testclient import TestClient

import room_app
from game_store import GameStore

LAN, REMOTE = "192.168.1.30", "100.101.102.103"


def test_both_addresses_open_the_table_and_others_do_not(tmp_path):
    app = room_app.create_app(
        GameStore(tmp_path / "t.sqlite"), {"onur": "alpha", "guest": "bravo"}, lan_ip=LAN, remote_ip=REMOTE
    )
    for host, status in ((LAN, 200), (REMOTE, 200), ("100.1.2.3", 400), ("evil.example", 400)):
        assert TestClient(app, base_url=f"https://{host}:8765").get("/").status_code == status


def test_a_friend_joins_with_the_room_code_from_the_remote_address(tmp_path):
    app = room_app.create_app(
        GameStore(tmp_path / "t.sqlite"), {"onur": "alpha", "guest": "bravo"}, lan_ip=LAN, remote_ip=REMOTE
    )
    host, friend = (TestClient(app, base_url=f"https://{ip}:8765", follow_redirects=False) for ip in (LAN, REMOTE))
    assert host.post("/?menu=start&seats=2", headers={"origin": f"https://{LAN}:8765"}).status_code == 303
    code = host.get("/api/state").json()["local_room"]["room_code"]
    joined = friend.post("/?menu=join", data={"code": code}, headers={"origin": f"https://{REMOTE}:8765"})
    assert joined.status_code == 303
    assert friend.get("/api/state").json()["local_room"]["seat"] == "guest"


@pytest.mark.parametrize("address", ["8.8.8.8", "192.168.1.9", "100.20.0.1"])
def test_only_a_tailscale_address_is_accepted(tmp_path, address):
    for name in ("c.pem", "k.pem"):
        (tmp_path / name).write_text("x")
    tls = ["--tls-cert", str(tmp_path / "c.pem"), "--tls-key", str(tmp_path / "k.pem")]
    argv = ["room_app.py", "--db", str(tmp_path / "t.sqlite"), "--lan-ip", LAN, "--remote-ip", address, *tls]
    with patch.object(sys, "argv", argv), pytest.raises(SystemExit):
        room_app.main()


def test_the_server_really_listens_on_two_addresses():
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.2", 0))
        except OSError:
            pytest.skip("bu bilgisayarda ikinci yerel adres yok")
        port = probe.getsockname()[1]

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    server = uvicorn.Server(uvicorn.Config(app, host=["127.0.0.1", "127.0.0.2"], port=port, lifespan="off"))
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        for address in ("127.0.0.1", "127.0.0.2"):
            socket.create_connection((address, port), timeout=2).close()
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.3", port), timeout=2)
    finally:
        server.should_exit = True
        worker.join(5)
