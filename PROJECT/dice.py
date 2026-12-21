"""Dice sources.

A d20 game needs two very different things from randomness, and they must never
be confused by accident:

* Default -- cryptographic randomness. Two players typing the same command must
  not be able to predict, reproduce or influence each other's rolls.
* Seeded -- reproducible. The acceptance gate (a verified event has to yield the
  same mechanical outcome twice) and any future audit/replay screen need to be
  able to re-run a campaign and land on identical numbers.

Seeded mode is strictly opt-in. Nothing becomes deterministic by default, and a
caller that wants replay has to say so.
"""

from random import Random
from secrets import randbelow

D20 = 20


class Dice:
    """One stream feeding both the d20 and the arbitrary-sided die.

    Sharing a single stream matters: initiative, attacks and damage have to be
    reproducible *together*, not as three independent sequences.
    """

    def __init__(self, rng=None):
        self._rng = rng

    @property
    def reproducible(self):
        return self._rng is not None

    def d20(self):
        return self.die(D20)

    def die(self, sides):
        if type(sides) is not int or sides < 1:
            raise ValueError("A die needs a positive whole number of sides")
        if self._rng is None:
            return randbelow(sides) + 1
        return self._rng.randrange(1, sides + 1)


def crypto():
    """Default source: unpredictable, not replayable."""
    return Dice()


def seeded(seed):
    """Reproducible source. Same seed replays the same rolls in the same order."""
    if seed is None:
        raise ValueError("A seeded source needs a seed")
    return Dice(Random(seed))
