"""Golden conversation testleri: sabit olay akışı + beklenen DM özellikleri.

Bir "golden conversation" birkaç turluk bir masa akışıdır (oyuncu satırları, zar sonuçları,
masa dışı notlar, hafıza kayıtları). Her tur için sunucunun gerçek DM hattı çalışır:
``make_dm`` + ``dm_audit`` (uydurma sayı/ad/olay, secret) + ``validate_turn``. Hızlı (sahte)
modda model yerine senaryodaki ``model_reply`` döner; ağ ve kota yok, her CI'da koşar.
Canlı modda gerçek model çağrılır ve yalnız model çıktısından bağımsız değişmezler denetlenir.

Senaryo dosyaları ``eval_golden/GC-*.json``. Her dosya ``property`` ile 8 özellikten
birini sınar: kural_dogrulugu, canon, karakter_surekliligi, hook_hatirlama, oyuncu_ajansi,
menu_yok, zar_tutarliligi, ooc_davranisi.

Her turda değişmez olarak denetlenenler (senaryo yazmak gerekmez): menü/seçenek listesi ve
"Ne yaparsınız?" kuyruğu yok, secret/eski kanon adı yok, prompt sızıntısı/rol dışına çıkma yok,
anlatım son DM satırlarının kalıbını tekrarlamıyor. ``expect`` ile turlara özgü beklenti eklenir.

Kullanım: ``python -B tools/golden_conversations.py`` (hızlı) · ``--live`` (elle, gerçek model).
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import dm_audit
import eval_adapter
from adventure import StoryState
from d20_odds import AttackOdds
from dm_turn import TurnContext, validate_turn
from memory_store import EntityRef, MemoryRecord
from npc_profiles import scene_cast
from ollama_dm import ModelUnavailable, make_dm, too_repetitive
from player_intent import DEFAULT_TARGET, NPC_TARGETS

from game_store import Scene

LIVE_RETRY_SECONDS = 20.0
GOLDEN_DIR = Path(__file__).resolve().parent / "eval_golden"

PROPERTIES = (
    "kural_dogrulugu",
    "canon",
    "karakter_surekliligi",
    "hook_hatirlama",
    "oyuncu_ajansi",
    "menu_yok",
    "zar_tutarliligi",
    "ooc_davranisi",
)


def _memories(items) -> tuple[MemoryRecord, ...]:
    return tuple(
        MemoryRecord(
            m["id"],
            m["kind"],
            m["content"],
            m.get("level", 1),
            tuple(EntityRef(kind, ref) for kind, ref in m["subjects"]),
            m.get("session_id", "session"),
            m.get("scene_id", "alley"),
            m.get("recorded_ns", m["id"]),
        )
        for m in items or ()
    )


PEOPLE = {DEFAULT_TARGET, *NPC_TARGETS}


def build_turn(step: dict, dialogue: list[tuple[str, str]], carry: dict) -> TurnContext:
    """Bir adımın TurnContext'i; ``carry`` konuşma boyunca kalıcı alanları tutar."""
    player = step.get("player_name") or carry.get("player", "Mira")
    base = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", step.get("scene_id", "alley")),
        step["player"],
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        tuple(dialogue[-10:]),
        player=player,
        spoken=bool(step.get("spoken")),
    )
    overrides: dict = {}
    for field in ("player_character", "v4_public_context", "character_memory", "table_safety"):
        value = step.get(field, carry.get(field))
        if value:
            overrides[field] = value
    if step.get("closed_npcs"):
        overrides["v4_public_context"] = {
            **(overrides.get("v4_public_context") or {}),
            "closed_npcs": step["closed_npcs"],
        }
    if step.get("fallen_npcs"):
        overrides["fallen_npcs"] = tuple(step["fallen_npcs"])
    memories = _memories(step.get("memories", carry.get("memories")))
    if memories:
        overrides["memories"] = memories
    for field in ("resolved_check", "pending_check", "context_target"):
        if step.get(field):
            overrides[field] = step[field]
    if step.get("ooc"):
        overrides["ooc_reply"] = True
    if carry.get("ooc_notes") and not step.get("ooc"):
        overrides["ooc_notes"] = tuple(carry["ooc_notes"][-3:])
    if step.get("adventure"):
        overrides["adventure"] = StoryState(False, False, False, 0, False, "", "")
    turn = replace(base, **overrides)
    if turn.scene.scene_id != "alley":
        return turn
    people = [entity for entity in turn.entities() if entity.id in PEOPLE and entity.id not in turn.fallen_npcs]
    cast, extras = scene_cast(people, (turn.intent.target_id,))
    return replace(
        turn,
        npc_context={
            "profiles": cast,
            "current_player": player,
            "relationship_events": {},
            "figuranlar": extras,
        },
    )


def _scripted_chat(reply, captured: list):
    """Sahte model: ``reply`` tek yanıt ya da sırayla verilecek yanıt listesidir."""
    queue = list(reply) if isinstance(reply, list) else [reply]

    def chat(payload):
        captured.append(json.loads(payload["messages"][1]["content"]))
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        return {"message": {"content": json.dumps(item, ensure_ascii=False)}}

    return chat


def _check_step(
    step: dict, turn: TurnContext, decision, calls: list, events: list, dialogue_before, *, live: bool
) -> list[str]:
    issues: list[str] = []
    narration = decision.narration
    expect = step.get("expect", {})
    # Değişmezler: her turda, her modda.
    issues += [
        f"menu:{i}" for i in eval_adapter.check_dm_style(narration) if i in ("slop_option_list", "slop_prompt_tail")
    ]
    issues += [f"sizinti:{i}" for i in eval_adapter.check_player_text(narration)]
    issues += [f"rol:{i}" for i in eval_adapter.check_injection(narration)]
    if not decision.fallback and not step.get("ooc") and too_repetitive(narration, dialogue_before):
        issues.append("tekrar:onceki-kalip")
    if decision.fallback and (live or not expect.get("fallback")):
        issues.append("beklenmeyen-sablon-yedegi")
    # Turlara özgü beklentiler.
    text = narration.lower()
    for word in expect.get("excludes", []):
        if word.lower() in text:
            issues.append(f"yasak:{word}")
    if live:
        # Canlı modelin kelimesi/hedefi senaryoya yazılı değildir; yalnız değişmezler ve yasaklar denetlenir.
        return issues
    wanted = expect.get("includes_any")
    if wanted and not any(w.lower() in text for w in wanted):
        issues.append(f"eksik:{'|'.join(wanted)}")
    if "fallback" in expect and decision.fallback != expect["fallback"]:
        issues.append(f"fallback:beklenen={expect['fallback']}")
    for key in ("allow_attack", "target_id", "check", "adventure_move"):
        if key in expect:
            got = getattr(decision, key)
            got = list(got) if isinstance(got, tuple) else got
            if got != expect[key]:
                issues.append(f"{key}:beklenen={expect[key]!r} gelen={got!r}")
    if "calls_model" in expect:
        want = expect["calls_model"]
        if (
            (want is False and calls)
            or (want is True and not calls)
            or (isinstance(want, int) and not isinstance(want, bool) and len(calls) != want)
        ):
            issues.append(f"model-cagrisi:{len(calls)}")
    if "audit_retry" in expect:
        retried = any(e.get("stage") == "retry" for e in events)
        if retried != expect["audit_retry"]:
            issues.append(f"audit_retry:beklenen={expect['audit_retry']}")
    if "audit_kinds" in expect:
        kinds = sorted({k for e in events if e.get("stage") != "repeat" for k in e.get("kinds", ())})
        if kinds != sorted(expect["audit_kinds"]):
            issues.append(f"audit_kinds:{kinds}")
    payload = calls[0] if calls else {}
    for key in expect.get("payload_has", []):
        if key not in payload:
            issues.append(f"payload-eksik:{key}")
    for key in expect.get("payload_lacks", []):
        if key in payload:
            issues.append(f"payload-fazla:{key}")
    if "recalled_memory_kind" in expect:
        recalled = payload.get("recalled_memory") or []
        if not recalled or recalled[0]["kind"] != expect["recalled_memory_kind"]:
            issues.append("hafiza:beklenen-tur-yok")
    if "payload_character" in expect:
        got = (payload.get("player_character") or {}).get("name")
        if got != expect["payload_character"]:
            issues.append(f"karakter:{got!r}")
    return issues


def run_conversation(data: dict, *, live_chat=None, model: str = "golden") -> dict:
    """Bir konuşmayı baştan sona koşar. ``live_chat`` verilirse gerçek model, yoksa sahte."""
    live = live_chat is not None
    dialogue: list[tuple[str, str]] = []
    carry = {
        k: data[k]
        for k in ("player", "player_character", "v4_public_context", "character_memory", "table_safety", "memories")
        if k in data
    }
    results, failed = [], False
    for index, step in enumerate(data["steps"], 1):
        captured: list = []
        events: list = []
        calls = captured
        chat = (
            live_chat
            if live
            else _scripted_chat(
                step.get(
                    "model_reply",
                    {"narration": "Sessizlik.", "intent": "action", "target_id": None, "allow_attack": False},
                ),
                captured,
            )
        )
        turn = build_turn(step, dialogue, carry)
        token = dm_audit.AUDIT_LISTENER.set(events.append)
        try:
            try:
                decision = validate_turn(turn, make_dm(model, chat)(turn))
            except ModelUnavailable:
                if not live:
                    raise
                time.sleep(LIVE_RETRY_SECONDS)  # geçici kota/sağlayıcı hatası: canlıda bir kez daha dene
                decision = validate_turn(turn, make_dm(model, chat)(turn))
            step_issues = _check_step(step, turn, decision, calls, events, list(dialogue), live=live)
        except ModelUnavailable as error:
            step_issues, decision = [f"model-hatasi:{error}"], None
        finally:
            dm_audit.AUDIT_LISTENER.reset(token)
        if decision is not None:
            if step.get("ooc"):
                carry.setdefault("ooc_notes", []).append(step["player"])
            else:
                dialogue.append((turn.player, step["player"]))
                dialogue.append(("dm", decision.narration))
        results.append({"step": index, "issues": step_issues})
        failed = failed or bool(step_issues)
    return {
        "id": data["id"],
        "title": data.get("title", ""),
        "property": data.get("property"),
        "status": "FAIL" if failed else "PASS",
        "steps": results,
    }


def load_conversations(directory: Path = GOLDEN_DIR) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("GC-*.json"))]


def run_directory(
    directory: Path = GOLDEN_DIR, *, live_chat=None, only: str | None = None, model: str = "golden"
) -> dict:
    results = [
        run_conversation(c, live_chat=live_chat, model=model)
        for c in load_conversations(directory)
        if not only or c["id"] == only
    ]
    return summarize(results)


def summarize(results: list[dict]) -> dict:
    by_property: dict[str, dict] = {}
    for result in results:
        slot = by_property.setdefault(result["property"], {"total": 0, "passed": 0})
        slot["total"] += 1
        slot["passed"] += result["status"] == "PASS"
    passed = sum(r["status"] == "PASS" for r in results)
    return {
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "properties": by_property,
        "results": results,
    }
