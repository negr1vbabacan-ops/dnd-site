"""Not 23: "Burada neler oluyor?", "Niye buradayım?", "Sen kimsin?", "Ne yapmam gerekiyor?" açık cevap alır."""

import json

import gathering
import pytest
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from dm_turn import build_turn
from npc_profiles import load_profiles
from ollama_dm import make_dm, plain_questions, without_rule_talk
from openings import load_openings, person_name
from plot import plot_for
from test_gathering import Table as Hall
from test_journey import close_first
from test_story_after import Table

OPENINGS, BOOKS = load_openings(), gathering.load_gatherings()
HAPPENING, WHY, TODO = "Burada neler oluyor?", "Niye buradayım?", "Ne yapmam gerekiyor?"
#: Gerçek oyunda modelin verdiği iki cevap (39.png, 37.png).
RIDDLE = "Beklemek istemeyen kapıyı zorlar, kalan payına razı olur."
RULE = "Burada kimse ne yapılması gerektiğini söylemez, herkes kendi sırasını bekler."


def role(key, which):
    return OPENINGS[key][which], person_name(OPENINGS[key], OPENINGS[key][which])


def ask(table, line, reply, *, target=None, intent="question"):
    """(karar, modele giden istemler)."""
    sent = []

    def chat(payload):
        sent.append(payload["messages"])
        answer = {"narration": reply, "intent": intent, "target_id": target, "allow_attack": False}
        return {"message": {"content": json.dumps(answer, ensure_ascii=False)}}

    return make_dm("sahte", chat)(build_turn(table.store, table.scene, "onur", line)), sent


@pytest.fixture
def hall(tmp_path, monkeypatch):
    def start(key):
        monkeypatch.setenv("VAELTHAR_OPENING", key)
        table = Hall(tmp_path / "a.sqlite")
        table.open()
        return table

    return start


@pytest.mark.parametrize(
    ("line", "kinds"),
    [
        (HAPPENING, ["olay"]),
        ("Nesvar niye buradayım", ["neden"]),
        ("Neden geldik buraya?", ["neden"]),
        ("Burada ne işim var?", ["neden"]),
        ("Sen kimsin? Ne yapmalıyım?", ["kim", "yapilacak"]),
        ("Şimdi ne yapacağız?", ["yapilacak"]),
        ("Neden buradasın?", []),
        ("Kapıyı açmak için ne yapmalıyım?", []),
        ("Bununla ne yapayım?", []),
        ("Ne yapacağımı biliyorum.", []),
        ("Ne yapıyorsun?", []),
    ],
)
def test_duz_sorular_taninir(line, kinds):
    assert plain_questions(line) == kinds


@pytest.mark.parametrize("key", BOOKS)
def test_ozdeyis_sorunun_cevabinin_yerine_gecmez(hall, key):
    """Bekleyişte sorulan düz soru, model süslü söz söylese de tek çağrıda açık cevap alır."""
    table, (guard, name) = hall(key), role(key, "guard")
    status, aim = BOOKS[key]["status"], OPENINGS[key]["start"]["aim"]
    riddle = f'"{RIDDLE}" diyor {name}.'
    for line, fact in ((HAPPENING, status), (WHY, aim), (TODO, status)):
        reply = "Rüzgâr kemerin altında dolanıyor." if line == WHY else riddle  # masaya sorulan soruyu DM cevaplar
        decision, sent = ask(table, line, reply)
        assert decision.narration.startswith(fact) and len(sent) == 1, line
        named, sent = ask(table, f"{name}, {line}", riddle, target=guard, intent="npc_speech")
        assert fact in named.narration and RIDDLE in named.narration and len(sent) == 1, line


@pytest.mark.parametrize("key", OPENINGS)
def test_olay_surerken_cevap_iki_istegi_ve_karari_soyler(tmp_path, key):
    table = Table(tmp_path, key)
    plot = plot_for(table.scene)
    decision, sent = ask(table, TODO, "Gözler sana dönüyor.")
    wants = "" if key == "varnesk" else f" {plot['wants']}"  # Varnesk'te iki kişiden biri burada değil
    assert decision.narration == f"{plot['now']}{wants} Karar senin. Gözler sana dönüyor." and len(sent) == 1


@pytest.mark.parametrize("key", BOOKS)
def test_bilgi_ve_tek_acik_yonerge_modele_gider(hall, key):
    table, (guard, name) = hall(key), role(key, "guard")
    for line in (HAPPENING, WHY, TODO, "Sen kimsin?"):
        _, sent = ask(table, f"{name}, {line}", f'"{RIDDLE}" diyor {name}.', target=guard, intent="npc_speech")
        context = json.loads(sent[0][1]["content"])
        assert context["acik_cevap"] and list(context)[-1] == "reply_form"
        assert "İlk cümle cevabın kendisi" in context["reply_form"]
        # Süs isteyen ve az önce söyleneni yasaklayan notlar bu soruda gitmez.
        assert not {"style_scope", "variety_scope", "craft_scope", "answer_scope"} & set(context)
        assert "zaten söyledi, yinelemez" not in context["speaker_note"]
        kept = _groq_messages(sent[0])
        assert "acik_cevap" in kept[1]["content"] and sum(len(m["content"]) for m in kept) <= GROQ_PROMPT_CHARS
        for card in load_profiles().values():  # saklanan dert cevaba karışmaz
            assert not any(card.get("worry") and card["worry"] in fact for fact in context["acik_cevap"])


def test_acilistan_sonraki_yerde_de_niye_ve_ne_belli(tmp_path):
    table = close_first(tmp_path)
    chapter = build_turn(table.store, table.scene, "onur", WHY).stage.chapter
    decision, sent = ask(table, WHY, "Kimse başını kaldırmıyor.")
    assert chapter["place"] in decision.narration and "yolunuz buraya çıktı" in decision.narration
    assert len(sent) == 1


@pytest.mark.parametrize("key", sorted(set(OPENINGS) - {"varnesk"}))
def test_bilmeyen_kisiye_bilgi_verilmez(tmp_path, key):
    """İşçi içeride kim olduğunu bilmez: olay ona yazılmaz, bilmediğini ve kime sorulacağını söylemesi istenir."""
    table, (worker, name) = Table(tmp_path, key), role(key, "worker")
    reply = f'{name} omuz silkiyor. "Bilmiyorum, {role(key, "guard")[1]} bilir."'
    for line in (TODO, WHY):
        decision, sent = ask(table, f"{name}, {line}", reply, target=worker, intent="npc_speech")
        context = json.loads(sent[0][1]["content"])
        assert "acik_cevap" not in context and "kime sorulacağını adıyla" in context["reply_form"]
        assert decision.narration == reply and len(sent) == 1


def test_acik_cevap_uzatilmaz(hall):
    table, (orlim, _) = hall("yanan-rihtim"), role("yanan-rihtim", "companion")
    for line, reply in (
        (WHY, '"Geceyi Marhaal\'da geçireceksiniz, sabah yolunuza devam," diyor Orlim.'),
        (HAPPENING, '"Mezat var. Son sandığın yazısını okuyacak tercümanı bekliyoruz," diyor Orlim.'),
        ("Sen kimsin?", '"Kaptan Orlim! Sizi buraya gemimle getirdim," diyor Orlim.'),
    ):
        decision, sent = ask(table, f"Orlim, {line}", reply, target=orlim, intent="npc_speech")
        assert decision.narration == reply and len(sent) == 1


def test_yonergeyi_soyleyen_cumle_oyuncuya_ulasmaz(hall):
    table, (orlim, _) = hall("yanan-rihtim"), role("yanan-rihtim", "companion")
    said = f'"{RULE}" diyor Orlim.'
    decision, sent = ask(table, f"Orlim, {TODO}", said, target=orlim, intent="npc_speech")
    assert "söylemez" not in decision.narration and BOOKS["yanan-rihtim"]["status"] in decision.narration
    assert len(sent) == 1
    decision, sent = ask(table, "Bu mürekkep bizi silik. diyorum", said, intent="open")
    assert "söylemez" not in decision.narration and decision.narration and len(sent) == 1
    assert without_rule_talk(f'Orlim gülüyor. "{RULE} Tercüman gelsin, içki benden."') == (
        'Orlim gülüyor. "Tercüman gelsin, içki benden."'
    )
    for fine in ('"Ne yapacağımı sana söylemem," diyor korsan.', '"Ne yapacağını söyle," diyor Nesvar.'):
        assert without_rule_talk(fine) == fine


def test_model_iki_kez_bozulunca_soru_gecistirilmez(hall):
    table, (guard, _) = hall("yanan-rihtim"), role("yanan-rihtim", "guard")
    for line in (f"Nesvar, {WHY}", f"Nesvar, {TODO}", TODO):
        decision, sent = ask(table, line, "", target=guard, intent="npc_speech")
        assert BOOKS["yanan-rihtim"]["status"] in decision.narration or "Amacınız" in decision.narration
        assert len(sent) == 2


def test_istemde_soylenmez_yasagi_kalmadi(hall):
    _, sent = ask(hall("yanan-rihtim"), "Nesvar, listeye bakabilir miyim?", "Sis.")
    context = json.loads(sent[0][1]["content"])
    assert "karar oyuncunundur" in context["style_scope"] and "sen söyleme" not in context["style_scope"]
