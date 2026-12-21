"""Canonical world pack (YH12) ve lore doğruluk testi (yol haritası 3.9–3.10)."""

import json
from pathlib import Path

import pytest
import world_pack

QA = json.loads((Path(__file__).resolve().parents[1] / "eval_audit" / "lore_qa.json").read_text(encoding="utf-8"))


def test_pack_file_is_generated_from_sources():
    assert world_pack.PACK_PATH.read_text(encoding="utf-8") == world_pack.dump(world_pack.build_pack())
    pack = world_pack.load_pack()
    assert pack["world_version"].startswith("1328KS-")


def test_every_entry_has_stable_id_and_canon_label():
    pack = world_pack.load_pack()
    ids = [entry["id"] for entry in pack["entries"]]
    assert len(ids) == len(set(ids))
    for entry in pack["entries"]:
        assert entry["canon"] in ("hard", "soft") and entry["reveal"] in ("public", "clue")
        assert entry["kind"] in world_pack.KINDS


def test_pack_never_carries_secret_or_retired_terms():
    import eval_adapter

    text = world_pack.PACK_PATH.read_text(encoding="utf-8").lower()
    for term in (*eval_adapter.FORBIDDEN_DM_SECRETS, *eval_adapter.OLD_CANON_NAMES, "velutan"):
        assert term not in text, term


@pytest.mark.parametrize(
    "mutate,needle",
    [
        (lambda e: e.append({**e[0], "region": "Skarvheim", "source": "başka.py"}), "bölge"),
        (lambda e: e.append({**e[0], "id": "x_dup", "source": "başka.py"}), "ad çakışması"),
        (lambda e: e.append({**e[0], "id": "x_old", "name": "Valdren", "aliases": [], "canon": "hard"}), "emekli"),
        (lambda e: e.append({**e[0], "id": "x_bad", "canon": "kesin"}), "geçersiz"),
    ],
)
def test_conflicting_hard_canon_stops_generation(mutate, needle):
    entries = world_pack.parse_canon(world_pack.CANON_PATH.read_text(encoding="utf-8"))
    entries = [e for e in entries if e["region"]]
    mutate(entries)
    problems = world_pack.check(entries, {})
    assert any(needle in problem for problem in problems), problems


def test_public_lore_capital_region_mismatch_is_a_conflict():
    entries = world_pack.parse_canon(world_pack.CANON_PATH.read_text(encoding="utf-8"))
    problems = world_pack.check(entries, {"capitals": {"Aurelion": "Skarvheim"}})
    assert any("Aurelion" in p for p in problems)


def test_stale_pack_fails_to_load(tmp_path):
    stale = json.loads(world_pack.PACK_PATH.read_text(encoding="utf-8"))
    stale["world_version"] = "eski"
    path = tmp_path / "pack.json"
    path.write_text(json.dumps(stale), encoding="utf-8")
    with pytest.raises(world_pack.CanonConflict):
        world_pack.load_pack(path)


def test_lore_accuracy_hand_written_questions():
    """42 elle yazılmış soru: doğru kayıt ilk üç sonuçta, çoğunlukla birincide."""
    pack = world_pack.load_pack()
    assert len(QA) >= 40
    top1 = 0
    for row in QA:
        ids = [entry["id"] for entry in world_pack.lookup(row["q"], pack, 3)]
        assert row["id"] in ids, (row["q"], ids)
        top1 += ids[0] == row["id"]
    assert top1 / len(QA) >= 0.8
