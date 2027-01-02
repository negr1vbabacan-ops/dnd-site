import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT / "tools", ROOT / "PROJECT"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import dm_eval_smoke  # noqa: E402
import dm_style  # noqa: E402
import dm_style_compare  # noqa: E402
from ollama_dm import RULES  # noqa: E402

RAIN = (("dm", "Yağmur kapağa vuruyor."), ("oncu", "Selma?"), ("dm", "Yağmurun sesi yankılanırken, Selma döner."))


def test_trim_drops_repeated_ambient_clause_only_when_worn():
    text = "Yağmurun sesi yankılanırken, Selma kapağı tutar. \"Hızlı ol.\""
    assert dm_style.trim_worn_ambience(text, RAIN) == "Selma kapağı tutar. \"Hızlı ol.\""
    assert dm_style.trim_worn_ambience(text, (("dm", "Selma omuz veriyor."),)) == text
    # kalan ana cümle çok kısaysa dokunma
    assert dm_style.trim_worn_ambience("Yağmur yağarken, evet.", RAIN) == "Yağmur yağarken, evet."


def test_implausible_dex_check():
    assert dm_style.implausible_check("Suratına şamarı vurdum.", "dex")
    assert not dm_style.implausible_check("Kapağın üstünden atlıyorum.", "dex")
    assert not dm_style.implausible_check("Suratına şamarı vurdum.", "insight")


def test_creative_checks_are_not_suppressed_by_words_starting_with_it():
    for action, skill in (
        ("Mührü itinayla kopyalıyorum.", "sleight_of_hand"),
        ("Kalabalık itiraz ederken gölgelerden süzülüyorum.", "stealth"),
        ("İtfaiye merdiveninde tek ayak üstünde dönüyorum.", "acrobatics"),
    ):
        assert not dm_style.implausible_check(action, skill), action
    for push in ("itiyorum", "ittim", "iteceğim", "iterek", "itip", "itmeye", "itekledim", "itiyoruz"):
        assert dm_style.implausible_check(f"Muhafızı {push}.", "dex"), push


def test_beat_rotates_and_guide_is_in_prompt():
    seen = {dm_style.beat_for([("dm", "x")] * n) for n in range(5)}
    assert len(seen) == 5
    assert "ANLATI ZANAATI" in RULES


def test_recorded_table_repetition_drops_with_same_input():
    report = dm_style_compare.compare()
    assert report["sonra"]["ambience_rate"] < report["once"]["ambience_rate"]
    assert report["sonra"]["filler_rate"] < report["once"]["filler_rate"]
    assert report["sonra"]["opener_repeat"] <= report["once"]["opener_repeat"]
    assert report["dex_zari_engellendi"]


def test_style_scenarios_pass_in_smoke_runner():
    report = dm_eval_smoke.run_smoke(ROOT / "PROJECT" / "eval_scenarios")
    bad = [
        r for r in report["results"] if r["id"] in {"DM-039", "DM-040", "DM-041", "DM-042"} and r["status"] != "PASS"
    ]
    assert not bad, bad
    assert report["failed"] == 0 and report["rejected"] == 0
