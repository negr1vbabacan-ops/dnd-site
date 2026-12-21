"""SRD 5.2.1 (D&D 5.5e) character rules: data shape, validation and the engine hooks."""

import re
import unittest
from pathlib import Path

import srd52
from rules_room import lucky
from srd52 import BACKGROUNDS, CLASSES, EQUIPMENT, SPECIES, CharacterError, build_character

ROOT = Path(__file__).resolve().parents[1]

FIGHTER = dict(
    name="Ysra",
    species="dwarf",
    archetype="fighter",
    background="soldier",
    equipment="heavy",
    method="point_buy",
    bonus_mode="2-1",
    boost="str",
    minor="con",
    str="15",
    dex="14",
    con="13",
    int="10",
    wis="12",
    cha="8",
    class_skill_1="perception",
    class_skill_2="survival",
)


def form(**changes):
    return {**FIGHTER, **changes}


class SrdDataTests(unittest.TestCase):
    def test_only_srd_521_options_are_offered(self):
        self.assertEqual(
            set(SPECIES), {"dragonborn", "dwarf", "elf", "gnome", "goliath", "halfling", "human", "orc", "tiefling"}
        )
        self.assertEqual(len(CLASSES), 12)
        srd = {key for key, value in BACKGROUNDS.items() if value["source"] == "srd"}
        self.assertEqual(srd, {"acolyte", "criminal", "sage", "soldier"})
        self.assertEqual(
            set(srd52.ORIGIN_FEATS),
            {
                "alert",
                "magic_initiate_cleric",
                "magic_initiate_druid",
                "magic_initiate_wizard",
                "savage_attacker",
                "skilled",
            },
        )

    def test_non_srd_2024_background_names_are_not_used(self):
        names = {value["name"].lower() for value in BACKGROUNDS.values()}
        for missing in (
            "artisan",
            "charlatan",
            "entertainer",
            "farmer",
            "guard",
            "guide",
            "hermit",
            "merchant",
            "noble",
            "sailor",
            "scribe",
            "wayfarer",
        ):
            self.assertNotIn(missing, names)

    def test_vaelthar_backgrounds_follow_the_srd_shape(self):
        local = [value for value in BACKGROUNDS.values() if value["source"] == "vaelthar"]
        self.assertGreaterEqual(len(local), 8)
        for value in local:
            self.assertEqual(len(set(value["abilities"])), 3)
            self.assertTrue(set(value["abilities"]) <= set(srd52.ABILITIES))
            self.assertEqual(len(set(value["skills"])), 2)
            self.assertTrue(set(value["skills"]) <= set(srd52.SKILLS))
            self.assertIn(value["feat"], srd52.ORIGIN_FEATS)
            self.assertTrue(value["tool"] and value["summary"])

    def test_every_class_has_a_kit_and_valid_skill_list(self):
        for key, value in CLASSES.items():
            self.assertTrue(any(kit["class"] == key for kit in EQUIPMENT.values()), key)
            count, options = value["skills"]
            self.assertLessEqual(count, len(options))
            self.assertTrue(set(options) <= set(srd52.SKILLS))

    def test_attribution_is_the_srd_wording_and_is_on_the_page(self):
        self.assertIn("System Reference Document 5.2.1", srd52.ATTRIBUTION)
        self.assertIn("Creative Commons Attribution 4.0", srd52.ATTRIBUTION)
        page = (ROOT / "room.html").read_text(encoding="utf-8")
        self.assertIn('id="srd-attribution"', page)
        self.assertIn("https://creativecommons.org/licenses/by/4.0/legalcode", page)
        self.assertTrue((ROOT.parent / "SRD_ATTRIBUTION.md").exists())

    def test_no_dm_secret_words_in_player_visible_backgrounds(self):
        text = " ".join(value.get("summary", "") for value in BACKGROUNDS.values())
        for secret in ("gizli", "DM", "sır"):
            self.assertIsNone(re.search(rf"\b{secret}\b", text))


class BuildCharacterTests(unittest.TestCase):
    def test_level_one_fighter(self):
        sheet = build_character(FIGHTER)
        self.assertEqual(sheet["scores"], (17, 14, 14, 10, 12, 8))
        # d10 + Con 2 + Dwarven Toughness 1
        self.assertEqual((sheet["hp"], sheet["ac"], sheet["speed"], sheet["proficiency"]), (13, 16, 30, 2))
        self.assertEqual(sheet["skills"], ["athletics", "intimidation", "perception", "survival"])
        self.assertEqual((sheet["feats"], sheet["saves"]), (["savage_attacker"], ("str", "con")))

    def test_standard_array_and_plus_one_spread(self):
        sheet = build_character(
            form(method="standard_array", bonus_mode="1-1-1", str="15", dex="13", con="14", int="8", wis="12", cha="10")
        )
        self.assertEqual(sheet["scores"], (16, 14, 15, 8, 12, 10))
        with self.assertRaises(CharacterError):
            build_character(form(method="standard_array", str="15", dex="15"))

    def test_point_buy_budget(self):
        with self.assertRaises(CharacterError):
            build_character(form(dex="15"))  # 9+9+5+2+4+0 = 29

    def test_background_bonus_must_use_its_abilities(self):
        with self.assertRaises(CharacterError):
            build_character(form(minor="wis"))
        with self.assertRaises(CharacterError):
            build_character(form(minor="str"))

    def test_class_skills_come_from_the_class_list_and_never_repeat(self):
        with self.assertRaises(CharacterError):
            build_character(form(class_skill_2="arcana"))
        with self.assertRaises(CharacterError):
            build_character(form(class_skill_2="athletics"))  # Soldier already has it

    def test_heavy_armour_without_strength_slows_instead_of_blocking(self):
        sheet = build_character(form(str="10", boost="con", minor="dex", con="15", dex="14", wis="13"))
        self.assertLess(sheet["scores"][0], 13)
        self.assertEqual(sheet["speed"], 20)

    def test_lineage_is_required_and_changes_speed(self):
        elf = form(species="elf", lineage="wood", species_skill="insight")
        self.assertEqual(build_character(elf)["speed"], 35)
        with self.assertRaises(CharacterError):
            build_character(form(species="elf", species_skill="insight"))
        self.assertEqual(build_character(form(species="goliath", lineage="stone"))["speed"], 35)

    def test_human_gets_skillful_and_versatile_with_skilled(self):
        human = form(
            species="human",
            species_skill="stealth",
            species_feat="skilled",
            feat_skill_1="arcana",
            feat_skill_2="history",
            feat_skill_3="medicine",
        )
        sheet = build_character(human)
        self.assertEqual(sheet["feats"], ["savage_attacker", "skilled"])
        self.assertEqual(len(sheet["skills"]), 2 + 2 + 1 + 3)
        with self.assertRaises(CharacterError):
            build_character(form(species="human", species_skill="stealth", species_feat="savage_attacker"))
        with self.assertRaises(CharacterError):
            build_character({**human, "feat_skill_3": "stealth"})

    def test_unarmoured_defence_and_casters(self):
        monk = build_character(
            form(
                archetype="monk",
                equipment="monk_spear",
                background="criminal",
                boost="dex",
                minor="con",
                class_skill_1="acrobatics",
                class_skill_2="insight",
                str="8",
                dex="15",
                con="13",
                wis="15",
                int="10",
                cha="10",
            )
        )
        self.assertEqual(monk["ac"], 10 + 3 + 2)
        cleric = build_character(
            form(
                archetype="cleric",
                equipment="cleric_chain_shirt",
                background="acolyte",
                mi_cleric_cantrip_1="guidance",
                mi_cleric_cantrip_2="light",
                mi_cleric_spell="bless",
                mi_cleric_ability="wis",
                boost="wis",
                minor="cha",
                class_skill_1="history",
                class_skill_2="medicine",
                str="14",
                dex="15",
                con="13",
                int="8",
                wis="12",
                cha="10",
            )
        )
        self.assertEqual((cleric["ac"], cleric["slots"], cleric["casting"]), (13 + 2 + 2, 2, "wis"))
        self.assertEqual(cleric["spells"], ["cure_wounds"])

    def test_every_class_can_be_built(self):
        for archetype, value in CLASSES.items():
            kit = next(key for key, item in EQUIPMENT.items() if item["class"] == archetype)
            count, options = value["skills"]
            picks = [skill for skill in options if skill not in BACKGROUNDS["sage"]["skills"]][:count]
            sheet = build_character(
                form(
                    archetype=archetype,
                    equipment=kit,
                    background="sage",
                    mi_wizard_cantrip_1="light",
                    mi_wizard_cantrip_2="mage_hand",
                    mi_wizard_spell="shield",
                    mi_wizard_ability="int",
                    boost="int",
                    minor="wis",
                    **{f"class_skill_{i}": skill for i, skill in enumerate(picks, 1)},
                )
            )
            self.assertEqual(sheet["hp"], value["die"] + 1 + 1, archetype)  # Con 13 → +1, dwarf +1


class SonraTests(unittest.TestCase):
    """KR09–KR11: 4d6, Magic Initiate, Breath Weapon / Relentless data."""

    def test_roll_scores_drops_the_lowest_of_four(self):
        dice = iter([1, 6, 6, 6] * 6)
        self.assertEqual(srd52.roll_scores(lambda sides: next(dice)), [18] * 6)

    def test_rolled_method_needs_the_server_roll(self):
        rolled = [16, 14, 12, 11, 9, 7]
        ok = form(method="rolled", str="16", dex="14", con="12", int="11", wis="9", cha="7")
        self.assertEqual(build_character(ok, rolled)["base_scores"], (16, 14, 12, 11, 9, 7))
        with self.assertRaises(CharacterError):
            build_character(ok)
        with self.assertRaises(CharacterError):
            build_character({**ok, "cha": "8"}, rolled)

    def test_magic_initiate_lists_are_srd_and_choices_are_checked(self):
        self.assertIn("fire_bolt", srd52.SPELL_LISTS["wizard"]["cantrips"])
        self.assertIn("cure_wounds", srd52.SPELL_LISTS["cleric"]["level1"])
        self.assertNotIn("eldritch_blast", srd52.SPELL_LISTS["wizard"]["cantrips"])
        sage = form(
            background="sage",
            boost="con",
            minor="int",
            mi_wizard_cantrip_1="fire_bolt",
            mi_wizard_cantrip_2="light",
            mi_wizard_spell="magic_missile",
            mi_wizard_ability="int",
        )
        sheet = build_character(sage)
        self.assertEqual(sheet["spells"], ["fire_bolt"])
        self.assertEqual(sheet["spell_ability"], {"fire_bolt": "int"})
        self.assertEqual(sheet["free_casts"], {"magic_missile": 1})
        for broken in (
            {"mi_wizard_cantrip_2": "fire_bolt"},
            {"mi_wizard_spell": "cure_wounds"},
            {"mi_wizard_ability": "str"},
        ):
            with self.assertRaises(CharacterError):
                build_character({**sage, **broken})

    def test_dragonborn_and_orc_traits_reach_the_sheet(self):
        dragon = build_character(form(species="dragonborn", lineage="silver"))
        self.assertEqual((dragon["breath"], dragon["resistance"]), ("cold", "cold"))
        self.assertTrue(build_character(form(species="orc"))["relentless"])
        self.assertFalse(build_character(FIGHTER)["relentless"])


class EngineTraitTests(unittest.TestCase):
    def test_halfling_luck_rerolls_only_natural_ones(self):
        halfling = {"species": "halfling", "edition": "srd-5.2.1"}
        self.assertEqual(lucky(halfling, 1, lambda: 14), 14)
        self.assertEqual(lucky(halfling, 2, lambda: 14), 2)
        self.assertEqual(lucky({"species": "human", "edition": "srd-5.2.1"}, 1, lambda: 14), 1)


class CampaignRestTests(unittest.TestCase):
    def test_safe_campaign_rest_is_a_long_rest_for_daily_uses(self):
        from v4_turn import resting

        sheet = build_character(form(species="dragonborn", lineage="red"))
        pc = {
            "hp": 3,
            "max_hp": sheet["hp"],
            "slots": 0,
            "dead": False,
            "breath": 0,
            "relentless": False,
            "free_casts": {},
        }
        resting(pc, "inn", sheet)
        self.assertEqual((pc["hp"], pc["breath"]), (sheet["hp"], 2))
        pc["breath"] = 0
        resting(pc, "road", sheet)  # unsafe: no Long Rest
        self.assertEqual(pc["breath"], 0)


if __name__ == "__main__":
    unittest.main()
