"""22.12 geri bildirimi: DM "anlamadım, tekrar söyle" demez, olanı hatırlar, hamleyi sahnede gösterir."""

import json

import dm_style
import ollama_dm
import pytest
from dm_turn import build_turn
from player_intent import meaningless, narration_oversteps, resolve, scene_entities
from test_plain_questions import play

from game_store import GameStore, Scene
from room_app import create_app, scene_for

SCENE = scene_for("alley")
EMPTY = {"narration": ""}
CLEAR = (
    "Çalıların arasından, iki yolun ortasından gidiyorum.",
    "Fenerimi söndürüp karanlıkta bekliyorum...",
    "Yok vazgeçtim, kapağın altına taş sıkıştırıyorum.",
    "Evet",
    "Tamam, hadi",
    "Dayı şu işe bi el atsak mı",
)


@pytest.mark.parametrize("line", CLEAR)
@pytest.mark.parametrize("scene_id", ["alley", "secret"])
def test_anlasilir_sozde_masa_hic_aciklama_istemez(line, scene_id):
    said = ()
    scene = Scene("vaelthar", "camp", "session", scene_id)
    for _ in range(6):  # model hiç toparlanmasa bile
        told = play(line, EMPTY, EMPTY, scene=scene, recent_dialogue=said)[0].narration
        assert told not in ollama_dm.CLARIFICATIONS and "?" not in told
        assert told != (said[-1][1] if said else None)
        said += (("onur", line), ("dm", told))


def test_model_iki_kez_sorarsa_soru_masaya_ulasmaz():
    ask = "Ne demek istediğini anlayamadım, tekrar söyler misin?"
    decision, seen = play(CLEAR[0], ask, ask, intent="action")
    assert len(seen) == 2 and "anlayamad" not in decision.narration and decision.narration
    mixed = f"Dallar kollarına takılıyor, toprak yumuşak. {ask}"
    assert play(CLEAR[0], ask, mixed, intent="action")[0].narration == "Dallar kollarına takılıyor, toprak yumuşak."
    npc = 'Selma kaşlarını çatıyor. "Ne dedin, anlamadım."'
    good = 'Selma kaşlarını çatıyor. "Su dizime geldi, sen ne anlatıyorsun?"'
    decision, seen = play("Selma, su ne durumda?", npc, good, intent="npc_speech", target="guard_selma")
    assert decision.narration == good and len(seen) == 2


def test_bos_soz_hala_sorulur():
    entities = scene_entities("alley", False)
    for line in ("Şey...", "hmm", "Yok yok, şunu demek istedim..."):
        assert meaningless(line, resolve(line, entities))
        assert play(line, EMPTY, EMPTY)[0].narration in ollama_dm.CLARIFICATIONS


def test_duyu_anlatimi_serbest_duygu_atfetmek_yasak():
    assert not narration_oversteps("Avucunda taşın soğuğunu hissediyorsun. Sağda bir iz fark ediyorsun.")
    assert narration_oversteps("İçinde büyük bir korku hissediyorsun.")
    assert narration_oversteps("Kendini yalnız hissediyorsun.")
    assert narration_oversteps("İpi çekiyorsun.")


def test_hamlede_acilis_npc_jesti_degil_hamlenin_kendisi():
    _, seen = play(CLEAR[0], "Dallar kollarına takılıyor.", intent="action")
    assert seen[0]["craft_scope"] in dm_style.ACTION_BEATS
    _, seen = play(
        "Selma, su ne durumda?", 'Selma: "Hâlâ yükseliyor, acele et."', intent="npc_speech", target="guard_selma"
    )
    assert seen[0]["craft_scope"] in dm_style.BEATS


def test_az_once_konusulan_kisi_hatirlamiyorum_demez():
    said = (("onur", "Selma, sana ip getireceğime söz veriyorum."), ("dm", 'Selma: "Getir de görelim."'))
    good = 'Selma elini uzatıyor. "İp dedin, hâlâ bekliyorum."'
    ask = "Selma, sana verdiğim sözü hatırlıyor musun?"
    decision, _ = play(ask, good, intent="npc_speech", target="guard_selma", recent_dialogue=said)
    assert decision.narration == good


def test_dm_uzun_oyunda_kesinlesen_olaylari_hatirlar(tmp_path):
    scene = SCENE
    store = GameStore(tmp_path / "room.sqlite")
    create_app(store, {"onur": "lead", "guest": "side"}, adventure=True)
    with store._transaction(write=True) as db:
        db.execute("UPDATE adventure_runs SET state=json_set(state,'$.open_route',json('true'))")
    for index in range(30):
        entry = store.post_table_message(scene, "onur", f"k{index}", f"Taşları sayıyorum, sıra {index}.")
        store.record_dm_decision(scene, "onur", entry["id"], f"{index}. taş yerinden oynuyor.", None)
    turn = build_turn(store, scene, "onur", "Ne yapmıştık biz?")
    opened = ollama_dm.opening_for(scene)["results"]["open_route"]
    assert opened in turn.happened and len(turn.recent_dialogue) == 20
    seen = []

    def chat(payload):
        seen.append(json.loads(payload["messages"][1]["content"]))
        reply = {"narration": "Yol açık duruyor.", "intent": "question", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply)}}

    ollama_dm.make_dm("fixture", chat)(turn)
    assert opened in seen[0]["olan_biten"]
