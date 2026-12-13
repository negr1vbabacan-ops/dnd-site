"""Exact probabilities for ordinary d20 checks and baseline attacks."""

from fractions import Fraction
from typing import Literal, NamedTuple

RollMode = Literal["normal", "advantage", "disadvantage"]


class AttackOdds(NamedTuple):
    hit: Fraction
    critical: Fraction


def _probability(successful_faces: int, mode: RollMode) -> Fraction:
    p = Fraction(successful_faces, 20)
    if mode == "normal":
        return p
    if mode == "advantage":
        return 1 - (1 - p) ** 2
    if mode == "disadvantage":
        return p**2
    raise ValueError(f"Unknown d20 roll mode: {mode!r}")


def check_odds(*, target: int, modifier: int, mode: RollMode = "normal") -> Fraction:
    """Probability of meeting the target on an ordinary check or save."""
    successful_faces = sum(roll + modifier >= target for roll in range(1, 21))
    return _probability(successful_faces, mode)


def attack_hits(roll: int, armor_class: int, modifier: int) -> bool:
    return roll == 20 or (roll != 1 and roll + modifier >= armor_class)


def attack_odds(*, armor_class: int, modifier: int, mode: RollMode = "normal") -> AttackOdds:
    """Return the total hit chance and its critical-hit subset."""
    hit_faces = sum(attack_hits(roll, armor_class, modifier) for roll in range(1, 21))
    return AttackOdds(hit=_probability(hit_faces, mode), critical=_probability(1, mode))
