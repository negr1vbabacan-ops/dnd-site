"""Açılış dövüşü ne formalite ne ölüm tuzağı olsun (tools/combat_difficulty.py; tohum sabit)."""

from tools import combat_difficulty


def test_two_players_win_after_a_real_fight():
    result = combat_difficulty.measure(2, 1, 40)
    assert result["galibiyet"] >= 0.9 and result["ortalama_tur"] >= 1.8
