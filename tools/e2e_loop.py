"""Faz 2: kendi kendini değerlendirip düzeltme döngüsünün güvenlik kuralları ve puan geçmişi.

Bu betik DÜZELTMEYİ yapmaz; Claude her turda küçük bir düzeltme PR'ı açar. Betik her turdan
önce/sonra hızlı modu koşar, nesnel puanı geçmişe yazar ve "devam / dur" kararını KODLA verir,
böylece döngü kendini şişiremez. Kurallar: docs/E2E-OYUN-TESTI.md (Faz 2).

    python tools/e2e_loop.py start                    # yeni döngü: taban puanı yaz, tur sayacı 0
    python tools/e2e_loop.py round --label "390px çakışma"   # düzeltmeden sonra: koş, karşılaştır, karar ver
    python tools/e2e_loop.py status

Çıkış kodu: 0 devam, 3 gerileme (tur geri alınır), 4 tur sınırı, 5 hedefe ulaşıldı, 6 iyileşme yok,
2 koşu/kullanım hatası. Geçmiş: PLAYTEST_LOGS/e2e/loop-history.json (commit edilmez).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "PLAYTEST_LOGS" / "e2e" / "loop-history.json"

MAX_TURNS = 5  # bir döngüde en çok 5 düzeltme turu
REGRESSION_POINTS = 3  # herhangi kategori bundan fazla düşerse gerileme
TARGET_SCORE = 90  # her kategori en az bu; üstüne FAIL ve uyarı sıfır
NO_PROGRESS_ROUNDS = 2  # üst üste bu kadar tur iyileşmezse dur

CONTINUE, REGRESSION, TURN_LIMIT, TARGET, STALLED = "devam", "gerileme", "tur-sınırı", "hedef", "iyileşme-yok"
EXIT = {CONTINUE: 0, REGRESSION: 3, TURN_LIMIT: 4, TARGET: 5, STALLED: 6}


def summarize(report: dict) -> dict:
    """report.json'dan karşılaştırılabilir özet: kategori puanları, kaldı/uyarı sayıları."""
    steps = report["adımlar"]
    cats = {row["kategori"]: row["puan"] for row in report["puan_kartı"] if row["puan"] is not None}
    return {
        "kategoriler": cats,
        "ortalama": round(sum(cats.values()) / len(cats), 1) if cats else 0.0,
        "kaldı": sum(1 for s in steps if s["durum"] == "kaldı"),
        "uyarı": sum(1 for s in steps if s["durum"] == "uyarı"),
        "ölçülemedi": sum(1 for s in steps if s["durum"] == "ölçülemedi"),
        "tamamlandı": bool(report.get("tamamlandı")),
    }


def better(new: dict, old: dict) -> bool:
    """Sıra: önce daha az kaldı, sonra daha az uyarı, sonra daha yüksek ortalama."""
    return (new["kaldı"], new["uyarı"], -new["ortalama"]) < (old["kaldı"], old["uyarı"], -old["ortalama"])


def decide(rounds: list[dict], new: dict) -> tuple[str, str]:
    """rounds[0] taban, sonrakiler kabul edilmiş turlar. Dönüş: (karar, gerekçe). Saf fonksiyon."""
    if not new["tamamlandı"]:
        return REGRESSION, "koşu tamamlanmadı: ölçüm geçersiz, tur kabul edilmez"
    last = rounds[-1]["özet"]
    dropped = [
        f"{c} {last['kategoriler'][c]}→{p}"
        for c, p in new["kategoriler"].items()
        if c in last["kategoriler"] and last["kategoriler"][c] - p > REGRESSION_POINTS
    ]
    if dropped:
        return REGRESSION, "kategori düştü: " + ", ".join(dropped)
    if new["kaldı"] > last["kaldı"]:
        return REGRESSION, f"kaldı sayısı arttı ({last['kaldı']}→{new['kaldı']})"
    turns = len(rounds) - 1 + 1  # bu tur dahil
    if (
        new["kaldı"] == 0
        and new["uyarı"] == 0
        and new["kategoriler"]
        and all(p >= TARGET_SCORE for p in new["kategoriler"].values())
    ):
        return TARGET, f"tüm kategoriler ≥ {TARGET_SCORE}, kaldı/uyarı yok: kullanıcıya 'oynayıp bak' çağrısı"
    if turns >= MAX_TURNS:
        return TURN_LIMIT, f"{MAX_TURNS} tur doldu"
    history = [r["özet"] for r in rounds] + [new]
    recent = history[-(NO_PROGRESS_ROUNDS + 1) :]
    if len(recent) == NO_PROGRESS_ROUNDS + 1 and all(
        not better(recent[i + 1], recent[i]) for i in range(NO_PROGRESS_ROUNDS)
    ):
        return STALLED, f"{NO_PROGRESS_ROUNDS} tur üst üste iyileşme yok"
    return CONTINUE, "gerileme yok; sıradaki küçük düzeltmeye geç"


def run_e2e() -> dict:
    out = ROOT / "PLAYTEST_LOGS" / "e2e" / datetime.now().strftime("%Y%m%d-%H%M%S-loop")
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "e2e_play.py"), "--out", str(out)], cwd=ROOT)
    report = out / "report.json"
    if not report.is_file():
        raise SystemExit(f"koşu rapor üretmedi (çıkış {proc.returncode})")
    data = json.loads(report.read_text(encoding="utf-8"))
    return {
        "özet": summarize(data),
        "rapor": str(out / "report.html"),
        "sürüm": data["sürüm"].get("commit"),
        "dal": data["sürüm"].get("dal"),
    }


def load() -> dict:
    return json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.is_file() else {"rounds": []}


def save(data: dict):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["start", "round", "status"])
    ap.add_argument("--label", default="", help="Turda ne düzeltildi (kısa)")
    args = ap.parse_args(argv)
    data = load()
    if args.command == "status":
        for i, r in enumerate(data["rounds"]):
            s = r["özet"]
            print(
                f"tur {i}: {r.get('etiket') or 'taban'} · ort {s['ortalama']} · kaldı {s['kaldı']} · uyarı {s['uyarı']} · {r.get('karar', '-')}"
            )
        return 0
    result = run_e2e()
    if args.command == "start":
        data = {"rounds": [{**result, "etiket": "taban", "karar": CONTINUE}]}
        save(data)
        print("Taban kaydedildi:", result["özet"])
        return 0
    if not data["rounds"]:
        print("Önce: python tools/e2e_loop.py start")
        return 2
    verdict, why = decide(data["rounds"], result["özet"])
    print(f"KARAR: {verdict} — {why}")
    if verdict == REGRESSION:
        print("Bu tur KABUL EDİLMEZ: değişikliği geri al, döngüyü durdur, raporla.")
    else:
        data["rounds"].append({**result, "etiket": args.label, "karar": verdict})
        save(data)
    return EXIT[verdict]


if __name__ == "__main__":
    sys.exit(main())
