"""Aynı NPC sahnesini gerçek DM zinciriyle oynar; önce/sonra karşılaştırması için düz çıktı verir.

    python -B tools/npc_scene_eval.py                          # bu ağacın kodu
    python -B tools/npc_scene_eval.py --project ESKI/PROJECT   # başka bir ağacın kodu (önceki sürüm)
    python -B tools/npc_scene_eval.py --opening buz-iskelesi   # başka bir açılışın kişileri
    python -B tools/npc_scene_eval.py --env YOL/.env --pause 5

ELLE çalıştırılır: ücretsiz bulut kotası harcar (replik başına bir, en çok iki çağrı). Ses üretmez,
oyun veritabanına dokunmaz (geçici dosya). Anahtar değerini yazdırmaz. Anahtar yoksa çıkış kodu 2.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LINES = (
    "Selma, senin derdin ne?",
    "Değirmen işçisi, buradan kimler geçti?",
    "Haydut, bırak da geçelim.",
    "Darius, bu kapak nasıl çalışıyor?",
    "Değirmen işçisi, borcum olsun, bana ipini ver.",
    "Değirmen işçisi, su neden yükseliyor?",
    "Selma, haydut hakkında ne düşünüyorsun?",
)
#: 22.12 oyun testinde mikrofonla söylenen sözler; ilk beşi "anlamadım" almıştı.
PLAYTEST = (
    "Etrafıma bakıyorum. Ne görüyorum?",
    "Yanımdaki bir adama soruyorum. Buralarda en son ne oldu?",
    "Yanımdaki en yakın adama soruyorum ve diyorum ki bana yardım edersen ne istersin?",
    "Karakterim bu şeye hakkını neler biliyor?",
    "Şu an hangi şehirdeyim? Karakterim bu şehir hakkında neler biliyor?",
    "Masanın üstüne çıkıp şarkı söylüyorum.",
    "Kalabalığa sesleniyorum, beni duyan var mı?",
    "Burada kimler var, bana yardım edecek biri çıkar mı?",
    "Kapağın arkasında ne var acaba, eğilip bakıyorum.",
    "neredeym",
    "Bu şehir hakkında ne biliyorum",
    "Selma kimdir",
    "Korvat nasıl bir yer",
    "Selna, su ne durumda?",
    "Selma'ya saldırıyorum.",
)


def opening_lines(key):
    """Bir açılışın kendi kişilerine sorulan sözler: ses tonu, bilgi sınırı, yer ve satıcı ölçülür."""
    from openings import load_openings

    opening = load_openings()[key]
    names = {item["id"]: item["name"] for item in opening["entities"]}
    guard, companion, worker = (names[opening[role]] for role in ("guard", "companion", "worker"))
    enemy = opening["enemy"]["name"]
    return (
        "Neredeyim, burada ne oluyor?",
        f"{guard}, senin derdin ne?",
        f"{companion}, ne yapabiliriz?",
        f"{enemy}, bırak da geçelim.",
        f"{enemy}, adın ne senin?",
        f"{worker}, buradan kimler geçti?",
        "Baldomar, tezgâhında ne var?",
        f"{guard}, {opening['enemy']['name'].lower()} hakkında ne düşünüyorsun?",
    )


def play(decide, lines=LINES, pause=0.0, sleep=time.sleep, spoken=False, opening=None, notes=None):
    """[(oyuncu sözü, DM yanıtı, süre sn)]; hata olursa yanıt yerine hatanın adı.

    ``notes`` verilirse her söz için denetimin ret nedenleri eklenir."""
    import dm_audit
    from dm_turn import build_turn, validate_turn

    from game_store import GameStore
    from room_app import create_app, scene_for

    rows = []
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = GameStore(Path(folder) / "npc.sqlite")
        scene = scene_for("alley")
        scope = {}
        if opening:  # eski ağaçlarda room_scope açılış taşımaz; yalnız istenince verilir
            scene = scene._replace(session_id=opening)
            scope = {"room_scope": scene}
        create_app(store, {"onur": "lead", "guest": "side"}, adventure=True, **scope)
        for index, line in enumerate(lines):
            if index and pause:
                sleep(pause)
            entry = store.post_table_message(scene, "onur", f"npc-{index}", line)
            if hasattr(store, "goods"):  # oyundaki sıra: tezgâh ve eşya kaydı DM'den önce işlenir
                store.goods.turn(scene, "onur", entry["id"], line)
            turn = build_turn(store, scene, "onur", line, current_message_id=entry["id"], spoken=spoken)
            started = time.perf_counter()
            events = []
            listening = dm_audit.AUDIT_LISTENER.set(events.append)
            try:
                text = validate_turn(turn, decide(turn)).narration
            except Exception as error:  # noqa: BLE001 - bir tur düşerse sahne sürsün
                rows.append(
                    (
                        line,
                        f"[YANIT YOK: {type(error).__name__} {getattr(error, 'status', None) or error}]",
                        time.perf_counter() - started,
                    )
                )
                continue
            finally:
                dm_audit.AUDIT_LISTENER.reset(listening)
                if notes is not None:
                    notes.append(
                        [event.get("reason") or f"{event['stage']}:{','.join(event['kinds'])}" for event in events]
                    )
            rows.append((line, text, time.perf_counter() - started))
            store.record_dm_decision(scene, "onur", entry["id"], text, None)
            shift = getattr(turn, "npc_shift", None)
            if shift:
                audience = store.scene_audience(scene, "onur")
                store.memory.npc_shift(scene, entry["id"], shift[0], "onur", shift[1], audience=audience)
    return rows


def _load_env(path: Path) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return
    for line in lines:
        name, sep, value = line.strip().partition("=")
        name, value = name.strip(), value.strip().strip('"').strip("'")
        if sep and value and name.replace("_", "").isalnum():
            os.environ.setdefault(name, value)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", type=Path, default=ROOT / "PROJECT")
    parser.add_argument("--env", type=Path, action="append", default=[])
    parser.add_argument("--pause", type=float, default=4.0)
    parser.add_argument(
        "--set", choices=("npc", "playtest"), default="npc", help="playtest: mikrofonla söylenen sözler"
    )
    parser.add_argument("--opening", help="OPENINGS.json kimliği; verilirse o açılışın kişileri konuşur")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(args.project.resolve()))
    for path in (*args.env, ROOT / ".env", ROOT / "PROJECT" / ".env"):
        _load_env(path)
    from cloud_dm import chain_chat, chain_plan
    from ollama_dm import make_dm

    if not chain_plan():
        print("ÖLÇÜLEMEDİ: ücretsiz DM anahtarı yok.", file=sys.stderr)
        return 2
    playtest = args.set == "playtest"
    decide = make_dm("chain", chain_chat()[1])
    lines = opening_lines(args.opening) if args.opening else PLAYTEST if playtest else LINES
    notes = []
    rows = play(decide, lines, pause=args.pause, spoken=playtest, opening=args.opening, notes=notes)
    for (line, text, seconds), reasons in zip(rows, notes):
        print(f"OYUNCU: {line}\nDM ({seconds:.1f} sn): {text}")
        print(f"DENETİM: {' | '.join(reasons) or 'temiz'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
