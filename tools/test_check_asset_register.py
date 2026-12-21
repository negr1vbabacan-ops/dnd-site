"""check_asset_register: kayıtsız varlık ve lisanssız bağımlılık yakalama."""

import json
import unittest

import check_asset_register as car

REG = {
    "varliklar": [
        {
            "id": "a",
            "kategori": "font",
            "ad": "A",
            "kayit_tarihi": "2026-12-21",
            "kaynak_url": "u",
            "yaratici": "x",
            "lisans": "OFL-1.1",
            "ticari_kullanim": "evet",
            "atif_gerekli": "evet",
            "dosyalar": ["fonts/*.woff2"],
            "durum": "tamam",
        },
        {
            "id": "p",
            "kategori": "dependency",
            "ad": "fastapi",
            "kayit_tarihi": "2026-12-21",
            "kaynak_url": "u",
            "yaratici": "x",
            "lisans": "MIT",
            "ticari_kullanim": "evet",
            "atif_gerekli": "hayir",
            "dosyalar": [],
            "durum": "tamam",
            "paket": "fastapi",
        },
        {
            "id": "m",
            "kategori": "model",
            "ad": "M",
            "kayit_tarihi": "2026-12-21",
            "kaynak_url": "u",
            "yaratici": "x",
            "lisans": "CPML",
            "ticari_kullanim": "hayir",
            "atif_gerekli": "evet",
            "dosyalar": [],
            "durum": "sorunlu",
        },
    ]
}


class AssetRegisterTests(unittest.TestCase):
    def test_clean(self):
        errors, problems = car.check(REG, ["fonts/a.woff2", "x.py"], {"fastapi": "r.txt"})
        self.assertEqual(errors, [])
        self.assertEqual([p["id"] for p in problems], ["m"])

    def test_unregistered_asset_and_package(self):
        errors, _ = car.check(REG, ["art/new.jpg"], {"fastapi": "r", "evilpkg": "r"})
        text = "\n".join(errors)
        self.assertIn("KAYITSIZ VARLIK: art/new.jpg", text)
        self.assertIn("LİSANSSIZ BAĞIMLILIK: evilpkg", text)

    def test_unknown_license_must_be_flagged(self):
        bad = json.loads(json.dumps(REG))
        bad["varliklar"][0]["lisans"] = "bilinmiyor"
        errors, _ = car.check(bad, [], {"fastapi": "r"})
        self.assertTrue(any("lisans bilinmiyor" in e for e in errors))

    def test_real_register_is_consistent(self):
        register = json.loads(car.REGISTER.read_text(encoding="utf-8"))
        errors, _ = car.check(register, car.tracked_files(), car.requirement_names())
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
