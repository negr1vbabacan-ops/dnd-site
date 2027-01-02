"""Oyuncu niyetinden otomatik zar: kural katmanı tablosu ve sunucu akışı (ağsız, sahte DM)."""

import json
from contextlib import ExitStack

import pytest
from dm_turn import Decision
from fastapi.testclient import TestClient
from npc_profiles import load_profiles
from ollama_dm import make_dm
from roll_intent import PLAYER_DC, RollRequest, detect, label

from game_store import GameStore
from room_app import create_app, scene_for

BASE = "/api/scenes/alley"

# (oyuncu sözü, beklenen) — beklenen: ("explicit"|"hint", anahtar) ya da None.
TABLE = [
    ("Insight zarı atmak istiyorum", ("explicit", "insight")),
    ("insight atabilir miyim?", ("explicit", "insight")),
    ("Sezgi kontrolü yapayım", ("explicit", "insight")),
    ("algı zarı atıyorum", ("explicit", "perception")),
    ("Perception", ("explicit", "perception")),
    ("perception check", ("explicit", "perception")),
    ("Atletizm atıyorum", ("explicit", "athletics")),
    ("gizlilik zarı atsam", ("explicit", "stealth")),
    ("ikna zarı atmak istiyorum", ("explicit", "persuasion")),
    ("İKNA ZARI", ("explicit", "persuasion")),
    ("tarih kontrolü", ("explicit", "history")),
    ("din zarı atayım", ("explicit", "religion")),
    ("güç kontrolü atıyorum", ("explicit", "str")),
    ("Çeviklik zarı", ("explicit", "dex")),
    ("int zarı atıyorum", ("explicit", "int")),
    ("roll survival", ("explicit", "survival")),
    ("zar atmak istiyorum", ("explicit", None)),
    ("etrafa bakıyorum", ("hint", "perception")),
    ("Kapının ardını dinliyorum.", ("hint", "perception")),
    ("Kapıyı zorluyorum.", ("hint", "athletics")),
    ("Selma yalan söylüyor mu?", ("hint", "insight")),
    ("Selma'ya yalan söylüyorum.", ("hint", "deception")),
    ("Gizlice ilerliyorum.", ("hint", "stealth")),
    ("Selma'yı ikna etmeye çalışıyorum.", ("hint", "persuasion")),
    ("Haydudu tehdit ediyorum.", ("hint", "intimidation")),
    ("Çamurdaki izleri takip ediyorum.", ("hint", "survival")),
    ("Yaralının yarasını sarıyorum.", ("hint", "medicine")),
    ("Duvardaki runleri inceliyorum.", ("hint", "arcana")),
    # Zar istemeyen ya da reddeden sözler.
    ("insight nedir?", None),
    ("algı nasıl çalışıyor", None),
    ("zar atmak istemiyorum", None),
    ("Insight atmıyorum, vazgeçtim.", None),
    ("insight atsaydım ne olurdu", None),
    ("sezgime güveniyorum", None),
    ("güçlü bir adam görüyorum", None),
    ("merhaba Selma", None),
    ("Çanı çalıyorum.", None),
    ("", None),
    # STT bozuk yazımları (kullanıcının gerçek oturumundan ve sık duyulanlar).
    ("İnsajt zaratmak istiyorum.", ("explicit", "insight")),
    ("insayt zarı atayım", ("explicit", "insight")),
    ("in sight zar atmak istiyorum", ("explicit", "insight")),
    ("inzayt zar atmak istiyorum", ("explicit", "insight")),
    ("Insajt.", ("explicit", "insight")),
    ("sezgiyi zar atıyorum", ("explicit", "insight")),
    ("alkı zarı atayım", ("explicit", "perception")),
    ("persepşın zarı atmak istiyorum", ("explicit", "perception")),
    ("pörsepşın check", ("explicit", "perception")),
    ("stelth zar atayım", ("explicit", "stealth")),
    ("atletiks zarı", ("explicit", "athletics")),
    ("atletizim kontrolü", ("explicit", "athletics")),
    ("intimidasyon zarı atayım", ("explicit", "intimidation")),
    ("investigeyşın zar atmak istiyorum", ("explicit", "investigation")),
    ("wizdom zar atayım", ("explicit", "wis")),
    ("kerizma zarı atayım", ("explicit", "cha")),
    # Bulanık eşleşme gündelik sözü ya da ret/soruyu zara çevirmez.
    ("Sonday.", None),
    ("Merhaba, Angie.", None),
    ("Kardeş beni duyuyor musun?", None),
    ("insanlar nerede", None),
    ("insan", None),
    ("doğru", None),
    ("istiyorum", None),
    ("Darius sana güveniyorum", None),
    ("insajt zarı istemiyorum", None),
    ("insajt nedir", None),
]


@pytest.mark.parametrize("text,expected", TABLE)
def test_turkish_and_english_roll_phrases(text, expected):
    found = detect(text)
    if expected is None:
        assert found is None
        return
    kind, key = expected
    assert found is not None
    assert found.explicit is (kind == "explicit")
    assert found.key == key


def test_labels_use_english_skill_and_ability_names():
    assert label("insight") == "Insight (Wisdom)"
    assert label("sleight_of_hand") == "Sleight of Hand (Dexterity)"
    assert label("str") == "Strength"
    assert RollRequest(True, skill="athletics").resolved_ability == "str"


def test_detection_is_fast_enough_to_run_on_every_line():
    from time import process_time

    lines = [text for text, _ in TABLE] * 5
    passes = []
    for _ in range(4):  # testler paralel koşar: yalnız bu sürecin işlemci süresi, en az bölünen turdan
        started = process_time()
        for text in lines:
            detect(text)
        passes.append(process_time() - started)
    per_line_ms = min(passes) * 1000 / len(lines)
    assert per_line_ms < 2.0


@pytest.fixture
def table(tmp_path):
    lines, turns = [], []

    def decide(turn):
        turns.append(turn)
        return lines.pop(0) if lines else Decision("Yağmur sürüyor.")

    rolls = iter([15] * 50)
    store = GameStore(tmp_path / "roll.sqlite", roll_die=lambda sides: 1, roll_d20=lambda: next(rolls))
    app = create_app(store, {"onur": "a", "guest": "b", "dm": "c"}, decide=decide, adventure=True, self_service=False)
    with ExitStack() as stack:
        clients = []
        for code in ("a", "b", "c"):
            client = TestClient(app, base_url="http://localhost")
            stack.enter_context(client)
            client.post("/api/join", json={"code": code}).raise_for_status()
            clients.append(client)
        yield (*clients, store, lines, turns)


def rules_of(client):
    return client.get("/api/state").json()["scenes"][0]["rules"]


def say(client, key, text, **extra):
    response = client.post(BASE + "/table", json={"request_key": key, "text": text, **extra})
    response.raise_for_status()
    return response.json()


def test_explicit_request_opens_check_before_dm_and_engine_decides(table):
    host, guest, _, store, lines, turns = table
    say(host, "ins", "Selma'nın yüzüne bakıyorum, Insight zarı atmak istiyorum")
    # DM çağrısı kontrolün açık olduğunu biliyor: sonucu anlatmaması söylendi.
    assert turns[-1].pending_check == {"label": "Insight (Wisdom)", "origin": "player"}
    mine, theirs = rules_of(host), rules_of(guest)
    assert mine["check"] and mine["check_label"] == "Insight (Wisdom)" and mine["check_cancellable"]
    assert not theirs["check"] and theirs["check_label"] is None
    result = host.post(BASE + "/rules/check", json={"request_key": "r1"}).json()
    # Sonucu motor belirledi: d20=15, varsayılan oyuncu zorluğu.
    assert result["roll"]["die"] == 15 and result["roll"]["dc"] == PLAYER_DC
    assert result["roll"]["ability"] == "wis"
    assert result["text"].startswith("Insight (Wisdom) kontrolü")
    assert not rules_of(host)["check"]


def test_dm_requested_check_from_same_call(table):
    host, _, _, store, lines, turns = table
    lines.append(Decision("Kapının menteşeleri inliyor.", check=("athletics", "hard")))
    say(host, "force", "Kapıyı zorluyorum.")
    assert turns[-1].roll_request == RollRequest(False, skill="athletics")
    state = rules_of(host)
    assert state["check_label"] == "Athletics (Strength)"
    # DM'in istediği zarı oyuncu geri alamaz.
    assert not state["check_cancellable"]
    assert host.post(BASE + "/rules/check/cancel", json={}).status_code == 409
    result = host.post(BASE + "/rules/check", json={"request_key": "r"}).json()
    assert result["roll"]["dc"] == 20


LISTEN = "Kapının ardını dinliyorum, Perception zarı atıyorum."
READ_FACE = "Selma'nın yüzüne bakıyorum, Insight zarı atıyorum."
HIDE = "Muhafızdan saklanıyorum, Stealth zarı atıyorum."


def test_player_can_cancel_own_request_by_button_or_words(table):
    host, guest, _, store, lines, _ = table
    say(host, "a", "Kapının ardını dinliyorum, algı zarı atıyorum")
    assert guest.post(BASE + "/rules/check/cancel", json={}).status_code == 409
    host.post(BASE + "/rules/check/cancel", json={}).raise_for_status()
    assert not rules_of(host)["check"]
    say(host, "b", HIDE)
    assert rules_of(host)["check"]
    say(host, "c", "vazgeçtim")
    assert not rules_of(host)["check"]


def test_same_skill_cannot_be_rerolled_until_situation_changes(table):
    host, *_ = table
    say(host, "1", LISTEN)
    host.post(BASE + "/rules/check", json={"request_key": "p1"}).raise_for_status()
    again = say(host, "2", LISTEN)
    assert "yeniden atılmaz" in again["roll_note"]
    assert not rules_of(host)["check"]
    # Başka bir beceri hemen açılabilir.
    say(host, "3", READ_FACE)
    assert rules_of(host)["check_label"].startswith("Insight")
    host.post(BASE + "/rules/check", json={"request_key": "i1"}).raise_for_status()
    say(host, "4", "Selma'ya yaklaşıyorum.")
    say(host, "5", LISTEN)
    assert rules_of(host)["check_label"].startswith("Perception")


def test_each_player_has_one_pending_check_and_a_dm_check_does_not_override(table):
    host, guest, _, _, lines, _ = table
    say(host, "1", READ_FACE)
    assert "roll_note" not in say(guest, "2", LISTEN)  # arkadaşının zarını beklemez
    assert "bekleyen" in say(host, "2b", LISTEN)["roll_note"]
    lines.append(Decision("Su yükseliyor.", check=("perception", "easy")))
    say(guest, "3", "Etrafa bakıyorum.")
    assert rules_of(host)["check_label"].startswith("Insight")
    assert rules_of(guest)["check_label"].startswith("Perception")


def test_spoken_request_with_conflicting_alternatives_does_not_open(table):
    host, *_ = table
    say(host, "s", READ_FACE, spoken=True, alternatives=[READ_FACE, HIDE])
    assert not rules_of(host)["check"]
    say(host, "t", READ_FACE, spoken=True, alternatives=[READ_FACE])
    assert rules_of(host)["check"]


@pytest.mark.parametrize(
    "text",
    [
        "İnsajt zaratmak istiyorum.",
        "in sight zar atmak istiyorum",
        "Insight",
        "Algı zarı",
        "roll survival",
        "Insight zarı atabilir miyim acaba?",
        "Insight zarı atmam mümkün mü?",
        "Insight zarı atsak olur mu?",
        "Din zarı",
        "Bir tane Insight zarı atabilir miyim?",
        "Insight zarı yapabilir miyim?",
    ],
)
def test_spoken_skill_without_action_needs_a_target_and_goal(table, text):
    host, *_ = table
    assert say(host, "g", text, spoken=True)["kind"] == "ignored"
    assert not rules_of(host)["check"]


def test_action_after_the_spoken_skill_is_not_discarded(table):
    host, *_ = table
    say(host, "after", "Insight zarı atıyorum, Selma bana yalan mı söyledi?", spoken=True)
    assert rules_of(host)["check_label"].startswith("Insight")


def test_garbled_speech_still_opens_the_check_the_player_meant(table):
    host, *_ = table
    action = "Selma'nın yüzüne bakıyorum, "
    say(
        host,
        "g",
        action + "İnsajt zaratmak istiyorum.",
        spoken=True,
        alternatives=[action + "İnsajt zaratmak istiyorum.", action + "insayt zar atmak istiyorum"],
    )
    assert rules_of(host)["check_label"].startswith("Insight")


def test_non_roll_lines_leave_rules_untouched(table):
    host, _, _, store, lines, _ = table
    lines.append(
        Decision("Çanın sesi yükseliyor.", adventure_move=("signal", "safe", False), check=("perception", "easy"))
    )
    say(host, "bell", "Çanı çalıyorum.")
    # adventure_move varken ikinci bir zar açılmaz.
    assert not rules_of(host)["check"]
    assert store.adventure.snapshot(scene_for("alley"))[0].signal


def test_model_dm_names_check_in_same_call_and_narrates_result_after_roll(tmp_path):
    contexts = []

    def chat(payload):
        context = json.loads(payload["messages"][1]["content"])
        contexts.append(context)
        assert "check_skill" in payload["messages"][0]["content"]
        narration = (
            "Selma'nın sesi titriyor, gözlerini kapaktan ayırmıyor."
            if "resolved_check" in context
            else "Selma kapağı tutarken yüzünü sana çeviriyor."
        )
        return {
            "message": {
                "content": json.dumps(
                    {
                        "narration": narration,
                        "intent": "question",
                        "target_id": None,
                        "allow_attack": False,
                        "check_skill": "insight",
                        "check_difficulty": "medium",
                    }
                )
            }
        }

    store = GameStore(tmp_path / "m.sqlite", roll_die=lambda sides: 1, roll_d20=lambda: 4)
    app = create_app(store, {"onur": "a", "guest": "b"}, decide=make_dm("mock", chat), adventure=True)
    with TestClient(app, base_url="http://localhost") as host, TestClient(app, base_url="http://localhost") as guest:
        host.post("/api/join", json={"code": "a"}).raise_for_status()
        guest.post("/api/join", json={"code": "b"}).raise_for_status()
        say(host, "q", "Selma yalan söylüyor mu?")
        assert contexts[-1]["roll_hint"] == {"skill": "insight", "player_asked": False}
        assert rules_of(host)["check_label"] == "Insight (Wisdom)"
        result = host.post(BASE + "/rules/check", json={"request_key": "go"}).json()
        assert result["success"] is False and result["roll"]["dc"] == 15
        # Zar sonrası tek ek çağrı: DM motorun sonucunu alır, değiştiremez, yeni zar açamaz.
        assert len(contexts) == 2
        # Kötü zar: karakter Selma'nın kartındaki yalana inanır.
        assert contexts[-1]["resolved_check"] == {
            "label": "Insight (Wisdom)",
            "success": False,
            "natural": None,
            "inanc": load_profiles()["guard_selma"]["cover"],
        }
        assert "pending_check" not in contexts[-1]
        assert not rules_of(host)["check"]
        texts = [message["text"] for message in host.get("/api/state").json()["scenes"][0]["messages"]]
        assert not any("kontrolü" in text for text in texts)  # sistem satırı hikâyeye girmez
        assert texts[-1].startswith("Selma'nın sesi titriyor")


def test_explicit_request_tells_model_not_to_narrate_result(tmp_path):
    contexts = []

    def chat(payload):
        contexts.append(json.loads(payload["messages"][1]["content"]))
        return {
            "message": {
                "content": json.dumps(
                    {
                        "narration": "Selma kapağı tutarken yüzünü sana çeviriyor.",
                        "intent": "action",
                        "target_id": None,
                        "allow_attack": False,
                        "check_skill": "perception",
                    }
                )
            }
        }

    store = GameStore(tmp_path / "e.sqlite", roll_d20=lambda: 10)
    app = create_app(store, {"onur": "a", "guest": "b"}, decide=make_dm("mock", chat), adventure=True)
    with TestClient(app, base_url="http://localhost") as host, TestClient(app, base_url="http://localhost") as guest:
        host.post("/api/join", json={"code": "a"}).raise_for_status()
        guest.post("/api/join", json={"code": "b"}).raise_for_status()
        say(host, "x", "Selma'nın yüzüne bakıyorum, Insight zarı atmak istiyorum")
        assert contexts[-1]["pending_check"] == {"label": "Insight (Wisdom)", "origin": "player"}
        assert "Sonucu anlatma" in contexts[-1]["check_scope"]
        # Bekleyen zar varken modelin istediği ikinci zar yok sayılır.
        assert rules_of(host)["check_label"] == "Insight (Wisdom)"
