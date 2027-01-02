"""Oyuncunun kendi yolu: bağışlamak, işi yarım bırakmak, yer adını yanlış söylemek ve kendi sözüyle hamle yapmak."""

import json

import chapters
import pytest
from chapter_book import all_books, load_chapters, rivals
from combat_intent import fight_target, offers_mercy
from deeds import KINDNESS, read
from dm_turn import build_turn, local_adventure_dm
from fastapi.testclient import TestClient
from local_fallback import fallback_decision
from openings import load_openings
from player_intent import DEFAULT_TARGET, entity_mentions, resolve, scene_entities
from reflex import words
from test_journey import close_first, solve
from test_spared_rival import VARRA, saltholm
from test_story_after import Table

from game_store import GameStore
from room_app import create_app

GATE = scene_entities("alley", False)
KORVATH = load_chapters()["karanlik-gecit"]


# ------------------------------------------------------------------ bağışlama
@pytest.mark.parametrize(
    ("text", "bell"),
    [
        ("Canını bağışlıyorum.", False),
        ("Canini bagisliyorum, git.", False),
        ("Canını alabilirdim ama almadım.", False),
        ("Çanını çalıyorum.", True),
        ("Uyarı çanına bakıyorum.", True),
        ("canı çalıyorum", True),
    ],
)
def test_a_life_is_not_a_bell(text, bell):
    assert ("warning_bell" in {entity.id for entity in entity_mentions(text, GATE)}) is bell


@pytest.mark.parametrize(
    ("text", "mercy"),
    [
        ("Dur, canını bağışlıyorum, git buradan.", True),
        ("Teslim ol!", True),
        ("Vazgeç artık, ölmeye değmez.", True),
        ("Kılıcımı indiriyorum, bu kadar yeter.", True),
        ("Seni öldürmeyeceğim.", True),
        ("Savaşmak istemiyorum.", True),
        ("Canını bağışlamıyorum!", False),
        ("Teslim olmuyorum!", False),
        ("Hayduda saldırıyorum!", False),
        ("Kapıya bakıyorum.", False),
        ("Boğazını kesiyorum.", False),
    ],
)
def test_words_of_mercy_are_understood(text, mercy):
    assert offers_mercy(text, GATE) is mercy


def wounded(table, said="Varra'ya saldırıyorum!"):
    """Rakibin canı yarıya inene kadar dövüşür."""
    for _ in range(12):
        rules = table.view()["rules"]
        if rules["combat"] and table.store.rules.shaken(table.scene):
            return
        table.die, table.next = 2, [20]
        table.say(said, rules["turn"] if rules["combat"] else "onur")
        rules = table.view()["rules"]
        if table.store.rules.shaken(table.scene):
            return
        table.next = [20]
        table.post("/rules/strike", {}, rules["turn"])
    raise AssertionError("rakip yaralanmadı")


def test_mercy_waits_until_the_rival_is_shaken_then_ends_the_fight(tmp_path):
    table = saltholm(tmp_path, said=None)
    solve(table)
    table.die = 2
    table.say("Varra'ya saldırıyorum!")
    assert "henüz" in table.say("Teslim ol Varra!")["roll_note"]
    assert table.view()["rules"]["combat"]
    wounded(table)
    table.say("Dur, canını bağışlıyorum, git buradan.")
    assert not table.view()["rules"]["combat"]
    assert table.heard()[-1] == rivals()[VARRA]["yields"]
    state = table.store.chapters.state(table.scene)
    assert state["foe"] == "yielded" and VARRA not in table.held()
    assert [deed["kind"] for deed in state["deeds"] if deed["npc"] == VARRA][-1] == KINDNESS


def test_a_downed_foe_can_be_spared_aloud_once_and_it_is_remembered(tmp_path):
    table = Table(tmp_path)
    table.fight()
    table.say("Öldürmüyorum onu, canını bağışlıyorum.")
    assert "duymuyor" in table.heard()[-1] and "çan" not in table.heard()[-1].lower()
    with table.store._transaction() as db:
        assert table.store.deeds.spared(db, table.scene) == {DEFAULT_TARGET}
    count = len(table.store.chapters.state(table.scene)["deeds"])
    table.say("Canını bağışlıyorum.")
    assert len(table.store.chapters.state(table.scene)["deeds"]) == count


def test_spoken_mercy_warms_the_return(tmp_path):
    lean = -3  # Haydudun geçmişi
    die = chapters.WARM - lean - 1  # sözsüz bağışlama buna yetmez
    for said, grudge in (("Canını bağışlıyorum.", False), (None, True)):
        (tmp_path / str(grudge)).mkdir()
        table = Table(tmp_path / str(grudge))
        table.fight()
        if said:
            table.say(said)
        close_first(tmp_path, table=table)
        table.die = die
        table.go("Saltholm'a doğru yola çıkıyoruz.")
        assert ("grudge" in table.store.chapters.state(table.scene)) is grudge


# ------------------------------------------------------------------ listede olmayan yol
def korvath(path):
    table = Table(path)
    table.finish_opening()
    table.go("Yola çıkıyoruz.")
    return table


def test_an_unfinished_place_can_be_left_after_one_reminder(tmp_path):
    table = korvath(tmp_path)
    table.say("Yazıcının defterini okuyorum.")
    table.say("Çanın tokmağına bakıyorum.")
    table.check(20)
    assert table.store.chapters.state(table.scene)["turned"]
    table.say("Defteri yakıyorum.")
    table.say("Bana ne, ben gidiyorum.")
    assert KORVATH["problem"] in table.heard()[-1] and "yol açık" in table.heard()[-1]
    assert "book" not in table.store.chapters.state(table.scene)
    table.say("Hanno'ya kızını soruyorum.")  # vazgeçti; yeni gidiş yeniden sorulur
    table.say("Buradan gidiyorum.")
    assert "yol açık" in table.heard()[-1]
    table.go("Evet, gidiyorum.")
    state = table.store.chapters.state(table.scene)
    assert state["book"] == "saltholm" and all_books()["saltholm"]["arrival"] in table.heard()[-1]
    assert "Defteri yakıyorum" in state["past"][0]["ending"] and "leaving" not in state
    assert table.store.chapters.level(state) == chapters.LEVEL + 1
    note = build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.").stage.chapter["past"]
    assert "Defteri yakıyorum" in note[0]["ending"]


def test_a_place_left_without_a_look_gives_no_level(tmp_path):
    table = korvath(tmp_path)
    table.say("Buradan gidiyorum.")
    table.go("Evet, gidiyorum.")
    state = table.store.chapters.state(table.scene)
    assert state["past"][0]["skipped"] and table.store.chapters.level(state) == chapters.LEVEL


@pytest.mark.parametrize("text", ["Çancının yanına gidiyorum.", "Gitmiyorum, kalıyorum.", "Buradan gidelim mi?"])
def test_walking_about_is_not_leaving(tmp_path, text):
    table = korvath(tmp_path)
    table.say(text)
    assert "leaving" not in table.store.chapters.state(table.scene)


def test_inverted_departure_only_commits_the_speaker(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    table.finish_opening()
    table.say("Tamam, çıkıyoruz yola.")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["onur"] and not state.get("there")
    table.say("Dur, daha çıkmıyoruz.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["onur"] and not state.get("there")
    table.say("Ben de geliyorum.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state.get("there") and state["ready"] == []
    assert table.heard().count(table.store.chapters.book(table.scene, state)["arrival"]) == 1


def waiting_travellers(path, abandon):
    table = Table(path, seats=("onur", "guest"))
    table.finish_opening()
    if abandon:
        table.go("Yola çıkıyorum.")
        table.say("Buradan gidiyorum.")
    table.say("Yola çıkıyorum.")
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]
    return table


@pytest.mark.parametrize("abandon", [False, True])
def test_a_friend_can_join_pending_travel_without_another_question(tmp_path, abandon):
    table = waiting_travellers(tmp_path, abandon)
    table.say("Ben de geliyorum.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state.get("there") and state["ready"] == []
    assert state.get("book") == ("saltholm" if abandon else None)
    assert table.heard().count(table.store.chapters.book(table.scene, state)["arrival"]) == 1


@pytest.mark.parametrize("abandon", [False, True])
@pytest.mark.parametrize("said", ["Kalıyorum.", "Gitmiyorum.", "Gelmiyorum.", "Vazgeçtim."])
def test_withdrawn_travel_consent_stays_withdrawn_after_rejoining(tmp_path, abandon, said):
    table = waiting_travellers(tmp_path, abandon)
    before = table.store.chapters.state(table.scene).get("book")
    table.say(said)
    revoked = table.count
    assert table.store.chapters.state(table.scene)["ready"] == []
    # Aynı kaydı yeni uygulama nesnesiyle açmak, eski onayı geri getirmemeli.
    table.store = GameStore(tmp_path / "game.sqlite", roll_d20=lambda: 20)
    table.app = create_app(
        table.store,
        {"onur": "a", "guest": "b"},
        decide=local_adventure_dm,
        room_scope=table.scene,
        adventure=True,
    )
    for seat in ("onur", "guest"):
        table.sit(seat)
    if abandon:
        table.say("Buradan gidiyorum.", "guest")
    table.say("Yola çıkıyorum.", "guest")
    assert table.store.chapters.state(table.scene).get("book") == before
    assert table.store.chapters.state(table.scene)["ready"] == ["guest"]
    table.say("Yola çıkıyorum.")
    arrived = table.store.chapters.state(table.scene)
    assert arrived.get("book") == ("saltholm" if abandon else None)
    assert arrived["there"] and arrived["ready"] == []
    arrival = table.store.chapters.book(table.scene, arrived)["arrival"]
    assert table.heard().count(arrival) == 1
    request = {"request_key": f"k{table.count}", "text": "Yola çıkıyorum."}
    table.players["onur"].post("/api/scenes/alley/table", json=request).raise_for_status()
    assert table.store.chapters.state(table.scene) == arrived
    assert table.heard().count(arrival) == 1
    request = {"request_key": f"k{revoked}", "text": said}
    table.players["onur"].post("/api/scenes/alley/table", json=request).raise_for_status()
    assert table.store.chapters.state(table.scene) == arrived


@pytest.mark.parametrize("abandon", [False, True])
@pytest.mark.parametrize(
    "said",
    [
        '"Kalıyorum" diyor.',
        '"Vazgeçtim" diyor.',
        "Kalıyorum diyor.",
        "Kalıyorum diye sordu.",
    ],
)
def test_quoted_words_do_not_revoke_travel_consent(tmp_path, abandon, said):
    table = waiting_travellers(tmp_path, abandon)
    table.say(said)
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]


@pytest.mark.parametrize("abandon", [False, True])
@pytest.mark.parametrize("said", ["Kalıyor muyum?", "Arkadaşım burada kalıyor."])
def test_words_about_staying_let_the_consent_lapse_until_i_am_coming(tmp_path, abandon, said):
    table = waiting_travellers(tmp_path, abandon)
    before = table.store.chapters.state(table.scene).get("book")
    table.say(said)
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == [] and state.get("book") == before
    table.say("Geliyorum.")
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]


@pytest.mark.parametrize("abandon", [False, True])
@pytest.mark.parametrize(
    "said",
    [
        "Evet?",
        "Evet mi",
        "Yola çıkalım mı",
        '"Yola çıkıyorum" diyor.',
        "Yola çıkıyorum diyor.",
        "Ben de geliyorum?",
        '"Ben de geliyorum" diyor.',
    ],
)
def test_questions_and_quotes_do_not_give_travel_consent(tmp_path, abandon, said):
    table = waiting_travellers(tmp_path, abandon)
    before = table.store.chapters.state(table.scene).get("book")
    table.say(said, "guest")
    state = table.store.chapters.state(table.scene)
    assert state.get("book") == before and state["ready"] == ["onur"]


@pytest.mark.parametrize("abandon", [False, True])
def test_only_the_speaker_can_withdraw_pending_travel_consent(tmp_path, abandon):
    table = waiting_travellers(tmp_path, abandon)
    table.say("Kalıyorum.", "guest")
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]


@pytest.mark.parametrize(
    "said",
    [
        "Hayır, ben burada kalıyorum.",
        "Beni bekleme, ben gelmeyeceğim.",
        "Yola çıkmaktan vazgeçtim.",
        "Siz gidin, ben kalacağım.",
        "Ben kalıyorum, sen geliyor musun?",
        "Şimdilik burada kalıyorum, yarın gideriz.",
        "Burada kalmak istiyorum.",
        "Siz gidin, ben burada kalmak istiyorum.",
        "Siz devam edin, ben burada beklerim.",
        "Yok ya, vazgeçtim, köprüden gidelim.",
        "Ben gelmem.",
        "Ben gitmem.",
        "Sen git, ben burada bekleyeceğim.",
        "Ben burada bekliyorum.",
        "Ben burada duruyorum, sen git.",
        "Dur, gitmeyelim.",
        "Ben kalayım.",
        "Kalmayı tercih ediyorum.",
        "Fikrimi değiştirdim.",
        "Dur, daha hazır değilim.",
        "Ben burda kalcam.",
        "Beni bekleme, sen git.",
        "Siz gidin, ben burada bekleyeceğim.",
        "Henüz hazır değilim.",
        "Şimdilik burda kalayım.",
        "Yola çıkmak istemiyorum.",
    ],
)
def test_friend_cannot_depart_after_the_first_player_changes_their_mind(tmp_path, said):
    table = waiting_travellers(tmp_path, False)
    table.say(said)
    table.say("Yola çıkıyorum.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["guest"] and not state.get("there")


@pytest.mark.parametrize("abandon", [False, True])
def test_a_replayed_revocation_does_not_erase_fresh_consent(tmp_path, abandon):
    table = waiting_travellers(tmp_path, abandon)
    table.say("Kalıyorum.")
    # Aynı domain mesajı yeniden işlense de eski vazgeçiş yeni onayı silemez.
    with table.store._transaction() as db:
        message_id = db.execute(
            "SELECT id FROM table_messages WHERE request_key=? AND author='onur'", (f"k{table.count}",)
        ).fetchone()["id"]
    if abandon:
        table.say("Buradan gidiyorum.")
    table.say("Yola çıkıyorum.")
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]
    table.store.chapters.turn(table.scene, "onur", message_id, "Kalıyorum.")
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]


@pytest.mark.parametrize(
    ("text", "goes"),
    [
        ("Tamam, çıkıyoruz yola.", True),
        ("Korvath’a çıkıyoruz yola.", True),
        ("Çıkıyoruz yola Korvath’a.", True),
        ("Kente çıkıyoruz yola.", True),
        ("Selma'yı da alıp Korvath'a çıkıyoruz yola.", True),
        ("Korvath'a çıkıyoruz yola, atımı eyerliyorum.", True),
        ("Korvath kapısına çıkıyorum yola hızlıca.", True),
        ("Yağmur dinmeden Korvath'a çıkalım yola.", True),
        ("Korvath'a doğru çıkıyorum yola, kılıcım belimde.", True),
        ("Kente çıkıyoruz yola, korkmuyorum.", True),
        ("Kente çıkıyoruz yola mı", False),
        ("Kente çıkıyorum yola deme bana.", False),
        ("Kente çıkıyoruz yola sanmıştım.", False),
        ("Selma kente çıkıyoruz yola diye bağırıyor.", False),
        ("Çıkıyorum yola su almaya.", False),
        ("Kente çıkıyoruz yola mı?", False),
        ("Kente çıkıyoruz yola, vazgeçtim.", False),
        ("“Kente çıkıyoruz yola” dedi.", False),
        ("Hadi çıkalım yola!", True),
        ("Ben çıkıyorum yola.", True),
        ("Çıkıyoruz yola mı?", False),
        ("Çıkalım yola mı", False),
        ("Çıkmıyoruz yola.", False),
        ("“Çıkıyoruz yola” dedi.", False),
        ("Çıkıyoruz yola, ama önce bekleyelim.", False),
        ("Korvata gidelim", True),
        ("Korvat'a gitmek istiyorum", True),
        ("gidelim", True),
        ("Tamam, hadi gidelim", True),
        ("Oraya gidiyoruz", True),
        ("O kapıya gidip bakalım", True),
        ("Yolcuyu da alıp şehre götürelim", True),
        ("Buradan ayrılıp yoluma devam ediyorum", True),
        ("Korvath'a gidelim mi?", False),
        ("Haydudun yanına gidiyorum", False),
        ("Köye dönüyorum", False),
        ("Yarın Korvath'a gideceğim", False),
    ],
)
def test_setting_out_in_everyday_words(text, goes):
    assert chapters.Chapters.sets_out(KORVATH, words(text), text) is goes


@pytest.mark.parametrize("text", ["Salthol'a gidiyorum", "salt holma gidelim", "Saltoma gidiyoruz"])
def test_misheard_place_names_still_lead_there(text):
    assert chapters.Chapters.sets_out(all_books()["saltholm"], words(text), text)


@pytest.mark.parametrize("key", all_books())
def test_no_place_name_is_mistaken_for_another(key):
    books = all_books()
    said = words(books[key]["place"]).split()[0] + "a gidelim"
    others = [other for other in books if other != key and chapters.names_place(said, books[other])]
    assert not others


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("kirik-mercek", "Mektubu okuyorum."),
        ("kirik-mercek", "Eksik cildi okuyorum."),
        ("kul-firtinasi", "Adama su veriyorum."),
        ("yanan-rihtim", "Sandığı Nilab'a götürüyorum."),
    ],
)
def test_a_small_kindness_or_a_look_does_not_close_the_chapter(key, text):
    import re

    assert not any(re.search(rf"\b(?:{choice['stems']})", words(text)) for choice in load_chapters()[key]["choices"])


# ------------------------------------------------------------------ kime söylendi, kime vuruldu
def test_a_question_goes_to_the_person_not_the_thing(tmp_path):
    table = korvath(tmp_path)
    table.say("Çancıyla konuşuyorum, çan neden iki kere çalıyor?")
    assert table.store.rules.pending_check(table.scene)["topic"] == "clue:canci"


def test_a_grim_threat_is_intimidation_and_an_argument_is_persuasion(tmp_path):
    for text, skill in (
        ("Varra, geri çekil yoksa seni keserim.", "intimidation"),
        ("Varra'ya bizi bırakmasını, ölmeye değmeyeceğini söylüyorum.", "persuasion"),
    ):
        (tmp_path / skill).mkdir()
        table = saltholm(tmp_path / skill, said=None)
        solve(table)
        table.say(text)
        assert table.store.rules.pending_check(table.scene)["skill"] == skill


def test_a_nameless_attack_goes_to_whoever_bars_the_way(tmp_path):
    table = saltholm(tmp_path, said=None)
    turn = build_turn(table.store, table.scene, "onur", "Saldırıyorum!")
    assert turn.intent.target_id != DEFAULT_TARGET  # haydut geçitte kaldı
    solve(table)
    people = table.store.chapters.entities(table.scene)
    assert fight_target("Kadına saldırıyorum!", people, VARRA) == VARRA
    assert fight_target("Saldırıyorum!", people, None) is None
    table.say("Kılıcımla saldırıyorum!")
    assert table.view()["rules"]["foe"] == VARRA


def test_people_left_behind_do_not_answer_to_common_nouns(tmp_path):
    table = saltholm(tmp_path, said=None)
    assert resolve("Bir işçiye soruyorum.", table.store.chapters.entities(table.scene)).target_id is None


def test_ringing_a_bell_is_not_theft():
    ring, steal = "Keçeyi söküp çanı çalıyorum.", "Hanno'nun çantasını çalıyorum."
    assert read(ring, resolve(ring, GATE)) is None and read(steal, resolve(steal, GATE)) == "zarar"


def test_a_vow_shouted_inside_is_kept_for_the_trapped_one(tmp_path):
    table = Table(tmp_path)
    table.say("Selma, içerideki kim?")
    table.say("İçerideki adama sesleniyorum: seni kurtaracağım, söz veriyorum!")
    assert table.store.chapters.state(table.scene)["deeds"][-1]["npc"] == "mahsur"


# ------------------------------------------------------------------ DM susunca
@pytest.mark.parametrize("key", [key for key in load_openings() if key != "varnesk"])  # kale kendi hamlelerini okur
def test_the_rescue_goes_on_in_the_players_own_words_when_the_dm_is_silent(tmp_path, key):
    table = Table(tmp_path, key)
    moves = load_openings()[key]["moves"]
    for line, (step, _risk, narration) in moves.items():
        said = "Hemen " + line.lower()
        decision = fallback_decision(build_turn(table.store, table.scene, "onur", said))
        if step in {"withdraw", "extract"}:
            continue
        assert decision.fallback and decision.narration == narration and decision.adventure_move[0] == step


def test_the_silent_dm_points_at_something_new_in_a_chapter(tmp_path):
    table = korvath(tmp_path)
    lines = set()
    for number in range(3):
        turn = build_turn(table.store, table.scene, "onur", "Bekliyorum.")
        line = fallback_decision(turn).narration
        lines.add(line)
        table.store.post_table_message(table.scene, "dm", f"t{number}", line)
    assert len(lines) == 3 and json.dumps(sorted(lines), ensure_ascii=False).count("Gözün") == 2


# ------------------------------------------------------------------ yolun dışından dönüş
def test_a_decision_spoken_off_the_road_brings_the_player_back(tmp_path):
    table = saltholm(tmp_path, said=None)
    with table.store._transaction(write=True) as db:
        state = table.store.chapters._load(db, table.scene)
        state.update(turned=True, clues=["tahta", "terazi", "wenna"], foe="won")
        table.store.chapters._save(db, table.scene, state)
    table.say("Ormana doğru yürüyorum.")
    assert strayed(table)
    table.say("Ağaçların arasında oturuyorum.")
    assert strayed(table)  # bölüme değmeyen söz oyuncuyu geri çekmez
    table.say("Kâğıtları yakıyorum.")
    assert not strayed(table)
    assert table.store.chapters.state(table.scene).get("choice")


def test_asking_a_local_from_outside_brings_the_player_back(tmp_path):
    table = saltholm(tmp_path, said=None)
    table.say("Ormana doğru yürüyorum.")
    assert strayed(table)
    table.say("Wenna, neden kimsenin borcu azalmıyor?")
    assert not strayed(table)


def strayed(table):
    with table.store._transaction() as db:
        return table.store.vision.strayed(db, table.scene, "onur")


@pytest.mark.parametrize("seats", [("onur", "guest", "p3"), ("onur", "guest", "p3", "p4")])
@pytest.mark.parametrize("stay", [False, True])
def test_departure_needs_each_travellers_consent(tmp_path, seats, stay):
    # Table.sit'in ikinci daveti tüm ek oyuncuları guest hesabına bağlar.
    table = Table(tmp_path, seats=())
    codes = {seat: f"invite-{seat}" for seat in seats}
    table.app = create_app(table.store, codes, decide=local_adventure_dm, room_scope=table.scene, adventure=True)
    for seat, code in codes.items():
        client = TestClient(table.app, base_url="http://localhost")
        client.post("/api/join", json={"code": code}).raise_for_status()
        table.players[seat] = client
    table.finish_opening()
    if stay:
        table.say("Kalıyorum.", seats[-1])
    for seat in seats[:-1]:
        table.say("Yola çıkıyorum.", seat)
    state = table.store.chapters.state(table.scene)
    assert not state.get("there") and state["ready"] == sorted(seats[:-1])
    table.say("Yola çıkıyorum.", seats[-1])
    state = table.store.chapters.state(table.scene)
    assert state["there"] and not state["ready"]


@pytest.mark.parametrize("speaker", ["onur", "guest"])
def test_whisper_cannot_enter_shared_chapter_ending(tmp_path, speaker):
    table = korvath(tmp_path)
    table.say("Hanno'nun kulağına fısıldıyorum ve Gokcamuru defterini yakıyorum.", speaker)
    table.say("Buradan gidiyorum.")
    table.go("Evet, gidiyorum.")
    past = table.store.chapters.state(table.scene)["past"]
    assert past and "Gokcamuru" not in str(past)


def test_replayed_journey_request_cannot_restore_revoked_consent(tmp_path):
    table = waiting_travellers(tmp_path, False)
    key = f"k{table.count}"
    table.say("Ben burada bekliyorum.")
    reply = table.post("/table", {"text": "Yola çıkıyorum.", "request_key": key})
    assert reply.status_code == 200
    table.say("Yola çıkıyorum.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["guest"] and not state.get("there")


@pytest.mark.parametrize("abandon", [False, True])
@pytest.mark.parametrize(
    "said",
    [
        "Evet.",
        "Tamam.",
        "Hadi.",
        "Tamam, geliyorum.",
        "Ben de varım.",
        "Ben de seninle geliyorum.",
        "Olur, gidelim.",
        "Arkandan geliyorum.",
        "Selma'ya el sallayıp ben de geliyorum.",
        "Olur, çıkalım yola.",
        "Bence de gidelim.",
        "Ben hazırım, çıkabiliriz.",
    ],
)
def test_a_plain_yes_right_after_the_invitation_is_consent(tmp_path, abandon, said):
    table = waiting_travellers(tmp_path, abandon)
    table.say(said, "guest")
    state = table.store.chapters.state(table.scene)
    assert state["there"] and state.get("book") == ("saltholm" if abandon else None) and not state["ready"]


@pytest.mark.parametrize("said", ["Evet.", "Tamam.", "Peki."])
def test_a_spoken_yes_reaches_the_journey(tmp_path, said):
    table = waiting_travellers(tmp_path, False)
    assert table.post("/table", {"text": said, "spoken": True}, "guest").status_code == 200
    assert table.store.chapters.state(table.scene).get("there")


@pytest.mark.parametrize("asked", ["Hazır mısın?", "İksirin var mı?"])
@pytest.mark.parametrize("said", ["Evet.", "Tamam."])
def test_a_spoken_answer_to_a_friend_is_kept_and_moves_nobody(tmp_path, asked, said):
    table = waiting_travellers(tmp_path, False)
    table.say(asked)
    reply = table.post("/table", {"text": said, "spoken": True}, "guest").json()
    assert reply["kind"] != "ignored"
    lines = [line for line in table.store.table_messages(table.scene, "onur") if line["author"] == "guest"]
    assert lines[-1]["text"] == said
    assert not table.store.chapters.state(table.scene).get("there")
    # Soru yokken aynı ses yine gürültüdür.
    table.say("Duvara bakıyorum.", "guest")
    assert table.post("/table", {"text": said, "spoken": True}, "guest").json()["kind"] == "ignored"


@pytest.mark.parametrize("said", ["Evet.", "Tamam.", "Hadi."])
def test_a_yes_to_something_else_moves_nobody(tmp_path, said):
    table = Table(tmp_path, seats=("onur", "guest"))
    table.finish_opening()
    table.say(said, "guest")  # davet yok
    assert not table.store.chapters.state(table.scene).get("ready")
    table.say("Yola çıkıyorum.")
    table.say("Selma, kapıyı kapatayım mı?", "guest")
    table.say(said, "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["onur"] and not state.get("there")


@pytest.mark.parametrize(
    "asked,said",
    [
        ("İksirin var mı?", "Evet."),
        ("Yaran var mı?", "Evet."),
        ("Kılıcın hazır mı?", "Evet."),
        ("Haydut geliyor mu?", "Evet."),
        ("Ses geliyor mu sana?", "Evet."),
        ("Hadi iksirini iç.", "Tamam."),
        ("Hadi bana ip ver.", "Olur."),
        ("Şu kapıya gidelim mi?", "Evet."),
        ("Buraya gelir misin?", "Tamam."),
        ("Gidelim mi, iksirin var mı?", "Evet."),
        ("Selma, geliyor musun?", "Evet."),
    ],
)
def test_a_friends_other_question_ends_their_consent_and_a_yes_moves_nobody(tmp_path, asked, said):
    table = waiting_travellers(tmp_path, False)
    table.say(asked)
    table.say(said, "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == [] and not state.get("there")


@pytest.mark.parametrize(
    "asked", ["Hazır mısın, gidelim mi?", "Geliyor musun?", "Guest, benimle geliyor musun?", "Hadi gidelim!"]
)
def test_a_yes_to_a_friends_call_to_the_road_is_consent(tmp_path, asked):
    table = waiting_travellers(tmp_path, False)
    table.say(asked)
    table.say("Evet.", "guest")
    assert table.store.chapters.state(table.scene).get("there")


@pytest.mark.parametrize(
    "said",
    [
        "Tamam, kapıyı kapatıyorum.",
        "Çay alıp geliyorum.",
        "Geliyorum ama önce çantamı alayım.",
        "Birazdan geliyorum.",
        "Evet, ben kalıyorum.",
        "Selma'nın yanına geliyorum.",
        "Geliyorum demedim.",
    ],
)
def test_a_doubtful_answer_moves_nobody(tmp_path, said):
    table = waiting_travellers(tmp_path, False)
    table.say(said, "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["onur"] and not state.get("there")


@pytest.mark.parametrize("channel", ["character", "table"])
@pytest.mark.parametrize(
    "said",
    [
        "Gidemem, ayağım ağrıyor.",
        "Hadi gidelim ama önce şu sandığa bakayım.",
        "Ben bu işte yokum.",
        "Dur, önce çevreye bakıyorum.",
        "Selma gidelim dedi ama ben kalıyorum.",
        "DM, ben gitmek istemiyorum.",
        "Gitmesek mi acaba?",
        "Ben pas geçiyorum.",
    ],
)
def test_hesitation_takes_consent_back_whoever_hears_it(tmp_path, channel, said):
    table = waiting_travellers(tmp_path, False)
    assert table.post("/table", {"text": said, "channel": channel}).status_code == 200
    table.say("Yola çıkıyorum.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["guest"] and not state.get("there")


@pytest.mark.parametrize(
    "said",
    [
        "Seni yalnız bırakmıyorum, gidelim.",
        "Wendel'i burada bırakmıyorum, yola çıkıyorum.",
        "Gitmezsek geç kalırız, gidelim.",
        "Hazırım, seni bekliyorum.",
    ],
)
def test_words_of_going_together_are_not_a_withdrawal(tmp_path, said):
    table = waiting_travellers(tmp_path, False)
    table.say(said)
    table.say("Tamam, geliyorum.", "guest")
    assert table.store.chapters.state(table.scene).get("there")


def test_a_dropped_warning_is_not_answered_later(tmp_path):
    table = korvath(tmp_path)
    table.say("Buradan gidiyorum.")
    table.say("Vazgeçtim.")
    table.say("Evet.")
    assert "book" not in table.store.chapters.state(table.scene)


@pytest.mark.parametrize("speaker", ["onur", "guest"])
def test_an_announced_whisper_cannot_enter_shared_chapter_ending(tmp_path, speaker):
    table = korvath(tmp_path)
    table.say("DM, sana bir şey fısıldayacağım.", speaker)
    table.say("Gokcamuru defterini yakıyorum.", speaker)
    table.say("Buradan gidiyorum.")
    table.go("Evet, gidiyorum.")
    past = table.store.chapters.state(table.scene)["past"]
    assert past and "Gokcamuru" not in str(past)


# ------------------------------------------------------------------ güncel onay
@pytest.mark.parametrize(
    "said", ["Yerimden oynamam.", "Yolculuk sonraya kalsın.", "Ben uyuyacağım, yarın bakarız.", "Ateşe odun atıyorum."]
)
@pytest.mark.parametrize("private", ["", "DM, kimse duymasın, "])
def test_consent_lasts_only_while_the_player_keeps_going(tmp_path, said, private):
    table = waiting_travellers(tmp_path, False)
    table.say(private + said)
    table.say("Yola çıkıyorum.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["guest"] and not state.get("there")
    notice = table.heard()[-1]
    assert "“Geliyorum” demek yeter" in notice and "oynamam" not in notice
    table.say("Geliyorum.")
    assert table.store.chapters.state(table.scene).get("there")


def test_the_notice_does_not_tell_a_secret_change_of_mind(tmp_path):
    notices = []
    for name, said in (("acik", "Ateşe bakıyorum."), ("gizli", "DM, kimse duymasın, gitmek istemiyorum.")):
        (tmp_path / name).mkdir()
        table = waiting_travellers(tmp_path / name, False)
        table.say(said)
        table.say("Yola çıkıyorum.", "guest")
        notices.append(table.heard()[-1])
    assert notices[0] == notices[1]


def test_i_am_coming_counts_after_the_first_consent_lapsed(tmp_path):
    table = waiting_travellers(tmp_path, False)
    table.say("Ateşe odun atıyorum.")
    table.say("Geliyorum.", "guest")
    assert table.store.chapters.state(table.scene)["ready"] == ["guest"]
    table.say("Evet.")
    assert table.store.chapters.state(table.scene).get("there")


@pytest.mark.parametrize("said", ["Evet.", "Tamam.", "Hadi."])
@pytest.mark.parametrize("key", ["internal-rules:narrate:onur:closing", "internal-turn:9999"])
def test_a_late_narration_does_not_use_up_the_invitation(tmp_path, said, key):
    table = waiting_travellers(tmp_path, False)
    table.say("Hadi gidelim!")
    for number in range(2):
        table.store.post_table_message(table.scene, "dm", f"{key}{number}", "Kül duvara çarpıyor. Ne yapıyorsun?")
    table.say(said, "guest")
    assert table.store.chapters.state(table.scene).get("there")


def test_a_late_narration_does_not_turn_another_question_into_an_invitation(tmp_path):
    table = waiting_travellers(tmp_path, False)
    table.say("İksirin var mı?")
    table.store.post_table_message(table.scene, "dm", "internal-rules:narrate:onur:closing", "Kül duvara çarpıyor.")
    table.say("Evet.", "guest")
    assert not table.store.chapters.state(table.scene).get("there")


def test_a_lapsed_consent_is_given_again_with_i_am_coming(tmp_path):
    table = waiting_travellers(tmp_path, False)
    table.say("İksirin var mı?")
    table.say("Evet.", "guest")
    table.say("Geliyorum.")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["onur"] and not state.get("there")
    table.say("Geliyorum.", "guest")
    assert table.store.chapters.state(table.scene).get("there")


@pytest.mark.parametrize("said,goes", [("Haydi, yola çıkıyorum.", True), ("Ben burada kalıyorum.", False)])
def test_a_hidden_line_still_decides_its_owners_road(tmp_path, said, goes):
    table = waiting_travellers(tmp_path, False)
    table.say("DM, kimse duymasın, yüzük bende.")
    table.say(said)
    assert said not in str(table.view("guest")["messages"])
    assert table.store.chapters.state(table.scene)["ready"] == (["onur"] if goes else [])
    table.say("Geliyorum.", "guest")
    assert bool(table.store.chapters.state(table.scene).get("there")) is goes


@pytest.mark.parametrize("key", [key for key in load_openings() if key != "varnesk"])  # kalenin sonu ayrı oynanır
def test_a_secret_departure_is_known_only_to_its_owner(tmp_path, key):
    for speaker, friend in (("onur", "guest"), ("guest", "onur")):
        (tmp_path / speaker).mkdir()
        table = Table(tmp_path / speaker, key, seats=("onur", "guest"))
        table.finish_opening()
        table.say("DM, kimse duymasın, yola çıkıyoruz.", speaker)
        assert "beklenen:" in str(table.view(speaker)["messages"])
        assert "beklenen:" not in str(table.view(friend))
        assert table.store.chapters.state(table.scene)["ready"] == [speaker]
        table.say("Evet.", friend)  # duymadığı çağrıya cevap vermiş sayılmaz
        assert not table.store.chapters.state(table.scene).get("there")
        table.say("Geliyorum.", friend)
        assert table.store.chapters.state(table.scene).get("there")


def test_an_open_word_after_a_secret_one_calls_the_friend(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    table.finish_opening()
    table.say("DM, kimse duymasın, yola çıkıyoruz.")
    table.say("Etrafıma bakıyorum.")
    table.say("Yola çıkıyoruz.")
    assert str(table.view("guest")["messages"]).count("beklenen:") == 1


def test_a_line_marked_private_keeps_its_departure_notice_private(tmp_path):
    """Sözcükleri açık olsa da özel işaretli satırın bildirimi sahibinde kalır."""
    table = Table(tmp_path, seats=("onur", "guest"))
    table.finish_opening()
    line = table.store.post_table_message(table.scene, "onur", "ozel", "Yola çıkıyoruz.", private=True)
    assert table.store.chapters.turn(table.scene, "onur", line["id"], "Yola çıkıyoruz.") == {"told": True}
    assert "beklenen:" in table.heard()[-1] and "beklenen:" not in str(table.view("guest"))


def test_a_secret_wish_to_leave_early_stays_with_its_owner(tmp_path):
    table = korvath(tmp_path)
    called = str(table.view("guest")).count("beklenen:")
    table.say("DM, kimse duymasın, buradan gidiyorum.")
    assert "yol açık" in table.heard()[-1] and "yol açık" not in str(table.view("guest"))
    table.say("Evet.", "guest")  # uyarıyı duymadı: ne onay ne iptal
    state = table.store.chapters.state(table.scene)
    assert "book" not in state and not state["ready"] and state["leaving"] == "onur"
    table.say("Evet.")
    assert table.store.chapters.state(table.scene)["ready"] == ["onur"]
    assert "beklenen:" in table.heard()[-1] and str(table.view("guest")).count("beklenen:") == called
    table.say("Buradan gidiyorum.", "guest")  # o da önce kendi uyarısını duyar
    assert "book" not in table.store.chapters.state(table.scene)
    assert "yol açık" in table.view("guest")["messages"][-1]["text"]
    table.say("Evet, gidiyorum.", "guest")
    assert table.store.chapters.state(table.scene)["book"] == "saltholm"


def test_a_shared_notice_does_not_count_out_a_secret_traveller(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    table.finish_opening()
    table.store.extend_scene_audience(table.scene, ("p3",))
    table.say("DM, kimse duymasın, yola çıkıyoruz.")
    table.say("Yola çıkıyoruz.", "guest")
    state = table.store.chapters.state(table.scene)
    assert state["ready"] == ["guest", "onur"]
    notice = table.view("guest")["messages"][-1]["text"]
    assert notice.count(",") == 1, notice
