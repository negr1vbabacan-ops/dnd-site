"""Ekrandaki aksiyon tuşları: oyuncunun şu an yapabildikleri ve her tuşun söylediği söz.

Tuş ayrı bir kural yolu değildir. Basınca ``say`` masaya oyuncunun sözü olarak gider; mikrofonla söylenenle aynı
kapıdan geçer, aynı sonucu verir. Sıra sabittir ve hiçbir tuş önerilmez (D02, D03). ``say`` yoksa (yalnız Yürü)
tuş ölçü sorar ve doğrudan kural motoruna gider.
"""

import class_powers
from srd52 import SKILLS

LABELS = {
    "attack": "Silahla saldır",
    "hit_run": "Vur ve çekil",
    "fire_bolt": "Fire Bolt",
    "eldritch_blast": "Eldritch Blast",
    "cure_wounds": "Cure Wounds",
    "potion": "İyileştirme iksiri",
    "breath_weapon": "Breath Weapon",
    "shove": "Yere it",
    "help": "Rakibi oyala",
    "dodge": "Savunma duruşu",
    "disengage": "Disengage",
    "retreat": "Geri çekil",
    "stand": "Ayağa kalk",
    "move": "Yürü",
    "death_save": "Ölüm zarı",
    "end": "Sırayı bitir",
}
#: Güçler "<ad> kullanıyorum" der; başka türlü söylenenler burada.
SAY = {
    "attack": "Silahımla saldırıyorum.",
    "hit_run": "Vurup geri çekiliyorum.",
    "potion": "İksir kullanıyorum.",
    "shove": "Onu yere itiyorum.",
    "help": "Rakibin dikkatini dağıtıyorum.",
    "dodge": "Savunma duruşuna geçiyorum.",
    "retreat": "Geri çekiliyorum.",
    "stand": "Ayağa kalkıyorum.",
    "move": None,
    "death_save": "Ölüm zarı atıyorum.",
    "end": "Sıramı bitiriyorum.",
    "cure_wounds_2": "İkinci seviye Cure Wounds kullanıyorum.",
}
#: Kime yapıldığı sorulan hamleler; ilk ikisi kendine yapılamaz.
AIDED = ("bardic_inspiration", "help", "potion", "cure_wounds", "cure_wounds_2", "lay_on_hands")
#: Asıl hamleyi yemeyen, ardından yine saldırılabilen kısa hamleler.
EXTRA = {"potion", "stand", "move"}
#: Hemen görünen zarlar ve ne işe yaradıkları; ötekiler "Diğer zarlar" altındadır.
QUICK = {
    "perception": "etrafı dinle, gözle",
    "investigation": "ipucu ara, incele",
    "insight": "niyetini sez",
    "stealth": "gizlen, sessiz ol",
}
OTHERS = {
    "acrobatics": "dengede kal, takla at",
    "animal_handling": "hayvanı yatıştır",
    "arcana": "büyüyü tanı",
    "athletics": "tırman, zorla, it",
    "deception": "yalan söyle, kandır",
    "history": "geçmişi hatırla",
    "intimidation": "gözünü korkut",
    "medicine": "yarayı anla",
    "nature": "bitkiyi, havayı tanı",
    "performance": "çal, söyle, oyna",
    "persuasion": "ikna et",
    "religion": "inancı, ayini tanı",
    "sleight_of_hand": "el çabukluğu yap",
    "survival": "iz sür, yön bul",
}
#: Karşıda biri olmadan anlamı olmayan zarlar.
FACING = {"insight", "deception", "intimidation", "persuasion"}


def label(move) -> str:
    return LABELS.get(move) or class_powers.POWERS[move]["label"]


def said(move) -> str | None:
    return SAY[move] if move in SAY else f"{label(move)} kullanıyorum."


def _tile(move, *, extra=False, friends=(), alone=True) -> dict:
    """``friends``: (koltuk, ad) çiftleri; sorulacak biri varsa ``to`` her hedefin sözünü taşır."""
    say = said(move)
    tile = {"id": move, "label": label(move), "say": say, "extra": extra}
    if move in AIDED and friends:
        rest = say[0].lower() + say[1:] if move == "help" else say
        tile["to"] = [{"id": "", "name": "Kendim", "say": f"Kendim için {rest}"}] if alone else []
        tile["to"] += [{"id": seat, "name": name, "say": f"{name} için {rest}"} for seat, name in friends]
        if len(tile["to"]) == 1:  # tek kişi varsa sormaya gerek yok
            tile["say"] = tile.pop("to")[0]["say"]
    return tile


def in_fight(fight, party, player, sheet, *, spells, casts, reach, stride, names) -> list[dict]:
    """Sırası gelen oyuncunun bu anda kuralca yapabildikleri. Kural motorunun reddedeceği tuş görünmez."""
    pc = party[player]
    if not pc["hp"]:
        dying = not (pc["stable"] or pc["dead"] or fight["death_roll"])
        return [_tile("death_save" if dying else "end")]
    action, bonus = not fight["action"], not fight["bonus"]
    place = fight["position"]
    here = place.get(player, 0)
    gap = abs(here - place["enemy"])
    wild = player in fight.get("wild", ())
    rogue = class_powers.is_at(sheet, "rogue", 2)
    mates = [seat for seat in place if seat in party and seat != player and not party[seat]["dead"]]
    standing = [(seat, names[seat]) for seat in mates if party[seat]["hp"]]
    beside = [(seat, names[seat]) for seat in mates if abs(place[seat] - here) <= 5]
    wounded = [(seat, name) for seat, name in beside if party[seat]["hp"] < party[seat]["max_hp"]]
    hurt = pc["hp"] < pc["max_hp"]

    def power_ready(move) -> bool:
        power = class_powers.POWERS[move]
        if not class_powers.knows(sheet, move) or not {"action": action, "bonus": bonus, "free": True}[power["slot"]]:
            return False
        if move == "wild_shape" and wild:
            return True  # kendi hâline dönmek hak yemez
        if "pool" in power and not class_powers.left(pc, sheet, power["pool"]):
            return False
        if wild and move in casts | {"flurry", "martial_arts"}:
            return False
        busy = {"rage": "raging", "innate_sorcery": "innate", "sacred_weapon": "sacred", "hunters_mark": "marking"}
        if move in busy:
            return player not in fight.get(busy[move], ())
        return {
            "divine_smite": bonus,
            "second_wind": hurt,
            "lay_on_hands": hurt or bool(wounded),
            "bardic_inspiration": any(seat not in fight.get("inspired", ()) for seat, _ in standing),
            "preserve_life": any(
                party[seat]["hp"] < party[seat]["max_hp"] // 2 and abs(place[seat] - here) <= 30
                for seat in (player, *mates)
            ),
            "steady_aim": action and fight["distance"] >= stride,
            "martial_arts": gap <= 5,
            "flurry": gap <= 5,
        }.get(move, True)

    cure = "cure_wounds" in spells and (pc.get("free_casts", {}).get("cure_wounds") or pc["slots"])
    ready = {
        "attack": action,
        "hit_run": action and rogue and bonus and not pc["prone"],
        "fire_bolt": action and "fire_bolt" in spells and not wild,
        "eldritch_blast": action and "eldritch_blast" in spells and not wild,
        **{move: power_ready(move) for move in class_powers.POWERS},
        "cure_wounds": action and cure and not wild and (hurt or bool(wounded)),
        "potion": bonus and pc["potion"] and (hurt or bool(wounded)),
        "breath_weapon": action and sheet.get("breath") and pc.get("breath") and gap <= reach["breath_weapon"],
        "shove": action and gap <= 5 and not fight["enemy_prone"],
        "help": action and bool(standing) and gap <= stride,
        "dodge": action,
        "disengage": (action or rogue and bonus) and gap <= 5 and fight.get("disengaged") != player,
        "stand": pc["prone"] and fight["distance"] >= stride // 2,
        "move": fight["distance"] >= (10 if pc["prone"] else 5),
        "retreat": not pc["prone"],
        "end": True,
    }
    if ready["cure_wounds_2"]:
        ready["cure_wounds_2"] = hurt or bool(wounded)
    tiles = []
    for move in ready:
        if not ready[move]:
            continue
        free = move in EXTRA or move in class_powers.POWERS and class_powers.POWERS[move]["slot"] != "action"
        whom, alone = wounded, hurt
        if move in ("bardic_inspiration", "help"):
            whom, alone = standing, False
            if move == "bardic_inspiration":
                whom = [one for one in standing if one[0] not in fight.get("inspired", ())]
        tile = _tile(move, extra=free and move != "action_surge", friends=whom, alone=alone)
        if move == "wild_shape" and wild:
            tile |= {"label": "Kendi hâline dön", "say": "Kendi hâlime dönüyorum."}
        tiles.append(tile)
    return tiles


def rolls(bonuses, tired, *, facing) -> list[dict]:
    """Zar tuşları. ``bonuses``: skill -> eklenen sayı; ``tired``: durum değişmeden yeniden atılamayanlar."""
    shown = [(key, about, False) for key, about in QUICK.items()] + [
        (key, about, True) for key, about in OTHERS.items()
    ]
    return [
        {
            "id": key,
            "label": SKILLS[key][0],
            "about": about,
            "bonus": bonuses[key],
            "say": f"{SKILLS[key][0]} zarı atıyorum.",
            "more": more,
            "tired": key in tired,
        }
        for key, about, more in shown
        if facing or key not in FACING
    ]
