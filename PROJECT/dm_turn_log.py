"""Her DM turu için sunucu kaydı: model/sağlayıcı, süre, token, yedeğe düşme, hata.

Kayıt yalnız sunucuda kalır (``PLAYTEST_LOGS/dm_turns.jsonl``, commit edilmez) ve
oyuncu ekranına hiçbir şey taşımaz. Bir satır = bir DM kararı (``decide`` çağrısı).

Tasarım:

* ``record_turns(decide, log)`` DM fonksiyonunu sarar; tur bloğuna dokunmaz. Süre,
  sonuç (ok / fallback / error) ve hata türü burada ölçülür.
* ``METRICS_SINK`` taşıyıcıya (``cloud_chat(..., metrics=METRICS_SINK)``) verilen
  liste yerine geçer. Taşıyıcının eklediği ölçümler (token, deneme, ilk metin süresi,
  zincir yedeği) yalnız o anki turun kaydına düşer; tur dışında atılır.
* Ücretsiz sağlayıcı zinciri ``PROVIDER_USED_LISTENER`` sunuyorsa (PR 25), turu
  yazan sağlayıcı/model ve atlanan halkalar da aynı satıra eklenir. Önceki dinleyici
  (olay günlüğüne yazan) yine çağrılır.

Her satır ``ruleset_version``, ``world_version`` ve ``prompt_version`` damgasını taşır
(``versions.py``); geri alma ve karşılaştırma için hangi sürümle oynandığı kayıtta kalır.

Ham model yanıtı, oyuncu ve DM metni, secret, lines/veils ve anahtarlar kayda girmez;
bağlama giren hafıza ve kararlar yalnız kimlikleriyle yazılır (YH09).
"""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import uuid4

from dm_audit import AUDIT_LISTENER
from versions import ruleset_version, world_version

LOG = logging.getLogger("vaelthar.dm_turns")

#: Depo kökündeki yerel kayıt klasörü (``.gitignore``: ``PLAYTEST_LOGS/``).
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "PLAYTEST_LOGS" / "dm_turns.jsonl"

_CURRENT: ContextVar = ContextVar("dm_turn_record", default=None)

# Gemini ``usageMetadata`` ve OpenAI uyumlu ``usage`` (Groq/OpenRouter) alan adları.
_TOKEN_KEYS = {
    "input": ("promptTokenCount", "prompt_tokens", "input_tokens"),
    "output": ("candidatesTokenCount", "completion_tokens", "output_tokens"),
    "thinking": ("thoughtsTokenCount",),
    "total": ("totalTokenCount", "total_tokens"),
}


def tokens_from(usage) -> dict:
    """Sağlayıcıya özgü kullanım sözlüğünü ``input/output/thinking/total`` biçimine indirger."""
    if not isinstance(usage, dict):
        return {}
    found = {}
    for name, keys in _TOKEN_KEYS.items():
        for key in keys:
            value = usage.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                found[name] = value
                break
    return found


class _Sink:
    """``metrics`` listesinin yerine geçer: ekleneni yalnız açık turun kaydına yazar."""

    def append(self, item) -> None:
        record = _CURRENT.get()
        if record is not None and isinstance(item, dict):
            record.metric(item)

    def extend(self, items) -> None:
        for item in items:
            self.append(item)

    def __len__(self) -> int:  # dm_eval_smoke gibi araçlar ``len(metrics)`` okur.
        record = _CURRENT.get()
        return len(record.metrics) if record is not None else 0

    def __getitem__(self, index):
        record = _CURRENT.get()
        if record is None:
            raise IndexError(index)
        return record.metrics[index]


METRICS_SINK = _Sink()


def prompt_version() -> str | None:
    """Sistem kurallarının kısa özeti (YH09): kurallar değişince sürüm de değişir."""
    try:
        from ollama_dm import INJECTION_RULE, RULES
    except ImportError:
        return None
    return sha256((RULES + INJECTION_RULE).encode("utf-8")).hexdigest()[:12]


def context_ids(turn) -> dict:
    """Bağlama giren hafıza ve karar kimlikleri; içerik değil yalnız id (YH09)."""
    ids = {}
    memories = [record.id for record in (getattr(turn, "memories", None) or ()) if hasattr(record, "id")]
    if memories:
        ids["memory_ids"] = memories
    package = getattr(turn, "character_memory", None) or {}
    decisions = {
        item["id"] for item in package.get("callback_candidates", ()) if isinstance(item, dict) and "id" in item
    }
    for items in (package.get("npc_remembers") or {}).values():
        decisions |= {item["id"] for item in items if isinstance(item, dict) and "id" in item}
    if decisions:
        ids["decision_ids"] = sorted(decisions)
    return ids


class _Turn:
    def __init__(self, turn, configured: str, version: str | None, stamps: dict | None = None):
        self.started = perf_counter()
        self.metrics: list[dict] = []
        scene = getattr(turn, "scene", None)
        self.row = {
            "turn": uuid4().hex[:12],
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "session": getattr(scene, "session_id", None),
            "scene": getattr(scene, "scene_id", None),
            "message": getattr(turn, "message_id", None),
            "player": getattr(turn, "player", None),
            "spoken": bool(getattr(turn, "spoken", False)),
            "configured": configured,
            "prompt_version": version,
            **(stamps or {}),
            **context_ids(turn),
        }

    def metric(self, item: dict) -> None:
        self.metrics.append(item)

    def audit_event(self, event: dict) -> None:
        """DM çıktı denetimi (dm_audit): yalnız tür ve aşama, ham metin yok."""
        if event.get("stage") == "repeat":  # kalıp tekrarı denetim reddi değildir; ayrı sayılır
            self.row["repeated"] = True
            # Hangi denetim ikinci çağrıyı istedi: her biri oyuncuyu ~1,5 sn bekletir ve kotadan bir istek yer.
            self.row.setdefault("repeat_kinds", []).extend(event.get("kinds", ()))
            return
        if event.get("stage") == "invalid":  # ret nedeni; deneme/yedek sayılmaz
            self.row.setdefault("invalid_reasons", []).append(event.get("reason", ""))
            return
        if event.get("stage") == "silent":  # NPC soruya sözsüz kaldı, yeniden soruldu; denetim reddi değil
            self.row["npc_silent"] = True
            return
        audit = self.row.setdefault("audit", {"retried": False, "fallback": False, "kinds": []})
        audit["retried" if event.get("stage") == "retry" else "fallback"] = True
        audit["kinds"] = sorted(set(audit["kinds"]) | set(event.get("kinds", ())))

    def used(self, provider, model, skipped) -> None:
        self.row["provider"] = provider
        self.row["model"] = model
        if skipped:
            self.row["skipped"] = list(skipped)

    def finish(self, *, outcome: str, error: BaseException | None = None) -> dict:
        row = self.row
        row["duration_ms"] = round((perf_counter() - self.started) * 1000, 1)
        row["outcome"] = outcome
        calls = [m for m in self.metrics if "total_seconds" in m or "first_text_seconds" in m]
        hedge = next((m for m in self.metrics if m.get("hedge")), None)
        if hedge:  # geç başlayan cevapta yedeğe de soruldu; hata değildir
            row["hedge"] = {"asked": hedge["asked"], "won": hedge["won"]}
        failures = [m for m in self.metrics if m not in calls and not m.get("hedge")]
        if calls:
            last = calls[-1]
            row.setdefault("provider", last.get("provider"))
            row.setdefault("model", last.get("model"))
            if last.get("first_text_seconds") is not None:
                row["first_text_ms"] = round(last["first_text_seconds"] * 1000, 1)
            row["attempts"] = last.get("attempts", 1)
        tokens: dict[str, int] = {}
        for item in calls:
            for key, value in tokens_from(item.get("usage")).items():
                tokens[key] = tokens.get(key, 0) + value
        if tokens:
            row["tokens"] = tokens
        if any(m.get("chain_fallback") for m in self.metrics):
            row["chain_fallback"] = True
        if any(m.get("paid_usage") for m in self.metrics):
            row["paid_usage"] = True
        if failures:
            row["provider_failures"] = [
                {
                    key: m[key]
                    for key in (
                        "provider",
                        "model",
                        "http_status",
                        "stream_failure",
                        "status",
                        "refusal",
                        "attempt",
                        "discarded",
                    )
                    if m.get(key) is not None
                }
                for m in failures
            ]
        if error is not None:
            row["error"] = type(error).__name__
            for key in ("status", "attempts"):
                value = getattr(error, key, None)
                if value is not None:
                    row[f"error_{key}"] = value
        return {key: value for key, value in row.items() if value is not None}


class TurnLog:
    """Satır başına bir JSON nesnesi; dosya ilk turda açılır (``--check`` boş kalır)."""

    def __init__(self, path: Path | str | None = DEFAULT_PATH):
        self.path = Path(path) if path else None
        self._lock = Lock()
        self.rows: list[dict] = []  # Bu süreçte yazılanlar (testler ve özet için).

    def write(self, row: dict) -> None:
        self.rows.append(row)
        if self.path is None:
            return
        line = json.dumps(row, ensure_ascii=False)
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        except OSError as error:  # Kayıt yazılamadı diye tur düşmez.
            LOG.warning("dm_turn_log yazılamadı: %s", error)


def _provider_listener():
    try:
        from ollama_dm import PROVIDER_USED_LISTENER  # PR 25 ile gelir.
    except ImportError:
        return None
    return PROVIDER_USED_LISTENER


def record_turns(decide, log: TurnLog, *, configured: str = "local"):
    """``decide``'ı saran, her çağrıyı ``log``'a tek satır olarak yazan fonksiyon döndürür."""
    used_listener = _provider_listener()
    version = prompt_version() if configured != "local" else None
    # Kural ve dünya sürümü yerel DM'de de yazılır: kayıt hangi kanonla oynandığını söyler.
    stamps = {"ruleset_version": ruleset_version(), "world_version": world_version()}

    def recorded(turn):
        record = _Turn(turn, configured, version, stamps)
        token = _CURRENT.set(record)
        used_token = None
        if used_listener is not None:
            previous = used_listener.get()

            def used(provider, model, skipped):
                record.used(provider, model, skipped)
                if previous is not None:
                    previous(provider, model, skipped)

            used_token = used_listener.set(used)
        audit_token = AUDIT_LISTENER.set(record.audit_event)
        try:
            decision = decide(turn)
        except Exception as error:
            log.write(record.finish(outcome="error", error=error))
            raise
        finally:
            AUDIT_LISTENER.reset(audit_token)
            if used_token is not None:
                used_listener.reset(used_token)
            _CURRENT.reset(token)
        outcome = "fallback" if getattr(decision, "fallback", False) else "ok"
        if outcome == "ok" and not record.metrics and configured.startswith(("cloud:", "ollama:", "local-model:")):
            # Model çağrılmadan sunucunun kısa devre yanıtı (ör. bilinmeyen hafıza).
            outcome = "short_circuit"
        log.write(record.finish(outcome=outcome))
        return decision

    recorded.__wrapped__ = decide
    return recorded


def summarize(rows) -> dict:
    """Kayıt satırlarından oturum özeti: sağlayıcı dağılımı, süre p50/p95, token, oranlar."""
    rows = list(rows)
    durations = sorted(row["duration_ms"] for row in rows if isinstance(row.get("duration_ms"), (int, float)))

    def pct(p):
        if not durations:
            return None
        index = min(len(durations) - 1, max(0, round(p / 100 * (len(durations) - 1))))
        return durations[index]

    providers: dict[str, int] = {}
    tokens: dict[str, int] = {}
    outcomes: dict[str, int] = {}
    errors: dict[str, int] = {}
    for row in rows:
        name = f"{row.get('provider') or row.get('configured', '?')}:{row.get('model') or '-'}"
        providers[name] = providers.get(name, 0) + 1
        outcomes[row.get("outcome", "?")] = outcomes.get(row.get("outcome", "?"), 0) + 1
        for key, value in (row.get("tokens") or {}).items():
            tokens[key] = tokens.get(key, 0) + value
        if row.get("error"):
            label = row["error"] + (f"({row['error_status']})" if row.get("error_status") is not None else "")
            errors[label] = errors.get(label, 0) + 1
    total = len(rows)
    return {
        "turns": total,
        "outcomes": outcomes,
        "providers": providers,
        "duration_ms": {"p50": pct(50), "p95": pct(95), "max": durations[-1] if durations else None},
        "tokens": tokens,
        "chain_fallback_turns": sum(1 for row in rows if row.get("chain_fallback") or row.get("skipped")),
        "retried_turns": sum(1 for row in rows if (row.get("attempts") or 1) > 1),
        "errors": errors,
        "paid_usage_turns": sum(1 for row in rows if row.get("paid_usage")),
        "audit_retried_turns": sum(1 for row in rows if (row.get("audit") or {}).get("retried")),
        "audit_fallback_turns": sum(1 for row in rows if (row.get("audit") or {}).get("fallback")),
        "repeated_turns": sum(1 for row in rows if row.get("repeated")),
    }


def read_rows(path: Path | str, session: str | None = None, since: str | None = None) -> list[dict]:
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if session and row.get("session") != session:
                continue
            if since and str(row.get("ts", "")) < since:
                continue
            rows.append(row)
    return rows
