"""Streaming cloud transports, enabled only with explicit free-account configuration."""

import json
import os
import re
import threading
from collections import deque
from contextvars import copy_context
from http.client import HTTPException
from queue import Empty, Queue
from random import uniform
from time import monotonic, sleep
from urllib.error import HTTPError, URLError

import interludes

RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_DELAY_SECONDS = 3.0
PERMANENT_429_MARKERS = ("quota", "billing", "perday", "per_day", "per day", "daily", "limit: 0")
# A 503 ("model overloaded") from Gemini clears within seconds most of the time, so a
# server-side transient error gets three tries with exponential backoff. A 429 keeps a
# single retry: every extra request spends the free-tier quota.
TRANSIENT_MAX_ATTEMPTS = 3
RATE_LIMIT_MAX_ATTEMPTS = 2
BACKOFF_BASE_SECONDS = 0.5
BACKOFF_JITTER_SECONDS = 0.25
# The player waits for the turn synchronously (room.js aborts at 45 s and the stream
# guard below at 28 s), so no retry starts once this much of the turn has gone.
RETRY_BUDGET_SECONDS = 10.0
REQUEST_TIMEOUT_SECONDS = 12
# A link that stays silent this long loses the turn while another free link can still answer.
HANDOVER_TIMEOUT_SECONDS = 8
RETRYABLE_STREAM_STATUS = {"UNAVAILABLE", "INTERNAL"}


def backoff_delay(attempt: int) -> float:
    """Exponential backoff with a little jitter, never above MAX_RETRY_DELAY_SECONDS."""
    return min(MAX_RETRY_DELAY_SECONDS, BACKOFF_BASE_SECONDS * 2**attempt + uniform(0, BACKOFF_JITTER_SECONDS))


def _error_body(error: HTTPError) -> str:
    """The start of an error body, lower case. The stream reads once, so it is kept on the error."""
    if not hasattr(error, "vaelthar_body"):
        try:
            raw = error.read(4096) if error.fp is not None else b""
        except (OSError, ValueError):
            raw = b""
        error.vaelthar_body = raw.decode("utf-8", errors="ignore").casefold()
    return error.vaelthar_body


def refusal(error) -> str | None:
    """Why a provider said no, as a fixed word: safe to log, never the provider's own text."""
    if not isinstance(error, HTTPError) or error.code not in {403, 429}:
        return None
    body = _error_body(error)
    if error.code == 403:
        return "edge" if "error code: 10" in body or "cloudflare" in body else "account"
    if any(marker in body for marker in ("perday", "per_day", "per day", "per-day", "daily")):
        return "day"
    return "minute" if any(marker in body for marker in ("perminute", "per minute", "per-min")) else None


def _retry_delay(error: HTTPError, attempt: int = 0) -> float | None:
    if error.code not in RETRYABLE_HTTP_STATUS:
        return None
    if error.code == 429 and any(marker in _error_body(error) for marker in PERMANENT_429_MARKERS):
        return None
    headers = getattr(error, "headers", None)
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after is not None:
        try:
            delay = float(retry_after.strip())
        except (TypeError, ValueError, AttributeError):
            return None
        if delay < 0 or delay > MAX_RETRY_DELAY_SECONDS:
            return None
        return delay
    return 1.0 if error.code == 429 else backoff_delay(attempt)


def _stream_retry_delay(meta: dict, attempt: int) -> float | None:
    """A transient error frame inside the SSE stream (Gemini sends 503 this way too)."""
    code, status = meta.get("stream_error_code"), meta.get("stream_error_status")
    if not ((code in RETRYABLE_HTTP_STATUS and code != 429) or status in RETRYABLE_STREAM_STATUS):
        return None
    hint = meta.get("stream_retry_after")
    if hint is not None:
        return hint if hint <= MAX_RETRY_DELAY_SECONDS else None
    return backoff_delay(attempt)


from urllib.request import ProxyHandler, Request, build_opener

from backstory import scope_for
from chapters import ABSENT
from dm_style import STYLE_GUIDE
from free_tier import confirmed
from old_words import earlier
from ollama_dm import (
    DM_SCHEMA,
    PROVIDER_RETRY_LISTENER,
    PROVIDER_USED_LISTENER,
    ModelUnavailable,
    NoRedirect,
    ProviderUnavailable,
)
from srd_reference import CONDITIONS
from story_excerpt import excerpt

# Default model for a single-provider run (``--cloud-dm gemini`` etc.).
PROVIDERS = {
    "gemini": ("gemini-3.5-flash-lite", "GEMINI_API_KEY"),
    "groq": ("openai/gpt-oss-120b", "GROQ_API_KEY"),
    "openrouter": ("google/gemma-4-31b-it:free", "OPENROUTER_API_KEY"),
}
# Gemma 4 runs on the same key with its own quota and has no paid tier at all, so it can
# never be billed (pricing page, 22.12). It knows only the "minimal" and "high" levels.
GEMINI_THINKING = {
    "gemini-3.5-flash-lite": "minimal",
    "gemini-3.8-flash": "low",
    "gemini-4-hydrogen": "low",
    "gemma-4-31b-it": "minimal",
    "gemma-4-26b-a4b-it": "minimal",
}
# Groq free plan models (console.groq.com/docs/rate-limits, 19 Aralık 2026): 10 RPM,
# 100 RPD, 8K TPM each. Only these ids are sent; anything else is refused locally.
GROQ_MODELS = {
    "openai/gpt-oss-120b": {"reasoning_effort": "low"},
    "openai/gpt-oss-20b": {"reasoning_effort": "low"},
    "qwen/qwen3.8-27b": {"reasoning_format": "hidden"},
}
# Free chain, in order. Each provider is used only with its key AND a matching
# VAELTHAR_FREE_TIER entry. Override with VAELTHAR_DM_CHAIN / VAELTHAR_<P>_MODELS.
DEFAULT_CHAIN = ("gemini", "groq", "openrouter")
DEFAULT_MODELS = {
    # A second Gemini model is no backup: played live on 22.12, gemini-3.8-flash answered
    # none of its calls (503, 429, timeouts) and only made the table wait.
    "gemini": ("gemini-3.5-flash-lite", "gemma-4-31b-it", "gemma-4-26b-a4b-it"),
    "groq": ("openai/gpt-oss-120b", "qwen/qwen3.8-27b"),
    # Prompts of these two are not used for training per OpenRouter's tags; NVIDIA
    # free models may train on prompts, so they are opt-in only.
    "openrouter": ("google/gemma-4-31b-it:free", "z-ai/glm-5.3:free"),
}
OPENROUTER_FREE_SUFFIX = ":free"
JSON_INSTRUCTION = (
    "\nYanıtı yalnız tek bir JSON nesnesi olarak ver; açıklama veya kod bloğu ekleme. Şema: "
    + json.dumps(DM_SCHEMA, ensure_ascii=False, separators=(",", ":"))
)


def allowed_model(provider: str, model: str) -> bool:
    """The local cost guard: only models known to run free on that provider."""
    if provider == "gemini":
        return model in GEMINI_THINKING
    if provider == "groq":
        return model in GROQ_MODELS
    if provider == "openrouter":
        # A ":free" variant is never billed. Any other id could spend bought credits.
        return model.endswith(OPENROUTER_FREE_SUFFIX) and "/" in model
    return False


def _openai_messages(messages, instruction=JSON_INSTRUCTION):
    system, *rest = messages
    return [
        {"role": "system", "content": system["content"] + instruction},
        *({"role": item.get("role", "user"), "content": item["content"]} for item in rest),
    ]


# Groq's free plan counts prompt + reserved answer against 8K tokens a minute, and the full
# DM prompt is about 8K by itself. The trimmed Turkish prompt runs near 3.3 characters a token (o200k, 22.12).
GROQ_ANSWER_TOKENS = 600
GROQ_PROMPT_CHARS = (8_000 - GROQ_ANSWER_TOKENS - 200) * 325 // 100
#: Şemanın yedek modele giden kısası: aynı alanlar, aynı değerler, üçte bir yer.
_FIELDS = DM_SCHEMA["properties"]
SHORT_JSON_INSTRUCTION = (
    "\nYanıtı yalnız tek bir JSON nesnesi olarak ver; açıklama veya kod bloğu ekleme. Alanlar: "
    + (
        "; ".join(
            name
            + ("*" if name in DM_SCHEMA["required"] else "")
            + "="
            + ("|".join(field["enum"]) if "enum" in field else "true|false" if field["type"] == "boolean" else "metin")
            + (" ya da null" if "null" in field["type"] else "")
            for name, field in _FIELDS.items()
        )
        + ". * zorunlu."
    )
)
#: Üslup kılavuzu yedeğe sığmaz; kuru anlatmaması için özü gider.
SHORT_CRAFT = (
    "Önce oyuncunun sözünün ya da hamlesinin değdiği şeyde görünen karşılığı, sonra bir ses, koku ya da doku ver. Genel "
    "sıfat yerine nesne ve fiil kullan. Yere uyan küçük ayrıntıyı uydur, sonra ona sadık kal. Kişi kendi derdi ve "
    "ritmiyle, kısa konuşur. Hava betimiyle açma, soruyla bitirme."
)
#: Yakın pencereden düşmüş sözlerden yedeğe gidenler: en çok bu kadar satır, satır başına bu kadar karakter.
OLD_LINES, OLD_CHARS = 5, 120
SHORT_EARLIER = "Sahnede daha önce söylenenler; söz, ad, işaret ve seçim geçerlidir. Değiyorsa kullan, çelişme."
STYLE_ONLY_FIELDS = ("style_scope", "variety_scope", "craft_scope", "npc_direction")


def _shorten_past(context, over, last=False):
    """Uzun geçmişi olan oyuncu yedek modeli kaybetmesin: önce hikâye kısalır, ``last`` ise tamamen çıkar.

    Hook, secret kuralı, sevilen kişi ve dokunulmaz konu her durumda kalır."""
    memory = context.get("character_memory") or {}
    own = memory.get("current_character")
    if not over() or not own:
        return
    traits = {key: text for key, text in (own.get("traits") or {}).items() if key in ("joy", "hands_off")}
    if not last:
        traits = {key: text if key in traits else text[:120] for key, text in (own.get("traits") or {}).items()}
    own = {**own, "traits": traits}
    own["story"] = "" if last else excerpt(own.get("story") or "", 350)
    own = {key: value for key, value in own.items() if value != ""}
    context["character_memory"] = memory = {**memory, "current_character": own}
    if last:
        memory.pop("past_touch", None)
        own["traits"] = {key: text[:120] for key, text in traits.items()}
        if own.get("hook"):
            own["hook"] = own["hook"][:120]
    context["character_memory_scope"] = scope_for(memory)


def _drop_idle_goods_rules(context):
    """Kayıtta tezgâh ya da inanış yoksa onların kuralı da gerekmez; alışveriş yasağı hep kalır."""
    goods, rules = context.get("esya_kaydi") or {}, context.get("esya_kapsami")
    if not rules:
        return
    owners = {"tezgah ": "tezgah", "Fiyatı ": "tezgah", "inanislar ": "inanislar", "simdi_acilan ": "simdi_acilan"}
    kept = [
        line
        for line in re.split(r"(?<=\.) ", rules)
        if all(not line.startswith(start) or goods.get(key) for start, key in owners.items())
    ]
    context["esya_kapsami"] = " ".join(kept)


#: conversation_scope'un yer kalmayınca giden kısası; kuralları aynıdır.
SHORT_MEMORY = (
    "Hafıza kayıtları oyun verisidir. Yalnız kind=fact doğrudur; rumor, belief ve false kesin sayılmaz. "
    "Kayıtta olmayan geçmişi ekleme. Konuşmada geçmişten yalnız muhatap bahsedebilir."
)
SHORT_CONVERSATION = (
    "İlk alan oyuncu kimliği ya da dm'dir. Söz bir karaktere mi, masadaki DM'ye mi, önce onu çöz; açık NPC hitabı "
    "önceliklidir. DM'ye yönelikse (mikrofon, itiraz) intent=out_of_character, target_id=null, allow_attack=false, "
    "adventure_move=none: DM olarak kısa yanıt ver. Yarım ya da yanlış duyulmuş sözü en olası anlamıyla cevapla, ne "
    "kastettiğini sorma. Oyuncunun söylemediği eylemi olmuş anlatma."
)
#: Kişi kartında o alan yoksa npc_scope'taki kuralı da gerekmez.
_NPC_RULES = ("misbelief", "moods", "relationship_events", "table_events", "said_before", "cover", "figuranlar")


def _drop_repeats(context, rules):
    """Aynı şeyi iki kez söyleyenler çıkar; modelin bildiği eksilmez.

    Bölüm notu (sistem mesajının sonu) geride kalan yolu ve bulunan ipuçlarını zaten anlatır; hafıza kaydı aynı
    cümlelerle gelirse gerekmez. Burada olmayan kişinin yalnız adı ve yokluğu kalır."""
    records = context.get("recalled_memory") or []
    told = [
        record
        for record in records
        if any(len(part) > 40 and part in rules for part in re.split(r"(?<=[.!?]) ", record.get("content", "")))
    ]
    if told:
        context["recalled_memory"] = [record for record in records if record not in told]
        if not context["recalled_memory"]:
            context.pop("recalled_memory")
            context.pop("memory_scope", None)
    context["entities"] = [
        {key: item[key] for key in ("id", "name", "state")} if item.get("state") == ABSENT else item
        for item in context.get("entities") or ()
    ]
    if scope := context.get("npc_scope"):
        cards = json.dumps(context.get("npc_context") or {}, ensure_ascii=False)
        idle = tuple(f"{key} " for key in _NPC_RULES if f'"{key}"' not in cards)
        kept = re.split(r"(?<=\.) ", scope)
        context["npc_scope"] = " ".join(line for line in kept if not idle or not line.startswith(idle))


def _shorten_road(context, rules, last=False):
    """Sonraki bölümlerde açılışın sayaçları bitmiştir; geride kalan her yerden ilk iki cümle yeter.

    ``last``: yine sığmıyorsa eski yerlerden tek cümle kalır, son gelinen yerinki durur."""
    if "## Geride kalan yol" in rules or "geride kaldı:" in rules:
        if adventure := context.get("adventure"):
            context["adventure"] = {"ending": adventure.get("ending")}
    head, mark, rest = rules.partition("## Geride kalan yol\n\n")
    if not mark:
        return rules
    road, gap, tail = rest.partition("\nBuradakiler bunu")
    lines = road.split("\n")
    keep = [1 if last and line is not lines[-1] else 2 for line in lines]
    short = [" ".join(re.split(r"(?<=[.!?]) ", line)[:count]) for line, count in zip(lines, keep)]
    return head + mark + "\n".join(short) + gap + tail


def _drop_blanks(context):
    """Boş kayıtlar yer tutar ama modele bir şey söylemez."""
    context["entities"] = [
        {key: value for key, value in item.items() if value not in ("", None, [], {})}
        for item in context.get("entities") or ()
    ]
    if people := context.get("npc_context"):
        context["npc_context"] = {key: value for key, value in people.items() if value not in ("", None, [], {})}
    if screen := context.get("hayal_ekrani"):
        context["hayal_ekrani"] = {key: value for key, value in screen.items() if value not in ("", None, [], {})}
    if context.get("attack_odds_for_dm") is None:
        context.pop("attack_odds_for_dm", None)
    if context.get("burada_olmayanlar"):  # aynı kişiler adlarıyla yazıyor
        context.pop("inactive_npcs", None)


def _groq_messages(messages):
    """The same turn without its style coaching. Rules, secrets, scene facts and injection guards stay."""
    states = "; ".join(f"{item['name']}: {item['ai']}" for item in CONDITIONS)
    rules = messages[0]["content"].replace(states + ". ", "")
    rules = re.sub(r"ANLATI ZANAATI\..*?" + re.escape(STYLE_GUIDE[-40:]), "", rules, flags=re.DOTALL)
    try:
        context = json.loads(messages[1]["content"])
    except ValueError:
        context = None
    if not isinstance(context, dict):
        return _openai_messages([{**messages[0], "content": rules}, *messages[1:]])
    context = {name: value for name, value in context.items() if name not in STYLE_ONLY_FIELDS}

    def built():
        text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        return _openai_messages(
            [{**messages[0], "content": rules}, {**messages[1], "content": text}], SHORT_JSON_INSTRUCTION
        )

    def over():
        return sum(len(item["content"]) for item in built()) > GROQ_PROMPT_CHARS

    def drop_old_lines(keep):
        while over() and len(context.get("recent_in_scene_dialogue") or ()) > keep:
            context["recent_in_scene_dialogue"] = context["recent_in_scene_dialogue"][1:]

    if over():
        _drop_repeats(context, rules)
    if over() and (context.get("dm_zari") or {}).get("tur") == "serbest":
        for optional in ("dm_zari", "dm_zari_kapsami"):  # araya girmek bu turda isteğe bağlı; sahne bilgisi öncelikli
            context.pop(optional)
    if over() and context.get("yol_olayi"):
        context["yol_olayi_kapsami"] = interludes.SHORT_WANDER
    if over() and (roll := context.get("dm_zari")):
        context["dm_zari"] = {key: roll[key] for key in ("sonuc", "ciddiyet")}
        context["dm_zari_kapsami"] = interludes.SHORT_SCOPE
    if not context.get("ozetlenecek_son_dm_sozleri"):
        context["anlati"] = SHORT_CRAFT

    def keep_old_lines(count):
        if over() and (lines := context.get("earlier_in_scene_dialogue")):
            kept = earlier(lines, str(context.get("player_action")), limit=count, chars=OLD_CHARS)
            context["earlier_in_scene_dialogue"], context["earlier_scope"] = kept, SHORT_EARLIER

    keep_old_lines(OLD_LINES)
    if over() and "conversation_scope" in context:
        context["conversation_scope"] = SHORT_CONVERSATION
    if over():
        _drop_idle_goods_rules(context)
    _shorten_past(context, over)
    screen = context.get("hayal_ekrani") or {}
    if over() and screen.get("fark_edilmeyen"):
        # Kaçan ayrıntının aslı değil, yalnız sezdirilecek izi gider.
        left = [item["dolayli_iz"] for item in screen["fark_edilmeyen"]][:2]
        context["hayal_ekrani"] = {**screen, "fark_edilmeyen": left}
    elif over() and context.get("hayal_ekrani_kapsami"):  # kaçan ayrıntı yoksa onu saklama kuralı da gerekmez
        context["hayal_ekrani_kapsami"] = context["hayal_ekrani_kapsami"].partition(" fark_edilmeyen kaydının")[0]
    drop_old_lines(4)
    if over() and context.get("olan_biten"):
        context.pop("olan_biten_kapsami", None)
        context["olan_biten"] = context["olan_biten"][-3:]
    if over():
        context.pop("speaker_note", None)  # its facts are also in npc_context.profiles
    if "?" not in str(context.get("player_action")):
        # Yer ya da dünya sorulmadı; nerede olunduğu ekran kaydında zaten yazıyor.
        place = ("yer_kapsami", "bulunulan_yer", "yakin_yerler")
        place = place if context.get("hayal_ekrani") or context.get("resolved_check") else ()
        for spare in (*place, "dunya_kapsami", "bilinen_dunya_bilgisi"):
            if over():
                context.pop(spare, None)
    for spare in (
        "muhataba_kapsam",
        "sirali_hamle_kapsami",
        "yakin_yerler",
        "gorunum_kapsami",
        "onceki_araya_giris_kapsami",
        "onceki_araya_girisler",
        "olan_biten",
        "answer_scope",
    ):
        if over():
            context.pop(spare, None)
    if over():
        rules = _shorten_road(context, rules)
    if over() and (context.get("hayal_ekrani") or {}).get("gorunen"):
        # Yerin görünüşü ekran kaydında, derdi hemen altta yazıyor; konuşma hafızası ondan önce gelir.
        rules = re.sub(r"## Yer\n\n[^\n]*\n\n(?=## Dert)", "", rules)
    if over():
        _shorten_past(context, over, last=True)
    drop_old_lines(2)
    if over():
        # İç sesi görmeyen model onu masaya da söyleyemez.
        context.pop("ic_ses", None)
        context.pop("ic_ses_kapsami", None)
    if over() and context.get("hayal_ekrani"):  # bulunulan yer ekran kaydında ve bölüm notunda da yazar
        context.pop("yer_kapsami", None)
        context.pop("bulunulan_yer", None)
    if over() and (gone := [item["name"] for item in context.get("entities") or () if item.get("state") == ABSENT]):
        # Yol uzadıkça geride kalanlar çoğalır: her biri ayrı kayıt değil, tek satırda ad.
        context["entities"] = [item for item in context["entities"] if item.get("state") != ABSENT]
        context["burada_olmayanlar"] = ", ".join(gone)
    if over() and (cards := (context.get("npc_context") or {}).get("profiles")):  # derdi ve sesi kalır
        cards = {
            npc: {key: text for key, text in card.items() if key not in ("past", "rhythm")}
            for npc, card in cards.items()
        }
        context["npc_context"] = {**context["npc_context"], "profiles": cards}
    if over() and (records := context.get("recalled_memory")):
        # Bölüm kaydının yer etiketi modele bir şey söylemez; kişiye bağlı kaydın etiketi durur.
        context["recalled_memory"] = [
            {key: record[key] for key in ("kind", "content")}
            if all(tag["id"].endswith(":bolum") for tag in record.get("subjects", ()))
            else record
            for record in records
        ]
    if over():
        _drop_blanks(context)
    if over() and "memory_scope" in context:
        context["memory_scope"] = SHORT_MEMORY
    if over():
        rules = _shorten_road(context, rules, last=True)
    keep_old_lines(3)
    if over() and context.get("oyuncularin_istekleri"):
        context["oyuncularin_istekleri"] = [text[:90] for text in context["oyuncularin_istekleri"][-3:]]
        context["istek_kapsami"] = "Anlatımını buna uydur; kuralı ve zarı değiştirmez."
    if over() and context.get("sorulan_eski_anlatim"):
        context["sorulan_eski_anlatim"] = context["sorulan_eski_anlatim"][:1]
        context["eski_anlatim_kapsami"] = "Oyuncu bunu soruyor; sen anlattın, cevabı buradan ver."
    for spare in ("conversation_scope", "geri_donen_soz_kapsami", "geri_donen_soz", "anlati", "hamle_kapsami"):
        if over():  # konuşma düzlemi kuralları sistem metninin başında da yazar
            context.pop(spare, None)
    keep_old_lines(1)
    if over():
        context.pop("earlier_in_scene_dialogue", None)
        context.pop("earlier_scope", None)
    if over():
        raise ModelUnavailable("Prompt exceeds the Groq free limit")
    return built()


def request_for(provider, model, key, messages):
    if not allowed_model(provider, model):
        raise ModelUnavailable(f"Ücretsiz olduğu doğrulanmamış model: {provider}")
    if provider == "gemini":
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": key}
        body = {
            "systemInstruction": {"parts": [{"text": messages[0]["content"]}]},
            "contents": [{"role": "user", "parts": [{"text": messages[1]["content"]}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": DM_SCHEMA,
                "maxOutputTokens": 600,
                "temperature": 0.65,
                "thinkingConfig": {"thinkingLevel": GEMINI_THINKING[model]},
            },
        }
    elif provider == "groq":
        endpoint = "https://api.groq.com/openai/v1/chat/completions"
        # Cloudflare in front of Groq turns Python's default client name away (403, code 1010).
        # The game gives its own name, nothing else's (user's decision, 22.12); a further 403 is left alone.
        headers = {"Authorization": f"Bearer {key}", "User-Agent": "Vaelthar"}
        body = {
            "model": model,
            "messages": _groq_messages(messages),
            "stream": True,
            "max_completion_tokens": GROQ_ANSWER_TOKENS,
            "response_format": {"type": "json_object"},
            "temperature": 0.65,
            **GROQ_MODELS[model],
        }
    else:
        endpoint = "https://openrouter.ai/api/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "X-Title": "Vaelthar"}
        # No "models" list and no router id: OpenRouter must never pick a paid model
        # on its own. Free models mostly reason first, so max_tokens has headroom and
        # the reasoning stays out of the visible text.
        body = {
            "model": model,
            "messages": _openai_messages(messages),
            "stream": True,
            "max_tokens": 1500,
            "temperature": 0.65,
            "response_format": {"type": "json_object"},
            "reasoning": {"effort": "low", "exclude": True},
            "usage": {"include": True},
        }
    return Request(
        endpoint,
        json.dumps(body).encode(),
        {
            **headers,
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
    )


class PaidUsageDetected(ModelUnavailable):
    """The provider reported a non-zero cost: the link is shut for this process."""


_SAFE_STATUS_RE = re.compile(r"^[A-Z0-9_]{1,40}$")
_RETRY_DELAY_RE = re.compile(r"^(\d+(?:\.\d+)?)s?$")


def _safe_stream_error_meta(raw_error) -> dict:
    """Extract only safe code/status/retry fields for server-side metrics."""
    if not isinstance(raw_error, dict):
        return {}
    meta = {}
    code = raw_error.get("code")
    if isinstance(code, int) and not isinstance(code, bool):
        meta["stream_error_code"] = code
    status = raw_error.get("status")
    if isinstance(status, str) and _SAFE_STATUS_RE.match(status):
        meta["stream_error_status"] = status
    retry = raw_error.get("retry_after")
    if retry is None and isinstance(raw_error.get("details"), list):
        for item in raw_error["details"]:
            if isinstance(item, dict) and "retryDelay" in item:
                retry = item.get("retryDelay")
                break
    if isinstance(retry, (int, float)) and not isinstance(retry, bool) and retry >= 0:
        meta["stream_retry_after"] = float(retry)
    elif isinstance(retry, str):
        match = _RETRY_DELAY_RE.match(retry.strip())
        if match:
            meta["stream_retry_after"] = float(match.group(1))
    return meta


def _unfenced(text: str) -> str:
    """Gemma wraps its JSON in a markdown fence, or leaves one behind it, despite the schema."""
    return re.sub(r"^\s*```(?:json)?\s*|\s*```\s*(?:json)?\s*(?:```)?\s*$", "", text)


def collect_stream(response, provider, started, usage=None, error_meta=None, speaking=None):
    chunks = []
    first = None
    finish = None
    remaining = 96_000
    while line := response.readline(32_768):
        remaining -= len(line)
        if remaining < 0 or monotonic() - started > 28:
            raise ModelUnavailable("Provider stream limit exceeded")
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            break
        data = json.loads(payload)
        if usage is not None and isinstance(data.get("usageMetadata"), dict):
            usage.update(data["usageMetadata"])
        if "error" in data:
            if error_meta is not None:
                error_meta.update(_safe_stream_error_meta(data.get("error")))
            raise ModelUnavailable("Provider stream failed")
        if provider == "openrouter" and isinstance(data.get("usage"), dict):
            cost = data["usage"].get("cost")
            if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost > 0:
                raise PaidUsageDetected("OpenRouter ücret bildirdi")
            if usage is not None:
                usage.update({k: v for k, v in data["usage"].items() if isinstance(v, (int, float))})
        if provider in {"groq", "openrouter"}:
            for choice in data.get("choices", []):
                part = choice.get("delta", {}).get("content")
                if isinstance(part, str):
                    chunks.append(part)
                    if first is None and part.strip():
                        first = monotonic() - started
                        if speaking is not None:
                            speaking.set()
                finish = choice.get("finish_reason") or finish
        else:
            for candidate in data.get("candidates", []):
                for part in candidate.get("content", {}).get("parts", []):
                    value = part.get("text")
                    if not part.get("thought") and isinstance(value, str):
                        chunks.append(value)
                        if first is None and value.strip():
                            first = monotonic() - started
                            if speaking is not None:
                                speaking.set()
                finish = candidate.get("finishReason") or finish
    if first is None or finish not in {"stop", "STOP"}:
        raise ModelUnavailable(
            "Incomplete provider stream" + (" (token limit)" if finish in {"length", "MAX_TOKENS"} else "")
        )
    return _unfenced("".join(chunks)), first, monotonic() - started


def provider_key(provider: str) -> str:
    return os.environ.get(PROVIDERS[provider][1], "").strip()


def link_chat(provider, model, metrics=None):
    """One free (provider, model) link with the bounded retry loop.

    ``chat(payload, started=None)``: ``started`` lets a chain share one turn clock, so
    the 10 s retry budget and the 28 s stream guard count from the player's request.
    """
    if provider not in PROVIDERS:
        raise ModelUnavailable("Unknown cloud DM provider")
    env = PROVIDERS[provider][1]
    key = provider_key(provider)
    # Operator attestation. The inference API does not attest account billing status.
    if not key or not confirmed(provider):
        raise ModelUnavailable(f"{env} and a confirmed free account are required")
    if not allowed_model(provider, model):
        raise ModelUnavailable(f"Ücretsiz olduğu doğrulanmamış model: {provider}")
    opener = build_opener(ProxyHandler({}), NoRedirect())

    shared = metrics

    def chat(payload, started=None, timeout=REQUEST_TIMEOUT_SECONDS, tries=TRANSIENT_MAX_ATTEMPTS, leg=None):
        started = monotonic() if started is None else started
        # A link in a race keeps its own notes: only what the turn used reaches the turn's record.
        metrics = shared if leg is None or shared is None else leg.metrics
        usage = {} if metrics is not None else None
        attempt = 0
        while True:
            # Each attempt starts from nothing: whatever a failed attempt streamed is
            # an invalid turn and is thrown away, never stitched into the next one.
            error_meta = {}
            limit = tries
            status = None
            try:
                with opener.open(request_for(provider, model, key, payload["messages"]), timeout=timeout) as response:
                    content, first, total = collect_stream(
                        response, provider, started, usage, error_meta, leg.speaking if leg else None
                    )
                break
            except HTTPError as error:
                status = error.code
                limit = min(tries, RATE_LIMIT_MAX_ATTEMPTS) if status == 429 else tries
                delay = _retry_delay(error, attempt) if attempt + 1 < limit else None
                failure = {"http_status": status}
                if reason := refusal(error):
                    failure["refusal"] = reason
                cause, message = error, "Cloud DM unavailable"
            except PaidUsageDetected:
                if metrics is not None:
                    metrics.append(
                        {
                            "provider": provider,
                            "model": model,
                            "paid_usage": True,
                            "elapsed_seconds": monotonic() - started,
                        }
                    )
                raise
            except ModelUnavailable as error:
                status = error_meta.get("stream_error_code") or error_meta.get("stream_error_status")
                delay = _stream_retry_delay(error_meta, attempt) if attempt + 1 < limit else None
                failure = {"stream_failure": str(error), **error_meta}
                cause, message = error, str(error)
                if status is None:
                    # Truncated or oversized output is a model defect, not a provider
                    # outage: retrying would only double the wait.
                    if metrics is not None:
                        metrics.append({**failure, "elapsed_seconds": monotonic() - started})
                    raise
            except (URLError, OSError, HTTPException, ValueError, TypeError, AttributeError) as error:
                if metrics is not None:
                    metrics.append(
                        {"http_status": getattr(error, "code", None), "elapsed_seconds": monotonic() - started}
                    )
                raise ModelUnavailable("Cloud DM unavailable") from error
            attempt += 1
            elapsed = monotonic() - started
            if delay is not None and elapsed + delay > RETRY_BUDGET_SECONDS:
                delay = None
            if leg is not None and leg.over.is_set():  # the other link already answered: spend no more quota
                delay = None
            if delay is None:
                if metrics is not None:
                    metrics.append(
                        {
                            **failure,
                            "elapsed_seconds": elapsed,
                            "attempts": attempt,
                            "provider_error": f"sağlayıcı hatası ({status})",
                        }
                    )
                raise ProviderUnavailable(message, status=status, attempts=attempt) from cause
            if metrics is not None:
                metrics.append(
                    {
                        **failure,
                        "elapsed_seconds": elapsed,
                        "attempt": attempt,
                        "discarded": True,
                        "retry_in_seconds": round(delay, 2),
                        "provider_error": f"sağlayıcı hatası ({status})",
                    }
                )
            listener = PROVIDER_RETRY_LISTENER.get()
            if listener is not None:
                try:
                    listener(attempt + 1, limit, delay, status)
                except Exception:
                    pass  # A UI notice must never break the turn itself.
            sleep(delay)
            if leg is not None and leg.over.is_set():
                raise ProviderUnavailable(message, status=status, attempts=attempt)
        if metrics is not None:
            metrics.append(
                {
                    "first_text_seconds": first,
                    "total_seconds": total,
                    "raw_reply": content,
                    "usage": usage,
                    "attempts": attempt + 1,
                    "provider": provider,
                    "model": model,
                }
            )
        return {"message": {"content": content}}

    return model, chat


def cloud_chat(provider, metrics=None, *, gemini_model=None):
    """``provider`` is one of PROVIDERS, or ``chain`` for the free fallback chain."""
    if provider == "chain":
        if gemini_model is not None:
            raise ModelUnavailable("Unknown Gemini DM model")
        return chain_chat(metrics=metrics)
    if provider not in PROVIDERS:
        raise ModelUnavailable("Unknown cloud DM provider")
    model = PROVIDERS[provider][0]
    if gemini_model is not None:
        if provider != "gemini" or gemini_model not in GEMINI_THINKING:
            raise ModelUnavailable("Unknown Gemini DM model")
        model = gemini_model
    _model, chat = link_chat(provider, model, metrics)
    return model, lambda payload: _report(provider, model, (), chat(payload))


def _report(provider, model, skipped, answer):
    listener = PROVIDER_USED_LISTENER.get()
    if listener is not None:
        try:
            listener(provider, model, tuple(skipped))
        except Exception:
            pass  # Logging must never break the turn.
    return answer


# --- Free provider chain -------------------------------------------------------------

#: No new link starts after this much of the turn, and a silent link is cut at the
#: deadline: after that the local narrator answers, so a dead chain costs ~14 s at most.
CHAIN_START_BUDGET_SECONDS = 10.0
CHAIN_DEADLINE_SECONDS = 14.0
#: How long a failed link is skipped. A 401/403 means the key or the network edge is
#: refused: it is never worked around (E22), only skipped. A 429 is a minute or daily
#: quota; re-probing every 5 min costs one request.
COOLDOWN_SECONDS = {401: 1800.0, 403: 1800.0, 404: 1800.0, 400: 600.0, 429: 300.0}
TRANSIENT_COOLDOWN_SECONDS = 60.0
MINUTE_QUOTA_COOLDOWN_SECONDS = 60.0
PROVIDER_WIDE_STATUS = {401, 403}
#: The first link is asked alone. If it has not begun to speak by now, one Groq link is asked
#: too and the first usable answer is the turn (measured 23.12: a third of the calls waited
#: longer than this before the first word; Groq answers whole in about 1.5 s).
HEDGE_AFTER_SECONDS = 3.0
HEDGE_PROVIDER = "groq"
#: A first link that is already speaking gets this long to finish: its prose is the better one.
HEDGE_GRACE_SECONDS = 0.7
#: One Groq prompt fills its 8K tokens a minute, and its 100 requests a day must also cover
#: the turns where Gemini is really down.
HEDGE_GAP_SECONDS = 60.0
HEDGE_DAILY_LIMIT = 50
NETWORK_COOLDOWN_SECONDS = 120.0


def _names(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def chain_plan(environ=None) -> list[tuple[str, str]]:
    """Ordered (provider, model) links that have a key, an attestation and a free model."""
    environ = os.environ if environ is None else environ
    order = [p.casefold() for p in _names(environ.get("VAELTHAR_DM_CHAIN", ""))] or list(DEFAULT_CHAIN)
    plan = []
    for provider in dict.fromkeys(order):
        if provider not in PROVIDERS or not confirmed(provider) or not provider_key(provider):
            continue
        models = _names(environ.get(f"VAELTHAR_{provider.upper()}_MODELS", "")) or DEFAULT_MODELS[provider]
        plan.extend((provider, model) for model in dict.fromkeys(models) if allowed_model(provider, model))
    return plan


def _cooldown(error) -> float:
    if isinstance(error, PaidUsageDetected):
        return float("inf")
    status = getattr(error, "status", None)
    if status == 429:
        reason = refusal(error.__cause__)
        if reason == "minute":
            return MINUTE_QUOTA_COOLDOWN_SECONDS
        # A spent daily quota says itself when it opens again (Gemini: retryDelay "62398s").
        opens = re.search(r'"retrydelay":\s*"(\d+)', _error_body(error.__cause__)) if reason == "day" else None
        if opens:
            return min(float(opens[1]), 86_400.0)
    if isinstance(status, int):
        return COOLDOWN_SECONDS.get(status, TRANSIENT_COOLDOWN_SECONDS)
    if isinstance(error.__cause__, (URLError, OSError, HTTPException)):
        return NETWORK_COOLDOWN_SECONDS
    if status is not None:
        return TRANSIENT_COOLDOWN_SECONDS
    return 0.0  # A truncated/invalid stream is a model defect: try the next link now.


class _Leg:
    """One link of a race: runs in its own thread and touches nothing but its own notes."""

    def __init__(self, name, over, finished):
        self.name, self.over, self.finished = name, over, finished
        self.speaking = threading.Event()
        self.metrics: list[dict] = []
        self.answer = self.error = None
        self.shut = 0.0, set()

    def start(self, link, on_error, *args):
        def work():
            listener = PROVIDER_RETRY_LISTENER.get()
            if listener is not None:  # no "trying again" notice after the turn is answered
                PROVIDER_RETRY_LISTENER.set(lambda *told: None if self.over.is_set() else listener(*told))
            try:
                self.answer = link(*args, leg=self)
            except Exception as error:
                self.error = error
                self.shut = on_error(self.name, error)  # also when it comes late: the next turn must know
            self.finished.put(self)

        threading.Thread(target=copy_context().run, args=(work,), daemon=True, name="dm-link").start()
        return self


def _usable(answer) -> bool:
    try:
        turn = json.loads(answer["message"]["content"])
    except ValueError:
        return False
    return isinstance(turn, dict) and isinstance(turn.get("narration"), str) and bool(turn["narration"].strip())


def chain_chat(metrics=None, *, plan=None):
    """Try each free link in order; a failed link is discarded and skipped for a while."""
    plan = chain_plan() if plan is None else list(plan)
    if not plan:
        raise ModelUnavailable("Ücretsiz DM sağlayıcısı yok: anahtar + VAELTHAR_FREE_TIER onayı gerekli")
    links = [(provider, model, link_chat(provider, model, metrics)[1]) for provider, model in plan]
    cooling: dict[tuple[str, str], float] = {}
    busy: set[tuple[str, str]] = set()
    lock = threading.Lock()

    def order():
        """Links not cooling down, in order. If all are, the ones that were only busy or
        unreachable are all tried again (an outage often clears for one model first);
        failing that, the one that frees up first. A link that reported a cost is never
        tried again."""
        now = monotonic()
        with lock:
            ready = [link for link in links if cooling.get(link[:2], 0.0) <= now]
            if not ready:
                finite = [link for link in links if cooling.get(link[:2], 0.0) != float("inf")]
                ready = [link for link in finite if link[:2] in busy]
                if not ready and finite:
                    ready = [min(finite, key=lambda link: cooling[link[:2]])]
        return ready

    hedges: deque[float] = deque()

    def cool(name, error):
        """Remember a failed link. Returns its wait and every link that wait shuts."""
        provider, model = name
        wait = _cooldown(error) if isinstance(error, ModelUnavailable) else 0.0
        status = getattr(error, "status", None)
        # A refused key or network edge (401/403) refuses every model of that
        # provider, and a reported cost shuts the whole account out.
        whole = status in PROVIDER_WIDE_STATUS or isinstance(error, PaidUsageDetected)
        hit = {link[:2] for link in links if link[:2] == name or (whole and link[0] == provider)}
        if wait:
            with lock:
                for other in hit:
                    cooling[other] = monotonic() + wait
                    short = wait <= NETWORK_COOLDOWN_SECONDS and status != 429
                    (busy.add if short else busy.discard)(other)
        return wait, hit if wait else set()

    def may_hedge():
        now = monotonic()
        with lock:
            while hedges and now - hedges[0] > 86_400:
                hedges.popleft()
            if len(hedges) >= HEDGE_DAILY_LIMIT or (hedges and now - hedges[-1] < HEDGE_GAP_SECONDS):
                return False
            hedges.append(now)
            return True

    def race(first, second, payload, started, limit):
        """Ask ``first``; if it stays silent, ask ``second`` too. Returns (winner or None, legs that failed)."""
        over, finished = threading.Event(), Queue()
        main = _Leg(first[:2], over, finished).start(first[2], cool, payload, started, limit)
        legs, failed, held = [main], [], None
        try:
            done = finished.get(timeout=HEDGE_AFTER_SECONDS)
        except Empty:
            done = None
            if not main.speaking.is_set() and may_hedge():
                legs.append(_Leg(second[:2], over, finished).start(second[2], cool, payload, started, limit, 1))
        while True:
            if done is None:
                try:
                    done = finished.get(timeout=HEDGE_GRACE_SECONDS if held else None)
                except Empty:
                    done = held
            if done.error is None and (done is main or _usable(done.answer)):
                if done is main or held or main in failed or not main.speaking.is_set():
                    winner = done
                    break
                held = done
            else:
                failed.append(done)
                if held or len(failed) == len(legs):
                    winner = held
                    break
            done = None
        over.set()
        if metrics is not None:
            for leg in [*failed, *([winner] if winner else [])]:
                metrics.extend(leg.metrics)
            if len(legs) > 1:
                metrics.append({"hedge": True, "asked": second[1], "won": winner.name[1] if winner else None})
        return winner, failed

    def chat(payload):
        started = monotonic()
        skipped, last, shut, asked = [], None, set(), set()
        ready = order()

        def failure(name, error):
            nonlocal last
            last = error
            asked.add(name)
            status = getattr(error, "status", None)
            skipped.append(f"{name[0]}:{name[1]} ({status if status is not None else type(error).__name__})")
            return status

        def note(name, status, wait):
            if metrics is not None:
                metrics.append(
                    {
                        "provider": name[0],
                        "model": name[1],
                        "chain_fallback": True,
                        "status": status,
                        "cooldown_seconds": None if wait == float("inf") else wait,
                    }
                )

        for provider, model, link in links:
            name = f"{provider}:{model}"
            if (provider, model) in asked:
                continue
            if (provider, model, link) not in ready or (provider, model) in shut:
                skipped.append(f"{name} (beklemede)")
                continue
            if last is not None and monotonic() - started > CHAIN_START_BUDGET_SECONDS:
                skipped.append(f"{name} (süre)")
                continue
            rest = [other for other in ready[ready.index((provider, model, link)) + 1 :] if other[:2] not in shut]
            limit = HANDOVER_TIMEOUT_SECONDS if rest else REQUEST_TIMEOUT_SECONDS
            limit = min(limit, max(1.0, CHAIN_DEADLINE_SECONDS - (monotonic() - started)))
            backup = next((other for other in rest if other[0] == HEDGE_PROVIDER), None)
            if last is None and backup and provider != HEDGE_PROVIDER:
                winner, failed = race((provider, model, link), backup, payload, started, limit)
                for leg in failed:
                    error = leg.error or ModelUnavailable("Unusable provider answer")
                    if not isinstance(error, ModelUnavailable):
                        raise error
                    wait, hit = leg.shut
                    shut |= hit
                    note(leg.name, failure(leg.name, error), wait)
                if winner is None:
                    continue
                if winner.name != (provider, model) and (provider, model) not in asked:
                    skipped.append(f"{name} (gecikti)")
                return _report(*winner.name, skipped, winner.answer)
            try:
                # A busy backup is asked once: the seconds belong to the link after it.
                answer = link(payload, started, limit, 1 if rest and last else TRANSIENT_MAX_ATTEMPTS)
            except ModelUnavailable as error:
                wait, hit = cool((provider, model), error)
                shut |= hit
                note((provider, model), failure((provider, model), error), wait)
                continue
            return _report(provider, model, skipped, answer)
        if isinstance(last, ProviderUnavailable) or last is None:
            now = monotonic()
            with lock:
                lasting = not busy and all(cooling.get(link[:2], 0.0) > now for link in links)
            raise ProviderUnavailable(
                "Ücretsiz sağlayıcıların hepsi şu an kullanılamıyor",
                status=getattr(last, "status", None) or "cooldown",
                attempts=len(skipped),
                lasting=lasting,
            )
        raise last

    return "chain", chat
