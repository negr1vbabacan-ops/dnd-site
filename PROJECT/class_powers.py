"""Class ve subclass'ların savaşta gerçekten işleyen güçleri (SRD 5.2.1, level 1–3).

SRD her class'a tek subclass verir; level 3'te o gelir. Burada yalnız motorun uyguladığı yazar. Harcanan kullanım
karakter kaydında ``spent`` altında durur ve Long Rest'te sıfırlanır; hak sayısı kâğıttan hesaplanır, saklanmaz.
"""

from srd52 import ABILITIES, CLASSES, LEVEL, SKILLS

#: Subclass'ın geldiği level.
SUBCLASS_LEVEL = 3
FULL_CASTERS = ("bard", "cleric", "druid", "sorcerer", "wizard")
HEALERS = ("bard", "cleric", "druid")

#: Güç: (class'lar, level) → ekrandaki ad. ``bonus``: bonus action; ``free``: hiçbiri.
POWERS = {
    "rage": {"who": ("barbarian",), "level": 1, "slot": "bonus", "label": "Rage", "pool": "rage"},
    "reckless": {"who": ("barbarian",), "level": 2, "slot": "action", "label": "Reckless Attack"},
    "martial_arts": {"who": ("monk",), "level": 1, "slot": "bonus", "label": "Martial Arts"},
    "flurry": {"who": ("monk",), "level": 2, "slot": "bonus", "label": "Flurry of Blows", "pool": "focus"},
    "sacred_weapon": {"who": ("paladin",), "level": 3, "slot": "free", "label": "Sacred Weapon", "pool": "channel"},
    "scorching_ray": {
        "who": ("sorcerer", "warlock", "wizard"),
        "level": 3,
        "slot": "action",
        "label": "Scorching Ray",
        "pool": "slots2",
    },
    "shatter": {"who": ("bard",), "level": 3, "slot": "action", "label": "Shatter", "pool": "slots2"},
    "cure_wounds_2": {
        "who": HEALERS,
        "level": 3,
        "slot": "action",
        "label": "Cure Wounds (2. seviye)",
        "pool": "slots2",
    },
    "divine_smite": {"who": ("paladin",), "level": 2, "slot": "action", "label": "Divine Smite", "pool": "smite"},
    "action_surge": {"who": ("fighter",), "level": 2, "slot": "free", "label": "Action Surge", "pool": "surge"},
    "second_wind": {"who": ("fighter",), "level": 1, "slot": "bonus", "label": "Second Wind", "pool": "wind"},
    "lay_on_hands": {"who": ("paladin",), "level": 1, "slot": "bonus", "label": "Lay on Hands", "pool": "lay"},
    "hunters_mark": {"who": ("ranger",), "level": 1, "slot": "bonus", "label": "Hunter's Mark", "pool": "mark"},
    "bardic_inspiration": {
        "who": ("bard",),
        "level": 1,
        "slot": "bonus",
        "label": "Bardic Inspiration",
        "pool": "inspiration",
    },
    "divine_spark": {"who": ("cleric",), "level": 2, "slot": "action", "label": "Divine Spark", "pool": "channel"},
    "preserve_life": {"who": ("cleric",), "level": 3, "slot": "action", "label": "Preserve Life", "pool": "channel"},
    "wild_shape": {"who": ("druid",), "level": 2, "slot": "bonus", "label": "Wild Shape", "pool": "wild"},
    "innate_sorcery": {"who": ("sorcerer",), "level": 1, "slot": "bonus", "label": "Innate Sorcery", "pool": "innate"},
    "quickened_spell": {
        "who": ("sorcerer",),
        "level": 2,
        "slot": "bonus",
        "label": "Quickened Spell",
        "pool": "quicken",
    },
    "magic_missile": {
        "who": ("sorcerer", "wizard"),
        "level": 1,
        "slot": "action",
        "label": "Magic Missile",
        "pool": "slots1",
    },
    "guiding_bolt": {"who": ("cleric",), "level": 1, "slot": "action", "label": "Guiding Bolt", "pool": "slots1"},
    "thunderwave": {"who": ("bard", "druid"), "level": 1, "slot": "action", "label": "Thunderwave", "pool": "slots1"},
    "steady_aim": {"who": ("rogue",), "level": 3, "slot": "bonus", "label": "Steady Aim"},
}
#: Önce ücretsiz hakkı, bitince spell slot'u harcanan büyüler (Paladin's Smite, Favored Enemy).
SLOT_POOLS = {"smite", "mark"}
BONUS = {key for key, power in POWERS.items() if power["slot"] == "bonus"}
#: Rakibe yönelen güçler: söylenince saldırı gibi zar ekranına gelir ya da hemen çözülür.
AIMED = {
    "reckless",
    "scorching_ray",
    "shatter",
    "divine_smite",
    "divine_spark",
    "magic_missile",
    "guiding_bolt",
    "thunderwave",
}
FISTS = {"martial_arts", "flurry"}
#: Eldeki silahla ya da yumrukla vurulan hamleler: bayıltabilir.
MELEE = {"attack", "reckless", "divine_smite", *FISTS}
SWINGS = {"scorching_ray": 3, "flurry": 2}
#: Saldırı zarı istemeyen güçler: (hak, zar sayısı, zar yüzü, save var mı).
BLASTS = {
    "shatter": ("slots2", 3, 8, True),
    "divine_spark": ("channel", 1, 8, True),
    "thunderwave": ("slots1", 2, 8, True),
    "magic_missile": ("slots1", 3, 4, False),
}
#: Büyüyle dövüşen class'lar silahlı olanlardan az vurur; rakibin canı buna göre ölçülür (rules_room._size_up).
GENTLE = {"bard", "cleric", "druid", "wizard"}

#: Weapon Mastery: silahını ustaca kullanan class'ların başlangıç silahından gelen etkisi. Greataxe'ın Cleave'i ikinci
#: bir rakip ister; dövüşte tek rakip olduğundan yoktur.
MASTERY = {
    "heavy": "graze",
    "light": "vex",
    "paladin_chain": "sap",
    "ranger_studded": "vex",
    "rogue_leather": "vex",
}
MASTERY_TEXT = {
    "graze": ("Weapon Mastery: Graze", "Greatsword'ün ıskalasa da Strength kadar hasar verir."),
    "vex": ("Weapon Mastery: Vex", "Shortsword'ün isabet edince aynı rakibe sonraki vuruşun Advantage alır."),
    "sap": ("Weapon Mastery: Sap", "Longsword'ün isabet edince rakibin sonraki darbesi Disadvantage alır."),
}
#: Fighting Style: seçim ekranı yok, hepsi Defense alır (zırhlıyken +1 AC).
DEFENSE_LEVEL = {"fighter": 1, "paladin": 2, "ranger": 2}
#: Expertise: (level, kaç skill, öncelik sırası). Bilinen skill'lerin en öndekileri seçilir.
EXPERTISE = {
    "rogue": (1, 2, ("stealth", "sleight_of_hand", "perception", "investigation", "acrobatics", "deception")),
    "bard": (2, 2, ("persuasion", "performance", "deception", "insight", "perception", "stealth")),
    "ranger": (2, 1, ("survival", "perception", "stealth", "nature", "animal_handling", "investigation")),
    "wizard": (2, 1, ("arcana", "investigation", "history", "nature", "religion", "medicine")),
}
#: Scholar yalnız bilgi skill'lerinden birini derinleştirir.
SCHOLAR = {"arcana", "history", "investigation", "medicine", "nature", "religion"}
#: Wild Shape'te girilen kurt (SRD 5.2.1 Wolf): AC, isabet, ısırık (zar yüzü, ek).
WOLF = {"ac": 12, "hit": 4, "bite": (6, 2)}

#: Kâğıtta yazan özellikler: (class, level, ad, oyuncuya açıklama).
FEATURES = (
    ("barbarian", 1, "Rage", "Bonus action. Dövüş boyunca silahın 2 fazla vurur, aldığın silah hasarı yarılanır."),
    ("fighter", 1, "Second Wind", "Bonus action. 1d10 + level kadar can toplarsın; Long Rest başına iki kez."),
    ("monk", 1, "Martial Arts", "Bonus action ile bir yumruk daha atarsın."),
    ("rogue", 1, "Sneak Attack", "Advantage'ın varsa ya da arkadaşın rakibin dibindeyse 1d6 fazla hasar verirsin."),
    (
        "paladin",
        1,
        "Lay on Hands",
        "Bonus action. Level başına 5 canlık havuzdan kendini ya da yanındakini iyileştirirsin.",
    ),
    (
        "ranger",
        1,
        "Hunter's Mark",
        "Bonus action. İşaretlediğin rakibe her isabetin 1d6 fazla vurur; ilk ikisi slot harcamaz.",
    ),
    ("warlock", 1, "Eldritch Blast", "120 ft menzilli cantrip, 1d10 hasar. Rakip dibindeyse Disadvantage ile atarsın."),
    ("barbarian", 2, "Danger Sense", "Dexterity save zarlarını Advantage ile atarsın."),
    ("barbarian", 2, "Reckless Attack", "Advantage ile vurursun; sıran gelene dek sana da Advantage ile vurulur."),
    ("bard", 2, "Jack of All Trades", "Bilmediğin skill'lere de Proficiency Bonus'un yarısını eklersin."),
    ("fighter", 2, "Action Surge", "Aynı sırada bir eylem daha yaparsın; Long Rest başına bir kez."),
    ("monk", 2, "Unarmored Movement", "Zırhsızken hızın 10 ft artar."),
    ("monk", 2, "Flurry of Blows", "Bir Focus Point ile bonus action'da iki yumruk atarsın."),
    (
        "paladin",
        2,
        "Divine Smite",
        "Silahın isabet edince 2d8 fazla vurur. Iskalarsan harcanmaz; ilki ücretsiz, sonrakiler spell slot ister.",
    ),
    ("rogue", 2, "Cunning Action", "Disengage senin için bonus action: vurup darbe yemeden uzaklaşabilirsin."),
    ("warlock", 2, "Agonizing Blast", "Eldritch Blast hasarına Charisma'nı eklersin."),
    ("barbarian", 3, "Frenzy", "Rage sırasında Reckless Attack isabet ederse 2d6 fazla hasar verir."),
    (
        "bard",
        3,
        "Cutting Words",
        "Yanındakine inecek darbeyi bir lafla şaşırtırsın; tutacaksa kendiliğinden kullanılır.",
    ),
    ("bard", 3, "Shatter", "2. seviye büyü. 3d8 hasar; rakip dayanırsa yarısı."),
    ("cleric", 3, "Disciple of Life", "İyileştirme büyülerin 2 + slot seviyesi kadar fazla iyileştirir."),
    ("druid", 3, "Circle Spells", "Kurak toprakların büyüsü: Fire Bolt atabilirsin."),
    ("fighter", 3, "Improved Critical", "Silahla 19 da kritik darbedir."),
    ("monk", 3, "Open Hand Technique", "Flurry of Blows isabet ederse rakip yere düşebilir."),
    (
        "bard",
        1,
        "Bardic Inspiration",
        "Bonus action. Arkadaşın ıskalarsa ya da zarı tutmazsa 1d6 ekler; ona yeterse yeter.",
    ),
    ("bard", 2, "Expertise", "En iyi iki skill'ine Proficiency Bonus'unu iki kez eklersin."),
    ("cleric", 2, "Divine Spark", "Channel Divinity. Rakibe 1d8 + Wisdom kutsal hasar; dayanırsa yarısı."),
    ("cleric", 3, "Preserve Life", "Channel Divinity. Ağır yaralılara ve düşenlere level başına 5 can dağıtırsın."),
    ("druid", 2, "Wild Shape", "Bonus action. Kurt olursun: ısırığın rakibi yere serer; bu hâldeyken büyü yapamazsın."),
    ("fighter", 1, "Fighting Style: Defense", "Zırhın üstündeyken Armor Class'ın 1 artar."),
    (
        "monk",
        3,
        "Deflect Attacks",
        "Turda bir kez sana inen darbeyi elinle saptırırsın: 1d10 + Dexterity + level az vurur.",
    ),
    ("paladin", 2, "Fighting Style: Defense", "Zırhın üstündeyken Armor Class'ın 1 artar."),
    ("ranger", 2, "Fighting Style: Defense", "Zırhın üstündeyken Armor Class'ın 1 artar."),
    ("ranger", 2, "Expertise", "En iyi skill'ine Proficiency Bonus'unu iki kez eklersin."),
    ("bard", 1, "Thunderwave", "1. seviye büyü. Dibindeki rakibe 2d8; dayanırsa yarısı."),
    ("druid", 1, "Thunderwave", "1. seviye büyü. Dibindeki rakibe 2d8; dayanırsa yarısı."),
    (
        "cleric",
        1,
        "Guiding Bolt",
        "1. seviye büyü. 4d6 kutsal hasar; isabet ederse rakibe sonraki vuruş Advantage alır.",
    ),
    ("sorcerer", 1, "Magic Missile", "1. seviye büyü. Hiç ıskalamayan üç ok, her biri 1d4 + 1."),
    ("wizard", 1, "Magic Missile", "1. seviye büyü. Hiç ıskalamayan üç ok, her biri 1d4 + 1."),
    ("rogue", 1, "Expertise", "En iyi iki skill'ine Proficiency Bonus'unu iki kez eklersin."),
    ("rogue", 3, "Steady Aim", "Bonus action. Yerinden kıpırdamazsan bu sıradaki vuruşun Advantage alır."),
    ("sorcerer", 1, "Innate Sorcery", "Bonus action. Dövüş boyunca saldırı büyülerin Advantage alır."),
    (
        "sorcerer",
        2,
        "Metamagic: Quickened Spell",
        "Fire Bolt'u bonus action ile atarsın; aynı sırada bir hamlen daha kalır.",
    ),
    ("wizard", 2, "Scholar", "Bildiğin bir bilgi skill'ine Proficiency Bonus'unu iki kez eklersin."),
    ("paladin", 3, "Sacred Weapon", "Dövüş boyunca Charisma'nı silahının isabetine eklersin."),
    ("ranger", 3, "Colossus Slayer", "Yaralı rakibe turda bir kez 1d8 fazla hasar verirsin."),
    ("rogue", 3, "Sneak Attack 2d6", "Sneak Attack artık 2d6."),
    ("rogue", 3, "Second-Story Work", "Tırmanırken ve atlarken Athletics için Dexterity kullanırsın."),
    (
        "rogue",
        3,
        "Fast Hands",
        "Dövüşte Sleight of Hand zarı bonus action'dır: aynı sırada hem cebine uzanır hem vurursun.",
    ),
    ("sorcerer", 3, "Draconic Resilience", "Canın 3 artar; zırhsız Armor Class'ın 10 + Dexterity + Charisma olur."),
    ("sorcerer", 3, "Scorching Ray", "2. seviye büyü. Üç ateş ışını, her biri 2d6."),
    ("warlock", 3, "Fiend Spells", "Patronundan gelen 2. seviye büyü: Scorching Ray. Üç ateş ışını, her biri 2d6."),
    ("wizard", 3, "Potent Cantrip", "Fire Bolt ıskalasa da hasarın yarısını verir."),
    ("wizard", 3, "Scorching Ray", "2. seviye büyü. Üç ateş ışını, her biri 2d6."),
    *((klass, 3, "2. seviye spell slot", "İki tane; Long Rest ile döner.") for klass in FULL_CASTERS),
    ("fighter", 4, "Second Wind", "Artık Long Rest başına üç kez."),
    *((klass, 4, "2. seviye spell slot", "Artık üç tane.") for klass in FULL_CASTERS),
)
#: Level 4: bütün class'lar bir ability'sini yükseltir (``srd52.at_level`` seçer, ``sheet["asi"]`` yazar).
ASI_LEVEL = 4


def _class_level(sheet) -> tuple[str | None, int]:
    return sheet.get("archetype"), sheet.get("level", LEVEL)


def is_at(sheet, klass, level) -> bool:
    """Karakter bu class'ta en az ``level``'da mı? Class'ı olmayan hazır karakter hiçbirinde değildir."""
    own, reached = _class_level(sheet)
    return own == klass and reached >= level


def features(sheet) -> list[list[str]]:
    own, reached = _class_level(sheet)
    owned = sorted((row for row in FEATURES if row[0] == own and row[1] <= reached), key=lambda row: row[1])
    known = [[name, text] for _, _, name, text in owned]
    if gift := mastery(sheet):
        known.append(list(MASTERY_TEXT[gift]))
    if best := expertise(sheet):
        names = ", ".join(SKILLS[key][0] for key in best)
        known = [
            [name, f"{text} Sende: {names}."] if name in ("Expertise", "Scholar") else [name, text]
            for name, text in known
        ]
    if reached >= ASI_LEVEL and own in CLASSES:
        raised = sheet.get("asi") or ()
        rises = ", ".join(f"{key.upper()} +{raised.count(key)}" for key in dict.fromkeys(raised))
        known.append(["Ability Score Improvement", f"Yükselen: {rises}." if rises else "Bir ability'n yükselir."])
    if lore := sheet.get("lore"):
        known.append(["Bonus Proficiencies", f"Üç skill daha öğrendin: {', '.join(SKILLS[key][0] for key in lore)}."])
    return known


def subclass(sheet) -> str | None:
    own, reached = _class_level(sheet)
    return CLASSES[own]["subclass"] if own in CLASSES and reached >= SUBCLASS_LEVEL else None


def _mod(sheet, ability) -> int:
    return sheet["stats"][ABILITIES.index(ability)]


def mastery(sheet) -> str | None:
    return MASTERY.get(sheet.get("gear")) if sheet.get("archetype") in CLASSES else None


def armor(sheet) -> int:
    """Kâğıttaki AC ve Fighting Style: Defense."""
    own, level = _class_level(sheet)
    return sheet["ac"] + (own in DEFENSE_LEVEL and level >= DEFENSE_LEVEL[own])


def expertise(sheet) -> list[str]:
    own, level = _class_level(sheet)
    if own not in EXPERTISE or level < EXPERTISE[own][0]:
        return []
    _, count, first = EXPERTISE[own]
    known = [
        key for key in sheet.get("skills", ()) if key not in sheet.get("lore", ())
    ]  # sonradan gelen seçimi bozmasın
    if own == "wizard":
        known = [key for key in known if key in SCHOLAR]
    return sorted(known, key=lambda key: first.index(key) if key in first else len(first))[:count]


def pools(sheet) -> dict[str, int]:
    """Long Rest başına haklar."""
    own, level = _class_level(sheet)
    if own == "barbarian":
        return {"rage": 3 if level >= 3 else 2}
    if own == "monk" and level >= 2:
        return {"focus": level}
    if own == "fighter":
        return {"wind": 3 if level >= 4 else 2} | ({"surge": 1} if level >= 2 else {})
    if own == "paladin":  # "lay" can sayısıdır, kullanım değil
        return {"lay": 5 * level} | ({"smite": 1} if level >= 2 else {}) | ({"channel": 2} if level >= 3 else {})
    if own == "ranger":
        return {"mark": 2}
    found = {"slots2": 3 if level >= 4 else 2} if own in FULL_CASTERS and level >= 3 else {}
    if own == "bard":
        found["inspiration"] = max(1, _mod(sheet, "cha"))
    elif own == "cleric" and level >= 2:
        found["channel"] = 2
    elif own == "druid" and level >= 2:
        found["wild"] = 2
    elif own == "sorcerer":  # her Quickened Spell level kadar olan Sorcery Point'ten ikisini yer
        found |= {"innate": 2} | ({"quicken": level // 2} if level >= 2 else {})
    return found


def left(pc, sheet, pool) -> int:
    if pool == "slots1":
        return pc["slots"]
    if pool == "slots2" and sheet.get("archetype") == "warlock":
        return pc["slots"]  # Pact Magic: level 3'te bütün slot'ları 2. seviyedir
    free = max(0, pools(sheet).get(pool, 0) - pc.get("spent", {}).get(pool, 0))
    return free + pc["slots"] if pool in SLOT_POOLS else free


def spend(pc, sheet, pool, amount=1):
    if not left(pc, sheet, pool):
        raise ValueError("Bu gücün kullanımı kalmadı; Long Rest ile döner.")
    if pool == "slots1" or pool == "slots2" and sheet.get("archetype") == "warlock":
        pc["slots"] -= 1
        return
    used = pc.get("spent", {}).get(pool, 0)
    if pool in SLOT_POOLS and used >= pools(sheet)[pool]:
        pc["slots"] -= 1
        return
    pc["spent"] = {**pc.get("spent", {}), pool: used + amount}


def knows(sheet, power) -> bool:
    own, level = _class_level(sheet)
    return own in POWERS[power]["who"] and level >= POWERS[power]["level"]


def shown(pc, sheet) -> list[dict]:
    """Hamle panelindeki güçler; kalan kullanımıyla."""
    return [
        {
            "id": key,
            "label": power["label"],
            "left": left(pc, sheet, power["pool"]) if "pool" in power else None,
            "slot": power["slot"],
        }
        for key, power in POWERS.items()
        if knows(sheet, key)
    ]


def sneaks(sheet, *, advantage, disadvantage, flanked) -> int:
    """Sneak Attack'ın zar sayısı (d6); bu vuruşta yoksa 0. Rogue'un başlangıç silahları finesse'tir."""
    if not is_at(sheet, "rogue", 1) or disadvantage or not (advantage or flanked):
        return 0
    return 2 if is_at(sheet, "rogue", 3) else 1
