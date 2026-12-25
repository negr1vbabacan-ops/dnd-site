"""Açılış dövüşü ne formalite ne ölüm tuzağı olsun (tools/combat_difficulty.py; tohum sabit)."""

from tools import combat_difficulty


def test_two_players_win_after_a_real_fight():
    result = combat_difficulty.measure(2, 1, 40)
    assert result["galibiyet"] >= 0.9 and result["ortalama_tur"] >= 1.8


def test_spending_every_power_does_not_end_the_last_fight_at_once():
    result = combat_difficulty.measure(2, 3, 40, rival="worker_cassim", powers=True)
    assert result["ortalama_tur"] >= 2.5
