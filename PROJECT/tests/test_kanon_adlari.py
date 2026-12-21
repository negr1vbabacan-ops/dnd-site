"""Eski kanon adları ve yılı oyuncuya ya da DM istemine giden metinde kalmasın.

Kararlar: KN01/DX01 (1328 KS), KN03/DX02 (Veradan, Caerwen, Hallwyn),
KN08 (Zahirem -> Marhaal), KN17 (Küllükan -> Ashkin, Maro Külük -> Maro Ashek),
KN18 (Alder -> Esker).
"""

import importlib.util
import json
import re
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parent

OLD_NAMES = re.compile(
    r"\b(?:valdren|elarwyn|aldwyn|zahirem|küllükan|kullukan|maro külük|alder)\w*",
    re.IGNORECASE,
)
OLD_YEAR = re.compile(r"(?:Solan Taçlar(?: Çağı)?\s*212|\b212\.\s*yıl|\b212\s*KS)", re.IGNORECASE)

# Adların yasak listesini tutan dosyalar kendi içinde eski adı yazmak zorunda.
LIST_FILES = {"eval_adapter.py"}


def player_and_prompt_files():
    """Oyuncuya giden ya da DM istemine giren metin dosyaları."""
    files = list((PROJECT / "WORLDS" / "vaelthar").glob("*"))
    files += [p for p in PROJECT.glob("*.py") if p.name not in LIST_FILES]
    files += list(PROJECT.glob("*.js")) + list(PROJECT.glob("*.html"))
    files += list((PROJECT / "eval_scenarios").glob("*.json"))
    private = PROJECT / "private" / "draskeld.json"
    if private.exists():
        files.append(private)
    return [p for p in files if p.is_file()]


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OldCanonNamesTest(unittest.TestCase):
    def test_player_and_prompt_files_have_no_old_names_or_year(self):
        files = player_and_prompt_files()
        names = {p.name for p in files}
        self.assertTrue({"PUBLIC_LORE.md", "v4_world_lore.py", "room.html", "KARANLIK_GECIT.md"} <= names)
        problems = []
        for path in files:
            text = path.read_text(encoding="utf-8")
            for match in OLD_NAMES.finditer(text):
                problems.append(f"{path.relative_to(ROOT)}: {match.group(0)}")
            for match in OLD_YEAR.finditer(text):
                problems.append(f"{path.relative_to(ROOT)}: {match.group(0)}")
        hint = (
            "\nYerel PROJECT/private/draskeld.json eski adlarla üretilmiş. Yeniden üret: "
            "python tools/build_draskeld.py <girdi klasörü> (gitignore'lı, depoya girmez)."
        )
        self.assertEqual(problems, [], hint if problems else None)

    def test_v4_player_sections_have_no_old_names_or_year(self):
        # §15 çakışma tablosu eski adları kayıt için tutar; build_draskeld de V4'ü §15'e kadar okur.
        text = (ROOT / "docs" / "Vaelthar_Dunya_Tasarimi_V4.md").read_text(encoding="utf-8").split("## 15.")[0]
        self.assertEqual(OLD_NAMES.findall(text), [])
        self.assertEqual(OLD_YEAR.findall(text), [])

    def test_calendar_and_era(self):
        import v4_world_lore

        self.assertEqual(v4_world_lore.BASE_YEAR, 1328)
        self.assertEqual(v4_world_lore.format_vaelthar_date(0), "1328 KS · Kış · Frostwake 1")
        self.assertEqual(v4_world_lore.format_vaelthar_era(0), "Solan Taçlar Çağı 82. yıl")
        for day in (0, 359, 360, 4000):
            self.assertIsNone(OLD_YEAR.search(v4_world_lore.format_vaelthar_date(day)))

    def test_public_lore_region_centres(self):
        text = (PROJECT / "WORLDS" / "vaelthar" / "PUBLIC_LORE.md").read_text(encoding="utf-8")
        for row in (
            "Veradan · Aurelion",
            "Skarvheim · Hrafnvik",
            "Caerwen · Lethariel",
            "Asterion · Astravel",
            "Mirzahar · Marhaal",
            "Drael · Ashkeld",
        ):
            self.assertIn(row, text)

    def test_book_importer_renames_with_turkish_suffixes(self):
        build = load_tool("build_draskeld")
        cases = {
            "Valdren'de": "Veradan'da",
            "Valdrenli": "Veradanlı",
            "Elarwyn'den": "Caerwen'den",
            "Aldwyn Manastırı'na": "Hallwyn Manastırı'na",
            "Zahirem'e": "Marhaal'a",
            "Küllükan'ın": "Ashkin'in",
            "Küllükanlar": "Ashkinler",
            "Maro Külük'ün": "Maro Ashek'in",
            "Corwin Alder": "Corwin Esker",
            "Aldersgate": "Aldersgate",
        }
        for old, new in cases.items():
            self.assertEqual(build.clean(old), new, old)

    def test_live_narration_filter_rejects_old_names(self):
        from eval_adapter import check_player_text

        self.assertEqual(check_player_text("Veradan'da Ashkin bir tüccar, Esker adını kullanıyor."), [])
        for text, term in (
            ("Valdren'e vardınız.", "valdren"),
            ("Zahirem limanı", "zahirem"),
            ("Corwin Alder", "alder"),
            ("Maro Külük bekliyor", "maro külük"),
        ):
            self.assertIn(f"old_canon_name:{term}", check_player_text(text))


class SeverinVaskProfileTest(unittest.TestCase):
    """KN11 / KN19: profil yalnız oyuncuya açık yüzü taşır; DM katmanı repoya girmez."""

    DM_ONLY = re.compile(
        r"\b(?:oren|emric|rızasız|yasadışı|büyük kaynak|soy tanıkları|aurelion|dm_secrets)\b", re.IGNORECASE
    )

    def test_profile_is_player_safe(self):
        from eval_adapter import check_player_text
        from npc_profiles import load_profiles

        record = load_profiles()["npc_severin_vask"]
        self.assertEqual(record["name"], "Severin Vask")
        self.assertEqual(record["visibility"], "player")
        text = json.dumps(record, ensure_ascii=False)
        self.assertIn("Vask hanesinden", text)
        self.assertIsNone(self.DM_ONLY.search(text))
        self.assertEqual(check_player_text(text), [])

    def test_profile_reaches_dm_brief_without_voice_keys(self):
        from npc_profiles import active_profiles
        from voice_output import profile

        brief = active_profiles(["npc_severin_vask"])["npc_severin_vask"]
        self.assertNotIn("delivery", brief)
        self.assertNotIn("voice_preset", brief)
        self.assertTrue(profile("npc_severin_vask").get("fish_voice"))


if __name__ == "__main__":
    unittest.main()
