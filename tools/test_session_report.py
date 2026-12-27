"""session_report: DM'in takıldığı anları bulur, metni yazılmayanı açmaz."""

import json
from datetime import UTC, datetime, timedelta

import session_report

START = datetime(2026, 12, 24, 17, 0, tzinfo=UTC)


def rows(*lines, room="oda1", start=START):
    made = []
    for number, (seat, text) in enumerate(lines, 1):
        row = {"format": 1, "type": "line", "id": number, "seat": seat, "name": {"dm": "DM"}.get(seat, seat.title())}
        row |= {"room": room, "session": "s", "ts": (start + timedelta(seconds=20 * number)).isoformat()}
        made.append({**row, **({"text": text} if text else {"hidden": "gizli"})})
    return made


GAME = rows(
    ("dm", "Rüzgâr avluda dolanıyor ve nöbetçi kapının önünde seni bekliyor."),
    ("onur", "Nöbetçiye adımın Kael olduğunu söylüyorum."),
    ("dm", "Ne demek istediğini anlamadım, tekrar söyler misin?"),
    ("onur", "Öyle demedim, adım Kael."),
    ("dm", "Bir dakika. Sesin ne kadar yüksek? Zar atıyorum… On yedi.\nNöbetçi irkiliyor."),
    ("onur", "Yine mi zar?"),
    ("guest", None),
    ("onur", "Adımı söylemiştim, unuttun mu?"),
    ("dm", "Rüzgâr avluda dolanıyor ve nöbetçi kapının önünde seni bekliyor."),
)
TURNS = [
    {"ts": (START + timedelta(seconds=30)).isoformat(), "session": "s", "message": 2, "player": "onur"}
    | {"duration_ms": 9500, "outcome": "ok", "invalid_reasons": ["uydurma"]},
    {"ts": START.isoformat(), "session": "s", "message": 4, "player": "guest", "duration_ms": 1, "outcome": "error"},
]


def test_finds_where_the_dm_struggled():
    found = session_report.analyse(GAME, TURNS)
    kinds = [kind for kind, _ in found["marks"]]
    assert kinds.count("anlama") == 2
    assert {"hafıza", "tekrar", "zar", "yavaş"} <= set(kinds) and "yedek" not in kinds
    assert (found["breaks"], found["hidden"], found["p50"]) == (1, 1, 9500)
    text = session_report.render(GAME, TURNS)
    assert "uydurma (1)" in text and "[metin yazılmadı: gizli]" in text


def test_a_smooth_game_has_no_marks():
    game = rows(("dm", "Kapı gıcırdıyor."), ("onur", "İçeri giriyorum."), ("dm", "Salonda bir mum yanıyor."))
    assert session_report.analyse(game)["marks"] == []
    assert "İşaretlenen an yok." in session_report.render(game)


def test_a_long_break_starts_a_new_game_and_the_last_one_is_written(tmp_path, capsys):
    later = rows(("onur", "Bugün devam ediyoruz."), start=START + timedelta(days=1))
    log = tmp_path / "transcript.jsonl"
    log.write_text("".join(json.dumps(row) + "\n" for row in [*GAME, *later]), encoding="utf-8")
    argv = ["--log", str(log), "--turns", str(tmp_path / "x"), "--surveys", str(tmp_path / "y")]
    argv += ["--out", str(tmp_path / "out")]
    assert session_report.main(argv) == 0
    (report,) = (tmp_path / "out").glob("*.md")
    assert "Bugün devam ediyoruz." in report.read_text(encoding="utf-8")
    assert session_report.main([*argv, "--all"]) == 0
    assert len(list((tmp_path / "out").glob("*.md"))) == 2
    assert session_report.main(["--log", str(tmp_path / "yok")]) == 1


def test_shows_which_part_of_a_story_the_dm_used(tmp_path):
    fields = {"story": "Demirci ustam Torvald beni büyüttü.", "hook": "Kayıp gümüş çekici arıyorum.", "secret": "x"}
    written = {"format": 1, "type": "character", "room": "oda1", "session": "s", "seat": "onur", "name": "Kael"}
    written |= {"ts": (START - timedelta(days=2)).isoformat(), "fields": fields}
    game = rows(
        ("dm", "Rıhtımda akşam oluyor."),
        ("onur", "Etrafa bakıyorum."),
        ("dm", "Tezgâhın ardındaki yaşlı adam, Torvald gibi örsün başında duruyor."),
        ("onur", "Torvald benim ustamdı."),
        ("dm", "Torvald adını duyunca başını kaldırıyor."),
    )
    uses = {item["key"]: item for item in session_report.story_use(game, [written])}
    assert [use["own"] for use in uses["story"]["uses"]] == [True, False]
    assert uses["hook"]["uses"] == []
    log = tmp_path / "t.jsonl"
    log.write_text("".join(json.dumps(row) + "\n" for row in [written, *game]), encoding="utf-8")
    none = str(tmp_path / "yok")
    argv = ["--log", str(log), "--turns", none, "--surveys", none, "--out", str(tmp_path / "out")]
    assert session_report.main(argv) == 0
    (report,) = (tmp_path / "out").glob("*.md")
    (stories,) = (tmp_path / "out" / "hikayeler").glob("*.md")
    text = report.read_text(encoding="utf-8")
    assert "Hook (4 sözcük, 1 kez kaydedildi): **hiç kullanılmadı**" in text
    assert "gümüş" not in text and "gümüş" in stories.read_text(encoding="utf-8")


def test_shows_what_the_microphone_heard_when_it_differs():
    game = rows(("onur", "Efendim mi?"), ("onur", "Kapıyı açıyorum."), ("onur", "Yazarak söylüyorum."))
    game[0]["heard"] = {"whisper": "A Venom", "asked": False}
    game[1]["heard"] = {"whisper": "kapıyı açıyorum", "browser": "kapıyı açıyorum", "asked": False}
    assert [kind for kind, _ in session_report.analyse(game)["marks"]] == ["duyma"]
    text = session_report.render(game)
    assert "Efendim mi? _(mikrofon: Whisper “A Venom”)_" in text
    assert "Mikrofonla söylenen söz: 2; başka duyulmuş olabilecek: 1" in text and "“kapıyı" not in text
