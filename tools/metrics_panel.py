"""Metrik paneli: gecikme (p50/p95), yedeğe düşme, denetim reddi, tekrar ve hata oranları.

Yalnız DM / sunucu sahibi içindir: çıktı yerel bir HTML dosyasıdır
(``PLAYTEST_LOGS/metrics/metrics.html``, commit edilmez); sunucu bu sayfayı yayınlamaz.
Rapora oyuncu metni, DM metni, secret veya anahtar girmez; yalnız sayılar, sağlayıcı/model
adları ve hata türleri yer alır.

Kaynaklar (``PLAYTEST_LOGS/``):
  * ``dm_turns.jsonl``  : DM turu başına süre, ilk metin süresi, sağlayıcı, yedek, denetim, hata.
  * ``events.jsonl``    : rehearsal_launcher olayları: komut (söz alma isteği), TTS hazır
                          (narration .wav), DM tamamlanma (masa isteği), STT ve söz kesme.

Eşikler (kırmızı = aşıldı): komut p95 < 500 ms, DM tamamlanma p95 < 8 s (plan eşikleri);
diğerleri bu dosyada karar verilmiş varsayılanlardır, ``THRESHOLDS`` içinde değişir.

    python -B tools/metrics_panel.py                 # HTML üretir, özeti yazar
    python -B tools/metrics_panel.py --json          # makine okur çıktı
    python -B tools/metrics_panel.py --strict        # kırmızı eşik varsa çıkış kodu 1
    python -B tools/metrics_panel.py --since 2026-12-20 --session ID
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))
sys.path.insert(0, str(ROOT / "tools"))

import voice_latency_report as vlr  # noqa: E402
from dm_turn_log import DEFAULT_PATH as TURNS_PATH  # noqa: E402
from dm_turn_log import read_rows

LOG_DIR = ROOT / "PLAYTEST_LOGS"
EVENTS_PATH = LOG_DIR / "events.jsonl"
OUT_PATH = LOG_DIR / "metrics" / "metrics.html"

#: Ses olayında mic-final / speech-end ile stt-final arası en çok bu kadar kabul edilir.
STT_WINDOW_MS = 20_000

#: (anahtar, etiket, birim, eşik, kaynak notu). Gecikmeler p95 ile, oranlar yüzde ile kıyaslanır.
THRESHOLDS = {
    "command_ms": 500,  # plan: komut p95 < 500 ms
    "dm_total_ms": 8000,  # plan: DM tamamlanma p95 < 8 s
    "dm_first_text_ms": 3000,
    "tts_ready_ms": 3000,
    "stt_ms": 2500,
    "interrupt_ms": 300,  # uzaktan söz kesme (voice_latency_report ile aynı hedef)
    "fallback_rate": 25.0,
    "audit_reject_rate": 15.0,
    "repeat_rate": 10.0,
    "error_rate": 5.0,
}

LATENCY_LABELS = [
    ("command_ms", "Komut (söz alma isteği)"),
    ("dm_first_text_ms", "İlk DM metni (sağlayıcı)"),
    ("dm_total_ms", "DM tamamlanma"),
    ("tts_ready_ms", "TTS hazır (ses dosyası)"),
    ("stt_ms", "STT (konuşma sonu → metin)"),
    ("interrupt_ms", "Söz kesme (uzak koltuk durdurma)"),
]
RATE_LABELS = [
    ("fallback_rate", "Sağlayıcı yedeğe / şablona düşme"),
    ("audit_reject_rate", "dm_audit red oranı"),
    ("repeat_rate", "Tekrar oranı"),
    ("error_rate", "Hata oranı"),
]


def percentile(values, p: float):
    """En yakın sıra (nearest-rank) yüzdelik; boş listede None."""
    ordered = sorted(v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not ordered:
        return None
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def latency_stat(values, key: str) -> dict:
    values = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    p95 = percentile(values, 95)
    limit = THRESHOLDS[key]
    return {
        "n": len(values),
        "p50": _r(percentile(values, 50)),
        "p95": _r(p95),
        "max": _r(max(values)) if values else None,
        "threshold": limit,
        "status": "veri yok" if p95 is None else ("kırmızı" if p95 >= limit else "yeşil"),
    }


def rate_stat(count: int, total: int, key: str) -> dict:
    limit = THRESHOLDS[key]
    if not total:
        return {"count": 0, "total": 0, "percent": None, "threshold": limit, "status": "veri yok"}
    percent = round(100 * count / total, 1)
    return {
        "count": count,
        "total": total,
        "percent": percent,
        "threshold": limit,
        "status": "kırmızı" if percent > limit else "yeşil",
    }


def _r(value):
    return None if value is None else round(value, 1)


def stt_latencies(rows: list[dict]) -> list[float]:
    """Konuşma bitişi (speech-end / mic-final) ile aynı koltuğun ilk stt-final olayı arası ms."""
    browser = sorted((r for r in rows if r.get("layer") == "browser" and vlr.at(r) is not None), key=vlr.at)
    values = []
    for final in (r for r in browser if r.get("name") == "stt-final"):
        ends = [
            r
            for r in browser
            if r.get("seat") == final.get("seat")
            and r.get("name") in {"speech-end", "mic-final"}
            and 0 <= vlr.at(final) - vlr.at(r) <= STT_WINDOW_MS
        ]
        if ends:
            values.append(vlr.at(final) - max(vlr.at(r) for r in ends))
    return values


def event_metrics(rows: list[dict]) -> dict:
    server = [r for r in rows if r.get("layer") == "server" and isinstance(r.get("elapsed_ms"), (int, float))]
    command = [
        r["elapsed_ms"]
        for r in server
        if r.get("method") == "POST" and r.get("path", "").endswith("/voice-floor") and r.get("status") == 200
    ]
    tts = [r["elapsed_ms"] for r in server if vlr.NARRATION.search(r.get("path", "")) and r.get("status") == 200]
    table = [
        r["elapsed_ms"]
        for r in server
        if r.get("method") == "POST" and r.get("path", "").endswith("/table") and r.get("status") == 200
    ]
    remote = [item["ms"] for floor in vlr.interrupts(rows) for item in floor["remote"]]
    first_audio = [item["ms"] for turn in vlr.first_audio(rows) for item in turn["listeners"]]
    return {
        "command_ms": command,
        "tts_ready_ms": tts,
        "table_ms": table,
        "interrupt_ms": remote,
        "stt_ms": stt_latencies(rows),
        "first_audio_ms": first_audio,
        "failed_narration": sum(
            1
            for r in rows
            if r.get("layer") == "server" and vlr.NARRATION.search(r.get("path", "")) and r.get("status") != 200
        ),
        "ws_reconnects": sum(r.get("name") == "ws-reconnect" for r in rows),
    }


def compute(turn_rows: list[dict], event_rows: list[dict]) -> dict:
    """Satırlardan panel verisi. Saf fonksiyon: dosyaya dokunmaz."""
    total = len(turn_rows)
    durations = [r.get("duration_ms") for r in turn_rows if r.get("outcome") != "error" or r.get("duration_ms")]
    first_text = [r.get("first_text_ms") for r in turn_rows]
    fallbacks = sum(
        1 for r in turn_rows if r.get("outcome") == "fallback" or r.get("chain_fallback") or r.get("skipped")
    )
    audit_rejects = sum(
        1 for r in turn_rows if (r.get("audit") or {}).get("retried") or (r.get("audit") or {}).get("fallback")
    )
    repeats = sum(1 for r in turn_rows if r.get("repeated"))
    errors = sum(1 for r in turn_rows if r.get("outcome") == "error" or r.get("error"))
    ev = event_metrics(event_rows)
    # DM tamamlanma: sunucu DM turu süresi; kayıt yoksa masa isteği süresi (sağlayıcı + işleme).
    dm_total = durations if durations else ev["table_ms"]
    providers: dict[str, int] = {}
    error_kinds: dict[str, int] = {}
    audit_kinds: dict[str, int] = {}
    for r in turn_rows:
        name = f"{r.get('provider') or r.get('configured', '?')}:{r.get('model') or '-'}"
        providers[name] = providers.get(name, 0) + 1
        if r.get("error"):
            label = str(r["error"]) + (f"({r['error_status']})" if r.get("error_status") is not None else "")
            error_kinds[label] = error_kinds.get(label, 0) + 1
        for kind in (r.get("audit") or {}).get("kinds", ()):
            audit_kinds[kind] = audit_kinds.get(kind, 0) + 1
    latencies = {
        "command_ms": latency_stat(ev["command_ms"], "command_ms"),
        "dm_first_text_ms": latency_stat(first_text, "dm_first_text_ms"),
        "dm_total_ms": latency_stat(dm_total, "dm_total_ms"),
        "tts_ready_ms": latency_stat(ev["tts_ready_ms"], "tts_ready_ms"),
        "stt_ms": latency_stat(ev["stt_ms"], "stt_ms"),
        "interrupt_ms": latency_stat(ev["interrupt_ms"], "interrupt_ms"),
    }
    rates = {
        "fallback_rate": rate_stat(fallbacks, total, "fallback_rate"),
        "audit_reject_rate": rate_stat(audit_rejects, total, "audit_reject_rate"),
        "repeat_rate": rate_stat(repeats, total, "repeat_rate"),
        "error_rate": rate_stat(errors, total, "error_rate"),
    }
    red = [k for k, v in {**latencies, **rates}.items() if v["status"] == "kırmızı"]
    return {
        "turns": total,
        "events": len(event_rows),
        "latencies": latencies,
        "rates": rates,
        "first_audio_p95_ms": _r(percentile(ev["first_audio_ms"], 95)),
        "providers": dict(sorted(providers.items())),
        "errors": dict(sorted(error_kinds.items())),
        "audit_kinds": dict(sorted(audit_kinds.items())),
        "failed_narration": ev["failed_narration"],
        "ws_reconnects": ev["ws_reconnects"],
        "paid_usage_turns": sum(1 for r in turn_rows if r.get("paid_usage")),
        "red": red,
        "has_data": bool(total or event_rows),
    }


def load(turns_path: Path, events_path: Path, *, session: str | None = None, since: str | None = None):
    turn_rows = read_rows(turns_path, session=None, since=since) if turns_path.is_file() else []
    event_rows: list[dict] = []
    if events_path.is_file():
        rows = vlr.load(events_path)
        if session or any(r.get("layer") == "session" for r in rows):
            picked_session, event_rows = vlr.pick_session(rows, session)
            if picked_session and not session:
                # DM turu kaydı oturum kimliğini farklı biçimde tutar; yalnız olaylar en yeni oturumdan gelir.
                pass
        else:
            event_rows = [r for r in rows if r.get("layer") != "session"]
    return turn_rows, event_rows


# --------------------------------------------------------------------------- çıktı
def _fmt(value, unit="") -> str:
    return "—" if value is None else f"{value:g}{unit}"


def render_text(data: dict) -> str:
    lines = [f"Vaelthar metrik paneli · DM turu {data['turns']} · olay {data['events']}"]
    for key, label in LATENCY_LABELS:
        s = data["latencies"][key]
        lines.append(
            f"  {label}: n={s['n']} p50={_fmt(s['p50'])} p95={_fmt(s['p95'])} ms (eşik {s['threshold']}) [{s['status']}]"
        )
    for key, label in RATE_LABELS:
        s = data["rates"][key]
        lines.append(
            f"  {label}: {_fmt(s['percent'], '%')} ({s['count']}/{s['total']}) (eşik %{s['threshold']:g}) [{s['status']}]"
        )
    lines.append("KIRMIZI: " + (", ".join(data["red"]) if data["red"] else "yok"))
    return "\n".join(lines)


CSS = """body{background:#14110F;color:#E9E1D2;font:15px/1.5 system-ui,sans-serif;margin:0;padding:28px 36px}
h1{font:600 24px Georgia,serif;color:#D9A441;margin:0 0 4px}h2{font:600 16px Georgia,serif;color:#D9A441;margin:28px 0 8px}
.sub{color:#9c927f;margin-bottom:18px}table{border-collapse:collapse;width:100%;max-width:980px}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid #2c2620}th{color:#9c927f;font-weight:500;font-size:13px}
td.n{text-align:right;font-variant-numeric:tabular-nums}.bar{height:8px;background:#2c2620;border-radius:4px;min-width:120px}
.bar i{display:block;height:8px;border-radius:4px}.yesil i{background:#6fae6b}.kirmizi i{background:#d4553f}
.pill{padding:2px 10px;border-radius:10px;font-size:12px}.pill.yesil{background:#25361f;color:#9fd69a}
.pill.kirmizi{background:#4a1f18;color:#ff9c88}.pill.yok{background:#2c2620;color:#9c927f}
.note{color:#9c927f;font-size:13px;max-width:980px;margin-top:22px}"""


def _slug(status: str) -> str:
    return {"yeşil": "yesil", "kırmızı": "kirmizi"}.get(status, "yok")


def _bar(value, limit, status) -> str:
    if value is None:
        return ""
    width = min(100, round(100 * value / (limit * 1.5)))
    return f'<div class="bar {_slug(status)}"><i style="width:{width}%"></i></div>'


def render_html(data: dict, generated: str) -> str:
    e = html.escape
    rows = []
    for key, label in LATENCY_LABELS:
        s = data["latencies"][key]
        rows.append(
            f"<tr><td>{e(label)}</td><td class=n>{s['n']}</td><td class=n>{_fmt(s['p50'])}</td>"
            f"<td class=n><b>{_fmt(s['p95'])}</b></td><td class=n>{_fmt(s['max'])}</td><td class=n>&lt; {s['threshold']}</td>"
            f"<td>{_bar(s['p95'], s['threshold'], s['status'])}</td>"
            f"<td><span class='pill {_slug(s['status'])}'>{e(s['status'])}</span></td></tr>"
        )
    rate_rows = []
    for key, label in RATE_LABELS:
        s = data["rates"][key]
        rate_rows.append(
            f"<tr><td>{e(label)}</td><td class=n>{s['count']}/{s['total']}</td>"
            f"<td class=n><b>{_fmt(s['percent'], '%')}</b></td><td class=n>≤ %{s['threshold']:g}</td>"
            f"<td>{_bar(s['percent'], s['threshold'], s['status'])}</td>"
            f"<td><span class='pill {_slug(s['status'])}'>{e(s['status'])}</span></td></tr>"
        )
    providers = (
        "".join(f"<tr><td>{e(k)}</td><td class=n>{v}</td></tr>" for k, v in data["providers"].items())
        or "<tr><td colspan=2>kayıt yok</td></tr>"
    )
    errors = (
        "".join(f"<tr><td>{e(k)}</td><td class=n>{v}</td></tr>" for k, v in data["errors"].items())
        or "<tr><td colspan=2>yok</td></tr>"
    )
    verdict = (
        ("<span class='pill kirmizi'>KIRMIZI: " + e(", ".join(data["red"])) + "</span>")
        if data["red"]
        else (
            "<span class='pill yesil'>eşik aşımı yok</span>"
            if data["has_data"]
            else "<span class='pill yok'>veri yok</span>"
        )
    )
    return f"""<!doctype html><html lang="tr"><meta charset="utf-8"><title>Vaelthar · metrik paneli</title>
<style>{CSS}</style><body>
<h1>Metrik paneli</h1>
<div class="sub">Yalnız DM / sunucu sahibi · {e(generated)} · {data['turns']} DM turu · {data['events']} olay · {verdict}</div>
<h2>Gecikme (ms)</h2>
<table><tr><th>Ölçüm</th><th>n</th><th>p50</th><th>p95</th><th>en uzun</th><th>eşik (p95)</th><th></th><th>durum</th></tr>{''.join(rows)}</table>
<h2>Oranlar</h2>
<table><tr><th>Ölçüm</th><th>sayı</th><th>oran</th><th>eşik</th><th></th><th>durum</th></tr>{''.join(rate_rows)}</table>
<h2>Sağlayıcı / model dağılımı</h2><table><tr><th>sağlayıcı:model</th><th>tur</th></tr>{providers}</table>
<h2>Hata türleri</h2><table><tr><th>tür</th><th>sayı</th></tr>{errors}</table>
<p class="note">Başarısız ses isteği: {data['failed_narration']} · WS yeniden bağlanma: {data['ws_reconnects']} ·
ücret bildiren tur: {data['paid_usage_turns']}. İlk duyulabilir ses p95: {_fmt(data['first_audio_p95_ms'], ' ms')}.
Plan eşikleri: komut p95 &lt; 500 ms, DM tamamlanma p95 &lt; 8 s. Diğer eşikler varsayılandır (tools/metrics_panel.py).
Rapor oyuncu/DM metni, secret veya anahtar içermez. "playing" tarayıcı oynatma anıdır; hoparlör gecikmesi dahil değildir.</p>
</body></html>"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--turns", type=Path, default=TURNS_PATH)
    ap.add_argument("--events", type=Path, default=EVENTS_PATH)
    ap.add_argument("--session", help="events.jsonl oturum kimliği (varsayılan: en yeni prova)")
    ap.add_argument("--since", help="DM turları için ISO tarih (UTC)")
    ap.add_argument("--out", type=Path, default=OUT_PATH)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="Kırmızı eşik varsa çıkış kodu 1")
    args = ap.parse_args(argv)
    turn_rows, event_rows = load(args.turns, args.events, session=args.session, since=args.since)
    data = compute(turn_rows, event_rows)
    from datetime import datetime

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(render_html(data, generated), encoding="utf-8")
        print(render_text(data))
        print("Rapor:", args.out)
    if not data["has_data"]:
        print(
            "Uyarı: kayıt yok (PLAYTEST_LOGS/dm_turns.jsonl, events.jsonl). Bir prova oynayınca dolar.", file=sys.stderr
        )
    return 1 if args.strict and data["red"] else 0


if __name__ == "__main__":
    sys.exit(main())
