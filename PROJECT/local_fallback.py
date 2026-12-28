"""Ücretsiz DM sağlayıcılarının hepsi susunca turu yerel anlatıcı sürdürür.

Zar, saldırı izni ve sahne sonucu yine sunucudadır; burada yalnız kısa, hazır bir cümle seçilir ve
masaya modelden gelmediği söylenir (``Decision.fallback``).
"""

from __future__ import annotations

from dataclasses import replace

from chapter_book import book_for
from combat_intent import NOT_NOW
from dm_turn import Decision, TurnContext, local_adventure_dm
from ollama_dm import npc_dodge
from openings import opening_for
from reflex import words
from turn_notes import rescue_step, stranded_for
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
    if move := _known_move(turn):
        return replace(move, fallback=True)
    dodge = reply(turn) or npc_dodge(turn, turn.entities())
    decision = Decision(dodge) if dodge else local_adventure_dm(turn)
    if turn.scene.scene_id == "alley" and not turn.combat:
        decision = replace(decision, narration=_unsaid(turn, decision.narration))
    return replace(decision, fallback=True)


def _known_move(turn: TurnContext) -> Decision | None:
    """Kendi sözüyle söylenen kurtarma hamlesi: "Halatı kayaya bağlıyorum" hazır hamlenin aynısıdır.

    Masayı yarıda bırakan çekilme buradan açılmaz; onun hazır cümlesi aynen söylenmelidir."""
    story, phrase = turn.adventure, words(turn.action)
    if turn.scene.scene_id != "alley" or not story or story.ending or turn.combat:
        return None
    if turn.intent.kind not in {"action", "open"} or turn.intent.attack or NOT_NOW.search(phrase):
        return None
    moves = opening_for(turn.scene)["moves"]
    if turn.action in moves:
        return None
    step = rescue_step(turn.action, story, stranded_for(turn.scene), body=False)
    if step is None:
        said = {word[:4] for word in phrase.split() if len(word) > 3}
        same = {
            move[0]: len(said & {word[:4] for word in words(line).split() if len(word) > 3})
            for line, move in moves.items()
            if move[0] not in {"withdraw", "extract"} and not getattr(story, move[0])
        }
        step = max(same, key=same.get, default=None)
        if step is None or same[step] < 2:
            return None
    _, risk, narration = next(move for move in moves.values() if move[0] == step)
    if step == "extract" and story.signal and story.secure:
        risk = "safe"
    return Decision(narration, adventure_move=(step, risk, False))


def _unsaid(turn: TurnContext, line: str) -> str:
    """Aynı hazır cümle üst üste okunmasın; yalnız oyuncuya açık sahne cümleleri dolaşır."""
    opening = opening_for(turn.scene)
    chapter = turn.stage.chapter
    if chapter:
        ambient = [chapter["idle"], *(f"Gözün bir şeye takılıyor: {hint}." for hint in chapter["hints"])]
    elif turn.hall:
        ambient = [*turn.hall["idle"], turn.hall["hint"]]
    elif turn.adventure and turn.adventure.ending:
        ahead = book_for(turn.scene)
        ambient = [opening["enemy_down"] if turn.target_fallen else opening["idle"]]
        if ahead:
            ambient = [f"Ortalık duruluyor. {ahead['place']} yolu önünde uzanıyor.", *ambient]
    else:
        ambient = [opening["idle"], opening["question"], opening["hint"], opening["results"]["wait"]]
    if line not in (*ambient, opening["enemy_down"], opening["idle"], opening["question"]):
        return line
    said = [words(text) for who, text in turn.recent_dialogue if who == "dm"]
    options = [line, *(option for option in ambient if option != line)]
    # Hiç okunmayan ilk cümle; hepsi okunduysa en eskide kalan.
    return min(
        options, key=lambda option: max((i + 1 for i, text in enumerate(said) if text == words(option)), default=0)
    )
