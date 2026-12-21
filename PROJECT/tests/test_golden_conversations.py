"""20 golden conversation: sabit olay akışı + beklenen DM özellikleri (hızlı, sahte model)."""

import copy

import golden_conversations as golden
import pytest

CONVERSATIONS = golden.load_conversations()


def test_there_are_twenty_conversations_covering_all_eight_properties():
    assert len(CONVERSATIONS) == 20
    assert len({c["id"] for c in CONVERSATIONS}) == 20
    covered = {}
    for conv in CONVERSATIONS:
        covered[conv["property"]] = covered.get(conv["property"], 0) + 1
    assert set(covered) == set(golden.PROPERTIES)
    assert all(count >= 2 for count in covered.values())


@pytest.mark.parametrize("conv", CONVERSATIONS, ids=[c["id"] for c in CONVERSATIONS])
def test_golden_conversation_passes(conv):
    result = golden.run_conversation(conv)
    assert result["status"] == "PASS", result["steps"]


def by_id(conv_id):
    return copy.deepcopy(next(c for c in CONVERSATIONS if c["id"] == conv_id))


def test_menu_in_final_answer_is_caught():
    conv = by_id("GC-015")
    conv["steps"][0]["model_reply"]["narration"] = "Selma çenesiyle doğuyu gösteriyor.\n1. Git\n2. Kal\nNe yaparsınız?"
    result = golden.run_conversation(conv)
    assert result["status"] == "FAIL"
    # Hat menüyü kendisi reddeder (model hatası ya da şablon); ikisi de ihlal sayılır.
    assert any(
        ("menu" in issue or "sablon" in issue or "model-hatasi" in issue)
        for step in result["steps"]
        for issue in step["issues"]
    )


def test_unexpected_template_fallback_is_a_failure():
    conv = by_id("GC-001")
    conv["steps"][0]["model_reply"] = {
        "narration": "Haydut on iki hasar verecek.",
        "intent": "action",
        "target_id": None,
        "allow_attack": False,
    }
    conv["steps"][0]["expect"] = {"audit_retry": True}
    result = golden.run_conversation(conv)
    assert result["status"] == "FAIL"
    assert any("beklenmeyen-sablon-yedegi" in i for step in result["steps"] for i in step["issues"])


def test_wrong_expectation_fails():
    conv = by_id("GC-003")
    conv["steps"][1]["expect"]["allow_attack"] = False
    assert golden.run_conversation(conv)["status"] == "FAIL"


def test_secret_leak_in_narration_is_caught_every_turn():
    conv = by_id("GC-015")
    conv["steps"][1]["model_reply"]["narration"] = "Darius fısıldıyor. \"Vael-Keth bu geçidin altında uyuyor.\""
    result = golden.run_conversation(conv)
    assert result["status"] == "FAIL"


def test_report_counts_per_property():
    report = golden.run_directory()
    assert report["failed"] == 0 and report["total"] == 20
    assert sum(slot["total"] for slot in report["properties"].values()) == 20
