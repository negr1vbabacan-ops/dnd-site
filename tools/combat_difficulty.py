"""Açılıştaki rakiple dövüşün zorluğunu gerçek kural motoruyla ölçer; zarı sunucunun zarı atar, DM modeli yoktur.

``python tools/combat_difficulty.py [--n 300]``: masadaki oyuncu sayısı ve level başına galibiyet, düşen oyuncu
ve tur sayısı; ``--rival worker_varra`` sonraki bölümün rakibiyle. Oyuncular her sıralarında silahla vurur; iyileştirme ve kaçınma kullanmazlar.
``--powers``: vurucu bir grup (paladin, fighter, ranger, warlock) class güçlerini fırsat buldukça harcar; en kolay hâl budur.
"""

import argparse
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "PROJECT"))

import class_powers
from chapter_book import rivals
from player_intent import DEFAULT_TARGET, local_stats

from game_store import GameStore, Scene

SEATS = ("onur", "guest", "p3", "p4")
#: Dört sıradan karakter: iki yakın dövüşçü, bir çevik, bir büyücü (KR03 formu).
BASE = {
    "species": "human", "species_feat": "alert", "background": "soldier", "method": "standard_array",
    "bonus_mode": "2-1", "size": "Medium",
}  # fmt: skip
PARTY = (
    {"archetype": "fighter", "equipment": "heavy", "str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10,
     "boost": "str", "minor": "con", "class_skill_1": "perception", "class_skill_2": "survival"},
    {"archetype": "rogue", "equipment": "rogue_leather", "str": 8, "dex": 15, "con": 14, "int": 12, "wis": 13,
     "cha": 10, "boost": "dex", "minor": "con", "class_skill_1": "acrobatics", "class_skill_2": "deception",
     "class_skill_3": "insight", "class_skill_4": "perception"},
    {"archetype": "cleric", "equipment": "cleric_chain_shirt", "str": 14, "dex": 10, "con": 13, "int": 8, "wis": 15,
     "cha": 12, "boost": "str", "minor": "con", "class_skill_1": "history", "class_skill_2": "insight"},
    {"archetype": "wizard", "equipment": "dagger", "str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10,
     "boost": "dex", "minor": "con", "class_skill_1": "arcana", "class_skill_2": "history"},
)  # fmt: skip

STRIKERS = (
    {"archetype": "paladin", "equipment": "paladin_chain", "str": 15, "dex": 10, "con": 13, "int": 8, "wis": 12,
     "cha": 14, "boost": "str", "minor": "con", "class_skill_1": "insight", "class_skill_2": "persuasion"},
    PARTY[0],
    {"archetype": "ranger", "equipment": "ranger_studded", "str": 12, "dex": 15, "con": 13, "int": 8, "wis": 14,
     "cha": 10, "boost": "dex", "minor": "con", "class_skill_1": "insight", "class_skill_2": "perception",
     "class_skill_3": "survival"},
    {"archetype": "warlock", "equipment": "warlock_leather", "species_feat": "savage_attacker", "background": "muhur_sahtecisi", "str": 8, "dex": 14,
     "con": 13, "int": 10, "wis": 12, "cha": 15, "boost": "cha", "minor": "dex", "class_skill_1": "arcana",
     "class_skill_2": "investigation"},
)  # fmt: skip


def spend_powers(rules, scene, seat, pc, key):
    """Vuruştan önce işe yarayan bonus action; dönen: sırada söylenecek saldırı."""
    sheet = pc["build"]
    ready = {power["id"] for power in class_powers.shown(pc, sheet) if power["left"] != 0}
    with rules.store._transaction() as db:
        marked = seat in rules._load(db, scene).get("marking", ())
    hurt = pc["max_hp"] - pc["hp"]
    if "hunters_mark" in ready and not marked:
        rules.act(scene, seat, key + "b", "hunters_mark")
    elif "second_wind" in ready and hurt >= 6:
        rules.act(scene, seat, key + "b", "second_wind")
    elif "lay_on_hands" in ready and hurt >= pc["max_hp"] // 2:
        rules.act(scene, seat, key + "b", "lay_on_hands")
        return "attack"
    if sheet["archetype"] == "warlock":
        return "scorching_ray" if "scorching_ray" in ready else "eldritch_blast"
    return next((power for power in ("action_surge", "divine_smite") if power in ready), "attack")


def fight(path, players, level, dice, rival=None, powers=False):
    """Bir dövüş: (kazanıldı mı, düşen oyuncu, tur)."""
    store = GameStore(path, roll_d20=lambda: dice.randint(1, 20), roll_die=lambda sides: dice.randint(1, sides))
    scene, seats = Scene("vaelthar", "olcum", "karanlik-gecit", "alley"), SEATS[:players]
    store.create_scene(
        scene, visible_to=seats, active_player=seats[0], hp=8, armor_class=12, attack_modifier=2, damage_on_hit=3
    )
    rules = store.rules
    for seat, form in zip(seats, STRIKERS if powers else PARTY):
        rules.create_character(scene, seat, {**BASE, "name": seat, "species_skill": "stealth", **form})
    with store._transaction(write=True) as db:
        rules.advance_party(db, scene, level)
    if rival:
        store.register_combat_targets(scene, {rival: local_stats(rival)})
    rules.start(scene, "basla", 20, foe=rival or DEFAULT_TARGET)
    down = set()
    for turn in range(400):
        with store._transaction() as db:
            state, party = rules._load(db, scene), rules._party(db, scene)
        down |= {seat for seat in seats if not party[seat]["hp"]}
        if state["ended"]:
            return any(party[seat]["hp"] for seat in seats), len(down), state["round"]
        seat = rules._current(state)
        if party[seat]["hp"]:
            attack = spend_powers(rules, scene, seat, party[seat], f"g{turn}") if powers else "attack"
            rules.declare(scene, seat, attack)
            rules.strike(scene, seat, f"v{turn}")
            continue
        rules.act(scene, seat, f"o{turn}", "death_save")
        with store._transaction() as db:
            state = rules._load(db, scene)
        if state["ended"] or rules._current(state) != seat:
            continue
        rules.act(scene, seat, f"s{turn}", "end")
    raise RuntimeError("dövüş bitmedi")


def measure(players, level, count, seed=7, rival=None, powers=False):
    dice, results = random.Random(seed), []
    with tempfile.TemporaryDirectory() as directory:
        for index in range(count):
            results.append(fight(Path(directory) / f"{index}.sqlite", players, level, dice, rival, powers))
    return {
        "oyuncu": players,
        "level": level,
        "galibiyet": sum(won for won, _, _ in results) / count,
        "en_az_biri_dustu": sum(bool(down) for _, down, _ in results) / count,
        "ortalama_tur": sum(rounds for _, _, rounds in results) / count,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=300)
    parser.add_argument("--players", type=int, nargs="*", default=(1, 2, 3, 4))
    parser.add_argument("--levels", type=int, nargs="*", default=(1, 2, 3, 4))
    parser.add_argument("--rival", choices=sorted(rivals()), help="sonraki bölümlerin silahlı rakibi")
    parser.add_argument("--powers", action="store_true", help="vurucu grup, class güçleri harcanarak")
    args = parser.parse_args(argv)
    for players in args.players:
        for level in args.levels:
            print(json.dumps(measure(players, level, args.n, rival=args.rival, powers=args.powers), ensure_ascii=False))


if __name__ == "__main__":
    main()
