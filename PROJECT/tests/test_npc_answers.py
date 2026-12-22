"""Adıyla seslenilen kişi susmaz ve kendi cümlesini yinelemez (22.12 canlı ölçümünün bulguları)."""

import json

import pytest
from dm_turn import build_turn
from npc_profiles import load_profiles, speaker_note
from ollama_dm import ProviderUnavailable, make_dm
from openings import DEFAULT_OPENING, load_openings
from player_intent import scene_entities
from vision import vision_of

from game_store import GameStore, Scene
from room_app import create_app

OPENINGS = load_openings()
ELSEWHERE = [key for key in OPENINGS if key != DEFAULT_OPENING]


class Table:
    def __init__(self, path, opening):
        self.scene = Scene("vaelthar", "masa-test", opening, "alley")
        self.store = GameStore(path / "table.sqlite")
        create_app(self.store, {"onur": "lead", "guest": "side"}, adventure=True, room_scope=self.scene)
        if vision_of(self.scene):  # nöbetçi avluda değil, merdivendedir
            with self.store._transaction(write=True) as db:
                self.store.vision._save(db, self.scene, {"at": "merdiven"})
        self.count = 0
        self.sent = []

    def ask(self, line, *replies, target="opponent_bandit", intent="npc_speech"):
        """Oyuncu sözü; ``replies`` modelin sırayla vereceği anlatımlar (sonuncusu yinelenir)."""
        self.count += 1
        entry = self.store.post_table_message(self.scene, "onur", f"m{self.count}", line)
        turn = build_turn(self.store, self.scene, "onur", line, current_message_id=entry["id"])
        self.sent = []

        def chat(payload):
            text = replies[min(len(self.sent), len(replies) - 1)]
            self.sent.append(json.loads(payload["messages"][1]["content"]))
            if text is None:
                raise ProviderUnavailable(status=503)
            reply = {"narration": text, "intent": intent, "target_id": target, "allow_attack": False}
            return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}

        decision = make_dm("x", chat)(turn)
        self.store.record_dm_decision(self.scene, "onur", entry["id"], decision.narration, None)
        return decision


@pytest.fixture
def table(tmp_path):
    return lambda opening: Table(tmp_path, opening)


@pytest.mark.parametrize("key", ELSEWHERE)
def test_an_enemy_who_never_gets_a_valid_answer_still_says_its_name(table, key):
    enemy = OPENINGS[key]["enemy"]
    decision = table(key).ask(f"{enemy['name']}, adın ne senin?", "Sis.")
    assert decision.fallback and decision.narration.startswith(enemy["name"])
    assert enemy["title"] in decision.narration


@pytest.mark.parametrize("key", ELSEWHERE)
def test_the_name_question_gives_the_recorded_title_to_the_model(table, key):
    enemy = OPENINGS[key]["enemy"]
    game = table(key)
    game.ask(f"{enemy['name']}, adın ne senin?", f'{enemy["title"]} gülümsüyor. "Adım {enemy["title"]}."')
    assert len(game.sent) == 1  # kendi unvanıyla anılması ret sebebi değil
    assert f"aynen şöyle söyler: {enemy['title']}." in game.sent[0]["speaker_note"]
    assert enemy["title"] in json.dumps(load_profiles()[OPENINGS[key]["enemy_card"]], ensure_ascii=False)


def test_a_person_can_name_someone_else_in_their_own_words(table):
    text = '"Rhoswen mi yolladı seni?" Kaçak avcı geri çekiliyor.'
    game = table("kok-kapisi")
    assert game.ask("Kaçak avcı, bırak da geçelim.", text).narration == text and len(game.sent) == 1


def test_a_wrong_label_does_not_silence_the_right_speaker(table):
    text = 'Korsan başını yana eğiyor. "Önce kayığıma yol açın."'
    game = table("yanan-rihtim")
    assert game.ask("Korsan, bırak da geçelim.", text, target=None).narration == text and len(game.sent) == 1


def test_another_person_cannot_answer_instead(table):
    decision = table("yanan-rihtim").ask("Korsan, bırak da geçelim.", 'Nesvar öne çıkıyor. "Ben cevap vereyim."')
    assert decision.fallback and decision.narration.startswith("Korsan") and "Nesvar" not in decision.narration


def test_dodges_do_not_repeat_in_a_row(table):
    game = table("yanan-rihtim")
    lines = [game.ask("Korsan, bırak da geçelim.", "Sis.").narration for _ in range(3)]
    assert len(set(lines)) == 3


def test_an_old_sentence_is_asked_again_then_cut(table):
    game = table("kul-firtinasi")
    old = "Yedi kişi ve bebek içeride bekliyor."
    game.ask("Ysald, senin derdin ne?", f'Ysald kapıya yaslanıyor. "{old}"', target="guard_ysald")
    decision = game.ask(
        "Ysald, kapıyı kim tutuyor?",
        f'Kül savruluyor, Ysald gözünü kısıyor. "{old}"',
        f'Ysald kolunu kapının koluna atıyor. "{old} Kapıyı ben tutuyorum."',
        target="guard_ysald",
    )
    assert len(game.sent) == 2 and "aynen yineledi" in game.sent[1]["retry_note"]
    assert decision.narration == 'Ysald kolunu kapının koluna atıyor. "Kapıyı ben tutuyorum."'


def test_one_answer_does_not_say_the_same_sentence_twice(table):
    line = "Kayığım aşağıda, adamım kürekte."
    text = f'Korsan sırıtıyor. "{line}" Rıhtımı süzüyor. "{line} Çekil."'
    decision = table("yanan-rihtim").ask("Korsan, bırak da geçelim.", text)
    assert decision.narration.count(line) == 1 and decision.narration.endswith('"Çekil."')


def test_a_cover_story_leaves_the_note_once_it_was_heard():
    card = load_profiles()["guard_kallis"]
    assert card["cover"] in speaker_note("Kallis", card) and card["tell"] in speaker_note("Kallis", card)
    heard = [f'Kallis defterin son sayfasını başparmağıyla kapalı tutuyor. "{card["cover"]}"']
    note = speaker_note("Kallis", card, heard=heard)
    assert card["cover"] not in note and card["tell"] not in note and "yineleme" in note


def test_a_worry_reaches_the_model_only_when_the_player_touches_it(table):
    card, game = load_profiles()["guard_nesvar"], table("yanan-rihtim")
    reply = 'Nesvar baltayı indiriyor. "Ona güvenmem."'
    for line, open_topic in (
        ("Nesvar, korsan hakkında ne düşünüyorsun?", False),
        ("Nesvar, senin derdin ne?", True),
        ("Nesvar, yük listesi tam mı?", True),
    ):
        game.ask(line, reply, target="guard_nesvar")
        sent = json.dumps(game.sent[0], ensure_ascii=False)
        assert (card["cover"] in sent) == open_topic, line


def test_a_nearly_identical_sentence_counts_as_a_repeat(table):
    # Canlı ölçümde Nesvar'ın art arda verdiği iki cevap.
    game = table("yanan-rihtim")
    first = "Rüzgâr karadan esiyor, bir olan halattır, iki olan alevdir, üçüncü istediğimse bu mahallenin ayakta kalmasıdır."
    again = "Bir olan rüzgârdır, iki olan alevdir, üçüncü istediğimse bu mahallenin ayakta kalmasıdır;"
    game.ask("Nesvar, senin derdin ne?", f'Nesvar listeyi itiyor. "{first}"', target="guard_nesvar")
    decision = game.ask(
        "Nesvar, korsan hakkında ne düşünüyorsun?",
        f'Rıhtım muhafızı sapı kavrıyor. "{again} ona güvenmem."',
        target="guard_nesvar",
    )
    assert len(game.sent) == 2 and decision.narration.endswith('"ona güvenmem."')


def test_a_provider_that_drops_on_the_second_try_does_not_silence_the_person(table):
    decision = table("yanan-rihtim").ask("Korsan, adın ne senin?", "Sis.", None)
    assert decision.fallback and "Kadife Amiral Sahruun" in decision.narration


def test_a_rejected_reply_never_falls_to_the_idle_scene_line(table):
    decision = table("kirik-mercek").ask(
        "Kallis, hırsız hakkında ne düşünüyorsun?", 'Kallis eğiliyor. "Onu Zorblax\'a sor."', target="guard_kallis"
    )
    assert decision.fallback and decision.narration.startswith("Kallis") and '"' in decision.narration


def test_where_am_i_names_the_place_even_when_the_model_calls_it_table_talk(table):
    decision = table("kok-kapisi").ask(
        "Neredeyim, burada ne oluyor?", "Dallar kımıldıyor, bir ses geliyor.", target=None, intent="out_of_character"
    )
    assert "Kök Kapısı" in decision.narration


@pytest.mark.parametrize("key", ELSEWHERE)
def test_a_title_belongs_to_the_enemy_only(key):
    title = OPENINGS[key]["enemy"]["title"]
    owners = [e.id for e in scene_entities(Scene("v", "m", key, "alley"), False) if title in e.aliases]
    assert owners == ["opponent_bandit"]


def test_a_rule_number_is_not_an_invented_name(table):
    text = 'Kallis başını sallıyor. "Şey, Madde Kırk İki der ki hırsız çıkmaz."'
    game = table("kirik-mercek")
    decision = game.ask("Kallis, hırsız hakkında ne düşünüyorsun?", text, target="guard_kallis")
    assert decision.narration == text and len(game.sent) == 1
