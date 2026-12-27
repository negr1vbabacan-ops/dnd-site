"""Vaelthar wiki taslaklarından (Beyin/wiki) oyuncuya açık statik HTML üretir.

Kullanım:  python3 tools/build_wiki_site.py <wiki_dizini> [<çıktı_dizini>]

Yalnız ``gorunurluk: player`` sayfalar işlenir. ``dm`` sayfalar okunur ama hiçbir çıktıya girmez; bir
oyuncu sayfası DM sayfasına bağlanıyorsa üretim hata verir. Kaynak md dosyaları depoda yoktur (DM
sayfalarıyla aynı klasörde durur); depoya yalnız üretilmiş HTML girer: PROJECT/site/wiki/.
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

import world_map_geometry as geo
from build_world_map import drawn, heights
from world_map_places import JOURNEYS, KINDS, LANDS, PLACES, SCENES

KAT = {
    "dunya": "Dünya",
    "tarih": "Tarih",
    "mekanlar": "Mekanlar",
    "gruplar": "Gruplar ve inançlar",
    "kisiler": "Kişiler",
}
PAGE = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} · Vaelthar</title>
  <link rel="stylesheet" href="{root}site.css">
</head>
<body>
  <header class="site-header">
    <nav class="nav" aria-label="Ana menü">
      <a class="brand" href="{root}index.html"><img src="{root}img/16.jpg" alt="">VAELTHAR</a>
      <div class="nav-links">
        <a class="link" href="{root}index.html">Ana Sayfa</a>
        <a class="link" href="{root}dunya.html">Dünya</a>
        <a class="link" href="{root}bolgeler.html">Bölgeler</a>
        <a class="link" href="/harita/">Harita</a>
        <a class="link" href="{root}karakterler.html">Karakterler</a>
        <a class="link" href="{root}oturumlar.html">Oturum Notları</a>
        <a class="link" href="{root}wiki/index.html" aria-current="page">Wiki</a>
      </div>
      <a class="link join" href="/">Masaya katıl</a>
    </nav>
  </header>
  <main class="{cls}">
{body}
  </main>
</body>
</html>
"""


def parse(path: Path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None
    head, _, body = text[4:].partition("\n---\n")
    meta = {}
    for line in head.splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"')
    return meta, body.strip("\n")


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)

    def link(m):
        url = m.group(2)
        if url.endswith(".md") or ".md#" in url:
            url = url.replace(".md", ".html", 1)
        return f'<a href="{url}">{m.group(1)}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)


def render(body: str) -> str:
    out: list[str] = []
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("#"):
            level = min(len(line) - len(line.lstrip("#")), 4)
            out.append(f"<h{level}>{inline(line.lstrip('#').strip())}</h{level}>")
            i += 1
        elif line.strip() == "---":
            out.append("<hr>")
            i += 1
        elif line.startswith(">"):
            block = []
            while i < len(lines) and lines[i].startswith(">"):
                block.append(inline(lines[i].lstrip("> ").strip()))
                i += 1
            out.append("<blockquote>" + "<br>".join(block) + "</blockquote>")
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, rest = rows[0], [r for r in rows[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
            table = "<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
            table += "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rest)
            out.append(table + "</tbody></table>")
        elif re.match(r"\s*(?:[-*]\s|\d+\.\s)", line):
            ordered = bool(re.match(r"\s*\d+\.\s", line))
            tag = "ol" if ordered else "ul"
            items = []
            while i < len(lines) and re.match(r"\s*(?:[-*]\s|\d+\.\s)", lines[i]):
                items.append(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", lines[i]))
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"(#|>|\||---$|\s*[-*]\s|\s*\d+\.\s)", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append("<p>" + inline(" ".join(para)) + "</p>")
    return "\n".join(out)


def journeys(slug: str) -> list[tuple[str, str]]:
    """Haritadaki yürüyüş süreleri, yakından uzağa."""
    names = {place[0]: place[1] for place in PLACES}
    found = [(n, b if a == slug else a) for a, b, n in JOURNEYS if slug in (a, b)]
    words = {0.2: "4 saat", 0.5: "yarım gün"}
    sea = {"rothek"}
    return [
        (names[to] + (" (deniz yolu)" if sea & {to, slug} else ""), words.get(n, f"{n} gün")) for n, to in sorted(found)
    ]


def on_map(kat: str, slug: str, page: str) -> str:
    """Haritada yeri olan sayfaya kenar kutusu koyar: haritadan kesit, tür, toprak, yol süreleri, 3B bağlantı."""
    place = next((p for p in PLACES if p[0] == slug), None)
    land = next((name for name in LANDS if name.lower() == slug), None)
    if kat != "mekanlar" or not (place or land or slug == "kita"):
        return page
    picture, box, pin, facts, roads, art = "world-map", (0, 0, geo.WIDTH, geo.HEIGHT), "", [], [], ""
    link, name = "/harita/", land or (place[1] if place else "Vaelthar")
    if place or land:
        left, top, wide = geo.CLOSE_UPS[land or place[2]]
        tall = wide * geo.HEIGHT / geo.WIDTH
        picture, box, link = f"world-map-{(land or place[2]).lower()}", (left, top, wide, tall), f"/harita/#{slug}"
    x, y, w, h = view = box
    if place:
        px, py = drawn(*place[4], heights())
        w, h = 230, 150
        x, y = min(max(px - w / 2, box[0]), box[0] + box[2] - w), min(max(py - h / 2, box[1]), box[1] + box[3] - h)
        view, link = (x, y, w, h), f"/harita/#yer-{slug}"
        pin = f'<circle cx="{px:.1f}" cy="{py:.1f}" r="13"/>'
        facts = [("Tür", KINDS[place[3]]), ("Bölge", f'<a href="{place[2].lower()}.html">{place[2]}</a>')]
        roads = journeys(slug)
    elif land:
        facts = [
            (
                "Başkent",
                next(
                    f'<a href="{p[0]}.html">{p[1]}</a>'
                    for p in PLACES
                    if p[2] == land and p[5] == 1 and p[3] != "liman"
                ),
            )
        ]
    scene = SCENES.get(slug) or (LANDS[land][3] if land else "")
    if scene:
        art = f'<img class="place-art" src="/art/scene-{scene}.jpg" alt="" width="1600" height="900">\n'

    def table(rows: list[tuple[str, str]]) -> str:
        return f"<dl>{''.join(f'<dt>{key}</dt><dd>{value}</dd>' for key, value in rows)}</dl>" if rows else ""

    lists = table(facts) + ("<h2>Yürüyerek yol</h2>" + table(roads) if roads else "")
    aside = (
        f'<aside class="place-box" aria-label="{name}, haritada">'
        f'<a class="place-map" href="{link}"><svg viewBox="{view[0]:.1f} {view[1]:.1f} {view[2]:.1f} {view[3]:.1f}" aria-hidden="true">'
        f'<image href="/art/{picture}.jpg" x="{box[0]}" y="{box[1]}" width="{box[2]}" height="{box[3]:g}"/>{pin}</svg>'
        f"<span>3B haritada gör</span></a>{lists}</aside>\n"
    )
    title, rest = page.split("</h1>\n", 1)
    # önce yeri anlatan paragraf, sonra kutu: telefonda kutu metnin önüne geçmesin
    intro = re.match(r"(?:<p>.*?</p>\n){0,2}", rest, re.S).group()
    return f"{art}{title}</h1>\n{intro}{aside}{rest[len(intro) :]}"


def lands_row() -> str:
    """Wiki girişindeki altı toprak kartı ve harita bağlantısı."""
    cards = "".join(
        f'<a href="mekanlar/{name.lower()}.html"><img src="/art/scene-{art}.jpg?w=640" alt="" loading="lazy"><strong>{name}</strong><span>{about}</span></a>'
        for name, (about, _arc, _size, art) in LANDS.items()
    )
    return (
        '<a class="map-banner" href="/harita/"><img src="/art/world-map.jpg" alt="" width="1600" height="1000">'
        f"<strong>3B haritayı aç</strong><span>Kıtayı döndür, yakınlaş, {len(PLACES)} yeri gez</span></a>\n"
        f'<h2>Altı bölge</h2>\n<div class="land-row">{cards}</div>'
    )


def build(wiki_dir: Path, out_dir: Path) -> list[str]:
    pages = {}
    private = set()
    for path in sorted(wiki_dir.glob("*/*.md")):
        parsed = parse(path)
        if not parsed:
            continue
        meta, body = parsed
        key = (path.parent.name, path.stem)
        if meta.get("gorunurluk") != "player" or path.parent.name not in KAT:
            private.add(key)
            continue
        body = re.sub(r"\n\*Kaynak:.*\*\s*$", "", body.strip())
        # Geri bağlantılar yazarın aracıdır; okuyana sayfanın sonunda uzun bir ad yığını olarak görünmez.
        body = re.sub(r"\n---\n\*\*Bu sayfaya bağlananlar:\*\*[^\n]*", "", body)
        pages[key] = (meta.get("baslik", path.stem), body)
    for (kat, slug), (_, body) in pages.items():
        for url in re.findall(r"\]\(([^)\s]+\.md)(?:#[^)]*)?\)", body):
            target = (Path(kat) / url).as_posix()
            parts = [p for p in target.split("/") if p != "."]
            stack = []
            for part in parts:
                stack.append(part) if part != ".." else stack.pop()
            dest = (stack[-2], stack[-1][:-3]) if len(stack) >= 2 else (kat, stack[-1][:-3])
            if dest in private or dest not in pages:
                raise SystemExit(f"{kat}/{slug}: oyuncu sayfasından yayında olmayan sayfaya bağlantı: {url}")
    wiki_out = out_dir / "wiki"
    for old in wiki_out.glob("*/*.html") if wiki_out.exists() else []:
        old.unlink()
    written = []
    for (kat, slug), (title, body) in sorted(pages.items()):
        target = wiki_out / kat / f"{slug}.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            PAGE.format(title=html.escape(title), root="../../", cls="wiki", body=on_map(kat, slug, render(body))),
            encoding="utf-8",
        )
        written.append(f"{kat}/{slug}")
    index = [
        "<h1>Wiki</h1>",
        "<p>Oynarken ya da sonra bakabileceğin dünya bilgisi. Hepsini okuman gerekmez; merak ettiğine tıkla.</p>",
        lands_row(),
    ]
    for kat, label in KAT.items():
        items = sorted(((t, s) for (k, s), (t, _) in pages.items() if k == kat), key=lambda x: x[0].lower())
        if items:
            index.append(
                f"<h2>{label}</h2><ul>"
                + "".join(f'<li><a href="{kat}/{s}.html">{html.escape(t)}</a></li>' for t, s in items)
                + "</ul>"
            )
    page = PAGE.format(title="Wiki", root="../", cls="wiki wiki-index", body="\n".join(index))
    (wiki_out / "index.html").write_text(page, encoding="utf-8")
    return written


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    wiki = Path(argv[0])
    out = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / "PROJECT" / "site"
    written = build(wiki, out)
    print(f"{len(written)} oyuncu sayfası üretildi: {out / 'wiki'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
