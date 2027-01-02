"""Aktarılan, şartlı veya geri alınmış sözler kalıcı NPC izi bırakmaz."""

import pytest
from deeds import HARM, PROMISE, read
from player_intent import resolve
from test_party import TO_CELL, VOW, Party


@pytest.mark.parametrize(
    "line",
    [
        "Darius, ‘Seni kurtaracağım’ dedi.",
        "Seni kurtaracağım diyen ben değildim.",
        "Biri sana söz veriyor.",
        "Kapı açılırsa seni kurtaracağım.",
        "Seni kurtaracağım demiyorum.",
        "Seni kurtaracağım mı",
        "Seni kurtaracağım sanıyordum ama vazgeçtim.",
        "Bence geri geleceğim.",
        "Selma, ‘Keseyi çaldım’ dedi.",
        "Keseyi çaldım demiyorum.",
    ],
)
def test_no_false_deed(line):
    assert read(line, resolve(line, ())) is None


@pytest.mark.parametrize(
    "line,kind",
    [
        ("Seni kurtaracağım.", PROMISE),
        ("'Seni kurtaracağım' diyorum.", PROMISE),
        ("Seni bırakmayacağım.", PROMISE),
        ("Keseyi çaldım.", HARM),
    ],
)
def test_own_deed(line, kind):
    assert read(line, resolve(line, ())) == kind


def test_only_a_real_promise_survives_reopening(tmp_path):
    party = Party(tmp_path)
    party.say("onur", *TO_CELL, "Darius, ‘Seni kurtaracağım’ dedi.", "Kapı açılırsa seni kurtaracağım.", VOW)
    reopened = Party(tmp_path)
    assert [(d["seat"], d["said"]) for d in reopened.deeds()] == [("onur", VOW)]
    assert not reopened.store.deeds.traces(reopened.scene, "guest")
