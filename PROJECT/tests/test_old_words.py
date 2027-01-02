"""26.12: eski sözler unutulmaz, hatırlanan ad uydurma sayılmaz, sıra dışı hamle geçiştirilmez (sahte model)."""

import json
from contextlib import suppress

import dm_audit
import old_words
import pytest
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from dm_turn import build_turn
from ollama_dm import InvalidDMResponse, is_clarification, make_dm, told_answer
from test_journey import close_first
from test_plain_questions import play
from test_story_after import Table

#: (DM'e ulaşması gereken iz, oyuncunun eski sözü, çok sonra söylediği)
SAID = (
    ("Karayel", "Kılıcıma Karayel adını verdim.", "Kılıcımın adı neydi?"),
    ("Elira", "Selma, kardeşim Elira'yı arıyorum, üç yıl önce kayboldu.", "Bu kadın kardeşime benziyor mu?"),
    ("çeşme", "Atımı çeşmenin yanına bağladım.", "Atım neredeydi?"),
    ("tüccar", "Selma, ben kuzeyli bir tüccarım, asker değilim.", "Kendimi nasıl tanıtmıştım?"),
    ("ıslık", "Bundan sonra tehlike görürsem iki kısa ıslık çalacağım.", "İşaretimiz neydi?"),
    ("yumurta", "Cebime bulduğum mavi yumurtayı koydum.", "Cebimde ne vardı?"),
)
IDLE = ("Zemine bakıyorum.", "Duvarı yokluyorum.", "Bir süre bekliyorum.", "Fenerimi yakıyorum.")


class Talk:
    def __init__(self, path, lines=(), idle=40):
        self.table, self.count = Table(path), 0
        for line in lines:
            self.said("onur", line)
            self.said("dm", "Lamba titriyor.")
        for i in range(idle):
            self.said("onur", IDLE[i % len(IDLE)])
            self.said("dm", f"Taş soğuk, gölge {('uzun', 'kısa', 'ince')[i % 3]}.")

    def said(self, author, text):
        self.count += 1
        self.table.store.post_table_message(self.table.scene, author, f"eski{self.count}", text)

    def turn(self, text, player="onur"):
        return build_turn(self.table.store, self.table.scene, player, text)

    def ask(self, text, *answers):
        """(yayınlanan söz, modele giden istemler)."""
        turn, seen = self.turn(text), []

        def chat(payload):
            seen.append(payload["messages"])
            told = answers[min(len(seen), len(answers)) - 1] if answers else "Lamba titriyor yavaşça."
            reply = {"narration": told, "intent": turn.intent.kind, "target_id": turn.intent.target_id}
            return {"message": {"content": json.dumps({**reply, "allow_attack": False}, ensure_ascii=False)}}

        said = None
        with suppress(InvalidDMResponse):
            said = make_dm("mock", chat)(turn).narration
        return said, seen


@pytest.mark.parametrize("far", [False, True])
def test_old_words_reach_both_models(tmp_path, far):
    talk = Talk(tmp_path, [line for _, line, _ in SAID])
    if far:  # iki bölüm sonra, Saltholm'da
        close_first(tmp_path, table=talk.table)
        talk.table.go("Saltholm'a doğru yola çıkıyoruz.")
    for mark, _, asked in SAID:
        _, seen = talk.ask(asked)
        assert mark in seen[0][1]["content"], asked
        backup = _groq_messages(seen[0])
        assert mark in backup[1]["content"], asked
        assert sum(len(item["content"]) for item in backup) <= GROQ_PROMPT_CHARS


def test_a_remembered_name_is_not_an_invented_one(tmp_path):
    talk = Talk(tmp_path, ["Kılıcıma Karayel adını verdim."])
    told = "Kınından çıkan Karayel fenerin ışığını ikiye bölüyor."
    said, seen = talk.ask("Kılıcımı kınından çekiyorum.", told)
    assert said == told and len(seen) == 1
    assert [issue.kind for issue in dm_audit.audit("Kınından çıkan Vorgath parlıyor.", talk.turn("Bakıyorum."))]


def test_the_table_answers_what_the_player_said_even_if_the_model_forgets(tmp_path):
    talk = Talk(tmp_path, [line for _, line, _ in SAID])
    said, seen = talk.ask("Kılıcımın adı neydi?", "Kılıcının bir adı olduğunu kimse bilmiyor.")
    assert said == "Karayel demiştin." and len(seen) == 1
    said, _ = talk.ask("Atım neredeydi?", "Etrafta at görünmüyor.")
    assert "çeşmenin yanına bağladım" in said
    good = "Karayel, kabzasındaki çentikten belli."
    assert talk.ask("Kılıcımın adı neydi?", good)[0] == good


def test_nothing_is_made_up_for_what_was_never_said():
    assert told_answer("Atım neredeydi?", ("Kapıya bakıyorum.",), to_dm=True) is None
    assert (
        told_answer("Kapı neredeydi?", ("Kapıya bakıyorum.",), to_dm=True) is None
    )  # bakmak bir şey bırakmak değildir
    assert told_answer("Kılıcımın adı neydi?", ("Kılıcımı çekiyorum.",)) is None
    # Başkasının sözü sorulunca oyuncunun kendi sözü okunmaz.
    assert told_answer("Bekçi ne demişti?", ("Bekçiye yaklaşıyorum.",), to_dm=True) is None
    assert told_answer("Bekçi kimdi, ne vardı elinde?", ("Bekçinin eline para veriyorum.",), to_dm=True) is None
    assert told_answer("Kılıcımın adı neydi?", ("kılıcıma karayel adını verdim",))[0] == "Karayel demiştin."


def test_what_a_friend_did_not_hear_is_not_said_aloud(tmp_path):
    talk = Talk(tmp_path, ["Atımı çeşmenin yanına bağladım."], idle=0)
    talk.table.sit("guest")
    real = talk.table.store.table_messages

    def apart(scene, viewer):
        return [line for line in real(scene, viewer) if viewer != "guest" or "çeşme" not in line["text"]]

    assert any("çeşme" in line for line in talk.turn("Atım neredeydi?").own_words)
    talk.table.store.table_messages = apart
    assert not any("çeşme" in line for line in talk.turn("Atım neredeydi?").own_words)


@pytest.mark.parametrize("idle", [0, 24])
def test_fisilti_yakin_ve_eski_diyalogdan_sizmaz(tmp_path, idle):
    talk = Talk(tmp_path, idle=0)
    talk.table.sit("guest")
    store, scene = talk.table.store, talk.table.scene
    store.post_table_message(scene, "onur", "ozel", "Selma, kılıcıma Poyrazizi adını verdim.", private=True)
    store.post_table_message(scene, "dm", "yanit", 'Selma: "Poyrazizi güzel bir ad."', near="onur", private=True)
    for i in range(idle):
        talk.said("dm", "Rüzgâr esiyor.")
    for seat in ("onur", "guest"):
        turn = talk.turn("Selma, kılıcımın adı neydi?", seat)
        assert "Poyrazizi" not in repr(turn)
    _, seen = talk.ask("Kılıcımın adı neydi?")
    assert seen and "Poyrazizi" not in json.dumps(seen)


def test_an_old_line_returns_by_itself_once_and_never_a_whisper():
    older = [("onur", "Selma'nın kulağına fısıldıyorum: adım aslında Bera."), ("dm", "Selma susuyor.")]
    older += [("onur", "Kılıcıma Karayel adını verdim."), ("dm", "Karayel ha, diyor Darius.")]
    older += [("onur", "Köprüden değil, dereden yürüyelim."), ("dm", "Su soğuk.")]
    assert old_words.returning(older, (), 14) is None
    assert old_words.returning(older, (), 15) == ("onur", "Kılıcıma Karayel adını verdim.")
    assert old_words.returning(older, (), 23) == ("onur", "Köprüden değil, dereden yürüyelim.")
    # DM onu sonradan andıysa bir daha seçilmez.
    later = [(9, "Karayel kınında ısınıyor.")]
    assert old_words.returning(older, later, 15) == ("onur", "Köprüden değil, dereden yürüyelim.")
    assert old_words.returning(older[:2], (), 15) is None


def test_the_returning_line_reaches_the_model_in_a_calm_turn(tmp_path):
    talk = Talk(tmp_path, ["Kılıcıma Karayel adını verdim."], idle=21)  # 22 söz; sıradaki 23.
    turn = talk.turn("Kapının tokmağını yokluyorum.")
    assert turn.old_line == ("onur", "Kılıcıma Karayel adını verdim.")
    _, seen = talk.ask("Kapının tokmağını yokluyorum.")
    assert json.loads(seen[0][1]["content"])["geri_donen_soz"]["soz"].startswith("Kılıcıma")
    talk.said("onur", "Bekliyorum.")
    assert talk.turn("Kapının tokmağını yokluyorum.").old_line is None


def test_a_shrug_is_not_an_answer_to_a_deed():
    deed = "Kazanı kalkan gibi kullanıp yokuştan aşağı yuvarlıyorum."
    good = "Kazan ilk taşta çınlıyor, ikincide yön değiştirip çamura saplanıyor."
    for shrug in ("Selma sana bakıyor. Kısa bir sessizlik oluyor.", "Darius omuz silkiyor ve bekliyor."):
        decision, seen = play(deed, shrug, good, intent="action")
        assert decision.narration == good and "Kazanı" in seen[1]["retry_note"]
    decision, seen = play(deed, good, intent="action")
    assert len(seen) == 1 and "sıra dışı" in seen[0]["hamle_kapsami"] and "Kazanı" in seen[0]["hamlenin_sozleri"]
    # İkinci cevap da jestse oyuncu bir üçüncüyü beklemez.
    decision, seen = play(deed, "Selma sana bakıyor.", "Darius omuz silkiyor ve bekliyor.", intent="action")
    assert len(seen) == 2 and decision.narration


def test_plain_deeds_stay_plain():
    assert not old_words.odd("Kapıyı açıyorum.") and old_words.odd("Pelerinimi yelken niyetine geriyorum.")
    assert not old_words.passes_over("Kapıyı açıyorum.", "Menteşe gıcırdıyor, kapı aralanıyor.")
    assert not old_words.passes_over("Kapıyı açıyorum.", "Menteşeden pas dökülüyor.")
    assert not old_words.passes_over("Bekliyorum.", "Kısa bir sessizlik oluyor.")


def test_a_person_never_says_they_did_not_understand_twice():
    confused = 'Selma kaşlarını çatıyor. "Ne dedin, anlamadım."'
    said = play("Selma, su ne durumda?", confused, confused, intent="npc_speech", target="guard_selma")[0].narration
    assert "anlamad" not in said and "Selma" in said


def test_an_empty_word_is_asked_in_the_voice_of_someone_there():
    said = play("Şey...", {"narration": ""}, {"narration": ""})[0].narration
    assert is_clarification(said) and said.startswith("Selma") and '"' in said


def test_a_promise_is_not_brushed_off_when_the_model_fails():
    said = play("Selma, sana ip getireceğim.", {"narration": ""}, {"narration": ""}, intent="npc_speech")[0].narration
    assert "Başka bir şey sor" not in said and "Selma" in said


def test_the_backup_model_knows_how_to_tell_a_scene(tmp_path):
    _, seen = Talk(tmp_path, idle=0).ask("Kapıyı açıyorum.")
    context = json.loads(_groq_messages(seen[0])[1]["content"])
    assert "nesne ve fiil" in context["anlati"]
