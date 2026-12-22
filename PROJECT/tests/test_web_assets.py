"""Durağan dosyalar: sürümlü adres, sıkıştırma, WebP; değişmeyen masada boş yanıt."""

import asyncio
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import voice_output
import web_assets
from fastapi.testclient import TestClient

from game_store import GameStore, Scene
from room_app import create_app

WEBP = {"accept": "image/avif,image/webp,*/*"}


class WebAssetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = GameStore(Path(folder.name) / "room.sqlite")
        app = create_app(self.store, {"onur": "host", "guest": "friend"})
        self.client = TestClient(app, base_url="http://localhost")
        self.friend = TestClient(app, base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.addCleanup(self.friend.close)

    def test_page_names_every_script_and_style_by_content_and_they_are_kept(self):
        page = self.client.get("/")
        self.assertEqual(page.headers["cache-control"], "no-store")
        urls = re.findall(r'(?:src|href)="(/(?:room|fonts)[^"]+)"', page.text)
        self.assertGreater(len(urls), 14)
        for url in urls:
            self.assertRegex(url, r"\?v=[0-9a-f]{12}$")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertIn("immutable", response.headers["cache-control"], url)

    def test_world_pages_share_the_games_pictures(self):
        page = self.client.get("/dunya/bolgeler.html")
        self.assertEqual(page.headers["cache-control"], "no-cache")
        urls = re.findall(r"/art/scene-[^\"')]+", page.text)
        self.assertTrue(urls)
        self.assertTrue(all("?v=" in url for url in urls), urls)
        self.assertEqual(self.client.get("/dunya/../room_app.py").status_code, 404)

    def test_nothing_animates_by_repainting_the_whole_screen(self):
        # Kıvılcımlar background-position ile oynarken ekran kartsız ölçümde ana sayfa 3 kare/sn'ye düşüyordu.
        css = (web_assets.ROOT / "room.css").read_text(encoding="utf-8")
        for frames in re.findall(r"@keyframes [\w-]+ \{(?:[^{}]*\{[^{}]*\})+", css):
            self.assertNotIn("background-position", frames)

    def test_old_or_plain_address_is_never_kept_forever(self):
        self.assertEqual(self.client.get("/room.js?v=000000000000").headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/room.js").headers["cache-control"], "no-store")
        self.assertNotIn("immutable", self.client.get("/art/img-13.jpg").headers["cache-control"])

    def test_changed_picture_changes_the_stylesheet_address(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "art").mkdir()
            (root / "art" / "x.jpg").write_bytes(b"one")
            (root / "room.css").write_text("a { background: url('/art/x.jpg'); }", encoding="utf-8")
            with patch.object(web_assets, "ROOT", root):
                before = web_assets.versioned('<link href="/room.css">')
                (root / "art" / "x.jpg").write_bytes(b"other")
                self.assertNotEqual(web_assets.versioned('<link href="/room.css">'), before)
                (root / "art" / "x.webp").write_bytes(b"small")
                self.assertIn("?v=", web_assets.versioned('<img src="/art/x.jpg">'))
        self.assertEqual(web_assets.versioned('"/art/missing.jpg"'), '"/art/missing.jpg"')

    def test_text_is_compressed_only_for_browsers_that_ask(self):
        packed = self.client.get("/room.css", headers={"accept-encoding": "gzip"})
        plain = self.client.get("/room.css", headers={"accept-encoding": "identity"})
        self.assertEqual(packed.headers["content-encoding"], "gzip")
        self.assertNotIn("content-encoding", plain.headers)
        self.assertEqual(packed.text, plain.text)
        self.assertLess(int(packed.headers["content-length"]), len(plain.content) / 3)
        self.assertEqual(self.client.get("/", headers={"accept-encoding": "gzip"}).headers["content-encoding"], "gzip")
        art = self.client.get("/art/img-13.jpg", headers={"accept-encoding": "gzip"})
        self.assertNotIn("content-encoding", art.headers)

    def test_webp_goes_only_to_browsers_that_accept_it(self):
        full = self.client.get("/art/scene-alley.jpg", headers=WEBP)
        card = self.client.get("/art/scene-alley.jpg?w=640", headers=WEBP)
        plain = self.client.get("/art/scene-alley.jpg", headers={"accept": "image/jpeg"})
        self.assertEqual((full.headers["content-type"], plain.headers["content-type"]), ("image/webp", "image/jpeg"))
        self.assertEqual(full.headers["vary"], "Accept")
        self.assertLess(len(card.content), len(full.content) / 3)
        self.assertLess(len(full.content), len(plain.content))
        with patch.object(
            web_assets, "_art_files", lambda path: [path, path.with_suffix(".none"), path.with_suffix(".no")]
        ):
            self.assertEqual(
                self.client.get("/art/scene-alley.jpg", headers=WEBP).headers["content-type"], "image/jpeg"
            )

    def test_unchanged_table_answers_empty_and_any_change_answers_in_full(self):
        self.client.post("/api/join", json={"code": "host"})
        first = self.client.get("/api/state")
        tag = {"if-none-match": first.headers["etag"]}
        again = self.client.get("/api/state", headers=tag)
        self.assertEqual((again.status_code, again.content), (304, b""))
        self.assertEqual(again.headers["cache-control"], "no-store")
        self.friend.post("/api/join", json={"code": "friend"})
        self.friend.get("/api/state")
        self.assertEqual(self.client.get("/api/state", headers=tag).status_code, 200)
        # Etiket başka koltuğun görünümünü asla doğrulamaz.
        self.assertEqual(self.friend.get("/api/state", headers=tag).status_code, 200)

    def test_shared_read_sees_a_write_made_inside_it(self):
        scene = Scene("vaelthar", "shared", "session", "alley")
        opened = []
        connect = self.store._connect
        with patch.object(self.store, "_connect", side_effect=lambda: opened.append(1) or connect()):
            with self.store.snapshot():
                before = self.store.state_version()
                self.store.state_version()
                self.assertEqual(len(opened), 1)
                self.store.create_scene(
                    scene,
                    visible_to=("onur",),
                    active_player="onur",
                    hp=5,
                    armor_class=10,
                    attack_modifier=2,
                    damage_on_hit=1,
                )
                self.assertGreater(self.store.state_version(), before)
                self.assertEqual(self.store.view(scene, "onur")["hp"], 5)
            self.store.state_version()
        self.assertEqual(len(opened), 3)  # ortak okuma, yazma, blok bittikten sonraki okuma


class PooledVoiceClientTests(unittest.TestCase):
    def test_one_client_per_loop_with_room_for_a_slow_clip(self):
        async def pair():
            first, second = voice_output.pooled_client(), voice_output.pooled_client()
            await first.aclose()
            return first, second, voice_output.pooled_client()

        first, second, reopened = asyncio.run(pair())
        self.assertIs(first, second)
        self.assertIsNot(first, reopened)
        self.assertGreater(first.timeout.read, 10)


if __name__ == "__main__":
    unittest.main()
