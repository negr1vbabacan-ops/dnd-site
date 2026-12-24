"""Bölümlerin küçük yerleri (Astravel arşivi ve ötekiler): tek Accio resmi, kısa bilgi, gerisi DM'in betimlemesi."""

import json

import pytest
from chapter_book import load_chapters, nook_for
from dm_turn import build_turn
from local_fallback import fallback_decision
from ollama_dm import make_dm
from reflex import words
from test_story_after import Table
from vision import _match, gives_away

from room_app import SCENE_ART_FILES

NOOKS = [key for key, book in load_chapters().items() if "scene" in book]
SCENE = load_chapters()["kirik-mercek"]["scene"]
SEEN, SOUNDS = SCENE["sight"][0], "Kulağa gelenler"


def arrive(path, opening, said):
    """Açılışı yerel DM ile bitirir, yola çıkar; sonrasını sahte DM anlatır."""
    table = Table(path, opening, dm="DM anlatıyor.")
    table.dm = None
    table.finish_opening()
    table.dm = "DM anlatıyor."
    table.go(said)
    return table


@pytest.fixture
def table(tmp_path):
    table = arrive(tmp_path, "kirik-mercek", "Astravel'e gidiyoruz.")
    assert table.store.chapters.stage(table.scene).there
    return table


def screen(table, seat="onur"):
    return table.view(seat)["vision"]


def look(table, die):
    table.say("Etrafıma bakıyorum.")
    table.check(die)
    return table.heard()[-1]


# --- yazılı kayıt


@pytest.mark.parametrize("key", NOOKS)
def test_every_nook_is_complete(key):
    book, place = load_chapters()[key], load_chapters()[key]["scene"]
    assert f"scene-{place['art']}.jpg" in SCENE_ART_FILES
    assert len(place["details"]) == 5 and set(place["after"]) == {choice["id"] for choice in book["choices"]}
    assert {p["id"] for p in place["people"]} == {p["id"] for p in book["people"]}
    for detail in place["details"]:
        assert _match(detail["tell"], words(detail["know"])), detail["id"]
        assert not _match(detail["tell"], words(detail["hint"])), detail["id"]
        assert not _match(detail["tell"], words(" ".join((place["sight"][0], book["arrival"])))), detail["id"]


# --- ekran


def test_the_archive_has_its_own_picture_and_short_facts(table):
    seen = screen(table)
    assert (seen["name"], seen["art"], seen["ways"]) == ("Astravel arşivi", "astravel-arsiv", [])
    assert [person["name"] for person in seen["people"]] == ["Theano", "Nikos"]
    assert "Theano duruyor" in table.heard()[-1]


def test_a_chapter_without_a_picture_is_played_as_before(tmp_path, monkeypatch, request):
    request.addfinalizer(nook_for.cache_clear)
    monkeypatch.delitem(load_chapters()["yanan-rihtim"], "scene")
    nook_for.cache_clear()
    table = arrive(tmp_path, "yanan-rihtim", "Marhaal'a gidiyoruz.")
    assert screen(table) is None
    table.say("Etrafıma bakıyorum.")
    assert table.turns[-1].vision is None


# --- bakmak


def test_a_low_roll_shows_two_details_and_only_hints_at_the_rest(table):
    told = look(table, 3)
    details = SCENE["details"]
    assert all(d["know"] in told for d in details[:2]) and not any(d["know"] in told for d in details[2:])
    assert all(d["hint"] in told for d in details[2:])
    assert SEEN in table.heard()[-2] and SOUNDS in table.heard()[-2]
    assert details[4]["know"] not in json.dumps(screen(table), ensure_ascii=False)


@pytest.mark.parametrize("said", ["neler var burda", "Burada ne var?", "çevreyi kolaçan ediyorum", "etrafa bi bakıyım"])
def test_looking_is_understood_in_the_players_own_words(table, said):
    table.say(said)
    assert table.heard()[-1].startswith(SEEN) and table.view()["rules"]["check"]


def test_a_natural_twenty_shows_everything_and_the_place_is_searched_once(table):
    told = look(table, 20)
    assert all(d["know"] in told for d in SCENE["details"])
    table.say("Etrafıma bakıyorum.")
    assert not table.view()["rules"].get("check")


def test_following_a_hint_opens_the_detail_without_a_roll(table):
    look(table, 3)
    table.say("Pencereye bakıyorum.")
    assert table.heard()[-1] == SCENE["details"][4]["know"]


def test_the_dm_knows_the_hidden_detail_but_may_not_say_it(table):
    look(table, 3)
    turn = build_turn(table.store, table.scene, "onur", "Burada ters giden ne var?")
    assert len(turn.vision["fark_edilmeyen"]) == 3
    assert gives_away(turn, "Kalabalığın bir kolu arka sokağa dolanıyor.")
    assert not gives_away(turn, "Mavi cam bir an koyulaşıyor.")


# --- ipuçları ve karar bölümde kalır


def test_clues_and_the_decision_still_belong_to_the_chapter(table):
    table.say("Raftaki boşluğa bakıyorum.")
    assert "Eksik cilt" in table.heard()[-1]
    table.say("Nikos, elini neden sardın?")
    assert table.view()["rules"]["check"]
    table.check(20)
    assert "Merceği kimse kırmadı" in table.heard()[-1]
    # "Çıkıp" sözü masayı dışarı atmaz: karar önce gelir.
    table.say("Merdivene çıkıyorum, kalabalığa kenar notunu okuyorum.")
    assert "yüksek sesle okunuyor" in table.heard()[-1]
    assert [p["name"] for p in screen(table)["people"]] == ["Nikos"]
    table.say("Etrafıma bakıyorum.")
    assert table.heard()[-1].startswith("Raflar yerinde, uzun masanın başı boş.")
    assert "worker_theano" in table.store.chapters.stage(table.scene, player="onur").absent


# --- hazır yolun dışı


@pytest.mark.parametrize(
    "said",
    [
        "Pencereden dışarı çıkıyorum.",
        "Rafların arasından karanlığa doğru yürüyorum.",
        "Arşivden çıkıyorum.",
        "Merdivenlerden yukarı çıkıyorum.",
        "arka sokağa gidicem",
        "Kalabalığın arasına karışıp yukarı çıkıyorum.",
        "kalabalığın yanına gidiyorum",
        "kimse bakmazken arka kapıdan süzülüyorum",
    ],
)
def test_the_player_leaves_by_any_way_and_the_dm_builds_it(table, said):
    table.say(said)
    turn = table.turns[-1]
    assert turn.vision["kendi_yolu"] == said and turn.vision["hava"] == "gece"
    assert table.heard()[-1] == "DM anlatıyor."
    seen = screen(table)
    assert seen["off"] and seen["people"] == []
    if "sokağa" in said:
        assert (seen["art"], seen["name"], seen["framed"]) == ("dis-sokak", "Sokak arası", True)
    else:
        assert seen["art"] == "astravel-arsiv" and not seen["framed"]


@pytest.mark.parametrize(
    "said", ["Arşive dönüyorum.", "Geri dönüyorum.", "Theano'nun yanına dönüyorum.", "İçeri giriyorum."]
)
def test_the_way_back_is_open(table, said):
    table.say("Pencereden dışarı çıkıyorum.")
    table.say(said)
    assert not screen(table)["off"] and SCENE["again"] in table.heard()[-1]


@pytest.mark.parametrize(
    "said", ["Theano'nun yanına gidiyorum.", "Masaya yaklaşıyorum.", "Burada kalıyorum.", "Pencereden çıksam mı acaba?"]
)
def test_staying_in_the_room_is_not_leaving_it(table, said):
    table.say(said)
    assert not screen(table)["off"]


def test_only_the_one_who_walked_out_is_outside(table):
    table.say("Ben de buradayım.", "guest")
    table.say("Pencereden dışarı çıkıyorum.")
    assert screen(table)["off"] and not screen(table, "guest")["off"]
    assert "companion_melara" in table.store.chapters.stage(table.scene, player="onur").absent
    assert "companion_melara" not in table.store.chapters.stage(table.scene, player="guest").absent
    # Dışarıdaki raftaki cildi okuyamaz; içerideki okur.
    table.say("Raftaki boşluğa bakıyorum.")
    assert not table.store.chapters.state(table.scene)["clues"]
    before = len(table.view("guest")["messages"])
    table.say("Sessizce bekliyorum.")
    assert len(table.view("guest")["messages"]) == before
    table.say("Raftaki boşluğa bakıyorum.", "guest")
    assert table.store.chapters.state(table.scene)["clues"] == ["cilt"]
    assert any("Eksik cilt" in m["text"] for m in table.view("guest")["messages"])
    assert not any("Eksik cilt" in text for text in table.heard())


# --- DM


def test_companions_who_came_along_can_answer_but_are_not_on_the_picture(table):
    table.say("Melara, bu çizik ne zaman oldu?")
    turn = table.turns[-1]
    assert {"Theano", "Nikos", "Melara"} <= set(turn.vision["buradaki_kisiler"])
    assert "Kallis" not in turn.vision["buradaki_kisiler"]
    assert "Melara" not in [person["name"] for person in screen(table)["people"]]


def test_the_model_reads_the_room_and_is_told_not_to_fence_the_player(table):
    sent = []

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        reply = {
            "narration": "Mumun alevi yana yatıyor, dibindeki yağ bir an parlıyor.",
            "intent": "action",
            "target_id": None,
            "allow_attack": False,
        }
        return {"message": {"content": json.dumps(reply)}}

    dm = make_dm("fixture", chat)
    dm(build_turn(table.store, table.scene, "onur", "Mumun yanına çöküyorum."))
    assert sent[0]["hayal_ekrani"]["gorunen"] == SEEN and sent[0]["kurtulan_kisi"]
    table.say("Pencereden dışarı çıkıyorum.")
    dm(build_turn(table.store, table.scene, "onur", "Pencereden dışarı çıkıyorum."))
    assert "gidemezsin" in sent[-1]["hayal_ekrani_kapsami"] and "bulunulan_yer" not in sent[-1]
    assert sent[-1]["hayal_ekrani"]["buradaki_kisiler"] == [] and "kurtulan_kisi" not in sent[-1]


def test_the_table_goes_on_when_the_model_is_silent(table):
    table.say("Rafların arasından karanlığa yürüyorum.")
    assert fallback_decision(table.turns[-1]).narration in SCENE["off"]["go"]
    table.say("Arşive dönüyorum.")
    table.say("Theano, bu gece neden herkes öfkeli?")
    assert fallback_decision(table.turns[-1]).narration


def test_the_seat_leaves_no_trace_when_the_player_is_gone(table):
    table.say("Pencereden dışarı çıkıyorum.")
    table.store.vision.retire(table.scene, "onur", "eski-1")
    assert "onur" not in table.store.chapters.state(table.scene)["vision"]["where"]


def test_the_shared_lines_are_not_copied(table):
    assert nook_for("kirik-mercek")["small"] and nook_for("karanlik-gecit") is None


# --- öteki dört yer


#: Açılış, varış sözü, dışarı çıkan söz, dışarının resmi, içeride kalan söz.
ROADS = (
    ("buz-iskelesi", "Hrafnvik'e gidiyoruz.", "ormana dalıyorum", "dis-kis-orman", "ateşin başına oturuyorum"),
    ("yanan-rihtim", "Marhaal'a gidiyoruz.", "limana iniyorum", "dis-yangin-liman", "Ferzan'ın önüne geçiyorum"),
    ("kul-firtinasi", "Hollowspire'a gidiyoruz.", "kuleye doğru yürüyorum", "hollowspire", "arabanın altına giriyorum"),
    ("kok-kapisi", "Lethariel'e gidiyoruz.", "ağaçların arasına karışıyorum", "lethariel", "eşiğe oturuyorum"),
)


@pytest.mark.parametrize(("key", "road", "leaving", "art", "staying"), ROADS)
def test_every_place_is_seen_searched_left_and_found_again(tmp_path, key, road, leaving, art, staying):
    place = load_chapters()[key]["scene"]
    table = arrive(tmp_path, key, road)
    assert screen(table)["art"] == place["art"] and len(screen(table)["people"]) == 2
    told = look(table, 3)
    assert place["details"][0]["know"] in told and place["details"][4]["hint"] in told
    table.say(staying)
    assert not screen(table)["off"]
    table.say(leaving)
    assert screen(table)["off"] and screen(table)["art"] == art and screen(table)["framed"]
    table.say("Geri dönüyorum.")
    assert not screen(table)["off"] and place["again"] in table.heard()[-1]


# --- dışarının resmi


def test_the_dm_picks_the_picture_when_the_player_did_not_name_a_place(table):
    table.dm = "Mahzenin kapısı açılıyor; fıçıların arasında dar bir yol var."
    table.say("Pencereden dışarı çıkıyorum.")
    seen = screen(table)
    assert (seen["name"], seen["art"]) == ("Mahzen", "dis-mahzen")
    # Sonraki söz resmi değiştirmez: oyuncu hâlâ aynı yerdedir.
    table.dm = "Ormanın ağaçları, orman, orman."
    table.say("Bir süre bekliyorum.")
    assert screen(table)["art"] == "dis-mahzen"


def test_a_friend_who_follows_sees_the_same_place(table):
    table.say("Ben de buradayım.", "guest")
    table.dm = "Mahzenin kapısı açılıyor; fıçıların arasında dar bir yol var."
    table.say("Pencereden dışarı çıkıyorum.")
    assert screen(table, "guest")["art"] == "astravel-arsiv"
    table.say("Arkadaşımın yanına gidiyorum.", "guest")
    assert screen(table, "guest")["art"] == screen(table)["art"] == "dis-mahzen"
