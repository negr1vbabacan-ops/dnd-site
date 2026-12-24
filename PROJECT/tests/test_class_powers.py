"""Class ve subclass güçleri: hak sayısı, zar ve hasar (SRD 5.2.1). Zarlar sabit, DM modeli yok."""

import class_powers
import pytest
from combat_intent import combat_order, power_said
from player_intent import scene_entities
from reflex import words
from rules_room import RulesRoom
from srd52 import CLASSES
from test_levels import KIT
from test_srd52 import form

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
