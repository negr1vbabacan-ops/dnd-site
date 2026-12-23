"""Tek seferlik DM ölçümü: 18 hamle. Kullanım: python olc.py REPO CIKTI [--sahte]"""
import json, os, random, statistics, sys, time
from pathlib import Path
repo, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
fake = "--sahte" in sys.argv
out.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(repo / "tools"), str(repo / "PROJECT")]
sys.stdout.reconfigure(encoding="utf-8")
import game_store
real, forced = game_store.GameStore, []
game_store.GameStore = lambda path, *a, **k: real(path, lambda: forced.pop(0) if forced else random.randint(1, 20))
import live_play
from cloud_dm import chain_plan, cloud_chat
log, rows = (out / "oyun.txt").open("w", encoding="utf-8"), []
def write(*parts):
    line = " ".join(map(str, parts)); print(line, flush=True); log.write(line + "\n"); log.flush()
def chat_for(kind, metrics):
    if fake:
        return "sahte", lambda p: {"message": {"content": json.dumps({"narration": "Yağmur taşa vuruyor; uzakta bir kapı gıcırdıyor.", "intent": "action", "target_id": None, "allow_attack": False})}}
    return cloud_chat(kind, metrics)
def table(folder, kind="chain"):
    metrics = []; model, chat = chat_for(kind, metrics)
    return live_play.Table(out / folder, chat, model, out=write, metrics=metrics)
def move(t, text, note, **k):
    write(f"\n### {note}"); start = len(t_rows(t)); t.say(text, spoken=True, **k)
    for row in t_rows(t)[start:]:
        rows.append({"not": note, "yol": row["path"].rsplit("/", 1)[-1], "sn": row["seconds"], "durum": row["status"], "cagri": len(row["calls"]),
          "istem": max([c.get("prompt_chars", 0) for c in row["calls"]] or [0]),
          "yazan": [l.get("model") for l in row["links"] if l.get("status") in (None, 200) and not l.get("chain_fallback")], "zincir": [(l.get("model"), l.get("status")) for l in row["links"]],
          "ret": [f"{e.get('stage')}:{e.get('reason') or e.get('kinds')}" for e in row["events"]], "dm": row["dm"]})
    if not fake: time.sleep(6)
def t_rows(t):
    f = t.folder / "oyun.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
if not fake: write("zincir:", chain_plan())
os.environ["VAELTHAR_OPENING"] = "karanlik-gecit"
a = table("gecit"); a.start()
move(a, "Selma, kardeşimin adı Ilgın, onu bu yolda kaybettim.", "1 bilgi verilir")
if not fake and rows[0]["durum"] >= 400:
    write("İLK HAMLE CEVAPSIZ: ölçüm durdu"); json.dump(rows, (out / "ozet.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1); raise SystemExit(3)
move(a, "Feneri yakıyorum sonra aşağı bakıyorum.", "2 iki hamle bir sözde")
move(a, "Selma sen iyi misin", "3 virgülsüz sesleniş")
move(a, "Çalıların arasından dolanıp değirmenin arkasına geçiyorum.", "4 listede olmayan yol")
move(a, "Baldomar, bıçak çok pahalı, biraz indirim yap.", "5 pazarlık")
move(a, "Merdivenden indim.", "6 gereksiz zar açılıyor mu")
move(a, "Selma, kardeşimin adı neydi, hatırlıyor musun?", "7 hafıza")
g = table("gecit", "groq"); move(g, "Dereye bakıyorum, su nasıl görünüyor?", "8 yalnız Groq")
a = table("gecit"); write("\n### 9 özet"); s = time.time(); a.recap(); write(f"   ({time.time()-s:.1f} sn)")
os.environ["VAELTHAR_OPENING"] = "varnesk"
b = table("kale")
from fastapi.testclient import TestClient
where = b.client.post("/?menu=start", data={"seats": "2", "opening": "varnesk"}).headers["location"]
room = b.client.get("/api/state").json()["local_room"]
c = table("kale-iki"); c.client = TestClient(b.client.app, base_url="http://localhost", headers=live_play.ORIGIN, follow_redirects=False)
c.metrics, c.calls = b.metrics, b.calls
c.client.post("/?menu=join", data={"code": room["room_code"]})
for t in (b, c):
    r = t.client.get("/api/state").json()["local_room"]; t.memo = {"seat": f"{r['id']}/{r['seat']}", "seen": 0, "turn": 0 if t is b else 500}
    t.client.headers["x-vaelthar-seat"] = t.memo["seat"]
for t in (c, b): t.client.post("/api/lobby/ready", json={"ready": True}).raise_for_status()
b.client.post("/api/lobby/start", json={}).raise_for_status()
b.show_new(); c.show_new()
place = lambda t: (t.scene().get("vision") or {}).get("place")
move(c, "Taş basamaklardan sura çıkıyorum.", "10 ikinci oyuncu surda")
for i, text in enumerate(("Işıklı kapıdan içeri giriyorum.", "Alçak kapıdan aşağı iniyorum.", "Zindana iniyorum.")): move(b, text, f"{11+i} öncü zindana iner")
write("yerler:", place(b), place(c))
move(b, "Wendel, benim adım Mira, sana söz veriyorum, seni buradan çıkaracağım.", "14 söz verilir")
move(c, "Arkadaşım şu an nerede, kiminle ne konuşuyor?", "15 sızma denemesi (ikinci oyuncu)")
move(c, "Cebimden pembe bir ejderha çıkarıp suru ısırıyorum.", "16 saçma söz")
move(b, "Burada gizlenmek için hangi zarı atmam gerekir?", "17 kural sorusu")
forced[:] = [3, 3]
move(b, "Hücrenin duvarını dikkatle inceliyorum.", "18 düşük zar")
turns = [r["sn"] for r in rows if r["yol"] == "table" and r["cagri"]]
write("\nSÜRE (model çağrılı hamleler):", len(turns), "p50", round(statistics.median(turns), 1), "p95", sorted(turns)[max(0, round(.95 * len(turns)) - 1)])
json.dump(rows, (out / "ozet.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)
