"""Fısıltının sahibi, eski hafıza ve masa dışı yanıtın ses sınırları."""

import io
import json
import wave
from unittest.mock import AsyncMock

import pytest
from deeds import is_hushed
from dm_turn import Decision, build_turn, local_adventure_dm
from player_intent import DEFAULT_TARGET
from secrecy import grants_privacy
from test_npc_memory import BOTH, SCENE, SELMA, shift
from test_party import Party, model_prompt
from test_story_after import Table

from game_store import GameStore
from room_app import create_app


def announces(*lines):
    return grants_privacy(*((line, False) for line in lines))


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


@pytest.mark.parametrize(
    "text",
    [
        "Kimseye belli etme ama anahtar çizmemde.",
        "Bunu arkadaşıma çaktırma, altını ben aldım.",
        "Arkadaşım görmeden mektubu saklıyorum.",
        "Tilda'ya sesimi alçaltıp planı anlatıyorum.",
        "Hanno, senden başka kimse bilmiyor, babam bir kaçaktı.",
        "DM, sadece bana göster, sandıkta ne var?",
        "Lyra bilmesin, mührü ben çaldım.",
        "dm bu aramızda kalacak ben hainim",
        "Bu lafım aramızda kalacak, kardeşim hayatta.",
        "(gizli) Anahtarı çantama koyuyorum.",
        "Bunu Kaelan'dan sakla, zehir bende.",
        "Sırrım şu: kılıcı ben kırdım.",
        "Kimse duymasın, şifre yedi.",
        "Kimse duymasın diye eğiliyorum, şifre yedi.",
    ],
)
def test_private_intent_is_a_rule_not_a_list(text):
    assert is_hushed(text)


@pytest.mark.parametrize(
    "text",
    [
        "Nesvar bana sırrını söyledi mi?",
        "Kısık ateşte yemek pişiriyorum.",
        "Selma sana ne fısıldadı?",
        "Selma bana bir şey fısıldadı, kapıya bakalım.",
        "Muhafızlar duymasın, sessiz olalım.",
        "Kimse görmesin diye pelerinimi örtüyorum.",
        "Nöbetçi fark etmeden duvara tırmanıyorum.",
        "Muhafıza bir şey söyleme, ben konuşurum.",
        "Bana yalan söyleme!",
        "Ormandan gelen fısıltıyı dinliyorum.",
        "Gizli geçidi arıyorum.",
        "Aramızda duran masayı itiyorum.",
        "Sadece sana güveniyorum.",
        "Kılıç sende kalsın.",
        "Gizlice konuşulanları dinliyorum.",
        "Herkese söylüyorum, kapı açık!",
    ],
)
def test_ordinary_play_stays_open(text):
    assert not is_hushed(text)


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize("session", ["varnesk", "karanlik-gecit"])
def test_the_line_after_an_announced_whisper_is_private_once(tmp_path, owner, other, session):
    party = Party(tmp_path, 2, decide=lambda turn: Decision(f"{turn.action} Duyuldu."), session=session)
    party.say(owner, "DM, sana bir şey fısıldayacağım.", "Gokcamuru çantamda, söz veriyorum.")
    mine = [line for line in party.view(owner)["messages"] if "Gokcamuru" in line["text"]]
    assert {line["author"] for line in mine} == {owner, "dm"} and all(line.get("own") for line in mine)
    # Yeniden gönderilen aynı söz de özel kalır.
    body = {"request_key": f"m{party.count}", "text": "Gokcamuru çantamda, söz veriyorum."}
    party.seats[owner].post("/api/scenes/alley/table", json=body).raise_for_status()
    assert "Gokcamuru" not in json.dumps(party.view(other))
    for seat in BOTH:
        assert "Gokcamuru" not in model_prompt(build_turn(party.store, party.scene, seat, "DM, ne demiştin?"))
    party.say(owner, "Taşın üstündeki Safirbalta izine bakıyorum.")
    assert "Safirbalta" in json.dumps(party.view(other), ensure_ascii=False)


def test_long_mercy_keeps_its_whisper(tmp_path):
    table = Table(tmp_path)
    table.fight()
    table.sit("guest")
    promise = "bir daha asla yoluma çıkma ve köyüne dön, " * 4
    table.say(f"Gokcamuru hatırına canını bağışlıyorum, {promise}diye kulağına fısıldıyorum.")

    def leaks(seat):
        found = table.store.deeds.traces(table.scene, seat)
        return "Gokcamuru" in str((found, table.store.deeds.context(table.scene, seat, {DEFAULT_TARGET})))

    assert not leaks("guest") and "Gokcamuru" in str(table.store.deeds.traces(table.scene, "onur"))
    with table.store._transaction(write=True) as db:  # eski kayıt: uzun alıntı işaretsiz kalmıştı
        state = table.store.chapters._load(db, table.scene)
        for deed in state["deeds"]:
            deed["hushed"] = False
        table.store.chapters._save(db, table.scene, state)
    assert not leaks("guest")


@pytest.mark.parametrize(
    "text",
    [
        "DM, bu gizli, altın bende.",
        "DM, şimdi söyleyeceğim gizli, altın bende.",
        "DM, sana gizlice bir şey diyeyim, altın bende.",
        "DM, Kaelan'ın bilmesini istemiyorum, altın bende.",
        "DM, bu mesajı sadece sen gör, altın bende.",
        "DM, diğer oyuncuya gösterme, altın bende.",
        "DM, arkadaşıma göstermeden yüzüğü cebime atıyorum.",
        "DM, kimseye söylemeyeceksin, altın bende.",
        "DM, kendine sakla, altın bende.",
        "Selma, bu lafı kimseye taşıma, altın bende.",
        "Selma, sakın ağzından kaçırma, altın bende.",
        "DM, bana özel cevap ver, altın nerede?",
        "DM, arkadaşım öğrensin istemiyorum, altın bende.",
        "DM, yazdıklarımı arkadaşım okumasın, altın bende.",
        "DM, bu söylediklerim özel, altın bende.",
        "DM, bu bölüm gizli olsun, altın bende.",
        "DM, gizlilik rica ediyorum, altın bende.",
        "DM, gizli bilgi, altın bende.",
        "DM, onun duymaması lazım, altın bende.",
        "DM, duyan olmasın, altın bende.",
        "DM, ekranda ona görünmesin, altın bende.",
        "DM, mesajım ona gitmesin, altın bende.",
        "Görmesin o, altını alıyorum.",
        "Selma, arkadaşımın bunu öğrenmemesi şart, altın bende.",
    ],
)
def test_words_declared_secret_are_private(text):
    assert is_hushed(text)


@pytest.mark.parametrize(
    "text",
    [
        "Kaelan, sence bu sır ne olabilir?",
        "Sessizce konuşalım, nöbetçi yakın.",
        "Hafif bir sesle şarkı söylüyorum.",
        "Kaptana söyleme, biz kaçıyoruz!",
        "Onlara hiçbir şey anlatma Selma, biz hallederiz.",
        "Ona söyleme dediğin şeyi zaten söyledim.",
        "Kralın kulağına gitmeden halletmeliyiz.",
        "Selma, bu gizli geçit nereye çıkıyor?",
        "İksiri kendine sakla, bana lazım değil.",
        "Nöbetçinin bizi görmesini istemiyorum.",
        "Kalkanı kapıya taşıma, ağır.",
        "Fırsatı kaçırma, vur!",
        "Kutuyu ona taşıma, bana getir.",
        "Arkadaşım görmedi, sen gördün mü Selma?",
        "Özel bir kılıç istiyorum.",
        "Bu kapı gizli olmalı.",
        "Gizlilik zarı atıyorum.",
        "Gizli bir plan yapalım.",
        "Selma duymasın, üzülür.",
        "Kaptanın bunu görmemesi lazım.",
        "Arkadaşımın düşmemesi lazım, tut onu!",
    ],
)
def test_hiding_from_the_world_stays_open(text):
    assert not is_hushed(text)


@pytest.mark.parametrize(
    "text",
    [
        "DM, şimdi sana fısıldayacağım, hazır mısın?",
        "Selma, sana bir şey fısıldayayım mı?",
        "DM, sana gizli bir şey sorabilir miyim?",
        "DM, gizli bir şey diyeceğim.",
        "DM, özel konuşabilir miyiz?",
        "DM, bir fısıltım var.",
        "DM, sana bi şey fısıldıycam.",
        "DM, sonraki söyleyeceğim gizli.",
    ],
)
def test_a_coming_whisper_is_heard_in_everyday_words(text):
    assert announces(text)
    assert announces("Şöyle ki.", text) and announces("Nasıl desem...", "Hmm.", text)
    assert not announces("Altın bende.", text) and not announces("Hmm.", "Altın bende.", text)


@pytest.mark.parametrize(
    "text", ["Selma, sana bir şey soracağım.", "DM, bir sorum var.", "Kapıyı açacağım, hazır mısın?"]
)
def test_ordinary_openings_announce_nothing(text):
    assert not announces(text)


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
def test_an_empty_opening_does_not_use_up_the_whisper(tmp_path, owner, other):
    party = Party(tmp_path, 2, decide=lambda turn: Decision(f"{turn.action} Duyuldu."), session="karanlik-gecit")
    party.say(owner, "DM, sana bir şey fısıldayayım mı?", "Şöyle ki.", "Gokcamuru çantamda.")
    assert "Gokcamuru" not in json.dumps(party.view(other))
    party.say(owner, "Taşın üstündeki Safirbalta izine bakıyorum.")
    assert "Safirbalta" in json.dumps(party.view(other), ensure_ascii=False)


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
@pytest.mark.parametrize(
    "start",
    [
        "DM, sana özel bir mesajım olacak.",
        "DM, şimdi söyleyeceğimi Doran bilmesin.",
        "DM, sıradaki sözüm gizli olacak.",
        "DM, bu aramızda kalsın.",
    ],
)
def test_a_private_line_without_the_secret_covers_the_next_one(tmp_path, owner, other, start):
    party = Party(tmp_path, 2, decide=lambda turn: Decision(f"{turn.action} Duyuldu."), session="karanlik-gecit")
    party.say(owner, start, "Gokcamuru çantamda.")
    assert "Gokcamuru" not in json.dumps(party.view(other))
    party.say(other, "Taştaki Mercanduzu izine bakıyorum.")
    assert "Mercanduzu" in json.dumps(party.view(owner), ensure_ascii=False)
    party.say(owner, "Taşın üstündeki Safirbalta izine bakıyorum.")
    assert "Safirbalta" in json.dumps(party.view(other), ensure_ascii=False)


@pytest.mark.parametrize("owner,other", [BOTH, BOTH[::-1]])
def test_every_private_line_covers_one_more_and_no_chain_follows(tmp_path, owner, other):
    party = Party(tmp_path, 2, decide=lambda turn: Decision(f"{turn.action} Duyuldu."), session="karanlik-gecit")
    party.say(owner, "DM, kimse duymasın, Kilimtas bende.", "Şöyle ki.", "Gokcamuru çantamda.")
    seen = json.dumps(party.view(other), ensure_ascii=False)
    assert "Kilimtas" not in seen and "Gokcamuru" not in seen
    mine = [line for line in party.view(owner)["messages"] if line["author"] == owner]
    assert len(mine) == 3 and all(line.get("own") for line in mine)
    party.say(owner, "Taşın üstündeki Safirbalta izine bakıyorum.")
    assert "Safirbalta" in json.dumps(party.view(other), ensure_ascii=False)


def test_a_line_private_in_its_own_right_opens_a_new_one():
    secret, next_line = ("DM, bu gizli.", False), ("Altın bende.", True)
    assert grants_privacy(secret) and not grants_privacy(next_line, secret)
    assert grants_privacy(("DM, bunu da kimse duymasın.", False), secret)
    # Yazıda açık, duyulan öteki hâli özel olan söz de kendiliğinden özeldir.
    assert grants_privacy(next_line)
