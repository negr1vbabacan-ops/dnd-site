"""Canonical world pack (YH12): kararlı kimlikli, kanon etiketli, sürümlü dünya kaydı.

Paket ``WORLDS/vaelthar/world_pack.json`` dosyasıdır ve **elle yazılmaz**; şu kaynaklardan
``tools/build_world_pack.py`` ile üretilir:

* ``WORLDS/vaelthar/CANON.md``: oyuncuya açık kanon tablosu (tek elle yazılan kaynak);
* ``WORLDS/vaelthar/PUBLIC_LORE.md``: bölge/merkez tablosu ve yıl;
* ``v4_world_lore.py``: yer kayıtları, takvim, bayramlar;
* ``WORLDS/vaelthar/NPC_PROFILES.json`` ve sahne kişileri (``player_intent``);
* ``eval_adapter``: emekli adlar ve sır/Velutan yasak sözcükleri (``canon: secret``).

Etiketler: ``hard`` değişmez kanon, ``soft`` esnek kanon, ``secret`` yalnız yasak sözcük olarak
yer alır (içerik pakete girmez). Kaynaklar çelişirse :class:`CanonConflict` fırlatılır ve
üretim durur. ``load_pack`` çalışma anında paketin kaynaklarla hâlâ uyumlu olduğunu
(``world_version``) doğrular.
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path

from reflex import words

WORLD_DIR = Path(__file__).parent / "WORLDS" / "vaelthar"
PACK_PATH = WORLD_DIR / "world_pack.json"
CANON_PATH = WORLD_DIR / "CANON.md"
LORE_PATH = WORLD_DIR / "PUBLIC_LORE.md"
PROFILES_PATH = WORLD_DIR / "NPC_PROFILES.json"
V4_PATH = Path(__file__).parent / "v4_world_lore.py"

CANON_LEVELS = ("hard", "soft", "secret")
REVEALS = ("public", "clue")
KINDS = (
    "region",
    "place",
    "faction",
    "faith",
    "cosmos",
    "era",
    "term",
    "currency",
    "people",
    "npc",
    "calendar",
    "festival",
)


class CanonConflict(ValueError):
    """Hard canon çelişkisi: paket üretilmez / yüklenmez."""

    def __init__(self, conflicts):
        self.conflicts = list(conflicts)
        super().__init__("Kanon çelişkisi: " + "; ".join(self.conflicts))


def _key(text: str) -> str:
    return words(text or "")


def _digest(*chunks: str) -> str:
    h = sha256()
    for chunk in chunks:
        h.update(chunk.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:12]


def _split(cell: str) -> list[str]:
    return [part.strip() for part in cell.split(",") if part.strip()]


def parse_canon(text: str) -> list[dict]:
    """CANON.md tablolarını kayıt listesine çevirir (başlık satırı ``| id |`` ile başlar)."""
    entries, header = [], None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0] == "id":
            header = cells
            continue
        if header is None or set("".join(cells)) <= set("-: "):
            continue
        row = dict(zip(header, cells))
        entries.append(
            {
                "id": row["id"],
                "name": row["ad"],
                "aliases": _split(row.get("takma ad", "")),
                "kind": row["tür"],
                "canon": row["canon"],
                "region": row.get("bölge", ""),
                "reveal": row.get("reveal", "public"),
                "summary": row.get("not", ""),
                "source": "CANON.md",
            }
        )
    return entries


def _public_lore_facts(text: str) -> dict:
    """PUBLIC_LORE.md: ``Bölge · Merkez`` tablosu ve güncel yıl."""
    regions = {}
    for line in text.splitlines():
        match = re.match(r"\|\s*([A-ZÇĞİÖŞÜ][\w'çğıöşü]+) · ([A-ZÇĞİÖŞÜ][\w'çğıöşü]+)", line)
        if match:
            regions[match.group(2)] = match.group(1)
    year = re.search(r"Bugün (\d{4}) KS", text)
    return {"capitals": regions, "year": int(year.group(1)) if year else None}


def _v4_entries() -> tuple[list[dict], dict]:
    import v4_world_lore as lore

    entries = [
        {
            "id": item["id"],
            "name": item["name"],
            "aliases": [],
            "kind": "place",
            "canon": "hard",
            "region": item["region"],
            "reveal": "public",
            "summary": item["summary"],
            "source": "v4_world_lore.py",
        }
        for item in lore.PUBLIC_LOCATIONS
    ]
    for month in lore.MONTHS:
        entries.append(
            {
                "id": f"cal_{month['index']:02d}",
                "name": month["name"],
                "aliases": [],
                "kind": "calendar",
                "canon": "hard",
                "region": "",
                "reveal": "public",
                "summary": f"{month['season']} ayı, {month['days']} gün.",
                "source": "v4_world_lore.py",
            }
        )
    for fest in lore.FESTIVALS:
        entries.append(
            {
                "id": f"fest_{_key(fest['name']).replace(' ', '_')}",
                "name": fest["name"],
                "aliases": [],
                "kind": "festival",
                "canon": "hard",
                "region": "",
                "reveal": "public",
                "summary": f"{fest['month']} ayı, {fest['place']}. {fest['summary']}",
                "source": "v4_world_lore.py",
            }
        )
    return entries, {"year": lore.BASE_YEAR, "era": lore.ERA_NAME, "era_start": lore.ERA_START_YEAR}


def _npc_entries(known=frozenset()) -> list[dict]:
    """``known``: kanonda zaten kaydı olan adlar; bölüm kişisi ikinci kez yazılmaz."""
    from chapter_book import all_books
    from player_intent import VISITORS, scene_entities

    entries = []
    for entity in scene_entities("alley", False):
        if entity.id.startswith(("guard_", "companion_", "opponent_", "worker_")):
            entries.append(
                {
                    "id": f"npc_{entity.id}",
                    "name": entity.name,
                    "aliases": list(entity.aliases),
                    "kind": "npc",
                    "canon": "soft",
                    "region": "",
                    "reveal": "public",
                    "summary": "Sahne kişisi (Karanlık Geçit provası).",
                    "source": "player_intent.py",
                }
            )
    # Yolcular her masada yok: DM adlarını yalnız sahnede ya da hafızada geçtiyse anar.
    entries += [
        {
            "id": f"npc_{visitor.id}",
            "name": visitor.name,
            "aliases": [],
            "kind": "npc",
            "canon": "soft",
            "region": "",
            "reveal": "clue",
            "summary": "Karanlık Geçit'e yolu düşen kişi.",
            "source": "player_intent.py",
        }
        for visitor in VISITORS
    ]
    entries += [
        {
            "id": f"npc_{person['id']}",
            "name": person["name"],
            "aliases": [],
            "kind": "npc",
            "canon": "soft",
            "region": "",
            "reveal": "clue",
            "summary": f"{book['place']} insanı.",
            "source": "WORLDS/vaelthar/CHAPTERS.json, JOURNEY.json",
        }
        for book in all_books().values()
        for person in book["people"]
        if person["name"] not in known
    ]
    return entries


def _secret_terms() -> list[str]:
    import eval_adapter as ea

    return sorted(set(ea.FORBIDDEN_DM_SECRETS) | set(ea.FORBIDDEN_VELUTAN))


def _retired_names() -> tuple:
    import eval_adapter as ea

    return tuple(ea.OLD_CANON_NAMES)


def check(entries: list[dict], facts: dict) -> list[str]:
    """Hard canon çelişkilerini döndürür (boş liste = temiz)."""
    problems: list[str] = []
    by_id: dict[str, dict] = {}
    for entry in entries:
        for field, allowed in (("canon", CANON_LEVELS), ("reveal", REVEALS), ("kind", KINDS)):
            if entry[field] not in allowed:
                problems.append(f"{entry['id']}: geçersiz {field}={entry[field]!r}")
        other = by_id.get(entry["id"])
        if other is None:
            by_id[entry["id"]] = entry
            continue
        if other["region"] and entry["region"] and _key(other["region"]) != _key(entry["region"]):
            problems.append(
                f"{entry['id']}: bölge {other['region']!r} ({other['source']}) "
                f"≠ {entry['region']!r} ({entry['source']})"
            )
        if _key(other["name"]) != _key(entry["name"]):
            problems.append(f"{entry['id']}: ad {other['name']!r} ≠ {entry['name']!r}")
    seen: dict[str, str] = {}
    secrets, retired = set(_secret_terms()), set(_retired_names())
    for entry in by_id.values():
        for label in (entry["name"], *entry["aliases"]):
            term = _key(label)
            if term in seen and seen[term] != entry["id"]:
                problems.append(f"ad çakışması: {label!r} hem {seen[term]} hem {entry['id']}")
            seen[term] = entry["id"]
            if entry["canon"] == "hard" and (term in secrets or term in retired):
                problems.append(f"{entry['id']}: hard kayıt yasak/emekli sözcük taşıyor: {label!r}")
    for capital, region in facts.get("capitals", {}).items():
        match = next((e for e in by_id.values() if _key(e["name"]) == _key(capital)), None)
        if match and match["region"] and _key(match["region"]) != _key(region):
            problems.append(
                f"{match['id']}: PUBLIC_LORE merkezi {capital} bölgesi {region!r}, kayıt {match['region']!r}"
            )
    if facts.get("year") and facts.get("lore_year") and facts["year"] != facts["lore_year"]:
        problems.append(f"yıl çelişkisi: PUBLIC_LORE {facts['year']} KS ≠ v4_world_lore {facts['lore_year']} KS")
    return problems


def build_pack() -> dict:
    canon_text = CANON_PATH.read_text(encoding="utf-8")
    lore_text = LORE_PATH.read_text(encoding="utf-8")
    profiles_text = PROFILES_PATH.read_text(encoding="utf-8")
    v4_entries, v4_facts = _v4_entries()
    facts = _public_lore_facts(lore_text)
    facts["lore_year"] = v4_facts["year"]
    entries = parse_canon(canon_text) + v4_entries
    entries += _npc_entries({entry["name"] for entry in entries})
    for key, profile in json.loads(profiles_text).items():
        if profile.get("name") and key.startswith("npc_"):  # sahne kişileri _npc_entries'ten gelir
            entries.append(
                {
                    "id": key,
                    "name": profile["name"],
                    "aliases": [],
                    "kind": "npc",
                    "canon": "hard",
                    "region": "",
                    "reveal": "public",
                    "summary": profile.get("past", "")[:160],
                    "source": "NPC_PROFILES.json",
                }
            )
    problems = check(entries, facts)
    if problems:
        raise CanonConflict(problems)
    merged: dict[str, dict] = {}
    for entry in entries:  # ilk kayıt kazanır; ayrıntı eksikse sonrakilerden tamamlanır
        base = merged.setdefault(entry["id"], dict(entry, sources=[]))
        base["sources"].append(entry["source"])
        for field in ("region", "summary"):
            base[field] = base[field] or entry[field]
        base["aliases"] = sorted(set(base["aliases"]) | set(entry["aliases"]))
    for entry in merged.values():
        entry["sources"] = sorted(set(entry.pop("sources")))
        entry.pop("source")
    sources = {
        "CANON.md": _digest(canon_text),
        "PUBLIC_LORE.md": _digest(lore_text),
        "NPC_PROFILES.json": _digest(profiles_text),
        "v4_world_lore.py": _digest(V4_PATH.read_text(encoding="utf-8")),
    }
    return {
        "world": "vaelthar",
        "world_version": f"{v4_facts['year']}KS-"
        + _digest(*sources.values(), json.dumps(_secret_terms()), json.dumps(_retired_names())),
        "year": v4_facts["year"],
        "era": v4_facts["era"],
        "entries": sorted(merged.values(), key=lambda e: e["id"]),
        # secret/retired terimler pakete yazılmaz (oyuncuya açık dosya); eval_adapter tek kaynaktır.
        "secret_terms": len(_secret_terms()),
        "retired_terms": len(_retired_names()),
        "sources": sources,
    }


def dump(pack: dict) -> str:
    return json.dumps(pack, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def load_pack(path: Path = PACK_PATH, *, verify=True) -> dict:
    """Paketi yükler; kaynaklarla sürümü uyuşmuyorsa ya da çelişki varsa hata verir."""
    pack = json.loads(Path(path).read_text(encoding="utf-8"))
    if verify:
        fresh = build_pack()
        if fresh["world_version"] != pack.get("world_version"):
            raise CanonConflict(
                [
                    f"world_pack.json eski ({pack.get('world_version')} ≠ {fresh['world_version']}); "
                    "python tools/build_world_pack.py çalıştır"
                ]
            )
    return pack


# --- Sorgu: lore doğruluk testi ve DM bağlamı için basit arama -------------------------

_STOP = set(
    words(
        "ne nedir neresi nerede kim kimdir hangi nasil ve ile bir bu su icin mi mu midir var olan gibi "
        "hangisi kac nereye ait olarak de da"
    ).split()
)


def _stem(token: str) -> str:
    return token[:5] if len(token) > 5 else token


def lookup(query: str, pack: dict, limit: int = 3, *, clues: bool = True) -> list[dict]:
    """Soruya en uygun kayıtlar. Ad/takma ad eşleşmesi özetten ağır basar."""
    q = [t for t in words(query).split() if t not in _STOP]
    scored = []
    for entry in pack["entries"]:
        if not clues and entry["reveal"] != "public":
            continue
        names = {_stem(t) for label in (entry["name"], *entry["aliases"]) for t in words(label).split()}
        body = {_stem(t) for t in words(entry["summary"] + " " + entry["region"]).split()}
        score = sum(3 if _stem(t) in names else 1 if _stem(t) in body else 0 for t in q)
        if score:
            scored.append((score, entry["canon"] == "hard", entry))
    scored.sort(key=lambda row: (-row[0], not row[1], row[2]["id"]))
    return [row[2] for row in scored[:limit]]
