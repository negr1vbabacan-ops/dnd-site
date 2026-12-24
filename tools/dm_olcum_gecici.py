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
import cloud_dm
from urllib.error import URLError
LIMIT, sent, real_opener = 10, [], cloud_dm.build_opener
class Counted:
    def __init__(self, *a): self.inner = real_opener(*a)
    def open(self, request, timeout=12):
        if len(sent) >= LIMIT: raise URLError("ölçüm sınırı")
        sent.append(request.host); return self.inner.open(request, timeout=timeout)
cloud_dm.build_opener = Counted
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
    if len(sent) >= LIMIT: write(f'\n### {note}: ATLANDI (istek sınırı)'); return
    write(f"\n### {note}"); start = len(t_rows(t)); t.say(text, spoken=True, **k)
    for row in t_rows(t)[start:]:
        rows.append({"not": note, "yol": row["path"].rsplit("/", 1)[-1], "sn": row["seconds"], "durum": row["status"], "cagri": len(row["calls"]),
          "istem": max([c.get("prompt_chars", 0) for c in row["calls"]] or [0]),
          "yazan": [l.get("model") for l in row["links"] if l.get("status") in (None, 200) and not l.get("chain_fallback")], "zincir": [(l.get("model"), l.get("status")) for l in row["links"]],
          "ret": [f"{e.get('stage')}:{e.get('reason') or e.get('kinds')}" for e in row["events"]], "dm": row["dm"]})
    for row in t_rows(t)[start:]:
        write("   ", row["path"].rsplit("/", 1)[-1], json.dumps([{k: round(v, 2) if isinstance(v, float) else v for k, v in l.items() if k in ("model", "first_text_seconds", "total_seconds", "elapsed_seconds", "http_status", "status", "hedge", "asked", "won", "chain_fallback")} for l in row["links"]], ensure_ascii=False))
    write("    istek toplamı:", len(sent), sent)
    if not fake: time.sleep(15)
def t_rows(t):
    f = t.folder / "oyun.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
if not fake: write("zincir:", chain_plan())
os.environ["VAELTHAR_OPENING"] = "karanlik-gecit"
a = table("gecit"); a.start()
move(a, "Selma, kardeşimin adı Ilgın, onu bu yolda kaybettim.", "1 bilgi verilir")
if not fake and rows[0]["durum"] >= 400:
    write("İLK HAMLE CEVAPSIZ: ölçüm durdu"); json.dump(rows, (out / "ozet.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1); raise SystemExit(3)
move(a, "Selma, bu yolda kimi kaybettiğimi sana söylemiştim, kimdi?", "2 hafıza, başka soruş")
forced[:] = [20, 20]
move(a, "Çalıların arasından haydudun arkasına sessizce sızıyorum, Stealth zarı atıyorum.", "3 başarılı Stealth")
forced.clear()
move(a, "Feneri yakıyorum sonra aşağı bakıyorum.", "4 fener")
move(a, "Selma sen iyi misin", "5 Selma")
move(a, "Dereye bakıyorum, su nasıl görünüyor?", "6 dere")
move(a, "Darius, ipi sen mi bağladın?", "7 Darius")
turns = [r["sn"] for r in rows if r["yol"] == "table" and r["cagri"]]
write("\nSÜRE (model çağrılı hamleler):", len(turns), "p50", round(statistics.median(turns), 1), "p95", sorted(turns)[max(0, round(.95 * len(turns)) - 1)])
json.dump(rows, (out / "ozet.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)
