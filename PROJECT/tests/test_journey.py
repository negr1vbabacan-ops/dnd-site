"""Üçüncü bölüm: altı açılışın yolu Saltholm'da birleşir (``WORLDS/vaelthar/JOURNEY.json``)."""

import json

import eval_adapter
import pytest
from chapter_book import all_books, book_keys, load_chapters, load_journey, next_book
from dm_turn import build_turn
from ollama_dm import chapter_note
from player_intent import LOCALS, narration_oversteps, resolve
from recap import facts
from reflex import words
from test_story_after import PLAYED, Table, strings
from vision import _match

BOOK = load_journey()["saltholm"]
WAYS = [(key, choice) for key, played in PLAYED.items() for choice in played[3]]
CLOSING = {"yak": "Kâğıtları mangalda yakıyorum.", "gotur": "Sandığı yanımıza alıyorum."}


def close_first(path, key="karanlik-gecit", choice=None, table=None):
    """Açılışı ve ikinci bölümü bitirir."""
    table = table or Table(path, key)
    go, free, guarded, choices = PLAYED[key]
    table.finish_opening()
    table.go(go)
    state = lambda: table.store.chapters.state(table.scene)  # noqa: E731
    for _ in range(4):
        if state().get("turned"):
            break
        for said in (free, guarded):
            if not state().get("turned"):
                table.say(said)
            if table.store.rules.pending_check(table.scene):
                table.check(20)
    table.say(choices[choice or next(iter(choices))])
    assert state()["choice"] == (choice or next(iter(choices)))
    return table


def solve(table):
    """Saltholm'un iki ipucunu bulur; düğüm açılır."""
    table.say("Kara tahtaya bakıyorum.")
    table.say("Terazinin kefesini inceliyorum.")
    table.check(20)


def test_the_book_is_complete_and_public():
    assert set(BOOK["from"]) == set(load_chapters())
    for key, trace in BOOK["from"].items():
        assert set(trace) == {"iz", *(choice["id"] for choice in load_chapters()[key]["choices"])}
        assert all("Saltholm" in text for name, text in trace.items() if name != "iz")
    for text in strings(BOOK):
        assert not eval_adapter.check_player_text(text), text
    shown = [BOOK[field] for field in ("arrival", "problem", "idle", "turn")]
    shown += [c["text"] for c in BOOK["clues"] + BOOK["choices"]]
    shown += [text for trace in BOOK["from"].values() for text in trace.values()]
    for text in shown:
        assert not any(c.isdigit() for c in text) and not narration_oversteps(text), text
    place = BOOK["scene"]
    assert len(place["details"]) == 5 and set(place["after"]) == {choice["id"] for choice in BOOK["choices"]}
    assert {p["id"] for p in place["people"]} == {p["id"] for p in BOOK["people"]}
    for detail in place["details"]:
        assert _match(detail["tell"], words(detail["know"])), detail["id"]
        assert not _match(detail["tell"], words(" ".join((detail["hint"], place["sight"][0], BOOK["arrival"])))), detail


def test_nobody_on_the_road_shares_a_name_or_a_place():
    people = [person["id"] for book in all_books().values() for person in book["people"]]
    places = [book["scene"]["id"] for book in all_books().values() if "scene" in book]
    assert len(people) == len(set(people)) and len(places) == len(set(places))
    here = {words(alias) for person in LOCALS["saltholm"] for alias in (person.name, *person.aliases)}
    for key in load_chapters():
        assert not here & {words(alias) for person in LOCALS[key] for alias in (person.name, *person.aliases)}
        assert book_keys(key) == (key, "saltholm")
        assert (next_book(key, None), next_book(key, "saltholm")) == ("saltholm", None)


@pytest.mark.parametrize(("key", "choice"), WAYS)
def test_every_road_leads_to_saltholm_and_carries_what_happened(tmp_path, key, choice):
    table = close_first(tmp_path, key, choice)
    assert BOOK["from"][key][choice] in table.heard()[-1]
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    assert BOOK["arrival"] in table.heard()[-1]
    view = table.view()
    assert (view["title"], view["place"]) == (BOOK["title"], BOOK["place"])
    assert view["vision"]["art"] == "saltholm" and len(view["vision"]["people"]) == 2
    turn = build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.")
    here = {entity.id for entity in turn.entities()}
    assert {"worker_wenna", "worker_kelm"} <= here
    assert not here & {person["id"] for person in load_chapters()[key]["people"]}
    assert turn.stage.chapter["found"] == [] and turn.stage.chapter["ending"] is None
    solve(table)
    heard = " ".join(table.heard())
    assert BOOK["from"][key]["iz"] in heard and "sizin adlarınız yazıyor" in heard and "{" not in heard


@pytest.mark.parametrize("choice", CLOSING)
def test_saltholm_closes_in_two_ways_and_the_road_waits_there(tmp_path, choice):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    table.say(CLOSING[choice])
    assert "choice" not in table.store.chapters.state(table.scene)  # düğüm çözülmeden karar verilmez
    solve(table)
    table.say(CLOSING[choice])
    ending = next(item for item in BOOK["choices"] if item["id"] == choice)["text"]
    assert table.heard()[-1] == ending
    assert BOOK["scene"]["after"][choice]["again"]
    # Yazılmış yol burada biter: gitmek isteyen masa bölümü silmez, aynı metni yeniden duymaz.
    table.go("Yola çıkıyoruz.")
    state = table.store.chapters.state(table.scene)
    assert (state["book"], state["choice"], len(state["past"])) == ("saltholm", choice, 1)


def test_the_story_so_far_tells_both_chapters(tmp_path):
    table = close_first(tmp_path)
    first = load_chapters()["karanlik-gecit"]
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    told = json.dumps(facts(table.store, table.scene, "onur"), ensure_ascii=False)
    assert first["choices"][0]["text"][:60] in told and BOOK["problem"] in told
    chapter = table.store.chapters.stage(table.scene).chapter
    note = chapter_note("karanlik-gecit", chapter)
    assert first["choices"][0]["text"] in note and BOOK["turn"][:40] not in note


def test_the_road_waits_until_the_place_is_settled(tmp_path):
    table = Table(tmp_path)
    table.finish_opening()
    table.go(PLAYED["karanlik-gecit"][0])
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    assert "book" not in table.store.chapters.state(table.scene)


def test_days_on_the_road_heal_the_party_and_pass_the_time(tmp_path):
    table = close_first(tmp_path)
    with table.store._transaction(write=True) as db:
        for row in db.execute("SELECT player, data FROM rules_characters").fetchall():
            pc = json.loads(row["data"]) | {"hp": 1}
            db.execute("UPDATE rules_characters SET data=? WHERE player=?", (json.dumps(pc), row["player"]))
        before = table.store.world.minute(table.scene, db)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    with table.store._transaction() as db:
        rows = [json.loads(row["data"]) for row in db.execute("SELECT data FROM rules_characters")]
        assert table.store.world.minute(table.scene, db) - before == BOOK["travel"]
    assert all(pc["hp"] == pc["max_hp"] for pc in rows)


def test_the_last_paper_carries_the_names_the_players_gave(tmp_path):
    table = close_first(tmp_path)
    chapters, state = table.store.chapters, {"book": "saltholm"}
    assert "Üstünde Asel ve Bora yazıyor." in chapters.book(table.scene, state | {"names": ["Asel", "Bora"]})["turn"]
    assert "Üstünde Asel yazıyor." in chapters.book(table.scene, state | {"names": ["Asel"]})["turn"]


def test_a_check_left_open_on_the_road_does_not_break(tmp_path):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    assert "Üstünde" not in " ".join(table.heard()[-1:])
    with table.store._transaction(write=True) as db:
        table.store.chapters.learn(db, table.scene, "defter")
    assert table.store.chapters.state(table.scene)["clues"] == []


SPOKEN = {
    "yak": ("Hepsini ateşe veriyorum.", "Yakalım şunları.", "Sandığı alıp ateşe atıyorum.", "Kâğıtları parçalıyorum."),
    "gotur": (
        "Sandığa el koyuyoruz.",
        "Kâğıtları yakmak yerine yanımıza alıyoruz.",
        "Yakmayalım, hepsini götürelim.",
        "Belgeleri çantama koyuyorum.",
    ),
    None: (
        "Kâğıtlara yakından bakıyorum.",
        "Sandığa yaklaşıyorum.",
        "Onları yakalıyorum.",
        "Kâğıtları alıp bakıyorum.",
        "Kelm, bu kâğıtları neden saklıyorsun?",
        "Sandığı almıyoruz.",
        "Kâğıtları yaksak mı?",
    ),
}


def test_only_a_clear_word_decides_and_looking_never_does(tmp_path):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    solve(table)
    chapters = table.store.chapters
    state = chapters.state(table.scene)
    for choice, said in SPOKEN.items():
        for text in said:
            kind = resolve(text, ()).kind
            with table.store._transaction() as db:
                found = chapters._reads(db, table.scene, words(text), text, kind, state)
            assert (found[1].get("id") if found and found[0] == "choice" else None) == choice, text


def test_pity_for_the_birds_does_not_open_their_cage():
    stems = next(c for c in load_chapters()["yanan-rihtim"]["choices"] if c["id"] == "sal")["stems"]
    assert not _match(stems, words("Kuşlara acıyorum."))
    assert _match(stems, words("Kafesi açıyorum.")) and _match(stems, words("Kuşları salıyorum."))
