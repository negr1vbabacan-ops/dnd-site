"""Birlikte konuşan masa: hangi söz başkasının cevabına eklenir, DM'e nasıl anlatılır, "DM dur" nedir."""

import re

from npc_profiles import detect_shift
from reflex import words
from roll_intent import detect
from turkish_speech import MINE
from turn_notes import strolls
from v4_turn import match_order

#: Yalnız DM'i susturan söz (mikrofondaki eşi: room-mic.js `HUSH`); "DM, dur bir dakika, kapı nerede?" gibi devamı olan söz sayılmaz.
_CALL, _HUSH = r"(?:d ?m|dem|di ?em|deem)", r"(?:dur|sus|yeter|kes|bekle|sessiz ol|dursana|sussana)"
_STOP = re.compile(
    rf"(?:(?:hey|tamam|ya|bi|bir) )*(?:{_CALL} {_HUSH}|{_HUSH} {_CALL})(?: (?:artik|lutfen|bi|bir|dakika|saniye|{_HUSH}))*"
)
#: Zarsız küçük beden dili; hüküm istemez.
_GESTURE = re.compile(r"^(?:gul|gulums|salla|selaml|silk|kirp|esn|icim|susu)")

SCOPE = (
    "birlikte_soylenenler, player_action ile aynı anda öbür oyunculardan geldi. Hepsine tek cevapta, sözün sahibini "
    "karıştırmadan karşılık ver; kime cevap verdiğin karakter adından anlaşılsın. target_id, intent ve check_skill yalnız "
    "current_player içindir."
)


def stops_dm(text: str) -> bool:
    return bool(_STOP.fullmatch(words(text)))


def needs_own_turn(text: str, intent) -> bool:
    """Zar, saldırı, iz ya da para hükmü isteyebilecek söz başkasının cevabına eklenmez (K2)."""
    if intent.attack or detect(text) or detect_shift(text, intent) or match_order(text):
        return True
    if intent.kind != "action" or strolls(text):
        return False
    moves = [match.group() for match in MINE.finditer(words(text))]
    return not moves or not all(_GESTURE.match(move) for move in moves)


def notes(together) -> dict:
    """DM'e giden kayıt; yalnız gerçekten birlikte konuşulduysa vardır."""
    if not together:
        return {}
    said = [{"oyuncu": seat, "karakter": name, "soz": text} for seat, name, text in together]
    return {"birlikte_soylenenler": said, "birlikte_kapsami": SCOPE}
