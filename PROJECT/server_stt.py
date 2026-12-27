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

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher

import gemini_stt
import httpx

LOG = logging.getLogger("vaelthar.stt")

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
)
# Tam cümle yazılmaz: 27 Aralık 2026'daki ilk gerçek oyunda Whisper "… ve Nesvar konuşuyor. Terimler: …"
# ipucunu oyuncunun sözüymüş gibi geri okudu.
PROMPT_BASE = "Vaelthar, Dungeons & Dragons, DM, "
MAX_PROMPT_CHARS = 420


LOG = logging.getLogger("vaelthar.stt")
#: Oyuncuya görünen söz: hata kodu ekranda değil günlükte durur.
FAILED = "Sözün yazıya çevrilemedi. Yeniden söyle ya da yaz."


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

# 27 Aralık 2026 ölçümü (tools/stt_benchmark.py, whisper turbo, 28 klip): -0.25'in üstündeki 20 klipte sözün anlamı
# doğruydu; altındaki 8 kısa klipten 6'sı yanlıştı ("Kim o?" -> "Kimo?" -0.39). -0.45'in altı ancak sorularak geçer.
SURE_LOGPROB = -0.25
ASK_LOGPROB = -0.45
SAME_WORDS = 0.8  # iki yazımın "aynı söz" sayıldığı benzerlik
NEAR_WORDS = 0.6  # Gemini'nin yazdığı ötekilerden birine en az bu kadar benziyorsa sorulmadan geçer
#: Tek başına söylenince Whisper'ın hep düşük puan verdiği ama doğru yazdığı sözler.
PLAIN_ANSWERS = {"evet", "hayir", "tamam", "olur", "olmaz", "peki", "yok", "var", "bekle", "dur"}
SECOND_TIMEOUT = 5.0  # ikinci görüş için oyuncu en çok bu kadar bekler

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
#: "DM" iki harf olarak söylenince ("di em") Türkçe bir kelimeye benzer. 27 Aralık 2026: "Şu an neredeyiz DM?"
#: sözü "Şu an neredeyiz diyeyim." diye yazıldı. "diyem" Türkçede yoktur; "diyeyim" ise yalnız bir sorunun
#: ucunda ve söz birine aktarılmıyorken ("ona nerede diyeyim") "DM" sayılır.
DM_ALONE = re.compile(r"\b(?:di\s?em|diyem|dî\s?em)\b(?!\s+ki\b)", re.IGNORECASE)
DM_AFTER_QUESTION = re.compile(
    r"^(?=.*\b(?:nere\w*|kim\w*|nasıl\w*|kaç\w*|hangi\w*|neden|niye|niçin|ne zaman|ne var|ne oluyor|ne oldu|m[ıiuü]\w*)\b)"
    r"(?!.*\b(?:on[au]|onlara|sana|size|bun[au]|şuna|kime|\w+['’][ae]|\w+['’]y[ae]|ne)\s+(?:\w+\s+){0,3}diyeyim\b)"
    r"(?!.*\bnasıl\s+diyeyim\b)"  # "nasıl diyeyim" söz arayan birinin kalıbıdır
    r"(?P<asked>.+?)[\s,]+diyeyim(?P<end>[.?!…]*)$",
    re.IGNORECASE,
)
#: Whisper'ın hece yuttuğu, Türkçede olmayan yazımlar.
MISSPELT = ((re.compile(r"\b([Çç])allı(?=[kğ])"), r"\1alılı"),)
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
    return bool(api_key()) or gemini_stt.available()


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


def build_prompt(extra_terms=()) -> str:
    """The vocabulary hint sent as Whisper's `prompt`, capped well under 224 tokens.

    ``extra_terms``: the names this player can say right now; they come first."""
    text = PROMPT_BASE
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
    return trusted(text, segments, prompt)[0]


def trusted(text: str, segments, prompt: str = "") -> tuple[str, float]:
    """``trusted_text`` and how sure Whisper was of it: the worst ``avg_logprob`` among the kept segments."""
    pieces, worst = [], 0.0
    if segments and all(isinstance(segment, dict) for segment in segments):
        for segment in segments:
            piece = clean(segment.get("text", ""))
            if not piece or segment_is_garbage(segment) or is_silence_artifact(piece):
                continue
            piece = without_echo(piece, prompt) if prompt else piece
            if piece:
                pieces.append(piece)
                logprob = segment.get("avg_logprob")
                worst = min(worst, logprob) if isinstance(logprob, (int, float)) else worst
    else:
        piece = clean(text)
        if piece and not is_silence_artifact(piece):
            piece = without_echo(piece, prompt) if prompt else piece
            pieces.append(piece)
    return clean(" ".join(pieces)), worst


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
    text = DM_ALONE.sub("DM", text)
    text = SENTENCE.sub(lambda match: DM_AFTER_QUESTION.sub(r"\g<asked>, DM\g<end>", match.group(0)), text)
    for wrong, right in MISSPELT:
        text = wrong.sub(right, text)
    text = REPEAT_RUN.sub(lambda match: match.group(1), text)
    return clean(text)


def one_edit(one: str, other: str) -> bool:
    """True when the two words differ by one letter: changed, missing or extra."""
    if abs(len(one) - len(other)) > 1:
        return False
    if len(one) > len(other):
        one, other = other, one
    at = next((i for i, letter in enumerate(one) if letter != other[i]), len(one))
    return one[at + (len(one) == len(other)) :] == other[at + 1 :]


def repair_names(text: str, names) -> str:
    """Sahnedeki bir adın bir harf yanlış yazılmışı ("Nesfar'a") doğrusuna döner.

    Kısa adlara dokunulmaz (gerçek kelimeyle karışır). Cümlenin ilk kelimesi zaten büyük harfle başlar,
    bu yüzden orada ayrıca kesme işareti aranır."""
    known = {fold(part): part for name in names for part in str(name).split() if len(part) >= 5}

    def swap(match):
        stem, mark, suffix = re.match(r"([^'’]+)(['’]?)(.*)", match.group(0)).groups()
        first = not re.search(r"\w[^.!?…]*$", text[: match.start()])
        if not stem[:1].isupper():
            return match.group(0)
        if fold(stem) in known:
            return known[fold(stem)] + mark + suffix
        if first and not mark:
            return match.group(0)
        close = [name for key, name in known.items() if key[0] == fold(stem)[0] and one_edit(fold(stem), key)]
        return close[0] + mark + suffix if len(close) == 1 else match.group(0)

    return TOKEN.sub(swap, text)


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


@dataclass(frozen=True)
class Heard:
    """One recognised sentence. ``sure`` false: ask the player before it becomes a turn.

    ``options``: other readings of the same clip, best first. ``raw``: what each engine wrote before any
    name or term was repaired; only the session record reads it."""

    text: str
    sure: bool = True
    options: tuple[str, ...] = ()
    model: str = MODEL
    raw: dict[str, str] = field(default_factory=dict, compare=False)


def likeness(one: str, other: str) -> float:
    """0..1, iki yazımın ne kadar aynı söz olduğu; noktalama, büyük harf ve boşluk sayılmaz."""
    return SequenceMatcher(None, fold(one).replace(" ", ""), fold(other).replace(" ", "")).ratio()


def agree(one: str, other: str) -> bool:
    return bool(one and other) and likeness(one, other) >= SAME_WORDS


FROM_THERE = re.compile(r"(?:dan|den|tan|ten)$")
TO_THERE = re.compile(r"[ae]$")
NEGATED = re.compile(r"m[iu]yor")


def opposed(one: str, other: str) -> bool:
    """İki yazım birbirine benziyor ama anlamı ters: "tekneden"/"tekneye", "iniyorum"/"inmiyorum"."""
    left, right = fold(one).split(), fold(other).split()
    if bool(NEGATED.search(" ".join(left))) != bool(NEGATED.search(" ".join(right))):
        return True
    return any(
        a != b
        and a[:3] == b[:3]
        and (FROM_THERE.search(a) and TO_THERE.search(b) or TO_THERE.search(a) and FROM_THERE.search(b))
        for a, b in zip(left, right)
    )


def weigh(text: str, logprob: float, second: str = "", third: str = "", model: str = MODEL) -> Heard:
    """Whisper'ın emin olmadığı söz (``text``) için karar.

    ``second`` tarayıcının canlı yazısı, ``third`` Gemini'nin yazdığıdır; ikisi de boş olabilir. Ölçümde Gemini
    kısa sözlerin hepsini doğru yazdı, bu yüzden varsa onunki geçer; ötekilere hiç benzemiyorsa ya da
    anlamı ters düşüyorsa ("Tekneden iniyorum" -> "Tekneye biniyorum") oyuncuya sorulur."""
    if third:
        others = tuple(option for option in dict.fromkeys((text, second)) if option and fold(option) != fold(third))
        near = max(likeness(third, text), likeness(third, second))
        sure = near >= NEAR_WORDS and not any(
            opposed(third, option) for option in others if likeness(third, option) >= NEAR_WORDS
        )
        return Heard(third, sure, others, gemini_stt.MODEL)
    others = (second,) if second and fold(second) != fold(text) else ()
    sure = logprob >= ASK_LOGPROB or agree(text, second) or fold(text) in PLAIN_ANSWERS
    return Heard(text, sure, others, model)


def hear(audio: bytes, content_type: str, *, names=(), second: str = "", timeout: float = REQUEST_TIMEOUT) -> Heard:
    """The Turkish sentence in `audio` and whether it is safe to play it, or STTUnavailable.

    ``names``: what this player can call people and places now. ``second``: the browser's live caption."""
    kind = base_type(content_type)
    suffix = SUFFIXES.get(kind)
    if suffix is None:
        raise STTUnavailable("Bu tarayıcının ses kaydı okunamadı. Chrome kullan ya da yaz.")
    if len(audio) < MIN_AUDIO_BYTES:
        raise STTUnavailable("Ses çok kısa geldi. Cümleyi tekrar söyle.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise STTUnavailable("Sözün çok uzun oldu. İkiye bölerek söyle.")
    if not available():
        raise STTUnavailable("Mikrofon bu oyunda kapalı. Yazarak devam edebilirsin.")

    def polish(text):
        return repair_names(repair_terms(text), names)[:400]

    raw = {"browser": clean(second)}

    def result(found: Heard) -> Heard:
        return replace(found, raw={engine: said[:400] for engine, said in raw.items() if said})

    second = polish(raw["browser"])
    try:
        text, logprob, model = _whisper(audio, kind, suffix, build_prompt(names), timeout)
    except (STTNoSpeech, STTQuota, STTUnavailable) as failure:
        # Boş kayıt için ikinci motora gidilmez; servis düştüyse ya da kota bittiyse Gemini tek başına yazar.
        third = "" if isinstance(failure, STTNoSpeech) else _gemini(audio, kind, names, timeout)
        if not third:
            raise
        raw["gemini"] = third
        return result(Heard(polish(third), model=gemini_stt.MODEL))
    raw["whisper"] = text
    text = polish(text)
    if logprob >= SURE_LOGPROB or fold(text) == fold(second) or fold(text) in PLAIN_ANSWERS:
        return result(Heard(text, model=model))
    raw["gemini"] = _gemini(audio, kind, names, SECOND_TIMEOUT)
    return result(weigh(text, logprob, second, polish(raw["gemini"]), model))


def _gemini(audio: bytes, kind: str, names, timeout: float) -> str:
    """İkinci görüş; motor kapalıysa, kotası bittiyse ya da yanıt vermediyse ''."""
    if not gemini_stt.available() or not LANES.ready(gemini_stt.MODEL):
        return ""
    if LANES.usage().get(gemini_stt.MODEL, {}).get("last_minute", 0) >= gemini_stt.PER_MINUTE:
        return ""
    LANES.count(gemini_stt.MODEL)
    kind = "audio/webm" if kind == "application/octet-stream" else kind
    try:
        response = gemini_stt.request(http_client(), audio, kind, ["DM", *vocabulary(names)], timeout)
        if response.status_code == 429:
            LANES.cool(gemini_stt.MODEL, gemini_stt.wait_of(response.text))
        if response.status_code != 200:
            LOG.warning("gemini_stt_failed: http %s", response.status_code)
            return ""
        text = clean(gemini_stt.text_of(response.json()))
    except (httpx.HTTPError, OSError, TimeoutError, ValueError) as error:
        LOG.warning("gemini_stt_failed: %s", type(error).__name__)
        return ""
    return "" if is_silence_artifact(text) else text


def _whisper(audio: bytes, kind: str, suffix: str, prompt: str, timeout: float) -> tuple[str, float, str]:
    """(metin, güven, model): ücretsiz iki Whisper şeridinden ilk açık olanı."""
    key = api_key()
    if not key:
        raise STTUnavailable(FAILED)
    spent = False
    for model in models():
        if not LANES.ready(model):
            spent = True
            continue
        try:
            return *_transcribe_with(model, key, audio, kind, suffix, prompt, timeout), model
        except STTQuota:
            spent = True
    if spent:
        raise STTQuota("Son sözün alınamadı. Lütfen tekrar söyle.")
    raise STTUnavailable(FAILED)


def _transcribe_with(model: str, key: str, audio: bytes, kind: str, suffix: str, prompt: str, timeout: float):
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
        LOG.warning("stt_unreachable: %s", f"http {status}" if status else type(error).__name__)
        raise STTUnavailable(FAILED) from error
    if response.status_code == 429:
        LANES.cool(model, retry_after(response))
        raise STTQuota("Son sözün alınamadı. Lütfen tekrar söyle.")
    if response.status_code != 200:
        LOG.warning("stt_failed: http %s", response.status_code)
        raise STTUnavailable(FAILED)
    try:
        body = response.json()
        text = clean(body.get("text", ""))
        segments = body.get("segments") or []
    except (ValueError, AttributeError) as error:
        raise STTUnavailable(FAILED) from error
    if not text:
        raise STTNoSpeech("Söz duyulmadı, bir şey gönderilmedi.")
    if is_silence_artifact(text) or silent_segments(segments):
        raise STTNoSpeech("Ses geldi ama konuşma yok; bir şey gönderilmedi.")
    kept, logprob = trusted(text, segments, prompt)
    if not kept:
        raise STTNoSpeech("Ses geldi ama konuşma yok; bir şey gönderilmedi.")
    return kept, logprob
