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

from world_map_places import LANDS, PLACES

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


def on_map(kat: str, slug: str, page: str) -> str:
    """Haritada yeri olan sayfanın başlığı altına 3B haritadaki noktasına giden bağlantı koyar."""
    lands = {name.lower() for name in LANDS}
    target = (
        slug if slug in lands else f"yer-{slug}" if slug in {p[0] for p in PLACES} else "" if slug == "kita" else None
    )
    if kat != "mekanlar" or target is None:
        return page
    link = f'/harita/#{target}' if target else "/harita/"
    return page.replace("</h1>\n", f'</h1>\n<p class="on-map"><a href="{link}">3B haritada gör</a></p>\n', 1)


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
        "<p>Masada ve oturumlar arasında bakabileceğin dünya bilgisi. Her sayfa taslaktır; oynadıkça değişir.</p>",
        '<p class="on-map"><a href="/harita/">3B haritayı aç</a></p>',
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
