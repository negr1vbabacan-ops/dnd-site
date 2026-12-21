"""FAZ 1 acceptance gate K1: a seed must make a run replayable.

The gate says "same command + same seed = same mechanical outcome". Before this
existed the dice came from `secrets.randbelow`, which cannot be seeded at all,
so the claim was untestable.

What is compared is the *mechanics*: initiative, roll, hit, damage, resulting hp.
`event_id` is deliberately excluded -- a replay is a new event with the same
outcome, not the same row copied, and that distinction is the point.
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dice import crypto, seeded

from game_store import GameStore
from room_app import scene_for

AUDIENCE = ("onur", "guest")
# Bookkeeping, not outcome: a fresh replay still mints fresh event identities.
IGNORED = ("event_id",)


class DeterministicReplay(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.scene = scene_for("alley")

    def build(self, name, **kwargs):
        store = GameStore(self.dir / name, **kwargs)
        store.create_scene(
            self.scene,
            visible_to=AUDIENCE,
            active_player="onur",
            hp=8,
            armor_class=15,
            attack_modifier=3,
            damage_on_hit=4,
        )
        return store

    @staticmethod
    def mechanics(events):
        return [{key: value for key, value in event.items() if key not in IGNORED} for event in events]

    def run_script(self, name, **kwargs):
        """The same fixed command sequence, in its own database.

        Initiative is rolled by the seed, so the seat holding the first turn is
        itself an outcome: the script has to follow whoever won it.
        """
        store = self.build(name, **kwargs)
        store.rules.start(self.scene, "start", 5)
        turn = store.rules.projection(self.scene, "onur")["turn"]
        actor = turn if turn in AUDIENCE else "onur"
        store.rules.act(self.scene, actor, "strike", "attack")
        return store, self.mechanics(store.view(self.scene, "onur")["events"])

    def test_same_seed_replays_the_same_mechanics(self):
        _, first = self.run_script("a.sqlite", seed=4242)
        _, second = self.run_script("b.sqlite", seed=4242)
        self.assertTrue(first)
        self.assertEqual(first, second)

    def test_different_seed_gives_a_different_stream(self):
        _, first = self.run_script("a.sqlite", seed=1)
        _, second = self.run_script("b.sqlite", seed=2)
        self.assertNotEqual(first, second)

    def test_no_seed_stays_unpredictable(self):
        left = self.build("c.sqlite")
        right = self.build("d.sqlite")
        self.assertFalse(left.dice.reproducible)
        self.assertFalse(right.dice.reproducible)
        self.assertNotEqual([left.dice.d20() for _ in range(20)], [right.dice.d20() for _ in range(20)])

    def test_explicit_roller_still_wins_over_a_seed(self):
        # Backwards compatibility: callers and tests that inject a roller keep it.
        store = self.build("e.sqlite", roll_d20=lambda: 17, seed=999)
        self.assertEqual(store.rules.d20(), 17)
        self.assertTrue(store.dice.reproducible)

    def test_seed_reaches_the_damage_die_not_just_the_d20(self):
        # A die that ignored the seed would replay initiative but not damage.
        _, first = self.run_script("f.sqlite", seed=7)
        _, replayed = self.run_script("g.sqlite", seed=7)
        damages = [event["damage"] for event in first if "damage" in event]
        self.assertTrue(damages, "the scripted attack produced no damage to compare")
        self.assertEqual([event.get("damage") for event in replayed], [event.get("damage") for event in first])

    def test_the_scenario_repeats_twenty_times_identically(self):
        """FAZ 1 gate K5: the scenario has to be repeatable at least 20 times.

        Each repetition is a brand-new database, so nothing is carried over in
        memory: the only thing making them agree is the seed.
        """
        runs = []
        for index in range(20):
            _, events = self.run_script(f"rep{index}.sqlite", seed=20261219)
            runs.append(events)
        self.assertTrue(runs[0])
        for index, events in enumerate(runs[1:], start=2):
            self.assertEqual(events, runs[0], f"repetition {index} diverged from the first")

    def test_seeded_source_contract(self):
        with self.assertRaises(ValueError):
            seeded(None)
        self.assertFalse(crypto().reproducible)
        self.assertTrue(seeded("vaelthar").reproducible)
        stream = seeded("vaelthar")
        self.assertTrue(all(1 <= stream.d20() <= 20 for _ in range(200)))
        with self.assertRaises(ValueError):
            crypto().die(0)


if __name__ == "__main__":
    unittest.main()
