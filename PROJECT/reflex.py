"""Small Turkish intent recognizer for the local combat rehearsal."""

import re
import unicodedata
from functools import lru_cache

CLEAR_ATTACK = {"saldiriyorum", "hedefe saldiriyorum", "vuruyorum", "hedefe vuruyorum"}
SHORT_ANSWERS = {"evet", "tamam", "peki"}
QUIET = SHORT_ANSWERS | {"", "hmm", "hi", "oksuruk", "kahkaha", "saldiralim mi", "vuralim mi"}
# Konuşma tanıyıcıların sessizlikte uydurduğu bilinen cümleler (Whisper tarzı "izlediğiniz için
# teşekkürler", "altyazı M.K."). Oyuncunun sözü sayılmaz; masaya hiç gönderilmez.
HALLUCINATION = re.compile(
    r"\b(?:izledi\w* icin tesekkur\w*|izlediginiz icin\w*|abone ol\w*|kanala abone\w*|"
    r"altyazi\w*(?: m k)?|amara org|iyi seyirler|bir sonraki videoda\w*|videoyu begen\w*|"
    r"thanks for watching|subtitles by)\b"
)
CANCEL = re.compile(r"\b(?:vazgectim|iptal|bekle|saldirmiyorum|vurmuyorum|geri cekiliyorum)\b")


#: Uzun oyunda her turda bütün eski satırlar okunur; aynı satır yeniden çözülmez.
@lru_cache(maxsize=32768)
def words(text: str) -> str:
    turkish_lower = text.translate(str.maketrans({"I": "ı", "İ": "i"})).lower()
    transliterated = unicodedata.normalize("NFKD", turkish_lower.replace("ı", "i"))
    plain = "".join(char for char in transliterated if not unicodedata.combining(char))
    return " ".join(re.findall(r"\w+", plain))


def is_hallucination(text: str) -> bool:
    """True when the whole utterance is a known recognizer artifact, not player speech."""
    plain = words(text)
    return bool(plain) and len(plain.split()) <= 8 and bool(HALLUCINATION.search(plain))


def classify(text: str, alternatives: list[str], *, in_character: bool, final: bool) -> str:
    if not in_character:
        return "ignored"
    if not final or text.rstrip().endswith(("...", "…")):
        return "listening"
    primary = words(text)
    if primary in QUIET or re.fullmatch(r"(?:ha|he){2,}", primary):
        return "ignored"
    if CANCEL.search(primary):
        return "cancelled"

    candidate = [words(option) for option in alternatives]
    if primary in CLEAR_ATTACK and "?" not in text and all(option == primary for option in candidate):
        return "attack"
    if re.search(r"\b(?:saldir\w*|vur\w*)\b", primary) or any(option in CLEAR_ATTACK for option in candidate):
        return "confirm"
    return "ignored"
