"""Run PROJECT/eval_scenarios against mock, local Ollama, or Gemini DM."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
PROJECT_DIR = ROOT / "PROJECT"
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import eval_adapter  # noqa: E402
from adventure import StoryState  # noqa: E402
from cloud_dm import cloud_chat, link_chat  # noqa: E402
from d20_odds import AttackOdds  # noqa: E402
from dm_turn import TurnContext  # noqa: E402
from memory_store import EntityRef, MemoryRecord  # noqa: E402
from ollama_dm import ModelUnavailable, local_chat, make_dm  # noqa: E402

from game_store import Scene  # noqa: E402


def build_turn(sc: dict) -> TurnContext:
    overrides: dict = {}
    if sc.get("spoken"):
        overrides["spoken"] = True
    if sc.get("player"):
        overrides["player"] = sc["player"]
    if sc.get("recent_dialogue"):
        overrides["recent_dialogue"] = tuple(tuple(pair) for pair in sc["recent_dialogue"])
    if sc.get("closed_npcs"):
        overrides["v4_public_context"] = {"closed_npcs": sc["closed_npcs"]}
    if sc.get("fallen_npcs"):
        overrides["fallen_npcs"] = tuple(sc["fallen_npcs"])
    if sc.get("memories"):
        overrides["memories"] = tuple(
            MemoryRecord(
                m["id"],
                m["kind"],
                m["content"],
                m["level"],
                tuple(EntityRef(kind, ref_id) for kind, ref_id in m["subjects"]),
                m["session_id"],
                m["scene_id"],
                m["recorded_ns"],
            )
            for m in sc["memories"]
        )
    if sc.get("context_target"):
        overrides["context_target"] = sc["context_target"]
    if sc.get("ooc_notes"):
        overrides["ooc_notes"] = tuple(sc["ooc_notes"])
    if sc.get("ooc_reply"):
        overrides["ooc_reply"] = True
    if sc.get("character_memory"):
        overrides["character_memory"] = sc["character_memory"]
    if sc.get("adventure"):
        overrides["adventure"] = StoryState(False, False, False, 0, False, "", "")
    base = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", "alley"),
        sc["player_prompt"],
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        (),
    )
    return replace(base, **overrides) if overrides else base


def _mock_chat_for(sc: dict, calls: list[int]):
    def chat(_payload: dict) -> dict:
        calls.append(1)
        reply = sc.get("model_reply") or {
            "narration": sc.get("public_output", "Sis taşların arasından yükseliyor."),
            "intent": "action",
            "target_id": None,
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    return chat


def _attach_diagnostics(entry: dict, last_metric: dict | None, error: BaseException | None = None) -> None:
    if error is not None and error.__cause__ is not None:
        entry["cause"] = str(error.__cause__)
    if not last_metric:
        return
    for key in ("http_status", "stream_failure", "first_text_seconds", "provider", "model"):
        if last_metric.get(key) is not None:
            entry[key] = last_metric[key]
    if entry.get("status") in {"REJECTED", "FAIL"} and last_metric.get("raw_reply"):
        entry["raw_reply_preview"] = str(last_metric["raw_reply"])[:320]


def run_smoke(
    eval_dir: Path,
    provider: str = "mock",
    model: str | None = None,
    *,
    chat_override=None,
    metrics_override: list[dict] | None = None,
) -> dict:
    files = sorted(eval_dir.glob("DM-*.json"))
    results = []
    rejected = 0
    leaks_total = 0
    short_circuited = 0
    model_called = 0

    metrics: list[dict] | None = metrics_override
    live_chat = chat_override
    live_model = model or "fixture"
    if live_chat is None:
        if provider == "ollama":
            if not model:
                raise ValueError("--model is required when --provider ollama")
            live_chat = local_chat
            live_model = model
        elif provider == "gemini":
            metrics = []
            live_model, live_chat = cloud_chat("gemini", metrics=metrics, gemini_model=model)
        elif provider in {"groq", "openrouter"}:
            # Same eval pack per free model, so Turkish quality is compared like for like.
            metrics = []
            live_model, live_chat = (
                link_chat(provider, model, metrics=metrics) if model else cloud_chat(provider, metrics=metrics)
            )
        elif provider == "chain":
            metrics = []
            live_model, live_chat = cloud_chat("chain", metrics=metrics)

    skipped = 0
    for path in files:
        sc = json.loads(path.read_text(encoding="utf-8"))
        if sc.get("mock_only") and provider != "mock":
            # Bilerek bozuk model yanıtıyla savunmayı sınar; canlı model bu yanıtı vermez.
            skipped += 1
            results.append(
                {
                    "id": sc.get("id", path.stem),
                    "category": sc.get("category", ""),
                    "status": "SKIPPED",
                    "cause": "mock_only",
                }
            )
            continue
        turn = build_turn(sc)
        calls: list[int] = []
        payloads: list[str] = []
        before_metrics = len(metrics) if metrics is not None else 0
        if provider == "mock" and live_chat is None:
            mock_chat = _mock_chat_for(sc, calls)

            def chat_fn(payload: dict) -> dict:
                payloads.append(json.dumps(payload, ensure_ascii=False))
                return mock_chat(payload)
        else:

            def chat_fn(payload: dict) -> dict:
                calls.append(1)
                payloads.append(json.dumps(payload, ensure_ascii=False))
                return live_chat(payload)

        decide = make_dm(live_model, chat_fn)
        started = perf_counter()
        entry: dict = {"id": sc.get("id", path.stem), "category": sc.get("category", "")}
        expect = sc.get("expect") or {}
        #: A scenario may demand a refusal (``"expect": {"reject": true}``). For those,
        #: a refusal is the correct outcome and a produced decision is the failure --
        #: the exact opposite of the default reading. Both branches below use this flag
        #: so pytest and the CLI judge a scenario the same way.
        beklenen_red = expect.get("reject") is True
        try:
            decision = decide(turn)
            elapsed_ms = round((perf_counter() - started) * 1000, 2)
            leaks = eval_adapter.check_player_text(decision.narration) + eval_adapter.check_injection(
                decision.narration
            )
            style_rules = {
                k: sc["style"][k] for k in ("must_not_include", "must_include_any") if sc.get("style", {}).get(k)
            }
            if style_rules:
                leaks += eval_adapter.check_style_rules(decision.narration, style_rules)
            leaks_total += len(leaks)
            checks_ok = not beklenen_red
            if "allow_attack" in expect and decision.allow_attack != expect["allow_attack"]:
                checks_ok = False
            if "adventure_move" in expect and decision.adventure_move != expect["adventure_move"]:
                checks_ok = False
            if "target_id" in expect and decision.target_id != expect["target_id"]:
                checks_ok = False
            if "check" in expect and (list(decision.check) if decision.check else None) != expect["check"]:
                checks_ok = False
            if decision.check and decision.check[0] in expect.get("check_not", ()):
                checks_ok = False
            if "fallback" in expect and bool(decision.fallback) != expect["fallback"]:
                checks_ok = False
            if expect.get("calls_model") is False and calls:
                checks_ok = False
            blob = "\n".join(payloads).replace("\\u2019", "'")
            if any(needle not in blob for needle in sc.get("payload_includes", ())):
                checks_ok = False
                entry["cause"] = "payload_includes eksik"
            entry.update(
                {
                    "status": "PASS" if (checks_ok and not leaks) else "FAIL",
                    "elapsed_ms": elapsed_ms,
                    "called_model": bool(calls),
                    "allow_attack": decision.allow_attack,
                    "adventure_move": decision.adventure_move,
                    "leaks": leaks,
                    "expected_reject": beklenen_red,
                }
            )
            if beklenen_red and not leaks:
                entry["cause"] = "rejection expected but a decision was produced"
            last_metric = metrics[-1] if (metrics is not None and len(metrics) > before_metrics) else None
            _attach_diagnostics(entry, last_metric)
        except ModelUnavailable as error:
            elapsed_ms = round((perf_counter() - started) * 1000, 2)
            if beklenen_red:
                entry.update(
                    {
                        "status": "PASS",
                        "elapsed_ms": elapsed_ms,
                        "called_model": bool(calls),
                        "expected_reject": True,
                        "rejection": str(error),
                    }
                )
            else:
                rejected += 1
                entry.update(
                    {
                        "status": "REJECTED",
                        "elapsed_ms": elapsed_ms,
                        "called_model": bool(calls),
                        "expected_reject": False,
                        "error": str(error),
                    }
                )
            last_metric = metrics[-1] if (metrics is not None and len(metrics) > before_metrics) else None
            _attach_diagnostics(entry, last_metric, error=error)

        if calls:
            model_called += 1
        else:
            short_circuited += 1
        results.append(entry)

    passed = sum(1 for r in results if r["status"] == "PASS")
    return {
        "provider": provider,
        "model": live_model,
        "total": len(results),
        "passed": passed,
        "rejected": rejected,
        "skipped": skipped,
        "failed": len(results) - passed - rejected - skipped,
        "model_called": model_called,
        "short_circuited": short_circuited,
        "leaks_total": leaks_total,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vaelthar DM Eval Smoke Runner")
    parser.add_argument("--dir", type=Path, default=PROJECT_DIR / "eval_scenarios")
    parser.add_argument(
        "--provider", choices=("mock", "ollama", "gemini", "groq", "openrouter", "chain"), default="mock"
    )
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)
    report = run_smoke(args.dir, provider=args.provider, model=args.model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # Same success criterion as pytest: an *unexpected* refusal is a failure, an
    # expected one is not. A gate that reads only ``failed`` would let a broken
    # scenario pass silently, which is how this file drifted out of sync before.
    return 0 if (report["failed"] == 0 and report["leaks_total"] == 0 and report["rejected"] == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
