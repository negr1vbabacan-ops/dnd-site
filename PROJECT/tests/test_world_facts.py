"""Kanon soruları: world pack bilgisi DM bağlamına girer, secret girmez."""

import json
from fractions import Fraction

import ollama_dm
import world_pack
from d20_odds import AttackOdds
from dm_turn import TurnContext

from game_store import Scene


def test_ad_gecen_kanon_kaydi_gelir():
    assert [f["ad"] for f in ollama_dm.world_facts("Veyra neden parçalandı?")] == ["Veyra"]
    assert ollama_dm.world_facts("Korvath nasıl bir yer?")[0]["ad"] == "Korvath"
    assert ollama_dm.world_facts("Ael hâlâ gökte mi?")[0]["ad"] == "Ael"
    assert ollama_dm.world_facts("merhaba") == []


def test_dunya_adi_sorusunda_kurucu_uydurulmaz():
    fact = ollama_dm.world_facts("Vaelthar'ın kurucusu kimdi?")[0]
    assert fact["ad"] == "Vaelthar" and "kurucusu yok" in fact["ozet"]


def test_hicbir_kayit_secret_veya_clue_sizdirmaz():
    pack = world_pack.load_pack()
    secrets = [t.lower() for t in world_pack._secret_terms()]
    assert secrets
    for entry in pack["entries"]:
        for fact in ollama_dm.world_facts(entry["name"]):
            blob = json.dumps(fact, ensure_ascii=False).lower()
            assert not any(term in blob for term in secrets), (entry["name"], fact)


def test_baglam_modele_gider():
    seen = []

    def chat(payload):
        seen.append(payload["messages"][-1]["content"])
        reply = {
            "narration": "Veyra'nın parçalanışı, eski kayıtlara göre dünyayı değiştirdi.",
            "intent": "open",
            "target_id": None,
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    turn = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", "alley"),
        "Veyra neden parçalandı?",
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        (),
        player="Mira",
    )
    ollama_dm.make_dm("x", chat)(turn)
    assert "bilinen_dunya_bilgisi" in seen[0] and "Veyra" in seen[0]


def _ask(*texts):
    calls, queue = [], list(texts)

    def chat(payload):
        calls.append(payload)
        reply = {
            "narration": queue.pop(0),
            "intent": "npc_speech",
            "target_id": "guard_selma",
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    turn = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", "alley"),
        "Korvath nasıl bir yer?",
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        (),
        player="Mira",
        spoken=True,
    )
    return ollama_dm.make_dm("x", chat)(turn), calls


def test_yalniz_etiket_yanlissa_ikinci_cagri_yapilmaz():
    text = "Korvath, çanlarıyla ünlü bir geçiş kentidir."
    decision, calls = _ask(text)
    assert decision.narration == text and decision.target_id is None and len(calls) == 1


def test_kanon_sorusunda_npc_cevabi_once_dm_sesine_cevrilir_ama_atilmaz():
    bad = 'Selma omuz silker. "Korvath çanlarıyla ünlüdür."'
    good = "Korvath, çanlarıyla ünlü bir geçiş kentidir."
    decision, calls = _ask(bad, good)
    assert len(calls) == 2 and decision.narration == good
    decision, calls = _ask(bad, bad)
    assert len(calls) == 2 and decision.narration == bad  # "anlamadım" yerine geçerli cevap
