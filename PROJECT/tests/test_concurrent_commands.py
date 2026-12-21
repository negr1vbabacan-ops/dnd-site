"""Plan 1.12: iki oyuncu aynı anda saldırınca iki olay da sırayla kaydedilir."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from game_store import TABLE_TURN, GameStore, Scene

SEATS = ("onur", "guest", "third", "fourth")


class ConcurrentAttackTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = GameStore(Path(directory.name) / "game.sqlite", roll_d20=lambda: 17)

    def _scene(self, name, hp=40):
        scene = Scene("vaelthar", "ashes", "session-1", name)
        self.store.create_scene(scene, visible_to=SEATS, active_player=TABLE_TURN, hp=hp,
                                armor_class=15, attack_modifier=3, damage_on_hit=4)
        return scene

    def _attack_together(self, scene, players):
        start = Barrier(len(players))

        def strike(player):
            start.wait()  # İki iş parçacığı da aynı anda yazmaya girer.
            return self.store.attack(scene, player, f"{player}-attack")

        with ThreadPoolExecutor(max_workers=len(players)) as pool:
            return list(pool.map(strike, players))

    def test_two_simultaneous_attacks_are_both_recorded_in_order(self):
        for round_ in range(15):
            with self.subTest(round=round_):
                scene = self._scene(f"brawl-{round_}")
                results = self._attack_together(scene, ("onur", "guest"))
                events = self.store.view(scene, "third")["events"]
                self.assertEqual(len(events), 2)
                self.assertEqual([event["sequence"] for event in events], [1, 2])
                self.assertEqual({event["actor"] for event in events}, {"onur", "guest"})
                self.assertEqual(len({event["event_id"] for event in events}), 2)
                # İkinci olay birincinin bıraktığı HP'den başlar: kayıp güncelleme yok.
                self.assertEqual(events[0]["hp_before"], 40)
                self.assertEqual(events[1]["hp_before"], events[0]["hp"])
                self.assertEqual(self.store.view(scene, "onur")["hp"], 32)
                self.assertEqual(sorted(r["sequence"] for r in results), [1, 2])

    def test_four_simultaneous_attacks_keep_a_gapless_sequence(self):
        scene = self._scene("melee")
        self._attack_together(scene, SEATS)
        events = self.store.view(scene, "onur")["events"]
        self.assertEqual([event["sequence"] for event in events], [1, 2, 3, 4])
        self.assertEqual({event["actor"] for event in events}, set(SEATS))
        self.assertEqual([event["hp_before"] for event in events], [40, 36, 32, 28])

    def test_simultaneous_finishing_blows_kill_once(self):
        scene = self._scene("last-stand", hp=4)
        outcomes = []

        def strike(player):
            try:
                return self.store.attack(scene, player, f"{player}-attack")
            except ValueError as error:  # "The target is already dead"
                return error

        start = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda p: (start.wait(), strike(p))[1], ("onur", "guest")))
        events = self.store.view(scene, "onur")["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["hp"], 0)
        self.assertEqual(sum(isinstance(outcome, ValueError) for outcome in outcomes), 1)


if __name__ == "__main__":
    unittest.main()
