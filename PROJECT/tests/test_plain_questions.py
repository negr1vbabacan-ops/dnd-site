"""22.12 oyun testindeki sözler: düz bir Türkçe söze sahne içinden cevap gelir, "anlamadım" değil."""

import json
from fractions import Fraction

import ollama_dm
import pytest
from d20_odds import AttackOdds
from dm_turn import TurnContext
from player_intent import scene_entities, unnamed_addressee
from reflex import words

from game_store import Scene

LOOK = "Etrafıma bakıyorum. Ne görüyorum?"
NEWS = "Yanımdaki bir adama soruyorum. Buralarda en son ne oldu?"
HELP = "Yanımdaki en yakın adama soruyorum ve diyorum ki bana yardım edersen ne istersin?"
KNOW = "Karakterim bu şeye hakkını neler biliyor?"
CITY = "Şu an hangi şehirdeyim? Karakterim bu şehir hakkında neler biliyor?"
PLAYTEST = (LOOK, NEWS, HELP, KNOW, CITY)


def play(action, *replies, spoken=True, intent="question", target=None, **extra):
    """(karar, modele giden bağlamlar). Yanıt metni ya da tam JSON sözlüğü verilebilir."""
    queue, seen = list(replies), []

    def chat(payload):
        seen.append(json.loads(payload["messages"][1]["content"]))
        raw = queue.pop(0)
        base = {"intent": intent, "target_id": target, "allow_attack": False}
        reply = {**base, "narration": raw} if isinstance(raw, str) else {**base, **raw}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    turn = TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", "alley"),
        action,
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        (),
        player="onur",
        spoken=spoken,
        **extra,
    )
    return ollama_dm.make_dm("fixture", chat)(turn), seen


@pytest.mark.parametrize("line", PLAYTEST)
@pytest.mark.parametrize("target", ["guard_selma", "companion_darius", None])
@pytest.mark.parametrize("intent", ["question", "npc_speech", "out_of_character"])
def test_npc_cevabi_ilk_cagrida_kabul_edilir(line, target, intent):
    text = 'Selma başıyla dereyi gösteriyor. "Su dünden beri yükseliyor."'
    if intent == "out_of_character" and target:
        target = None
    decision, seen = play(line, text, intent=intent, target=target)
    assert decision.narration == text and len(seen) == 1
    assert not decision.allow_attack and decision.adventure_move is None


def test_oyuncunun_kendi_eylemini_yinelemek_ret_sebebi_degil():
    text = "Etrafına bakıyorsun: kapak titriyor, Selma tüm ağırlığıyla ona yaslanmış."
    decision, seen = play(LOOK, text)
    assert decision.narration == text and len(seen) == 1
    # Söylemediği eylem hâlâ yazılamaz.
    decision, seen = play(LOOK, "Çanın ipini çekiyorsun.", "Çanın ipini çekiyorsun.")
    assert len(seen) == 2 and "çekiyorsun" not in decision.narration


def test_ikinci_yanitin_gecerli_basi_kurtarilir():
    bad = "Çanın ipini çekiyorsun."
    decision, _ = play(LOOK, bad, "Kapağın altından su sızıyor. Çanın ipini çekiyorsun. Ses vadiye yayılıyor.")
    assert decision.narration == "Kapağın altından su sızıyor."


@pytest.mark.parametrize("line", PLAYTEST)
def test_model_iki_kez_bozulsa_da_soruya_sahneden_cevap_gelir(line):
    decision, _ = play(line, {"narration": ""}, {"narration": ""})
    assert "Selma" in decision.narration and decision.narration not in ollama_dm.CLARIFICATIONS
    fallen, _ = play(line, {"narration": ""}, {"narration": ""}, fallen_npcs=("guard_selma",))
    assert "Selma" not in fallen.narration


def test_adsiz_kisi_baglami_ve_sozlu_cevap():
    _, seen = play(
        NEWS, "Islak pelerinli bir adam omuz silkiyor.", 'Islak pelerinli bir adam mırıldanıyor. "Su bastı."'
    )
    assert len(seen) == 2  # yalnız jest yetmez
    assert "unnamed_addressee_scope" in seen[0] and "reply_form" in seen[0]
    _, seen = play(LOOK, "Kapağın altından su sızıyor.")
    assert "unnamed_addressee_scope" not in seen[0]


def test_yer_sorusu_kanon_kaydiyla_cevaplanir():
    for line in (CITY, KNOW):
        _, seen = play(line, "Karanlık Geçit'tesin; Korvath yarım gün ötede.")
        names = [fact["ad"] for fact in seen[0]["bulunulan_yer"]]
        assert names[0] == "Karanlık Geçit" and {"Korvath", "Veradan"} <= set(names)
    _, seen = play("Fenerimi söndürüyorum.", "Karanlık çöküyor, su sesi büyüyor.", intent="action")
    assert "bulunulan_yer" not in seen[0]


def test_sizinti_ve_dusmus_npc_hala_reddedilir():
    for leaked in ("Pell rıhtımda bekliyor.", "Vael-Keth gölgesi geçide düşüyor."):
        decision, _ = play(NEWS, leaked, leaked)
        assert decision.narration != leaked and "pell" not in words(decision.narration)
    spoke = 'Selma başını kaldırıyor. "Buradayım."'
    decision, _ = play(LOOK, spoke, spoke, target="guard_selma", fallen_npcs=("guard_selma",))
    assert decision.narration != spoke


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (NEWS, True),
        (HELP, True),
        ("Oradakilere sesleniyorum: burada ne oldu?", True),
        ("Şu yaşlı kadına selam veriyorum.", True),
        ("Selma'ya yanındaki adamı soruyorum.", False),
        ("Adama saldırıyorum.", False),
        ("masa dışı, birine soruyorum", False),
        ("Kapıya yaslanıyorum.", False),
    ],
)
def test_adsiz_muhatap(line, expected):
    assert unnamed_addressee(line, scene_entities("alley", False)) is expected
