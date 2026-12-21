"""Sürüm damgası: bir DM turunun ve bir kampanyanın hangi kurallar, dünya ve prompt ile
oynandığını kaydeder (YH09 / YH14).

Üç ayrı sürüm vardır ve üçü de **içerikten türetilir**; elle artırılan sayaç yoktur,
bu yüzden unutulamaz:

* ``ruleset_version``: SRD 5.2.1 tabanlı kural modüllerinin özeti (``srd52``,
  ``rules_room``, ``d20_odds``, ``dice``). Kural kodu değişince sürüm de değişir.
* ``world_version``: ``world_pack.json`` içindeki ``world_version`` (kanon, public lore,
  NPC profilleri ve v4 lore kaynaklarının özeti; ``tools/build_world_pack.py`` üretir).
* ``prompt_version``: DM sistem kuralları + prompt injection kuralının özeti.

Damga yalnız sürüm kimliklerini taşır: ham prompt, lore metni, secret veya anahtar yok.
Geri alma yolu için bkz. ``docs/GERI-ALMA.md``.
"""

from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK_PATH = HERE / "WORLDS" / "vaelthar" / "world_pack.json"
#: Kural sürümünü belirleyen kaynak dosyalar (sıra sabittir).
RULESET_SOURCES = ("srd52.py", "rules_room.py", "d20_odds.py", "dice.py")
#: Sürüm etiketindeki insan okunur taban; içerik özeti bunun arkasına eklenir.
RULESET_BASE = "srd5.2.1"

STAMP_KEYS = ("ruleset_version", "world_version", "prompt_version")


def _normalized(path: Path) -> bytes:
    # Windows'ta git CRLF'e çevirebilir; aynı kural aynı sürümü vermeli.
    return path.read_bytes().replace(b"\r\n", b"\n")


@lru_cache(maxsize=1)
def ruleset_version() -> str:
    digest = sha256()
    for name in RULESET_SOURCES:
        path = HERE / name
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(_normalized(path) if path.is_file() else b"-")
    return f"{RULESET_BASE}-{digest.hexdigest()[:10]}"


def world_version(pack_path: Path | str | None = None) -> str | None:
    """Paketteki ``world_version``; paket yoksa ya da bozuksa ``None`` (tur düşmez)."""
    path = Path(pack_path) if pack_path else PACK_PATH
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("world_version")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and value else None


def prompt_version() -> str | None:
    from dm_turn_log import prompt_version as _prompt_version

    return _prompt_version()


def stamp() -> dict:
    """``{"ruleset_version", "world_version", "prompt_version"}``; bilinmeyen değer ``None``."""
    return {"ruleset_version": ruleset_version(), "world_version": world_version(),
            "prompt_version": prompt_version()}
