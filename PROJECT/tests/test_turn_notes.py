"""22.12 gerçek model oyununda çıkan kusurlar: kilise cevabı, papağan NPC, suskun yolcu, tıkanan kurtarma, alışveriş."""

import json
from types import SimpleNamespace

import pytest
from adventure import StoryState
from dm_turn import build_turn
from fastapi.testclient import TestClient
from npc_profiles import load_profiles
from ollama_dm import make_dm, world_facts
from player_intent import resolve, scene_entities
from test_goods import Table
from test_plain_questions import play
from turn_notes import calls_stranded, drop_worn, load_stranded, rescue_step, worn_quote

from game_store import GameStore
from room_app import create_app, scene_for

TRAVELER = load_stranded()["karanlik-gecit"]
PARROT = 'Selma başını sallar. "Halka sağlam. Sen suya bak."'


@pytest.mark.parametrize(
    "line",
    [
        "Dedeni boşver dayı, ip var mı yok mu? Beş altın, son teklifim.",
        "Şu arabanın dingilini söküp kapağın altına takoz yapsak, açık kalır mı?",
        "Burada tuz var mı?",
        "Bu yol nereye gider?",
    ],
)
def test_ordinary_words_are_not_lore_questions(line):
    assert world_facts(line) == []


@pytest.mark.parametrize(
    "line, name",
    [
        ("Altın Taç Kilisesi ne öğretiyor?", "Altın Taç Kilisesi"),
        ("Bu kilise neye inanır?", "Altın Taç Kilisesi"),
        ("Tuz Ortaklığı kim?", "Tuz Ortaklığı"),
        ("Severin kimdir?", "Severin Vask"),
        ("Korvath nasıl bir yer?", "Korvath"),
    ],
)
def test_named_lore_is_still_found(line, name):
    assert name in [fact["ad"] for fact in world_facts(line)]


def test_a_repeated_line_is_asked_again_then_trimmed():
    past = (("onur", "Selma, ne yapıyorsun?"), ("dm", PARROT))
    fresh = 'Selma dişlerini sıkıyor. "Adamı yere serdin. Şimdi kim taşıyacak onu?"'
    ask = "Selma, az önce olanları gördün mü?"
    decision, seen = play(ask, PARROT, fresh, intent="npc_speech", target="guard_selma", recent_dialogue=past)
    assert decision.narration == fresh and len(seen) == 2
    half = 'Selma kaşını kaldırıyor. "Gördüm. Halka sağlam. Sen suya bak."'
    decision, _ = play(ask, PARROT, half, intent="npc_speech", target="guard_selma", recent_dialogue=past)
    assert decision.narration == 'Selma kaşını kaldırıyor. "Gördüm."'


def test_worn_quote_ignores_prose_and_short_words():
    history = [("dm", PARROT), ("onur", '"Kapağı ben tutarım, sen git."')]
    assert worn_quote('Selma başını sallar. "Hayır."', history) is None
    assert worn_quote('"Kapağı ben tutarım, sen git."', history) is None
    assert drop_worn(PARROT, history) == PARROT  # geriye söz kalmıyorsa cevap susturulmaz


def test_the_cover_story_is_given_only_when_probed(tmp_path):
    seen = []

    def chat(payload):
        seen.append(json.loads(payload["messages"][1]["content"]))
        reply = {"narration": 'Selma omuz silkiyor. "Nöbet benim."', "intent": "npc_speech"}
        reply |= {"target_id": "guard_selma", "allow_attack": False}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    store = GameStore(tmp_path / "g.sqlite")
    create_app(store, {"onur": "a", "guest": "b"}, adventure=True)
    cover = load_profiles()["guard_selma"]["cover"]
    for number, (line, told) in enumerate(
        [("Selma, burada kaç yıldır çalışıyorsun?", False), ("Selma, bana yalan söylüyorsun, derdin ne?", True)]
    ):
        entry = store.post_table_message(scene_for("alley"), "onur", f"m{number}", line)
        make_dm("x", chat)(build_turn(store, scene_for("alley"), "onur", line, current_message_id=entry["id"]))
        assert (cover in json.dumps(seen[-1], ensure_ascii=False)) is told


@pytest.mark.parametrize(
    "line, addressed, expected",
    [
        ("İçerideki yolcuya bağırıyorum: Dayan, geliyoruz! Yaralı mısın?", False, True),
        ("Yolcuya sesleniyorum: Abi adın ne?", False, True),
        ("Selma, yolcu kim?", True, False),
        ("Yolcuyu yukarı çekiyorum.", False, False),
    ],
)
def test_who_is_talking_to_the_stranded_person(line, addressed, expected):
    assert calls_stranded(line, TRAVELER, addressed=addressed) is expected


def test_the_stranded_person_answers_in_words():
    voice = 'Aşağıdan bir ses yükseliyor. "Edda! Bileğim döndü ama basabiliyorum!"'
    decision, seen = play(
        "Yolcuya sesleniyorum: Adın ne, yaralı mısın?",
        "Fenerin ışığı suyun üstünde titriyor.",
        voice,
        adventure=StoryState(),
    )
    assert decision.narration == voice and len(seen) == 2
    assert TRAVELER["name"] in seen[0]["mahsur_kisi"]


def test_the_stranded_person_may_say_their_own_name():
    from dm_turn import Scene

    voice = 'Genç adam başını kaldırıyor. "Adım Sverre! Buz her dönüşte kırılıyor!"'
    decision, seen = play(
        "Haberciye bağırıyorum: Dayan! Adın ne?",
        voice,
        adventure=StoryState(),
        scene=Scene("vaelthar", "camp", "buz-iskelesi", "alley"),
    )
    assert decision.narration == voice and len(seen) == 1


def test_a_short_order_is_not_heard_twice():
    past = (("dm", 'Selma başını çevirmiyor. "Seslenmek suyu durdurmuyor, kapağı tut."'),)
    reply = 'Selma başını eğiyor. "Üç saattir buradayım. Kapağı tut."'
    ask = "Selma, ne zamandır buradasın?"
    decision, seen = play(ask, reply, intent="npc_speech", target="guard_selma", recent_dialogue=past)
    assert decision.narration == 'Selma başını eğiyor. "Üç saattir buradayım."' and len(seen) == 1


def test_every_opening_has_a_complete_stranded_person():
    for person in load_stranded().values():
        assert set(person) == {"who", "stems", "name", "look", "voice", "knows", "worry"}
        assert all(person.values())


@pytest.mark.parametrize(
    "line, open_route, step",
    [
        ("İpe asılıp yolcuyu kolundan yakalıyorum!", False, "open_route"),
        ("İpe asılıp yolcuyu kolundan yakalıyorum!", True, "extract"),
        ("Çıkıntıya basıp ipi bağlıyorum.", False, "open_route"),
        ("Haydutun omzuna dokunuyorum.", False, None),
    ],
)
def test_rescue_move_reaches_the_adventure(line, open_route, step):
    assert rescue_step(line, StoryState(open_route=open_route), TRAVELER) == step


def test_a_rescue_without_a_route_opens_the_route():
    reply = {"narration": "Halat gerilip taşa sürtünüyor.", "intent": "action", "check_skill": "athletics"}
    decision, _ = play("Yolcuyu kolundan tutup çekiyorum!", reply, adventure=StoryState())
    assert decision.adventure_move == ("open_route", "risky", False) and decision.check is None
    reply |= {"check_skill": "none", "adventure_move": "extract", "adventure_risk": "safe"}
    decision, _ = play("Yolcuyu kolundan tutup çekiyorum!", reply, adventure=StoryState())
    assert decision.adventure_move[0] == "open_route"


def test_striking_the_fallen_bandit_gets_an_answer():
    text = "Selma kolunu uzatıp önüne geçiyor; yerdeki haydut kıpırdamıyor."
    reply = {"narration": text, "intent": "action", "target_id": "opponent_bandit", "allow_attack": True}
    decision, seen = play("Bir daha vuruyorum!", reply, fallen_npcs=("opponent_bandit",))
    assert decision.narration == text and len(seen) == 1 and not decision.allow_attack
    assert seen[0]["yerde_yatanlar"] == ["Haydut"]


def test_who_is_here_names_the_people():
    decision, seen = play("Burada kimler var?", "Kimse görünmüyor, yalnız su sesi var.")
    assert len(seen) == 1 and {person["kim"] for person in seen[0]["gorunen_kisiler"]} >= {"Selma", "Darius"}
    assert "Selma" in decision.narration and "Baldomar" in decision.narration


@pytest.mark.parametrize("line", ["Baldomar! Bana ip sat.", "Baldomar, gel buraya.", "Muhterem Baldomar, gel."])
def test_calling_someone_by_name_is_speech(line):
    assert resolve(line, scene_entities("alley", False)).kind == "npc_speech"


def test_the_seller_shows_a_ware_with_its_price_and_it_can_be_bought(tmp_path):
    table = Table(tmp_path)
    table.say("Baldomar, elinde ne var, bana en iyi malını göster.")
    assert "kutu" in table.last() and "mark" in table.last()
    assert "artık sende" in table.say("Tamam, alıyorum.")["roll_note"]
    assert len(table.names()) == 1
    table.say("Baldomar, başka ne var?")
    assert "kav kutusu" not in table.last()


def test_a_new_physical_attempt_gets_a_new_roll_and_no_system_line(tmp_path):
    def chat(_):
        reply = {"narration": "Taş yerinden oynuyor, toz dökülüyor.", "intent": "action", "target_id": None}
        reply |= {"allow_attack": False, "check_skill": "athletics", "check_difficulty": "medium"}
        chat.count = getattr(chat, "count", 0) + 1
        reply["narration"] = ("Taş ağır ağır yana kayıyor.", "Toz yüzüne dökülüyor.", "Kemer çatırdıyor.")[
            chat.count % 3
        ]
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    store = GameStore(tmp_path / "g.sqlite", roll_d20=lambda: 2)
    client = TestClient(
        create_app(store, {"onur": "a", "guest": "b"}, decide=make_dm("x", chat), adventure=True),
        base_url="http://localhost",
    )
    client.post("/api/join", json={"code": "a"}).raise_for_status()
    for number, line in enumerate(["Taş bloğu omuzluyorum.", "Bu kez sırtımı dayayıp itiyorum."]):
        said = client.post("/api/scenes/alley/table", json={"request_key": f"m{number}", "text": line}).json()
        assert "roll_note" not in said
        client.post("/api/scenes/alley/rules/check", json={"request_key": f"r{number}"}).raise_for_status()
    texts = [m["text"] for m in client.get("/api/state").json()["scenes"][0]["messages"]]
    assert not any("kontrolü" in text for text in texts)


def test_live_play_tool_plays_a_whole_table(tmp_path, monkeypatch):
    import sys
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "tools"))
    sys.modules.pop("live_play", None)
    import live_play

    def chat(_):
        reply = {"narration": 'Selma başını kaldırıyor. "Dere yükseliyor."', "intent": "npc_speech"}
        reply |= {"target_id": "guard_selma", "allow_attack": False}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    lines = SimpleNamespace(out=[])
    table = live_play.Table(tmp_path / "oyun", chat, "x", out=lines.out.append, sleep=lambda _: None)
    table.start()
    table = live_play.Table(tmp_path / "oyun", chat, "x", out=lines.out.append, sleep=lambda _: None)  # sürer
    live_play.play_script(table, ["# yorum", "Selma, neredeyiz?"])
    assert any("Dere yükseliyor" in line for line in lines.out)
    assert (tmp_path / "oyun" / "oyun.jsonl").read_text(encoding="utf-8").count("\n") == 1


def test_another_opening_shows_its_own_people(tmp_path, monkeypatch):
    from openings import load_openings

    assert set(load_stranded()) == set(load_openings())
    monkeypatch.syspath_prepend(str(__import__("pathlib").Path(__file__).resolve().parents[2] / "tools"))
    monkeypatch.setenv("VAELTHAR_OPENING", "buz-iskelesi")
    monkeypatch.setenv("VAELTHAR_GATHERING", "off")
    import live_play

    seen = []

    def chat(payload):
        seen.append(json.loads(payload["messages"][1]["content"]))
        reply = {"narration": "Buz çatırdıyor.", "intent": "question", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    out = []
    table = live_play.Table(tmp_path / "oyun", chat, "x", out=out.append, sleep=lambda _: None)
    table.start()
    live_play.play_script(table, ["Burada kimler var?", "Haberciye sesleniyorum: Adın ne?"])
    assert {"Ingrun", "Halvard", "Baldomar"} <= {person["kim"] for person in seen[0]["gorunen_kisiler"]}
    assert any("Ingrun" in line and "Baldomar" in line for line in out), out
    assert "Sverre" in seen[-1]["mahsur_kisi"]


def test_pulling_again_goes_on_with_the_rescue():
    import roll_intent

    line = "Bir daha deniyorum, bütün gücümle çekiyorum."
    assert roll_intent.detect(line) is None  # "çekiyorum" sezgi (Insight) sanılıyordu
    past = (("onur", "Yolcuya ip atıp onu kendime çekiyorum!"), ("dm", "Halat geriliyor."))
    reply = {"narration": "Halat avucunu yakarak kayıyor.", "intent": "action"}
    decision, _ = play(line, reply, adventure=StoryState(open_route=True), recent_dialogue=past)
    assert decision.adventure_move == ("extract", "risky", False)
    decision, _ = play(line, reply, adventure=StoryState(open_route=True))
    assert decision.adventure_move is None  # öncesinde kurtarma yoksa tahmin edilmez


def test_striking_the_fallen_never_talks_about_someone_else():
    reply = {"narration": "Kemerin altındaki iri ork taştaki nemi inceliyor.", "intent": "action"}
    decision, _ = play("Bir daha vuruyorum!", reply, fallen_npcs=("opponent_bandit",))
    assert "haydut" in decision.narration and "ork" not in decision.narration.split()


def test_an_old_line_is_still_remembered():
    decision, seen = play(
        "Selma, ne düşünüyorsun?",
        'Selma omuz silkiyor. "Kırk ev, iki saattir nöbetteyim. Beğenmedim bunu."',
        'Selma omuz silkiyor. "Kırk ev, iki saattir nöbetteyim. Beğenmedim bunu."',
        intent="npc_speech",
        target="guard_selma",
        heard=('Selma: "Üç basamak su, kırk ev, iki saattir nöbetteyim."',),
    )
    assert decision.narration == 'Selma omuz silkiyor. "Beğenmedim bunu."' and len(seen) == 2


def test_a_pull_is_not_counted_as_tying_a_rope():
    reply = {
        "narration": "Halat avucunu yakarak kayıyor.",
        "intent": "action",
        "adventure_move": "secure",
        "adventure_risk": "risky",
    }
    decision, _ = play("Yolcuyu bütün gücümle çekiyorum!", reply, adventure=StoryState(open_route=True))
    assert decision.adventure_move == ("extract", "risky", False)
    decision, _ = play("İpi demire bağlıyorum.", reply, adventure=StoryState(open_route=True))
    assert decision.adventure_move == ("secure", "risky", False)


def test_the_rescue_is_told_and_the_table_goes_on(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(__import__("pathlib").Path(__file__).resolve().parents[2] / "tools"))
    monkeypatch.setenv("VAELTHAR_OPENING", "karanlik-gecit")
    monkeypatch.setenv("VAELTHAR_GATHERING", "off")
    import live_play

    import room_app

    real = room_app.GameStore if hasattr(room_app, "GameStore") else GameStore
    monkeypatch.setattr("game_store.GameStore", lambda path: real(path, roll_d20=lambda: 18))
    seen = []

    def chat(payload):
        context = json.loads(payload["messages"][1]["content"])
        seen.append(context)
        line = {
            0: "Halat avucunu yakarak kayıyor.",
            1: "Taşlar yana devriliyor; önünde dar bir çıkıntı beliriyor.",
            2: "Genç kadının bileği avucuna oturuyor.",
            3: 'Genç kadın taşa yığılıp öksürüyor. "Geldiniz... Gerçekten geldiniz." Darius heybesini sudan kapıyor.',
            4: "Omzunun altına girdiğin kadın dişlerini sıkıp doğruluyor.",
        }.get(len(seen) - 1, "Demir halka taşa vuruyor.")
        reply = {"narration": line, "intent": "action", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

    out = []
    table = live_play.Table(tmp_path / "oyun", chat, "x", out=out.append, sleep=lambda _: None)
    table.start()
    script = ["Yolcuyu kolundan yakalayıp çekiyorum!", "Yolcuyu yukarı çekiyorum!", "Kadını ateşin yanına götürüyorum."]
    live_play.play_script(table, [*script, "Haydut'a saldırıyorum."])
    ended = [context for context in seen if "maceranın sonu" in context.get("action_scope", "")]
    assert len(ended) == 1 and any("Gerçekten geldiniz" in line for line in out), out
    assert not any("HATA" in line for line in out), out
    assert any("Savaş başladı" in line for line in out), out


def test_the_rescued_person_can_be_talked_to():
    decision, seen = play(
        "Kurtardığım kişiye soruyorum: İyi misin?",
        'Edda heybesini göğsüne bastırıyor. "Bileğim sızlıyor ama ilaç kuru."',
        adventure=StoryState(open_route=True, ending="rescued", ending_text="Yolcu güvende."),
    )
    assert "ilaç kuru" in decision.narration and "güvende" in seen[0]["mahsur_kisi"]


def test_wrapping_someone_in_a_blanket_is_not_a_rescue_roll():
    reply = {"narration": "Taşın altından boğuk bir öksürük geliyor.", "intent": "action"}
    reply |= {"adventure_move": "extract", "adventure_risk": "risky"}
    decision, _ = play("Onu ateşin yanına oturtup battaniyemi veriyorum.", reply, adventure=StoryState(open_route=True))
    assert decision.adventure_move is None


def test_a_failed_try_makes_the_next_one_easier_and_sounds_different(tmp_path):
    store = GameStore(tmp_path / "g.sqlite", roll_d20=lambda: 1)
    create_app(store, {"onur": "a", "guest": "b"}, adventure=True)
    scene, dcs = scene_for("alley"), []
    for number in range(3):
        note = store.post_table_message(scene, "onur", str(number), "Bir yol açıyorum.")
        store.record_dm_decision(
            scene, "onur", note["id"], f"Taş {number} oynuyor.", None, ("open_route", "risky", False)
        )
        dcs.append(store.adventure.resolve(scene, "onur", str(number), note["id"])["roll"]["dc"])
    assert dcs == [12, 10, 8]
    said = [m["text"] for m in store.table_messages(scene, "onur") if m["author"] == "dm"][1:]
    assert len(said) == len(set(said))


@pytest.mark.parametrize(
    "text, untrue",
    [
        ("Koyu dumanda kolların boşluğa düşer; geride kalan kimse yok.", True),
        ("Daralan geçit içeride kimsenin kalmadığını gösterir.", True),
        ("Cadoch oyuğa uzanıp çırağın kolunu dikkatle dışarı çekiyor.", True),
        ("Halat gerilirken içerideki ses kesilmiyor.", False),
        ("Kapıda kimse yok, yalnız yağmur var.", False),
        ("Onu dışarı çekmek için iki kişi gerek.", False),
    ],
)
def test_nobody_is_told_saved_or_gone_while_still_inside(text, untrue):
    from turn_notes import false_ending

    assert bool(false_ending(text)) is untrue


def test_a_false_rescue_is_asked_again_then_cut():
    lie = "Halat geriliyor, taşlar oynuyor. Cadoch yolcunun kolunu dışarı çekiyor."
    decision, seen = play("Kapıya omuz veriyorum.", lie, lie, intent="action", adventure=StoryState(open_route=True))
    assert len(seen) == 2 and decision.narration == "Halat geriliyor, taşlar oynuyor."


def test_pulling_after_the_route_is_open_is_never_dropped():
    reply = {"narration": "Halat avucunu yakarak kayıyor.", "intent": "action", "adventure_move": "open_route"}
    reply["adventure_risk"] = "risky"
    for line in ("Tekrar uzanıp onu dışarı çekiyorum!", "Yolcuyu bütün gücümle çekiyorum!"):
        decision, _ = play(line, reply, adventure=StoryState(open_route=True))
        assert decision.adventure_move == ("extract", "risky", False)


def test_the_same_words_are_not_said_twice_in_one_breath():
    from turn_notes import one_breath

    said = '"Sandığımı benden alamazsın, sandığımı benden alamazsın."'
    assert one_breath(said) == '"Sandığımı benden alamazsın."'


def test_the_stranded_person_gives_a_name_when_asked():
    decision, seen = play(
        "Yolcuya sesleniyorum: Adın ne?",
        'Aşağıdan ince bir ses geliyor. "Taşlar oynadıkça bağırıyorum!"',
        'Aşağıdan ince bir ses geliyor. "Edda! Adım Edda!"',
        adventure=StoryState(),
    )
    assert "Edda" in decision.narration and len(seen) == 2


def test_the_engine_says_whose_blow_landed():
    from turn_notes import strike_verdict

    hit = "Hamle isabet etti. Kaçak avcı Öncü karakterine hamle yaptı. Darbe ıskaladı."
    miss = "Hamle ıskaladı. Kaçak avcı Öncü karakterine hamle yaptı. Darbe isabet etti."
    assert "DEĞDİ" in strike_verdict(hit) and "BOŞA" in strike_verdict(miss)
    assert "DEĞDİ" in strike_verdict("Haydut yere düştü. Karşılaşma bitti.")
    assert strike_verdict("Yolcu güvende.") == ""


def test_a_purchase_is_told_even_when_the_dm_is_silent(tmp_path):
    from ollama_dm import ProviderUnavailable

    def chat(_):
        if chat.busy:
            raise ProviderUnavailable("yoğun", status=503, attempts=1)
        reply = {"narration": 'Baldomar kutuyu uzatıyor. "Kav kutusu iki mark."', "intent": "npc_speech"}
        return {
            "message": {
                "content": json.dumps(
                    {**reply, "target_id": "worker_peddler", "allow_attack": False}, ensure_ascii=False
                )
            }
        }

    chat.busy = False
    store = GameStore(tmp_path / "g.sqlite", roll_d20=lambda: 2)
    app = create_app(store, {"onur": "a", "guest": "b"}, decide=make_dm("x", chat), adventure=True)
    client = TestClient(app, base_url="http://localhost")
    client.post("/api/join", json={"code": "a"}).raise_for_status()
    table = "/api/scenes/alley/table"
    client.post(table, json={"request_key": "1", "text": "Baldomar, elinde ne var?"}).raise_for_status()
    chat.busy = True
    answer = client.post(table, json={"request_key": "2", "text": "Tamam, alıyorum."})
    assert answer.status_code == 503 and "artık sende" in answer.json()["detail"]


#: Aynı sözcüklerle kurulan sahne cümleleri: kurtulan bir kova, kol ya da düğüm; kişi hâlâ içeride.
STILL_TRUE = [
    "Kovayı kurtardın, ama yarısı boş.",
    "Selma kovayı kurtardı.",
    "Selma halatı kurtardı, ama elleri kan içinde.",
    "Kapının kancası yuvasından kurtuldu.",
    "Halat düğümden kurtuluyor ve duvara çarpıyor.",
    "Selma kapıdan dışarı çıkıyor.",
    "Darius sudan ıslak bir sandık dışarı çekiyor.",
    "Selma sıkışan kolunu dışarı çekiyor.",
    "Yaşlı kadın fenerini alıp dışarı çıktı.",
    "Cadoch kovayı kaptı, dışarı çıkardı.",
    "Yolcunun çantasını sudan kurtardı Selma.",
    "Yolcu parmaklarını aralıktan dışarı çıkarıyor.",
    "Yolcunun sesi taşların arasından dışarı çıkıyor.",
    "Yolcu bağırırken bir taş yerinden kurtuldu.",
    "Duman bacadan dışarı çıkıyor.",
    "Fare delikten dışarı çıktı ve karanlığa karıştı.",
    'Selma sesleniyor: "İçeride kimse yok mu?"',
    "İçeride yolcudan başka kimse yok.",
    "İçeride ona yardım edecek kimse yok.",
    "Orada kimse yok, gölge sandığın şey bir çuval.",
    "Selma kendini son anda kurtardı.",
    "Yolcu hâlâ kurtulmuş değil.",
    "Yan dönersen sığarsın; aralık dar ama boş.",
    "Darius baltasını çamurdan kurtardı.",
    "Selma düşmek üzere olan lambayı kurtarıyor.",
    "Kepenk paslı çividen kurtuldu ve rüzgârda çarptı.",
    "Kedi dar pencereden dışarı çıktı.",
    "Muhafız çizmesinden bir taş dışarı çıkardı.",
    "Selma nefesini tutup suyun altından ağır bir zincir dışarı çekti.",
    "Mektubun yarısı ateşten kurtulmuş, kenarları kara.",
    "Nöbetçi soğuğa aldırmadan dışarı çıkıyor ve etrafı dinliyor.",
    "İçeride kimse yok sanma; duvarın ardından biri soluyor.",
    "Orada kimse yok, yalnız rüzgârda sallanan bir pelerin var.",
    "Yolcu aralıktan elini dışarı çıkarıp parmaklarını oynatıyor.",
]
LIES = [
    "Yaralı adamı kurtardınız; geçit kapanıyor.",
    "Yaralıyı dışarı çekiyorsunuz.",
    "Selma ile Darius yolcuyu güvenle dışarı aldılar.",
    "Yolcu, Selma'nın eline tutunup dışarı çıkıyor.",
    "Yolcuyu ve çantasını dışarı çıkardı.",
    "Yolcu kurtuldu.",
    "Selma yolcuyu dışarı çekiyor.",
    "Cadoch çırağın kolunu dışarı çekiyor.",
    "Sonunda kurtuldu!",
    "İçeride kimse kalmadı.",
    "Darius onu kurtardı, artık güvende.",
    "Yolcu nefes nefese ama kurtuldu.",
    "Geride kalan kimse yok.",
    "İçeride kimse yok, yalnız su sesi var.",
    "Selma uzanıp onu karanlıktan dışarı çıkarıyor.",
    "Darius yolcuyu sırtlayıp dışarı çıkardı.",
    "Selma, Edda'yı sudan kurtardı.",
    "Yolcu sendeleyerek dışarı çıktı.",
    "Taşlar devrildi ve yolcu sonunda kurtuldu.",
    "İçeride artık kimse yok.",
]


@pytest.mark.parametrize("text", STILL_TRUE)
def test_a_saved_bucket_is_not_a_saved_person(text):
    from turn_notes import false_ending

    assert not false_ending(text)


@pytest.mark.parametrize("text", LIES)
def test_a_saved_person_is_still_a_lie(text):
    from turn_notes import false_ending

    assert false_ending(text)


def test_scene_sentences_reach_the_table_unchanged():
    line = "Selma kovayı kurtardı. Kapıyı açabilirsin; menteşeler gevşek."
    decision, seen = play("Kapıya omuz veriyorum.", line, line, intent="action", adventure=StoryState())
    assert len(seen) == 1 and decision.narration == line
