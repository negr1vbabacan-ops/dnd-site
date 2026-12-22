"""Ücretsiz DM sağlayıcılarının hepsi susunca turu yerel anlatıcı sürdürür.

Zar, saldırı izni ve sahne sonucu yine sunucudadır; burada yalnız kısa, hazır bir cümle seçilir ve
masaya modelden gelmediği söylenir (``Decision.fallback``).
"""

from __future__ import annotations

from dataclasses import replace

from dm_turn import Decision, TurnContext, local_adventure_dm
from ollama_dm import npc_dodge
from openings import opening_for
from reflex import words
from vision import reply

#: İlk denemenin bundan uzun sürdüğü turda oyuncu bir kez daha bekletilmez.
MAX_FIRST_WAIT_SECONDS = 6.0
#: Zar penceresi açıkken okunan cümle: sonuç henüz belli değildir, sahne başka yere bakmaz.
WAITING_ROLL = "Bir an kimse kıpırdamıyor. Gerisi senin zarında."


def gives_up(error: Exception, waited: float, retried: bool) -> bool:
    """Yeniden denemenin oyuncuya yalnız bekleme kazandıracağı durum."""
    return retried or getattr(error, "lasting", False) or waited >= MAX_FIRST_WAIT_SECONDS


def fallback_decision(turn: TurnContext) -> Decision:
    if turn.pending_check:
        return Decision(WAITING_ROLL, fallback=True)
    dodge = reply(turn) or npc_dodge(turn, turn.entities())
    decision = Decision(dodge) if dodge else local_adventure_dm(turn)
    if turn.scene.scene_id == "alley" and not turn.combat:
        decision = replace(decision, narration=_unsaid(turn, decision.narration))
    return replace(decision, fallback=True)


def _unsaid(turn: TurnContext, line: str) -> str:
    """Aynı hazır cümle üst üste okunmasın; yalnız oyuncuya açık sahne cümleleri dolaşır."""
    opening = opening_for(turn.scene)
    ambient = [opening["idle"], opening["question"], opening["hint"], opening["results"]["wait"]]
    if line not in ambient or (turn.adventure and turn.adventure.ending):
        return line
    said = [words(text) for who, text in turn.recent_dialogue if who == "dm"]
    options = [line, *(option for option in ambient if option != line)]
    # Hiç okunmayan ilk cümle; hepsi okunduysa en eskide kalan.
    return min(
        options, key=lambda option: max((i + 1 for i, text in enumerate(said) if text == words(option)), default=0)
    )
