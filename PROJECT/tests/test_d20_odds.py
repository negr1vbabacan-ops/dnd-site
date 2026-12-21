import unittest
from fractions import Fraction
from itertools import product

from d20_odds import attack_odds, check_odds


class D20OddsTests(unittest.TestCase):
    def test_documented_example(self):
        self.assertEqual(check_odds(target=15, modifier=3), Fraction(9, 20))
        self.assertEqual(check_odds(target=15, modifier=3, mode="advantage"), Fraction(279, 400))
        self.assertEqual(check_odds(target=15, modifier=3, mode="disadvantage"), Fraction(81, 400))

    def test_ordinary_check_boundaries(self):
        self.assertEqual(check_odds(target=25, modifier=0), 0)
        self.assertEqual(check_odds(target=1, modifier=0), 1)
        self.assertEqual(check_odds(target=1, modifier=-2), Fraction(9, 10))

    def test_attack_natural_rolls_and_critical_separation(self):
        hard = attack_odds(armor_class=40, modifier=0)
        easy = attack_odds(armor_class=1, modifier=20)
        self.assertEqual(hard.hit, Fraction(1, 20))
        self.assertEqual(hard.critical, hard.hit)
        self.assertEqual(easy.hit, Fraction(19, 20))
        self.assertEqual(easy.critical, Fraction(1, 20))

    def test_attack_matches_all_outcomes(self):
        draws = list(product(range(1, 21), repeat=2))
        for mode, choose in (("advantage", max), ("disadvantage", min)):
            for armor_class in (1, 15, 40):
                with self.subTest(mode=mode, armor_class=armor_class):
                    results = [choose(pair) for pair in draws]
                    hit = sum(roll == 20 or (roll != 1 and roll + 3 >= armor_class) for roll in results)
                    odds = attack_odds(armor_class=armor_class, modifier=3, mode=mode)
                    self.assertEqual(odds.hit, Fraction(hit, 400))
                    self.assertEqual(odds.critical, Fraction(results.count(20), 400))

    def test_invalid_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            check_odds(target=15, modifier=3, mode="both")


if __name__ == "__main__":
    unittest.main()
