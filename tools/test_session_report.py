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
