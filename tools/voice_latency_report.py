"""Summarize a physical playtest event log into the two voice acceptance metrics.

The rehearsal launcher (``tools/rehearsal_launcher.py``) appends to one persistent log,
``PLAYTEST_LOGS/events.jsonl``. Every launch is one session: it opens with a
``session-start`` row, closes with ``session-end``, and every row carries the same
``session`` id. Between them there is one row per watched server request
(``layer="server"``, with ``scene``) and per browser probe event (``layer="browser"``).
Narration ids restart with each launch's fresh database, so a report always covers a
single session (the newest one unless ``--session`` is given).
Browser clocks are aligned to the server clock (``aligned_ms``), so both layers share one
timeline. This script reads that log and reports:

1. First audible DM voice: spoken player turn -> ``playing`` of the DM reply, per seat.
   Target ``<2000 ms`` (early tests may accept a stable ``3-5 s``).
2. Remote interrupt: a seat takes the voice floor -> another seat's narration pauses
   (``floor-pause``). Target ``<300 ms``.

Browser rows carry no ``scene``: if two scenes play at the same time, their matches can
mix. A two-device rehearsal uses one scene, so this does not affect it.

``playing`` is the browser's media start, not an acoustic microphone measurement; device
output buffering (usually tens of ms) is not included.

Usage::

    python -B tools/voice_latency_report.py                   # newest session in PLAYTEST_LOGS/events.jsonl
    python -B tools/voice_latency_report.py --list-sessions            # sessions in the log
    python -B tools/voice_latency_report.py --session ID      # one specific session
    python -B tools/voice_latency_report.py LOG --json        # another log, machine-readable output
"""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: rehearsal_launcher.LOG_DIR / LOG_NAME ile ayni yer (launcher import edilmeden).
LOG_PATH = ROOT / "PLAYTEST_LOGS" / "events.jsonl"
#: Oturum alani olmayan eski (events-*.jsonl) kayitlar tek oturum sayilir.
LEGACY_SESSION = "-"
FIRST_AUDIO_TARGET_MS = 2000
EARLY_FIRST_AUDIO_MS = 5000
INTERRUPT_TARGET_MS = 300
# A player's turn is matched to the DM reply that started playing within this window.
TURN_WINDOW_MS = 60_000
# A mic click / speech start this close before a floor request is treated as its trigger.
TRIGGER_WINDOW_MS = 5_000
NARRATION = re.compile(r"/narration/(\d+)\.wav$")


def load(path: Path) -> list[dict]:
    rows = []
    for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            print(f"Uyarı: {path.name}:{number} okunamadı, atlandı.", file=sys.stderr)
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def sessions(rows: list[dict]) -> list[dict]:
    """Kayittaki oturumlari ilk gorulme sirasiyla ozetler."""
    found = {}
    for row in rows:
        key = row.get("session", LEGACY_SESSION)
        info = found.setdefault(
            key, {"session": key, "mode": None, "origin": None, "started_ms": None, "ended": False, "events": 0}
        )
        if row.get("layer") == "session":
            if row.get("name") == "session-start":
                info.update(mode=row.get("mode"), origin=row.get("origin"), started_ms=row.get("wall_ms"))
            elif row.get("name") == "session-end":
                info["ended"] = True
        else:
            info["events"] += 1
    return list(found.values())


def pick_session(rows: list[dict], wanted: str | None = None) -> tuple[str | None, list[dict]]:
    """Istenen (yoksa en yeni) oturumun olcum satirlarini dondurur; oturum ayiraclari dahil edilmez.

    ``--check`` oturumlari varsayilan secimde atlanir; acikca istenirse raporlanir.
    """
    known = sessions(rows)
    if wanted is None:
        real = [info for info in known if info["mode"] != "check"]
        if not real:
            return None, []
        wanted = real[-1]["session"]
    elif not any(info["session"] == wanted for info in known):
        matches = [info["session"] for info in known if info["session"].startswith(wanted)]
        if len(matches) != 1:
            return None, []
        wanted = matches[0]
    picked = [r for r in rows if r.get("session", LEGACY_SESSION) == wanted and r.get("layer") != "session"]
    return wanted, picked


def at(row: dict) -> float | None:
    """Server-clock time of a row: request start for server rows, aligned time for browser rows."""
    if row.get("layer") == "server":
        return row.get("start_ms")
    return row.get("aligned_ms")


def first_audio(rows: list[dict]) -> list[dict]:
    server = [r for r in rows if r.get("layer") == "server"]
    browser = [r for r in rows if r.get("layer") == "browser" and at(r) is not None]
    turns = [
        r
        for r in server
        if r.get("method") == "POST"
        and r.get("path", "").endswith("/table")
        and r.get("status") == 200
        and isinstance(r.get("entry_id"), int)
    ]
    synth = {}
    for r in server:
        match = NARRATION.search(r.get("path", ""))
        if match and r.get("status") == 200 and r.get("part") in (None, 0):
            synth.setdefault(int(match.group(1)), r)
    results = []
    for turn in turns:
        start = turn["start_ms"]
        # The player's own end-of-speech mark, if the turn came from the mic.
        finals = [
            r
            for r in browser
            if r.get("seat") == turn.get("seat")
            and r.get("name") == "mic-final"
            and start - TRIGGER_WINDOW_MS <= at(r) <= start
        ]
        spoken_at = max((at(r) for r in finals), default=None)
        origin = spoken_at if spoken_at is not None else start
        plays = [
            r
            for r in browser
            if r.get("name") == "playing"
            and isinstance(r.get("id"), int)
            and r["id"] > turn["entry_id"]
            and origin <= at(r) <= origin + TURN_WINDOW_MS
        ]
        if not plays:
            results.append(
                {
                    "entry_id": turn["entry_id"],
                    "seat": turn.get("seat"),
                    "scene": turn.get("scene"),
                    "dm_id": None,
                    "from": "mic-final" if spoken_at is not None else "table-post",
                    "dm_ms": turn.get("elapsed_ms"),
                    "listeners": [],
                }
            )
            continue
        dm_id = min(r["id"] for r in plays)
        listeners = {}
        for r in plays:
            if r["id"] == dm_id and r.get("seat") not in listeners:
                listeners[r.get("seat")] = round(at(r) - origin)
        clip = synth.get(dm_id)
        results.append(
            {
                "entry_id": turn["entry_id"],
                "seat": turn.get("seat"),
                "scene": turn.get("scene"),
                "dm_id": dm_id,
                "from": "mic-final" if spoken_at is not None else "table-post",
                "dm_ms": round(turn["elapsed_ms"]) if turn.get("elapsed_ms") is not None else None,
                "synth_ms": round(clip["elapsed_ms"]) if clip and clip.get("elapsed_ms") is not None else None,
                "provider": clip.get("provider") if clip else None,
                "listeners": [{"seat": seat, "ms": ms} for seat, ms in sorted(listeners.items())],
            }
        )
    return results


def interrupts(rows: list[dict]) -> list[dict]:
    server = [r for r in rows if r.get("layer") == "server"]
    browser = [r for r in rows if r.get("layer") == "browser" and at(r) is not None]
    floors = sorted(
        (
            r
            for r in server
            if r.get("method") == "POST" and r.get("path", "").endswith("/voice-floor") and r.get("status") == 200
        ),
        key=at,
    )
    results = []
    for index, floor in enumerate(floors):
        start = floor["start_ms"]
        end = at(floors[index + 1]) if index + 1 < len(floors) else start + TRIGGER_WINDOW_MS
        triggers = [
            r
            for r in browser
            if r.get("seat") == floor.get("seat")
            and r.get("name") in {"mic-click", "speech-start"}
            and start - TRIGGER_WINDOW_MS <= at(r) <= start
        ]
        trigger = max((at(r) for r in triggers), default=None)
        remote, local = {}, None
        began = trigger if trigger is not None else start
        stop = min(end, start + TRIGGER_WINDOW_MS)
        for r in sorted(browser, key=at):
            if r.get("seat") != floor.get("seat") and r.get("name") == "floor-pause" and start <= at(r) <= stop:
                remote.setdefault(r.get("seat"), round(at(r) - start))
            # The speaking seat usually silences itself on mic start, before its floor request lands.
            if (
                r.get("seat") == floor.get("seat")
                and r.get("name") in {"pause-call", "paused"}
                and local is None
                and began <= at(r) <= stop
            ):
                local = round(at(r) - began)
        results.append(
            {
                "seat": floor.get("seat"),
                "scene": floor.get("scene"),
                "request_ms": round(floor["elapsed_ms"]) if floor.get("elapsed_ms") is not None else None,
                "trigger_to_request_ms": round(start - trigger) if trigger is not None else None,
                "local_pause_ms": local,
                "remote": [{"seat": seat, "ms": ms} for seat, ms in sorted(remote.items())],
            }
        )
    return results


def summary(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    p90 = ordered[min(len(ordered) - 1, round(0.9 * (len(ordered) - 1)))]
    return {
        "n": len(values),
        "min": min(values),
        "median": round(statistics.median(values)),
        "p90": p90,
        "max": max(values),
    }


def verdict(stats: dict | None, target: float, early: float | None = None) -> str:
    if stats is None:
        return "VERİ YOK"
    if stats["p90"] < target:
        return "HEDEF KARŞILANDI"
    if early is not None and stats["p90"] <= early:
        return "ERKEN TEST KABULÜ (hedef değil)"
    return "HEDEF KARŞILANMADI"


def report(rows: list[dict]) -> dict:
    audio = first_audio(rows)
    floors = interrupts(rows)
    browser = [r for r in rows if r.get("layer") == "browser"]
    audio_values = [item["ms"] for turn in audio for item in turn["listeners"]]
    remote_values = [item["ms"] for floor in floors for item in floor["remote"]]
    audio_stats, remote_stats = summary(audio_values), summary(remote_values)
    return {
        "seats": sorted({r.get("seat") for r in rows if r.get("seat") is not None}),
        "scenes": sorted({r.get("scene") for r in rows if r.get("scene")}),
        "uncalibrated_browser_events": sum(r.get("aligned_ms") is None for r in browser),
        "blocked_autoplay": sum(r.get("name") == "play-blocked" for r in browser),
        "rejected_play": sum(r.get("name") == "play-rejected" for r in browser),
        "ws_reconnects": sum(r.get("name") == "ws-reconnect" for r in browser),
        "failed_narration": sum(
            bool(r.get("layer") == "server" and NARRATION.search(r.get("path", "")) and r.get("status") != 200)
            for r in rows
        ),
        "first_audio": {
            "turns": audio,
            "stats": audio_stats,
            "verdict": verdict(audio_stats, FIRST_AUDIO_TARGET_MS, EARLY_FIRST_AUDIO_MS),
        },
        "remote_interrupt": {
            "floors": floors,
            "stats": remote_stats,
            "verdict": verdict(remote_stats, INTERRUPT_TARGET_MS),
        },
    }


def describe(stats: dict | None) -> str:
    if stats is None:
        return "ölçüm yok"
    return (
        f"n={stats['n']} · min {stats['min']} · medyan {stats['median']} · p90 {stats['p90']} · max {stats['max']} ms"
    )


def render(data: dict, source: Path) -> str:
    lines = [
        f"Vaelthar ses gecikme raporu · {source.name} · oturum {data.get('session') or '-'}",
        f"Koltuklar: {', '.join(map(str, data['seats'])) or '-'}",
        "",
    ]
    fa = data["first_audio"]
    lines.append(f"1) İlk duyulabilir DM sesi (hedef <{FIRST_AUDIO_TARGET_MS} ms): {fa['verdict']}")
    lines.append(f"   {describe(fa['stats'])}")
    for turn in fa["turns"]:
        if turn["dm_id"] is None:
            lines.append(
                f"   - tur #{turn['entry_id']} (koltuk {turn['seat']}, sahne {turn.get('scene') or '?'}):"
                " DM sesi başlamadı"
            )
            continue
        heard = ", ".join(f"koltuk {item['seat']}: {item['ms']} ms" for item in turn["listeners"])
        detail = f"DM {turn['dm_ms']} ms"
        if turn.get("synth_ms") is not None:
            detail += f", ses sentezi {turn['synth_ms']} ms ({turn.get('provider') or '?'})"
        lines.append(
            f"   - tur #{turn['entry_id']} → DM #{turn['dm_id']} [{turn['from']}, sahne {turn.get('scene') or '?'}]:"
            f" {heard} · {detail}"
        )
    lines.append("")
    ri = data["remote_interrupt"]
    lines.append(f"2) Uzaktan söz kesme (hedef <{INTERRUPT_TARGET_MS} ms): {ri['verdict']}")
    lines.append(f"   {describe(ri['stats'])}")
    for floor in ri["floors"]:
        remote = ", ".join(f"koltuk {item['seat']}: {item['ms']} ms" for item in floor["remote"]) or "uzak durdurma yok"
        local = f"yerel {floor['local_pause_ms']} ms" if floor["local_pause_ms"] is not None else "yerel ses yoktu"
        lines.append(f"   - söz alan koltuk {floor['seat']} (sahne {floor.get('scene') or '?'}): {remote} · {local}")
    lines.append("")
    lines.append(
        f"Engellenen otomatik oynatma: {data['blocked_autoplay']} · reddedilen oynatma: {data['rejected_play']}"
        f" · başarısız ses isteği: {data['failed_narration']} · WS yeniden bağlanma: {data['ws_reconnects']}"
    )
    if data["uncalibrated_browser_events"]:
        lines.append(
            f"Uyarı: {data['uncalibrated_browser_events']} tarayıcı olayı saat eşlemesi olmadan geldi ve hesaba katılmadı."
        )
    lines.append("Not: 'playing' tarayıcının oynatmaya başladığı andır; hoparlör çıkış gecikmesi dahil değildir.")
    if len(data.get("scenes") or []) > 1:
        lines.append(
            "Uyarı: bu oturumda birden çok sahne ölçüldü. Tarayıcı olaylarında sahne yok; aynı anda"
            " çalışan sahnelerde ses/kesme eşleşmesi karışabilir."
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", nargs="?", type=Path, default=LOG_PATH, help=f"JSONL kaydı (varsayılan: {LOG_PATH})")
    parser.add_argument("--session", help="Raporlanacak oturum kimliği veya başı (varsayılan: en yeni prova)")
    parser.add_argument("--list-sessions", action="store_true", help="Kayıttaki oturumları listele")
    parser.add_argument("--json", action="store_true", help="JSON çıktı ver")
    args = parser.parse_args(argv)
    source = args.log
    if not source.is_file():
        print(f"Kayıt bulunamadı: {source}", file=sys.stderr)
        return 2
    rows = load(source)
    if args.list_sessions:
        known = sessions(rows)
        if args.json:
            print(json.dumps(known, ensure_ascii=False, indent=2))
        else:
            for info in known:
                state = "kapandı" if info["ended"] else "açık/yarım"
                print(f"{info['session']}  {info['mode'] or '?'}  {info['events']} olay  {state}")
        return 0
    session, picked = pick_session(rows, args.session)
    if session is None:
        print(f"Oturum bulunamadı: {args.session or 'kayıtta prova oturumu yok'} ({source})", file=sys.stderr)
        return 2
    data = {"session": session, **report(picked)}
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else render(data, source))
    return 0


if __name__ == "__main__":
    sys.exit(main())
