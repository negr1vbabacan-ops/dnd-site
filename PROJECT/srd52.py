"""D&D 5.5e (2024) character rules, taken only from SRD 5.2.1 (CC-BY-4.0).

Bu modül karakter yaratma kurallarının **tek kaynağıdır** (KR01). İçerik yalnız
SRD 5.2.1'de bulunan species, class, background ve origin feat'lerden gelir
(YH07). SRD'de olmayan 2024 background'larının yerine Vaelthar'a özgü, SRD
yapısına (3 ability, 1 origin feat, 2 skill, 1 tool) uyan background'lar vardır.

Atıf: ``ATTRIBUTION`` sitenin altında ve ``SRD_ATTRIBUTION.md`` içinde durur.

Yalnız veri ve saf doğrulama vardır: zar atmaz, veritabanına dokunmaz. Savaş
motoru (``rules_room``) buradaki sonuçları kullanır.
"""

from homelands import HOMELANDS, public_homelands

ATTRIBUTION = (
    "This work includes material from the System Reference Document 5.2.1 (\u201cSRD 5.2.1\u201d) "
    "by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is "
    "licensed under the Creative Commons Attribution 4.0 International License, available at "
    "https://creativecommons.org/licenses/by/4.0/legalcode."
)

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
LEVEL = 1

# ---------------------------------------------------------------------------
# Ability scores (SRD 5.2.1, "Generate Your Ability Scores")
# ---------------------------------------------------------------------------
STANDARD_ARRAY = (15, 14, 13, 12, 10, 8)
POINT_BUY_BUDGET = 27
POINT_COSTS = (0, 1, 2, 3, 4, 5, 7, 9)  # score 8..15
METHODS = {"point_buy": "Point Buy (27)", "standard_array": "Standard Array", "rolled": "4d6 (sunucu atar)"}
#: Random generation: 4d6 per score, drop the lowest; the server rolls once (KR09).
ROLL_DICE, ROLL_KEEP, ROLL_COUNT = 4, 3, 6
BONUS_MODES = {"2-1": "+2 / +1", "1-1-1": "+1 / +1 / +1"}
SCORE_CAP = 20


def proficiency_bonus(level=LEVEL):
    return 2 + (level - 1) // 4


def modifier(score):
    return (score - 10) // 2


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------
SKILLS = {
    "acrobatics": ("Acrobatics", "dex"),
    "animal_handling": ("Animal Handling", "wis"),
    "arcana": ("Arcana", "int"),
    "athletics": ("Athletics", "str"),
    "deception": ("Deception", "cha"),
    "history": ("History", "int"),
    "insight": ("Insight", "wis"),
    "intimidation": ("Intimidation", "cha"),
    "investigation": ("Investigation", "int"),
    "medicine": ("Medicine", "wis"),
    "nature": ("Nature", "int"),
    "perception": ("Perception", "wis"),
    "performance": ("Performance", "cha"),
    "persuasion": ("Persuasion", "cha"),
    "religion": ("Religion", "int"),
    "sleight_of_hand": ("Sleight of Hand", "dex"),
    "stealth": ("Stealth", "dex"),
    "survival": ("Survival", "wis"),
}

# ---------------------------------------------------------------------------
# Origin feats (SRD 5.2.1 Feats: Origin category)
# Magic Initiate ve Skilled tekrarlanabilir (Magic Initiate farklı liste ile).
# ---------------------------------------------------------------------------
ORIGIN_FEATS = {
    "alert": "Alert",
    "magic_initiate_cleric": "Magic Initiate (Cleric)",
    "magic_initiate_druid": "Magic Initiate (Druid)",
    "magic_initiate_wizard": "Magic Initiate (Wizard)",
    "savage_attacker": "Savage Attacker",
    "skilled": "Skilled",
}
REPEATABLE_FEATS = {"skilled"}
MAGIC_INITIATE_ABILITIES = ("int", "wis", "cha")


def _key(name):
    return name.lower().replace("'", "").replace(" ", "_")


def _spells(names):
    return {_key(name): name for name in names.split(", ")}


#: SRD 5.2.1 class spell lists, cantrips and level 1 only (Magic Initiate).
SPELL_LISTS = {
    "cleric": {
        "cantrips": _spells("Guidance, Light, Mending, Resistance, Sacred Flame, Spare the Dying, Thaumaturgy"),
        "level1": _spells(
            "Bane, Bless, Command, Create or Destroy Water, Cure Wounds, Detect Evil and Good, "
            "Detect Magic, Detect Poison and Disease, Guiding Bolt, Healing Word, Inflict Wounds, "
            "Protection from Evil and Good, Purify Food and Drink, Sanctuary, Shield of Faith"
        ),
    },
    "druid": {
        "cantrips": _spells(
            "Control Flames, Druidcraft, Guidance, Mending, Message, Poison Spray, Produce Flame, "
            "Resistance, Shillelagh, Spare the Dying, Starry Wisp"
        ),
        "level1": _spells(
            "Animal Friendship, Charm Person, Create or Destroy Water, Cure Wounds, Detect Magic, "
            "Detect Poison and Disease, Entangle, Faerie Fire, Fog Cloud, Goodberry, Healing Word, "
            "Ice Knife, Jump, Longstrider, Protection from Evil and Good, Purify Food and Drink, "
            "Speak with Animals, Thunderwave"
        ),
    },
    "wizard": {
        "cantrips": _spells(
            "Acid Splash, Chill Touch, Dancing Lights, Elementalism, Fire Bolt, Light, Mage Hand, "
            "Mending, Message, Minor Illusion, Poison Spray, Prestidigitation, Ray of Frost, "
            "Shocking Grasp, True Strike"
        ),
        "level1": _spells(
            "Alarm, Burning Hands, Charm Person, Chromatic Orb, Color Spray, Comprehend Languages, "
            "Detect Magic, Disguise Self, Expeditious Retreat, False Life, Feather Fall, Find Familiar, "
            "Floating Disk, Fog Cloud, Grease, Hideous Laughter, Ice Knife, Identify, Illusory Script, "
            "Jump, Longstrider, Mage Armor, Magic Missile, Protection from Evil and Good, "
            "Ray of Sickness, Shield, Silent Image, Sleep, Thunderwave, Unseen Servant"
        ),
    },
}
SKILLED_PICKS = 3

# ---------------------------------------------------------------------------
# Species (SRD 5.2.1). ``skill``: Skillful (any) / Keen Senses (list).
# ``lineage``: required sub-choice. Traits are names only; mechanics that the
# table engine applies are listed in ``ENGINE_TRAITS``.
# ---------------------------------------------------------------------------
SPECIES = {
    "dragonborn": {
        "name": "Dragonborn",
        "size": "Medium",
        "speed": 30,
        "darkvision": 60,
        "traits": ("Draconic Ancestry", "Breath Weapon", "Damage Resistance", "Darkvision", "Draconic Flight"),
        "lineage": {
            "black": "Black (Acid)",
            "blue": "Blue (Lightning)",
            "brass": "Brass (Fire)",
            "bronze": "Bronze (Lightning)",
            "copper": "Copper (Acid)",
            "gold": "Gold (Fire)",
            "green": "Green (Poison)",
            "red": "Red (Fire)",
            "silver": "Silver (Cold)",
            "white": "White (Cold)",
        },
    },
    "dwarf": {
        "name": "Dwarf",
        "size": "Medium",
        "speed": 30,
        "darkvision": 120,
        "traits": ("Darkvision", "Dwarven Resilience", "Dwarven Toughness", "Stonecunning"),
    },
    "elf": {
        "name": "Elf",
        "size": "Medium",
        "speed": 30,
        "darkvision": 60,
        "traits": ("Darkvision", "Elven Lineage", "Fey Ancestry", "Keen Senses", "Trance"),
        "lineage": {"drow": "Drow", "high": "High Elf", "wood": "Wood Elf"},
        "skill": ("insight", "perception", "survival"),
    },
    "gnome": {
        "name": "Gnome",
        "size": "Small",
        "speed": 30,
        "darkvision": 60,
        "traits": ("Darkvision", "Gnomish Cunning", "Gnomish Lineage"),
        "lineage": {"forest": "Forest Gnome", "rock": "Rock Gnome"},
    },
    "goliath": {
        "name": "Goliath",
        "size": "Medium",
        "speed": 35,
        "darkvision": 0,
        "traits": ("Giant Ancestry", "Large Form", "Powerful Build"),
        "lineage": {
            "cloud": "Cloud's Jaunt",
            "fire": "Fire's Burn",
            "frost": "Frost's Chill",
            "hill": "Hill's Tumble",
            "stone": "Stone's Endurance",
            "storm": "Storm's Thunder",
        },
    },
    "halfling": {
        "name": "Halfling",
        "size": "Small",
        "speed": 30,
        "darkvision": 0,
        "traits": ("Brave", "Halfling Nimbleness", "Luck", "Naturally Stealthy"),
    },
    "human": {
        "name": "Human",
        "size": "Medium",
        "speed": 30,
        "darkvision": 0,
        "traits": ("Resourceful", "Skillful", "Versatile"),
        "skill": tuple(SKILLS),
        "feat": True,
    },
    "orc": {
        "name": "Orc",
        "size": "Medium",
        "speed": 30,
        "darkvision": 120,
        "traits": ("Adrenaline Rush", "Darkvision", "Relentless Endurance"),
    },
    "tiefling": {
        "name": "Tiefling",
        "size": "Medium",
        "speed": 30,
        "darkvision": 60,
        "traits": ("Darkvision", "Fiendish Legacy", "Otherworldly Presence"),
        "lineage": {"abyssal": "Abyssal", "chthonic": "Chthonic", "infernal": "Infernal"},
    },
}
#: Human ve Tiefling boyu yaratırken seçer (Medium veya Small).
SIZE_CHOICE = {"human", "tiefling"}
#: Lineage that changes a number the engine uses.
LINEAGE_SPEED = {("elf", "wood"): 35}
LINEAGE_DARKVISION = {("elf", "drow"): 120}
#: Traits the table engine applies today (others are recorded on the sheet).
ENGINE_TRAITS = {
    "Dwarven Toughness",
    "Luck",
    "Alert",
    "Savage Attacker",
    "Breath Weapon",
    "Relentless Endurance",
    "Magic Initiate",
}
#: Draconic Ancestry → damage type (Breath Weapon and Damage Resistance).
DRACONIC_DAMAGE = {
    "black": "acid",
    "blue": "lightning",
    "brass": "fire",
    "bronze": "lightning",
    "copper": "acid",
    "gold": "fire",
    "green": "poison",
    "red": "fire",
    "silver": "cold",
    "white": "cold",
}
DAMAGE_LABELS = {"acid": "asit", "lightning": "yıldırım", "fire": "ateş", "poison": "zehir", "cold": "soğuk"}
#: Breath Weapon at level 1: 1d10, 15-foot Cone, Dexterity save, uses = PB per Long Rest.
BREATH_DIE, BREATH_REACH = 10, 15

# ---------------------------------------------------------------------------
# Classes (SRD 5.2.1). subclass: the one SRD subclass, chosen at level 3.
# ---------------------------------------------------------------------------
CLASSES = {
    "barbarian": {
        "name": "Barbarian",
        "die": 12,
        "primary": ("str",),
        "saves": ("str", "con"),
        "skills": (2, ("animal_handling", "athletics", "intimidation", "nature", "perception", "survival")),
        "slots": 0,
        "casting": None,
        "subclass": "Path of the Berserker",
        "unarmored": "con",
    },
    "bard": {
        "name": "Bard",
        "die": 8,
        "primary": ("cha",),
        "saves": ("dex", "cha"),
        "skills": (3, tuple(SKILLS)),
        "slots": 2,
        "casting": "cha",
        "subclass": "College of Lore",
    },
    "cleric": {
        "name": "Cleric",
        "die": 8,
        "primary": ("wis",),
        "saves": ("wis", "cha"),
        "skills": (2, ("history", "insight", "medicine", "persuasion", "religion")),
        "slots": 2,
        "casting": "wis",
        "subclass": "Life Domain",
    },
    "druid": {
        "name": "Druid",
        "die": 8,
        "primary": ("wis",),
        "saves": ("int", "wis"),
        "skills": (
            2,
            ("animal_handling", "arcana", "insight", "medicine", "nature", "perception", "religion", "survival"),
        ),
        "slots": 2,
        "casting": "wis",
        "subclass": "Circle of the Land",
    },
    "fighter": {
        "name": "Fighter",
        "die": 10,
        "primary": ("str", "dex"),
        "saves": ("str", "con"),
        "skills": (
            2,
            (
                "acrobatics",
                "animal_handling",
                "athletics",
                "history",
                "insight",
                "intimidation",
                "persuasion",
                "perception",
                "survival",
            ),
        ),
        "slots": 0,
        "casting": None,
        "subclass": "Champion",
    },
    "monk": {
        "name": "Monk",
        "die": 8,
        "primary": ("dex", "wis"),
        "saves": ("str", "dex"),
        "skills": (2, ("acrobatics", "athletics", "history", "insight", "religion", "stealth")),
        "slots": 0,
        "casting": None,
        "subclass": "Warrior of the Open Hand",
        "unarmored": "wis",
    },
    "paladin": {
        "name": "Paladin",
        "die": 10,
        "primary": ("str", "cha"),
        "saves": ("wis", "cha"),
        "skills": (2, ("athletics", "insight", "intimidation", "medicine", "persuasion", "religion")),
        "slots": 2,
        "casting": "cha",
        "subclass": "Oath of Devotion",
    },
    "ranger": {
        "name": "Ranger",
        "die": 10,
        "primary": ("dex", "wis"),
        "saves": ("str", "dex"),
        "skills": (
            3,
            ("animal_handling", "athletics", "insight", "investigation", "nature", "perception", "stealth", "survival"),
        ),
        "slots": 2,
        "casting": "wis",
        "subclass": "Hunter",
    },
    "rogue": {
        "name": "Rogue",
        "die": 8,
        "primary": ("dex",),
        "saves": ("dex", "int"),
        "skills": (
            4,
            (
                "acrobatics",
                "athletics",
                "deception",
                "insight",
                "intimidation",
                "investigation",
                "perception",
                "persuasion",
                "sleight_of_hand",
                "stealth",
            ),
        ),
        "slots": 0,
        "casting": None,
        "subclass": "Thief",
    },
    "sorcerer": {
        "name": "Sorcerer",
        "die": 6,
        "primary": ("cha",),
        "saves": ("con", "cha"),
        "skills": (2, ("arcana", "deception", "insight", "intimidation", "persuasion", "religion")),
        "slots": 2,
        "casting": "cha",
        "subclass": "Draconic Sorcery",
    },
    "warlock": {
        "name": "Warlock",
        "die": 8,
        "primary": ("cha",),
        "saves": ("wis", "cha"),
        "skills": (2, ("arcana", "deception", "history", "intimidation", "investigation", "nature", "religion")),
        "slots": 1,
        "casting": "cha",
        "subclass": "Fiend Patron",
    },
    "wizard": {
        "name": "Wizard",
        "die": 6,
        "primary": ("int",),
        "saves": ("int", "wis"),
        "skills": (2, ("arcana", "history", "insight", "investigation", "medicine", "nature", "religion")),
        "slots": 2,
        "casting": "int",
        "subclass": "Evoker",
    },
}

#: Spells the table engine resolves today, by the class lists that hold them.
ENGINE_SPELLS = {
    "fire_bolt": {"sorcerer", "wizard"},
    "cure_wounds": {"bard", "cleric", "druid", "paladin", "ranger"},
}

# ---------------------------------------------------------------------------
# Starting kits. SRD 5.2.1 class starting equipment (option A/B) reduced to
# what the combat engine uses: armour, shield and the main weapon.
# armor: (base, dex) with dex "full" | "max2" | "none"; None = Unarmored.
# ---------------------------------------------------------------------------
EQUIPMENT = {
    "barbarian_greataxe": {
        "class": "barbarian",
        "label": "Greataxe, 4 Handaxe, Explorer's Pack",
        "armor": None,
        "shield": False,
        "weapon": (1, 12),
        "finesse": False,
    },
    "bard_leather": {
        "class": "bard",
        "label": "Leather Armor, 2 Dagger, Musical Instrument",
        "armor": (11, "full"),
        "shield": False,
        "weapon": (1, 4),
        "finesse": True,
    },
    "cleric_chain_shirt": {
        "class": "cleric",
        "label": "Chain Shirt, Shield, Mace, Holy Symbol",
        "armor": (13, "max2"),
        "shield": True,
        "weapon": (1, 6),
        "finesse": False,
    },
    "druid_leather": {
        "class": "druid",
        "label": "Leather Armor, Shield, Sickle, Druidic Focus",
        "armor": (11, "full"),
        "shield": True,
        "weapon": (1, 4),
        "finesse": False,
    },
    "heavy": {
        "class": "fighter",
        "label": "Chain Mail, Greatsword, Flail, 8 Javelin",
        "armor": (16, "none"),
        "shield": False,
        "weapon": (2, 6),
        "finesse": False,
        "strength": 13,
    },
    "light": {
        "class": "fighter",
        "label": "Studded Leather Armor, Scimitar, Shortsword, Longbow",
        "armor": (12, "full"),
        "shield": False,
        "weapon": (1, 6),
        "finesse": True,
    },
    "monk_spear": {
        "class": "monk",
        "label": "Spear, 5 Dagger, Explorer's Pack",
        "armor": None,
        "shield": False,
        "weapon": (1, 6),
        "finesse": True,
    },
    "paladin_chain": {
        "class": "paladin",
        "label": "Chain Mail, Shield, Longsword, 6 Javelin",
        "armor": (16, "none"),
        "shield": True,
        "weapon": (1, 8),
        "finesse": False,
        "strength": 13,
    },
    "ranger_studded": {
        "class": "ranger",
        "label": "Studded Leather Armor, Scimitar, Shortsword, Longbow",
        "armor": (12, "full"),
        "shield": False,
        "weapon": (1, 6),
        "finesse": True,
    },
    "rogue_leather": {
        "class": "rogue",
        "label": "Leather Armor, 2 Dagger, Shortsword, Shortbow, Thieves' Tools",
        "armor": (11, "full"),
        "shield": False,
        "weapon": (1, 6),
        "finesse": True,
    },
    "sorcerer_dagger": {
        "class": "sorcerer",
        "label": "Spear, 2 Dagger, Arcane Focus",
        "armor": None,
        "shield": False,
        "weapon": (1, 4),
        "finesse": True,
    },
    "warlock_leather": {
        "class": "warlock",
        "label": "Leather Armor, Sickle, 2 Dagger, Arcane Focus",
        "armor": (11, "full"),
        "shield": False,
        "weapon": (1, 4),
        "finesse": True,
    },
    "staff": {
        "class": "wizard",
        "label": "Quarterstaff (Arcane Focus), Spellbook, Robe",
        "armor": None,
        "shield": False,
        "weapon": (1, 6),
        "finesse": False,
    },
    "dagger": {
        "class": "wizard",
        "label": "2 Dagger, Spellbook, Robe",
        "armor": None,
        "shield": False,
        "weapon": (1, 4),
        "finesse": True,
    },
}

# ---------------------------------------------------------------------------
# Backgrounds. ``source`` "srd" = SRD 5.2.1 metni; "vaelthar" = bu masanın
# kendi background'ı (SRD yapısı, özgün içerik; KR03). Kamusal bilgi içerir.
# ---------------------------------------------------------------------------
BACKGROUNDS = {
    # SRD 5.2.1
    "acolyte": {
        "name": "Acolyte",
        "source": "srd",
        "abilities": ("int", "wis", "cha"),
        "feat": "magic_initiate_cleric",
        "skills": ("insight", "religion"),
        "tool": "Calligrapher's Supplies",
    },
    "criminal": {
        "name": "Criminal",
        "source": "srd",
        "abilities": ("dex", "con", "int"),
        "feat": "alert",
        "skills": ("sleight_of_hand", "stealth"),
        "tool": "Thieves' Tools",
    },
    "sage": {
        "name": "Sage",
        "source": "srd",
        "abilities": ("con", "int", "wis"),
        "feat": "magic_initiate_wizard",
        "skills": ("arcana", "history"),
        "tool": "Calligrapher's Supplies",
    },
    "soldier": {
        "name": "Soldier",
        "source": "srd",
        "abilities": ("str", "dex", "con"),
        "feat": "savage_attacker",
        "skills": ("athletics", "intimidation"),
        "tool": "Gaming Set",
    },
    # Vaelthar (özgün). Korvath ve çevresinin kamusal dokusu.
    "kapi_nobetcisi": {
        "name": "Kapı Nöbetçisi",
        "source": "vaelthar",
        "abilities": ("str", "int", "wis"),
        "feat": "alert",
        "skills": ("insight", "perception"),
        "tool": "Gaming Set",
        "summary": "Korvath kapılarında çan saatine göre nöbet tuttun; kimin girip kimin çıktığını bilirsin.",
    },
    "defter_yamagi": {
        "name": "Defter Yamağı",
        "source": "vaelthar",
        "abilities": ("int", "wis", "cha"),
        "feat": "skilled",
        "skills": ("investigation", "persuasion"),
        "tool": "Calligrapher's Supplies",
        "summary": "Tuz Ortaklığı'nın borç defterlerinde satır temize çektin; her borcun bir yüzü olduğunu öğrendin.",
    },
    "iskele_tayfasi": {
        "name": "İskele Tayfası",
        "source": "vaelthar",
        "abilities": ("str", "dex", "wis"),
        "feat": "savage_attacker",
        "skills": ("acrobatics", "perception"),
        "tool": "Navigator's Tools",
        "summary": "Tuz mavnalarında halat çektin, sisli iskelelerde kavga ve fırtına gördün.",
    },
    "sazlik_rehberi": {
        "name": "Sazlık Rehberi",
        "source": "vaelthar",
        "abilities": ("dex", "con", "wis"),
        "feat": "magic_initiate_druid",
        "skills": ("stealth", "survival"),
        "tool": "Cartographer's Tools",
        "summary": "Marrowfen'in sazlık geçitlerinde yolcu taşıdın; bataklık kimi yutar, bilirsin.",
    },
    "ocak_iscisi": {
        "name": "Ocak İşçisi",
        "source": "vaelthar",
        "abilities": ("str", "con", "int"),
        "feat": "skilled",
        "skills": ("athletics", "investigation"),
        "tool": "Smith's Tools",
        "summary": "Sump'ın ocaklarında çekiç salladın; borçla çalışan elleri tanırsın.",
    },
    "panayir_oyuncusu": {
        "name": "Panayır Oyuncusu",
        "source": "vaelthar",
        "abilities": ("dex", "wis", "cha"),
        "feat": "skilled",
        "skills": ("acrobatics", "performance"),
        "tool": "Musical Instrument",
        "summary": "Lyrae Panayırı'yla köy köy dolaştın; kalabalığı okumak ekmeğindi.",
    },
    "dusmus_hane": {
        "name": "Düşmüş Hane Çocuğu",
        "source": "vaelthar",
        "abilities": ("str", "int", "cha"),
        "feat": "skilled",
        "skills": ("history", "persuasion"),
        "tool": "Gaming Set",
        "summary": "Haneniz bir zamanlar mühür taşırdı; şimdi yalnız adı ve borcu kaldı.",
    },
    "muhur_sahtecisi": {
        "name": "Mühür Sahtecisi",
        "source": "vaelthar",
        "abilities": ("dex", "int", "cha"),
        "feat": "alert",
        "skills": ("deception", "sleight_of_hand"),
        "tool": "Forgery Kit",
        "summary": "Kapıdan geçiş, borçtan kaçış: ikisi de doğru mühürle olur. Sen o mührü yaptın.",
    },
    "frelle_ciftcisi": {
        "name": "Frelle Çiftçisi",
        "source": "vaelthar",
        "abilities": ("str", "con", "wis"),
        "feat": "savage_attacker",
        "skills": ("animal_handling", "nature"),
        "tool": "Carpenter's Tools",
        "summary": "Frelle Vadisi'nde buğday biçtin; kötü hasat yılında kimin sofrası boş kalır, gördün.",
    },
    "can_kulesi_inzivacisi": {
        "name": "Çan Kulesi İnzivacısı",
        "source": "vaelthar",
        "abilities": ("con", "wis", "cha"),
        "feat": "magic_initiate_cleric",
        "skills": ("medicine", "religion"),
        "tool": "Herbalism Kit",
        "summary": "Tollrest çanları susunca kulede yalnız kaldın; sessizliğin sesini dinledin.",
    },
}
assert all(
    len(b["abilities"]) == 3 and len(b["skills"]) == 2 and b["feat"] in ORIGIN_FEATS for b in BACKGROUNDS.values()
)


class CharacterError(ValueError):
    """A rule the sheet breaks; the message is shown to the player (Turkish)."""


def roll_scores(die):
    """Six scores by 4d6, dropping the lowest die. ``die(6)`` is the server's die."""
    return [sum(sorted(die(6) for _ in range(ROLL_DICE))[-ROLL_KEEP:]) for _ in range(ROLL_COUNT)]


def _scores(form, rolled=None):
    try:
        scores = tuple(int(form.get(ability, "")) for ability in ABILITIES)
    except (TypeError, ValueError):
        raise CharacterError("Altı ability score için tam sayı gir.") from None
    method = form.get("method") or "point_buy"
    if method == "point_buy":
        if (
            any(not 8 <= score <= 15 for score in scores)
            or sum(POINT_COSTS[score - 8] for score in scores) > POINT_BUY_BUDGET
        ):
            raise CharacterError("Point Buy: skorlar 8–15 arasında olmalı ve 27 puanı aşmamalı.")
    elif method == "rolled":
        if not rolled:
            raise CharacterError("Önce 4d6 zarlarını at; skorları sunucu belirler.")
        if sorted(scores) != sorted(rolled):
            raise CharacterError(
                "Atılan altı skoru (" + ", ".join(map(str, sorted(rolled, reverse=True))) + ") birer kez kullan."
            )
    elif method == "standard_array":
        if tuple(sorted(scores, reverse=True)) != STANDARD_ARRAY:
            raise CharacterError("Standard Array: 15, 14, 13, 12, 10, 8 değerlerini birer kez kullan.")
    else:
        raise CharacterError("Geçerli bir ability score yöntemi seç.")
    return method, scores


def _background_bonus(form, background):
    allowed = background["abilities"]
    mode = form.get("bonus_mode") or "2-1"
    if mode == "1-1-1":
        return mode, {ability: 1 for ability in allowed}
    if mode != "2-1":
        raise CharacterError("Background bonusu +2/+1 ya da +1/+1/+1 olmalı.")
    boost, minor = form.get("boost"), form.get("minor")
    if boost == minor or boost not in allowed or minor not in allowed:
        raise CharacterError("Background'unun üç ability'sinden ikisine +2 ve +1 ver.")
    return mode, {boost: 2, minor: 1}


def _pick(form, key, allowed, label):
    value = form.get(key) or ""
    if value not in allowed:
        raise CharacterError(f"{label} seç.")
    return value


def _magic_initiate(form, feat):
    """Two cantrips + one level 1 spell from the feat's list, and a casting ability."""
    spell_list = feat.rsplit("_", 1)[1]
    lists = SPELL_LISTS[spell_list]
    prefix = f"mi_{spell_list}_"
    cantrips = [form.get(prefix + "cantrip_1") or "", form.get(prefix + "cantrip_2") or ""]
    label = ORIGIN_FEATS[feat]
    if any(cantrip not in lists["cantrips"] for cantrip in cantrips) or cantrips[0] == cantrips[1]:
        raise CharacterError(f"{label}: listeden iki farklı cantrip seç.")
    spell = form.get(prefix + "spell") or ""
    if spell not in lists["level1"]:
        raise CharacterError(f"{label}: listeden bir level 1 spell seç.")
    ability = form.get(prefix + "ability") or ""
    if ability not in MAGIC_INITIATE_ABILITIES:
        raise CharacterError(f"{label}: büyü yeteneği (spellcasting ability) olarak Int, Wis ya da Cha seç.")
    return spell_list, {"cantrips": cantrips, "spell": spell, "ability": ability}


def _armed(archetype, kit, scores):
    """Bu skorlarla Armor Class ve silahın ability modifier'ı: (ac, attack)."""
    stats = [modifier(score) for score in scores]
    dex = stats[1]
    if kit["armor"] is None:
        unarmored = CLASSES[archetype].get("unarmored")
        ac = 10 + dex + (stats[ABILITIES.index(unarmored)] if unarmored and not kit["shield"] else 0)
    else:
        base_ac, dex_mode = kit["armor"]
        ac = base_ac + {"full": dex, "max2": min(dex, 2), "none": 0}[dex_mode]
    ac += 2 if kit["shield"] else 0
    return ac, max(stats[0], dex) if kit["finesse"] else stats[0]


def build_character(form, rolled=None):
    """Validate a level-1 SRD 5.2.1 character and return the engine's sheet.

    The returned dict keeps the keys ``rules_room`` already stores (name,
    species, archetype, background, gear, scores, stats, ac, weapon, ...), and
    adds the 5.5e fields (lineage, feats, skills, saves, speed, ...).
    """
    name = (form.get("name") or "").strip()
    if not 1 <= len(name) <= 36 or not name.isprintable():
        raise CharacterError("Geçerli bir karakter adı yaz (1–36 karakter).")
    species_key = _pick(form, "species", SPECIES, "Geçerli bir halk")
    archetype = _pick(form, "archetype", CLASSES, "Geçerli bir class")
    background_key = _pick(form, "background", BACKGROUNDS, "Geçerli bir background")
    gear = form.get("equipment")
    if gear not in EQUIPMENT or EQUIPMENT[gear]["class"] != archetype:
        raise CharacterError("Class'ına uygun başlangıç ekipmanını seç.")
    species, klass, background, kit = (
        SPECIES[species_key],
        CLASSES[archetype],
        BACKGROUNDS[background_key],
        EQUIPMENT[gear],
    )
    # LB35: any people of the world. A non-SRD species is a name and a look the player
    # writes; its rules come from the SRD species chosen as its base (balance stays SRD,
    # no third-party text is copied). The sheet shows "Ad (temel: Elf)".
    species_label = " ".join((form.get("species_custom") or "").split())
    species_note = " ".join((form.get("species_note") or "").split())
    if species_label and (len(species_label) > 40 or not species_label.isprintable()):
        raise CharacterError("Özel tür adı en çok 40 karakter olabilir.")
    if len(species_note) > 300 or (species_note and not species_note.isprintable()):
        raise CharacterError("Tür açıklaması en çok 300 karakter olabilir.")
    # LB40: how often the world sees this people; NPCs react to it (DM context).
    species_rarity = (form.get("species_rarity") or "").strip()
    if species_rarity and species_rarity not in SPECIES_RARITY:
        raise CharacterError("Halkın ne kadar yaygın olduğunu listeden seç.")
    if species_label and not species_rarity:
        species_rarity = "nadir"

    homeland = form.get("homeland") or ""
    if homeland and homeland not in HOMELANDS:
        raise CharacterError("Memleketini listeden seç.")

    lineage = None
    if "lineage" in species:
        lineage = _pick(form, "lineage", species["lineage"], f"{species['name']} için lineage")
    size = species["size"]
    if species_key in SIZE_CHOICE:
        size = form.get("size") or "Medium"
        if size not in ("Medium", "Small"):
            raise CharacterError("Boy Medium ya da Small olmalı.")

    method, base = _scores(form, rolled)
    bonus_mode, bonus = _background_bonus(form, background)
    scores = tuple(min(SCORE_CAP, score + bonus.get(ability, 0)) for ability, score in zip(ABILITIES, base))
    stats = tuple(modifier(score) for score in scores)

    # Origin feats: background gives one, Human (Versatile) picks one more.
    feats = [background["feat"]]
    if species.get("feat"):
        extra = _pick(form, "species_feat", ORIGIN_FEATS, "Versatile için bir origin feat")
        if extra in feats and extra not in REPEATABLE_FEATS:
            raise CharacterError("Bu origin feat zaten background'undan geliyor; başka birini seç.")
        feats.append(extra)
    magic = dict(_magic_initiate(form, feat) for feat in feats if feat.startswith("magic_initiate_"))

    # Skill proficiencies: background (fixed) + class picks + species + Skilled.
    skills = list(background["skills"])

    def take(skill, label):
        if skill not in SKILLS:
            raise CharacterError(f"{label}: geçerli bir skill seç.")
        if skill in skills:
            raise CharacterError(f"{SKILLS[skill][0]} zaten var; aynı skill iki kez seçilmez.")
        skills.append(skill)

    count, options = klass["skills"]
    for index in range(1, count + 1):
        skill = form.get(f"class_skill_{index}") or ""
        if skill not in options:
            raise CharacterError(f"{klass['name']} listesinden {count} skill seç.")
        take(skill, klass["name"])
    if "skill" in species:
        skill = form.get("species_skill") or ""
        if skill not in species["skill"]:
            raise CharacterError(f"{species['name']} için skill seç.")
        take(skill, species["name"])
    for slot in range(1, SKILLED_PICKS * feats.count("skilled") + 1):
        take(form.get(f"feat_skill_{slot}") or "", "Skilled")

    # Armour Class and weapon.
    ac, attack = _armed(archetype, kit, scores)
    speed = LINEAGE_SPEED.get((species_key, lineage), species["speed"])
    if scores[0] < kit.get("strength", 0):
        speed -= 10  # SRD: heavy armour without the Strength score slows you.
    count_dice, sides = kit["weapon"]

    hp = klass["die"] + stats[2] + (LEVEL if species_key == "dwarf" else 0)
    # Engine spells: from the class list (class ability) or Magic Initiate (its ability).
    spell_ability = {spell: klass["casting"] for spell, lists in ENGINE_SPELLS.items() if archetype in lists}
    for choice in magic.values():
        for spell in (*choice["cantrips"], choice["spell"]):
            if spell in ENGINE_SPELLS:
                spell_ability.setdefault(spell, choice["ability"])
    spells = [spell for spell in ENGINE_SPELLS if spell in spell_ability]
    #: Magic Initiate's level 1 spell: one free cast per Long Rest.
    free_casts = {choice["spell"]: 1 for choice in magic.values()}
    breath = DRACONIC_DAMAGE[lineage] if species_key == "dragonborn" else None
    return {
        "name": name,
        "species": species_key,
        "lineage": lineage,
        "size": size,
        **(
            {"species_label": species_label, "species_note": species_note, "species_rarity": species_rarity}
            if species_label
            else {}
        ),
        **({"homeland": homeland} if homeland else {}),
        "archetype": archetype,
        "background": background_key,
        "gear": gear,
        "level": LEVEL,
        "proficiency": proficiency_bonus(),
        "method": method,
        "bonus_mode": bonus_mode,
        "base_scores": base,
        "scores": scores,
        "stats": stats,
        "ac": ac,
        "speed": speed,
        "darkvision": LINEAGE_DARKVISION.get((species_key, lineage), species["darkvision"]),
        "weapon": (sides, attack),
        "weapon_dice": count_dice,
        "attack": attack,
        "hp": max(1, hp),
        "slots": klass["slots"],
        "potion": 0,
        "casting": klass["casting"],
        "spells": spells,
        "spell_ability": spell_ability,
        "magic_initiate": magic,
        "free_casts": free_casts,
        "breath": breath,
        "resistance": breath,
        "relentless": species_key == "orc",
        "saves": klass["saves"],
        "skills": skills,
        "feats": feats,
        "tool": background["tool"],
        "traits": species["traits"],
        "edition": "srd-5.2.1",
    }


#: Level ilerlemesinin bugün vardığı yer: yazılmış hikâye burada biter.
LEVEL_CAP = 4
#: SRD 5.2.1 class tabloları, level 1–4 için slot sayısı. Tam büyücülerin 2. seviye slot'ları ``class_powers.pools``'dadır.
SLOTS_BY_LEVEL = {
    **dict.fromkeys(("bard", "cleric", "druid", "sorcerer", "wizard"), (2, 3, 4, 4)),
    **dict.fromkeys(("paladin", "ranger"), (2, 2, 3, 3)),
    "warlock": (1, 2, 2, 2),
}
#: Level ile kâğıda yazılan class özellikleri. Adları ve savaş güçleri ``class_powers.py``'dedir.
CLASS_FLAGS = {
    ("barbarian", 2): "danger_sense",
    ("bard", 2): "jack",
    ("monk", 2): "fleet",
    ("fighter", 3): "crit",
    ("sorcerer", 3): "scales",
}


#: College of Lore'un verdiği skill sayısı.
LORE_SKILLS = 3


def lore_skills(sheet):
    """Bonus Proficiencies: bilinmeyenlerden karakterin en yatkın olduğu üçü (seçim ekranı yok)."""
    unknown = [key for key in SKILLS if key not in sheet["skills"]]
    return sorted(unknown, key=lambda key: -sheet["stats"][ABILITIES.index(SKILLS[key][1])])[:LORE_SKILLS]


#: Ability Score Improvement'ın geldiği level.
ASI_LEVEL = 4


def _improve(sheet):
    """Ability Score Improvement. Seçim ekranı yok: +2, karakterin en çok kullandığı ability'ye gider.

    O skor tekse +1 yeter; kalan +1 başka bir tek skoru (önce Constitution) çift yapar. 20'yi geçen olmaz."""
    kit = EQUIPMENT.get(sheet.get("gear"))
    if kit is None or "scores" not in sheet:
        return  # skorları saklanmamış eski kayıt yalnız can kazanır
    klass, old = sheet["archetype"], dict(zip(ABILITIES, sheet["scores"]))
    primary = CLASSES[klass]["primary"]
    if klass in SLOTS_BY_LEVEL and klass not in ("paladin", "ranger"):
        main = primary[0]
    else:
        main = "dex" if kit["finesse"] and old["dex"] > old["str"] else "str"
    order = [key for key in dict.fromkeys((main, "con", *primary, *ABILITIES)) if old[key] < SCORE_CAP]
    first = order[0]
    second = next((key for key in order[1:] if old[key] % 2), first) if old[first] % 2 else first
    new = dict(old)
    for key in (first, second):
        new[key] = min(SCORE_CAP, new[key] + 1)
    scores = tuple(new.values())
    con = sheet["stats"][2]
    before, after = _armed(klass, kit, sheet["scores"])[0], _armed(klass, kit, scores)
    sheet.update(asi=[first, second], scores=scores, stats=tuple(modifier(score) for score in scores), attack=after[1])
    sheet["ac"] += after[0] - before
    if sheet.get("scales"):
        sheet["ac"] = max(sheet["ac"], 10 + sheet["stats"][1] + sheet["stats"][5])
    sheet["hp"] += sheet["level"] * (sheet["stats"][2] - con)  # Constitution geçmiş level'lara da yansır
    if old["str"] < kit.get("strength", 0) <= new["str"]:
        sheet["speed"] = sheet.get("speed", 30) + 10


def at_level(sheet, level):
    """``sheet``'in ``level``'a çıkmış hâli (SRD 5.2.1, can için sabit değer). Geriye inilmez."""
    level = min(level, LEVEL_CAP)
    if "archetype" not in sheet or sheet.get("level", LEVEL) >= level:
        return sheet
    sheet = dict(sheet)
    klass = sheet["archetype"]
    for reached in range(sheet.get("level", LEVEL) + 1, level + 1):
        hp = max(1, CLASSES[klass]["die"] // 2 + 1 + sheet["stats"][2]) + (sheet["species"] == "dwarf")
        sheet.update(level=reached, hp=sheet["hp"] + hp)
        if klass in SLOTS_BY_LEVEL:
            sheet["slots"] = SLOTS_BY_LEVEL[klass][reached - 1]
        if flag := CLASS_FLAGS.get((klass, reached)):
            sheet[flag] = True
            if flag == "fleet":
                sheet["speed"] = sheet.get("speed", 30) + 10
            elif flag == "scales":  # Draconic Resilience
                sheet["hp"] += 3
                sheet["ac"] = max(sheet["ac"], 10 + sheet["stats"][1] + sheet["stats"][5])
        if klass == "bard" and reached == 3 and "skills" in sheet:
            sheet["lore"] = lore_skills(sheet)
            sheet["skills"] = [*sheet["skills"], *sheet["lore"]]
        if reached == ASI_LEVEL:
            _improve(sheet)
    if "proficiency" in sheet:
        sheet["proficiency"] = proficiency_bonus(level)
    return sheet


def daily_uses(sheet):
    """What a Long Rest gives back (SRD 5.2.1): Breath Weapon uses, Relentless Endurance,
    Magic Initiate's free cast. Sheets made before SRD 5.2.1 have none of them."""
    return {
        "breath": sheet.get("proficiency", 2) if sheet.get("breath") else 0,
        "relentless": bool(sheet.get("relentless")),
        "free_casts": dict(sheet.get("free_casts", {})),
    }


# LB40: three tiers of a non-SRD people. The note tells the DM how strangers react.
SPECIES_RARITY = {
    "yaygın": "Vaelthar'da sık görülür; kimse dönüp bakmaz.",
    "nadir": "Az görülür; NPC'ler merakla ya da kuşkuyla bakar, çocuklar peşine takılır.",
    "çok nadir": "Çoğu kişi ilk kez görür; korku, batıl inanç ya da açgözlülük uyandırabilir.",
}


def creator_options():
    """Everything the character form needs; public SRD + Vaelthar data only."""
    return {
        "species": {key: value["name"] for key, value in SPECIES.items()},
        "species_rules": {
            key: {
                "lineage": value.get("lineage"),
                "skill": value.get("skill"),
                "feat": bool(value.get("feat")),
                "size": key in SIZE_CHOICE,
                "speed": value["speed"],
                "traits": value["traits"],
            }
            for key, value in SPECIES.items()
        },
        "classes": {key: value["name"] for key, value in CLASSES.items()},
        "class_rules": {
            key: {
                "skills": list(value["skills"]),
                "die": value["die"],
                "saves": value["saves"],
                "primary": value["primary"],
                "subclass": value["subclass"],
            }
            for key, value in CLASSES.items()
        },
        # Older clients read backgrounds[key] = [label, abilities].
        "backgrounds": {key: [value["name"], value["abilities"]] for key, value in BACKGROUNDS.items()},
        "background_rules": {
            key: {
                "source": value["source"],
                "feat": value["feat"],
                "skills": value["skills"],
                "tool": value["tool"],
                "summary": value.get("summary", ""),
            }
            for key, value in BACKGROUNDS.items()
        },
        "equipment": {key: [value["class"], value["label"]] for key, value in EQUIPMENT.items()},
        "feats": ORIGIN_FEATS,
        "skills": {key: value[0] for key, value in SKILLS.items()},
        "spell_lists": SPELL_LISTS,
        "mi_abilities": MAGIC_INITIATE_ABILITIES,
        "methods": METHODS,
        "bonus_modes": BONUS_MODES,
        "standard_array": STANDARD_ARRAY,
        "costs": POINT_COSTS,
        "budget": POINT_BUY_BUDGET,
        "skilled_picks": SKILLED_PICKS,
        "attribution": ATTRIBUTION,
        "species_rarity": SPECIES_RARITY,
        "homelands": public_homelands(),
    }
