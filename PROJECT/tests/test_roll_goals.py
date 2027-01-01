"""Beceri tuşları hedef, amaç ve DM kararıyla çalışır."""

from test_story_after import Table


def request(table, skill="Investigation", target="Sandık", goal="kilidi incelemek", player="onur"):
    body = {"text": skill + " zarı atıyorum.", "roll_target": target, "roll_goal": goal}
    result = table.post("/table", body, player)
    result.raise_for_status()
    return result.json()


def test_local_check_requires_action_and_is_private_to_player(tmp_path):
    table = Table(tmp_path, seats=("onur", "guest"))
    assert table.say("Persuasion zarı atıyorum.")["kind"] == "ignored"
    assert request(table, target=" ")["kind"] == "ignored"
    assert request(table, goal="?")["kind"] == "ignored"
    assert not table.view()["rules"]["check"]
    request(table)
    assert table.view()["rules"]["check_label"].startswith("Investigation")
    table.check(1)
    assert "gerekçe" in request(table, "Perception", goal="Kilidi incelemek!")["message"]
    assert not table.view()["rules"]["check"]
    request(table, player="guest")
    assert table.view("guest")["rules"]["check"]
    request(table, goal="bulduğum anahtarın izlerini karşılaştırmak")
    assert table.view()["rules"]["check"]


def test_dm_can_decline_the_roll(tmp_path):
    table = Table(tmp_path, dm="Kilit açık, kapak direnmeden kalkıyor.")
    request(table)
    assert table.turns[-1].roll_request.skill == "investigation"
    assert not table.turns[-1].roll_request.explicit
    assert "Sandık" in table.turns[-1].action and "kilidi incelemek" in table.turns[-1].action
    assert not table.view()["rules"]["check"]


def test_natural_request_remains_an_action(tmp_path):
    table = Table(tmp_path, dm="Muhafız seni dinliyor.")
    table.say("Muhafızı ikna etmeye çalışıyorum.")
    assert table.turns[-1].action == "Muhafızı ikna etmeye çalışıyorum."


def test_public_faces_drive_reasons(tmp_path):
    table = Table(tmp_path, dm='Selma: “Buradan geçemezsin.”')
    state = table.view()
    assert "persuasion" in {item["id"] for item in state["rolls"]}
    if not state["faces"]["people"]:
        assert "persuasion" in state["rules"]["skill_reasons"]
        assert request(table, "Persuasion")["kind"] == "ignored"
    table.say("Selma, burada ne yapıyorsun?")
    state = table.view()
    assert state["faces"]["people"]
    assert "stealth" in state["rules"]["skill_reasons"]
    assert "insight" not in state["rules"]["skill_reasons"]
    assert request(table, "Stealth")["kind"] == "ignored"
