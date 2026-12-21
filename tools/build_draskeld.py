"""Offline importer for the supplied Chrome-exported character book and V4 files only."""

import argparse
import hashlib
import json
import re
import zlib
from itertools import permutations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Kanon ad değişiklikleri (KN03, KN08, KN17, KN18). Türkçe ekler yeni adın
# ünlü uyumuna çevrilir: "Valdren'de" -> "Veradan'da", "Küllükanlar" -> "Ashkinler".
CANON_RENAME = {
    "Valdren": "Veradan",
    "Elarwyn": "Caerwen",
    "Aldwyn": "Hallwyn",
    "Zahirem": "Marhaal",
    "Maro Külük": "Maro Ashek",
    "Küllükan": "Ashkin",
    "Alder": "Esker",
}
RENAME = {
    "Bran/Dagan": "Dagan",
    "Bran": "Dagan",
    "Osk Marrow": "Osk Brandt",
    "Kressil": "Hargate",
    "PederAnsgar": "Prior Ansgar",
    "çaltışıyor": "çalışıyor",
    "gazısi": "gazisi",
    "yürürür": "yürür",
    "Dörtüncü": "Dördüncü",
}
LINK_TYPES = {"borçlu": "borç", "korkuyor": "kork", "seviyor": "sev", "yalan_söylüyor": "yalan"}
KINDS = ("belge", "kişi", "mekan_nesne")


FRONT, BACK = set("eiöü"), set("aıou")


def _harmonize(suffix, name):
    """Eki adın son ünlüsüne uydurur (iki yönlü a/e, dört yönlü ı/i/u/ü)."""
    last = next((c for c in reversed(name.lower()) if c in FRONT | BACK), "a")
    two = "e" if last in FRONT else "a"
    four = {"e": "i", "i": "i", "ö": "ü", "ü": "ü", "a": "ı", "ı": "ı", "o": "u", "u": "u"}[last]
    out = []
    for c in suffix:
        if c in "ae":
            c = two
        elif c in "ıiuü":
            c = four
        if c in FRONT | BACK:
            two = "e" if c in FRONT else "a"
            four = {"e": "i", "i": "i", "ö": "ü", "ü": "ü", "a": "ı", "ı": "ı", "o": "u", "u": "u"}[c]
        out.append(c)
    return "".join(out)


def rename_canon(value):
    """Eski kanon adlarını yenileriyle değiştirir; kesme işaretli ve çoğul ekleri uyumlar."""
    for old, new in CANON_RENAME.items():
        pattern = r"\b" + re.escape(old) + r"((?:['’][a-zçğıöşü]+)|(?:l[aeıiuü][a-zçğıöşü]*))?\b"
        value = re.sub(pattern, lambda m, new=new: new + _harmonize(m.group(1) or "", new), value)
    return value


def clean(value):
    value = rename_canon(value)
    for old, new in RENAME.items():
        value = re.sub(r"\b" + re.escape(old) + r"\b", new, value)
    return " ".join(value.replace("**", "").split()).strip()


def pdf_profiles(d):
    # Only the source's ToUnicode cmap format. Reject changed/missing text.
    obj = dict(re.findall(rb'(?ms)^(\d+) 0 obj\s*(.*?)endobj', d))

    def stream(i):
        return zlib.decompress(re.split(rb'stream\r?\n', obj[i], 1)[1]).decode('latin1')

    cmaps = {}
    for k, v in obj.items():
        ref = re.search(rb'ToUnicode (\d+)', v)
        if not ref:
            continue
        m = {}
        cmaps[k.decode()] = m
        for l in stream(ref[1]).splitlines():
            args = [int(x, 16) for x in re.findall('<([0-9A-Fa-f]{4})>', l)]
            if len(args) == 2:
                m[args[0]] = chr(args[1])
            if len(args) == 3:
                a, b, c = args
                for i in range(a, b + 1):
                    m[i] = chr(c + i - a)
    pages = []
    for ref in re.findall(rb'/Contents (\d+) 0 R', d):
        lines = []
        for font, body in re.findall(r'BT\s*/F(\d+) .*?Tf(.*?)ET', stream(ref), re.S):
            lines.append(
                ''.join(
                    cmaps[font].get(int(chunk[i : i + 4], 16), '�')
                    for chunk in re.findall(r'<([0-9A-Fa-f]+)> Tj', body)
                    for i in range(0, len(chunk), 4)
                )
            )
        pages.append('\n'.join(lines))

    if len(pages) != 12 or any('�' in page for page in pages):
        raise ValueError("Unsupported PDF text map")
    return re.sub(r"(?m)^\d+\s+/\s+12$", "", "\n".join(pages)).replace(" \n⚠\n:", ":")


def classify(clues):
    # Preserve source order and stable ids even when a different type fits better.
    hints = (
        r"defter|mühür|yazı|kayıt|kâğıt|belge|imza|sayfa|mektup|liste|makbuz|sözleşme",
        r"tanık|gören|anlat|söyl|bilir|duymuş|işçi|adam|kadın|çırak|görevli|nöbetçi",
        r"oda|duvar|kapı|halka|taş|eşya|zemin|çivi|bilek|sokak|yatak|anahtar|sandık|iz ",
    )

    def fit(order):
        return sum(bool(re.search(hints[k], line, re.I)) for k, line in zip(order, clues))

    return [KINDS[i] for i in max(permutations(range(3)), key=fit)]


def parse(text, source):
    parts = re.split(r"(?m)^(?:### )?(\d+)\. ([^\n]+?) — ([^\n]+)\n", text.replace("**", ""))
    records = []
    for i in range(1, len(parts), 4):
        n, name, role, body = parts[i : i + 4]
        body = re.split(r"(?m)^Esin(?: işlevi)?:", body)[0]
        tokens = re.split(
            r"(?m)^(Tek cümle|Oyuncu katmanı|Gerçek geçmiş \(DM\)|Kime ne söyler|Eşya|Bağ|İlişkiler|Üç ipucu|Saat \([46]\))\s*:",
            body,
        )
        fields = {k: clean(v) for k, v in zip(tokens[1::2], tokens[2::2])}
        clock = next(k for k in fields if k.startswith("Saat"))
        clues = re.split(r"\([123]\)", fields["Üç ipucu"])[1:]
        if len(clues) != 3 or len(fields) not in (8, 9):
            raise ValueError((source, n, len(fields), len(clues)))
        ident = source + "-" + n
        records.append(
            dict(
                id=ident,
                type="character",
                name=clean(name),
                title=clean(role),
                source=source + " §" + n,
                appearance=fields["Oyuncu katmanı"],
                pitch=fields["Tek cümle"],
                past=fields["Gerçek geçmiş (DM)"],
                disclosures=fields["Kime ne söyler"],
                object=fields["Eşya"],
                bond=fields.get("Bağ"),
                connections=fields["İlişkiler"],
                clock=dict(size=int(clock[-2]), label=fields[clock]),
                clues=[
                    dict(
                        id=ident + "-" + str(i),
                        kind=kind,
                        text=text.strip(),
                        revealed=False,
                        visibility="dm",
                        classification="draft",
                    )
                    for i, (text, kind) in enumerate(zip(clues, classify(clues)), 1)
                ],
            )
        )
    return records


def link_cast(cast):
    aliases = {}
    for person in cast:
        for token in person["name"].split():
            aliases[token] = person["id"]

    def mentioned(value):
        return list(dict.fromkeys(aliases[t] for t in re.findall(r"\w+", value) if t in aliases))

    for person in cast:
        links = {}
        for phrase in person["connections"].split(","):
            for target in mentioned(phrase):
                if target != person["id"]:
                    kind = next((k for k, v in LINK_TYPES.items() if v in phrase.lower()), "bağlı")
                    links[target] = dict(target=target, kind=kind, basis="listed", visibility="dm")
        person["links"] = links
    for person in cast:
        links = person["links"]
        for other in cast:
            if len(links) >= 6:
                break
            if person["id"] in other["links"] and other["links"][person["id"]]["basis"] == "listed":
                links.setdefault(other["id"], dict(target=other["id"], kind="bağlı", basis="incoming", visibility="dm"))
        # Additional indirect links are suggestions, never assertions of debt, fear or love.
        for other in sorted(cast, key=lambda c: -len(links.keys() & c["links"].keys())):
            if len(links) >= 6:
                break
            shared = sorted(links.keys() & other["links"].keys())
            if shared and other["id"] != person["id"]:
                links.setdefault(
                    other["id"], dict(target=other["id"], kind="bağlı", basis="draft", via=shared[0], visibility="dm")
                )
    for person in cast:
        person["links"] = list(person["links"].values())
        if not 6 <= len(person["links"]) <= 15:
            raise ValueError(person["id"])


def build(folder):
    sources = {}

    def read(path):
        raw = path.read_bytes()
        sources[path.name] = hashlib.sha256(raw).hexdigest()
        return raw

    cast = parse(pdf_profiles(read(next(folder.glob("Vaelthar*Draskeld*.pdf")))), "base")
    extra = read(folder / "Draskeld_Karakter_Kitabi_V2.md").decode("utf-8-sig")
    cast += parse(extra.split("## B.")[1].split("## C.")[0], "v2")
    if len(cast) != 23:
        raise ValueError("Expected 15+8 profiles")
    link_cast(cast)
    records = []

    def add(kind, ident, **data):
        records.append(dict(type=kind, id=ident, visibility="dm", **data))

    for person in cast:
        clock = person.pop("clock")
        records.append(dict(visibility="dm", **person))
        add(
            "clock",
            "clock-" + person["id"],
            owner=person["id"],
            scope="personal" if clock["size"] == 4 else "campaign",
            **clock,
        )
    zero = read(folder / "Session_0.md").decode("utf-8-sig")
    add("session", "zero", sections=[clean(s) for s in zero.split("## ")[1:]])
    world = read(folder / "Vaelthar_Dunya_Tasarimi_V4.md").decode("utf-8-sig").split("## 15.")[0]
    places = {}
    for region, values in re.findall(r"### (\S+) — [^\n]+[\s\S]*?^- \*\*Yerler:\*\* (.+)$", world, re.M):
        places[clean(region)] = {"region": clean(region), "category": "region"}
        for part in re.split(r", (?![^()]*\))", values.strip().rstrip(".")):
            key = clean(part.split(" (")[0])
            places[key.replace("Hallwyn Manastırı", "Hallwyn")] = {"region": clean(region), "detail": clean(part)}
    for row in world.split("## 6.")[1].split("## 7.")[0].splitlines():
        if row.startswith("| **"):
            key = clean(row.split("|")[1])
            places.setdefault(key, {})["detail"] = clean(" · ".join(row.split("|")[2:-1]))
    for n, row in enumerate(world.split("## 7.")[1].split("## 8.")[0].splitlines()):
        if row.startswith("| ") and n >= 3 and not row.startswith("| Kurum"):
            add("faction", f"guild-{n}", name=clean(row.split("|")[1]), profile=clean(row))
    for part in next(s for s in world.splitlines() if s.startswith("**Çevre:**")).split("**Çevre:**")[1].split(" · "):
        key = clean(part).split()[0]
        places.setdefault(key, {})["detail"] = clean(part)
        if key in {"Saltholm", "Hallwyn", "Marrowfen"}:
            places[key]["status"] = "draft"
    for i, (key, info) in enumerate(places.items()):
        add("location", f"site-{i}", name=key, **info)
    add("concept", "currency", chime=1, mark=10, sovrel=100)
    add("item", "lease", name="Lonca kirası", monthly_chime=100)
    add("event", "opening", text=clean(zero.split("## İlk oturum kancası")[1]))
    add("rumor", "bells", text="Korvath’ta Tollrest günü kapılardan ücret alınmadığını duydum.")
    # Only this deliberately authored, public line can be learned and spoken.
    records[-1]["visibility"] = "player"
    data = json.dumps({"version": 4, "sources": sources, "records": records}, ensure_ascii=False, indent=2)
    if re.search(
        r"(?i)\b(?:velutan|atrapolis|qasar|qassar|valdren|elarwyn|aldwyn|zahirem|küllükan|kullukan|külük|alder|esin)\b",
        data,
    ):
        raise ValueError("Disallowed material")
    target = ROOT / "PROJECT" / "private" / "draskeld.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(data, encoding="utf-8")
    from collections import Counter

    print("V4", dict(Counter(r["type"] for r in records)))
    print(
        "links",
        dict(Counter(link["basis"] for p in cast for link in p["links"])),
        "clues",
        sum(len(p["clues"]) for p in cast),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
