"""Repoya girmemesi gereken dosyaları yakalar (proje kuralı).

Yasak: DM sırları (private/), .env (örnek dosya hariç), .sqlite/.db ve ses kayıtları.
İzinli ses dosyaları yalnız aşağıdaki listedekilerdir: testlerin kullandığı sentetik örnekler.
Yeni bir ses örneği gerçekten gerekiyorsa buraya bilinçli olarak eklenir.
"""
import re
import subprocess
import sys

ALLOWED_AUDIO = {"PROJECT/audio/dm.wav", "PROJECT/audio/darius.wav"}

RULES = [
    (re.compile(r"(^|/)private/"), "DM sırrı (private/)"),
    (re.compile(r"(^|/)\.env(\..+)?$"), ".env dosyası"),
    (re.compile(r"\.(sqlite|sqlite-wal|sqlite-shm|db)$", re.I), "veritabanı"),
    (re.compile(r"\.(wav|mp3|ogg|webm|m4a|flac|opus|aac)$", re.I), "ses kaydı"),
    (re.compile(r"\.(pem|key|pfx)$", re.I), "anahtar/sertifika"),
]


def violations(paths):
    for path in paths:
        if path.endswith(".env.example") or path in ALLOWED_AUDIO:
            continue
        for pattern, label in RULES:
            if pattern.search(path):
                yield path, label
                break


def main():
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True,
                           check=True).stdout.splitlines()
    found = list(violations(files))
    for path, label in found:
        print(f"YASAK DOSYA: {path} ({label})")
    if found:
        print(f"{len(found)} yasak dosya repoda. Kaldırın veya kuralı bilinçli güncelleyin.")
        return 1
    print(f"Yasak dosya yok ({len(files)} dosya tarandı).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
