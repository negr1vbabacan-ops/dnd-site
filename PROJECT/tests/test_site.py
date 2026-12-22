"""Oyuncu vitrini (/dunya): yalnız oyuncuya açık içerik servis edilir ve DM sırrı sızmaz."""

import importlib.util
import re
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_DIR = Path(__file__).resolve().parents[1]
ROOT = PROJECT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import eval_adapter  # noqa: E402

from game_store import GameStore  # noqa: E402
from room_app import SITE_DIR, create_app  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))  # build_wiki_site harita yerlerini yanındaki modülden okur
spec = importlib.util.spec_from_file_location("build_wiki_site", ROOT / "tools" / "build_wiki_site.py")
build_wiki_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_wiki_site)

#: DM_SECRETS ve karakter geçmişlerinden gelen, oyuncu sayfasında asla geçmeyecek adlar.
EXTRA_SECRETS = (
    "torvald",
    "thrain",
    "ysolde",
    "kettlebrook",
    "kip dorrel",
    "vael-keth",
    "çivi",
    "dm_secrets",
    "gorunurluk",
    "kıdemli dm",
    "dm-",
)


def site_files():
    return [p for p in SITE_DIR.rglob("*") if p.is_file()]


class SiteContentTests(unittest.TestCase):
    def test_site_exists_and_has_no_dm_pages(self):
        self.assertTrue((SITE_DIR / "index.html").is_file())
        self.assertTrue((SITE_DIR / "wiki" / "index.html").is_file())
        self.assertFalse((SITE_DIR / "wiki" / "dm").exists())
        self.assertFalse([p for p in site_files() if p.name.startswith("dm-")])
        self.assertFalse([p for p in site_files() if p.suffix.lower() in {".md", ".json", ".py", ".sqlite", ".db"}])

    def test_no_dm_secret_or_old_canon_name_in_any_page(self):
        problems = []
        for path in site_files():
            if path.suffix != ".html" and path.suffix != ".css":
                continue
            text = path.read_text(encoding="utf-8")
            for issue in eval_adapter.check_player_text(text):
                problems.append(f"{path.relative_to(SITE_DIR)}: {issue}")
            low = text.lower()
            for secret in EXTRA_SECRETS:
                if secret in low:
                    problems.append(f"{path.relative_to(SITE_DIR)}: {secret}")
        self.assertEqual(problems, [])

    def test_internal_links_resolve_and_never_point_to_dm_pages(self):
        broken = []
        for path in site_files():
            if path.suffix != ".html":
                continue
            for url in re.findall(r'(?:href|src)="([^"]+)"', path.read_text(encoding="utf-8")):
                if url.startswith(("http", "/", "#", "mailto:")):
                    continue
                target = (path.parent / url.split("#")[0]).resolve()
                if not target.is_file() or SITE_DIR.resolve() not in target.parents:
                    broken.append(f"{path.relative_to(SITE_DIR)} -> {url}")
        self.assertEqual(broken, [])

    def test_every_page_links_to_the_game_table(self):
        for name in ("index.html", "dunya.html", "bolgeler.html", "karakterler.html", "oturumlar.html"):
            self.assertIn('href="/">Masaya katıl', (SITE_DIR / name).read_text(encoding="utf-8"), name)


class SiteServingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        app = create_app(GameStore(Path(self.directory.name) / "site.sqlite"), {"onur": "a", "guest": "b"})
        self.client = TestClient(app, base_url="http://localhost")
        self.client.__enter__()
        self.addCleanup(lambda: self.client.__exit__(None, None, None))

    def test_pages_are_served_with_safe_headers(self):
        home = self.client.get("/dunya/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Masaya katıl", home.text)
        self.assertIn("default-src 'none'", home.headers["content-security-policy"])
        self.assertEqual(home.headers["x-content-type-options"], "nosniff")
        self.assertEqual(self.client.get("/dunya/wiki/dunya/vaelthar.html").status_code, 200)
        self.assertEqual(self.client.get("/dunya/site.css").status_code, 200)

    def test_3d_map_is_served_and_loads_only_from_here(self):
        page = self.client.get("/harita/")
        self.assertEqual(page.status_code, 200)
        policy = page.headers["content-security-policy"]
        self.assertIn("default-src 'none'; script-src 'self'", policy)
        self.assertNotIn("unsafe", policy)
        self.assertNotIn("http", policy)
        self.assertEqual(self.client.get("/harita/veri/yerler.json").status_code, 200)
        self.assertEqual(self.client.get("/room-map.js").status_code, 200)
        self.assertEqual(self.client.get("/art/world-map-veradan.jpg").status_code, 200)
        self.assertEqual(self.client.get("/harita/%2e%2e/room_app.py").status_code, 404)

    def test_map_text_holds_no_dm_secret(self):
        text = (PROJECT_DIR / "harita" / "veri" / "yerler.json").read_text(encoding="utf-8")
        self.assertEqual(eval_adapter.check_player_text(text), [])
        self.assertEqual([secret for secret in EXTRA_SECRETS if secret in text.lower()], [])

    def test_game_page_is_unchanged_and_dm_or_traversal_paths_404(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        for path in (
            "/dunya/wiki/dm/dm-corwin-thaxter.html",
            "/dunya/wiki/dm/index.html",
            "/dunya/../room_app.py",
            "/dunya/%2e%2e/room_app.py",
            "/dunya/..%2froom_app.py",
            "/dunya/wiki/dunya/../../../room_app.py",
        ):
            self.assertEqual(self.client.get(path).status_code, 404, path)


class WikiBuilderTests(unittest.TestCase):
    def _wiki(self, root: Path, player_body: str):
        (root / "dunya").mkdir(parents=True)
        (root / "dm").mkdir()
        (root / "dunya" / "acik.md").write_text(
            f"---\nbaslik: Açık\nslug: acik\nkategori: dunya\ngorunurluk: player\n---\n\n# Açık\n\n{player_body}\n",
            encoding="utf-8",
        )
        (root / "dm" / "gizli.md").write_text(
            "---\nbaslik: Gizli\nslug: gizli\nkategori: dm\ngorunurluk: dm\n---\n\n# Gizli\n\nSır.\n", encoding="utf-8"
        )

    def test_dm_pages_are_never_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            wiki, out = Path(tmp) / "wiki", Path(tmp) / "out"
            self._wiki(wiki, "Merhaba **dünya**.")
            written = build_wiki_site.build(wiki, out)
            self.assertEqual(written, ["dunya/acik"])
            self.assertFalse((out / "wiki" / "dm").exists())
            self.assertNotIn("Sır", "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html")))

    def test_player_page_linking_to_a_dm_page_fails_the_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            wiki, out = Path(tmp) / "wiki", Path(tmp) / "out"
            self._wiki(wiki, "Bkz. [gizli](../dm/gizli.md).")
            with self.assertRaises(SystemExit):
                build_wiki_site.build(wiki, out)


if __name__ == "__main__":
    unittest.main()
