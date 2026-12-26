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
}
#: Önce ücretsiz hakkı, bitince spell slot'u harcanan büyüler (Paladin's Smite, Favored Enemy).
SLOT_POOLS = {"smite", "mark"}
BONUS = {key for key, power in POWERS.items() if power["slot"] == "bonus"}
#: Rakibe yönelen güçler: söylenince saldırı gibi zar ekranına gelir ya da hemen çözülür.
AIMED = {"reckless", "scorching_ray", "shatter", "divine_smite"}
FISTS = {"martial_arts", "flurry"}
#: Eldeki silahla ya da yumrukla vurulan hamleler: bayıltabilir.
MELEE = {"attack", "reckless", "divine_smite", *FISTS}
SWINGS = {"scorching_ray": 3, "flurry": 2}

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
)


def _class_level(sheet) -> tuple[str | None, int]:
    return sheet.get("archetype"), sheet.get("level", LEVEL)


def is_at(sheet, klass, level) -> bool:
    """Karakter bu class'ta en az ``level``'da mı? Class'ı olmayan hazır karakter hiçbirinde değildir."""
    own, reached = _class_level(sheet)
    return own == klass and reached >= level


def features(sheet) -> list[list[str]]:
    own, reached = _class_level(sheet)
    known = [[name, text] for klass, level, name, text in FEATURES if klass == own and level <= reached]
    if lore := sheet.get("lore"):
        known.append(["Bonus Proficiencies", f"Üç skill daha öğrendin: {', '.join(SKILLS[key][0] for key in lore)}."])
    return known


def subclass(sheet) -> str | None:
    own, reached = _class_level(sheet)
    return CLASSES[own]["subclass"] if own in CLASSES and reached >= SUBCLASS_LEVEL else None


def _mod(sheet, ability) -> int:
    return sheet["stats"][ABILITIES.index(ability)]


def pools(sheet) -> dict[str, int]:
    """Long Rest başına haklar."""
    own, level = _class_level(sheet)
    if own == "barbarian":
        return {"rage": 3 if level >= 3 else 2}
    if own == "monk" and level >= 2:
        return {"focus": level}
    if own == "fighter":
        return {"wind": 2} | ({"surge": 1} if level >= 2 else {})
    if own == "paladin":  # "lay" can sayısıdır, kullanım değil
        return {"lay": 5 * level} | ({"smite": 1} if level >= 2 else {}) | ({"channel": 2} if level >= 3 else {})
    if own == "ranger":
        return {"mark": 2}
    found = {"slots2": 2} if own in FULL_CASTERS and level >= 3 else {}
    if own == "bard" and level >= SUBCLASS_LEVEL:
        found["inspiration"] = max(1, _mod(sheet, "cha"))
    return found


def left(pc, sheet, pool) -> int:
    if pool == "slots2" and sheet.get("archetype") == "warlock":
        return pc["slots"]  # Pact Magic: level 3'te bütün slot'ları 2. seviyedir
    free = max(0, pools(sheet).get(pool, 0) - pc.get("spent", {}).get(pool, 0))
    return free + pc["slots"] if pool in SLOT_POOLS else free


def spend(pc, sheet, pool, amount=1):
    if not left(pc, sheet, pool):
        raise ValueError("Bu gücün kullanımı kalmadı; Long Rest ile döner.")
    if pool == "slots2" and sheet.get("archetype") == "warlock":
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
        }
        for key, power in POWERS.items()
        if knows(sheet, key)
    ]


def sneaks(sheet, *, advantage, disadvantage, flanked) -> int:
    """Sneak Attack'ın zar sayısı (d6); bu vuruşta yoksa 0. Rogue'un başlangıç silahları finesse'tir."""
    if not is_at(sheet, "rogue", 1) or disadvantage or not (advantage or flanked):
        return 0
    return 2 if is_at(sheet, "rogue", 3) else 1
