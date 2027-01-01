"""İlk dakika: tek oyuncuya tekil seslenilir, herkesin amacı anılır, kişiler konuşmadan önce tanıtılır."""

import json
import re

import gathering
import intro
import pytest
from adventure import StoryState
from dm_turn import build_turn
from fastapi.testclient import TestClient
from openings import load_openings, opening_text, person_name, public_opening
from test_gathering import Table, texts, to_the_moment
from test_intro import SECRET, Room, person

from game_store import Scene

OPENINGS, BOOKS = load_openings(), gathering.load_gatherings()
PLURAL = re.compile(
    r"\b(?:siz(?:i|e|in|den|de)?|ardınızdan|\w+(?:s[ıiuü]n[ıiuü]z|(?:[dt][ıiuü]|sa|se)n[ıiuü]z|(?:lar|ler)[ıi]n[ıi]z\w*"
    r"|(?:arka|yan|ön|tepe|alt|ard|ense|yüz|sırt|nefes|soluğu|ayağ|amac|arkadaş)[ıiuü]n[ıiuü]z\w*))\b",
    re.IGNORECASE,
)


def narrated(text):
    """NPC sözleri dışarıda: bir kalabalığa "siz" diyebilirler."""
    return re.sub(r"“[^”]*”", "", text)


def duo(tmp_path, first, second):
    room = Room(tmp_path / "a.sqlite", seats=2)
    guest = TestClient(room.app, base_url="http://localhost", headers={"origin": "http://localhost"})
    code = room.host.get("/api/state").json()["local_room"]["room_code"]
    guest.post("/?menu=join", data={"code": code}, follow_redirects=False)
    Room.join(guest)
    room.character(room.host, "Ysra", **first)
    room.character(guest, "Doran", **second)
    return room.start(guest, room.host)["messages"][0]["text"]


# ------------------------------------------------------------------ tekil ve çoğul
@pytest.mark.parametrize("key", OPENINGS)
def test_one_player_is_never_spoken_to_as_a_crowd(key):
    opening = OPENINGS[key]
    for text in (gathering.first_text(opening), opening_text(opening)):
        assert PLURAL.search(narrated(text))
        alone = gathering.alone(opening, text)
        assert not PLURAL.findall(narrated(alone)), alone
    assert not PLURAL.findall(" ".join(public_opening(Scene("vaelthar", "c", key, "alley"))["solo"].values()))


@pytest.mark.parametrize("key", OPENINGS)
def test_every_singular_form_belongs_to_a_living_sentence(key):
    told = opening_text(OPENINGS[key])
    told += OPENINGS[key]["start"]["culture"]
    assert all(many in told for many in OPENINGS[key]["solo"])
    if key in BOOKS:
        told = gathering.first_text(OPENINGS[key])
        assert all(many in told for many in BOOKS[key]["solo"])


@pytest.mark.parametrize("key", BOOKS)
def test_words_told_later_fit_any_number_of_players(key):
    """Olayın hazır metinleri kaç kişi oynadığını bilmez; bu yüzden anlatıcı kimseye "siz" demez."""
    book, opening = BOOKS[key], OPENINGS[key]
    later = [*book["beats"], *(v for k, v in book["moment"].items() if k != "skill"), book["turn"], opening["scene"]]
    assert not PLURAL.findall(narrated(" ".join(later)))


@pytest.mark.parametrize("key", OPENINGS)
def test_results_fit_any_number_of_players(key):
    assert not PLURAL.findall(narrated(" ".join(OPENINGS[key]["results"].values())))


@pytest.mark.parametrize("key", OPENINGS)
def test_the_table_itself_opens_in_the_singular(tmp_path, monkeypatch, key):
    monkeypatch.setenv("VAELTHAR_OPENING", key)
    room = Room(tmp_path / "a.sqlite")
    room.character(room.host, "Ysra", hook="Güç arıyorum.", secret=SECRET)
    told = room.start()["messages"][0]["text"]
    assert not PLURAL.findall(narrated(told)) and "Ysra için" in told
    assert "uçurum" not in told


def test_two_players_hear_the_plural_and_both_reasons(tmp_path, monkeypatch):
    monkeypatch.setenv("VAELTHAR_OPENING", "yanan-rihtim")
    told = duo(tmp_path, {"hook": "Güç arıyorum.", "secret": SECRET}, {"hook": "Bir ejderha görmek istiyorum."})
    assert "Amacınız" in told and "Mirzahar'dasınız" in told
    assert "Ysra için" in told and "güç arayışı" in told and "Bir ejderha görmek istiyorum." in told
    assert "uçurum" not in told and "[" not in told


# ------------------------------------------------------------------ kimse atlanmaz
@pytest.mark.parametrize("count", [2, 3, 4])
def test_nobody_is_left_out_of_the_reasons(count):
    hooks = [("Ysra", "Güç arıyorum."), ("Doran", "Bir “ejderha” görmek istiyorum.")]
    hooks += [("Mirel", ""), ("Kaeth", "Borcum var.")]
    cast = [person(name, hook, ()) for name, hook in hooks[:count]]
    told = intro.seeking(cast)
    assert all(name in told for name, _ in hooks[:count])
    assert "Bir ejderha görmek istiyorum." in told and "“" not in told  # tırnak NPC sesine gider


def test_a_long_reason_is_cut_and_a_silent_table_stays_silent():
    told = intro.seeking([person(hook="Denizin dibindeki " + "çok uzak ve karanlık " * 20 + "kente inmek.", notes=())])
    assert len(told) < 180 and told.endswith("…")
    assert intro.seeking([person(hook="", notes=()), person("Doran", "", ())]) == ""


# ------------------------------------------------------------------ kim, neden burada
@pytest.mark.parametrize("key", BOOKS)
def test_everyone_is_introduced_before_the_first_word(key):
    opening = OPENINGS[key]
    *_, crew, _ = gathering.first_text(opening).split("\n\n")  # ilk söz bundan sonraki paragraftadır
    for role in ("guard", "companion"):
        assert person_name(opening, opening[role]) in crew
    assert "Gezgin satıcı Baldomar" in crew
    assert not re.search(r"çanta|ad\w* (?:yaz|sor)|deftere yaz", opening["start"]["guard"])


@pytest.mark.parametrize("key", BOOKS)
def test_the_dm_knows_what_the_people_want(tmp_path, monkeypatch, key):
    monkeypatch.setenv("VAELTHAR_OPENING", key)
    table, opening = Table(tmp_path / "a.sqlite"), OPENINGS[key]
    table.open()
    guard = opening["guard"]
    turn = build_turn(table.store, table.scene, "onur", f"{person_name(opening, guard)}, derdin ne?")
    assert BOOKS[key]["people"][guard]["goal"] in json.dumps(turn.npc_context, ensure_ascii=False)
    assert "açık amacını kendi sözüyle söyler" in turn.hall["note"]


# ------------------------------------------------------------------ tempo
@pytest.mark.parametrize(
    "text",
    [
        "Insight atıp adamın niyetini anlamaya çalışıyorum.",
        "Perception zarı atıyorum, etrafı dinliyorum.",
        "Nesvar'a buranın balıklarını soruyorum.",
        "Nesvar'a selam veriyorum.",
        "Nesvar'la sohbet etmek istiyorum.",
        "Mesleğini merak ediyorum.",
        "Yüzüklü adamın ellerini inceliyorum.",
        "Burada neler oluyor",
    ],
)
def test_looking_and_chatting_do_not_end_the_moment(tmp_path, monkeypatch, text):
    monkeypatch.setenv("VAELTHAR_OPENING", "yanan-rihtim")
    assert not gathering.steps_in(text)
    table = Table(tmp_path / "a.sqlite")
    table.open()
    to_the_moment(table)
    table.say(text)
    if table.store.rules.pending_check(table.scene, "onur"):
        table.roll()
    story = table.store.adventure.snapshot(table.scene)[0]
    assert gathering.moment_open(story, BOOKS["yanan-rihtim"])


@pytest.mark.parametrize("end", ["crit", "success", "failure", "fumble", "pass"])
def test_the_status_line_follows_the_sale(end):
    book = BOOKS["yanan-rihtim"]
    deed = book["deeds"][end].format(place=book["name"], name="Ysra")
    for story in (StoryState(hall=1), StoryState(hall=2), StoryState(hall=2, deeds=(deed,))):
        line = story.public(OPENINGS["yanan-rihtim"])["message"]
        assert "Mezat sürüyor" not in line
    assert line.startswith(deed) and "biten işi sürdürme" in gathering.now(story, book)


def test_the_moment_still_opens_for_a_player_who_steps_in(tmp_path, monkeypatch):
    monkeypatch.setenv("VAELTHAR_OPENING", "yanan-rihtim")
    table = Table(tmp_path / "a.sqlite")
    table.open()
    to_the_moment(table)
    view = table.say("Nesvar, bu adam sandığın içini biliyor!")
    assert texts(view)[-1] == BOOKS["yanan-rihtim"]["moment"]["held"]
