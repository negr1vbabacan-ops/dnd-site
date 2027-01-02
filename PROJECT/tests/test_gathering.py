"""Buluşma: tanıtımdan sonra anlatılan yer, bekleyiş, o yere özgü olay ve olaya geçiş."""

import json
import re
from contextlib import suppress
from types import SimpleNamespace

import gathering
import pytest
from adventure import StoryState
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from dm_turn import build_turn
from eval_adapter import check_player_text
from ollama_dm import InvalidDMResponse, make_dm
from openings import load_openings, opening_text, person_name
from plot import load_plots
from recap import facts
from reflex import words
from srd52 import SKILLS
from test_intro import Room
from turn_notes import load_stranded
from voice_output import NARRATOR, voice_segments

BOOKS = gathering.load_gatherings()
SHOT_WORDS = 90
ENDS = {"crit", "success", "failure", "fumble", "pass"}


def every_line(book):
    return [
        *book["place"],
        book["crew"],
        book["wait"],
        *book["beats"],
        *(text for key, text in book["moment"].items() if key not in {"skill", "stake"}),
        book["turn"],
    ]


# ------------------------------------------------------------------ metin
def test_every_ordinary_opening_has_a_gathering():
    assert set(BOOKS) == set(load_openings()) - {"varnesk"}


@pytest.mark.parametrize("key", BOOKS)
def test_the_words_of_a_gathering_hold_together(key):
    book, opening = BOOKS[key], load_openings()[key]
    shots = gathering.first_text(opening, "Aradıkları biri var.", "Yolları bir handa kesişti.").split("\n\n")
    assert len(shots) == len(gathering.SHOTS)
    assert opening["region"] in shots[0] and book["name"] in shots[1]
    assert opening["start"]["guard"] in shots[2] and "bir handa" in shots[2]
    assert all(len(shot.split()) <= SHOT_WORDS for shot in shots)
    assert all(len(line.split()) <= SHOT_WORDS for line in every_line(book))
    assert not any(check_player_text(line) for line in every_line(book))
    *before, moment = book["beats"]
    assert "{" not in book["wait"] + "".join(before) + book["moment"]["held"] + book["moment"]["pass"] + book["turn"]
    assert "{name}" in moment and book["moment"]["skill"] in SKILLS
    assert set(book["moment"]) - {"skill", "stake", "held"} == set(book["deeds"]) == ENDS
    for end, deed in book["deeds"].items():
        assert "{place}" in deed and ("{name}" in deed) == (end != "pass")
        assert not check_player_text(deed.format(place=book["name"], name="Ysra"))
    people = {person["id"] for person in opening["entities"]}
    assert set(book["people"]) <= people and {opening["guard"], opening["companion"]} <= set(book["people"])
    for role in ("guard", "companion"):  # olayı anlatan kart bilgisi bekleyişe taşınmaz
        assert {"goal", "knows"} <= set(book["people"][opening[role]])


@pytest.mark.parametrize("key", BOOKS)
def test_nothing_before_the_turn_gives_the_event_away(key):
    book, stranded = BOOKS[key], load_stranded()[key]
    before = json.dumps({part: value for part, value in book.items() if part != "turn"}, ensure_ascii=False)
    assert words(stranded["name"]) not in words(before).split()
    assert load_plots()[key]["now"] not in before
    assert "mahsur" not in before
    assert BOOKS[key]["call"] in gathering.call(load_openings()[key])


def test_no_two_openings_share_their_event():
    """Altı sahne aynı kalıptan çıkmış durmasın: hiçbir cümle iki yerde geçmez."""
    seen = {}
    for key, book in BOOKS.items():
        for sentence in re.findall(r"[^.!?…“”]{25,}", " ".join(every_line(book))):
            assert seen.setdefault(words(sentence), key) == key, sentence


@pytest.mark.parametrize(
    "text, acts",
    [
        ("Ben dün gece buradaydım.", True),
        ("Hayır!", True),
        ("Buradaydım ben, nasıl geçmiş olabilirim?", True),
        ("Kimin sorduğunu görmedim.", True),
        ("Kadına bakıyorum ve o yapmadı diyorum.", True),
        ("Bu adam kim?", False),
        ("Selma, burada neler oluyor?", False),
        ("Kalabalığı izliyorum.", False),
        ("Bir şey demiyorum.", False),
        ("Yakamı kaldırıyorum.", False),
        ("Perception zarı atıyorum.", False),
        ("Devam edelim.", False),
        ("Arkadaşımla sohbet ediyorum.", False),
    ],
)
def test_only_stepping_in_opens_the_die(text, acts):
    assert gathering.steps_in(text) is acts


def test_a_rehearsal_can_skip_the_hall(monkeypatch):
    monkeypatch.setenv(gathering.GATHERING_ENV, "off")
    opening = load_openings()["karanlik-gecit"]
    assert gathering.first_text(opening) == opening_text(opening) and gathering.call(opening) == opening["errand"]


def test_the_varnesk_table_opens_as_before():
    opening = load_openings()["varnesk"]
    assert gathering.first_text(opening) == opening_text(opening)
    assert gathering.call(opening) == opening["errand"]


@pytest.mark.parametrize("key", BOOKS)
def test_every_picture_falls_back_to_one_we_have(key):
    for shot in ("yer", "kapi", "avlu", "kalabalik"):
        assert (gathering.ART / f"scene-{gathering.shot_art(BOOKS[key], shot)}.jpg").exists()


@pytest.mark.parametrize(
    "success, die, wanted", [(True, 20, "crit"), (True, 14, "success"), (False, 5, "failure"), (False, 1, "fumble")]
)
def test_the_moment_has_four_ends(success, die, wanted):
    assert gathering.moment_result(success, die) == wanted


def test_an_old_table_keeps_its_story():
    old = {key: value for key, value in StoryState().context().items() if key not in {"hall", "gathered", "deeds"}}
    story = StoryState(**old)
    assert not story.waiting and not story.gathered


# ------------------------------------------------------------------ masa
class Table(Room):
    def open(self, name="Ysra", opening="karanlik-gecit"):
        self.character(self.host, name)
        self.start()
        self.count = 0
        return self.alley(self.host)

    @property
    def scene(self):
        room = self.host.get("/api/state").json()["local_room"]["id"]
        with self.store._transaction() as db:
            scope = db.execute("SELECT scope FROM adventure_runs WHERE scope LIKE ?", (f"%{room}%",)).fetchone()[0]
        from game_store import Scene

        return Scene(*json.loads(scope))

    def say(self, text):
        self.count += 1
        reply = self.host.post("/api/scenes/alley/table", json={"request_key": f"m{self.count}", "text": text})
        assert reply.status_code == 200, reply.text
        return self.alley(self.host)

    def roll(self):
        self.count += 1
        reply = self.host.post("/api/scenes/alley/rules/check", json={"request_key": f"r{self.count}"})
        assert reply.status_code == 200, reply.text
        return self.alley(self.host)


TALK = ("Etrafıma bakıyorum.", "Bekliyorum.", "Duvara yaslanıyorum.", "Biraz bekliyoruz.")


@pytest.fixture
def table(tmp_path, monkeypatch):
    monkeypatch.setenv("VAELTHAR_OPENING", "karanlik-gecit")
    return Table(tmp_path / "a.sqlite")


def texts(view):
    return [message["text"] for message in view["messages"] if message["author"] == "dm"]


def test_the_table_opens_in_the_hall_not_in_the_event(table):
    view = table.open()
    book = BOOKS["karanlik-gecit"]
    assert view["title"] == book["name"] and view["adventure"]["message"].startswith(book["status"])
    assert "Bekliyorum" in view["adventure"]["message"]
    told = view["gathering"]
    assert told["live"] and [shot["text"] for shot in told["shots"]] == texts(view)[0].split("\n\n")
    assert told["id"] == view["messages"][0]["id"] and view["narration_parts"][str(told["id"])] == len(told["shots"])
    assert len(view["faces"]["parts"]) == len(told["shots"])
    assert table.host.get("/api/state").json()["local_moves"] == []
    assert load_stranded()["karanlik-gecit"]["who"].split()[-1] not in view["adventure"]["message"]


def test_the_dm_does_not_know_the_event_while_everyone_waits(table):
    table.open()
    turn = build_turn(table.store, table.scene, "onur", "Selma, burada neler oluyor?")
    assert turn.adventure is None and turn.hall["name"] == "Halkalı Değirmen"
    assert {entity.id for entity in turn.entities()} == {"guard_selma", "companion_darius", "worker_peddler"}
    known = json.dumps(
        [turn.hall, turn.npc_context, turn.happened, [str(entity) for entity in turn.entities()]], ensure_ascii=False
    )
    for spoiler in ("mahsur", "Haydut", "taşmak üzere", "içerideki yolcu", "Yolcuyu"):
        assert spoiler not in known


@pytest.mark.parametrize("key", BOOKS)
def test_the_prompt_of_the_wait_keeps_the_secret_and_fits_the_backup(tmp_path, monkeypatch, key):
    monkeypatch.setenv("VAELTHAR_OPENING", key)
    table, seen, opening = Table(tmp_path / "a.sqlite"), [], load_openings()[key]
    table.open()

    def chat(payload):
        seen.append(payload["messages"])
        reply = {"narration": "Kapı kapalı duruyor.", "intent": "open", "target_id": None, "allow_attack": False}
        return {"message": {"content": json.dumps(reply)}}

    dm = make_dm("mock", chat)
    guard, companion = (person_name(opening, opening[role]) for role in ("guard", "companion"))
    lines = (
        "Etrafıma bakıyorum, ne görüyorum?",
        f"{guard}, burada neler oluyor?",
        f"{companion}, bizden başka kim var?",
        "Burası neresi?",
        "Kapıyı zorluyorum.",
        "Kapağı kapatıyorum.",
        "Yolcuyu dışarı çekiyorum.",
    )
    for line in lines:
        with suppress(InvalidDMResponse):
            assert dm(build_turn(table.store, table.scene, "onur", line)).adventure_move is None
    assert len(seen) >= len(lines)
    trapped = load_stranded()[key]
    for rules, context in seen:
        asked = context["content"] + rules["content"].split("# " + BOOKS[key]["name"])[1]
        for spoiler in (trapped["look"], load_plots()[key]["now"], opening["status"], opening["scene"]):
            assert spoiler not in asked
        assert "mahsur" not in asked and BOOKS[key]["status"] in asked
        assert sum(len(item["content"]) for item in _groq_messages([rules, context])) <= GROQ_PROMPT_CHARS


def to_the_moment(table):
    """Masayı, olayın oyuncuya döndüğü ana kadar getirir."""
    for text in TALK:
        view = table.say(text)
    return view


def test_the_wait_walks_to_the_event_on_request(table):
    book, opening = BOOKS["karanlik-gecit"], load_openings()["karanlik-gecit"]
    table.open()
    table.say(TALK[0])
    assert book["beats"][0] not in texts(table.alley(table.host))
    view = table.say(TALK[1])
    assert texts(view)[-1] == book["beats"][0]
    view = [table.say(text) for text in TALK[2:]][-1]
    assert texts(view)[-1] == book["beats"][1].replace("{name}", "Ysra")
    assert table.store.rules.pending_check(table.scene, "onur") is None  # zar kendiliğinden düşmez
    known = build_turn(table.store, table.scene, "onur", "Bu adam kim?").hall["now"]
    assert book["moment"]["stake"] in known
    view = table.say("Ben dün gece bu avludaydım, Korvath'ı görmedim bile.")
    assert texts(view)[-1] == book["moment"]["held"]
    check = table.store.rules.pending_check(table.scene, "onur")
    assert check["skill"] == book["moment"]["skill"] and check["dc"] == gathering.MOMENT_DC and view["rules"]["check"]
    # Zar beklerken olay patlamaz, ikinci zar açılmaz.
    for line in ("Bir an duruyorum.", "Nefesimi tutuyorum.", "Dinliyorum.", "Bekliyorum."):
        view = table.say(line)
    assert view["gathering"]["live"] and texts(view).count(book["moment"]["held"]) == 1
    view = table.roll()
    assert texts(view)[-1] in [line.replace("{name}", "Ysra") for line in book["moment"].values()]
    story, _ = table.store.adventure.snapshot(table.scene)
    assert len(story.deeds) == 1 and "Ysra" in story.deeds[0]
    assert story.deeds[0] in build_turn(table.store, table.scene, "onur", "Selma?").hall["now"]
    table.say("Kemerimi sıkıyorum.")
    view = table.say("Devam edelim.")
    assert texts(view)[-1] == book["turn"] + "\n\n" + opening["scene"]
    assert view["title"] == opening["title"] and not view["gathering"]["live"]
    assert view["adventure"]["message"] == opening["status"]
    turn = build_turn(table.store, table.scene, "onur", "Selma, ne yapıyorsun?")
    assert turn.hall is None and turn.adventure.gathered
    assert any(book["name"] in line for line in turn.happened) and story.deeds[0] in turn.happened
    # Olay, eskisi gibi kendi yolunda ilerler.
    assert table.host.get("/api/state").json()["local_moves"]


@pytest.mark.parametrize("key", BOOKS)
def test_hall_waits_for_the_players_and_does_not_replay_an_old_request(tmp_path, monkeypatch, key):
    monkeypatch.setenv("VAELTHAR_OPENING", key)
    table, book = Table(tmp_path / "a.sqlite"), BOOKS[key]
    start = table.open()
    assert "Baldomar" in texts(start)[0]
    for phrase in ("Burası neresi?", "Etrafıma bakıyorum.", "Biraz bekleyelim mi?", "Duvara yaslanıyorum."):
        table.say(phrase)
    assert table.store.adventure.snapshot(table.scene)[0].hall == 0
    first = table.say("Bekliyorum.")
    assert texts(first)[-1] == book["beats"][0]
    if key == "yanan-rihtim":
        assert "Mezat sürüyor" not in first["adventure"]["message"]
    table.host.post("/api/scenes/alley/table", json={"request_key": "m5", "text": "Bekliyorum."}).raise_for_status()
    assert table.store.adventure.snapshot(table.scene)[0].hall == 1
    table.say("Bir süre bekliyorum.")
    table.say("Bu adam kim?")
    assert not table.store.adventure.snapshot(table.scene)[0].deeds
    assert not table.store.rules.pending_check(table.scene)
    resolved = table.say("Bekliyorum.")
    assert texts(resolved)[-1] == book["moment"]["pass"]
    assert book["status"] not in resolved["adventure"]["message"]
    assert not table.say("Devam edelim.")["gathering"]["live"]


@pytest.mark.parametrize("key", BOOKS)
def test_a_silent_table_still_sees_how_it_ends(tmp_path, monkeypatch, key):
    monkeypatch.setenv("VAELTHAR_OPENING", key)
    table, book = Table(tmp_path / "a.sqlite"), BOOKS[key]
    table.open()
    to_the_moment(table)
    view = [table.say(text) for text in ("Bir şey demiyorum.", "Bekliyorum.")][-1]
    assert texts(view)[-1] == book["moment"]["pass"]
    story, _ = table.store.adventure.snapshot(table.scene)
    assert story.deeds == [book["deeds"]["pass"].format(place=book["name"])] and story.waiting
    view = [table.say(text) for text in TALK[:2]][-1]
    assert texts(view)[-1].startswith(book["turn"])


def test_rolling_a_regular_die_does_not_decide_the_hall(table):
    table.open()
    to_the_moment(table)
    reply = table.host.post(
        "/api/scenes/alley/table",
        json={
            "request_key": "hall-perception",
            "text": "Perception zarı atıyorum.",
            "roll_target": "Salonun dışı",
            "roll_goal": "ayak seslerinin yönünü bulmak",
        },
    )
    assert reply.status_code == 200, reply.text
    check = table.store.rules.pending_check(table.scene, "onur")
    assert check["skill"] == "perception" and check.get("topic") != gathering.MOMENT
    table.roll()
    assert gathering.moment_open(table.store.adventure.snapshot(table.scene)[0], BOOKS["karanlik-gecit"])


def test_the_words_choose_the_skill(table):
    table.open()
    to_the_moment(table)
    table.say("Memuru tehdit ediyorum, o defteri dereye atarım.")
    assert table.store.rules.pending_check(table.scene, "onur")["skill"] == "intimidation"


@pytest.mark.parametrize("die, result", [(20, "crit"), (1, "fumble")])
@pytest.mark.parametrize("key", BOOKS)
def test_the_die_decides_the_moment(tmp_path, monkeypatch, key, die, result):
    monkeypatch.setenv("VAELTHAR_OPENING", key)
    table, book = Table(tmp_path / "a.sqlite"), BOOKS[key]
    table.open()
    to_the_moment(table)
    text = table.store.adventure.moment(table.scene, "onur", die == 20, die)
    assert text == book["moment"][result].replace("{name}", "Ysra") == texts(table.alley(table.host))[-1]
    table.store.adventure.moment(table.scene, "onur", True, 12)  # an bir kez biter
    assert len(table.store.adventure.snapshot(table.scene)[0].deeds) == 1


def test_moves_of_the_event_do_nothing_before_it_begins(table):
    table.open()
    scene, store = table.scene, table.store
    assert not store.adventure.decide(scene, "onur", 1, "Kapağı kapatıyorum!")
    with store._transaction(write=True) as db:
        store.adventure.propose(db, scene, "onur", 1, ("signal", "safe", False))
        store.adventure.combat(db, scene, "x")
    story, _ = store.adventure.snapshot(scene)
    assert story == StoryState(hall=0, deeds=[], leaving=[])


def test_a_fallen_crew_still_reaches_the_event():
    opening = load_openings()["kul-firtinasi"]
    assert gathering.turn_text(opening, able=False) == opening["errand"]
    assert person_name(opening, opening["companion"]) in gathering.turn_text(opening, able=True)


def test_the_voice_reads_one_paragraph_per_picture():
    scene = SimpleNamespace(session_id="karanlik-gecit", scene_id="alley")
    text = gathering.first_text(load_openings()["karanlik-gecit"])
    parts = gathering.chunks(text, scene)
    assert [part for part, _ in parts] == text.split("\n\n")
    assert "guard_selma" in {actor for actor, *_ in parts[-1][1]}  # Selma'nın sözü kendi sesiyle


def test_a_nameless_person_never_borrows_a_known_voice():
    """Memurun, çobanın ya da ihtiyarın sözü yanındaki tanıdık kişinin sesiyle ve yüzüyle gelmez."""
    known = {
        "karanlik-gecit": {"guard_selma", "companion_darius"},
        "yanan-rihtim": {"guard_nesvar", "companion_orlim", "worker_peddler"},
        "buz-iskelesi": {"guard_ingrun", "companion_halvard"},
        "kok-kapisi": {"guard_rhoswen", "companion_cadoch"},
        "kirik-mercek": {"guard_kallis", "companion_melara"},
        "kul-firtinasi": {"guard_ysald", "companion_morrick"},
    }
    strangers = {
        "Defter yanılmaz,",
        "Geldi,",
        "Bir dost.",
        "Satma,",
        "Karım biliyor,",
        "Kurtlar,",
        "Ağaç özür diliyor,",
        "Yaş daha,",
        "Altın ay neden kırık?",
        "Ben içtim,",
    }
    heard = set()
    for key, book in BOOKS.items():
        scene = SimpleNamespace(session_id=key, scene_id="alley")
        for line in every_line(book):
            for actor, said in voice_segments(line.replace("{name}", "Ysra"), scene):
                assert actor == NARRATOR or actor in known[key], (key, actor, said)
                if said in strangers and (key, said) != ("kul-firtinasi", "Yaş daha,"):  # orada Morrick söyler
                    heard.add(said)
                    assert actor == NARRATOR, (key, said)
    assert heard == strangers


def test_the_recap_names_the_hall_not_the_event(table):
    table.open()
    told = " ".join(facts(table.store, table.scene))
    assert "Draskeld" in told and "Yolcu içeride" not in told


def test_deleting_a_seat_takes_the_name_out_of_the_hall(table):
    table.open()
    scene, store = table.scene, table.store
    to_the_moment(table)
    store.adventure.moment(scene, "onur", True, 12)
    with store._transaction(write=True) as db:
        store.adventure.unname(db, scene, "onur")
    story, _ = store.adventure.snapshot(scene)
    told = [line["text"] for line in store.table_messages(scene, "dm") if line["channel"] != "table"]
    assert "Ysra" not in "".join([*story.deeds, *told])


def test_a_missing_picture_stays_at_the_same_place(tmp_path, monkeypatch):
    book = BOOKS["karanlik-gecit"]
    monkeypatch.setattr(gathering, "ART", tmp_path)
    assert {gathering.shot_art(book, shot) for shot in gathering.SHOTS} == {"alley"}
    for shot in ("yer", "avlu"):
        (tmp_path / f"scene-{book['art']}-{shot}.jpg").touch()
    assert [gathering.shot_art(book, shot) for shot in gathering.SHOTS] == [
        f"{book['art']}-{shot}" for shot in ("yer", "avlu", "avlu", "avlu")
    ]
