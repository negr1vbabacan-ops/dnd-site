"""DM'in açılış konuşması: kimi, neyi, hangi sırayla söyler; neyi asla söylemez."""

import json
import threading

import cues
import gathering
import homelands
import intro
import pytest
from dm_turn import local_adventure_dm
from fastapi.testclient import TestClient
from openings import load_openings
from srd52 import CharacterError, build_character, creator_options
from test_srd52 import form as sheet_form
from voice_output import CHUNK_CHARS, split_voice_chunks

from game_store import GameStore, Scene
from room_app import create_app

SECRET = "Lenos'u uçurumdan ben ittim."
STORY = (
    "Kuzeyde büyüdüm. Kardeşim Lenos kaybolunca onu bulmak için yola çıktım. [Aslında onu iten bendim.] "
    "Köy köy gezip izini sordum, bulana kadar dönmeyeceğim."
)
SCENE_OPENING = load_openings()["yanan-rihtim"]


def person(name="Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.", notes=(SECRET,), more=(), **fields):
    lines = [["hook", hook]] if hook else []
    return {
        "seat": "onur",
        "name": name,
        "homeland": "skarvheim",
        "archetype": "fighter",
        "alone": True,
        "lines": lines + [list(line) for line in more],
        "hook": hook,
        "story": "",
        "private": {"notes": list(notes)},
    } | fields


def reply(text):
    return {"message": {"content": json.dumps({"narration": text, "intent": "open"})}}


SPOKEN = (
    "Ysra kuzeyden, Skarvheim'dan gelen bir savaşçı. Kardeşi Lenos kaybolunca yola çıktı, onu arıyor. "
    "Eskiden ne yaptığını kendisi anlatacak."
)
GOOD = "Sakla: yok\n" + SPOKEN


# ------------------------------------------------------------------ kuralla yazılan konuşma
def test_every_opening_has_a_spoken_errand():
    for opening in load_openings().values():
        text = intro.speech(opening, [person()])
        assert opening["region"] in text and gathering.call(opening) in text


def test_one_player_and_a_party_are_addressed_differently():
    alone = intro.speech(SCENE_OPENING, [person()])
    party = intro.speech(SCENE_OPENING, [person(), person("Doran", "Güç arıyorum.", ())])
    assert "söz sende" in alone and "söz sizde" in party
    assert "Güç arıyorum." in party and "onu arıyorum." in party
    assert "söz sizde" in intro.speech(SCENE_OPENING, [person()], seated=2)


def test_two_alike_characters_are_not_told_with_the_same_words():
    sentences = intro.speech(SCENE_OPENING, [person(), person("Doran")]).replace("\n\n", " ").split(". ")
    assert len(sentences) == len(set(sentences))
    assert "Doran, o da Skarvheimlı." in intro.speech(SCENE_OPENING, [person(), person("Doran")])


def test_the_purpose_is_told_plainly_and_no_past_is_invented():
    hero = person(alone=False, more=[("origin", "Karlı bir köyde demirciydim.")])
    text = intro.portrait(hero, 0)
    assert "Karlı bir köyde demirciydim." in text and "Kardeşim Lenos kayboldu, onu arıyorum." in text
    assert intro.COMPANY[0] in text and "uçurum" not in text
    assert not any(line in intro.portrait(person(), 0) for line in intro.COMPANY)  # tek başına oynayan
    empty = intro.portrait(person(hook="", notes=()), 0)
    assert intro.motive("") is None and "kendi ağzından" in empty


@pytest.mark.parametrize(
    ("hook", "phrase"),
    [
        ("Eski hayatımı geride bırakıp yeni bir sayfa açmak istiyorum.", "yeni bir sayfa umudu"),
        ("Dünyayı görmek için seyahat ediyorum.", "görülmemiş yerlerin merakı"),
        ("Daha çok güç istiyorum.", "güç arayışı"),
        ("Borcum silindi ama alacaklı yaşıyor.", "ödenmemiş bir borç"),
        ("Bir gün çok güçsüz kaldım.", None),
    ],
)
def test_motives(hook, phrase):
    assert (intro.motive(hook) or "").endswith(phrase or "")
    assert bool(intro.motive(hook)) == bool(phrase)


def test_a_long_story_needs_two_hints():
    assert intro.motive("", "Cebimde biraz para vardı. Yağmur yağıyordu.") is None
    assert intro.motive("", STORY) == "yarım kalmış bir arayış"


# ------------------------------------------------------------------ modelin yazdığı
def test_a_clean_paragraph_is_spoken():
    assert intro.ask(lambda payload: reply(GOOD), [person()]) == [(SPOKEN, [])]


@pytest.mark.parametrize(
    "bad",
    [
        SPOKEN,  # neyi sakladığını söylemeyen cevap
        GOOD.replace("yok", "3"),
        GOOD.replace("Lenos", "Torvald"),
        GOOD.replace("Skarvheim'dan", "Karlıdere'den"),
        GOOD + " Onu uçurumdan itenin kim olduğunu biliyor.",
        GOOD.replace("Ysra", "Bu yolcu"),
        GOOD + "\n\n" + GOOD,
        GOOD + " Üstünde 12 altın var.",
        "Sakla: yok\nYsra burada.",
        GOOD + " Şöyle der: “Geldim.”",
        # Kullanıcının şikâyet ettiği cümleler: hiçbir şey anlatmayan süslü söz.
        "Sakla: yok\nYsra geride bıraktığı sessiz öfkeyle buralara kadar uzanıyor. Aradığını kendi içinde bulmayı umuyor.",
    ],
)
def test_a_paragraph_that_breaks_a_rule_is_thrown_away(bad):
    assert intro.ask(lambda payload: reply(bad), [person()]) is None


def test_a_line_the_model_holds_back_is_not_spoken_and_reaches_the_owners_list():
    hero = person(more=[("origin", "Tapınaktan ayrıldım."), ("unfinished", "Mühürlü sandığı nehre attım.")])
    held = GOOD.replace("yok", "3")
    parts = intro.ask(lambda payload: reply(held), [hero])
    assert parts == [(SPOKEN, [2])]
    assert intro.marks([hero], parts)["onur"]["kept"] == [cues.mark("Mühürlü sandığı nehre attım.")]
    assert intro.ask(lambda payload: reply(held + " Nehre bir şey attı."), [hero]) is None


def test_one_players_secret_is_not_told_in_anothers_paragraph():
    doran = person("Doran", "Daha çok güç istiyorum.", (), alone=False)
    text = GOOD + "\n\nSakla: yok\nDoran daha çok güç istiyor. Lenos'un uçurumdan itildiğini de biliyor."
    assert intro.acceptable(text, [person(alone=False), doran]) is None


def test_a_dead_or_slow_model_never_holds_the_table():
    def broken(payload):
        raise RuntimeError("503")

    assert "Ysra" in intro.Writer(broken).text(SCENE_OPENING, [person()])[0]
    gate = threading.Event()
    slow = intro.Writer(lambda payload: gate.wait(5) and reply(GOOD))
    assert SPOKEN not in slow.text(SCENE_OPENING, [person()], wait=0.05)[0]
    gate.set()
    # Geç gelen söz boşa gitmez: aynı karakterlerle yeniden sorulursa hazırdır, ikinci istek atılmaz.
    assert SPOKEN in slow.text(SCENE_OPENING, [person()], wait=5)[0]


def test_the_model_is_not_asked_about_a_character_without_a_story():
    asked = []
    intro.Writer(asked.append).text(SCENE_OPENING, [person(hook="", notes=())])
    assert not asked


# ------------------------------------------------------------------ ses
def test_the_voice_follows_the_paragraphs():
    text = intro.speech(SCENE_OPENING, [person(), person("Doran")])
    parts = intro.chunks(text)
    assert len(parts) == 3 and "Ysra" in parts[0][0] and "Doran" in parts[1][0]
    assert {segment[0] for _, segments in parts for segment in segments} == {"dm"}


def test_a_long_opening_is_not_sent_to_the_voice_in_one_piece():
    for opening in load_openings().values():
        text = "\n\n".join((*opening["prologue"], opening["scene"]))
        chunks = split_voice_chunks(text, "alley")
        longest_sentence = max(len(segment[1]) for _, segments in chunks for segment in segments)
        assert max(len(chunk) for chunk, _ in chunks) <= CHUNK_CHARS + longest_sentence
    # Kısa sözün bölünüşü değişmez: üçüncü parça sonrasını toplar.
    short = split_voice_chunks(" ".join(f"Bu sözün sırası burada, {n} numara." for n in "abcde"), "alley")
    assert len(short) == 3


# ------------------------------------------------------------------ milliyet
def test_homeland_is_optional_checked_and_kept():
    assert "homeland" not in build_character(sheet_form())
    assert build_character({**sheet_form(), "homeland": "drael"})["homeland"] == "drael"
    with pytest.raises(CharacterError):
        build_character({**sheet_form(), "homeland": "korvath"})
    assert set(creator_options()["homelands"]) == set(homelands.HOMELANDS)


def test_the_form_offers_exactly_the_known_homelands():
    page = (intro.seats.__file__).replace("seats.py", "room.html")
    html = open(page, encoding="utf-8").read()
    block = html.split('<select name="homeland"')[1].split("</select>")[0]
    for key, value in homelands.HOMELANDS.items():
        assert f'<option value="{key}">{value["people"]}</option>' in block
    assert block.count("<option") == len(homelands.HOMELANDS) + 1


# ------------------------------------------------------------------ masa
class Room:
    def __init__(self, path, tell=None, seats=1):
        self.store = GameStore(path)
        self.app = create_app(
            self.store, {"onur": "lead", "guest": "peer"}, decide=local_adventure_dm, self_service=True, tell=tell
        )
        self.host = TestClient(self.app, base_url="http://localhost", headers={"origin": "http://localhost"})
        self.host.post("/?menu=start", data={"seats": str(seats)}, follow_redirects=False)
        self.join(self.host)

    @staticmethod
    def join(client):
        room = client.get("/api/state").json()["local_room"]
        client.headers["x-vaelthar-seat"] = f"{room['id']}/{room['seat']}"

    def character(self, client, name, **package):
        form = {**sheet_form(), "name": name, "homeland": "skarvheim"}
        saved = client.post("/", data=form, follow_redirects=False)
        assert saved.headers["location"] == "/?character=saved"
        client.post("/api/lobby/character", json=package).raise_for_status()

    def start(self, *clients):
        for client in clients or (self.host,):
            client.post("/api/lobby/ready", json={"ready": True}).raise_for_status()
        self.host.post("/api/lobby/start", json={}).raise_for_status()
        return self.alley(self.host)

    @staticmethod
    def alley(client):
        return next(scene for scene in client.get("/api/state").json()["scenes"] if scene["id"] == "alley")


def test_the_table_opens_with_the_speech_and_keeps_the_story_apart(tmp_path):
    room = Room(tmp_path / "a.sqlite", tell=lambda payload: reply(GOOD))
    room.character(room.host, "Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.", secret=SECRET, story=STORY)
    assert "intro" not in room.alley(room.host)
    alley = room.start()
    told = alley["intro"]
    assert SPOKEN in told["paragraphs"] and told["parts"] == 2
    assert told["faces"][0]["name"] == "Ysra"
    # Hikâye akışı aynı kalır: tek DM sözü ilk sahnedir, masa dışı panelinde de görünmez.
    assert [message["author"] for message in alley["messages"]] == ["dm"] and alley["ooc"] == []
    assert "uçurum" not in "".join(told["paragraphs"])


def test_the_model_only_sees_the_public_side(tmp_path):
    seen = []
    room = Room(tmp_path / "a.sqlite", tell=lambda payload: seen.append(payload) or reply(GOOD))
    room.character(room.host, "Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.", secret=SECRET, story=STORY)
    room.start()
    sent = json.dumps(seen, ensure_ascii=False)
    assert len(seen) == 2 and "Kuzeyde büyüdüm" in sent
    assert "uçurum" not in sent and "iten bendim" not in sent


def test_the_speech_can_be_heard_and_leaves_with_the_player(tmp_path):
    room = Room(tmp_path / "a.sqlite")
    room.character(room.host, "Ysra", hook="Güç arıyorum.")
    told = room.start()["intro"]
    heard = []

    async def voice(segments, voices):
        heard.append(segments)
        return None

    from unittest.mock import patch

    with patch("gemini_voice.GeminiVoice.synthesize", side_effect=voice):
        for part in range(told["parts"]):
            room.host.get(f"/api/scenes/alley/narration/{told['id']}.wav?part={part}")
        assert room.host.get(f"/api/scenes/alley/narration/{told['id']}.wav?part={told['parts']}").status_code == 404
    assert [segments[0][0] for segments in heard] == ["dm", "dm"] and "Ysra" in heard[0][0][1]


def test_a_seat_with_a_ready_made_character_still_gets_an_opening(tmp_path):
    told = Room(tmp_path / "a.sqlite").start()["intro"]
    assert len(told["paragraphs"]) == 2 and told["faces"] == [] and told["parts"] == 1


def test_the_speech_never_enters_the_dms_turn(tmp_path):
    from dm_turn import build_turn

    from game_store import Scene

    room = Room(tmp_path / "a.sqlite")
    room.character(room.host, "Ysra", hook="Güç arıyorum.")
    told = room.start()["intro"]
    with room.store._transaction() as db:
        scope = db.execute("SELECT scope FROM table_messages WHERE id=?", (told["id"],)).fetchone()[0]
    turn = build_turn(room.store, Scene(*json.loads(scope)), "onur", "Etrafa bakıyorum.")
    assert told["paragraphs"][0] not in repr(turn)
    assert "Skarvheimlı" in repr(turn)


# ------------------------------------------------------------------ karakterler kendini tanıtır
def introduce(client, **body):
    return client.post("/api/introduction", json=body)


def test_everyone_introduces_themselves_and_nobody_waits(tmp_path):
    room = Room(tmp_path / "a.sqlite", seats=2)
    guest = TestClient(room.app, base_url="http://localhost", headers={"origin": "http://localhost"})
    code = room.host.get("/api/state").json()["local_room"]["room_code"]
    guest.post("/?menu=join", data={"code": code}, follow_redirects=False)
    Room.join(guest)
    room.character(room.host, "Ysra", hook="Güç arıyorum.", secret=SECRET)
    room.character(guest, "Doran", hook="Yeni bir hayat istiyorum.")
    alley = room.start(guest, room.host)
    assert alley["selves"]["turn"] == "onur" and [p["name"] for p in alley["selves"]["people"]] == ["Ysra", "Doran"]
    # Neyi anlatacağı ve neyi söylemeyeceği yalnız kendi ekranına gelir.
    assert alley["selves"]["cues"]["keep"][0]["text"] == SECRET
    other = guest.get("/api/state")
    assert "uçurum" not in other.text
    assert [row["text"] for row in room.alley(guest)["selves"]["cues"]["tell"]] == ["Yeni bir hayat istiyorum."]
    # Özet karakterlerin amacını da üstü kapalı anar.
    assert "Ysra için güç arayışı" in alley["messages"][0]["text"]
    # Sırası gelmeyen de sözünü söyler, ötekini beklemez.
    assert introduce(guest, text="Ben Doran. Demirciydim,\nocağı sattım.").status_code == 200
    now = room.alley(room.host)["selves"]
    assert now["turn"] == "onur" and now["people"][1]["text"] == "Ben Doran. Demirciydim, ocağı sattım."
    assert introduce(guest, text="Bir daha.").status_code == 409
    assert introduce(room.host).status_code == 200  # "Geç"
    done = room.alley(guest)
    assert done["selves"]["turn"] is None and done["selves"]["people"][0]["text"] == ""
    # Tanıtım oyuna hamle değildir: DM cevabı doğurmaz, masa kaydında yalnız ilk sahne durur.
    assert [message["author"] for message in done["messages"]] == ["dm"] and done["ooc"] == []


def test_the_dm_remembers_the_introduction(tmp_path):
    room = Room(tmp_path / "a.sqlite")
    room.character(room.host, "Ysra", hook="Güç arıyorum.", secret=SECRET)
    room.start()
    introduce(room.host, text="Ben Ysra. Skarvheim'da demirciydim. Ocağım söndü.").raise_for_status()
    room.host.post(
        "/api/lobby/character", json={"hook": "Güç arıyorum.", "traits": {"joy": "Deniz."}}
    ).raise_for_status()
    with room.store._transaction() as db:
        scope = next(row["scope"] for row in db.execute("SELECT scope FROM chapter_runs"))
    scene = Scene(*json.loads(scope))
    own = room.store.characters.dm_context(scene, "onur", ("onur", "guest"))["current_character"]
    assert "demirciydim" in own["story"] and "introduction" not in own["traits"] and "uçurum" not in str(own)
    assert "güç arayışı" in room.alley(room.host)["messages"][0]["text"]


def test_the_purpose_line_is_silent_when_nobody_gave_a_reason():
    assert intro.seeking([person(hook="", notes=())]) == ""
    assert "Ysra için" in intro.seeking([person()]) and "Lenos" not in intro.seeking([person()])


def test_a_table_without_the_round_has_no_introductions(tmp_path):
    """Eski masalarda ve lobide kayıt yoktur: ekran açılmaz, söz de alınmaz."""
    room = Room(tmp_path / "a.sqlite")
    assert "selves" not in room.alley(room.host)
    assert introduce(room.host, text="Geç kaldım.").status_code == 409


# ------------------------------------------------------------------ neyi anlatabilir, neyi söylememeli
PACK = {
    "hook": "Kardeşimi arıyorum. Peşimde ödül avcıları var.",
    "secret": SECRET,
    "story": "Kuzeyde demirciydim. Kaçakçılık yaptım. Kaçakçılar köyümü yaktı. [Mührü ben çaldım.]",
    "traits": {"origin": "Bir balıkçı köyünden.", "joy": "Kedim Pus.", "hands_off": "Annem yaşıyor."},
}


def test_the_two_lists_come_from_the_players_own_words():
    view = cues.projection(PACK)
    told = [row["text"] for row in view["tell"]]
    assert told == [
        "Kardeşimi arıyorum.",
        "Bir balıkçı köyünden.",
        "Kuzeyde demirciydim.",
        "Kaçakçılar köyümü yaktı.",
        "Kedim Pus.",
    ]
    kept = {row["text"]: row["why"] for row in view["keep"]}
    assert set(kept) == {
        SECRET,
        "Mührü ben çaldım.",
        "Peşimde ödül avcıları var.",
        "Kaçakçılık yaptım.",
        "Annem yaşıyor.",
    }
    assert kept["Kaçakçılık yaptım."] == cues.WHY["crime"]


def test_a_line_close_to_the_secret_is_neither_told_nor_suggested():
    view = cues.projection({"hook": "Lenos uçurumdan düştü.", "secret": SECRET})
    assert view["tell"] == [] and view["keep"][1]["why"] == cues.WHY["near"]


def test_the_dm_tells_about_half_and_always_the_purpose():
    lines, _ = cues.sort(PACK)
    share = cues.spoken(lines)
    assert [line.topic for line in share] == ["hook", "origin", "story"] and len(lines) == 5
    assert cues.spoken([]) == []


def test_the_record_holds_no_copy_of_the_players_words(tmp_path):
    room = Room(tmp_path / "a.sqlite")
    room.character(room.host, "Ysra", hook="Güç arıyorum.", secret=SECRET)
    alley = room.start()
    assert [row["told"] for row in alley["selves"]["cues"]["tell"]] == [True]
    with room.store._transaction() as db:
        states = [row["state"] for row in db.execute("SELECT state FROM chapter_runs")]
    assert states and not any("uçurum" in state or "Güç" in state for state in states)
