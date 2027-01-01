"""Üçüncü paket: ayrı yazılan işlerin birbirine değdiği yerler (simüle, sahte DM)."""

import json
from threading import Thread
from time import monotonic

import dm_queue
import intro
from test_story_after import BASE, Table
from v4_campaign import Campaign

THROWN = "Sonrasında, pelerinimi ıslatıp alevin üzerine atıyorum ve diyorum ki,"


def test_a_question_to_the_dm_is_answered_alone_while_the_friend_talks(tmp_path):
    """Kendi geçmişini soran söz arkadaşınınkiyle aynı cevaba girmez; arkadaşının sözü de kaybolmaz."""
    table = Table(tmp_path, seats=("onur", "guest"), dm="Lamba titriyor.", covers=True)
    talk = [
        Thread(target=table.say, args=("Bence burada bekleyelim.", "guest")),
        Thread(target=table.say, args=("DM, benim kılıcımın adı neydi?",)),
    ]
    for thread in talk:
        thread.start()
    for thread in talk:
        thread.join(15)
    turns = {turn.action: turn for turn in table.turns}
    asked = turns["DM, benim kılıcımın adı neydi?"]
    assert asked.to_table
    if other := turns.get("Bence burada bekleyelim."):
        assert not other.together  # soru kendi turunu yürütür, başkasının cevabına eklenmez


def test_the_friend_hears_the_cleaned_words_too(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"), dm="Lamba titriyor.", covers=True)
    raw = "Bence bekleyelim. Bence bekleyelim."
    talk = [
        Thread(target=table.say, args=("Selma, burası neresi?",)),
        Thread(target=table.post, args=("/table", {"text": raw, "spoken": True}, "guest")),
    ]
    for thread in talk:
        thread.start()
    for thread in talk:
        thread.join(15)
    said = {turn.action for turn in table.turns} | {text for turn in table.turns for *_, text in turn.together}
    assert "Bence bekleyelim." in said and raw not in said


def test_one_player_never_waits(tmp_path, monkeypatch):
    # Bekleme uzatılır: yapılırsa kesin görülür, yavaş makine ise beklemiş sayılmaz.
    monkeypatch.setattr(dm_queue, "SETTLE", 20.0)
    monkeypatch.setattr(dm_queue, "HOLD_MAX", 20.0)
    table = Table(tmp_path, dm="Lamba titriyor.")
    table.say("Etrafıma bakıyorum.")
    started = monotonic()
    table.say("Selma, burası neresi?")
    assert monotonic() - started < 10


def test_dm_dur_during_the_opening_speech_reaches_the_friend(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"), dm="Lamba titriyor.")
    intro.save(table.store, table.scene, "Hoş geldiniz.\n\nToran kuzeyden geliyor.\n\nGözlerinizi açın.")
    speech = intro.told(table.store, table.scene)
    table.players["onur"].post(f"{BASE}/voice-floor?through={speech['id']}", json={}).raise_for_status()
    floor = table.players["guest"].get(f"{BASE}/voice-floor").json()["floor"]
    assert floor["after"] >= speech["id"]


def test_the_old_table_forgets_the_insight_roll_nobody_asked_for(tmp_path):
    table = Table(tmp_path)
    table.say(THROWN)
    assert not table.view()["rules"]["check"]
    said = next(m["id"] for m in table.view()["messages"] if m["text"] == THROWN)
    # Eski sürümün bıraktığı kayıt: bu sözden açılmış, hiç atılmamış Insight.
    table.store.rules.offer_auto(table.scene, "onur", "insight", f"auto-check:{said}", dc=12, origin="player")
    assert table.store.rules.pending_check(table.scene, "onur") is None
    assert not table.view()["rules"]["check"]
    assert table.say("Insight zarı atmak istiyorum.")["kind"] == "ignored"
    assert not table.view()["rules"]["check"]
    reply = table.post(
        "/table",
        {"text": "Insight zarı atmak istiyorum.", "roll_target": "Muhafız", "roll_goal": "yalan söylüyor mu anlamak"},
    )
    assert reply.status_code == 200, reply.text
    assert table.store.rules.pending_check(table.scene, "onur")["label"].startswith("Insight")


def test_the_old_table_gives_orlim_his_voice_back(tmp_path):
    """27 Aralık'taki oyunda "Orlim'den uzaklaşırken" cümlesi Orlim'i kapatmıştı; güncellenen oyunda yine konuşur."""
    reply = 'Orlim yelkeni omzuna atıyor. "Söyle, dinliyorum."'
    table = Table(tmp_path, "yanan-rihtim", dm=reply)
    table.say("Etrafıma bakıyorum.")
    campaign = Campaign(table.store, table.scene, ("onur",))
    wrong = "Orlim'den uzaklaşırken botun halkasına uzanıyorsun."
    with table.store._transaction(write=True) as db:
        db.execute(
            "INSERT INTO table_messages(scope, author, request_key, text) VALUES (?, 'dm', 'internal-turn:eski', ?)",
            (json.dumps(table.scene), wrong),
        )
        data = campaign.load(db)
        data["closed"].setdefault("yanan-rihtim", {})["alley"] = ["companion_orlim"]
        campaign.save(db, data)
    assert campaign.can_speak(table.scene, "companion_orlim")
    table.say("Orlim, bana yardım eder misin?")
    assert table.heard()[-1] == reply
