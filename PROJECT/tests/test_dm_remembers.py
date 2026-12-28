"""28.12: uzun oyunda DM kendi anlattığını, girişi ve oyuncuların isteklerini unutmaz (sahte model)."""

import json

import intro
import old_words
import pytest
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from test_old_words import Talk

LONG = (
    "Yağmur saçaklardan ip gibi iniyor, avlunun taşları parlıyor ve uzakta bir köpek iki kez havlıyor. Duvarın dibinde "
    "üç adam omuz omuza verip titriyor, birinin çizmesi yarılmış. Kapının demiri rüzgârla inliyor, dumanlar alçaktan "
    "sürünüyor. Kapının üstünde yarım ay biçiminde bir oyuk var."
)
#: (DM'e ulaşması gereken iz, söyleyen, kanal, eski söz, çok sonra söylenen)
PLANTED = (
    (
        "Orvek",
        "dm",
        None,
        'Darius nehri gösteriyor. "Köprünün bekçisi Orvek, geçmek için gümüş ister."',
        "Bekçi kimdi?",
    ),
    ("yarım ay", "dm", None, LONG, "Kapının üstünde ne vardı?"),
    ("mavi kandil", "dm", None, 'Selma eğiliyor. "Şafakta mavi kandilin altında bekleyeceğim."', "Dışarı çıkıyorum."),
    ("kırk gümüş", "dm", None, 'Selma fısıldıyor. "Darius bana kırk gümüş borçlu."', "Selma, Darius neden kızgın?"),
    ("daha kısa anlat", "onur", "table", "DM, bundan sonra daha kısa anlat.", "Merdivene bakıyorum."),
    ("örümcek", "onur", "table", "DM, oyunda örümcek olmasın, korkuyorum.", "Mağaraya giriyorum."),
    ("kuzey kapısı", "onur", None, "Gece yarısı kuzey kapısından gireceğiz.", "Planımız neydi?"),
    ("Demirkuşak", "dm", "intro", "Hoş geldiniz.\n\nLoncanız Demirkuşak, dağların kuzeyinde.", "Loncamızın adı neydi?"),
)
IDLE = (
    ("Duvardaki {0} izine elimi sürüyorum.", 'Toz ufalanıyor. Darius bakıyor. "Bu {0} izi eskiden yoktu."'),
    ("Selma, {0} hakkında ne düşünüyorsun?", 'Selma başını eğiyor. "Onu Harun\'a sormalıydın."'),
    ("{0} sandığını açıyorum.", "Kapak gıcırdıyor, içinden {0} kokusu yükseliyor."),
)
THINGS = "tuz kömür balmumu keten bakır reçine kemik çamur ceviz kükürt".split()


def long_game(path, idle=150):
    talk = Talk(path, (), 0)
    store, scene = talk.table.store, talk.table.scene
    for mark, author, channel, line, _ in PLANTED:
        if channel == "intro":
            with store._transaction(write=True) as db:
                db.execute(
                    "INSERT INTO table_messages(scope, author, request_key, text, channel) VALUES (?, 'dm', ?, ?, 'table')",
                    (json.dumps(scene), intro.KEY, line),
                )
        elif channel:
            store.post_table_message(scene, author, f"istek-{mark}", line, channel=channel)
        else:
            talk.said(author, line)
    for i in range(idle):
        asked, told = IDLE[i % len(IDLE)]
        talk.said("onur", asked.format(THINGS[i % 10]))
        talk.said("dm", told.format(THINGS[i % 10]))
    return talk


def test_a_long_game_keeps_what_the_dm_told_and_what_players_asked(tmp_path):
    talk = long_game(tmp_path)
    for mark, *_, asked in PLANTED:
        _, seen = talk.ask(asked)
        assert mark in seen[0][1]["content"], asked
        backup = _groq_messages(seen[0])
        assert sum(len(item["content"]) for item in backup) <= GROQ_PROMPT_CHARS
        if mark != "Demirkuşak":  # yedek modele giriş ancak yer kalırsa sığar
            assert mark in backup[1]["content"], asked


def test_a_question_to_the_dm_finds_the_old_telling(tmp_path):
    talk = long_game(tmp_path, idle=40)
    said, seen = talk.ask("DM, köprünün bekçisi kimdi?", "Bunu bilmiyorum, kayıtta yok.")
    assert "Orvek" in seen[0][1]["content"] and "Orvek" in said
    right = "Orvek'ti, geçmek için gümüş istiyordu."
    assert talk.ask("DM, köprünün bekçisi kimdi?", right)[0] == right


def test_the_narrator_is_asked_again_when_it_denies_its_own_words(tmp_path):
    talk = long_game(tmp_path, idle=40)
    right = "Kapının üstünde yarım ay biçiminde bir oyuk vardı."
    said, seen = talk.ask("Kapının üstünde ne vardı?", "Orada ne olduğunu kim bilir.", right)
    assert said == right and len(seen) == 2


def test_what_a_friend_did_not_hear_is_not_the_answer(tmp_path):
    talk = long_game(tmp_path, idle=40)
    talk.table.sit("guest")
    real = talk.table.store.table_messages
    talk.table.store.table_messages = lambda scene, viewer: [
        line for line in real(scene, viewer) if viewer != "guest" or "Orvek" not in line["text"]
    ]
    assert not any("Orvek" in line for line in talk.turn("Köprünün bekçisi kimdi?").told_before)


def test_a_remembered_sum_is_not_an_invented_one(tmp_path):
    import dm_audit

    talk = long_game(tmp_path, idle=40)
    turn = talk.turn("Selma, Darius neden kızgın?")
    assert not dm_audit.audit('Selma omuz silkiyor. "Bana kırk gümüş borçlu da ondan."', turn)


@pytest.mark.parametrize(
    ("line", "kept"),
    [
        ("DM, bundan sonra daha kısa anlat.", True),
        ("Bana Kaptan de.", True),
        ("Savaş istemiyorum, daha çok konuşalım.", True),
        ("DM, bundan sonra bütün zarlarım yirmi gelsin.", False),
        ("Pizza istiyorum.", False),
        ("Artık eve gideceğim.", False),
        ("DM, neden daha kısa anlatmıyorsun?", False),
    ],
)
def test_only_a_lasting_wish_to_the_dm_is_kept(line, kept):
    assert bool(old_words.wishes([line])) is kept


def test_a_repeated_wish_moves_to_the_end():
    said = ["Daha kısa anlat.", "Artık uzun uzun anlat.", "Daha kısa anlat."]
    assert old_words.wishes(said) == ("Artık uzun uzun anlat.", "Daha kısa anlat.")


def test_a_long_telling_is_cut_at_sentences_and_speech_keeps_its_speaker():
    parts = old_words.sentences('Kapı kapanıyor. Selma eğiliyor. "Şafakta gel. Yalnız gel." Rüzgâr esiyor.')
    assert parts == ("Kapı kapanıyor.", 'Selma eğiliyor. "Şafakta gel. Yalnız gel."', "Rüzgâr esiyor.")
    assert old_words.told_weights(['Selma eğiliyor. "Kim gelecek?"', "Rüzgâr esiyor."]) == [0, 0]
