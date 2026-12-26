"""Özet isteği: DM son söylediğini özetler; sahne betimlemesine ya da "anlamadım"a düşmez."""

import json
from fractions import Fraction

import ollama_dm
import pytest
from d20_odds import AttackOdds
from dm_turn import TurnContext

from game_store import Scene

LAST = "Altın Taç Kilisesi, tanrıların insanları sınamak için sustuğunu öğretir."
DIALOGUE = (("Mira", "Kilise ne öğretiyor?"), ("dm", LAST), ("dm", ollama_dm.CLARIFICATIONS[0].format(name="Selma")))


def _play(action, *replies):
    seen, queue = [], list(replies)

    def chat(payload):
        seen.append(json.loads(payload["messages"][-1]["content"]))
        text, kind = queue.pop(0)
        reply = {"narration": text, "intent": kind, "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    turn = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", "alley"),
        action,
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        DIALOGUE,
        player="Mira",
        spoken=True,
    )
    try:
        return ollama_dm.make_dm("x", chat)(turn), seen
    except ollama_dm.InvalidDMResponse:
        return None, seen


@pytest.mark.parametrize(
    "action", ["Son söylediğin şeyi kısaca özetler misin?", "Özet geçer misin?", "Son dediğini tekrar eder misin?"]
)
def test_ozet_istegi_son_dm_sozunu_baglama_koyar(action):
    text = "Kiliseye göre tanrılar insanları sınamak için susuyor."
    decision, seen = _play(action, (text, "out_of_character"))
    assert decision.narration == text and len(seen) == 1
    assert seen[0]["ozetlenecek_son_dm_sozleri"] == [LAST]
    assert "variety_scope" not in seen[0]


def test_ozet_iki_kez_reddedilirse_son_bilgi_yinelenir():
    bad = ('Selma fısıldar: "Yepyeni bir sır var."', "out_of_character")
    decision, seen = _play("Son söylediğini özetle", bad, bad)
    assert decision.narration == LAST and len(seen) == 2


@pytest.mark.parametrize("action", ["Selma, durumu özetle", "Kapıyı açıyorum"])
def test_npcye_hitap_ve_eylem_ozet_sayilmaz(action):
    ok = ("Selma kapının yanında bekliyor, gözü sende.", "open")
    _, seen = _play(action, ok, ok)
    assert "recap_scope" not in seen[0]
