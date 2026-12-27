"""Gemini 3.5 Transcribe: ücretsiz Gemini hesabıyla ikinci konuşma tanıma motoru.

Whisper'dan farkı, oyunun özel adlarını ayrı bir sözlük alanında almasıdır (``custom_vocabulary``,
ai.google.dev/gemini-api/docs/transcribe). Güven puanı döndürmez; güven kararı ``server_stt`` içindedir.
Dakikada yalnız üç istek hakkı vardır, bu yüzden ilk motor değil, Whisper emin olmayınca sorulan ikinci kulaktır.
Yalnız ``VAELTHAR_FREE_TIER`` içinde ``gemini`` onayı varsa çağrılır.
"""

import base64
import os
import re

import free_tier

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = "gemini-3.5-transcribe"
PER_MINUTE = 3  # ücretsiz planın sınırı (27 Aralık 2026'da 429 yanıtında yazan)
MAX_TERMS = 60  # belge en iyi sonucu yaklaşık 100 terime kadar veriyor


def available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip()) and free_tier.confirmed("gemini")


def body(audio: bytes, kind: str, terms) -> dict:
    return {
        "model": MODEL,
        "input": [{"type": "audio", "data": base64.b64encode(audio).decode("ascii"), "mime_type": kind}],
        "generation_config": {
            "transcription_config": {"language_codes": ["tr-TR"], "custom_vocabulary": list(terms)[:MAX_TERMS]}
        },
    }


def text_of(answer) -> str:
    """The transcript in an Interactions answer; '' when it carries none."""
    if not isinstance(answer, dict):
        return ""
    said = []
    for step in answer.get("steps") or answer.get("outputs") or []:
        parts = step.get("content") if isinstance(step, dict) else None
        for part in parts if isinstance(parts, list) else [step]:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                said.append(part["text"])
    return " ".join(said).strip()


def wait_of(refusal: str) -> float:
    """Seconds to wait after a 429 ("Please retry in 43 s"); a minute when it does not say."""
    said = re.search(r"retry in ([\d.]+)\s*s", refusal)
    return float(said[1]) if said else 60.0


def request(client, audio: bytes, kind: str, terms, timeout: float):
    """The raw HTTP answer; the caller owns quota and error handling."""
    return client.post(
        ENDPOINT,
        timeout=timeout,
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()},
        json=body(audio, kind, terms),
    )
