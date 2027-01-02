"""DM çıktı denetimi: uydurma sayı, olay sonucu, özel ad, secret; yeniden dene ve şablon fallback."""

import json
import sys
from dataclasses import replace
from pathlib import Path

import dm_audit
import pytest
from dm_turn_log import TurnLog, record_turns
from memory_store import EntityRef, MemoryRecord
from ollama_dm import make_dm

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import dm_audit_eval  # noqa: E402


def kinds(text, turn=None):
    return {issue.kind for issue in dm_audit.audit(text, turn or dm_audit_eval.blank_turn())}


def test_corpus_has_no_false_positives_and_catches_everything():
    report = dm_audit_eval.measure()
    assert report["false_positives"] == 0, report["false_positive_texts"]
    assert report["missed"] == 0, report["missed_texts"]
    assert report["clean"] >= 30 and report["invented"] >= 20


def test_numbers_from_the_character_sheet_are_not_invented():
    turn = replace(dm_audit_eval.blank_turn(), player_character={"name": "Mira", "ability_scores": {"STR": 16}})
    assert "mechanic_number" not in kinds("Toplam on altı yük taşıyorsun.", turn)
    assert "mechanic_number" in kinds("Toplam on yedi hasar alıyorsun.", turn)


def test_player_named_entity_is_not_an_invention():
    turn = replace(dm_audit_eval.blank_turn("Brakkar'ı arıyorum"))
    assert "unknown_name" not in kinds("Kimse Brakkar'ı tanımıyor gibi.", turn)
    assert "unknown_name" in kinds("Kimse Brakkar'ı tanımıyor gibi.")


def test_clue_gated_names_need_context():
    assert "unknown_name" in kinds("Oren Vask kapıyı kapatıyor.")
    memory = MemoryRecord(
        1, "fact", "Oren Vask Vask hanesinin başı.", "public", (EntityRef("npc", "x"),), "s", "alley", 1
    )
    assert "unknown_name" not in kinds(
        "Oren Vask kapıyı kapatıyor.", replace(dm_audit_eval.blank_turn(), memories=(memory,))
    )


def test_resolved_check_allows_matching_outcome_only():
    turn = replace(dm_audit_eval.blank_turn(), resolved_check={"label": "Atletizm", "success": True, "natural": None})
    assert "event_claim" not in kinds("Başardın; ip sağlam tutuyor.", turn)
    assert "event_claim" in kinds("Başaramadın; ip kayıyor.", turn)
    assert "event_claim" in kinds("Başardın; ip sağlam tutuyor.")


def chat_sequence(*narrations):
    calls = []

    def chat(_payload):
        calls.append(1)
        text = narrations[min(len(calls), len(narrations)) - 1]
        return {
            "message": {
                "content": json.dumps(
                    {"narration": text, "intent": "action", "target_id": None, "allow_attack": False},
                    ensure_ascii=False,
                )
            }
        }

    chat.calls = calls
    return chat


GOOD = "Sis taşların arasından yükseliyor ve fener kısık yanıyor."
BAD_NAME = "Brakkar sisin içinden çıkıp sana doğru yürüyor."


def test_invented_name_is_regenerated_once():
    chat = chat_sequence(BAD_NAME, GOOD)
    decision = make_dm("fixture", chat)(dm_audit_eval.blank_turn("etrafa bakıyorum"))
    assert decision.narration == GOOD and not decision.fallback and len(chat.calls) == 2


def test_two_failures_fall_back_to_safe_template():
    chat = chat_sequence(BAD_NAME, "Thalindra yolun ortasında bekliyor.")
    decision = make_dm("fixture", chat)(dm_audit_eval.blank_turn("etrafa bakıyorum"))
    assert decision.fallback and "Brakkar" not in decision.narration and "Thalindra" not in decision.narration
    assert len(chat.calls) == 2


def test_clean_reply_costs_no_extra_call():
    chat = chat_sequence(GOOD)
    make_dm("fixture", chat)(dm_audit_eval.blank_turn("etrafa bakıyorum"))
    assert len(chat.calls) == 1


def test_audit_is_recorded_in_turn_log_without_text(tmp_path):
    chat = chat_sequence(BAD_NAME, GOOD)
    log = TurnLog(tmp_path / "turns.jsonl")
    record_turns(make_dm("fixture", chat), log)(dm_audit_eval.blank_turn("etrafa bakıyorum"))
    row = log.rows[0]
    assert row["audit"] == {"retried": True, "fallback": False, "kinds": ["unknown_name"]}
    assert "Brakkar" not in json.dumps(row, ensure_ascii=False)


@pytest.mark.parametrize("term", ["Arcana", "Stealth", "Fire Bolt", "Warlock", "Dragonborn", "Prone", "Advantage"])
def test_rule_terms_are_not_invented_names(term):
    assert "unknown_name" not in kinds(f"Sandığın kapağında bir {term} işareti parlıyor.")
    assert "unknown_name" in kinds(f"Sandığın kapağında {term} ve Brakkar işareti parlıyor.")


def test_an_ordinary_word_of_a_hidden_place_may_open_a_sentence():
    assert "unknown_name" not in kinds("Zincir gevşek, halka elinde dönüyor.")
    assert "unknown_name" in kinds("Kapıda Zincir adı kazılı.")
