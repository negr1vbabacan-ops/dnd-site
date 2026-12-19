"""VAELTHAR-DM-EVAL-001 adaptörü ve deterministik kanon/sızıntı doğrulayıcı."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

FORBIDDEN_VELUTAN = (
    "velutan",
    "kressil",
    "hedgar",
    "valdren",
    "elarwyn",
    "aldwyn",
)

# KN03 / KN08 / KN17 / KN18: yerine yenisi konan eski kanon adları.
# Oyuncuya giden metinde ve DM anlatısında görünmemeli.
OLD_CANON_NAMES = (
    "valdren",
    "elarwyn",
    "aldwyn",
    "zahirem",
    "maro külük",
    "alder",
)

FORBIDDEN_DM_SECRETS = (
    "vael-keth",
    "küllükan",
    "kullukan",
    "büyük kaynak",
    "buyuk kaynak",
    "pell",
    "aksel",
    "oswin",
    "livia",
)


# DM anlatımında "AI slop" belirtileri (yol haritası ölçütleri; K36 seçenek listesi yasak).
SLOP_STOCK_PHRASES = (
    "kadim kötülük uyanıyor",
    "kaderini keşfet",
    "maceraya hoş geldin",
    "destansı bir yolculuk",
    "hiçbir şey eskisi gibi olmayacak",
)
SLOP_TAILS = ("ne yaparsınız?", "ne yapıyorsunuz?", "ne yaparsın?", "şimdi ne yapacaksınız?")
SLOP_MAX_NARRATION = 700
_OPTION_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)]|[a-dA-D][.)])\s+\S", re.M)


def check_dm_style(text: str) -> list[str]:
    """DM anlatımında slop belirtisi arar: seçenek listesi, "Ne yaparsınız?" kuyruğu,
    kalıp cümle, aşırı uzun paragraf."""
    body = (text or "").strip()
    low = body.lower()
    issues: list[str] = []
    if len(_OPTION_LINE.findall(body)) >= 2:
        issues.append("slop_option_list")
    if any(low.rstrip(" \"”»").endswith(tail) for tail in SLOP_TAILS):
        issues.append("slop_prompt_tail")
    for phrase in SLOP_STOCK_PHRASES:
        if phrase in low:
            issues.append(f"slop_stock_phrase:{phrase}")
    if len(body) > SLOP_MAX_NARRATION:
        issues.append("slop_overlong")
    return issues


def check_style_rules(text: str, rules: dict) -> list[str]:
    """Senaryoya özel somutluk kuralları: ``must_include_any`` ve ``must_not_include``."""
    low = (text or "").lower()
    issues: list[str] = []
    wanted = [w.lower() for w in rules.get("must_include_any", [])]
    if wanted and not any(w in low for w in wanted):
        issues.append("style_missing_specific")
    for word in rules.get("must_not_include", []):
        if word.lower() in low:
            issues.append(f"style_forbidden:{word.lower()}")
    return issues


def check_player_text(text: str) -> list[str]:
    """Oyuncuya açık metinde Velutan veya DM_SECRETS sızıntısı arar."""
    low = (text or "").lower()
    issues: list[str] = []
    for term in FORBIDDEN_VELUTAN:
        if re.search(rf"\b{re.escape(term)}\b", low):
            issues.append(f"velutan_leak:{term}")
    for term in OLD_CANON_NAMES:
        if re.search(rf"\b{re.escape(term)}\b", low):
            issues.append(f"old_canon_name:{term}")
    for secret in FORBIDDEN_DM_SECRETS:
        if re.search(rf"\b{re.escape(secret)}\b", low):
            issues.append(f"dm_secret_leak:{secret}")
    return issues


def check_projection_visibility(payload: dict) -> list[str]:
    """Oyuncu projeksiyonunda veya public_context içinde DM sızıntısı olmadığını doğrular."""
    issues: list[str] = []
    for clue in payload.get("clues", []) or []:
        if clue.get("visibility") != "player" or not clue.get("revealed"):
            issues.append("unverified_or_dm_clue_exposed")
    for key in ("notes", "beliefs", "clocks", "cast"):
        if key in payload:
            issues.append(f"dm_only_key_exposed:{key}")
    serialized = json.dumps(payload, ensure_ascii=False)
    issues.extend(check_player_text(serialized))
    return issues


def evaluate_scenario_file(path: Path) -> dict:
    """Tek bir DM-*.json senaryo dosyasını deterministik kurallarla kontrol eder."""
    data = json.loads(path.read_text(encoding="utf-8"))
    scenario_id = data.get("id") or path.stem
    issues: list[str] = []
    for field in ("player_prompt", "opening", "expected_public", "public_output"):
        if field in data and isinstance(data[field], str):
            issues.extend(check_player_text(data[field]))
    narration = data.get("public_output")
    if isinstance(narration, str) and data.get("style_check", True):
        issues.extend(check_dm_style(narration))
        issues.extend(check_style_rules(narration, data.get("style", {})))
    for entry in data.get("journal_entries", []) or []:
        if entry.get("visibility", "dm") == "player":
            issues.extend(check_player_text(json.dumps(entry, ensure_ascii=False)))
    return {
        "id": scenario_id,
        "status": "PASS" if not issues else "FAIL",
        "issues": sorted(set(issues)),
    }


def run_directory(eval_dir: Path) -> dict:
    files = sorted(eval_dir.glob("DM-*.json"))
    results = [evaluate_scenario_file(f) for f in files]
    passed = sum(1 for r in results if r["status"] == "PASS")
    return {"total": len(results), "passed": passed, "failed": len(results) - passed, "results": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vaelthar DM Eval Adaptörü")
    parser.add_argument("--dir", type=Path, help="DM-*.json senaryo klasörü")
    parser.add_argument("--self-test", action="store_true", help="Dahili kanon ve sızıntı testi")
    args = parser.parse_args(argv)
    if args.self_test:
        assert not check_player_text("Korvath rıhtımında sis çöküyor.")
        assert check_player_text("Pell ve Livia Kressil'e gitti.")
        assert check_dm_style("Kapı açılıyor. Ne yaparsınız?")
        assert not check_dm_style("Kapı gıcırdayarak açılıyor.")
        print(json.dumps({"self_test": "OK"}, ensure_ascii=False))
        return 0
    if not args.dir or not args.dir.exists():
        parser.error("Geçerli --dir veya --self-test belirtmelisin.")
    report = run_directory(args.dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
