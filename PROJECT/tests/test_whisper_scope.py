"""Fısıltının sahibi, eski hafıza ve masa dışı yanıtın ses sınırları."""

import io
import json
import wave
from unittest.mock import AsyncMock

import pytest
from deeds import is_hushed
from dm_turn import Decision, build_turn, local_adventure_dm
from test_npc_memory import BOTH, SCENE, SELMA, shift
from test_party import Party, model_prompt

from game_store import GameStore
from room_app import create_app


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize("padding", ["", "bir gün " * 24])
def test_old_relation_without_flag(tmp_path, owner, other, padding):
    store = GameStore(tmp_path / "test.sqlite")
    create_app(store, {"onur": "lead", "guest": "side"}, adventure=True)
    text = f"Selma, Balkopugu için söz veriyorum, {padding}diye fısıldıyorum."
    entry = store.post_table_message(SCENE, owner, "eski", text)
    store.deeds.turn(SCENE, owner, entry["id"], text)
    shift(store, entry["id"], "borc", player=owner, said=text)
    with store._transaction(write=True) as db:
        state = store.chapters._load(db, SCENE)
        state["deeds"][0].pop("hushed")
        store.chapters._save(db, SCENE, state)
    store.memory.index_pending()
    for scene in (SCENE, SCENE._replace(session_id="yarin")):
        assert store.memory.retrieve(scene, "söz", viewers=(owner,))
        for audience in (BOTH, (other,)):
            assert not store.memory.retrieve(scene, "söz", viewers=audience)
            assert not store.memory.relationship_context(scene, (SELMA,), owner, audience)
            assert SELMA not in store.memory.relationship_states(scene, owner, audience)


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize("start", ["DM, bu sözüm sana özel", "DM, fısıltımı dinle"])
def test_whisper_and_response(tmp_path, owner, other, spoken, start):
    party = Party(tmp_path, 2, decide=lambda turn: Decision("Gokcamuru duyuldu."))
    body = {"request_key": "ozel", "text": f"{start}, Gokcamuru nerede?", "spoken": spoken}
    party.seats[owner].post("/api/scenes/alley/table", json=body).raise_for_status()
    assert "Gokcamuru" in party.last(owner)
    assert "Gokcamuru" not in json.dumps(party.view(other))
    for seat in BOTH:
        assert "Gokcamuru" not in model_prompt(build_turn(party.store, party.scene, seat, "DM, ne demiştin?"))


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize("spoken", [False, True])
def test_separate_ooc_voice(tmp_path, owner, other, spoken, monkeypatch):
    def decide(turn):
        return Decision("Gokcamuru dedin.") if turn.ooc_reply else local_adventure_dm(turn)

    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "NONE"))
        wav.writeframes(b"\x00\x20" * 4800)
    monkeypatch.setattr("gemini_voice.GeminiVoice.synthesize", AsyncMock(return_value=data.getvalue()))
    monkeypatch.setattr("gemini_voice.GeminiVoice.stream", AsyncMock(return_value=None))
    party = Party(tmp_path, 2, decide=decide)
    party.say(other, "Taş basamaklardan sura çıkıyorum.")
    assert party.place(other) != party.place(owner)
    party.say(owner, "DM, sana fısıldıyorum, parolam Gokcamuru.")
    body = {"request_key": "soru", "text": "DM, parolam neydi?", "channel": "table", "spoken": spoken}
    party.seats[owner].post("/api/scenes/alley/table", json=body).raise_for_status()
    reply = party.view(owner)["ooc"][-1]
    assert "Gokcamuru" in reply["text"]
    assert "Gokcamuru" not in json.dumps(party.view(other))
    for suffix in ("", "?part=0", "?live=true", "?part=0&live=true"):
        path = f"/api/scenes/alley/narration/{reply['id']}.wav{suffix}"
        assert party.seats[owner].get(path).status_code == 200
        assert party.seats[other].get(path).status_code == 404


def test_ordinary_whisper_reference():
    assert not is_hushed("DM, fısıltımı kim duydu?")
    assert not is_hushed("DM, bu sözüm sana özel bir güç verir mi?")


@pytest.mark.parametrize(
    "text",
    [
        "Selma'ya kısık sesle planımı anlatıyorum.",
        "Selma'yı kenara çekip usulca planımı söylüyorum.",
        "Selma'ya çaktırmadan şifreyi söylüyorum.",
        "DM, gizli mesaj: Gokcamuru.",
        "DM, bu bir sır, kapıyı ben açtım.",
        "Onur duymasın, şifre bende.",
        "Diğer oyuncular duymadan söyleyeyim, şifre bende.",
        "Diğer oyuncuya söyleme, anlaştık.",
        "Bunu ona söyleme, anlaştık.",
        "Kimse bilmesin, anahtar bende.",
        "Sadece ikimiz bilelim, anahtar bende.",
        "Yalnızca senin duyacağın şekilde konuşuyorum.",
        "Baskalari duymasin, sifre bende.",
        "Oteki oyunculara anlatma, anlastik.",
        "Bunu bir tek ikimiz duyalim.",
        "Bunu seninle benim aramda tut.",
        "Kimsenin duymayacagi sekilde soruyorum.",
        "Kapıyı açıyorum. Lyra'nın kulağına eğilip diyorum ki muhafıza güvenme, ötekiler duymasın.",
        "Mert, gizli mesaj: Şifre bende.",
        "Kimseye çaktırmadan şifre bende diyorum.",
        "DM, başkaları duymadan söyleyeyim, Gokcamuru bende.",
        "Bunu kimseyle paylaşma, Gokcamuru burada.",
        "DM, çaktırmadan sana iletiyorum, Gokcamuru benim.",
        "Bunu diğerleriyle paylaşmayın, Gokcamuru bende.",
        "Baskasiyla bu bilgiyi paylasma, Gokcamuru bende.",
        "Arkadaşlarım duymadan söyleyeyim, Gokcamuru geliyor.",
        "Çaktırmadan ona haberi aktarıyorum.",
    ],
)
def test_private_intent(text):
    assert is_hushed(text)


@pytest.mark.parametrize(
    "text",
    [
        "Çaktırmadan çantasını inceliyorum.",
        "Onu kenara çekip yol açıyorum.",
        "Bu bir sır mı?",
        "Bir gizli mesaj buldum.",
        "Gizli mesaj nerede?",
        "Kimse duymadan kapıya yaklaşıyorum.",
        "Ona söylemek istediğin nedir?",
        "Kısık sesle şarkı söyleyen kim?",
        "Muhafıza fısıldayan adamı izliyorum.",
        "Fısıldayan kim?",
        "Kısık sesle konuşan adamı takip ediyorum.",
    ],
)
def test_visible_action(text):
    assert not is_hushed(text)
