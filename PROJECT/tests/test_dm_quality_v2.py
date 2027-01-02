"""Sesle/masa dışından zar, STT sahte cümleleri, hedefsiz saldırı, DM tekrar ve yetenek seçimi."""

import json
from contextlib import ExitStack
from fractions import Fraction

import pytest
from d20_odds import AttackOdds
from dm_style import rest_worn, trim_worn_ambience
from dm_turn import Decision, TurnContext, ooc_notes_for
from fastapi.testclient import TestClient
from ollama_dm import make_dm, too_repetitive, worn_ambience
from player_intent import recent_target, resolve, scene_entities, with_context_target
from reflex import is_hallucination
from roll_intent import detect

from game_store import GameStore, Scene
from room_app import create_app

BASE = "/api/scenes/alley"
RAIN = [
    ("dm", "Yağmurun taşı döven sesi sürerken Selma sana döner."),
    ("dm", "Yağmur damlaları demir kapakta ritim tutarken Selma kollarını kavuşturur."),
    ("dm", "Yağmurun boğuk yankısı sürerken Selma bakışını kaçırır."),
]


@pytest.mark.parametrize(
    "text", ["Insightslarını tekrar denemek istiyorum", "insayt zarını tekrar atayım", "Insight zarı denemek istiyorum"]
)
def test_retry_phrasing_is_an_explicit_request(text):
    found = detect(text)
    assert found and found.explicit and found.key == "insight"


@pytest.mark.parametrize(
    "text",
    [
        "alo diyem kardeşim beni duyuyor musun",
        "Selma benzer ne Selma",
        "Merhaba",
        "Sonday",
        "İzlediğiniz için teşekkür ederim",
    ],
)
def test_chatter_never_opens_a_roll(text):
    assert detect(text) is None


def test_recognizer_artifacts_are_not_player_speech():
    assert is_hallucination("İzlediğiniz için teşekkür ederim.")
    assert is_hallucination("Altyazı M.K.")
    assert not is_hallucination("Selma, izlediğiniz yolu bana anlatır mısın, kapıya kadar götürür müsün")


def test_blow_without_a_named_target_binds_to_the_last_person_talked_to():
    entities = scene_entities("alley", False)
    intent = resolve("Suratına şamarı vurdum.", entities)
    assert intent.attack and intent.target_id is None
    target = recent_target(["Selma benzer ne Selma", "alo"], entities)
    assert target == "guard_selma"
    assert with_context_target(intent, target).target_id == "guard_selma"
    assert not resolve("tokat atsam", entities).attack


def test_ooc_notes_cover_the_last_two_dm_turns_only():
    history = [
        {"id": 1, "author": "dm", "text": "a", "channel": "character"},
        {"id": 2, "author": "onur", "text": "kısa anlat", "channel": "table"},
        {"id": 3, "author": "dm", "text": "b", "channel": "character"},
        {"id": 4, "author": "dm", "text": "c", "channel": "character"},
    ]
    assert ooc_notes_for(history, "onur") == ()
    assert ooc_notes_for(history[:3], "onur") == ("kısa anlat",)


def test_the_players_own_river_is_not_a_worn_word():
    river = (("dm", "Dere taşıyor."), ("dm", "Derede bir dal dönüyor."))
    assert "dere" in worn_ambience(river) and "dere" not in worn_ambience(river, "Halatı dereye atıyorum.")
    assert not too_repetitive("Halat derede geriliyor, düğüm tutuyor.", river, "Halatı dereye atıyorum.")
    assert trim_worn_ambience("Dere kabarırken, içeriden ses geliyor.", river) == "İçeriden ses geliyor."
    coat = "Adam ıslak pelerinini çıkarıp, onu sana uzatıyor."
    assert trim_worn_ambience(coat, river) == coat


def test_worn_ambience_and_repetition_detection():
    assert "yagmur" in worn_ambience(RAIN)
    assert too_repetitive("Selma omzunu kapağa dayıyor. Yağmur hâlâ yağıyor.", RAIN)
    assert not too_repetitive("Selma menteşeyi gösteriyor; paslı demir parmaklarının altında ufalanıyor.", RAIN)
    assert too_repetitive("Yağmurun taşı döven sesi sürerken Selma yine sana döner.", RAIN)


def make_turn(action, dialogue=(), **extra):
    return TurnContext(
        "Ne olur?",
        Scene("w", "c", "s", "alley"),
        action,
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        tuple(dialogue),
        **extra,
    )


def reply(narration, **fields):
    return {
        "message": {
            "content": json.dumps(
                {"narration": narration, "intent": "action", "target_id": None, "allow_attack": False, **fields}
            )
        }
    }


def test_repeated_pattern_is_asked_again_once_with_a_warning_and_then_accepted():
    sent = []
    answers = iter(
        [
            reply("Yağmurun taşı döven sesi sürerken Selma sana döner."),
            reply("Selma menteşeyi gösteriyor; demir parmaklarının altında ufalanıyor."),
        ]
    )

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        return next(answers)

    decision = make_dm("fixture", chat)(make_turn("Kapağı inceliyorum.", RAIN))
    assert len(sent) == 2 and "retry_note" in sent[1] and "retry_note" not in sent[0]
    assert "menteşe" in decision.narration
    assert "yagmur" in sent[0]["variety_scope"].replace("ğ", "g").lower() or "yağmur" in sent[0]["variety_scope"]


def test_dm_check_gets_a_short_reason_and_ooc_notes_reach_the_prompt():
    sent = []

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        return reply(
            "Selma gözlerini kaçırmadan duruyor.",
            check_skill="insight",
            check_difficulty="medium",
            check_reason="Yüzündeki kararsızlığı okumak sezgi istiyor.",
        )

    decision = make_dm("fixture", chat)(make_turn("Selma'nın yüzüne bakıyorum.", ooc_notes=("daha kısa anlat",)))
    assert decision.check == ("insight", "medium")
    assert decision.narration.endswith("sezgi istiyor.")
    assert sent[0]["ooc_notes"] == ["daha kısa anlat"] and "ooc_scope" in sent[0]


def test_ooc_reply_context_marks_the_channel():
    sent = []

    def chat(payload):
        sent.append(json.loads(payload["messages"][1]["content"]))
        return reply("Tamam, kısa anlatacağım.", intent="out_of_character")

    decision = make_dm("fixture", chat)(make_turn("bu kadar uzun anlatma lütfen", ooc_reply=True))
    assert decision.narration == "Tamam, kısa anlatacağım." and "channel_scope" in sent[0]


@pytest.fixture
def room(tmp_path):
    turns = []

    def decide(turn):
        turns.append(turn)
        if turn.roll_request:
            return Decision("Bir zar atalım.", check=(turn.roll_request.skill, "medium"))
        return Decision("Tamam, kısa tutacağım.")

    store = GameStore(tmp_path / "r.sqlite", roll_d20=lambda: 15)
    app = create_app(store, {"onur": "a", "guest": "b"}, decide=decide, adventure=True)
    with ExitStack() as stack:
        client = TestClient(app, base_url="http://localhost")
        stack.enter_context(client)
        client.post("/api/join", json={"code": "a"}).raise_for_status()
        yield client, turns


def state(client):
    return client.get("/api/state").json()["scenes"][0]


@pytest.mark.parametrize(
    ("text", "spoken"),
    [("Insight zarı atmak istiyorum", False), ("OOC İnsajt zaratmak istiyorum", True)],
)
def test_off_table_bare_skill_is_ignored_and_stays_off_story(room, text, spoken):
    client, turns = room
    request = {"request_key": "o1", "text": text, "channel": "table", "spoken": spoken}
    body = client.post(BASE + "/table", json=request).json()
    assert body["kind"] == "ignored" and "ne yapmak için" in body["message"]
    scene = state(client)
    assert not scene["rules"]["check"]
    assert not scene["ooc"]
    assert text not in [m["text"] for m in scene["messages"]]
    assert turns == []
    client.post(BASE + "/table", json={"request_key": "t1", "text": "Feneri kaldırıyorum."}).raise_for_status()
    assert turns[-1].ooc_notes == ()


def test_spoken_roll_survives_one_noisy_alternative(room):
    client, _ = room
    client.post(
        BASE + "/table",
        json={
            "request_key": "s1",
            "text": "Selma'nın yalanını anlamak için yüzüne bakıyorum, Insight zarı atmak istiyorum",
            "spoken": True,
            "alternatives": [
                "selmanın yalanını anlamak için yüzüne bakıyorum, insayt zarı atmak istiyorum",
                "selmanın yalanını anlamak için yüzüne bakıyorum, insight zarı atmak istiyorum",
                "selmanın yalanını anlamak için yüzüne bakıyorum, stealth zarı atmak istiyorum",
            ],
        },
    ).raise_for_status()
    assert state(client)["rules"]["check_label"] == "Insight (Wisdom)"


def test_off_table_instruction_gets_an_off_table_answer_and_never_enters_the_story(room):
    client, turns = room
    client.post(
        BASE + "/table", json={"request_key": "o2", "text": "Lütfen biraz daha kısa anlat", "channel": "table"}
    ).raise_for_status()
    scene = state(client)
    assert turns and turns[0].ooc_reply
    assert [m["text"] for m in scene["ooc"]] == ["Lütfen biraz daha kısa anlat", "Tamam, kısa tutacağım."]
    assert all("kısa" not in m["text"] for m in scene["messages"])
    client.post(BASE + "/table", json={"request_key": "t1", "text": "Feneri kaldırıyorum."}).raise_for_status()
    assert turns[-1].ooc_notes == ("Lütfen biraz daha kısa anlat",)


def test_noise_line_is_ignored_not_sent_to_the_dm(room):
    client, turns = room
    out = client.post(
        BASE + "/table", json={"request_key": "n1", "text": "İzlediğiniz için teşekkür ederim.", "spoken": True}
    ).json()
    assert out["kind"] == "ignored" and turns == []


def test_a_change_in_the_weather_is_news_once():
    rain = (("dm", "Yağmur taşlara vuruyor."), ("dm", "Yağmur sürüyor."))
    for news in ("Yağmur dinerken, kapıdan ince bir ses geliyor.", "Sis dağılmaya başlarken, kapı görünüyor sonunda."):
        assert trim_worn_ambience(news, rain) == news
        assert trim_worn_ambience(news, (*rain, ("dm", news))) != news
    for worn in ("Yağmur taşlara vururken", "Yağmur dinmek bilmezken", "Yağmurun sesi dinlenirken"):
        assert trim_worn_ambience(f"{worn}, Selma kapağı sıkıca tutuyor.", rain) == "Selma kapağı sıkıca tutuyor."
    news = "Yağmur dinerken, kapıdan ince bir ses geliyor."
    assert rest_worn(news, ["yağmur"]) == news
    assert rest_worn(news.replace("dinerken", "yağarken"), ["yağmur"]) == "Kapıdan ince bir ses geliyor."
