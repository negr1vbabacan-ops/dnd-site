"""NPC kartları: kademe, yalnız sahnedeki kişi, organik yükselme ve kart sızıntısı (NP01–NP17)."""

import json

import dm_audit
import pytest
from dm_turn import Decision, build_turn
from eval_adapter import check_player_text
from fastapi.testclient import TestClient
from npc_profiles import VOICE_KEYS, active_profiles, card_leaks, detect_shift, load_profiles
from ollama_dm import make_dm
from player_intent import resolve, scene_entities

from game_store import GameStore
from room_app import create_app, scene_for

SCENE = scene_for("alley")
WORKER, SELMA, DARIUS, BANDIT = "worker_mill", "guard_selma", "companion_darius", "opponent_bandit"


@pytest.fixture
def store(tmp_path):
    store = GameStore(tmp_path / "npc.sqlite", roll_d20=lambda: 17)
    create_app(store, {"onur": "lead", "guest": "side", "dm": "guide"}, adventure=True)
    return store


def shift_of(text):
    return detect_shift(text, resolve(text, scene_entities("alley", False)))


def test_her_kart_tam_ve_oyuncuya_acik_depoda_sirsiz():
    needed = {
        "tier",
        "goal",
        "voice",
        "rhythm",
        "habit",
        "worry",
        "knows",
        "misbelief",
        "cover",
        "tell",
        "warm",
        "cold",
    }
    cards = load_profiles()
    for npc, card in cards.items():
        assert needed <= set(card), npc
        assert card["tier"] in {"figuran", "tanidik", "onemli"}
        assert check_player_text(json.dumps(card, ensure_ascii=False)) == []
    for field in ("rhythm", "habit", "worry", "cover", "tell", "warm", "cold"):  # ses imzası kişiye özgü
        assert len({card[field] for card in cards.values()}) == len(cards)


def test_figuran_kartsiz_kalir_ve_yalniz_adiyla_gecer(store):
    turn = build_turn(store, SCENE, "onur", "Etrafa bakıyorum.")
    assert set(turn.npc_context["profiles"]) == {SELMA, DARIUS}
    assert turn.npc_context["figuranlar"] == ["Değirmen işçisi"]
    worker = load_profiles()[WORKER]
    assert worker["worry"] not in json.dumps(turn.npc_context, ensure_ascii=False)
    assert not VOICE_KEYS & set(active_profiles([SELMA])[SELMA])


def test_yalniz_muhatabin_karti_girer(store):
    turn = build_turn(store, SCENE, "onur", "Selma, kapağı açık tut.")
    assert set(turn.npc_context["profiles"]) == {SELMA}
    assert "figuranlar" not in turn.npc_context
    # Adı geçen kişi "npc_speech" sayılmasa da kart sırasında öne geçer.
    turn = build_turn(store, SCENE, "onur", "Haydutla pazarlık yapıyorum.")
    assert next(iter(turn.npc_context["profiles"])) == BANDIT


@pytest.mark.parametrize(
    "text,kind",
    [
        ("Değirmen işçisi, borcum olsun, bana ipini ver.", "borc"),
        ("İşçiye ekmeğimi veriyorum.", "iyilik"),
        ("Değirmen işçisi, sus yoksa seni öldürürüm.", "tehdit"),
        ("Değirmen işçisi, seni öldürürler mi?", None),
        ("Değirmen işçisi, haydudu öldürürüm.", None),
        ("İşçiye para versem ne olur?", None),
        ("İşçiye saldırıyorum.", None),
        ("Gruba diyorum ki işçiye söz veriyorum desek.", None),
        ("Su yükseliyor.", None),
    ],
)
def test_iz_yalniz_kesin_sozden_cikar(text, kind):
    assert shift_of(text) == kind


def test_iz_ayni_turda_karti_acar_ama_yanittan_once_kaydetmez(store):
    turn = build_turn(store, SCENE, "onur", "Değirmen işçisi, borcum olsun, bana ipini ver.")
    assert turn.npc_shift == (WORKER, "borc")
    assert turn.npc_context["profiles"][WORKER]["tier"] == "tanidik"
    assert turn.npc_context["relationship_events"][WORKER][0]["change"] == "trust"
    assert store.memory.npcs_with_history(SCENE, ("onur", "guest")) == set()


def test_yukselme_masaya_gecerli_ama_gizli_olay_sizmaz(store):
    memory = store.memory
    memory.npc_shift(SCENE, 1, WORKER, "onur", "tehdit", audience=("onur",))
    assert WORKER not in build_turn(store, SCENE, "guest", "Değirmen işçisi, gel.").npc_context["profiles"]
    memory.npc_shift(SCENE, 2, WORKER, "onur", "borc", audience=("onur", "guest"))
    context = build_turn(store, SCENE, "guest", "Değirmen işçisi, gel.").npc_context
    assert set(context["profiles"]) == {WORKER}
    assert context["relationship_events"] == {}  # kimin borçlu olduğu başka oyuncuya yazılmaz


def test_ayni_iz_yinelenmez_iyilik_gerilimi_onarir(store):
    both = ("onur", "guest")
    assert store.memory.npc_shift(SCENE, 1, WORKER, "onur", "tehdit", audience=both)
    assert store.memory.npc_shift(SCENE, 2, WORKER, "onur", "tehdit", audience=both) is None
    store.memory.npc_shift(SCENE, 3, WORKER, "onur", "iyilik", audience=both)
    assert store.memory.relationship_states(SCENE, "onur", both) == {WORKER: "repair"}


def play(tmp_path, lines, shift=None):
    seen = []

    def decide(turn):
        seen.append(turn)
        return Decision("Değirmen işçisi başını kaldırıyor.", npc_shift=shift)

    store = GameStore(tmp_path / "room.sqlite")
    app = create_app(store, {"onur": "lead", "guest": "side"}, decide=decide, adventure=True)
    with TestClient(app, base_url="http://localhost") as client:
        client.post("/api/join", json={"code": "lead"}).raise_for_status()
        for index, line in enumerate(lines):
            client.post("/api/scenes/alley/table", json={"text": line, "request_key": f"k{index}"}).raise_for_status()
        state = client.get("/api/state").text
    return seen, state


def test_masada_borc_figurani_kalici_tanidik_yapar(tmp_path):
    seen, state = play(tmp_path, ["Değirmen işçisi, borcum olsun, bana ipini ver.", "Değirmen işçisi, ip nerede?"])
    assert set(seen[1].npc_context["profiles"]) == {WORKER}
    assert seen[1].npc_context["relationship_events"][WORKER][0]["change"] == "trust"
    for secret in (load_profiles()[WORKER]["worry"], "misbelief", "figuran"):
        assert secret not in state


def test_model_onerisi_yalniz_figuranda_ve_kesin_sozde_gecerli(tmp_path):
    seen, _ = play(
        tmp_path,
        ["Değirmen işçisi, adın ne?", "İşçinin çuvalına bakıyorum.", "Değirmen işçisi, sakin ol."],
        shift="yanlis_anlama",
    )
    assert seen[1].extra_target and WORKER not in seen[1].npc_context["profiles"]
    assert WORKER in seen[2].npc_context["profiles"] and not seen[2].extra_target


def test_model_onerisi_tanidikta_yok_sayilir(tmp_path):
    seen, _ = play(tmp_path, ["Selma, sakin ol.", "Selma, dinle."], shift="tehdit")
    assert seen[1].npc_context["relationship_events"] == {}


def test_kart_cumlesi_aynen_okunursa_denetim_yakalar(store):
    turn = build_turn(store, SCENE, "onur", "Selma, derdin ne?")
    card = load_profiles()[SELMA]
    assert card_leaks(card["worry"], turn.npc_context["profiles"]) == ["worry"]
    assert "card_leak" in {issue.kind for issue in dm_audit.audit("Selma: " + card["misbelief"], turn)}
    assert dm_audit.audit('Selma halkaya asılır. "Takıldı yine. Yağ gelmedi."', turn) == []


def test_modele_giden_baglam_kademeye_gore_degisir(store):
    sent = []

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        reply = {
            "narration": 'Değirmen işçisi omuz silker. "Bilmem, ben burada bekliyorum."',
            "intent": sent[-1]["intent"],
            "target_id": sent[-1]["target_id"],
            "allow_attack": False,
            "npc_shift": "iyilik",
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    decide = make_dm("x", chat)
    decision = decide(build_turn(store, SCENE, "onur", "Değirmen işçisi, burada bekle."))
    assert decision.npc_shift == "iyilik"
    assert "npc_shift_scope" in sent[0] and sent[0]["npc_context"]["profiles"] == {}
    decide(build_turn(store, SCENE, "onur", "Değirmen işçisi, borcum olsun, burada bekle."))
    # Söz zaten kesin bir iz bıraktı: modele ayrıca sorulmaz.
    assert "npc_shift_scope" not in sent[1] and WORKER in sent[1]["npc_context"]["profiles"]


def test_canli_olcum_araci_sahneyi_bastan_sona_oynar():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "tools" / "npc_scene_eval.py"
    spec = importlib.util.spec_from_file_location("npc_scene_eval", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    seen = []

    def decide(turn):
        seen.append(set(turn.npc_context["profiles"]))
        return Decision("Sahne sürüyor.")

    rows = tool.play(decide)
    assert len(rows) == len(tool.LINES)
    asked, owed, after = 1, 4, 5  # işçiye soru, borç, sonraki soru
    assert WORKER not in seen[asked]
    assert WORKER in seen[owed] and WORKER in seen[after]


def test_muhatap_notu_yalniz_tanidik_muhatapta_gider(store):
    sent = []

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        name = {SELMA: "Selma", WORKER: "Değirmen işçisi", DARIUS: "Darius"}[sent[-1]["target_id"]]
        reply = {
            "narration": f'{name}: "Bilmem, bana sorma."',
            "intent": sent[-1]["intent"],
            "target_id": sent[-1]["target_id"],
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    decide = make_dm("x", chat)
    decide(build_turn(store, SCENE, "onur", "Darius, bu kapak nasıl çalışıyor?"))
    decide(build_turn(store, SCENE, "onur", "Değirmen işçisi, buradan kimler geçti?"))
    assert "kapağın nasıl çalıştığını bilmez" in sent[0]["speaker_note"]
    assert "sıradan biri" in sent[1]["speaker_note"]


def answering(*narrations):
    sent, queue = [], list(narrations)

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        reply = {
            "narration": queue.pop(0),
            "intent": sent[-1]["intent"],
            "target_id": sent[-1]["target_id"],
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    return make_dm("x", chat), sent


def test_soruya_sozsuz_jest_bir_kez_daha_sorulur(store):
    turn = build_turn(store, SCENE, "onur", "Selma, senin derdin ne?")
    decide, sent = answering("Selma yüzünü sana çevirir.", 'Selma: "Ne için soruyorsun?"')
    assert decide(turn).narration.startswith('"Ne için soruyorsun?"') and len(sent) == 2
    # NPC susmakta diretebilir: ikinci sözsüz yanıt kabul edilir, sonsuz döngü yok.
    decide, sent = answering("Selma yüzünü sana çevirir.", "Selma sırtını dönüyor, cevap vermiyor.")
    assert "cevap vermiyor" in decide(turn).narration and len(sent) == 2


def test_npcye_soruda_tirnakli_cevap_ilk_cagrida_istenir(store):
    decide, sent = answering('Selma: "Kapağı indireceğim."')
    decide(build_turn(store, SCENE, "onur", "Selma, planın ne?"))
    assert len(sent) == 1 and list(sent[0])[-1] == "reply_form"
    decide, sent = answering("Selma sana yer açıyor, kapağın önü boşalıyor.")
    decide(build_turn(store, SCENE, "onur", "Selma'ya doğru yürüyorum."))
    assert "reply_form" not in sent[0]


def test_sozlu_huy_ust_uste_istenmez(store):
    entry = store.post_table_message(SCENE, "onur", "h1", "Selma, dinle.")
    store.record_dm_decision(SCENE, "onur", entry["id"], 'Selma: "Ne için?"', None)
    decide, sent = answering('Selma: "Kapağı indireceğim."')
    decide(build_turn(store, SCENE, "onur", "Selma, planın ne?"))
    assert load_profiles()[SELMA]["habit"] not in sent[0]["speaker_note"]


def test_uslup_ornegi_sahnedeki_kisiyi_kopyalatmaz():
    from dm_style import STYLE_GUIDE

    assert "omzunun üstünden" not in STYLE_GUIDE


def test_sozsuz_yanit_tur_kaydinda_yedek_sayilmaz():
    from types import SimpleNamespace

    from dm_turn_log import _Turn

    recorder = SimpleNamespace(row={})
    _Turn.audit_event(recorder, {"stage": "silent", "kinds": ["npc_silent"]})
    assert recorder.row == {"npc_silent": True}
