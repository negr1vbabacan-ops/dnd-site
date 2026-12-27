"""Oyun sonrası oturum raporu: oyuncuların sözleri, DM'in cevapları ve DM'in takıldığı anlar.

Model çağrısı yok, kota harcamaz. Kaynaklar: PLAYTEST_LOGS/transcript.jsonl (söz ve zar), dm_turns.jsonl
(süre, yedek, ret nedeni), surveys.jsonl (anket). Rapor PLAYTEST_LOGS/oturum/ altına yazılır, commit edilmez.

    python -B tools/session_report.py          # son oyun
    python -B tools/session_report.py --all    # kayıttaki bütün oyunlar

İşaretler kalıp eşleşmesidir, hüküm değildir: her biri konuşmanın içinden okunmak içindir.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

from dm_turn_log import DEFAULT_PATH as TURNS_PATH  # noqa: E402
from dm_turn_log import read_rows as read_turns  # noqa: E402
from player_intent import resolve, scene_entities  # noqa: E402
from reflex import words  # noqa: E402
from server_stt import NEAR_WORDS, likeness  # noqa: E402
from session_survey import DEFAULT_PATH as SURVEY_PATH  # noqa: E402
from session_survey import QUESTIONS, latest  # noqa: E402
from session_survey import read_rows as read_surveys  # noqa: E402
from session_transcript import DEFAULT_PATH as TRANSCRIPT_PATH  # noqa: E402
from session_transcript import FIELDS, HELD, parse  # noqa: E402

OUT = TRANSCRIPT_PATH.parent / "oturum"
#: Bu kadar ara veren masa yeni oyun sayılır.
BREAK = timedelta(hours=2)
SLOW_MS = 8000
#: DM bundan sık (oyuncu sözü başına) araya giriyorsa raporda uyarı çıkar. Ölçülmedi, ilk tahmin.
OFTEN = 1 / 4
KINDS = {
    "action": "eylem",
    "question": "soru",
    "npc_speech": "kişiyle konuşma",
    "correction": "düzeltme",
    "out_of_character": "oyun dışı",
}
TITLES = {
    "anlama": "Söyleneni anlamadı",
    "hafıza": "Hatırlamadı",
    "tekrar": "Kendini tekrar etti",
    "yavaş": "Geç cevap verdi",
    "duyma": "Mikrofon başka duydu (cevap bundan bozulmuş olabilir)",
    "yedek": "Modelden cevap gelmedi",
    "zar": "Araya giren zar rahatsız etti",
}

# Kalıplar ``words`` çıktısında aranır: küçük harf, Türkçe harfler sadeleşmiş.
DM_LOST = re.compile(
    r"\b(?:anlamadim|anlayamadim|tam duyamadim|duyamadim|tekrar (?:soyle|eder)\w*|bir daha soyle\w*|"
    r"ne demek iste\w*|biraz daha acik\w*|dogrulanamadi)\b"
)
PLAYER_FIXES = re.compile(
    r"\b(?:oyle demedim|onu demedim|onu demiyorum|yanlis anla\w*|anlamadin|beni dinle\w*|"
    r"ben (?:sana )?(?:onu|bunu) sormadim|oyle degil|tekrar soyluyorum|diyorum ya)\b"
)
FORGOT = re.compile(
    r"\b(?:unuttun\w*|hatirlamiyor musun|hatirlamadin|(?:soylemistim|demistim|anlatmistim)(?: ya| zaten)?|"
    r"daha once (?:soyledim|dedim|anlattim))\b"
)
ANNOYED = re.compile(r"\b(?:yine mi|yeter|surekli zar|her seferinde|zar atma|araya girme|birak da|kesme)\b")
#: Her anlatımda geçen, hikâyeye özgü olmayan kökler (ilk altı harf).
COMMON = {
    words(word)[:6]
    for word in "sonra önce şimdi bütün başka kendi kadar değil şekilde zaman birlikte karşı doğru içinde üzerinde "
    "altında arkasında yanında önünde olarak olduğu olduğunu yıllar yıllardır gözleri elleri sessizce yavaşça "
    "adam kadın insan insanlar çocuk biraz hiçbir birkaç söylüyor bakıyor duruyor geliyor gidiyor kapıyı".split()
}
BROKE_IN = re.compile(r"Zar atıyorum… [^\n.]+\.")  # interludes.opening (PR 128)


ENGINES = {"whisper": "Whisper", "gemini": "Gemini", "browser": "tarayıcı"}


def misheard(row) -> bool:
    """Motorlardan biri oyuna giren sözden belirgin başka bir şey yazmış mı, ya da oyuncuya sorulmuş mu?"""
    heard = row.get("heard", {})
    return bool(heard.get("asked")) or any(
        likeness(heard[engine], row["text"]) < NEAR_WORDS for engine in ENGINES if engine in heard
    )


def ear(row) -> str:
    """Mikrofonun duyduğu; oyuna giren sözle harfi harfine aynıysa boş."""
    heard = row.get("heard", {})
    kinds = [f"{name} “{heard[key]}”" for key, name in ENGINES.items() if key in heard]
    if (
        not kinds
        or not heard["asked"]
        and all(words(heard[key]) == words(row["text"]) for key in ENGINES if key in heard)
    ):
        return ""
    return f" _(mikrofon: {', '.join(kinds)}{'; oyuncuya soruldu' if heard['asked'] else ''})_"


def when(row) -> datetime:
    return datetime.fromisoformat(row["ts"])


def games(rows) -> list[list[dict]]:
    """Kayıt satırlarını oda ve uzun aralara göre oyunlara ayırır; en eski önce."""
    found: list[list[dict]] = []
    current: dict[str, list[dict]] = {}
    for row in rows:
        if row["type"] not in {"line", "roll"}:
            continue
        game = current.get(row["room"])
        if game is None or when(row) - when(game[-1]) > BREAK:
            game = current[row["room"]] = []
            found.append(game)
        game.append(row)
    return found


def alike(one: str, two: str) -> float:
    return SequenceMatcher(None, words(one).split(), words(two).split()).ratio()


def timing(lines, turns) -> dict[int, dict]:
    """Oyuncu sözünün DM tur kaydı. Kimlik başka veritabanında yinelenebilir; saat de tutmalı."""
    by_id: dict[tuple, list[dict]] = {}
    for turn in turns:
        by_id.setdefault((turn.get("session"), turn.get("message"), turn.get("player")), []).append(turn)
    found = {}
    for line in lines:
        near = [
            turn
            for turn in by_id.get((line["session"], line["id"], line["seat"]), ())
            if abs(when(turn) - when(line)) < timedelta(minutes=3)
        ]
        if near:
            found[line["id"]] = near[-1]
    return found


def analyse(game, turns=()) -> dict:
    lines = [row for row in game if row["type"] == "line"]
    readable = [row for row in lines if "text" in row]
    played = [row for row in lines if row["seat"] != "dm" and not row.get("ooc")]
    told = timing([row for row in lines if row["seat"] != "dm"], turns)
    entities = scene_entities("alley", False)
    marks: list[tuple[str, int]] = []
    kinds: dict[str, Counter] = {}
    breaks, last_said, dm_said = [], {}, []
    since_break = None

    for at, row in enumerate(readable):
        text, plain = row["text"], words(row["text"])
        if row["seat"] == "dm":
            if BROKE_IN.search(text):
                breaks.append(at)
                since_break = 0
            if DM_LOST.search(plain):
                marks.append(("anlama", at))
            if len(plain.split()) >= 6 and any(alike(text, old) > 0.7 for old in dm_said[-8:]):
                marks.append(("tekrar", at))
            dm_said.append(text)
            continue
        if misheard(row):
            marks.append(("duyma", at))
        if not row.get("ooc"):
            kind = resolve(text, entities).kind
            kinds.setdefault(row.get("name") or row["seat"], Counter())[KINDS.get(kind, "belirsiz")] += 1
        before = last_said.get(row["seat"])
        if PLAYER_FIXES.search(plain) or (
            before and len(plain.split()) >= 3 and at - before[0] <= 4 and alike(text, before[1]) > 0.75
        ):
            marks.append(("anlama", at))
        if FORGOT.search(plain):
            marks.append(("hafıza", at))
        if since_break is not None:
            since_break += 1
            if since_break <= 2 and ANNOYED.search(plain):
                marks.append(("zar", at))
        last_said[row["seat"]] = (at, text)
        turn = told.get(row["id"], {})
        if turn.get("outcome") in {"fallback", "error"}:
            marks.append(("yedek", at))
        elif turn.get("duration_ms", 0) > SLOW_MS:
            marks.append(("yavaş", at))

    durations = sorted(turn["duration_ms"] for turn in told.values() if "duration_ms" in turn)
    openings = Counter(" ".join(words(BROKE_IN.sub("", text)).split()[:2]) for text in dm_said)
    return {
        "lines": readable,
        "hidden": len(lines) - len(readable),
        "played": len(played),
        "dm": len([row for row in lines if row["seat"] == "dm"]),
        "minutes": round((when(game[-1]) - when(game[0])).total_seconds() / 60),
        "marks": list(dict.fromkeys(marks)),
        "kinds": kinds,
        "breaks": len(breaks),
        "p50": durations[len(durations) // 2] if durations else None,
        "p95": durations[min(len(durations) - 1, round(0.95 * (len(durations) - 1)))] if durations else None,
        "dm_words": median(len(text.split()) for text in dm_said) if dm_said else None,
        "openings": [(start, count) for start, count in openings.most_common(3) if count >= 3 and start],
        "rejected": Counter(reason for turn in told.values() for reason in turn.get("invalid_reasons", ())),
        "rolls": [row for row in game if row["type"] == "roll"],
    }


def _roots(text: str) -> set[str]:
    return {word[:6] for word in words(text).split() if len(word) > 4} - COMMON


def _names(text: str) -> set[str]:
    """Cümle ortasında büyük harfle yazılan adlar."""
    return {words(name)[:6] for name in re.findall(r"(?<=[a-zçğıöşü,] )[A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,}", text)}


def story_use(game, written) -> list[dict]:
    """Karakterin her alanı için: ne yazıldı, kaç kez değişti, DM oyunda nerede andı.

    ``own``: DM bunu kendi getirdi; değilse son iki sözde oyuncu zaten açmıştı."""
    lines = [row for row in game if row["type"] == "line" and "text" in row]
    told = [row for row in lines if row["seat"] == "dm"]
    # Açılışta zaten geçen adlar evrenindir, oyuncunun hikâyesinden gelmez.
    known = _roots(told[0]["text"]) | _names(told[0]["text"]) if told else set()
    found: dict[tuple, dict] = {}
    for row in written:
        for key, text in row["fields"].items():
            item = found.setdefault(
                (row["seat"], key), {"name": row.get("name") or row["seat"], "key": key, "saves": 0, "uses": []}
            )
            item |= {"text": text, "since": when(row), "name": row.get("name") or item["name"]}
            item["saves"] += 1
    for item in found.values():
        if item["key"] in {"secret", "sheet"}:
            continue
        clauses = [_roots(part) - known for part in re.split(r"[.!?;\n]", item["text"].replace(HELD, ""))]
        names = _names(item["text"]) - known
        for at, line in enumerate(lines):
            if line["seat"] != "dm" or when(line) < item["since"] or line is told[0]:
                continue
            said_roots = _roots(line["text"]) | {word[:6] for word in words(line["text"]).split()} & names
            hits = (said_roots & names) or next((c & said_roots for c in clauses if len(c & said_roots) >= 2), None)
            if hits:
                before = " ".join(row["text"] for row in lines[max(0, at - 2) : at] if row["seat"] != "dm")
                opened = hits & {word[:6] for word in words(before).split()}
                item["uses"].append({"line": line, "own": not opened})
    return [item for item in found.values() if item["text"]]


def render_stories(game, uses) -> str:
    out = [
        f"# Karakter hikâyeleri · {when(game[0]).astimezone():%d.%m.%Y %H.%M}",
        "",
        "Bu dosyada masadaki herkesin yazdığı hikâye var. Arkadaşının hikâyesini oyunda öğrenmek istiyorsan okuma.",
        "",
    ]
    for item in uses:
        out += [f"## {item['name']} · {FIELDS.get(item['key'], 'Oyuncu bond’u')}", "", item["text"], ""]
        out += [f"- {'DM kendi getirdi' if use['own'] else 'Oyuncu açtı'}: {said(use['line'])}" for use in item["uses"]]
        out.append("")
    return "\n".join(out)


def said(row) -> str:
    who = "DM" if row["seat"] == "dm" else (row.get("name") or row["seat"])
    text = " ".join(row["text"].split()) if "text" in row else f"[metin yazılmadı: {row['hidden']}]"
    return f"**{who}**{' (masa dışı)' if row.get('ooc') else ''}: {text}{ear(row)}"


def rolled(row) -> str:
    dc = f", DC {row['dc']}" if row.get("dc") is not None else ""
    text = row.get("text", "[metin yazılmadı]")
    return f"_{row.get('name') or row['seat']} zar attı: {row['die']} (toplam {row['total']}{dc}). {text}_"


def render(game, turns=(), surveys=(), uses=()) -> str:
    found = analyse(game, turns)
    local = when(game[0]).astimezone()
    count = Counter(kind for kind, _ in found["marks"])
    out = [
        f"# Oturum raporu · {local:%d.%m.%Y %H.%M}",
        "",
        f"Oda `{game[0]['room']}`, açılış `{game[0]['session']}`. {found['minutes']} dakika, "
        f"{found['played']} oyuncu sözü, {found['dm']} DM anlatımı, {len(found['rolls'])} zar. "
        f"Metni yazılmayan söz: {found['hidden']}.",
        "",
        "## DM nerede takıldı",
        "",
        *(f"- {title}: {count[kind]}" for kind, title in TITLES.items()),
        "",
        "## Ölçüler",
        "",
    ]
    if found["p50"] is not None:
        out.append(f"- Cevap süresi: ortanca {found['p50'] / 1000:.1f} sn, yavaş uç (p95) {found['p95'] / 1000:.1f} sn")
    else:
        out.append("- Cevap süresi: bu oyunun tur kaydı bulunamadı")
    if found["dm_words"] is not None:
        out.append(f"- DM anlatımının ortanca uzunluğu: {found['dm_words']:.0f} sözcük")
    if found["breaks"] and found["played"]:
        often = found["breaks"] / found["played"] > OFTEN
        out.append(
            f"- DM {found['breaks']} kez araya girip zar attı ({found['played'] / found['breaks']:.1f} oyuncu "
            f"sözünde bir){'. Sık olabilir' if often else ''}; hemen ardından gelen şikâyet: {count['zar']}"
        )
    else:
        out.append("- DM hiç araya girip zar atmadı")
    spoken = [row for row in found["lines"] if "heard" in row]
    out.append(f"- Mikrofonla söylenen söz: {len(spoken)}; başka duyulmuş olabilecek: {count['duyma']}")
    out += [f"- Aynı giriş: {times} anlatım “{start}…” diye başlıyor" for start, times in found["openings"]]
    out += [f"- Modelin reddedilen cevabı: {reason} ({times})" for reason, times in found["rejected"].most_common(5)]
    out += ["", "## Kim ne yaptı", ""]
    for name, kinds in found["kinds"].items():
        out.append(f"- **{name}**: " + ", ".join(f"{kind} {times}" for kind, times in kinds.most_common()))
    if uses:
        out += ["", "## DM karakter hikâyelerini kullandı mı", ""]
        for item in uses:
            label = f"- **{item['name']}**, {FIELDS.get(item['key'], 'oyuncu bond’u')}"
            label += f" ({len(item['text'].split())} sözcük, {item['saves']} kez kaydedildi)"
            if item["key"] == "secret":
                out.append(f"- **{item['name']}**, Secret: yazıldı; metni ve kullanımı rapora girmez")
            elif item["key"] != "sheet":
                own = sum(use["own"] for use in item["uses"])
                out.append(
                    f"{label}: DM {len(item['uses'])} kez andı, {own} kez kendisi getirdi"
                    if item["uses"]
                    else f"{label}: **hiç kullanılmadı**"
                )
        out.append("- Metinler ayrı dosyada; arkadaşının hikâyesini açık etmesin diye buraya yazılmaz.")
    if surveys:
        out += ["", "## Anket", ""]
        for row in surveys:
            scores = ", ".join(f"{title} {row['scores'][key]}" for key, title, _ in QUESTIONS if key in row["scores"])
            out.append(f"- **{row.get('name') or row['seat']}**: {scores}")
            out += [f"  - {row[key]}" for key in ("favorite_moment", "note") if row.get(key)]
    out += ["", "## İncelenecek anlar", ""]
    for kind, at in found["marks"]:
        out += [f"### {TITLES[kind]}", ""]
        for near in range(max(0, at - 2), min(len(found["lines"]), at + 2)):
            out.append(f"{'- ➤ ' if near == at else '- '}{said(found['lines'][near])}")
        out.append("")
    if not found["marks"]:
        out += ["İşaretlenen an yok.", ""]
    out += ["## Bütün konuşma", ""]
    out += [f"- {when(row).astimezone():%H.%M} {rolled(row) if row['type'] == 'roll' else said(row)}" for row in game]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", type=Path, default=TRANSCRIPT_PATH)
    parser.add_argument("--turns", type=Path, default=TURNS_PATH)
    parser.add_argument("--surveys", type=Path, default=SURVEY_PATH)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--all", action="store_true", help="Kayıttaki bütün oyunlar")
    args = parser.parse_args(argv)
    rows = parse(args.log.read_text(encoding="utf-8").splitlines()) if args.log.exists() else []
    played = games(rows)
    if not played:
        print(f"Oturum kaydı yok: {args.log}. Kayıt açıkken bir oyun oynayınca dolar.")
        return 1
    turns = read_turns(args.turns) if args.turns.exists() else []
    answers = latest(read_surveys(args.surveys)) if args.surveys.exists() else []
    played.sort(key=lambda game: when(game[-1]))
    args.out.mkdir(parents=True, exist_ok=True)
    for game in played if args.all else played[-1:]:
        start, end = when(game[0]), when(game[-1]) + BREAK
        own = [row for row in answers if row.get("room") == game[0]["room"] and start <= when(row) <= end]
        path = args.out / f"{start.astimezone(UTC):%Y%m%d-%H%M%S}-{re.sub(r'[^a-zA-Z0-9]', '', game[0]['room'])[:8]}.md"
        # Karakter oyundan günler önce yazılmış olabilir.
        written = [r for r in rows if r["type"] == "character" and r["room"] == game[0]["room"] and when(r) <= end]
        uses = story_use(game, written)
        path.write_text(render(game, turns, own, uses), encoding="utf-8")
        print(path)
        if uses:
            stories = args.out / "hikayeler" / path.name
            stories.parent.mkdir(exist_ok=True)
            stories.write_text(render_stories(game, uses), encoding="utf-8")
            print(stories)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
