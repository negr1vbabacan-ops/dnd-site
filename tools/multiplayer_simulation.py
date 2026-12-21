"""End-to-end 2-4 seat check over real sockets (no TestClient, no browser).

Starts the room app on 127.0.0.1 with a temporary SQLite file, then plays four
seats against it the way four devices would: HTTP joins with four different codes,
one websocket per seat, a shared turn, a private-scene floor and a fifth join
attempt. Prints one line per claim and exits non-zero when a claim fails.

    python tools/multiplayer_simulation.py            # four seats
    python tools/multiplayer_simulation.py --seats 3  # three seats

It never touches a real database, a real room code or the network card: the
server binds the loopback interface and the database lives in a temp directory.
"""

import argparse
import asyncio
import json
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "PROJECT"))

from game_store import GameStore  # noqa: E402
from room_app import create_app  # noqa: E402

SEAT_LABELS = {"onur": "Öncü", "guest": "Yol arkadaşı", "p3": "Maceracı 3", "p4": "Maceracı 4"}
FAILURES = []


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ((" — " + detail) if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def serve(app, port, ready):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.02)
    ready.set()
    return task, server


async def open_seat(port, cookie):
    return await websockets.connect(
        f"ws://127.0.0.1:{port}/api/ws",
        additional_headers={"Origin": f"http://127.0.0.1:{port}", "Cookie": f"vaelthar_local_room={cookie}"},
        open_timeout=5,
    )


async def main(seats):
    directory = TemporaryDirectory()
    path = Path(directory.name) / "sim.sqlite"
    port = free_port()
    app = create_app(GameStore(path), {"onur": "lead", "guest": "peer"})
    ready = asyncio.Event()
    task, server = await serve(app, port, ready)
    base = f"http://127.0.0.1:{port}"
    origin = {"Origin": base}
    try:
        seats = max(2, min(4, seats))
        names = ["onur", "guest", "p3", "p4"][:seats]
        async with httpx.AsyncClient(base_url=base, headers=origin, timeout=30, follow_redirects=False) as host:
            start = await host.post(f"/?menu=start&seats={seats}")
            check(f"masa açıldı ({seats} koltuk)", start.status_code == 303, str(start.status_code))
            room = (await host.get("/api/state")).json()["local_room"]
            codes = room["seat_codes"]
            check("dört ayrı kod var", len(codes) == seats and len(set(codes.values())) == seats, str(len(codes)))
            cookies, clients = {"onur": host.cookies.get("vaelthar_local_room")}, {}
            for seat in names[1:]:
                client = httpx.AsyncClient(base_url=base, headers=origin, timeout=30, follow_redirects=False)
                joined = await client.post("/?menu=join", data={"code": codes[seat]})
                view = (await client.get("/api/state")).json()
                check(
                    f"{SEAT_LABELS[seat]} kendi koltuğuna katıldı",
                    joined.status_code == 303 and view["player"] == seat,
                    f"{joined.status_code}/{view.get('player')}",
                )
                clients[seat] = client
                cookies[seat] = client.cookies.get("vaelthar_local_room")
            host_view = (await host.get("/api/state")).json()
            check(
                "koltuk listesi dolu",
                [item["id"] for item in host_view["seats"]] == names,
                str([item["id"] for item in host_view["seats"]]),
            )
            scene_ids = {}
            for seat in names[1:]:
                state_of_seat = (await clients[seat].get("/api/state")).json()
                scene_ids[seat] = [scene["id"] for scene in state_of_seat["scenes"]]
            check("herkes aynı sahnede", all(ids == ["alley"] for ids in scene_ids.values()), str(scene_ids))

            sockets = {}
            for seat in names:
                sockets[seat] = await open_seat(port, cookies[seat])
            try:
                await host.post(
                    "/api/scenes/alley/table", json={"text": "Feneri kaldırıyorum.", "request_key": "sim-1"}
                )
                heard = {}
                for seat in names:
                    frame = json.loads(await asyncio.wait_for(sockets[seat].recv(), 5))
                    heard[seat] = frame
                check(
                    "ortak sahne tüm koltuklara ulaştı",
                    all(frame.get("scene_id") == "alley" for frame in heard.values()),
                    str({seat: frame.get("scene_id") for seat, frame in heard.items()}),
                )

                await host.post("/api/scenes/alley/voice-floor")
                floors = {}
                for seat in names:
                    frame = json.loads(await asyncio.wait_for(sockets[seat].recv(), 5))
                    floors[seat] = frame
                check(
                    "ses sırası tüm masaya duyuruldu",
                    all(frame.get("type") == "voice_floor" for frame in floors.values()),
                )
                check(
                    "ses sırasının sahibi host",
                    all(frame.get("floor", {}).get("seat") == "onur" for frame in floors.values()),
                )

                await host.post("/api/scenes/secret/voice-floor")
                seen = json.loads(await asyncio.wait_for(sockets["onur"].recv(), 5))
                check("özel sahne sırası host'a ulaştı", seen.get("scene_id") == "secret")
                others_ok = True
                for seat in names[1:]:
                    try:
                        frame = json.loads(await asyncio.wait_for(sockets[seat].recv(), 0.6))
                        others_ok = others_ok and frame.get("scene_id") != "secret"
                    except TimeoutError:
                        continue
                check("özel sahne sırası diğer koltuklara sızmadı", others_ok)
            finally:
                for socket_conn in sockets.values():
                    await socket_conn.close()

            for seat in names[1:]:
                response = await clients[seat].get("/api/scenes/secret/dialogue")
                check(
                    f"{SEAT_LABELS[seat]} özel sahneyi göremiyor",
                    response.status_code == 404,
                    str(response.status_code),
                )

            async with httpx.AsyncClient(base_url=base, headers=origin, timeout=30, follow_redirects=False) as extra:
                fifth = await extra.post("/?menu=join", data={"code": "besinci-koltuk"})
                check(
                    "beşinci oyuncu reddedildi",
                    fifth.headers.get("location") == "/?menu=invalid",
                    str(fifth.headers.get("location")),
                )
                check(
                    "beşinci oyuncuya oturum verilmedi",
                    fifth.status_code == 303 and not extra.cookies.get("vaelthar_local_room"),
                )

            p3 = clients.get("p3") or clients[names[-1]]
            await p3.post("/api/leave")
            check("ayrılan koltuk oturumu kapatıldı", (await p3.get("/api/state")).status_code == 401)
            again = await p3.post("/?menu=join", data={"code": codes[names[-1]]})
            check(
                "aynı kodla yeniden bağlanıldı",
                again.status_code == 303 and (await p3.get("/api/state")).json()["player"] == names[-1],
            )
            for client in clients.values():
                await client.aclose()
    finally:
        server.should_exit = True
        await task
        directory.cleanup()
    print()
    print("SONUÇ:", "tüm kontroller geçti" if not FAILURES else f"{len(FAILURES)} başarısız kontrol")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seats", type=int, default=4, help="Table width to simulate (2-4)")
    sys.exit(asyncio.run(main(parser.parse_args().seats)))
