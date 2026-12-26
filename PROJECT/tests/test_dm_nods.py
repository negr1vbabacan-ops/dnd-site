"""DM'in onay sesleri: bir kez üretilir, sonra diskten gelir; kota ve oyunu bekletme yok."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import dm_nods

WAV = (Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes()


class DmNodTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(dm_nods, "FOLDER", Path(folder.name) / "dm-nods")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_nod_is_made_once_and_then_read_from_disk(self):
        speak = AsyncMock(return_value=WAV)
        nods = dm_nods.DmNods(speak)
        self.assertIsNone(nods.ready(0, "Charon"))
        asyncio.run(nods.make(0, "Charon"))
        self.assertTrue(nods.ready(0, "Charon").startswith(b"RIFF"))
        self.assertIsNone(nods.ready(0, "Kore"), "anlatıcı değişirse eski sesle onay verilmez")
        self.assertEqual(speak.await_args.args, ((("dm", "Hı hı."),), "Charon"))
        self.assertTrue(dm_nods.DmNods(speak).ready(0, "Charon"), "sunucu yeniden açılınca da hazır")
        self.assertEqual(speak.await_count, 1)

    def test_a_second_nod_waits_a_minute_and_a_failure_saves_nothing(self):
        speak = AsyncMock(return_value=None)
        nods = dm_nods.DmNods(speak)
        asyncio.run(nods.make(0, "Charon"))
        asyncio.run(nods.make(1, "Charon"))
        self.assertEqual(speak.await_count, 1)
        self.assertIsNone(nods.ready(0, "Charon"))
