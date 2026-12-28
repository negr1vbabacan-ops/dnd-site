"""Uzun hikâye: altı açılışın yolu Saltholm'da birleşir, Hallwyn, Aurelion ve Kalloros'tan Ilaurea'ya sürer (``WORLDS/vaelthar/JOURNEY.json``)."""

import json
from contextlib import suppress
from dataclasses import replace

import eval_adapter
import pytest
from chapter_book import all_books, book_keys, load_chapters, load_journey, next_book, trace
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from dm_turn import build_turn
from gathering import load_gatherings
from npc_profiles import speaker_note
from ollama_dm import InvalidDMResponse, chapter_note, make_dm
from player_intent import LOCALS, narration_oversteps, resolve
from recap import facts
from reflex import words
from test_srd52 import form
from test_story_after import PLAYED, Table, strings
from vision import _match

from room_app import SCENE_ART_FILES

BOOK, HALLWYN, AURELION, KALLOROS, ILAUREA = (
    load_journey()[key] for key in ("saltholm", "hallwyn", "aurelion", "kalloros", "ilaurea")
)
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


def settle_rival(table, said):
    """Silahlı rakip kararın yolunu keser; masa onu sözle vazgeçirir."""
    table.say(said)
    table.say("Vazgeç, bunun için ölmeye gerek yok.")
    table.check(20)


@pytest.mark.parametrize("key", load_journey())
def test_every_book_is_complete_and_public(key):
    book = load_journey()[key]
    roads = list(load_journey())
    for opening, first in load_chapters().items():
        before = load_journey()[roads[roads.index(key) - 1]] if key != roads[0] else first
        way = trace(key, opening)
        assert set(way) == {"iz", *(choice["id"] for choice in before["choices"])}
        assert all(book["place"].split()[0] in text for name, text in way.items() if name != "iz")
    for text in strings(book):
        assert not eval_adapter.check_player_text(text), text
    shown = [book[field] for field in ("arrival", "problem", "idle", "turn")]
    shown += [c["text"] for c in book["clues"] + book["choices"]]
    shown += [text for way in book["from"].values() for text in way.values()]
    for text in shown:
        assert not any(c.isdigit() for c in text) and not narration_oversteps(text), text
    assert "{iz}" in json.dumps(book["clues"]) and "{adlar}" in book["turn"]
    assert sum(clue["skill"] is None for clue in book["clues"]) == 1
    fields = {"tier", "gender", "look", "goal", "past", "voice", "worry", "cover", "tell", "warm", "cold", "knows"}
    assert all(fields <= person["card"].keys() for person in book["people"])
    place = book["scene"]
    assert f"scene-{place['art']}.jpg" in SCENE_ART_FILES
    assert len(place["details"]) == 5 and set(place["after"]) == {choice["id"] for choice in book["choices"]}
    assert {p["id"] for p in place["people"]} == {p["id"] for p in book["people"]}
    for detail in place["details"]:
        assert _match(detail["tell"], words(detail["know"])), detail["id"]
        assert not _match(detail["tell"], words(" ".join((detail["hint"], place["sight"][0], book["arrival"])))), detail


def test_nobody_on_the_road_shares_a_name_or_a_place():
    people = [person["id"] for book in all_books().values() for person in book["people"]]
    places = [book["scene"]["id"] for book in all_books().values() if "scene" in book]
    assert len(people) == len(set(people)) and len(places) == len(set(places))
    for key in load_chapters():
        names = [words(name) for road in book_keys(key) for p in LOCALS[road] for name in (p.name, *p.aliases)]
        assert len(names) == len(set(names))
        road = ["saltholm", "hallwyn", "aurelion", "kalloros", "ilaurea"]
        assert book_keys(key) == (key, *road)
        assert [next_book(key, now) for now in (None, *road)] == [*road, None]


@pytest.mark.parametrize(("key", "choice"), WAYS)
def test_every_road_leads_to_saltholm_and_carries_what_happened(tmp_path, key, choice):
    table = close_first(tmp_path, key, choice)
    assert trace("saltholm", key)[choice] in table.heard()[-1]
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
def test_saltholm_closes_in_two_ways_and_opens_the_road_to_hallwyn(tmp_path, choice):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    table.say(CLOSING[choice])
    assert "choice" not in table.store.chapters.state(table.scene)  # düğüm çözülmeden karar verilmez
    solve(table)
    settle_rival(table, CLOSING[choice])
    table.say(CLOSING[choice])
    ending = next(item for item in BOOK["choices"] if item["id"] == choice)["text"]
    assert table.heard()[-1] == ending + " " + trace("hallwyn", "karanlik-gecit")[choice]
    table.go("Manastıra doğru yola çıkıyoruz.")
    assert HALLWYN["arrival"] in table.heard()[-1]
    assert table.view()["vision"]["art"] == "hallwyn"
    assert [left["place"] for left in table.store.chapters.state(table.scene)["past"]][1:] == [BOOK["place"]]


END = {"oldu": "Oldu yaz.", "olmadi": "Olmadı."}


@pytest.mark.parametrize("choice", END)
def test_hallwyn_closes_in_two_ways_and_opens_the_road_to_aurelion(tmp_path, choice):
    table = close_first(tmp_path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    solve(table)
    settle_rival(table, CLOSING["yak"])
    table.say(CLOSING["yak"])
    table.go("Manastıra doğru yola çıkıyoruz.")
    table.say("Açık duran deftere bakıyorum.")
    assert trace("hallwyn", "karanlik-gecit")["iz"] in " ".join(table.heard())
    table.say("Kılavuz Perrin'e burada ne aradığını soruyorum.")
    table.check(20)
    assert table.heard()[-3].startswith(HALLWYN["turn"][:40])  # ardından Cassim ve ona karşı çıkan Varra
    assert table.heard()[-2:] == [HALLWYN["foe"]["enters"], HALLWYN["returns"]["*"]["stands"]]
    if choice in HALLWYN["foe"]["against"]:
        settle_rival(table, END[choice])
    table.say(END[choice])
    ending = next(item for item in HALLWYN["choices"] if item["id"] == choice)["text"]
    assert table.heard()[-1] == ending + " " + trace("aurelion", "karanlik-gecit")[choice]
    table.go("Aurelion'a doğru yola çıkıyoruz.")
    assert AURELION["arrival"] in table.heard()[-1] and table.view()["vision"]["art"] == "aurelion"
    assert [left["ending"] for left in table.store.chapters.state(table.scene)["past"]][-1] == ending


SEALED = {"kir": "Mührü kırıyorum.", "kefil": "Kefil oluyorum."}


def at_aurelion(path, key="karanlik-gecit", end="olmadi", table=None, before=lambda table: None):
    """Hallwyn'i kapatıp Aurelion'a varır; Cassim sözle vazgeçirilir. ``before``: yola çıkmadan hemen önce."""
    table = close_first(path, key, table=table)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    solve(table)
    settle_rival(table, CLOSING["yak"])
    table.say(CLOSING["yak"])
    table.go("Manastıra doğru yola çıkıyoruz.")
    table.say("Açık duran deftere bakıyorum.")
    table.say("Kılavuz Perrin'e burada ne aradığını soruyorum.")
    table.check(20)
    if end in HALLWYN["foe"]["against"]:
        settle_rival(table, END[end])
    table.say(END[end])
    before(table)
    table.go("Aurelion'a doğru yola çıkıyoruz.")
    return table


def solve_aurelion(table):
    table.say("Raflardaki kâğıtlara bakıyorum.")
    table.say("Nerian, eldivenlerini neden hiç çıkarmıyorsun?")
    table.check(20)


@pytest.mark.parametrize("choice", SEALED)
def test_aurelion_closes_in_two_ways_and_opens_the_road_to_kalloros(tmp_path, choice):
    table = at_aurelion(tmp_path, end="oldu")
    view = table.view()
    assert (view["title"], view["map"]["here"], len(view["vision"]["people"])) == (AURELION["title"], "aurelion", 2)
    table.say(SEALED[choice])
    assert "choice" not in table.store.chapters.state(table.scene)  # düğüm çözülmeden karar verilmez
    solve_aurelion(table)
    heard = " ".join(table.heard())
    assert trace("aurelion", "karanlik-gecit")["iz"] in heard and "Kefil satırında sizin adlarınız yazıyor" in heard
    assert table.heard()[-1] == AURELION["foe"]["enters"]  # ‘oldu’ yazdıran masanın ardından Cassim gelmez
    table.say(SEALED[choice])
    assert table.heard()[-1] == AURELION["foe"]["bars"]
    table.say("Lucan, vazgeç, kâğıttaki güne bak.")
    table.check(20)
    assert table.heard()[-1] == AURELION["foe"]["yields"]
    table.say(SEALED[choice])
    ending = next(item for item in AURELION["choices"] if item["id"] == choice)["text"]
    assert table.heard()[-1] == ending + " " + trace("kalloros", "karanlik-gecit")[choice]
    table.go("Kalloros'a doğru yola çıkıyoruz.")
    assert KALLOROS["arrival"] in table.heard()[-1] and table.view()["vision"]["art"] == "kalloros"


GIVEN = {"geri": "Camları aya kaldırıyorum.", "birak": "Camları Dünkü'ye bırakıyorum."}


def at_kalloros(path, key="karanlik-gecit", end="kir", yields=True, table=None, before=lambda table: None):
    """Aurelion'u kapatıp Kalloros'a varır. ``yields``: Lucan sözle vazgeçirildi mi, yoksa dövüşü kazandı mı?"""
    table = at_aurelion(path, key, end="oldu", table=table)
    solve_aurelion(table)
    table.say(SEALED[end])
    if yields:
        table.say("Lucan, vazgeç, kâğıttaki güne bak.")
        table.check(20)
    else:
        with table.store._transaction(write=True) as db:
            chapters = table.store.chapters
            chapters._save(db, table.scene, chapters._load(db, table.scene) | {"foe": "won"})
    table.say(SEALED[end])
    before(table)
    table.go("Kalloros'a doğru yola çıkıyoruz.")
    return table


def solve_kalloros(table):
    table.say("Masadaki camlara bakıyorum.")
    table.say("Dünkü, günleri neden söylüyorsun?")
    table.check(20)


@pytest.mark.parametrize("choice", GIVEN)
def test_kalloros_closes_in_two_ways_and_opens_the_road_to_ilaurea(tmp_path, choice):
    table = at_kalloros(tmp_path, yields=False)
    view = table.view()
    assert (view["title"], view["map"]["here"], len(view["vision"]["people"])) == (KALLOROS["title"], "kalloros", 2)
    table.say(GIVEN[choice])
    assert "choice" not in table.store.chapters.state(table.scene)  # düğüm çözülmeden karar verilmez
    solve_kalloros(table)
    heard = " ".join(table.heard())
    assert trace("kalloros", "karanlik-gecit")["iz"] in heard and "Etiketinde sizin adlarınız yazıyor" in heard
    assert table.heard()[-1] == KALLOROS["foe"]["enters"]  # kazanıp giden Lucan gelmez
    table.say(GIVEN[choice])
    if choice in KALLOROS["foe"]["against"]:
        assert table.heard()[-1] == KALLOROS["foe"]["bars"]
        table.say("Ione, camını bir kez dinle.")
        table.check(20)
        assert table.heard()[-1] == KALLOROS["foe"]["yields"]
        table.say(GIVEN[choice])
    ending = next(item for item in KALLOROS["choices"] if item["id"] == choice)["text"]
    assert table.heard()[-1] == ending + " " + trace("ilaurea", "karanlik-gecit")[choice]
    table.go("Ilaurea'ya doğru yola çıkıyoruz.")
    assert ILAUREA["arrival"] in table.heard()[-1] and table.view()["vision"]["art"] == "ilaurea"


TOLD = {"ver": "Bu akşamı çeşmeye veriyoruz.", "soyle": "Herkese gerçeği söylüyorum."}


def at_ilaurea(path, key="karanlik-gecit", end="geri", yields=True, table=None, before=lambda table: None):
    """Kalloros'u kapatıp Ilaurea'ya varır. ``yields``: Ione sözle vazgeçirildi mi, yoksa dövüşü kazandı mı?"""
    table = at_kalloros(path, key, yields=False, table=table)
    solve_kalloros(table)
    if yields:
        table.say("Ione, camını bir kez dinle.")
        table.check(20)
    else:
        with table.store._transaction(write=True) as db:
            chapters = table.store.chapters
            chapters._save(db, table.scene, chapters._load(db, table.scene) | {"foe": "won"})
    table.say(GIVEN[end])
    before(table)
    table.go("Ilaurea'ya doğru yola çıkıyoruz.")
    return table


def solve_ilaurea(table):
    table.say("Sofradaki davetiyelere bakıyorum.")
    table.say("Idwal, o yaprağı neden kapatıyorsun?")
    table.check(20)


@pytest.mark.parametrize("choice", TOLD)
def test_ilaurea_closes_in_two_ways_and_the_written_road_ends(tmp_path, choice):
    table = at_ilaurea(tmp_path, yields=False)
    view = table.view()
    assert (view["title"], view["map"]["here"], len(view["vision"]["people"])) == (ILAUREA["title"], "ilaurea", 2)
    table.say(TOLD[choice])
    assert "choice" not in table.store.chapters.state(table.scene)  # düğüm çözülmeden karar verilmez
    solve_ilaurea(table)
    heard = " ".join(table.heard())
    assert trace("ilaurea", "karanlik-gecit")["iz"] in heard and "Etiketinde sizin adlarınız yazıyor; cam ılık" in heard
    assert table.heard()[-1] == ILAUREA["foe"]["enters"]  # kazanıp kalan Ione gelmez
    table.say(TOLD[choice])
    if choice in ILAUREA["foe"]["against"]:
        assert table.heard()[-1] == ILAUREA["foe"]["bars"]
        table.say("Eirik, dinle, kaç sabahtır içmiyorsun.")
        table.check(20)
        assert table.heard()[-1] == ILAUREA["foe"]["yields"]
        table.say(TOLD[choice])
    assert table.heard()[-1] == next(item for item in ILAUREA["choices"] if item["id"] == choice)["text"]
    # Yazılmış yol burada biter: gitmek isteyen masa bölümü silmez, aynı metni yeniden duymaz.
    table.go("Yola çıkıyoruz.")
    state = table.store.chapters.state(table.scene)
    assert (state["book"], state["choice"], len(state["past"])) == ("ilaurea", choice, 5)


def test_eirik_fights_when_the_secret_is_told_twice(tmp_path):
    table = at_ilaurea(tmp_path, yields=False)
    solve_ilaurea(table)
    for _ in range(2):
        table.say(TOLD["soyle"])
    rules = table.view()["rules"]
    assert rules["combat"] and rules["foe"] == ILAUREA["foe"]["id"]
    assert "choice" not in table.store.chapters.state(table.scene)


def test_ione_fights_when_the_glass_is_raised_twice(tmp_path):
    table = at_kalloros(tmp_path, yields=False)
    solve_kalloros(table)
    for _ in range(2):
        table.say(GIVEN["geri"])
    rules = table.view()["rules"]
    assert rules["combat"] and rules["foe"] == KALLOROS["foe"]["id"]
    assert "choice" not in table.store.chapters.state(table.scene)


def test_the_watchman_fights_when_the_seal_is_reached_for_twice(tmp_path):
    table = at_aurelion(tmp_path, end="oldu")
    solve_aurelion(table)
    for _ in range(2):
        table.say(SEALED["kir"])
    rules = table.view()["rules"]
    assert rules["combat"] and rules["foe"] == AURELION["foe"]["id"]
    assert "choice" not in table.store.chapters.state(table.scene)


def at_saltholm(path):
    table = close_first(path)
    table.go("Saltholm'a doğru yola çıkıyoruz.")
    return table


def test_the_armed_rival_comes_late_warns_once_and_then_fights(tmp_path):
    foe = BOOK["foe"]
    table = at_saltholm(tmp_path)
    assert foe["id"] not in table.store.vision.present(table.scene, "onur")
    solve(table)
    assert table.heard()[-1] == foe["enters"] and foe["id"] in table.store.vision.present(table.scene, "onur")
    turn = build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.")
    assert foe["wants"] in turn.stage.chapter["rival"]
    table.say(CLOSING["yak"])
    assert table.heard()[-1] == foe["bars"] and not table.view()["rules"]["combat"]
    table.say(CLOSING["yak"])  # uyarıya rağmen
    rules = table.view()["rules"]
    assert rules["combat"] and rules["foe"] == foe["id"] and "choice" not in table.store.chapters.state(table.scene)
    for _ in range(12):
        if not (rules := table.view()["rules"])["combat"]:
            break
        seat, table.die, table.next = rules["turn"], 2, [20]
        table.say("Varra'ya saldırıyorum!", seat)
        table.post("/rules/strike", {}, seat).raise_for_status()
    assert table.held()[foe["id"]]["down"]  # bayıltıldı
    table.say(CLOSING["yak"])
    assert table.heard()[-1].startswith(BOOK["choices"][0]["text"][:40])


def test_two_refusals_end_the_talk_and_a_lost_fight_ends_the_quarrel(tmp_path):
    foe = BOOK["foe"]
    table = at_saltholm(tmp_path)
    solve(table)
    for _ in range(2):
        table.say("Varra, vazgeç, buna gerek yok.")
        table.check(1)
    table.say("Varra, vazgeç, buna gerek yok.")
    assert table.store.rules.pending_check(table.scene) is None
    table.say(CLOSING["yak"])
    table.say(CLOSING["yak"])
    scope = json.dumps(table.scene)
    with table.store._transaction(write=True) as db:  # masa yenildi, rakip ayakta
        data = json.loads(db.execute("SELECT data FROM rules_encounters WHERE scope=?", (scope,)).fetchone()["data"])
        db.execute("UPDATE rules_encounters SET data=? WHERE scope=?", (json.dumps(data | {"ended": True}), scope))
    table.say(CLOSING["yak"])
    assert foe["wins"] in table.heard() and foe["id"] not in table.store.vision.present(table.scene, "onur")
    assert table.store.chapters.state(table.scene)["choice"] == "yak"


@pytest.mark.parametrize("key", load_journey())
def test_every_rival_record_is_whole(key):
    book = load_journey()[key]
    foe = book["foe"]
    assert foe["id"] in {person["id"] for person in book["people"]}
    assert foe["against"] and set(foe["against"]) <= {choice["id"] for choice in book["choices"]}
    assert set(foe["lines"]) == {"stake", "weapon", "hurt", "missed", "bloodied", "strikes"}
    for field in ("enters", "bars", "yields", "refuses", "wins", "lead"):
        assert not any(c.isdigit() for c in foe[field]) and not narration_oversteps(foe[field]), field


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
    "saltholm": {
        "yak": (
            "Hepsini ateşe veriyorum.",
            "Yakalım şunları.",
            "Sandığı alıp ateşe atıyorum.",
            "Kâğıtları parçalıyorum.",
        ),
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
    },
    "hallwyn": {
        "oldu": (
            "Oldu yaz.",
            "Osanna, oldu diye yaz.",
            "Öldüğümüzü yazsın.",
            "Bizi ölü göster.",
            "Oldu.",
            "Yaz oldu.",
        ),
        "olmadi": (
            "Olmadı yaz.",
            "Oldu değil, olmadı yaz.",
            "Ölmedik diye yaz.",
            "Yaşadığımızı yazsın.",
            "Adımızı sil o defterden.",
            "Olmadı.",
        ),
        None: (
            "Ne oldu burada?",
            "Oldu diyelim.",
            "Oldu mu olmadı mı diye düşünüyorum.",
            "Bana ne oldu bilmiyorum.",
            "Oldu yazarsan ne olur?",
            "Bir şey yazma.",
            "Oldu yazma.",
            "Defterde ne yazıyor?",
            "Tamam, oldu, gidelim.",
            "Kim öldü, söyle.",
        ),
    },
    "aurelion": {
        "kir": (
            "Mührü kırıyorum.",
            "Kıralım şu mührü.",
            "Şu demir mührü yere çarpıyorum.",
            "Mührü alıp taşlara vuruyorum.",
            "Mührü parçalıyoruz.",
            "Bunu kıracağım.",
            "Kefil olmak yerine mührü kırıyoruz.",
        ),
        "kefil": (
            "Kefil oluyorum.",
            "Biz kefil oluruz.",
            "Hepsine kefil olalım.",
            "İmzalıyorum.",
            "Hükmü imzalayalım.",
            "Kefil satırına imzamı atıyorum.",
            "Mührü kırmayalım, kefil olacağız.",
            "Ben kefilim.",
        ),
        None: (
            "Mühre bakıyorum.",
            "Mührü kırmıyorum.",
            "Mührü kırarsak ne olur?",
            "Mührü kırsak mı?",
            "Mühürcünün kalbini kırıyorum.",
            "Kefil ne demek?",
            "Kefil olmam.",
            "Kefilim yok.",
            "Kim imzalamış bunu?",
            "Boş kâğıdı imzalıyorum.",
            "İmzalamıyorum.",
            "İmzayı inceliyorum.",
            "Onu yere vuruyorum.",
            "Hestera, sen de imzaladın mı?",
        ),
    },
    "kalloros": {
        "geri": (
            "Camları aya kaldırıyorum.",
            "Aya tutalım hepsini.",
            "Günleri geri veriyorum.",
            "Geri verelim.",
            "Günleri sahiplerine geri yolluyoruz.",
            "Herkese gününü geri veriyoruz.",
            "Bütün camları kırıyorum.",
            "Günleri serbest bırakıyoruz.",
        ),
        "birak": (
            "Camları Dünkü'ye bırakıyorum.",
            "Dünkü'ye veriyorum camları.",
            "Hepsini sana veriyoruz Dünkü.",
            "Günler onda kalsın.",
            "Dünkü'de kalsın.",
            "Günleri Dünkü'ye bırakalım, kimse satın alamasın.",
        ),
        None: (
            "Camlara bakıyorum.",
            "Bir camı ışığa tutuyorum.",
            "Boş camımızı kırıyorum.",
            "Camları kırmıyorum.",
            "Camları aya kaldırırsak ne olur?",
            "Günleri geri versek mi?",
            "Dünkü'ye bir soru soruyorum.",
            "Sana söz veriyorum Dünkü.",
            "Dünkü'ye ekmek veriyorum.",
            "Ona elimi uzatıyorum.",
            "Günleri geri vermeyelim.",
            "Camları Dünkü'ye bırakmayalım.",
            "Danae, bu günleri kim alıyor?",
            "Aya bakıyorum.",
        ),
    },
    "ilaurea": {
        "ver": (
            "Bu akşamı çeşmeye veriyoruz.",
            "Günümüzü veriyorum.",
            "Bizim günümüz sizin olsun.",
            "Al günümüzü Evadne.",
            "Camımızı doldurun, günümüzü alın.",
            "Camı dolduruyorum.",
            "Verelim günümüzü.",
            "En güzel günümüzü bu şehre bırakıyoruz.",
        ),
        "soyle": (
            "Herkese gerçeği söylüyorum.",
            "Meydana çıkıp her şeyi anlatıyorum.",
            "Evadne'nin sırrını açıklıyorum.",
            "Idwal, deftere yaz.",
            "Sırrı deftere yazıyoruz.",
            "Söyleyelim herkese.",
            "Bağırıyorum herkese, bu su çalıntı.",
            "Çeşmeyi kapatıyorum.",
        ),
        None: (
            "Çeşmeye bakıyorum.",
            "Sırrımı söylüyorum.",
            "Deftere sırrımı yazıyorum.",
            "Herkese selam veriyorum.",
            "Herkese kendi hikâyemi anlatıyorum.",
            "Evadne'ye gerçeği söylüyorum.",
            "Kimseye söylemiyorum.",
            "Herkese söylemeyelim.",
            "Herkese söylersek ne olur?",
            "Günümüzü vermiyoruz.",
            "Günümüzü alma.",
            "Günümüzü versek mi?",
            "Sana söz veriyorum Evadne.",
            "Camı kırıyorum.",
            "Deftere bakıyorum.",
            "Bir bardak su alıyorum.",
            "Defterde ne yazıyor?",
            "Bana ekmek ver.",
        ),
    },
}


@pytest.mark.parametrize("book", SPOKEN)
def test_only_a_clear_word_decides_and_looking_never_does(tmp_path, book):
    table = close_first(tmp_path)
    chapters = table.store.chapters
    state = {
        **chapters.state(table.scene),
        "book": book,
        "turned": True,
        "clues": ["tahta", "terazi", "defter", "perrin", "raf", "imza", "nerian", "cam", "gozlem", "dunku"]
        + ["sofra", "cesme", "idwal"],
    }
    state.pop("choice")
    for choice, said in SPOKEN[book].items():
        for text in said:
            kind = resolve(text, ()).kind
            with table.store._transaction() as db:
                found = chapters._reads(db, table.scene, words(text), text, kind, state)
            assert (found[1].get("id") if found and found[0] == "choice" else None) == choice, text


def test_pity_for_the_birds_does_not_open_their_cage():
    stems = next(c for c in load_chapters()["yanan-rihtim"]["choices"] if c["id"] == "sal")["stems"]
    assert not _match(stems, words("Kuşlara acıyorum."))
    assert _match(stems, words("Kafesi açıyorum.")) and _match(stems, words("Kuşları salıyorum."))


# ------------------------------------------------------------------ DM'e giden metin


OLD_WORDS = (
    "Kılıcıma Karayel adını verdim, çünkü onu ilk kez fırtınalı bir gecede, babamın eski ambarında çektim ve hiç bırakmadım.",
    "Bundan sonra tehlike görürsem iki kısa ıslık çalacağım, sen de fenerini söndürüp duvarın dibine çökeceksin, anlaştık.",
    "Atımı çeşmenin yanına bağladım, heybesinde kardeşim Elira'ya aldığım mavi yün atkı duruyor, kimse dokunmasın ona.",
    "Köprüyü kullanmayalım, dereden yürüyelim; bekçiler köprünün iki başını da tutmuştur, su bizi en fazla dize kadar ıslatır.",
)


#: Birlikte konuşan üç arkadaş: yedek modele hepsinin sözü sığmalı.
FRIENDS = (("guest", "Bora"), ("p3", "Mira"), ("p4", "Toran"))


@pytest.mark.parametrize(
    ("book", "mercy"),
    [("saltholm", False), ("saltholm", True), ("aurelion", False), ("aurelion", True)]
    + [("kalloros", False), ("kalloros", True), ("ilaurea", False), ("ilaurea", True)],
)
def test_the_backup_model_still_fits_when_the_road_is_long_and_the_characters_are_full(tmp_path, book, mercy):
    """Yerin en dolu anı: iki uzun hikâye, silahlı rakip, geri dönen eski rakip, geride kalan yol. Groq sınırı aşılırsa yedek susar."""
    table = Table(tmp_path)
    long_words = "yorgun bir demirci " * 10
    keys = ("look", "personality", "ideal", "flaw", "origin", "joy", "unfinished", "together", "hands_off")
    for seat, name in (("onur", "Asel"), ("guest", "Bora")):
        table.store.rules.create_character(table.scene, seat, form(name=name, homeland="mirzahar"))
        table.store.characters.save_backstory(
            table.scene,
            seat,
            story="Kumaş pazarında uzun uzun oyalandım. " * 150,
            hook=long_words,
            traits=dict.fromkeys(keys, long_words),
        )
    if book == "saltholm":
        if mercy:
            table.fight()
        close_first(tmp_path, table=table)
        table.go("Saltholm'a doğru yola çıkıyoruz.")
        solve(table)
        table.say(CLOSING["yak"])
        foe, worker, turn, reach = ("worker_varra", "Varra"), ("worker_wenna", "Wenna"), BOOK["turn"], CLOSING["yak"]
    elif book == "kalloros":
        # En uzun hâl: Lucan kötü döner, üç ipucu da bulunmuştur.
        bitter = lambda t: setattr(t, "die", 1)  # noqa: E731
        at_kalloros(tmp_path, end="kefil", yields=mercy, table=table, before=bitter)
        solve_kalloros(table)
        table.say("Gözlem defterini inceliyorum.")
        table.check(20)
        table.say(GIVEN["geri"])
        foe, worker, turn, reach = ("worker_ione", "Ione"), ("worker_danae", "Danae"), KALLOROS["turn"], GIVEN["geri"]
    elif book == "ilaurea":
        # En uzun hâl: Ione kötü döner, üç ipucu da bulunmuştur.
        bitter = lambda t: setattr(t, "die", 1)  # noqa: E731
        at_ilaurea(tmp_path, yields=mercy, table=table, before=bitter)
        solve_ilaurea(table)
        table.say("Çeşmenin dibini inceliyorum.")
        table.check(20)
        table.say(TOLD["soyle"])
        foe, worker, turn, reach = (
            ("worker_eirik", "Eirik"),
            ("worker_evadne", "Evadne"),
            ILAUREA["turn"],
            TOLD["soyle"],
        )
    else:
        # En uzun hâl: Cassim kötü döner, üç ipucu da bulunmuştur.
        bitter = lambda t: setattr(t, "die", 1)  # noqa: E731
        at_aurelion(tmp_path, end="olmadi" if mercy else "oldu", table=table, before=bitter)
        solve_aurelion(table)
        table.say("Masadaki defteri inceliyorum.")
        table.check(20)
        table.say(SEALED["kir"])
        foe, worker, turn, reach = (
            ("worker_lucan", "Lucan"),
            ("worker_hestera", "Hestera"),
            AURELION["turn"],
            SEALED["kir"],
        )
    assert table.store.chapters.state(table.scene)["foe"] == "barred"
    with table.store._transaction(write=True) as db:  # hikâyeli girişten gelen masa: buluşma da hatırlanır
        story = table.store.adventure.read(table.store.adventure._row(db, table.scene))
        deed = load_gatherings()["karanlik-gecit"]["deeds"]["fumble"].format(place="Halkalı Değirmen", name="Asel")
        table.store.adventure._keep(db, table.scene, replace(story, gathered=True, deeds=(deed,)))

    seen = []

    def chat(payload):
        seen.append(payload["messages"])
        reply = {"narration": "Lamba titriyor.", "intent": "open", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply)}}

    # Uzun bir masa: yakın pencereden düşmüş sözler de yedeğe sığmalı.
    for at in range(36):
        old = OLD_WORDS[at % len(OLD_WORDS)] if at < 12 else "Zemini yokluyorum."
        table.store.post_table_message(table.scene, "onur", f"eski{at}", old)
        table.store.post_table_message(table.scene, "dm", f"yanit{at}", f"Taş soğuk, {OLD_WORDS[at % 4].lower()}")

    dm = make_dm("mock", chat)
    lines = (
        "Kılıcımın adı neydi?",
        "Pelerinimi yelken niyetine gerip kılıcımla kapıyı zorluyorum.",
        "Etrafıma bakıyorum, ne görüyorum?",
        f"{foe[1]}, bunu neden yapıyorsun?",
        f"{worker[1]}, sana söz veriyorum, bunu düzelteceğim.",
        f"{worker[1]}, burası neresi, yakında hangi şehir var?",
        "Sessizce kapıya sızıyorum.",
        "Masaya vurup bağırıyorum: yalan söylüyorsunuz!",
        "Darius, sen burayı biliyor musun?",
        "Kulenin arasından geçip limana gidiyorum.",
        "Son gemimde kimse yoktu.",
    )
    mine = {"name": "Onur", "bond": "", "bond_npc": "", "lines": ("Gemim yandı, on iki adamım öldü. " * 6,) * 6}
    for fight in (False, True):
        if fight:
            table.say(reach)
            assert table.view()["rules"]["combat"]
        for line in lines:
            for check in (
                {"old_line": ("onur", OLD_WORDS[0]), "own_record": mine, "context_target": worker[0]},
                {"resolved_check": {"label": "Stealth (Dexterity)", "success": False}},
                {"together": tuple((seat, name, "Bence burada beklemeyelim. " * 6) for seat, name in FRIENDS)},
                {  # hepsi aynı anda: masa birlikte konuşurken geçmişle ilgili söz
                    "together": tuple((seat, name, "Bence burada beklemeyelim. " * 6) for seat, name in FRIENDS),
                    "old_line": ("onur", OLD_WORDS[0]),
                    "own_record": mine,
                    "context_target": worker[0],
                },
            ):
                with suppress(InvalidDMResponse):  # sahte cevabın kendisi önemli değil, giden metin ölçülür
                    dm(replace(build_turn(table.store, table.scene, "onur", line), **check))
    assert len(seen) >= 4 * len(lines)
    assert sum("birlikte_soylenenler" in messages[1]["content"] for messages in seen) >= len(lines)
    asked = " ".join(messages[1]["content"] for messages in seen)
    assert "karakterin_kaydi" in asked and "yer_degisimi" in asked
    for messages in seen:
        sent = _groq_messages(messages)
        assert sum(len(item["content"]) for item in sent) <= GROQ_PROMPT_CHARS
        rules, context = sent[0]["content"], json.loads(sent[1]["content"])
        assert f"{foe[1]} " in rules and " ne istiyor" in rules and turn.split("{adlar}")[0] in rules
        assert ("## Geri dönen" in rules) is mercy
        assert len(context.get("birlikte_soylenenler", FRIENDS)) == len(FRIENDS)
        assert "hands_off" in context["character_memory"]["current_character"]["traits"]
        assert context["earlier_in_scene_dialogue"], context["player_action"]
        assert {foe[0], worker[0]} <= {person["id"] for person in context["entities"]}


def test_the_companion_leaves_the_first_errand_behind(tmp_path):
    table = close_first(tmp_path)
    card = lambda: build_turn(table.store, table.scene, "onur", "Darius, ne düşünüyorsun?").npc_context["profiles"]  # noqa: E731
    darius = card()["companion_darius"]
    assert "Yolcuyu çıkar" not in darius["goal"] and "misbelief" not in darius
    assert "kapağın" not in " ".join(darius["knows"]) and darius["rhythm"] and darius["past"]
    note = speaker_note("Darius", darius)
    assert "yanlış:" not in note and "Selma" not in note
    (tmp_path / "yeni").mkdir()
    fresh = Table(tmp_path / "yeni")
    first = build_turn(fresh.store, fresh.scene, "onur", "Darius, ne düşünüyorsun?").npc_context["profiles"]
    assert "Yolcuyu çıkar" in first["companion_darius"]["goal"]
