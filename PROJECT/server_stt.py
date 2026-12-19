"""Server-side Turkish speech-to-text for the table microphone.

The browser `SpeechRecognition` engine is slow, stops delivering results while the
tab is in the background and mishears Turkish, so the client records a short clip
with MediaRecorder and posts it here. Groq's Whisper endpoint returns the sentence
verbatim in under a second (measured on 2026-12-14: 0.73-0.84 s for a 5.6 s clip).
The browser engine stays as the fallback when no key is configured.
"""

import os
import re

import httpx

ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3-turbo"
LANGUAGE = "tr"
MAX_AUDIO_BYTES = 8 * 1024 * 1024
MIN_AUDIO_BYTES = 400
REQUEST_TIMEOUT = 20.0
# MediaRecorder in Chrome produces audio/webm;codecs=opus, Safari audio/mp4, and the
# sample/fallback paths can hand over a wav or ogg container.
SUFFIXES = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/mpeg": "mp3",
    "audio/flac": "flac",
    "application/octet-stream": "webm",
}
SPACE = re.compile(r"\s+")


class STTUnavailable(RuntimeError):
    """The clip could not be transcribed; the message is safe to show the table."""


class STTNoSpeech(STTUnavailable):
    """The clip carried no speech (silence, breath, room noise).

    Measured 2026-12-14: a 4 s digital-silence WAV comes back from Whisper as
    "Altyazı M.K." with `no_speech_prob` 0.000 — the model hallucinates a subtitle
    credit instead of reporting silence, so that field alone cannot guard the table.
    """


# Whisper's silent-clip hallucinations, seen in Turkish on this account. Matched as a
# whole normalized line, never as a substring, so real sentences are untouched.
SILENCE_ARTIFACTS = {
    "altyazı m.k.", "altyazi m.k.", "altyazı m.k", "altyazi mk", "altyazı: m.k.",
    "altyazılar: m.k.", "çeviri: m.k.", "ceviri: m.k.",
    "izlediğiniz için teşekkürler", "izlediginiz icin tesekkurler",
    "abone olun", "abone olmayı unutmayın", "abone olmayi unutmayin",
    "teşekkürler", "tesekkurler", "altyazı ekibi",
}
NO_SPEECH_PROB = 0.6


_CLIENT = None


def http_client() -> httpx.Client:
    """One pooled client for the whole process.

    Measured 2026-12-14: a fresh client per clip paid the TLS handshake every time and
    pushed a 5.6 s clip to 3.0-5.7 s, while the same request on a warm connection
    answered in 0.7-0.9 s. Clips are sent one after another, so pooling is safe.
    """
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = httpx.Client(trust_env=False, follow_redirects=False, timeout=REQUEST_TIMEOUT)
    return _CLIENT


def api_key() -> str:
    return os.environ.get("GROQ_API_KEY", "").strip()


def available() -> bool:
    return bool(api_key())


def base_type(content_type: str) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def clean(text: str) -> str:
    return SPACE.sub(" ", str(text or "")).strip()


def is_silence_artifact(text: str) -> bool:
    key = clean(text).casefold()
    key = key.strip(" .!?…-—:;\"'")
    key = SPACE.sub(" ", key)
    return key in SILENCE_ARTIFACTS


def silent_segments(segments) -> bool:
    """True only when every segment says it is very likely not speech."""
    if not segments:
        return False
    probs = [segment.get("no_speech_prob") for segment in segments if isinstance(segment, dict)]
    probs = [prob for prob in probs if isinstance(prob, (int, float))]
    return bool(probs) and len(probs) == len(segments) and all(prob >= NO_SPEECH_PROB for prob in probs)


def transcribe(audio: bytes, content_type: str, *, timeout: float = REQUEST_TIMEOUT) -> str:
    """Return the Turkish sentence in `audio`, or raise STTUnavailable."""
    key = api_key()
    if not key:
        raise STTUnavailable("Sunucu konuşma tanıması yapılandırılmadı; yazarak devam edebilirsin.")
    kind = base_type(content_type)
    suffix = SUFFIXES.get(kind)
    if suffix is None:
        raise STTUnavailable("Bu ses biçimi tanınmıyor.")
    if len(audio) < MIN_AUDIO_BYTES:
        raise STTUnavailable("Ses kaydı çok kısa; cümleyi tekrar söyle.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise STTUnavailable("Ses kaydı çok uzun; daha kısa bir cümle kullan.")
    try:
        response = http_client().post(
            ENDPOINT,
            timeout=timeout,
            headers={"Authorization": f"Bearer {key}"},
            files={"file": (f"speech.{suffix}", audio, kind if kind != "application/octet-stream" else "audio/webm")},
            data={"model": MODEL, "language": LANGUAGE, "response_format": "verbose_json", "temperature": "0"},
        )
    except (httpx.HTTPError, OSError, TimeoutError) as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        raise STTUnavailable(
            f"Konuşma servisine ulaşılamadı ({'http %s' % status if status else type(error).__name__})."
        ) from error
    if response.status_code != 200:
        raise STTUnavailable(f"Konuşma servisi yanıt vermedi (http {response.status_code}).")
    try:
        body = response.json()
        text = clean(body.get("text", ""))
        segments = body.get("segments") or []
    except (ValueError, AttributeError) as error:
        raise STTUnavailable("Konuşma servisi okunamayan bir yanıt döndürdü.") from error
    if not text:
        raise STTNoSpeech("Konuşma algılanmadı; bu kayıt masaya gönderilmedi.")
    if is_silence_artifact(text) or silent_segments(segments):
        raise STTNoSpeech("Ses geldi ama konuşma yok; bu kayıt masaya gönderilmedi.")
    return text[:400]
