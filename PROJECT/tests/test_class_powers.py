"""Class ve subclass güçleri: hak sayısı, zar ve hasar (SRD 5.2.1). Zarlar sabit, DM modeli yok."""

import json

import class_powers
import pytest
from combat_intent import combat_order, healed, power_said
from player_intent import scene_entities
from reflex import words
from rules_room import RulesRoom
from srd52 import CLASSES, SKILLS
from test_levels import KIT
from test_srd52 import form
from tests.test_combat_intent import BASE, TableCase

from game_store import GameStore, Scene

SCENE = Scene("vaelthar", "guc", "karanlik-gecit", "alley")


class Duel:
    """Level 3 bir karakter, dokuz canlık yakındaki hayduda karşı; ``die`` her hasar zarının sonucudur."""

    def __init__(self, path, archetype, *, level=3, d20=15, die=3, hp=400):
        self.dice = {"d20": d20, "die": die}
        self.store = GameStore(
            path / "g.sqlite", roll_d20=lambda: self.dice["d20"], roll_die=lambda sides: self.dice["die"]
        )
        self.store.create_scene(
            SCENE, visible_to=("onur", "guest"), active_player="onur", hp=8, armor_class=12, attack_modifier=2,
            damage_on_hit=3,
        )  # fmt: skip
        count, options = CLASSES[archetype]["skills"]
        free = [skill for skill in options if skill not in ("athletics", "intimidation")][:count]
        picks = {f"class_skill_{index}": skill for index, skill in enumerate(free, 1)}
        self.rules = self.store.rules
        self.rules.create_character(SCENE, "onur", form(archetype=archetype, equipment=KIT[archetype]) | picks)
        with self.store._transaction(write=True) as db:
            self.rules.advance_party(db, SCENE, level)
        self.rules.start(SCENE, "basla", 5, seated={"onur"})
        with self.store._transaction(write=True) as db:
            db.execute("UPDATE scenes SET hp=?, checkpoint_hp=?", (hp, hp))
        self.count = 0

    @property
    def pc(self):
        with self.store._transaction() as db:
            return self.rules._party(db, SCENE)["onur"]

    @property
    def sheet(self):
        return self.pc["build"]

    @property
    def fight(self):
        with self.store._transaction() as db:
            return self.rules._load(db, SCENE)

    def foe(self):
        return self.store.combat_status(SCENE, "onur")["opponent_bandit"]

    def do(self, action, **more):
        """Hamlenin verdiği hasar."""
        self.count += 1
        before = self.foe()
        self.rules.act(SCENE, "onur", f"k{self.count}", action, **more)
        return before - self.foe()

    def wound(self, hp):
        with self.store._transaction(write=True) as db:
            party = self.rules._party(db, SCENE)
            party["onur"]["hp"] -= hp
            self.rules._save(db, SCENE, self.rules._load(db, SCENE), party)

    def next(self):
        """Sırayı bitirir; rakip ıskalar."""
        keep, self.dice["d20"] = self.dice["d20"], 2
        self.do("end")
        self.dice["d20"] = keep


def test_rage_and_frenzy(tmp_path):
    duel = Duel(tmp_path, "barbarian")
    plain = duel.do("attack")
    duel.next()
    duel.do("rage")
    assert duel.do("attack") == plain + 2
    duel.next()
    assert duel.do("reckless") == plain + 2 + 6  # Frenzy: 2d6
    assert duel.fight["exposed"] == ["onur"]
    with pytest.raises(ValueError):
        duel.do("rage")
    before = duel.pc["hp"]
    duel.dice["d20"] = 18
    duel.do("end")
    assert before - duel.pc["hp"] == 2  # (3 + 1) hasarın yarısı


def test_pools_run_dry_and_come_back_with_a_long_rest(tmp_path):
    duel = Duel(tmp_path, "monk")
    for _ in range(3):
        assert duel.do("flurry") > 0
        duel.next()
    with pytest.raises(ValueError):
        duel.do("flurry")
    assert duel.do("martial_arts") > 0
    assert next(p for p in duel.rules.projection(SCENE, "onur")["powers"] if p["id"] == "flurry")["left"] == 0
    with duel.store._transaction(write=True) as db:
        fight, party = duel.rules._load(db, SCENE), duel.rules._party(db, SCENE)
        duel.rules._save(db, SCENE, fight | {"ended": True}, party)
        duel.rules.rest_on_the_road(db, SCENE)
    assert class_powers.left(duel.pc, duel.sheet, "focus") == 3


def test_flurry_can_knock_the_foe_down(tmp_path):
    duel = Duel(tmp_path, "monk", d20=9)
    duel.do("flurry")
    assert duel.fight["enemy_prone"]


def test_sneak_attack_needs_an_opening(tmp_path):
    duel = Duel(tmp_path, "rogue")
    plain = duel.do("attack")
    duel.next()
    with duel.store._transaction(write=True) as db:
        fight, party = duel.rules._load(db, SCENE), duel.rules._party(db, SCENE)
        duel.rules._save(db, SCENE, fight | {"enemy_prone": True}, party)
    assert duel.do("attack") == plain + 6


def test_second_level_spells_spend_their_own_slots(tmp_path):
    duel = Duel(tmp_path, "sorcerer")
    slots = duel.pc["slots"]
    assert duel.do("scorching_ray") == 18  # üç ışın, her biri 2d6
    assert duel.pc["slots"] == slots and class_powers.left(duel.pc, duel.sheet, "slots2") == 1
    duel.next()
    duel.do("scorching_ray")
    duel.next()
    with pytest.raises(ValueError):
        duel.do("scorching_ray")


def test_warlock_spells_use_pact_slots(tmp_path):
    duel = Duel(tmp_path, "warlock")
    before = duel.pc["slots"]
    duel.do("scorching_ray")
    assert duel.pc["slots"] == before - 1


def test_shatter_is_halved_by_a_save(tmp_path):
    duel = Duel(tmp_path, "bard", d20=2)
    assert duel.do("shatter") == 9
    duel.next()
    duel.dice["d20"] = 20
    assert duel.do("shatter") == 4


def test_potent_cantrip_and_draconic_scales(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    wizard = Duel(tmp_path / "a", "wizard", d20=2, die=6)
    assert wizard.do("fire_bolt") == 3
    sorcerer = Duel(tmp_path / "b", "sorcerer").sheet
    assert sorcerer["ac"] >= 10 + sorcerer["stats"][1] + sorcerer["stats"][5]


def test_life_domain_heals_more(tmp_path):
    duel = Duel(tmp_path, "cleric")
    with duel.store._transaction(write=True) as db:
        party = duel.rules._party(db, SCENE)
        party["onur"]["hp"] = 1
        duel.rules._save(db, SCENE, duel.rules._load(db, SCENE), party)
    duel.do("cure_wounds")
    wisdom = duel.sheet["stats"][4]
    assert duel.pc["hp"] == min(duel.pc["max_hp"], 1 + 6 + wisdom + 3)


def test_the_hunter_presses_a_wound(tmp_path):
    duel = Duel(tmp_path, "ranger")
    plain = duel.do("attack")
    duel.next()
    assert duel.do("attack") == plain + 3


def test_cutting_words_only_when_it_could_matter(tmp_path):
    duel = Duel(tmp_path, "bard", die=6)
    armor, before = duel.sheet["ac"], duel.pc["hp"]
    duel.dice["d20"] = armor - 3  # tam zırhı bulan darbe
    duel.do("end")
    assert duel.pc["hp"] == before
    assert class_powers.left(duel.pc, duel.sheet, "inspiration") == class_powers.pools(duel.sheet)["inspiration"] - 1


def test_sacred_weapon_costs_no_action(tmp_path):
    duel = Duel(tmp_path, "paladin")
    duel.do("sacred_weapon")
    assert duel.do("attack") > 0 and class_powers.left(duel.pc, duel.sheet, "channel") == 1


def test_thief_climbs_with_dexterity():
    sheet = {"archetype": "rogue", "level": 3, "stats": (0, 4, 0, 0, 0, 0), "skills": []}
    offer = {"ability": "str", "skill": "athletics", "proficient": False}
    assert RulesRoom._check_parts(sheet, offer)[0] == 4 and RulesRoom._check_parts(sheet | {"level": 2}, offer)[0] == 0


@pytest.mark.parametrize("archetype", CLASSES)
def test_every_class_has_something_new_at_each_step(archetype):
    has = [class_powers.features({"archetype": archetype, "level": level}) for level in (1, 3)]
    assert len(has[1]) > len(has[0])
    assert class_powers.subclass({"archetype": archetype, "level": 3}) == CLASSES[archetype]["subclass"]
    assert class_powers.subclass({"archetype": archetype, "level": 2}) is None


@pytest.mark.parametrize(
    ("said", "power"),
    [
        ("Öfkeleniyorum!", "rage"),
        ("Rage'e giriyorum.", "rage"),
        ("Scorching Ray atıyorum.", "scorching_ray"),
        ("Yumruk yağdırıyorum!", "flurry"),
        ("Silahımı kutsuyorum.", "sacred_weapon"),
        ("Yumruk atıyorum.", None),
        ("Kılıcımı savuruyorum.", None),
    ],
)
def test_powers_are_called_by_name_or_in_turkish(said, power):
    assert power_said(words(said)) == power
    if power:
        assert combat_order(said, scene_entities("alley", False), "opponent_bandit") == power


def test_divine_smite_is_spent_only_by_a_blow_that_lands(tmp_path):
    duel = Duel(tmp_path, "paladin", level=2)
    plain = duel.do("attack")
    duel.next()
    slots, duel.dice["d20"] = duel.pc["slots"], 2
    assert duel.do("divine_smite") == 0 and class_powers.left(duel.pc, duel.sheet, "smite") == 1 + slots
    duel.next()
    duel.dice["d20"] = 15
    assert duel.do("divine_smite") == plain + 6  # 2d8, her zar 3
    assert duel.pc["slots"] == slots  # ilki ücretsiz
    with pytest.raises(ValueError):
        duel.do("potion")  # bonus action da gitti
    duel.next()
    duel.do("divine_smite")
    assert duel.pc["slots"] == slots - 1
    duel.next()
    duel.dice["d20"] = 20
    weapon = duel.sheet["weapon_dice"] * 3
    assert duel.do("divine_smite") == plain + weapon + 12  # kritik bütün zarları ikiler


def test_divine_smite_needs_level_two_and_a_free_bonus_action(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    with pytest.raises(ValueError):
        Duel(tmp_path / "a", "paladin", level=1).do("divine_smite")
    duel = Duel(tmp_path / "b", "paladin", level=2)
    duel.wound(5)
    duel.rules.declare(SCENE, "onur", "divine_smite")
    duel.do("lay_on_hands")
    before = class_powers.left(duel.pc, duel.sheet, "smite")
    assert duel.rules.strike(SCENE, "onur", "s")["success"]  # söz boşa gitmez: düz darbe olur
    assert class_powers.left(duel.pc, duel.sheet, "smite") == before


def test_action_surge_gives_one_more_action(tmp_path):
    duel = Duel(tmp_path, "fighter", level=2)
    plain = duel.do("attack")
    with pytest.raises(ValueError):
        duel.do("attack")
    duel.do("action_surge")
    assert duel.do("attack") == plain
    with pytest.raises(ValueError):
        duel.do("attack")
    with pytest.raises(ValueError):
        duel.do("action_surge")


def test_action_surge_before_the_blow_does_not_carry_over(tmp_path):
    duel = Duel(tmp_path, "fighter", level=2)
    duel.do("action_surge")
    duel.do("attack")
    duel.do("attack")
    duel.next()
    duel.do("attack")
    with pytest.raises(ValueError):
        duel.do("attack")


def test_a_spoken_action_surge_swings_twice(tmp_path):
    duel = Duel(tmp_path, "fighter", level=2)
    plain = duel.do("attack")
    duel.next()
    before = duel.foe()
    duel.rules.declare(SCENE, "onur", "action_surge")
    assert duel.rules.strike(SCENE, "onur", "s")["roll"]["die"] == 15
    assert before - duel.foe() == 2 * plain
    assert duel.rules.strike(SCENE, "onur", "s")["roll"]["die"] == 15  # yinelenen istek yeniden vurmaz
    assert before - duel.foe() == 2 * plain


def test_second_wind_heals_and_is_not_wasted(tmp_path):
    duel = Duel(tmp_path, "fighter", level=1)
    with pytest.raises(ValueError):
        duel.do("second_wind")
    assert class_powers.left(duel.pc, duel.sheet, "wind") == 2
    duel.wound(9)
    before = duel.pc["hp"]
    duel.do("second_wind")
    assert duel.pc["hp"] == before + 3 + 1 and class_powers.left(duel.pc, duel.sheet, "wind") == 1


def test_lay_on_hands_takes_only_what_the_wound_needs(tmp_path):
    duel = Duel(tmp_path, "paladin")
    duel.wound(4)
    duel.do("lay_on_hands")
    assert duel.pc["hp"] == duel.pc["max_hp"] and class_powers.left(duel.pc, duel.sheet, "lay") == 11
    duel.next()
    duel.wound(20)
    before = duel.pc["hp"]
    duel.do("lay_on_hands")
    assert duel.pc["hp"] == before + 11
    duel.next()
    with pytest.raises(ValueError):
        duel.do("lay_on_hands")


def test_hunters_mark_adds_a_die_until_a_wound_breaks_it(tmp_path):
    duel = Duel(tmp_path, "ranger", level=1)
    plain = duel.do("attack")
    duel.next()
    duel.do("hunters_mark")
    assert duel.do("attack") == plain + 3
    duel.dice["d20"] = 20  # rakip isabet eder, CON save de tutar
    duel.do("end")
    assert duel.fight["marking"] == ["onur"]
    dice = iter([19, 1])  # isabet, tutmayan save
    duel.rules.d20 = lambda: next(dice)
    duel.do("end")
    assert duel.fight["marking"] == []


def test_eldritch_blast_grows_with_agonizing_blast(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    first, second = Duel(tmp_path / "a", "warlock", level=1), Duel(tmp_path / "b", "warlock", level=2)
    slots = first.pc["slots"]
    assert first.do("eldritch_blast") == 3 and first.pc["slots"] == slots
    assert second.do("eldritch_blast") == 3 + second.sheet["stats"][5]
    assert "eldritch_blast" in first.rules.projection(SCENE, "onur")["spells"]
    (tmp_path / "c").mkdir()
    with pytest.raises(ValueError):
        Duel(tmp_path / "c", "wizard").do("eldritch_blast")


def test_lore_bard_learns_three_new_skills(tmp_path):
    duel = Duel(tmp_path, "bard")
    skills = duel.sheet["skills"]
    assert len(duel.sheet["lore"]) == 3 and len(skills) == len(set(skills))
    text = dict(class_powers.features(duel.sheet))["Bonus Proficiencies"]
    assert all(SKILLS[key][0] in text for key in duel.sheet["lore"])


def sleight(duel):
    duel.count += 1
    duel.rules.offer_auto(SCENE, "onur", "sleight_of_hand", f"z{duel.count}", dc=12, origin="player")
    return duel.rules.resolve_check(SCENE, "onur", f"c{duel.count}")


def test_fast_hands_leaves_the_action_for_a_blow(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    thief, novice = Duel(tmp_path / "a", "rogue"), Duel(tmp_path / "b", "rogue", level=2)
    sleight(thief)
    assert thief.do("attack") > 0
    novice.dice["d20"] = 12
    before = novice.fight["round"]
    reply = sleight(novice)["text"]
    assert novice.fight["round"] == before + 1 and "kontrolü" in reply  # eylem gitti: rakip oynadı, sıra döndü


def test_cunning_action_strikes_and_slips_away_unhurt(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    for path, archetype, safe in ((tmp_path / "a", "rogue", True), (tmp_path / "b", "ranger", False)):
        duel = Duel(path, archetype, level=2)
        duel.do("attack")
        before, duel.dice["d20"] = duel.pc["hp"], 19
        duel.do("retreat")
        assert (duel.pc["hp"] == before) is safe


KNOWN = {"divine_smite", "action_surge", "second_wind", "lay_on_hands", "hunters_mark", "eldritch_blast", "cure_wounds"}


@pytest.mark.parametrize(
    ("said", "known", "order"),
    [
        ("Divine Smite!", KNOWN, "divine_smite"),
        ("Hayduda Divine Smite!", KNOWN, "divine_smite"),
        ("Tamam, Divine Smite yapıyorum.", KNOWN, "divine_smite"),
        ("Divine Smite?", KNOWN, None),
        ("Hayduda Divine Smite ile vuruyorum.", KNOWN, "divine_smite"),
        ("Kutsal darbe indiriyorum!", KNOWN, "divine_smite"),
        ("Action Surge kullanıyorum.", KNOWN, "action_surge"),
        ("İki kez vuruyorum!", KNOWN, "action_surge"),
        ("İki kez vuruyorum!", {"rage"}, "attack"),  # bilmeyen için düz darbe
        ("Eldritch Blast atıyorum.", KNOWN, "eldritch_blast"),
        ("Second Wind!", KNOWN, "second_wind"),
        ("Nefesimi topluyorum.", KNOWN, "second_wind"),
        ("Ellerimi yarasına koyuyorum.", KNOWN, "lay_on_hands"),
        ("Kaya'yı iyileştiriyorum.", KNOWN, "lay_on_hands"),
        ("Kaya'yı iyileştiriyorum.", {"cure_wounds"}, "cure_wounds"),
        ("Kaya'yı iyileştiriyorum.", set(), None),
        ("Hunter's Mark koyuyorum.", KNOWN, "hunters_mark"),
        ("Haydudu işaretliyorum.", KNOWN, "hunters_mark"),
        ("Kapıyı işaretliyorum.", KNOWN, None),
        ("Selma'ya Eldritch Blast atıyorum.", KNOWN, None),
        ("Divine Smite nasıl çalışıyor?", KNOWN, None),
        ("Action Surge kullanmıyorum.", KNOWN, None),
        ("Birazdan Divine Smite yapacağım.", KNOWN, None),
        ("Alev oku atıyorum.", {"fire_bolt"}, "fire_bolt"),
    ],
)
def test_new_powers_are_spoken(said, known, order):
    assert combat_order(said, scene_entities("alley", False), "opponent_bandit", known) == order


@pytest.mark.parametrize(
    ("said", "others", "answer"),
    [
        ("Kaya'yı iyileştiriyorum.", {"guest": "Kaya Demir"}, ("guest", True)),
        ("Arkadaşıma ellerimi koyuyorum.", {"guest": "Kaya Demir"}, ("guest", True)),
        ("Arkadaşımı iyileştiriyorum.", {"guest": "Kaya", "p3": "Derin"}, (None, False)),
        ("Kaya, kendimi iyileştiriyorum.", {"guest": "Kaya"}, (None, True)),
        ("Lay on Hands!", {"guest": "Kaya"}, (None, True)),
        ("Ellerimi koyuyorum.", {"guest": "El"}, (None, True)),
    ],
)
def test_who_is_healed(said, others, answer):
    assert healed(said, others) == answer


class SpokenAtTheTableTests(TableCase):
    """Sözden zara: gerçek sunucu, sabit zar, DM modeli yok."""

    def become(self, archetype, level, seat="onur"):
        room = self.room.state["local_room"]["id"]
        with self.store._transaction() as db:
            rows = [json.loads(row["scope"]) for row in db.execute("SELECT scope FROM scenes")]
        scene = next(Scene(*row) for row in rows if row[3] == "alley" and room in row[1])
        count, options = CLASSES[archetype]["skills"]
        free = [skill for skill in options if skill not in ("athletics", "intimidation")][:count]
        picks = {f"class_skill_{index}": skill for index, skill in enumerate(free, 1)}
        sheet = form(archetype=archetype, equipment=KIT[archetype], name=f"{archetype} kisi") | picks
        self.store.rules.create_character(scene, seat, sheet)
        with self.store._transaction(write=True) as db:
            self.store.rules.advance_party(db, scene, level)
        self.scene = scene

    def pc(self, seat="onur"):
        with self.store._transaction() as db:
            return self.store.rules._party(db, self.scene)[seat]

    def hurt(self, seat, hp):
        with self.store._transaction(write=True) as db:
            party = self.store.rules._party(db, self.scene)
            party[seat]["hp"] -= hp
            self.store.rules._save(db, self.scene, self.store.rules._load(db, self.scene), party)

    def test_a_smite_that_opens_the_fight_is_kept(self):
        self.become("paladin", 2)
        self.say("Hayduda Divine Smite ile saldırıyorum!", key="a")
        self.assertEqual(self.fight()[1]["declared"], {"onur": "divine_smite"})

    def test_the_dice_screen_names_the_power_and_opens_again_when_it_is_said_again(self):
        self.become("paladin", 2)
        self.say("Hayduda saldırıyorum!", key="a")
        first = self.alley()["rules"]
        self.say("Divine Smite!", key="b")
        second = self.alley()["rules"]
        self.assertEqual((first["strike_with"], second["strike_with"]), (None, "Divine Smite"))
        self.assertTrue(first["strike"] and second["strike"] and first["strike_calls"] != second["strike_calls"])

    def test_a_power_and_a_blow_in_one_breath(self):
        self.become("ranger", 1)
        self.say("Hayduda saldırıyorum!", key="a")
        reply = self.say("Haydudu işaretleyip ok atıyorum.", key="b")
        self.assertEqual(reply["roll_note"], "Zarını at.")
        fight = self.fight()[1]
        self.assertEqual((fight["marking"], fight["declared"]), (["onur"], {"onur": "attack"}))

    def test_healing_words_reach_the_friend_who_is_named(self):
        self.room.seat()
        self.become("paladin", 1)
        self.become("fighter", 1, seat="guest")
        self.say("Hayduda saldırıyorum!", key="a")
        self.hurt("guest", 4)
        early = self.say("Arkadaşıma ellerimi koyuyorum.", key="b")
        self.assertIn("kendi sıranda", early["roll_note"])
        self.room.post("guest", BASE + "/rules/action", {"request_key": "e", "action": "end"}).raise_for_status()
        self.say("Arkadaşıma ellerimi koyuyorum.", key="c")
        guest = self.pc("guest")
        self.assertEqual((guest["hp"], self.pc()["spent"]), (guest["max_hp"], {"lay": 4}))


def test_expertise_doubles_the_bonus_of_what_the_class_does_best():
    sheet = {
        "archetype": "rogue",
        "level": 1,
        "stats": (0, 3, 0, 0, 0, 0),
        "skills": ["insight", "stealth", "acrobatics"],
    }
    assert class_powers.expertise(sheet) == ["stealth", "acrobatics"]
    offer = {"ability": "dex", "skill": "stealth", "proficient": False}
    assert RulesRoom._check_parts(sheet, offer) == (3, 4)
    assert class_powers.expertise(sheet | {"archetype": "wizard", "level": 2}) == []  # bilgi skill'i yok


def test_defense_style_raises_the_armor():
    sheet = {"archetype": "paladin", "ac": 18}
    assert [class_powers.armor(sheet | {"level": level}) for level in (1, 2)] == [18, 19]
    assert class_powers.armor(sheet | {"archetype": "wizard", "level": 3}) == 18


def test_level_four_pools_and_the_raised_ability():
    assert class_powers.pools({"archetype": "fighter", "level": 4})["wind"] == 3
    assert class_powers.pools({"archetype": "wizard", "level": 4})["slots2"] == 3
    rows = dict(class_powers.features({"archetype": "wizard", "level": 4, "asi": ["dex", "con"]}))
    assert rows["Ability Score Improvement"] == "Yükselen: DEX +1, CON +1."


def test_graze_hurts_on_a_miss_and_vex_opens_the_next_blow(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    fighter = Duel(tmp_path / "a", "fighter", level=1, d20=2)
    assert fighter.do("attack") == (fighter.sheet["stats"][0] if fighter.sheet["gear"] == "heavy" else 0)
    ranger = Duel(tmp_path / "b", "ranger", level=1)
    ranger.do("attack")
    assert "onur" in ranger.fight["edge"]
    ranger.next()
    dice = iter([2, 18])  # Advantage: yüksek olan sayılır
    ranger.rules.d20 = lambda: next(dice)
    assert ranger.do("attack") > 0


def test_sap_spoils_the_next_blow_of_the_foe(tmp_path):
    duel = Duel(tmp_path, "paladin", level=1)
    duel.do("attack")
    before, dice = duel.pc["hp"], iter([20, 2])
    duel.rules.d20 = lambda: next(dice)
    duel.do("end")
    assert duel.pc["hp"] == before and not duel.fight.get("sapped")


def test_monk_turns_one_blow_aside(tmp_path):
    duel = Duel(tmp_path, "monk", die=3)
    before, duel.dice["d20"] = duel.pc["hp"], 19
    duel.do("end")  # 3 + 1 hasar, 3 + Dexterity + 3 saptırma
    assert duel.pc["hp"] == before and duel.fight["deflected"] == {"onur": 1}


def test_wolf_bites_knocks_down_and_cannot_cast(tmp_path):
    duel = Duel(tmp_path, "druid", level=2)
    duel.do("wild_shape")
    assert duel.do("attack") == 3 + 2 and duel.fight["enemy_prone"]
    with pytest.raises(ValueError):
        duel.do("cure_wounds")
    before, duel.dice["d20"] = duel.pc["hp"], 19
    duel.do("end")
    assert before - duel.pc["hp"] == 4 - 2  # geçici can level kadar
    duel.do("wild_shape")  # geri dönmek hak yemez
    assert not duel.fight["wild"] and class_powers.left(duel.pc, duel.sheet, "wild") == 1


def test_innate_sorcery_and_quickened_spell(tmp_path):
    duel = Duel(tmp_path, "sorcerer", level=2)
    duel.do("innate_sorcery")
    assert duel.fight["innate"] == ["onur"]
    duel.do("fire_bolt")
    duel.next()
    assert duel.do("quickened_spell") == 3 and duel.do("fire_bolt") == 3
    duel.next()
    with pytest.raises(ValueError):
        duel.do("quickened_spell")


def test_divine_spark_and_preserve_life(tmp_path):
    duel = Duel(tmp_path, "cleric", d20=2)
    assert duel.do("divine_spark") == 3 + duel.sheet["stats"][4]
    duel.next()
    with pytest.raises(ValueError):
        duel.do("preserve_life")  # kimse ağır yaralı değil
    top = duel.pc["max_hp"]
    duel.wound(top - 1)
    duel.do("preserve_life")
    assert duel.pc["hp"] == min(top // 2, 16) and class_powers.left(duel.pc, duel.sheet, "channel") == 0


def test_steady_aim_needs_still_feet(tmp_path):
    duel = Duel(tmp_path, "rogue")
    plain = duel.do("attack")
    duel.next()
    duel.do("steady_aim")
    assert duel.do("attack") >= plain and duel.fight["distance"] == 0
    duel.next()
    duel.do("move", feet=1)
    with pytest.raises(ValueError):
        duel.do("steady_aim")


def test_inspiration_saves_a_near_miss_once(tmp_path):
    duel = Duel(tmp_path, "fighter", level=1, d20=2, die=6)
    with duel.store._transaction(write=True) as db:
        fight, party = duel.rules._load(db, SCENE), duel.rules._party(db, SCENE)
        duel.rules._save(db, SCENE, fight | {"inspired": ["onur"]}, party)
    mod = duel.sheet["stats"][0] + 2
    duel.dice["d20"] = 12 - mod - 3  # üç eksik
    duel.do("attack")
    assert duel.fight["inspired"] == []


@pytest.mark.parametrize(
    ("said", "order"),
    [
        ("Kaya'ya ilham veriyorum.", "bardic_inspiration"),
        ("Bardic Inspiration!", "bardic_inspiration"),
        ("Kurda dönüşüyorum.", "wild_shape"),
        ("Divine Spark!", "divine_spark"),
        ("Nişan alıyorum.", "steady_aim"),
        ("İksir içiyorum.", "potion"),
        ("Haydudu itiyorum.", "shove"),
        ("Kapıyı itiyorum.", None),
        ("Haydudun dikkatini dağıtıyorum.", "help"),
        ("Haydudu ısırıyorum.", "attack"),
    ],
)
def test_the_rest_of_the_powers_are_spoken_too(said, order):
    known = {"bardic_inspiration", "wild_shape", "divine_spark", "steady_aim", "potion", "shove", "help"}
    assert combat_order(said, scene_entities("alley", False), "opponent_bandit", known) == order


def test_first_level_slots_have_a_spell_to_go_to(tmp_path):
    for index, (archetype, spell, damage) in enumerate(
        (("wizard", "magic_missile", 12), ("cleric", "guiding_bolt", 12), ("druid", "thunderwave", 6))
    ):
        (tmp_path / str(index)).mkdir()
        duel = Duel(tmp_path / str(index), archetype, level=1, d20=19 if archetype == "cleric" else 2)
        slots = duel.pc["slots"]
        assert duel.do(spell) == damage and duel.pc["slots"] == slots - 1
        assert ("any" in duel.fight.get("edge", {})) is (spell == "guiding_bolt")


def test_spellcasters_meet_a_rival_with_less_health():
    from tools import combat_difficulty

    assert class_powers.GENTLE < set(CLASSES)
    result = combat_difficulty.measure(1, 3, 10, rival="worker_cassim")
    assert result["galibiyet"] >= 0.6
