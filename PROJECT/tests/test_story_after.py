"""Bayıltma ve esir, pazarlık, açılıştan sonraki bölüm, canlı dövüş cümleleri ve "geçen bölümde"."""

import json
import re

import bargain
import combat_prose
import eval_adapter
import pytest
import recap
from chapter_book import load_chapters, load_journey
from chapters import ENOUGH
from combat_intent import wants_blood
from dm_turn import Decision, build_turn, local_adventure_dm, local_moves
from fastapi.testclient import TestClient
from goods import price_words, wares
from npc_profiles import load_profiles
from ollama_dm import make_dm
from openings import load_openings
from player_intent import DEFAULT_TARGET, LOCALS, narration_oversteps
from reflex import words
from turn_notes import false_death

from game_store import GameStore, Scene
from room_app import create_app

OPENINGS, CHAPTERS = load_openings(), load_chapters()
BASE = "/api/scenes/alley"
BANDIT = OPENINGS["karanlik-gecit"]["enemy"]["name"]


class Table:
    """İki koltuklu masa; ``dm``: her çağrıda anlatı dönen sahte DM (yoksa yerel DM)."""

    def __init__(self, path, key="karanlik-gecit", seats=("onur",), dm=None, covers=False):
        self.die, self.next, self.turns, self.count = 20, [], [], 0
        self.store = GameStore(
            path / "game.sqlite",
            roll_d20=lambda: self.next.pop() if self.next else self.die,
            roll_die=lambda sides: sides,
        )
        self.scene = Scene("vaelthar", "masa", key, "alley")
        self.dm = dm

        def decide(turn):
            self.turns.append(turn)
            if self.dm is None:
                return local_adventure_dm(turn)
            return Decision(self.dm(turn) if callable(self.dm) else self.dm, covers=covers and bool(turn.together))

        app = create_app(
            self.store,
            {"onur": "a", "guest": "b"},
            decide=decide if dm else local_adventure_dm,
            room_scope=self.scene,
            adventure=True,
        )
        self.app, self.players = app, {}
        for seat in seats:
            self.sit(seat)

    def sit(self, seat):
        client = TestClient(self.app, base_url="http://localhost")
        client.post("/api/join", json={"code": "a" if seat == "onur" else "b"}).raise_for_status()
        self.players[seat] = client

    def go(self, text):
        """İki koltuk da yola çıkmak ister."""
        self.say(text)
        if "guest" not in self.players:
            self.sit("guest")
        self.say(text, "guest")

    def post(self, path, body, seat="onur"):
        self.count += 1
        return self.players[seat].post(BASE + path, json={"request_key": f"k{self.count}", **body})

    def say(self, text, seat="onur"):
        reply = self.post("/table", {"text": text}, seat)
        assert reply.status_code == 200, reply.text
        return reply.json()

    def view(self, seat="onur"):
        return next(s for s in self.players[seat].get("/api/state").json()["scenes"] if s["id"] == "alley")

    def heard(self):
        return [m["text"] for m in self.view()["messages"] if m["author"] == "dm"]

    def check(self, die):
        self.die = die
        reply = self.post("/rules/check", {})
        assert reply.status_code == 200, reply.text
        return reply.json()

    def strike(self):
        """Oyuncunun zarı yirmi, karşılığınki iki gelir."""
        self.die, self.next = 2, [20]
        reply = self.post("/rules/strike", {})
        assert reply.status_code == 200, reply.text
        return reply.json()["text"]

    def fight(self, said="Saldırıyorum!"):
        """Rakip yere düşene kadar aynı sözle vurur."""
        self.die = 2
        for _ in range(8):
            self.say(said)
            last = self.strike()
            if not self.view()["rules"]["combat"]:
                return last
        raise AssertionError("dövüş bitmedi")

    def finish_opening(self):
        self.die = 20
        for text, (step, *_rest) in local_moves(self.scene).items():
            if step == "withdraw":
                continue
            self.say(text)
            if action := self.view()["adventure"].get("check_action"):
                self.post("/adventure-check", {"action_id": action}).raise_for_status()
        assert self.store.adventure.snapshot(self.scene)[0].ending == "rescued"

    def held(self):
        return self.store.captives.visible(self.scene, None)


@pytest.fixture
def table(tmp_path):
    return Table(tmp_path)


# ------------------------------------------------------------------ bayıltma


@pytest.mark.parametrize(
    ("text", "kills"),
    [
        ("Hayduda saldırıyorum!", False),
        ("Kılıcımı savuruyorum", False),
        ("Haydudu öldürüyorum", True),
        ("Boğazını kesiyorum", True),
        ("Onun işini bitiriyorum", True),
        ("Öldürmeden yere seriyorum", False),
        ("Onu öldürmüyorum, bayıltıyorum", False),
        ("Yoksa seni öldürürüm", False),
    ],
)
def test_only_plain_words_mean_death(text, kills):
    assert wants_blood(text) is kills


def test_a_melee_blow_knocks_out_and_the_player_decides_the_rest(table):
    last = table.fight()
    assert "nefes" in last or "yaşıyor" in last
    assert table.held()[DEFAULT_TARGET]["down"]
    assert not table.store.known_deaths(table.scene, ("onur",))
    assert table.store.combat_status(table.scene, "onur")[DEFAULT_TARGET] == 0
    assert table.store.recover(table.scene) == 1  # hareket zinciri bir canla tutarlı
    turn = build_turn(table.store, table.scene, "onur", "Hayduda bakıyorum.")
    foe = next(entity for entity in turn.entities() if entity.id == DEFAULT_TARGET)
    assert "baygın" in foe.state and turn.unconscious == {DEFAULT_TARGET}


def test_saying_you_kill_kills(table):
    table.fight("Haydudu öldürüyorum!")
    assert DEFAULT_TARGET in table.store.known_deaths(table.scene, ("onur",)) and not table.held()


def test_the_unconscious_can_be_finished_only_on_purpose(table):
    table.fight()
    table.say("Haydudun yanına çömeliyorum.")
    table.say("Hayduda vuruyorum.")
    table.say("Halatı kayaya bağlıyorum.")
    assert not table.held()[DEFAULT_TARGET]["bound"]
    assert not table.store.known_deaths(table.scene, ("onur",))
    table.say("Haydudun boğazını kesiyorum.")
    assert DEFAULT_TARGET in table.store.known_deaths(table.scene, ("onur",))
    assert table.view()["events"][-1]["text"]


def test_bind_wake_and_question_the_captive(table):
    table.fight()
    table.say("Haydudu iple bağlıyorum.")
    assert table.held()[DEFAULT_TARGET]["bound"]
    assert not table.store.adventure.snapshot(table.scene)[0].secure  # kurtarma halatı bağlanmadı
    table.say("Haydudu ayıltıyorum.")
    minute = table.store.world.minute(table.scene)
    table.check(1)
    assert table.held()[DEFAULT_TARGET]["down"] and table.store.world.minute(table.scene) == minute + 10
    table.say("Haydudu ayıltıyorum.")
    table.check(15)
    assert not table.held()[DEFAULT_TARGET]["down"]
    table.say("Haydut, seni buraya kim gönderdi?")
    assert table.view()["rules"]["check"]
    assert table.check(1)["success"] is False
    assert table.store.rules.pending_check(table.scene) is None and not table.held()[DEFAULT_TARGET]["talked"]
    table.say("Haydut, konuş! Kim gönderdi seni? Anlatırsan serbest bırakacağım.")
    check = table.store.rules.pending_check(table.scene)
    assert (check["dc"], check["advantage"], check["skill"]) == (11, True, "persuasion")
    table.check(15)
    assert table.held()[DEFAULT_TARGET]["talked"]
    lead = CHAPTERS["karanlik-gecit"]["captive"]["lead"]
    known = table.store.memory.retrieve(table.scene, "Hanno kapı", viewers=("onur",), budget=2000)
    assert any(lead in record.content for record in known)
    assert table.store.chapters.state(table.scene)["clues"] == ["can"]
    table.say("Haydut, başka ne biliyorsun?")
    assert table.store.rules.pending_check(table.scene) is None  # bir kez anlatır


def test_the_unconscious_come_round_after_a_short_rest(table):
    table.fight()
    table.store.world.advance(table.scene, "rest", 60)
    assert not table.held()[DEFAULT_TARGET]["down"]
    assert table.store.combat_status(table.scene, "onur")[DEFAULT_TARGET] == 1
    assert table.store.npc_can_speak(table.scene, DEFAULT_TARGET)


def test_the_story_never_buries_the_living():
    text = 'Haydut öldü. Göğsü oynamıyor. "Öldü mü?" diye soruyor Selma. Yerde öldürücü bir sessizlik var.'
    assert false_death(text, ["Haydut"]) == ["Haydut öldü."]
    assert false_death(text, []) == []


# ------------------------------------------------------------------ dövüş anlatımı


def test_blows_do_not_repeat_and_never_command_the_player():
    scene = Scene("vaelthar", "masa", "karanlik-gecit", "alley")
    foe = {"name": BANDIT, "object": "Haydut'u"}
    for hit in (True, False):
        told = [
            combat_prose.player_blow(scene, DEFAULT_TARGET, foe, n, hit=hit, critical=False, hp=9, was=12, top=12)
            for n in range(4)
        ]
        assert len(set(told)) == 4
    everything = [json.dumps(value, ensure_ascii=False) for value in combat_prose.fight_lines().values()]
    for name in ("HIT", "CRIT", "MISS", "FIRE_HIT", "FIRE_MISS", "DOWN", "DEAD", "FOE_HIT", "FOE_MISS", "CLOSER"):
        everything += getattr(combat_prose, name)
    for text in everything:
        assert not eval_adapter.check_player_text(text) and not any(c.isdigit() for c in text), text
        assert not narration_oversteps(text.format(f="A", o="A'yı", p="B", w="C") if "{f}" in text else text), text
    assert set(combat_prose.fight_lines()) == set(OPENINGS)


def test_the_engine_line_reaches_the_table_only_when_the_model_is_silent(tmp_path):
    table = Table(tmp_path, dm=lambda turn: "Haydut sendeleyip geri çekiliyor." if not turn.resolved_action else "")
    table.die = 2
    table.say("Saldırıyorum!")
    before = len(table.heard())
    text = table.strike()
    assert table.heard()[before:] == [text]
    assert "Hamle isabet etti" not in text
    assert BANDIT in table.turns[-1].foe_note


# ------------------------------------------------------------------ pazarlık


@pytest.mark.parametrize(
    ("said", "offer"),
    [
        ("iki marka olur mu", 20),
        ("on beş chime vereyim", 15),
        ("bir buçuk mark", 15),
        ("yarı fiyatına bırak", 20),
        ("üçe bırak", 30),
        ("yirmi beşe bırak", 25),
        ("bir bakayım şuna", None),
    ],
)
def test_offers_are_understood(said, offer):
    assert bargain.offered(words(said), 40) == offer


def knife(table):
    with table.store._transaction() as db:
        return table.store.goods.price(db, table.scene, "onur", "star_knife")


def test_haggling_is_rolled_and_the_agreed_price_is_paid_and_refunded(table):
    asking = wares()["star_knife"]["price"]
    table.say("Baldomar, bıçak kaça?")
    assert price_words(asking) in table.heard()[-1]
    table.say("Baldomar, bıçak çok pahalı, biraz indirim yap.")
    check = table.store.rules.pending_check(table.scene)
    assert (check["skill"], check["dc"]) == ("persuasion", bargain.DC)
    table.check(15)
    agreed = knife(table)
    assert agreed == round(asking * 0.7)
    purse = table.view()["goods"]["purse"]
    assert "çıktı" in table.say("Baldomar, bıçağı alıyorum.")["roll_note"]
    assert table.view()["goods"]["purse"] != purse
    with table.store._transaction() as db:
        assert table.store.goods.purse(db, table.scene, "onur") == 60 - agreed


def test_a_merchant_loses_patience_and_laughs_at_insults(table):
    asking = wares()["star_knife"]["price"]
    table.say("Baldomar, bıçağa beş chime vereyim.")
    assert table.store.rules.pending_check(table.scene) is None and "gülüyor" in table.heard()[-1]
    for _ in range(2):
        table.say("Baldomar, bıçak için indirim yap.")
        assert table.check(1)["success"] is False
    table.say("Baldomar, bıçak için indirim yap.")
    assert table.store.rules.pending_check(table.scene) is None
    assert any("kapandı" in line for line in table.heard()[-2:])  # ardından sahne kendi yoluna gider
    assert knife(table) == asking
    table.say("Baldomar, bıçağa dört mark vereyim.")  # isteneni veren her zaman alır
    assert "anlaştınız" in table.heard()[-1]


def test_a_price_the_model_made_up_never_reaches_the_table(tmp_path):
    table = Table(tmp_path, dm='Baldomar bıçağı parlatıyor. "Sana özel, yedi chime!"')
    table.say("Baldomar, bıçak ne kadar?")
    assert "yedi chime" not in table.heard()[-1] and price_words(wares()["star_knife"]["price"]) in table.heard()[-1]


# ------------------------------------------------------------------ açılıştan sonraki bölüm


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


@pytest.mark.parametrize("key", CHAPTERS)
def test_every_chapter_is_complete_and_public(key):
    book = CHAPTERS[key]
    assert set(book["hook"]) == {"rescued", "withdrawn", "flooded"}
    assert len(book["people"]) == 2 and len(book["choices"]) == 2 and len(book["clues"]) == ENOUGH + 1
    assert sum(clue["skill"] is None for clue in book["clues"]) == 1
    assert book["captive"]["gives"] in {clue["key"] for clue in book["clues"]}
    assert re.search(rf"\b(?:{book['captive']['keys']})", words(book["captive"]["lead"]))
    for text in strings(book):
        assert not eval_adapter.check_player_text(text), text
    shown = [book[field] for field in ("arrival", "problem", "idle", "turn")]
    shown += [*book["hook"].values(), *(c["text"] for c in book["clues"] + book["choices"])]
    for text in shown:
        assert not any(c.isdigit() for c in text) and not narration_oversteps(text), text
    names = [alias for person in OPENINGS[key]["entities"] for alias in (person["name"], *person["aliases"])]
    new = [words(alias) for person in LOCALS[key] for alias in (person.name, *person.aliases)]
    assert len(new) == len(set(new)) and not set(new) & set(map(words, names))
    cards = load_profiles()
    fields = {"tier", "gender", "look", "goal", "past", "voice", "worry", "cover", "tell", "warm", "cold", "knows"}
    assert all(fields <= cards[person["id"]].keys() for person in book["people"])


#: Her köşenin bir oyuncunun ağzından çıkabilecek akışı: iki ipucu ve iki ayrı karar.
PLAYED = {
    "karanlik-gecit": (
        "Korvath kapısına gidiyoruz.",
        "Yazıcının defterine bakıyorum.",
        "Çanın tokmağını inceliyorum.",
        {"can": "Keçeyi söküp çanı çalıyorum.", "hanno": "Hanno'ya yardım ediyorum, kimseye söylemeyeceğim."},
    ),
    "buz-iskelesi": (
        "Hrafnvik'e doğru yola çıkıyoruz.",
        "Tüpteki mesajı okuyorum.",
        "Ambardaki çuvallara bakıyorum.",
        {"salon": "Herkese gerçeği anlatıyorum.", "grimar": "Grimar'a bir gün süre veriyorum."},
    ),
    "kok-kapisi": (
        "Lethariel yoluna gidiyoruz.",
        "Şeritlerin boyasına bakıyorum.",
        "Pınarın suyunu inceliyorum.",
        {"kok": "Kökün kesiğini bezle sarıyorum.", "ilac": "Gwenlla'ya ilacı tamamlaması için yardım ediyorum."},
    ),
    "kirik-mercek": (
        "Arşive gidiyoruz.",
        "Raftaki boşluğa bakıyorum.",
        "Kırık camı inceliyorum.",
        {"oku": "Kalabalığa kenar notunu okuyorum.", "theano": "Theano'ya itiraf etmesi için fırsat veriyorum."},
    ),
    "yanan-rihtim": (
        "Kuş çarşısına gidiyoruz.",
        "Yük listesine bakıyorum.",
        "Boş kafesleri inceliyorum.",
        {"sal": "Kuşları serbest bırakıyorum.", "konsey": "Sandığı konseye götürüyorum."},
    ),
    "kul-firtinasi": (
        "Kervanla yola çıkıyoruz.",
        "Ayak izini takip ediyorum.",
        "Su tulumlarını inceliyorum.",
        {"al": "Dedek'i arabaya bindiriyorum.", "birak": "Dedek'e su ve harita bırakıyorum."},
    ),
}


@pytest.mark.parametrize(("key", "choice"), [(key, c) for key, played in PLAYED.items() for c in played[3]])
def test_each_corner_goes_on_in_its_own_way(key, choice, tmp_path):
    table, book, opening = Table(tmp_path, key), CHAPTERS[key], OPENINGS[key]
    go, free, guarded, choices = PLAYED[key]
    table.say(go)
    assert not table.store.chapters.state(table.scene).get("there")  # önce açılış biter
    table.finish_opening()
    assert book["hook"]["rescued"] in table.store.adventure.snapshot(table.scene)[0].ending_text
    table.go(go)
    assert table.heard()[-1] == book["arrival"]
    view = table.view()
    assert (view["title"], view["place"], view["target_fallen"]) == (book["title"], book["place"], False)
    turn = build_turn(table.store, table.scene, "onur", "Etrafıma bakıyorum.")
    here = {entity.id for entity in turn.entities() if entity.id not in turn.fallen_npcs}
    assert here == {opening["companion"], "worker_peddler", *(person["id"] for person in book["people"])}
    assert turn.stage.chapter["found"] == [] and book["turn"] not in json.dumps(turn.stage.chapter, ensure_ascii=False)
    table.say(choices[choice])
    assert "choice" not in table.store.chapters.state(table.scene)  # düğüm çözülmeden karar verilmez
    if not table.store.rules.pending_check(table.scene):
        table.say(free)
        assert book["clues"][0]["text"] in table.heard()
        table.say(guarded)
    assert table.store.rules.pending_check(table.scene)["dc"] == 12
    table.check(1)
    if book["clues"][0]["text"] not in table.heard():
        table.say(free)
    table.say(guarded)
    assert table.store.rules.pending_check(table.scene)["dc"] in {10, 12}
    table.check(20)
    assert table.heard()[-1] == book["turn"]
    table.say(choices[choice])
    ending = next(item for item in book["choices"] if item["id"] == choice)["text"]
    ending += " " + load_journey()["saltholm"]["from"][key][choice]  # sonraki yere götüren iz
    assert table.heard()[-1] == ending and table.view()["adventure"]["message"] == ending
    fact = table.store.memory.retrieve(table.scene, book["title"], viewers=("onur",), budget=4000)
    assert any(ending[:80] in record.content for record in fact)


def to_the_turn(tmp_path, key):
    """Bölümün düğümüne kadar oynanmış masa: bundan sonraki söz kararı verebilir."""
    table = Table(tmp_path, key)
    go, free, guarded, _ = PLAYED[key]
    table.finish_opening()
    table.go(go)
    table.say(free)
    table.say(guarded)
    table.check(20)
    assert table.store.chapters.state(table.scene).get("turned")
    return table


@pytest.mark.parametrize(
    ("said", "choice"),
    [
        ("Thyra'ya yalan söylüyorum: ambarda her şey yerinde.", None),
        ("Salonda Thyra'ya yalan söylüyorum.", None),
        ("Herkese yalan söyleyeceğim.", None),
        ("Thyra'ya adımı söylüyorum.", None),
        ("Thyra'ya gerçeği söylüyorum.", "salon"),
        ("Grimar'ın yaptığını Thyra'ya anlatıyorum.", "salon"),
        ("Herkese Grimar'ın yalan söylediğini anlatıyorum.", "salon"),
    ],
)
def test_a_lie_to_thyra_does_not_decide_the_chapter(said, choice, tmp_path):
    table = to_the_turn(tmp_path, "buz-iskelesi")
    table.say(said)
    assert table.store.chapters.state(table.scene).get("choice") == choice


def test_everybody_must_want_to_leave(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    table.finish_opening()
    table.say("Kente gidiyoruz.")
    assert not table.store.chapters.state(table.scene).get("there")
    table.say("Yola çıkıyorum.", "guest")
    assert table.store.chapters.state(table.scene)["there"]


def test_a_bound_captive_comes_along_and_a_free_one_stays(tmp_path):
    for bound in (True, False):
        (tmp_path / str(bound)).mkdir()
        table = Table(tmp_path / str(bound))
        table.fight()
        if bound:
            table.say("Haydudu bağlıyorum.")
        table.finish_opening()
        table.go("Kente gidiyoruz.")
        assert ("elleri bağlı" in table.heard()[-1]) is bound
        assert (DEFAULT_TARGET in table.store.chapters.stage(table.scene).absent) is not bound


def loot(table):
    return [item["name"] for item in table.view()["goods"]["items"]]


def test_a_knocked_out_foe_shows_an_empty_bar_and_can_be_searched(table):
    table.fight()
    assert table.view()["rules"]["foe_health"]["step"] == 0
    table.say("Haydudun üstünü arıyorum.")
    assert loot(table) == ["Kemik düdük"]
    assert table.held()[DEFAULT_TARGET]["down"]


def test_a_bound_foe_can_be_searched_awake_but_not_from_far_away(tmp_path):
    for bound in (True, False):
        (tmp_path / str(bound)).mkdir()
        table = Table(tmp_path / str(bound))
        table.fight()
        if bound:
            table.say("Haydudu bağlıyorum.")
        table.finish_opening()
        table.go("Kente gidiyoruz.")
        table.say("Haydudun üstünü arıyorum.")
        assert loot(table) == (["Kemik düdük"] if bound else [])


def test_the_screen_shows_the_new_place(table):
    table.finish_opening()
    assert "art" not in table.view()
    table.go("Kente gidiyoruz.")
    assert (table.view()["place"], table.view()["art"]) == ("Korvath kapısı", "korvath")


def test_the_dm_hears_the_new_place_and_not_the_secret(tmp_path):
    table = Table(tmp_path)
    table.finish_opening()
    table.go("Kente gidiyoruz.")
    sent = []

    def chat(payload):
        sent.append(payload)
        reply = {"narration": "Kapının önündeki kalabalık yer açıyor.", "intent": "question", "target_id": None}
        return {"message": {"content": json.dumps({**reply, "allow_attack": False})}}

    make_dm("mock", chat)(build_turn(table.store, table.scene, "onur", "Neredeyim?"))
    book = CHAPTERS["karanlik-gecit"]
    asked = json.dumps(sent[0], ensure_ascii=False)
    assert book["place"] in asked and "defteri" in asked
    assert book["clues"][1]["text"] not in asked and "keçe" not in asked.lower()
    assert "Yolcuya doğru" not in asked


# ------------------------------------------------------------------ geçen bölümde


def aged(table):
    with table.store._transaction(write=True) as db:
        db.execute("UPDATE session_recaps SET seen=0")


def test_a_saved_table_opens_with_a_recap_once(tmp_path):
    table = Table(
        tmp_path, dm=lambda t: "Geçen bölümde geçide indiniz." if t.recap else "Su taşların arasında dönüyor."
    )
    for text in ("Dereye bakıyorum.", "Baldomar, bıçağı alıyorum.", "Fenere bakıyorum.", "Kapağı dinliyorum."):
        table.say(text)
    assert not [turn for turn in table.turns if turn.recap]
    aged(table)
    table.view()
    told = [line for line in table.heard() if line.startswith("Geçen bölümde")]
    assert told == ["Geçen bölümde geçide indiniz."]
    facts = " ".join(next(turn.recap for turn in table.turns if turn.recap))
    assert wares()["star_knife"]["plain"] in facts
    assert wares()["star_knife"]["true"]["truth"] not in facts and wares()["star_knife"]["fake"]["truth"] not in facts
    aged(table)
    table.view()
    assert len([line for line in table.heard() if line.startswith("Geçen bölümde")]) == 1  # yeni bir şey olmadı


def test_the_recap_tells_what_really_happened(tmp_path):
    table = Table(tmp_path)
    table.fight()
    table.finish_opening()
    table.go("Kente gidiyoruz.")
    table.say("Yazıcının defterine bakıyorum.")
    told = recap.facts(table.store, table.scene)
    book = CHAPTERS["karanlik-gecit"]
    assert any("canı bağışlandı" in line for line in told)
    assert any(book["place"] in line for line in told) and book["clues"][0]["text"] in told
    assert book["clues"][1]["text"] not in told
    aged(table)
    table.view()
    assert table.heard()[-1].startswith("Geçen bölümde:")


@pytest.mark.parametrize(
    "answer",
    [
        "Geçen bölümde 3 kişi öldü ve hepsi kurtuldu, sonra eve döndüler.",
        "Merhaba.",
        "Geçen bölümde Zarkanoth adlı ejderha köyü yaktı ve herkes kaçtı; şimdi yoldasınız.",
    ],
)
def test_an_invented_recap_is_replaced_by_the_record(answer, table):
    turn = build_turn(table.store, table.scene, "onur", "Geçen bölümü özetle.")
    from dataclasses import replace

    def chat(payload):
        return {"message": {"content": json.dumps({"narration": answer})}}

    told = ("Dere yükseldi.", "Yolcu kurtuldu.")
    decision = make_dm("mock", chat)(replace(turn, recap=told))
    assert decision.narration == recap.plain(list(told)) and decision.fallback


def test_the_plain_recap_goes_from_the_outcome_to_the_last_thing_that_happened(tmp_path):
    table = Table(tmp_path)
    table.fight()
    table.finish_opening()
    table.go("Kente gidiyoruz.")
    table.say("Yazıcının defterine bakıyorum.")
    book, told = CHAPTERS["karanlik-gecit"], recap.facts(table.store, table.scene)
    text = recap.plain(told)
    assert told[1] in text and book["place"] in text and book["clues"][0]["text"] in text
    assert text.index(told[1]) < text.index(book["place"]) < text.index(book["clues"][0]["text"])
    assert told[0] not in text and "canı bağışlandı" not in text


def test_the_local_narrator_waits_for_an_open_roll(table):
    from local_fallback import WAITING_ROLL, fallback_decision

    table.fight()
    table.say("Haydudu iple bağlıyorum.")
    table.say("Haydudu ayıltıyorum.")
    turn = build_turn(table.store, table.scene, "onur", "Haydudu ayıltıyorum.")
    assert turn.pending_check and fallback_decision(turn).narration == WAITING_ROLL
    table.check(15)
    turn = build_turn(table.store, table.scene, "onur", "Dereye bakıyorum.")
    assert fallback_decision(turn).narration != WAITING_ROLL
