"""DM'in açılış konuşması: kimi, neyi, hangi sırayla söyler; neyi asla söylemez."""

import json
import threading

import homelands
import intro
import pytest
from dm_turn import local_adventure_dm
from fastapi.testclient import TestClient
from openings import load_openings
from srd52 import CharacterError, build_character, creator_options
from test_srd52 import form as sheet_form
from voice_output import CHUNK_CHARS, split_voice_chunks

from game_store import GameStore
from room_app import create_app

SECRET = "Lenos'u uçurumdan ben ittim."
STORY = (
    "Kuzeyde büyüdüm. Kardeşim Lenos kaybolunca onu bulmak için yola çıktım. [Aslında onu iten bendim.] "
    "Köy köy gezip izini sordum, bulana kadar dönmeyeceğim."
)
SCENE_OPENING = load_openings()["yanan-rihtim"]


def person(name="Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.", notes=(SECRET,), **more):
    return {
        "seat": "onur",
        "name": name,
        "homeland": "skarvheim",
        "archetype": "fighter",
        "hook": hook,
        "story": "",
        "private": {"notes": list(notes), "told": hook},
    } | more


def reply(text):
    return {"message": {"content": json.dumps({"narration": text, "intent": "open"})}}


GOOD = (
    "Ysra kışın hiç bitmediği kuzeyden geliyor. Elleri silaha yabancı değil. "
    "Yarım kalmış bir arayış onu bu geceye kadar getirdi, daha ötesini kendisi anlatır."
)


# ------------------------------------------------------------------ kuralla yazılan konuşma
def test_every_opening_has_a_spoken_errand():
    for opening in load_openings().values():
        text = intro.speech(opening, [person()])
        assert opening["region"] in text and opening["errand"] in text


def test_one_player_and_a_party_are_addressed_differently():
    alone = intro.speech(SCENE_OPENING, [person()])
    party = intro.speech(SCENE_OPENING, [person(), person("Doran", "Güç arıyorum.", ())])
    assert "gözünü aç" in alone and "gözlerinizi açın" in party
    assert "güç arayışı" in party and "yarım kalmış bir arayış" in party
    assert "gözlerinizi açın" in intro.speech(SCENE_OPENING, [person()], seated=2)


def test_two_alike_characters_are_not_told_with_the_same_words():
    sentences = intro.speech(SCENE_OPENING, [person(), person("Doran")]).replace("\n\n", " ").split(". ")
    assert len(sentences) == len(set(sentences))
    assert "Doran, o da Skarvheimlı." in intro.speech(SCENE_OPENING, [person(), person("Doran")])


def test_the_purpose_is_veiled_and_no_past_is_invented():
    text = intro.speech(SCENE_OPENING, [person()])
    assert "Lenos" not in text and "kardeş" not in text.lower()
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
    assert intro.ask(lambda payload: reply(GOOD), [person()]) == [GOOD]


@pytest.mark.parametrize(
    "bad",
    [
        GOOD.replace("Yarım kalmış bir arayış", "Kardeşi Lenos"),
        GOOD.replace("kuzeyden", "Karlıdere'den"),
        "Lenos hâlâ kayıp. " + GOOD,
        GOOD + " Onu uçurumdan itenin kim olduğunu biliyor.",
        GOOD.replace("Ysra", "Bu yolcu"),
        GOOD + "\n\n" + GOOD,
        GOOD + " Üstünde 12 altın var.",
        "Ysra burada.",
        GOOD + " Şöyle der: “Geldim.”",
    ],
)
def test_a_paragraph_that_breaks_a_rule_is_thrown_away(bad):
    assert intro.ask(lambda payload: reply(bad), [person()]) is None


def test_the_players_own_sentence_is_not_read_back():
    hook = "yıllardır kapısı kapalı duran değirmenin anahtarını taşıyorum"
    copied = "Ysra yıllardır kapısı kapalı duran değirmenin anahtarını taşıyor. Gerisini kendisi anlatır."
    assert intro.acceptable(copied, [person(hook=hook, notes=())]) is None


def test_a_dead_or_slow_model_never_holds_the_table():
    def broken(payload):
        raise RuntimeError("503")

    assert "Ysra" in intro.Writer(broken).text(SCENE_OPENING, [person()])
    gate = threading.Event()
    slow = intro.Writer(lambda payload: gate.wait(5) and reply(GOOD))
    assert GOOD not in slow.text(SCENE_OPENING, [person()], wait=0.05)
    gate.set()
    # Geç gelen söz boşa gitmez: aynı karakterlerle yeniden sorulursa hazırdır, ikinci istek atılmaz.
    assert GOOD in slow.text(SCENE_OPENING, [person()], wait=5)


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
    assert GOOD in told["paragraphs"] and told["parts"] == 2
    assert told["faces"][0]["name"] == "Ysra"
    # Hikâye akışı aynı kalır: tek DM sözü ilk sahnedir, masa dışı panelinde de görünmez.
    assert [message["author"] for message in alley["messages"]] == ["dm"] and alley["ooc"] == []
    text = "".join(told["paragraphs"])
    assert "Lenos" not in text and "uçurum" not in text


def test_the_model_only_sees_the_public_side(tmp_path):
    seen = []
    room = Room(tmp_path / "a.sqlite", tell=lambda payload: seen.append(payload) or reply(GOOD))
    room.character(room.host, "Ysra", hook="Kardeşim Lenos kayboldu, onu arıyorum.", secret=SECRET, story=STORY)
    room.start()
    sent = json.dumps(seen, ensure_ascii=False)
    assert len(seen) == 1 and "Kuzeyde büyüdüm" in sent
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
