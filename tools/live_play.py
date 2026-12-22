"""Oyunu gerçek DM ile oyuncu gibi oynar: lobi, sahne, sözler, zarlar ve savaş, tarayıcısız.

    python -B tools/live_play.py start --dir OYUN                 # yeni masa açar, açılışı yazar
    python -B tools/live_play.py say --dir OYUN "Neredeyim?"       # tek hamle; zar çıkarsa atar
    python -B tools/live_play.py script --dir OYUN sozler.txt      # her satır bir hamle
    python -B tools/live_play.py recap --dir OYUN                  # masayı uzun aradan sonra açar ("geçen bölümde")
    python -B tools/live_play.py state --dir OYUN                  # envanter, savaş, macera durumu
    ... --env YOL/.env --opening KIMLIK --model gemini-3.8-flash --spoken --no-roll

Sunucunun gerçek uçlarını kullanır (``POST /table``, ``rules/check``, ``rules/strike``...), yani oyuncunun
ekranında ne olacaksa onu gösterir: DM yanıtı, zar notu, zarın sonucu ve arkadan gelen anlatım. Her hamlenin
süresi, model çağrısı ve ret nedeni de yazılır; ham kayıt OYUN/oyun.jsonl içindedir.

ELLE çalıştırılır: ücretsiz bulut kotası harcar (hamle başına bir ila üç çağrı). OYUN klasörü geçicidir,
gerçek oyun verisine dokunmaz. Anahtar değerini yazdırmaz. Anahtar yoksa çıkış kodu 2.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = {"origin": "http://localhost"}
#: Bir sözün ardından en çok bu kadar zar atılır (sonsuz döngüye karşı).
MAX_ROLLS = 6


def load_env(path: Path) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return
    for line in lines:
        name, sep, value = line.strip().partition("=")
        name, value = name.strip(), value.strip().strip('"').strip("'")
        if sep and value and name.replace("_", "").isalnum():
            os.environ.setdefault(name, value)


class Table:
    """Bir klasörde yaşayan masa; her komut aynı masaya kaldığı yerden döner."""

    def __init__(self, folder: Path, chat, model="chain", out=print, sleep=time.sleep, metrics=None):
        from fastapi.testclient import TestClient
        from ollama_dm import make_dm

        from game_store import GameStore
        from room_app import create_app

        self.folder, self.out, self.sleep, self.calls = folder, out, sleep, []
        self.metrics = [] if metrics is None else metrics  # sağlayıcı kaydı: hangi model yazdı, hangisi neden atlandı
        folder.mkdir(parents=True, exist_ok=True)
        self.memo_path = folder / "masa.json"
        self.memo = json.loads(self.memo_path.read_text(encoding="utf-8")) if self.memo_path.exists() else {}

        def watched(payload):
            started = time.perf_counter()
            call = {"raw": None}
            self.calls.append(call)
            try:
                answer = chat(payload)
                call["raw"] = answer["message"]["content"]
                return answer
            except Exception as error:
                call["error"] = f"{type(error).__name__}: {error}"[:200]
                raise
            finally:
                call["seconds"] = round(time.perf_counter() - started, 2)
                call["prompt_chars"] = sum(len(message["content"]) for message in payload["messages"])

        app = create_app(
            GameStore(folder / "oyun.sqlite"), {"onur": "live-a", "guest": "live-b"}, decide=make_dm(model, watched)
        )
        self.client = TestClient(app, base_url="http://localhost", headers=ORIGIN, follow_redirects=False)
        for name, value in self.memo.get("cookies", {}).items():
            self.client.cookies.set(name, value)
        if self.memo.get("seat"):
            self.client.headers["x-vaelthar-seat"] = self.memo["seat"]

    def _save(self):
        self.memo["cookies"] = {cookie.name: cookie.value for cookie in self.client.cookies.jar}
        self.memo_path.write_text(json.dumps(self.memo, ensure_ascii=False), encoding="utf-8")

    def start(self, character=None):
        # Tek koltuk isteyen masa yeni sürümde var; eskisi en az iki koltuk açar.
        for seats in ("1", "2"):
            where = self.client.post("/?menu=start", data={"seats": seats}).headers["location"]
            if where.startswith("/?play=1"):
                break
        room = self.client.get("/api/state").json()["local_room"]
        self.memo = {"seat": f"{room['id']}/{room['seat']}", "seen": 0, "turn": 0}
        self.client.headers["x-vaelthar-seat"] = self.memo["seat"]
        if character:
            where = self.client.post("/", data=character).headers["location"]
            if "character=saved" not in where:
                raise SystemExit("Karakter kaydedilmedi: " + where)
        self.client.post("/api/lobby/ready", json={"ready": True}).raise_for_status()
        self.client.post("/api/lobby/start", json={}).raise_for_status()
        self.show_new()
        self._save()

    def scene(self):
        view = self.client.get("/api/state").json()
        return next(item for item in view["scenes"] if item["id"] == "alley")

    def show_new(self):
        """Son bakıştan beri masaya düşen DM satırlarını yazar."""
        scene, fresh = self.scene(), []
        for message in sorted(scene["messages"] + scene.get("ooc", []), key=lambda item: item["id"]):
            if message["id"] <= self.memo["seen"]:
                continue
            self.memo["seen"] = message["id"]
            if message["author"] == "dm":
                fresh.append(message["text"])
                mark = " (masa dışı)" if message.get("channel") == "table" else ""
                self.out(f"DM{mark}: {message['text']}")
        return fresh

    def _post(self, path, body):
        """İstek + olay kaydı: süre, model çağrıları, ret nedenleri."""
        from dm_audit import AUDIT_LISTENER

        events, self.calls[:], self.metrics[:] = [], [], []
        token = AUDIT_LISTENER.set(events.append)
        started = time.perf_counter()
        try:
            answer = self.client.post(path, json=body)
        finally:
            AUDIT_LISTENER.reset(token)
        seconds = time.perf_counter() - started
        try:
            data = answer.json()
        except ValueError:
            data = {}
        if answer.status_code >= 400:
            self.out(f"[HATA {answer.status_code}] {data.get('detail')}")
        lines = self.show_new()
        trouble = "; ".join(f"{e.get('stage')}:{e.get('reason') or ','.join(e.get('kinds', []))}" for e in events)
        links = [{key: value for key, value in item.items() if key != "raw_reply"} for item in self.metrics]
        wrote = ", ".join(
            f"{item.get('model')} {'yazdı' if 'raw_reply' in item else 'atlandı ' + str(item.get('status') or 'zaman aşımı')}"
            for item in self.metrics
            if "raw_reply" in item or item.get("chain_fallback")
        )
        notes = "".join(f"; {note}" for note in (trouble, wrote) if note)
        self.out(f"   ({seconds:.1f} sn, {len(self.calls)} çağrı{notes})")
        with (self.folder / "oyun.jsonl").open("a", encoding="utf-8") as log:
            row = {"path": path, "body": body, "status": answer.status_code, "seconds": round(seconds, 2)}
            row |= {"answer": data, "dm": lines, "events": events, "calls": self.calls, "links": links}
            log.write(json.dumps(row, ensure_ascii=False) + "\n")
        self._save()
        return answer.status_code, data

    def say(self, text, *, spoken=False, roll=True, outside=False):
        self.memo["turn"] += 1
        self.out(f"\nOYUNCU: {text}")
        body = {"request_key": f"live-{self.memo['turn']}", "text": text, "spoken": spoken}
        if outside:
            body["channel"] = "table"
        for wait in (3, 5, 0):  # 503: oyunun ekranı aynı hamleyi kendiliğinden yeniden yollar
            status, data = self._post("/api/scenes/alley/table", body)
            if status != 503 or not wait:
                break
            self.sleep(wait)
        for key in ("roll_note", "dm_note", "message"):
            if status < 400 and data.get(key):
                self.out(f"[ekran] {data[key]}")
        if roll:
            self.roll()

    def roll(self):
        """Oyuncunun önünde bekleyen zarları atar; savaşta yalnız ilan edilen saldırıyı oynar."""
        for _ in range(MAX_ROLLS):
            scene = self.scene()
            rules, key = scene.get("rules") or {}, f"roll-{self.memo['turn']}-{self.memo['seen']}-{time.time_ns()}"
            action = (scene.get("adventure") or {}).get("check_action")
            if action:
                self.out("[zar] riskli hamle")
                _, data = self._post("/api/scenes/alley/adventure-check", {"request_key": key, "action_id": action})
            elif rules.get("strike"):
                self.out("[zar] saldırı")
                _, data = self._post("/api/scenes/alley/rules/strike", {"request_key": key})
            elif rules.get("check"):
                self.out(f"[zar] {rules.get('check_label')}")
                _, data = self._post("/api/scenes/alley/rules/check", {"request_key": key})
            elif scene.get("can_attack"):
                self.out("[zar] tek saldırı")
                _, data = self._post("/api/scenes/alley/attack", {"request_key": key})
            else:
                return
            self.out(f"[sonuç] {json.dumps(data, ensure_ascii=False)[:400]}")

    def recap(self):
        """Saatler sonra dönülmüş gibi: özet hakkı açılır ve masa yeniden yüklenir."""
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(self.folder / "oyun.sqlite")) as db, db:
            db.execute("UPDATE session_recaps SET seen=0")
        self.scene()
        if not self.show_new():
            self.out("[özet çıkmadı]")
        self._save()

    def state(self):
        scene = self.scene()
        rules = scene.get("rules") or {}
        keep = ("combat", "round", "turn", "foe_name", "strike", "check", "check_label", "party")
        view = {"adventure": scene.get("adventure"), "goods": scene.get("goods")}
        view |= {key: rules.get(key) for key in keep if key in rules}
        self.out(json.dumps(view, ensure_ascii=False, indent=1))


def play_script(table, lines, *, pause=0.0, spoken=False, roll=True, sleep=time.sleep):
    """``//`` ile başlayan satır masa dışı, ``#`` ile başlayan satır yorumdur."""
    lines = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    for index, line in enumerate(lines):
        if index and pause:
            sleep(pause)
        table.say(line.removeprefix("//").strip(), spoken=spoken, roll=roll, outside=line.startswith("//"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("start", "say", "script", "roll", "state", "recap"))
    parser.add_argument("text", nargs="?", help="say: oyuncunun sözü; script: dosya yolu")
    parser.add_argument("--dir", type=Path, required=True, help="Bu oyunun geçici klasörü")
    parser.add_argument("--env", type=Path, action="append", default=[])
    parser.add_argument("--opening", help="Belirli bir açılış (OPENINGS.json kimliği)")
    parser.add_argument("--model", help="Yalnız bu Gemini modeli; verilmezse oyunun kendi zinciri")
    parser.add_argument("--character", type=Path, help="start: karakter formu (JSON)")
    parser.add_argument("--spoken", action="store_true", help="Söz mikrofondan gelmiş gibi")
    parser.add_argument("--no-roll", action="store_true", help="Bekleyen zarı atma")
    parser.add_argument("--pause", type=float, default=6.0)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT / "PROJECT"))
    for path in (*args.env, ROOT / "PROJECT" / ".env"):
        load_env(path)
    if args.opening:
        os.environ["VAELTHAR_OPENING"] = args.opening
    from cloud_dm import chain_plan, cloud_chat

    if not chain_plan():
        print("OYNANAMADI: ücretsiz DM anahtarı yok.", file=sys.stderr)
        return 2
    metrics = []
    if args.model:
        model, chat = cloud_chat("gemini", metrics, gemini_model=args.model)
    else:
        model, chat = cloud_chat("chain", metrics)
    table = Table(args.dir, chat, model, metrics=metrics)
    if args.command == "start":
        table.start(json.loads(args.character.read_text(encoding="utf-8")) if args.character else None)
    elif args.command == "say":
        table.say(args.text, spoken=args.spoken, roll=not args.no_roll)
    elif args.command == "script":
        lines = Path(args.text).read_text(encoding="utf-8").splitlines()
        play_script(table, lines, pause=args.pause, spoken=args.spoken, roll=not args.no_roll)
    elif args.command == "roll":
        table.roll()
    elif args.command == "recap":
        table.recap()
    else:
        table.state()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
