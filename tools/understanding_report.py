"""Oyuncu sözünü anlama ölçümü: model çağrısı yok, kota harcamaz.

    python tools/understanding_report.py            # oran ve yanlışlar

Söz seti ``PROJECT/tests/data/oyuncu_sozleri.txt`` içindedir; her satırda beklenen anlam ve söz durur."""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

from combat_intent import fight_target  # noqa: E402
from player_intent import meaningless, resolve, scene_entities, unnamed_addressee  # noqa: E402

CORPUS = ROOT / "PROJECT" / "tests" / "data" / "oyuncu_sozleri.txt"
CONTROL = CORPUS.with_name("oyuncu_sozleri_kontrol.txt")
WHO = {"selma": "guard_selma", "darius": "companion_darius", "haydut": "opponent_bandit"}


def lines(path=CORPUS):
    for row in path.read_text(encoding="utf-8").splitlines():
        if row and not row.startswith("#"):
            meaning, said = row.split(" | ", 1)
            yield meaning, said


def understood(meaning: str, said: str) -> tuple[bool, str]:
    """(doğru mu, oyunun anladığı)."""
    entities = scene_entities("alley", False)
    intent, foe = resolve(said, entities), fight_target(said, entities)
    empty = meaningless(said, intent)
    got = f"{intent.kind}:{intent.target_id}" + (f" savaş:{foe}" if foe else "") + (" boş" if empty else "")
    what, _, who = meaning.partition(":")
    calm = not foe and not intent.attack
    right = {
        "eylem": intent.kind == "action" and calm and not empty,
        "soru": intent.kind == "question" and calm,
        "konuş": intent.kind == "npc_speech" and intent.target_id == WHO.get(who) and calm,
        "saldır": foe == WHO.get(who) and foe is not None,
        "kararsız": intent.kind != "action" and calm,
        "düzelt": intent.kind == "correction" and calm and not empty,
        "boş": empty,
        "masa": intent.kind in {"out_of_character", "question"} and calm and not unnamed_addressee(said, entities),
    }
    return right[what], got


def main(path=CORPUS):
    total, good = Counter(), Counter()
    for meaning, said in lines(path):
        what = meaning.partition(":")[0]
        ok, got = understood(meaning, said)
        total[what] += 1
        good[what] += ok
        if not ok:
            print(f"  {meaning:14} {said!r} -> {got}")
    for what in total:
        print(f"{what:9} {good[what]}/{total[what]}")
    print(f"TOPLAM    {sum(good.values())}/{sum(total.values())} (%{100 * sum(good.values()) // sum(total.values())})")


if __name__ == "__main__":
    for name in (CORPUS, CONTROL):
        print(f"\n== {name.name}")
        main(name)
