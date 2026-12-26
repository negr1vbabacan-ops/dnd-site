"""Birlikte konuşan masa: gerçek sunucu ve websocket, SAHTE DM. Kaç cevap geldi, kimin sözü karşılandı, ne kadar beklendi?

    python tools/joint_talk.py                 # 1, 2, 3 ve 4 oyuncu, yan yana
    python tools/joint_talk.py --seats 3       # tek masa
    python tools/joint_talk.py --model 0.5     # sahte DM'in düşünme süresi (sn)

"Ek bekleme": son söz masaya düştükten sonra cevabın, sahte DM'in kendi süresinin üstüne eklediği zaman.
Model, mikrofon ve gerçek oyuncu yoktur; sayılar yalnız sıranın kendisini ölçer.
"""

import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "PROJECT"), str(ROOT / "tools")]

from dm_turn import Decision  # noqa: E402
from multiplayer_simulation import free_port, serve  # noqa: E402

from game_store import GameStore, Scene  # noqa: E402
from room_app import create_app  # noqa: E402

SEATS = ("onur", "guest", "p3", "p4")
TALK = {
    "onur": "Selma, bu gece buradan kim geçti?",
    "guest": "Darius, sen bu adama güveniyor musun?",
    "p3": "Bence acele etmeyelim, bir bildikleri var.",
    "p4": "Yağmur ne zamandır yağıyor?",
}
ACTS = {"onur": "Kapıyı zorluyorum.", "guest": "Duvara tırmanıyorum."}


class Table:
    def __init__(self, seats, model):
        self.seats, self.model, self.turns, self.count = SEATS[:seats], model, [], 0

    def decide(self, turn):
        time.sleep(self.model)
        lines = {turn.player: turn.action} | {seat: text for seat, _, text in turn.together}
        self.turns.append((time.monotonic(), lines))
        return Decision(f"Sahte cevap {len(self.turns)}: yağmur sürüyor.", covers=bool(turn.together))

    async def say(self, seat, text, after=0.0, speech=0.0, transcribe=0.4):
        """``speech``: mikrofonla konuşma süresi; bitince söz ``transcribe`` sonra masaya düşer."""
        await asyncio.sleep(after)
        if speech:
            await self.mic(seat, True)
            await asyncio.sleep(speech)
            await self.mic(seat, False)
            await asyncio.sleep(transcribe)
        self.count += 1
        sent = time.monotonic()
        body = {"text": text, "request_key": f"k{self.count}", "spoken": bool(speech)}
        reply = await self.clients[seat].post("/api/scenes/alley/table", json=body)
        reply.raise_for_status()
        return sent

    async def mic(self, seat, on):
        await self.sockets[seat].send(json.dumps({"type": "speaking", "on": on}))

    async def measure(self, name, *lines, noise=None):
        self.turns.clear()
        sent = await asyncio.gather(*lines, *([noise] if noise else []))
        sent = [moment for moment in sent if moment]
        covered = [text for _, turn in self.turns for text in turn.values()]
        first = self.turns[0][0] - max(sent) - self.model
        return {
            "durum": name,
            "söz": len(lines),
            "cevap": len(self.turns),
            "karşılanan": len(set(covered)),
            "yinelenen": len(covered) - len(set(covered)),
            "ek_bekleme": round(max(0, first), 2),
        }

    async def breath(self, seat, after):
        await asyncio.sleep(after)
        await self.mic(seat, True)
        await asyncio.sleep(0.3)
        await self.mic(seat, False)

    async def run(self):
        with TemporaryDirectory() as folder:
            port = free_port()
            app = create_app(
                GameStore(Path(folder) / "sim.sqlite"),
                {seat: seat + "-kod" for seat in (self.seats if len(self.seats) > 1 else SEATS[:2])},
                decide=self.decide,
                room_scope=Scene("vaelthar", "birlikte", "karanlik-gecit", "alley"),
                adventure=True,
            )
            task, server = await serve(app, port, asyncio.Event())
            origin = f"http://127.0.0.1:{port}"
            self.clients, self.sockets = {}, {}
            try:
                for seat in self.seats:
                    client = httpx.AsyncClient(base_url=origin, headers={"Origin": origin}, timeout=60)
                    (await client.post("/api/join", json={"code": seat + "-kod"})).raise_for_status()
                    cookie = "; ".join(f"{key}={value}" for key, value in client.cookies.items())
                    self.clients[seat] = client
                    self.sockets[seat] = await websockets.connect(
                        f"ws://127.0.0.1:{port}/api/ws", additional_headers={"Origin": origin, "Cookie": cookie}
                    )
                return await self.scenes()
            finally:
                for socket in self.sockets.values():
                    await socket.close()
                for client in self.clients.values():
                    await client.aclose()
                server.should_exit = True
                await task

    async def scenes(self):
        seats = self.seats
        rows = [await self.measure("yalnız biri konuşur", self.say("onur", TALK["onur"]))]
        if len(seats) == 1:
            return rows
        rows.append(await self.measure("biri mikrofonla konuşur", self.say("onur", TALK["onur"], speech=1.0)))
        rows.append(
            await self.measure("hepsi aynı anda", *(self.say(s, TALK[s], after=i * 0.15) for i, s in enumerate(seats)))
        )
        rows.append(
            await self.measure(
                "üst üste konuşma", *(self.say(s, TALK[s], after=i * 1.0, speech=1.8) for i, s in enumerate(seats))
            )
        )
        rows.append(
            await self.measure(
                "arkadaşın nefesi", self.say("onur", TALK["onur"], after=0.2), noise=self.breath("guest", 0.1)
            )
        )
        rows.append(
            await self.measure(
                "iki riskli hamle + sohbet",
                *(self.say(s, ACTS.get(s, TALK[s]), after=i * 0.1) for i, s in enumerate(seats)),
            )
        )
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seats", type=int, choices=(1, 2, 3, 4))
    parser.add_argument("--model", type=float, default=1.0)
    args = parser.parse_args()
    if args.seats:
        print(json.dumps(asyncio.run(Table(args.seats, args.model).run()), ensure_ascii=False))
        return
    command = [sys.executable, __file__, "--model", str(args.model), "--seats"]
    tables = [subprocess.Popen([*command, str(n)], stdout=subprocess.PIPE, encoding="utf-8") for n in (1, 2, 3, 4)]
    print("SİMÜLE (sahte DM)\noyuncu | durum | söz | cevap | karşılanan | yinelenen | ek bekleme (sn)")
    for number, table in enumerate(tables, 1):
        out, _ = table.communicate()
        if table.returncode:
            sys.exit(table.returncode)
        for row in json.loads(out.splitlines()[-1]):
            print(number, *row.values(), sep=" | ")


if __name__ == "__main__":
    main()
