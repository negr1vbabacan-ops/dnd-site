"""Server-side Turkish speech-to-text for the table microphone.

The browser `SpeechRecognition` engine is slow, stops delivering results while the
tab is in the background and mishears Turkish, so the client records a short clip
with MediaRecorder and posts it here. Groq's Whisper endpoint returns the sentence
verbatim in under a second (measured on 2026-12-14: 0.73-0.84 s for a 5.6 s clip).
The browser engine stays as the fallback when no key is configured or the free quota
is spent.

What keeps the text honest (all of it local and free):

* ``prompt``: Whisper is told the table's vocabulary (Insight, Perception, d20, the
  party's names), which is the documented way to spell unfamiliar words correctly.
* Segment guard: each segment is judged on its own (``no_speech_prob``, ``avg_logprob``,
  ``compression_ratio``, known subtitle credits, an echo of the prompt), so a real
  sentence is never poisoned by a hallucinated "izlediğiniz için teşekkürler" glued on.
* Term repair: the English D&D words a Turkish ear writes phonetically ("insajt",
  "pörsepşın") are put back, and a glued "zaratmak" becomes "zar atmak".
"""

import os
import re
import threading
import time

import httpx

ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"
# Groq's own guide recommends large-v3 for error-sensitive multilingual speech (WER 10.3
# against 12 for the turbo distillation) and both answer a short clip in well under a
# second. The free plan meters each model separately (10 requests/min, 100/day,
# 1.8K audio-seconds/hour), so the turbo model is also the second lane when large-v3's
# quota is spent.
MODEL = "whisper-large-v3"
FALLBACK_MODEL = "whisper-large-v3-turbo"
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

# Whisper reads at most 224 prompt tokens and treats the text as "what was said just
# before", so it is written as natural table talk rather than a bare word list.
DEFAULT_TERMS = (
    "Insight",
    "Perception",
    "Investigation",
    "Stealth",
    "Athletics",
    "Acrobatics",
    "Persuasion",
    "Deception",
    "Intimidation",
    "Arcana",
    "Survival",
    "Medicine",
    "Sleight of Hand",
    "initiative",
    "advantage",
    "disadvantage",
    "d20",
    "DM",
    "Vaelthar",
)
# Tam cümle yazılmaz: 27 Aralık 2026'daki ilk gerçek oyunda Whisper "… ve Nesvar konuşuyor. Terimler: …"
# ipucunu oyuncunun sözüymüş gibi geri okudu.
PROMPT_BASE = "Vaelthar, Dungeons & Dragons, {}, {}, "
DEFAULT_SPEAKERS = ("Darius", "Selma")
MAX_PROMPT_CHARS = 420


class STTUnavailable(RuntimeError):
    """The clip could not be transcribed; the message is safe to show the table."""


class STTNoSpeech(STTUnavailable):
    """The clip carried no speech (silence, breath, room noise).

    Measured 2026-12-14: a 4 s digital-silence WAV comes back from Whisper as
    "Altyazı M.K." with `no_speech_prob` 0.000 — the model hallucinates a subtitle
    credit instead of reporting silence, so that field alone cannot guard the table.
    """


class STTQuota(STTUnavailable):
    """Every free lane is spent; the client should fall back to the browser engine."""


def fold(text: str) -> str:
    """Lowercase Turkish correctly and drop its diacritics, for matching only."""
    text = str(text or "").replace("İ", "i").replace("I", "ı")
    text = text.lower()
    for source, target in zip("ıçğöşü", "icgosu"):
        text = text.replace(source, target)
    text = re.sub(r"[^\w\s]", " ", text)
    return SPACE.sub(" ", text).strip()


# Whisper's silent-clip hallucinations, seen in Turkish on this account. A segment that
# is exactly one of these (folded) is dropped.
SILENCE_ARTIFACTS = {
    "altyazi m k",
    "altyazi mk",
    "altyazilar m k",
    "ceviri m k",
    "altyazi ekibi",
    "izlediginiz icin tesekkurler",
    "izlediginiz icin tesekkur ederim",
    "izlediginiz icin sagolun",
    "abone olun",
    "abone olmayi unutmayin",
    "kanala abone olun",
    "tesekkurler",
    "tesekkur ederim",
    "sagolun",
    "iyi seyirler",
    "gorusmek uzere",
    "hoscakalin",
    "muzik",
    "alkis",
    "sessizlik",
    "bir sonraki videoda gorusmek uzere",
    "videoyu begenmeyi unutmayin",
    "sesli betimleme",
}
# Anything this short that merely *contains* one of these is a video outro, not play talk.
ARTIFACT_PATTERNS = (
    re.compile(r"^(altyazi|ceviri|alt yazi)\b"),
    re.compile(r"izlediginiz icin"),
    re.compile(r"\babone ol"),
    re.compile(r"videoyu begen"),
    re.compile(r"bir sonraki video"),
    re.compile(r"\bm k\b$"),
)
ARTIFACT_MAX_WORDS = 8

# Whisper's own decoding guards (openai/whisper defaults are -1.0 / 2.4 / 0.6). The
# table is stricter on emptiness and looser on logprob: a quiet, accented sentence is
# real speech and must not be thrown away for a mediocre score.
NO_SPEECH_PROB = 0.6
NO_SPEECH_WITH_LOW_LOGPROB = (0.4, -0.9)  # (no_speech_prob >=, avg_logprob <)
MIN_AVG_LOGPROB = -1.6
MAX_COMPRESSION_RATIO = 2.4

# English D&D words as a Turkish ear writes them, plus the glued "zar atmak".
TERM_REPAIRS = {
    "insajt": "Insight",
    "insayt": "Insight",
    "insait": "Insight",
    "insight": "Insight",
    "insaytı": "Insight",
    "insajtı": "Insight",
    "persepsin": "Perception",
    "persepşın": "Perception",
    "porsepsin": "Perception",
    "pörsepşın": "Perception",
    "persepsiyon": "Perception",
    "pörsepsiyon": "Perception",
    "stelt": "Stealth",
    "stels": "Stealth",
    "stealt": "Stealth",
    "atletiks": "Athletics",
    "atletik": "Athletics",
    "atletics": "Athletics",
    "akrobatiks": "Acrobatics",
    "akrobatik": "Acrobatics",
    "investigeyşın": "Investigation",
    "envestigeyşın": "Investigation",
    "investigasyon": "Investigation",
    "persuejın": "Persuasion",
    "persueyjın": "Persuasion",
    "pörsuejın": "Persuasion",
    "intimideyşın": "Intimidation",
    "intimidasyon": "Intimidation",
    "dissepşın": "Deception",
    "desepşın": "Deception",
    "diseptiv": "Deception",
    "advantaj": "advantage",
    "edvantaj": "advantage",
    "ödvantaj": "advantage",
    "dezedvantaj": "disadvantage",
    "disedvantaj": "disadvantage",
    "inisiyetiv": "initiative",
    "inişiyetiv": "initiative",
    "dm'e": "DM'e",
    "dm'i": "DM'i",
    "dm'in": "DM'in",
}
TOKEN = re.compile(r"[\wçğıöşüÇĞİÖŞÜ]+(?:['’][\wçğıöşüÇĞİÖŞÜ]+)?", re.UNICODE)
GLUED_ROLL = re.compile(r"\bzarat(?=(?:mak|mayı|ayım|alım|ıyorum|iyorum|acağım|ıcam|ıyom|mam|ar|ıp)\b)", re.IGNORECASE)
D20_SPOKEN = re.compile(r"\b(?:d|di|dee|dii)\s*(?:yirmi|20)\b", re.IGNORECASE)
REPEAT_RUN = re.compile(r"\b([\wçğıöşü]+)(?:[\s,.]+\1\b){3,}", re.IGNORECASE)

_CLIENT = None
#: httpx varsayılanı boştaki bağlantıyı 5 sn sonra kapatır; masada iki söz arası bundan uzundur.
KEEP_WARM = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=120)


def http_client() -> httpx.Client:
    """One pooled client for the whole process.

    Measured 2026-12-14: a fresh client per clip paid the TLS handshake every time and
    pushed a 5.6 s clip to 3.0-5.7 s, while the same request on a warm connection
    answered in 0.7-0.9 s. Clips are sent one after another, so pooling is safe.
    """
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = httpx.Client(trust_env=False, follow_redirects=False, timeout=REQUEST_TIMEOUT, limits=KEEP_WARM)
    return _CLIENT


def api_key() -> str:
    return os.environ.get("GROQ_API_KEY", "").strip()


def available() -> bool:
    return bool(api_key())


def base_type(content_type: str) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def clean(text: str) -> str:
    return SPACE.sub(" ", str(text or "")).strip()


def models() -> tuple[str, ...]:
    """Lanes in the order they are tried; `VAELTHAR_STT_MODEL` pins the first one."""
    first = os.environ.get("VAELTHAR_STT_MODEL", "").strip() or MODEL
    return (first,) if first == FALLBACK_MODEL else (first, FALLBACK_MODEL)


# --- prompt ---------------------------------------------------------------------------


def vocabulary(extra_terms=()) -> list[str]:
    """Masanın sözlüğü: önce sahnedeki adlar, sonra oyun terimleri; tekrarsız."""
    env = [term.strip() for term in os.environ.get("VAELTHAR_STT_TERMS", "").split(",")]
    terms = {}
    for term in [*extra_terms, *env, *DEFAULT_TERMS]:
        term = clean(term)
        if term:
            terms.setdefault(term.casefold(), term)
    return list(terms.values())


def build_prompt(extra_terms=(), speakers=DEFAULT_SPEAKERS) -> str:
    """The vocabulary hint sent as Whisper's `prompt`, capped well under 224 tokens.

    ``speakers``: the two people this table talks to most; Whisper spells their names right."""
    text = PROMPT_BASE.format(*speakers)
    for term in vocabulary(extra_terms):
        piece = term + ", "
        if len(text) + len(piece) > MAX_PROMPT_CHARS:
            break
        text += piece
    return text.rstrip(", ") + "."


# --- guards ---------------------------------------------------------------------------


def is_silence_artifact(text: str) -> bool:
    key = fold(text)
    if not key:
        return False
    if key in SILENCE_ARTIFACTS:
        return True
    return len(key.split()) <= ARTIFACT_MAX_WORDS and any(pattern.search(key) for pattern in ARTIFACT_PATTERNS)


#: Eski ipucunun geri okunan kalıbı; model aynı cümleyi alışkanlıkla da uydurabiliyor.
PROMPT_TALK = re.compile(r"^(?:terimler\b.*|(?:\w+ ){1,2}ve \w+ konusuyor)$")
SENTENCE = re.compile(r"[^.!?…]+[.!?…]*")


def echoes_prompt(text: str, prompt: str) -> bool:
    """Whisper sometimes reads its own prompt back, whole or shuffled ("Terimler ve Nesvar konuşuyor")."""
    key, source = fold(text), fold(prompt)
    said = key.split()
    if PROMPT_TALK.match(key):
        return True
    # A list of three or more hint words with nothing else in it is the hint, not a sentence.
    return len(said) >= 3 and (key in source or set(said) <= set(source.split()))


def without_echo(text: str, prompt: str) -> str:
    """The piece with the sentences that only repeat the prompt taken out."""
    parts = SENTENCE.findall(text)
    kept = [part for part in parts if not echoes_prompt(part, prompt)]
    if len(kept) == len(parts):
        return text
    return clean(" ".join(clean(part) for part in kept))


def segment_is_garbage(segment: dict) -> bool:
    no_speech = segment.get("no_speech_prob")
    logprob = segment.get("avg_logprob")
    ratio = segment.get("compression_ratio")
    if isinstance(no_speech, (int, float)) and no_speech >= NO_SPEECH_PROB:
        return True
    if (
        isinstance(no_speech, (int, float))
        and isinstance(logprob, (int, float))
        and no_speech >= NO_SPEECH_WITH_LOW_LOGPROB[0]
        and logprob < NO_SPEECH_WITH_LOW_LOGPROB[1]
    ):
        return True
    if isinstance(logprob, (int, float)) and logprob < MIN_AVG_LOGPROB:
        return True
    return isinstance(ratio, (int, float)) and ratio > MAX_COMPRESSION_RATIO


def silent_segments(segments) -> bool:
    """True only when every segment says it is very likely not speech."""
    if not segments:
        return False
    probs = [segment.get("no_speech_prob") for segment in segments if isinstance(segment, dict)]
    probs = [prob for prob in probs if isinstance(prob, (int, float))]
    return bool(probs) and len(probs) == len(segments) and all(prob >= NO_SPEECH_PROB for prob in probs)


def trusted_text(text: str, segments, prompt: str = "") -> str:
    """The text with every untrustworthy segment removed; '' when nothing real is left."""
    pieces = []
    if segments and all(isinstance(segment, dict) for segment in segments):
        for segment in segments:
            piece = clean(segment.get("text", ""))
            if not piece or segment_is_garbage(segment) or is_silence_artifact(piece):
                continue
            piece = without_echo(piece, prompt) if prompt else piece
            if piece:
                pieces.append(piece)
    else:
        piece = clean(text)
        if piece and not is_silence_artifact(piece):
            piece = without_echo(piece, prompt) if prompt else piece
            pieces.append(piece)
    return clean(" ".join(pieces))


# --- repair ---------------------------------------------------------------------------


def repair_terms(text: str) -> str:
    """Put D&D words back where a Turkish ear wrote them phonetically."""

    def swap(match):
        word = match.group(0)
        key = word.lower().replace("’", "'")
        fixed = TERM_REPAIRS.get(key)
        if fixed is None and "'" in key:
            stem, _, suffix = key.partition("'")
            stem_fixed = TERM_REPAIRS.get(stem)
            fixed = f"{stem_fixed}'{suffix}" if stem_fixed else None
        if fixed is None:
            return word
        return (
            fixed[0].upper() + fixed[1:]
            if word[:1].isupper() and fixed[:1].islower() and " " not in fixed and fixed.lower() != fixed
            else fixed
        )

    text = TOKEN.sub(swap, text)
    text = GLUED_ROLL.sub("zar at", text)
    text = D20_SPOKEN.sub("d20", text)
    text = REPEAT_RUN.sub(lambda match: match.group(1), text)
    return clean(text)


# --- quota ----------------------------------------------------------------------------


class Lanes:
    """Remembers which free lane is cooling down, and how many clips went out today.

    Groq's free plan allows 10 requests/minute and 100/day per model (its rate-limits
    page, checked 2026-12-20). A 429 carries `Retry-After`; honouring it keeps the next
    sentence from queueing behind a request that is certain to fail.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.blocked: dict[str, float] = {}
        self.sent: dict[str, list[float]] = {}

    def ready(self, model: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self.lock:
            return self.blocked.get(model, 0.0) <= now

    def cool(self, model: str, seconds: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self.lock:
            self.blocked[model] = now + max(1.0, min(float(seconds), 86400.0))

    def count(self, model: str) -> None:
        with self.lock:
            stamps = self.sent.setdefault(model, [])
            stamps.append(time.time())
            del stamps[:-500]

    def usage(self) -> dict:
        now = time.time()
        with self.lock:
            return {
                model: {
                    "last_minute": sum(1 for stamp in stamps if now - stamp < 60),
                    "last_day": sum(1 for stamp in stamps if now - stamp < 86400),
                }
                for model, stamps in self.sent.items()
            }

    def reset(self) -> None:
        with self.lock:
            self.blocked.clear()
            self.sent.clear()


LANES = Lanes()


def retry_after(response) -> float:
    try:
        return float(response.headers.get("retry-after", ""))
    except (TypeError, ValueError):
        return 60.0


def transcribe(
    audio: bytes, content_type: str, *, timeout: float = REQUEST_TIMEOUT, extra_terms=(), speakers=DEFAULT_SPEAKERS
) -> str:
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
    prompt = build_prompt(extra_terms, speakers)
    failure: STTUnavailable | None = None
    spent = False
    for model in models():
        if not LANES.ready(model):
            spent = True
            continue
        try:
            return _transcribe_with(model, key, audio, kind, suffix, prompt, timeout)
        except STTQuota:
            spent = True
        except STTNoSpeech:
            raise
        except STTUnavailable as error:
            failure = error
            break
    if failure is not None:
        raise failure
    if spent:
        raise STTQuota("Ücretsiz konuşma tanıma kotası şimdilik dolu; tarayıcı tanımasına geçiliyor.")
    raise STTUnavailable("Konuşma servisi kullanılamıyor.")


def _transcribe_with(model: str, key: str, audio: bytes, kind: str, suffix: str, prompt: str, timeout: float) -> str:
    LANES.count(model)
    try:
        response = http_client().post(
            ENDPOINT,
            timeout=timeout,
            headers={"Authorization": f"Bearer {key}"},
            files={"file": (f"speech.{suffix}", audio, kind if kind != "application/octet-stream" else "audio/webm")},
            data={
                "model": model,
                "language": LANGUAGE,
                "response_format": "verbose_json",
                "temperature": "0",
                "prompt": prompt,
            },
        )
    except (httpx.HTTPError, OSError, TimeoutError) as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        raise STTUnavailable(
            f"Konuşma servisine ulaşılamadı ({'http %s' % status if status else type(error).__name__})."
        ) from error
    if response.status_code == 429:
        LANES.cool(model, retry_after(response))
        raise STTQuota("Ücretsiz konuşma tanıma kotası şimdilik dolu; tarayıcı tanımasına geçiliyor.")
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
    kept = trusted_text(text, segments, prompt)
    if not kept:
        raise STTNoSpeech("Ses geldi ama konuşma yok; bu kayıt masaya gönderilmedi.")
    return repair_terms(kept)[:400]
