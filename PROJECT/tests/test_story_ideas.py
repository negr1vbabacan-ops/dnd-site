"""LB48: hikâyeye göre öneriler."""

import html
import json
import re
import threading
from pathlib import Path
from random import Random

import story_ideas
from homelands import HOMELANDS
from story_ideas import CALLS_PER_HOUR, FIELDS, LIMITS, ONE_FIELD, THEMES, Ideas, parse, shelf
from test_intro import Room

SMUGGLER = "Marhaal'da kaçakçılık yapıyorum. Geceleri mal taşırım. Kardeşim evde bekliyor."


def reply(text):
    return {"message": {"content": json.dumps({"narration": text})}}


def test_the_shelf_follows_the_story_and_is_shuffled():
    own = set(THEMES["kacakci"][1]["secret"]) | set(THEMES["aile"][1]["secret"])
    drawn = {tuple(shelf(SMUGGLER, {"secret": 3}, rng=Random(n))["secret"]) for n in range(8)}
    assert len(drawn) > 1 and all(set(row) <= own for row in drawn)
    assert shelf(SMUGGLER, {"bond": 2})["bond"][0]["name"] == "Kardeşim"
    assert set(shelf("", {"secret": 3})["secret"]) <= set(THEMES["genel"][1]["secret"])


def test_every_ready_idea_fits_its_box():
    for _, ideas in THEMES.values():
        for field, lines in ideas.items():
            assert all(3 <= len(line.split()) and len(line) <= LIMITS[field] for line in lines)
    for name, kind, text in story_ideas.BONDS:
        assert len(name) <= 40 and len(kind) <= 40 and len(text) <= 240


def test_only_clean_lines_of_the_model_reach_the_player():
    wanted = {"secret": 3, "bond": 1}
    text = "\n".join(
        (
            "- secret: Kaçakçılığı kardeşimi kurtarmak için yapıyorum.",
            "secret: Aslında Kızıl Karga Loncası'na çalışıyorum.",
            "secret: 12 kişiyi ele verdim ben.",
            "hook: İstenmeyen alan da düşer burada.",
            "bond: Kardeşim | Onu koruyorum | Borcunu ben üstlendim, haberi yok.",
            "secret: Kısa söz.",
        )
    )
    found = parse(text, wanted, SMUGGLER)
    assert found["secret"] == ["Kaçakçılığı kardeşimi kurtarmak için yapıyorum."]
    assert found["bond"] == [
        {"name": "Kardeşim", "kind": "Onu koruyorum", "text": "Borcunu ben üstlendim, haberi yok."}
    ]
    assert parse(None, wanted, SMUGGLER) == {"secret": [], "bond": []}


def test_a_broken_late_or_missing_model_still_gives_full_lists():
    def broken(payload):
        raise OSError

    gate = threading.Event()
    late = Ideas(lambda payload: gate.wait(5) and reply(""))
    for ideas in (Ideas(), Ideas(broken), Ideas(lambda payload: reply("bozuk"))):
        found = ideas.suggest("onur", SMUGGLER)
        assert {key: len(value) for key, value in found.items()} == FIELDS
    assert len(late.suggest("onur", SMUGGLER, field="secret", wait=0.05)["secret"]) == ONE_FIELD
    gate.set()


def test_the_hourly_share_is_kept_and_comes_back():
    asked, now = [], [0.0]
    ideas = Ideas(lambda payload: asked.append(payload) or reply(""), clock=lambda: now[0])
    for number in range(CALLS_PER_HOUR + 4):
        ideas.suggest("onur", SMUGGLER, field="hook", seen=[f"görülen {number}"])
    assert len(asked) == CALLS_PER_HOUR
    now[0] = 3601
    ideas.suggest("onur", SMUGGLER)
    assert len(asked) == CALLS_PER_HOUR + 1


def test_ideas_stay_with_the_asking_seat_and_are_not_saved(tmp_path):
    room = Room(
        tmp_path / "a.sqlite", tell=lambda payload: reply("secret: Kaçakçılığı kardeşimi kurtarmak için yapıyorum.")
    )
    answer = room.host.post("/api/lobby/ideas", json={"story": SMUGGLER, "about": "Rogue"})
    assert "Kaçakçılığı kardeşimi kurtarmak için yapıyorum." in answer.json()["ideas"]["secret"]
    assert room.host.get("/api/state").json()["lobby"]["mine"]["character"] is None
    assert room.host.post("/api/lobby/ideas", json={"field": "dm"}).status_code == 422
    del room.host.headers["x-vaelthar-seat"]
    assert room.host.post("/api/lobby/ideas", json={}).status_code == 403


def test_the_first_screen_tells_the_six_lands_and_nobody_to_meet():
    page = html.unescape((Path(__file__).parent.parent / "room.html").read_text(encoding="utf-8"))
    lore = page.split('id="lore"')[1].split('id="lore-go"')[0]
    for land in HOMELANDS.values():
        if land["land"]:
            assert re.search(f'data-land="{land["land"]}" data-tale="[^"]+"', lore)
    assert "tanıyacağın" not in lore
    steps = re.findall(r'data-step="(\w+)"', page)
    assert steps.count("hikaye") == 1 and set(re.findall(r'data-ideas="(\w+)"', page)) == set(FIELDS)


def test_story_shelf_distinguishes_growing_up_from_magic():
    for action in ("Para çalardım.", "Bir hanı soyduk.", "Kilit açardım.", "Kilitleri kırardım."):
        ideas = shelf("Sokakta büyüdüm. " + action, {"hook": 3, "secret": 3}, rng=Random(1))
        for field, rows in ideas.items():
            assert rows and set(rows) <= set(THEMES["kacakci"][1][field])
    musician = shelf("Büyük bir köyde büyürken saz çalardım.", {"hook": 1})
    assert musician["hook"][0] in THEMES["genel"][1]["hook"]
    for text in ("Büyü yaptım.", "Büyücüyüm.", "Büyüyü öğrendim.", "Büyüler biliyorum."):
        assert shelf(text, {"hook": 1})["hook"][0] in THEMES["buyu"][1]["hook"]
