"""Gerçek mikrofon ölçümü: okunan on cümleyi oyun kaydındaki duyulan hâliyle karşılaştırır.

    python tools/mic_report.py              # KAYITLAR/oyun.sqlite, yalnız okuma

Hiçbir şeyi değiştirmez, ağa çıkmaz, dosya yazmaz. Cümleler ``PROJECT/tests/data/mikrofon_cumleleri.txt`` içindedir.
İki ayrı sayı verir: mikrofonun doğru duyduğu sözcükler ve oyunun duyulan sözden doğru anladığı cümleler."""

import argparse
import sqlite3
import sys
from contextlib import closing
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from reflex import words
from understanding_report import CORPUS, ROOT, lines, understood

SPOKEN = CORPUS.with_name("mikrofon_cumleleri.txt")
#: Bu kadar bile benzemeyen satır o cümle sayılmaz: "kayıtta yok".
SAME = 0.55
#: Bakılan son oyuncu sözü sayısı.
LAST = 60


def heard_lines(path: Path) -> list[str]:
    """Oyuncuların son sözleri, eskiden yeniye. Kayıt yalnız okunur açılır."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT text FROM table_messages WHERE author!='dm' ORDER BY id DESC LIMIT ?", (LAST,))
        return [row[0] for row in rows][::-1]


def word_hits(said: str, heard: str) -> tuple[int, int]:
    """(doğru duyulan sözcük, okunan sözcük)."""
    a, b = words(said).split(), words(heard).split()
    return sum(block.size for block in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()), len(a)


def compare(sentences, heard: list[str]) -> list[dict]:
    """Her cümleyi en çok benzeyen satırla eşler; bir satır tek cümleye sayılır, eşitlikte yenisi alınır."""
    pairs = sorted(
        (
            (SequenceMatcher(None, words(said), words(line), autojunk=False).ratio(), at, number)
            for number, (_, said) in enumerate(sentences)
            for at, line in enumerate(heard)
        ),
        reverse=True,
    )
    found = {}
    for ratio, at, number in pairs:
        if ratio >= SAME and number not in found and at not in found.values():
            found[number] = at
    rows = []
    for number, (meaning, said) in enumerate(sentences):
        line = heard[found[number]] if number in found else None
        hits, total = word_hits(said, line or "")
        right = line is not None and understood(meaning, line)[0]
        rows.append({"said": said, "heard": line, "hits": hits, "words": total, "understood": right})
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Okunan on cümlenin mikrofon sonucu")
    parser.add_argument("--db", type=Path, default=ROOT / "KAYITLAR" / "oyun.sqlite")
    path = parser.parse_args(argv).db
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows penceresinde Türkçe harfler
    if not path.is_file():
        print(f"Oyun kaydı bulunamadı: {path}")
        return 1
    rows = compare(list(lines(SPOKEN)), heard_lines(path))
    for number, row in enumerate(rows, 1):
        print(f"{number:2}. okunan : {row['said']}")
        print(f"    duyulan: {row['heard'] or 'kayıtta yok'}")
        print(f"    sözcük {row['hits']}/{row['words']} · {'doğru anlaşıldı' if row['understood'] else 'YANLIŞ'}")
    hits, total = sum(row["hits"] for row in rows), sum(row["words"] for row in rows)
    print(f"\nKayda geçen cümle : {sum(row['heard'] is not None for row in rows)}/{len(rows)}")
    print(f"Doğru duyulan söz : {hits}/{total} (%{100 * hits // total})")
    print(f"Doğru anlaşılan   : {sum(row['understood'] for row in rows)}/{len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
