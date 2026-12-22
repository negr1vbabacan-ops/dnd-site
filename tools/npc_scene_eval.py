"""Aynı NPC sahnesini gerçek DM zinciriyle oynar; önce/sonra karşılaştırması için düz çıktı verir.

    python -B tools/npc_scene_eval.py                          # bu ağacın kodu
    python -B tools/npc_scene_eval.py --project ESKI/PROJECT   # başka bir ağacın kodu (önceki sürüm)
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


def play(decide, lines=LINES, pause=0.0, sleep=time.sleep, spoken=False):
    """[(oyuncu sözü, DM yanıtı, süre sn)]; hata olursa yanıt yerine hatanın adı."""
    from dm_turn import build_turn, validate_turn

    from game_store import GameStore
    from room_app import create_app, scene_for

    rows = []
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = GameStore(Path(folder) / "npc.sqlite")
        create_app(store, {"onur": "lead", "guest": "side"}, adventure=True)
        scene = scene_for("alley")
        for index, line in enumerate(lines):
            if index and pause:
                sleep(pause)
            entry = store.post_table_message(scene, "onur", f"npc-{index}", line)
            turn = build_turn(store, scene, "onur", line, current_message_id=entry["id"], spoken=spoken)
            started = time.perf_counter()
            try:
                text = validate_turn(turn, decide(turn)).narration
            except Exception as error:  # noqa: BLE001 - bir tur düşerse sahne sürsün
                rows.append((line, f"[YANIT YOK: {type(error).__name__}]", time.perf_counter() - started))
                continue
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
    for line, text, seconds in play(decide, PLAYTEST if playtest else LINES, pause=args.pause, spoken=playtest):
        print(f"OYUNCU: {line}\nDM ({seconds:.1f} sn): {text}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
