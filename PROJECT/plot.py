"""Olay örgüsü: şu an ne oluyor, kim ne istiyor, kimse karışmazsa ne olur?

Metinler ``WORLDS/vaelthar/PLOT.json`` içindedir. Kişi adları açılış kaydından gelir (``{guard}``, ``{companion}``).
``found`` yalnız tutan, ``missed`` yalnız tutmayan Perception zarından sonra oyuncuya söylenir.

Buradaki her karar koddadır, ek model çağrısı yoktur:

* ``pieces``: oyuncunun sözündeki ayrı sorular ("sen kimsin", "burada neler oluyor").
* ``completed``: "neler oluyor" sorusu cevapsız kaldıysa cevabı kayıttan tamamlar.
* ``BEAT_EVERY``: oyuncular konuşur ya da gezerken sahnenin kendi kendine ilerleme aralığı (``adventure.drift``).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from openings import load_openings, opening_for, opening_id, person_name
from player_intent import entity_mentions
from reflex import SHORT_ANSWERS, words
from turkish_speech import ASKING
from voice_output import QUOTE

ROLES = ("guard", "companion", "worker")
#: Tek kişilik masada bu kadar söz hamlesiz geçince sahne bir adım ilerler; her ek oyuncu için iki söz daha.
BEAT_EVERY = 3
#: İlk gelişme (birinin oyuncudan yardım istemesi) bekletmez.
FIRST_BEAT = 2


def beat_every(seats: int, beat: int = 1) -> int:
    return (BEAT_EVERY if beat else FIRST_BEAT) + 2 * max(0, seats - 1)


@lru_cache(maxsize=1)
def load_plots() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "PLOT.json"
    return json.loads(path.read_text(encoding="utf-8"))


def plot_for(scene) -> dict:
    """Açılışın gidişatı, kişi adları yerine konmuş hâliyle."""
    opening = opening_for(scene)
    names = {role: person_name(opening, opening[role]) for role in ROLES}

    def named(value):
        if isinstance(value, str):
            for role, name in names.items():
                value = value.replace("{" + role + "}", name)
            return value
        if isinstance(value, dict):
            return {key: named(part) for key, part in value.items()}
        return [named(part) for part in value]

    return named(load_plots()[opening_id(scene)])


# ------------------------------------------------------------------ sorunun parçaları

#: "Burada neler oluyor": olay soruluyor; cevap durumun kendisidir.
HAPPENING = re.compile(r"\bne(?:ler)? (?:oluyor|olup bitiyor|donuyor)\b|\bolan biten\w*")
_KINDS = (
    ("sen kimsin", re.compile(r"\b(?:kimsin(?:iz)?|ad(?:in|iniz) (?:ne|nedir)|ismin(?:iz)? (?:ne|nedir))\b")),
    ("burada neler oluyor", HAPPENING),
    ("neredeyiz", re.compile(r"\b(?:neredeyi[mz]|nerdeyi[mz]|burasi neresi)\b")),
    ("ne istiyorsun", re.compile(r"\bne ist(?:iyorsun\w*|ersin\w*)\b")),
    ("ne yapıyorsun", re.compile(r"\bne yap(?:iyorsun\w*|iyordun\w*)\b")),
)


def pieces(text: str) -> list[str]:
    """Sözdeki ayrı sorular; tek soru varsa boş. Mikrofon noktalama yazmayabilir: bilinen sorular ayrıca aranır."""
    asked = [part.strip() for part in re.split(r"(?<=[.!?…])\s+", text)]
    asked = [part for part in asked if "?" in part or ASKING.search(words(part))]
    known = [name for name, pattern in _KINDS if pattern.search(words(text))]
    found = asked if len(asked) >= len(known) else known
    return found if len(found) > 1 else []


def asks_happening(text: str) -> bool:
    return bool(HAPPENING.search(words(text)))


def _stems(text: str) -> set[str]:
    return {word[:4] for word in words(text).split() if len(word) > 3}


def completed(text: str, action: str, scene, speaker=None, *, now: str | None = None, heard=()) -> str:
    """ "Neler oluyor" sorulduysa ve cevap olayı anlatmıyorsa kayıttaki tek cümle eklenir; yoksa metin aynen döner.

    ``speaker``: soruyu cevaplayan kişi; yoksa DM söyler. ``now``: açılış kapandıysa bulunulan yerin derdi."""
    if not asks_happening(action):
        return text
    plot, opening = plot_for(scene), opening_for(scene)
    role = next((role for role in ROLES if speaker is not None and opening[role] == speaker.id), None)
    if now is None and speaker is not None and role is None:
        return text  # kartında bu olaya dair söz yazılmamış kişi kendi bildiğiyle kalır
    line = now or (plot["says"][role] if role else plot["now"])
    if len(_stems(text) & _stems(f"{line} {now or plot['now']}")) >= 3:
        return text
    if any(words(line) in words(old) for old in heard):
        return text  # aynı cümle az önce söylendi
    return f"{text} {speaker.name} ekliyor: “{line}”" if speaker is not None else f"{text} {line}"


# ------------------------------------------------------------------ düzeltme, kararsızlık, durulan yer

_DENIES = re.compile(r"\bdegil$")


def corrects(text: str, entities=()) -> bool:
    """Kimseye seslenmeyen kısa düzeltme: "Eski bakım geçidinden değil." Kişi değil, DM karşılık verir."""
    phrase = words(text)
    return bool(
        "?" not in text
        and _DENIES.search(phrase)
        and 1 < len(phrase.split()) <= 6
        and not entity_mentions(text, tuple(entities))
    )


#: "Gideyim mi?", "Kapıyı açayım mı?"
UNSURE = re.compile(r"^(?:\w+ ){0,4}\w{2,}(?:[ae]yim|[ae]lim) m[iu]\b")


def unsure(text: str) -> bool:
    """Oyuncu kendi hamlesini DM'e soruyor."""
    return bool(UNSURE.search(words(text)))


def weighs(text: str, action: str) -> bool:
    """Cevap, sorulan hamleden ya da kararın oyuncuda olduğundan söz ediyor mu?"""
    verb = UNSURE.search(words(action)).group().split()[-2]
    root = re.sub(r"(?:[ae]yim|[ae]lim)$", "", verb).rstrip("y")
    roots = {root, root[:-1] + "t"} if root.endswith("d") else {root}
    return any(re.search(rf"\b{re.escape(part)}", words(text)) for part in roots) or bool(
        re.search(r"\b(?:karar|sana kalmis|sen bilirsin|istersen)\b", words(text))
    )


_WENT = re.compile(
    r"\b(?:gid|git|gir|in|cik|yuru|ilerle|yaklas|dal|saklan|don)\w*(?:yorum|yoruz|[dt][iu]m|[dt][iu]k)\b|"
    r"\b(?:gitmek|girmek|inmek|cikmak|ilerlemek|yaklasmak|donmek|saklanmak) ist(?:iyorum|iyoruz)\b"
)
_STAYS = re.compile(r"\b(?:gitm|girm|inm|cikm|donm)[iu]yor(?:um|uz)\b")


def last_way(lines) -> str | None:
    """Oyuncunun son sözlerinde en son nereye gittiği (kendi sözüyle). "İnmiyorum" tek başına gitmek değildir."""
    for line in reversed(tuple(lines)):
        if _WENT.search(_STAYS.sub(" ", words(line))):
            return line
    return None


# ------------------------------------------------------------------ sahnenin asıl kararı

#: "kesiyorum", "keselim", "keseceğim", "kes", "kesin", "kesmesini söylüyorum". Koşul, geçmiş ve ulaç sayılmaz.
_DOES = r"(?:ay?)?(?:[iu]?yor(?:um|uz)|[iu]yom|[ae][ly]im|[ae]c[ae](?:gi[mz]|m)|[iu]c[ae]m|[iu]n|s[iu]n|sene)?"
_ORDERS = r"a?m[ae](?:s[iu]n[iu]|n[iu]) (?:soyl|ist|emr|rica)\w*"
_LEAVES = r"m[ae](?:y[iu]n|s[iu]n|y[ae]l[iu]m|sene|m[ae]s[iu]n[iu]|m[ae]n[iu]|y[ae]c[ae]g[iu][mz])?|m[iu]yor(?:um|uz)"
_BACKS_OFF = re.compile(
    r"\b(?:bekle(?:yin|sin)?|dur(?:un|alim|uyorum)?|sabret|vakit ver|zaman ver|biraz (?:daha )?(?:zaman|vakit|sure)|"
    r"hayir|yok|olmaz|iptal|vazgec(?:tim|tik|iyorum|iyoruz)?|birakiyorum|yapmiyorum|yapamam|istemiyorum)\b"
)
_REPORTED = re.compile(r"\b(?:dedi|demedi|diyen|demiyorum|demek|demis|diyor|soyledi|diye bagir)\w*")
_YES = (
    SHORT_ANSWERS
    | {"onay veriyorum", "devam et"}
    | set(
        "eminim eminiz onayliyorum yap yapin yapiyorum devam kararliyim istiyorum istiyoruz mecburum mecburuz".split()
    )
)
_ACKNOWLEDGMENTS = {"yine de", "biliyorum", "farkindayim"}
_EMPHASIS = {"ben", "tabii", "tabi", "kesinlikle", "simdi", "iste", "hemen", "onu", "ve"} | _ACKNOWLEDGMENTS
_OBJECTS = set(
    "kapak kapagi kapi kapiyi zincir zinciri cark carki orgu orguyu kepenk kepengi kepenkleri kol kolu kolunu "
    "halat halati ip ipi tas tasi".split()
)


def chooses(text: str, scene, entities=(), *, sworn=False) -> str | None:
    """İlk söz bedeli sordurur. Teyitte yalnız açık onay geçer, belirsiz cevapta tekrar sorulur."""
    rule = plot_for(scene).get("choice")
    if not rule:
        return None
    phrase, root = words(text), rule["root"]
    stops, question = _BACKS_OFF.search(phrase), ASKING.search(phrase)
    refuses = re.search(rf"\b{root}a?(?:{_LEAVES})\b", phrase)
    if sworn:
        tokens = set(re.findall(r"\b(?:onay veriyorum|devam et|yine de)\b|\w+", phrase))
        verbs = {word for word in tokens if re.fullmatch(root + _DOES, word)}
        objects = {word for word in tokens & _OBJECTS if re.fullmatch(rule["thing"], word)}
        confirms = verbs or tokens & _YES
        if not question and not re.search(r"[^\w\s.,!…]", text):
            if stops or refuses:
                return "hold"
            # Bedeli anladığını söylemek ya da yeni bir cümleye başlamak tek başına karar değildir.
            if (
                not verbs
                and not tokens & (_YES - SHORT_ANSWERS)
                and (tokens & _ACKNOWLEDGMENTS or phrase.endswith((" simdi", " ve", " onu", " ben")))
            ):
                return "again" if confirms or tokens & _ACKNOWLEDGMENTS else None
            if confirms and tokens <= _YES | _EMPHASIS | verbs | objects:
                return "do"
        related = confirms or tokens & _ACKNOWLEDGMENTS or (objects or question) and re.search(rf"\b{root}", phrase)
        return "again" if related else None
    if question or re.search(r'[?“"«»”]', text) or _REPORTED.search(phrase) or "degil" in phrase.split():
        return None
    if stops:
        told = entity_mentions(text, tuple(entities))
        return "hold" if any(person.id == opening_for(scene)["guard"] for person in told) else None
    if not re.search(rf"\b(?:{rule['thing']})\b", phrase):
        return None
    if refuses:
        return "hold"
    return "do" if re.search(rf"\b{root}(?:{_DOES}|{_ORDERS})\b", phrase) else None


# ------------------------------------------------------------------ DM'in bu turdaki işi

_STAGES = (
    "Olay yeni açıldı: biri oyuncuyu işin içine çeksin, ondan küçük ve somut bir şey istesin.",
    "İki kişi oyuncuyu kendi yanına çekiyor: yaptığı birinin işine yarasın, ötekini kızdırsın.",
    "Süre daralıyor: tehlikenin yeni vardığı yeri göster, kişiler birbirine de çıkışsın.",
    "Ortaya yeni bir şey çıktı ve kimse açıklayamıyor: biri ona dair bir şey sorsun ya da saklasın.",
    "Son an: her cevap sonu yaklaştırsın, kimse konuyu değiştirmesin.",
)


def direction(scene, story, chapter=None, *, vow=False) -> str:
    """Sahnenin bu andaki dramatik işi; DM her turda baştan uydurmasın diye kod seçer."""
    if chapter is not None:
        if chapter["ending"]:
            return "Karar verildi: kişiler sonucuna göre davransın, kimi memnun kimi kırgın."
        if chapter["turn"]:
            return "Her şey ortada, karar bekleniyor: kişiler ne kaybedeceğini kendi ağzıyla söylesin."
        return "Bir şey saklanıyor: konuşulan kişi derdini belli etsin, cevabı oyuncuyu bir ayrıntıya yaklaştırsın."
    if story.ending:
        return "Sonuç ortada: kişiler oyuncunun yaptığına göre konuşsun. Merak, geride kalan izde."
    if vow:
        return "Oyuncu geri dönüşü olmayan işe el attı: herkes durup ona bakıyor, ikinci sözünü bekliyor."
    return _STAGES[min(story.beat, len(_STAGES) - 1)]


# ------------------------------------------------------------------ ters anlatılan sonuç

#: "Kapatırsam", "inmezse".
_WHEN = re.compile(r"s[ae](?:[mkn]|l[ae]r|n[iu]z)?$")
_SAVED = re.compile(r"\b(?:kurtul|kurtar|korun|kurtarir|guvende|saglam kal|yanmaz|bogulmaz|ezilmez|cik(?!am))\w*")


def twisted(text: str, scene) -> list[str]:
    """Sebebi ters anlatan cümleler: "kepenk inerse arşiv yanar". Kayıt: iner ise kâtip, inmez ise arşiv yanar."""
    rule = plot_for(scene).get("choice")
    if not rule:
        return []
    wrong = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        phrase = words(sentence)
        when = [m for m in re.finditer(rf"\b{rule['act']}", phrase) if _WHEN.search(m.group())]
        for at, cond in enumerate(when):
            after = phrase[cond.end() : when[at + 1].start() if at + 1 < len(when) else None].split(" ama ")[0]
            acted = not re.search(r"m[ae]z", cond.group())
            harmed = re.search(rf"\b(?:{rule['undone' if acted else 'done']})\b", after)
            spared = re.search(rf"\b(?:{rule['done' if acted else 'undone']})\b", after)
            saved = _SAVED.search(after)
            if harmed and not spared and not saved or spared and not harmed and saved:
                wrong.append(sentence)
                break
    return wrong


def straightened(text: str, scene) -> str:
    """Ters cümlelerin yerine kayıttaki doğru cümle bir kez gelir."""
    told = False
    for sentence in twisted(text, scene):
        said = [part.strip() for part in re.split(r'["“”]', sentence) if twisted(part, scene)] or [sentence]
        for part in said:  # tırnaklar yerinde kalır: sözü söyleyen aynı kişidir
            text = text.replace(part, "" if told else plot_for(scene)["choice"]["truth"])
            told = True
    return re.sub(r"\s{2,}", " ", text).strip()


# ------------------------------------------------------------------ oyuncuya akıl veren cümle

#: Oyuncu yolu ya da izni kendisi sorduysa "geçebilirsin" cevaptır, akıl vermek değil.
ASKS_WAY = re.compile(
    r"\b(?:\w*[ae]bilir (?:mi|mu)\w*|ne yap\w*|sence|oner\w*|"
    r"(?:nereye|nereden|nasil|hangi\w*)(?: \w+){0,3} \w*(?:[ae]bil|[aeiu]r[iu]m|[ae]l[iu]m|[ae]y[iu]m|m[ae]l[iu])\w*)\b"
)
SENTENCE = re.compile(r"(?<=[.!?…])\s+(?![^“”\"]*[”\"](?:[^“”\"]*[“\"][^“”\"]*[”\"])*[^“”\"]*$)")
_ADVISES = re.compile(
    r"\b(?:en acil is|yapman(?:iz)? gereken|sana dusen|oncelik\w* )\b|(?:(?<![iu]n )|(?<=\bicin ))\b(?:en iyisi|en dogrusu)\b|"
    r"\b(?!(?:za|du|dus|or|li|der|har|uz|kahra)man\b)\w+m[ae](?:n|niz) (?:gerek|gerekiyor|gerekir|lazim|sart)\b|"
    r"\b\w+m[ae]l[iu]s[iu]n(?:[iu]z)?\b|\b\w+(?:m[ae]n(?:iz)?|m[ae]k|s[ae]n(?:iz)?) (?:daha )?(?:iyi olur|iyi edersin\w*|"
    r"akillica|mantikli|ise yarar)\b"
)
#: "görebilirsin", "düşebilirsin": oyuncunun seçtiği bir iş değil, başına gelen ya da algıladığı şey.
_CAN = re.compile(
    r"\b(?!(?:gor(?!us)|duy|hissed|sec|bil|kokla|dus(?!un)|kay(?!d)|bogul|yaralan|tokezle|takil|kaybol)\w*)"
    r"(?<!\bfark )(?<!\bayirt )(?<!\btahmin )\w+[ae]bilirs[iu]n(?:[iu]z)?\b"
    r"(?! (?:der|diyor|dercesine|demek|anlaminda)\b)"
)
#: Seçenek sıralayan ya da sıralı iş tarif eden söz.
_STEERS = re.compile(
    r"\b(?:ya da|veya|yahut|yoksa|belki|bence|once|ayrica|mesela|ornegin|dilersen|de|da|\w{2,}[iu]p|"
    r"\w+(?:[aeiu]r|m[ae]z)s[ae]n(?:[iu]z)?)\b|\w[ae]bilir\b"
)
#: Kişi: onunla ne yapılacağına oyuncu karar verir.
_SOMEONE = re.compile(
    r"\b(?:kisi|adam|kadin|cocu[kg]|yolcu|muhafiz|nobetci|haydut|tuccar|satici|isci|asker|bekci|yarali|dusman|koylu|hirsiz|"
    r"gardiyan|kaptan|rahip|hanci|cira[kg]|katip|haberci|kilavuz|tercuman|mahkum|esir|arkadas|yoldas|goblin|canavar|"
    r"birisi|kimse|onlar|herkes)\w*|\b(?:kiz(?:i|a|in|dan|la)?|biri(?:ne|ni|nden|yle)?|ona|onu|onun|ondan|onunla)\b"
)
#: Nesnenin el verdiği bedensel işler ve onu mümkün kılan görünür hâl.
_HANDLES = re.compile(
    r"\b(?:ac|kir|cevir|it|kaldir|gec|in|cik|atla|tirman|sig|uzan|uzat|sok|yuru|omuzla|tasi|zorla|oynat|kes|buk|yak|oku|"
    r"izle|dondur|indir|ayir)y?[ae]bilirs[iu]n(?:[iu]z)?\b"
)
_CONDITION = re.compile(
    r"\b(?:gevse\w*|alcak\w*|dar|bos(?:ta|altilmis)?|genis|kalin|ince|pasl\w*|curu(?:k|mus)\w*|saglam|hafif|kirik|catla\w*|"
    r"yumusak|yipran\w*|asin(?:mis|ik)|egik|acik|aralik|sivri|keskin|kuru|dolu|seyrek|duz|kopuk|kopmus|atmis|tasir|tasiyor|"
    r"dayanir|silinmemis|kaygan|oynuyor|cozul\w*)\b"
)
#: Gerekçesiz cümlede olanağı yere ya da güce bağlayan söz: "Aralıktan elini uzatabilirsin."
_MEASURES = re.compile(
    r"\b(?:\w{3,}[dt][ae]n|ancak|zor|zorla|zorlukla|guclukle)\b.* (?:gec|uzat|uzan|oynat|izle|sok)y?[ae]bilirs"
)


@lru_cache(maxsize=1)
def _known_people() -> frozenset[str]:
    alive = ("guard_", "companion_", "opponent_", "rescuer_", "worker_")
    people = (one for book in load_openings().values() for one in book["entities"] if one["id"].startswith(alive))
    return frozenset(words(one["name"]).split()[-1] for one in people)


def _offers(sentence: str) -> bool:
    """Oyuncuya akıl mı veriyor? Yalnız bir nesnenin hâlini ve neye el verdiğini bildiren cümle kalır:
    "Kapıyı açabilirsin; menteşeler gevşek." Kişiyle ilgili ya da kuşkulu öneri elenir."""
    phrase = words(sentence)
    found = _CAN.findall(phrase)
    if not found:
        return False
    if len(found) > 1 or not _HANDLES.search(phrase) or _STEERS.search(phrase) or _SOMEONE.search(phrase):
        return True
    if _known_people() & set(phrase.split()) or re.search(r"(?<=[\w,;] )[A-ZÇĞİÖŞÜ]", sentence):
        return True
    return not (_CONDITION.search(phrase) or _MEASURES.search(phrase))


def without_advice(text: str) -> str:
    """Anlatıcının "şunu isteyebilirsin" cümleleri atılır; kişilerin tırnak içindeki sözüne dokunulmaz."""
    return " ".join(
        part
        for part in SENTENCE.split(text)
        if re.search(r'["“”]', part) or not (_ADVISES.search(words(part)) or _offers(part))
    )


# ------------------------------------------------------------------ kişinin tekrarlanan hareketi


def rested(text: str, dialogue, people, action: str = "") -> str:
    """Kişi son cevaplarındaki hareketi yineliyorsa ("baltasını indirip") hareket düşer, sözü ve yeni cümleler kalır."""
    quotes = [match.group().strip('"“” ').rstrip(",") for match in QUOTE.finditer(text)]
    alive = ("guard_", "companion_", "opponent_", "rescuer_", "worker_")
    acting = entity_mentions(QUOTE.sub(" ", text), tuple(one for one in people if one.id.startswith(alive)))
    if not quotes or len(acting) != 1:
        return text
    speaker = acting[0]
    skip = {word[:5] for word in words(" ".join((speaker.name, *speaker.aliases, action))).split()} | _SAYING

    def moves(line):
        return {word[:5] for word in words(QUOTE.sub(" ", line)).split() if len(word) > 4} - skip

    old = [moves(line) for who, line in dialogue if who == "dm" and entity_mentions(line, (speaker,))][-GESTURE_WINDOW:]
    now = moves(text)
    worn = {stem for stem in now if sum(stem in line for line in old) > 1}
    worn |= {stem for line in old if len(now & line) > 1 for stem in now & line}
    if not worn:
        return text
    fresh = [part for part in SENTENCE.split(text) if not re.search(r'["“”]', part) and not moves(part) & worn]
    said = " ".join(quote if quote[-1:] in ".!?…" else quote + "." for quote in quotes if quote)
    return " ".join([*fresh, f'"{said}" diyor {speaker.name}.'])


#: Kişinin son bu kadar cevabındaki hareketi yeniden kullanılmaz.
GESTURE_WINDOW = 4
_SAYING = {
    word[:5]
    for word in "diyor diye soyluyor soylenir soyleniyor mirildanir fisildar elindeki onune sonra dogru".split()
}


# ------------------------------------------------------------------ Perception'ın bulduğu

#: Zar açılınca DM'in hemen söylediği; model çağrılmaz, sonuç zardan sonra anlatılır.
ROLL_LINES = (
    "Bakalım ne fark edeceksin. Zar sende.",
    "Kulak kesilme zamanı. At bakalım zarı.",
    "Bunu zar söylesin. Fırlat.",
)


def roll_line(dialogue, count: int = 0) -> str:
    """Az önce söylenmemiş bir zar daveti."""
    said = {line for who, line in dialogue if who == "dm"}
    fresh = [line for line in ROLL_LINES if line not in said] or ROLL_LINES
    return fresh[count % len(fresh)]


_VERDICT = re.compile(
    r"\b(?:yok|yoktu|degil|hic\w*|kimse\w*|yalnizca|yalniz|sadece|canavar\w*|yaratik\w*|yaratig\w*|"
    r"dusman\w*|tuzak\w*|tuzag\w*|var)\b"
)


def search_only(text: str) -> str:
    """Zar atılmadan önce aranan şeyin varlığını ya da yokluğunu söyleyen cümleleri atar."""
    parts = re.split(r"(?<=[.!?…])\s+(?![^“”]*”)", text)
    kept = " ".join(part for part in parts if not _VERDICT.search(words(part)))
    return kept if len(kept.split()) > 2 else "Bir şey kıpırdıyor. Rüzgâr mı, başka bir şey mi, gerisi zarında."


NOBODY = "Görünenlerden başka saklanan kimse yok; ne bir yaratık ne bir gözcü."


def search_result(scene, success: bool, *, opening: bool, told=()) -> dict:
    """ "Etrafta canavar var mı" zarının sonucu: tutan gerçeği, tutmayan emin ama eksik bir kanaati öğrenir."""
    if not opening:
        return {"gercek": NOBODY} if success else {}
    plot = plot_for(scene)
    if not success:
        return {"inanc": plot["missed"]}
    known = _stems(plot["found"])
    seen = any(len(known & _stems(line)) >= 0.6 * len(known) for line in told)
    return {"gercek": NOBODY if seen else plot["found"]}
