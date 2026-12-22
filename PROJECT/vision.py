"""Hayal gücü ekranı: masanın durduğu yer, orada görülen ve duyulan, oradan çıkan yollar.

Oyuncu "etrafıma bakıyorum" deyince yalnız görüleni ve duyulanı alır; ipucu, görev ya da seçenek listesi yoktur.
Yürümek, bakmak ve dinlemek yazılı metinle anında karşılanır: model beklenmez, kota harcanmaz. Konuşma DM'indir;
DM aynı yeri, aynı kişileri ve aynı sesleri bilir (``context``), susarsa kişilerin yazılı sözleri sürer (``reply``).

Metinler ``WORLDS/vaelthar/VISIONS.json`` içindedir, oyuncuya açıktır, DM sırrı yazılmaz. Masanın yeri
``chapter_runs`` kaydında ``vision`` anahtarında durur: yeni tablo yoktur, silme ve yedek onu zaten kapsar.
Masa birlikte yürür; oyuncular ayrı yerlere dağılamaz.

Bakmak zar ister: her yerin kolaydan zora beş ayrıntısı vardır, zar kaçının açıkça görüleceğini belirler. Kalanı
yalnız dolaylı izdir (``hint``); aslı tarayıcıya gitmez. Oyuncu izin üstüne giderse ayrıntı zarsız açılır.

Hazır yerler sınır değildir. Oyuncu kendi yolunu söylerse (çalıların arası, pencere, kaleden çıkmak) masa ``off``
durumuna geçer: ekran o yerin karanlığına çekilir, orayı DM kurar. Bilinen bir yerin adını söyleyince oraya dönülür.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from chapter_book import book_for
from openings import opening_for, opening_id
from player_intent import entity_mentions, resolve, scene_entities
from reflex import words
from turkish_speech import MINE
from turn_notes import LOOKS_AROUND

#: Yer değiştirince birinin karşıya çıkması: gizli d20 bu sayıyı geçmezse.
MEETING_ON = 7
#: Kaç yürüyüşte bir zaman ilerler (macera baskısı bir artar).
WALKS_PER_TICK = 4

_STEP = r"(?:gid|git|gir|in|cik|don|gec|yuru|ilerl|tirman|kos|var|yonel|atl|sap|dal|sivis|surun|ayril|uzaklas|dolan)"
#: "iniyorum", "indim", "inicem", "ineyim": konuşurken söylenen bütün biçimler (turkish_speech.MINE ile aynı kapsam).
MOVE = re.compile(
    rf"\b{_STEP}(?:[iu]?yo(?:rum|ruz|m|z)|[dt][iu][mk]|y?[iu]?c[ae][mz]|y?[ae]c[ae](?:[mz]|g[iu][mz])|y?[ae]y[iu]m|y?[ae]l[iu]m)\b"
)
LISTEN = re.compile(r"\b(?:dinli\w*|dinle\w*|kulak (?:ver|kabart)\w*|ne(?:ler)? (?:\w+ )?duy\w*|(?:hangi|ne) ses\w*)\b")
LOOK = re.compile(
    r"\b(?:bak(?:iyo|t[iu][mk]|[iu]c|ac|ay|al)\w*|incel\w*|goz (?:at|gezdir)\w*|suz(?:uyor)\w*|yokl\w*|dokun\w*)\b"
)
#: Neyi nasıl aradığı becerisini belirler: bakmak Perception, didiklemek Investigation, iz sürmek Survival.
SEARCHES = (
    ("survival", re.compile(r"\b(?:iz(?:i|ler\w*)? (?:sur|takip)|ayak iz(?:i|leri) ar)\w*")),
    ("investigation", re.compile(r"\b(?:arastir\w*|didikl\w*|ipucu\w*|iz ari\w*|(?:etrafi|cevreyi|yerleri) incel\w*)")),
)
#: Toplam en az bu kadarsa bu kadar ayrıntı açıkça görülür; doğal 20 hepsini gösterir.
SEEN_AT = ((20, 5), (15, 4), (10, 3))
SEEN_LEAST = 2
LOOK_DC = 10
WHERE = re.compile(r"\b(?:nerede?(?:y|s)\w*|neresi\w*)\b")
QUOTED = re.compile(r"[\"“‘][^\"”’]*[\"”’]")
BACK = re.compile(r"\bgeri(?:ye)?\b")
#: "Pencereden", "çalıların arasından", "kaleden": hazır yollarda olmayan bir çıkış noktası.
OUT_OF = re.compile(
    r"\b(?!(?:bura|ora|sura|nere|yeni|bir|ani|once|simdi|erken|tekrar|acele|kimse|ne|kapi|yol|yolun|yagmur|soguk|ruzgar"
    r"|on|icin|coktan|gercek|asker\w*|nobetci\w*|adam\w*|kadin\w*)(?:d|t)[ae]n\b)\w{2,}(?:dan|den|tan|ten)\b"
)
PARTING = re.compile(r"\byanindan ayril\w*")
#: Yerinden ayrılmadan yapılan hareket: birinin karşısına geçmek, ateşin başına çökmek.
NEARBY = re.compile(
    r"\b(?:one|karsi\w*|yan(?:i|lari)na|basina|onune|dibine|kenarina|arkasina|kose\w*|ortaya|ortasina|ates\w*|asker\w*"
    r"|nobetci\w*|cocu\w*|kiz\w*|kadin\w*|adam\w*|marangoz\w*)\b"
)
OFF_NAME = "Yolun dışı"
NOT_ACTING = {"out_of_character", "hypothetical", "uncertain", "correction", "planning"}


@lru_cache(maxsize=1)
def load_visions() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "VISIONS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def vision_of(scene) -> dict | None:
    """Bu açılışın hayal gücü ekranı; hazırlanmamış açılışta None."""
    return load_visions().get(opening_id(scene)) if getattr(scene, "scene_id", scene) == "alley" else None


def check_ability(scene, step: str) -> str | None:
    """Riskli hamlenin bu yerdeki yeteneği (kilit açmak kol değil el işidir); belirtilmemişse None."""
    return ((vision_of(scene) or {}).get("abilities") or {}).get(step)


def _holds(item: dict, story) -> bool:
    """Kaydın ``if``/``unless`` (macera adımı) ve ``from``/``until`` (baskı) koşulu şu an tutuyor mu?"""
    return (
        ("if" not in item or getattr(story, item["if"]))
        and ("unless" not in item or not getattr(story, item["unless"]))
        and item.get("from", 0) <= story.pressure <= item.get("until", 99)
    )


def _match(stems: str, phrase: str) -> bool:
    return bool(re.search(rf"\b(?:{stems})\b", phrase))


def _towards(stems: str, phrase: str) -> bool:
    """Söz oraya *doğru* mu ("avluya", "içeriye")? Kendi yolunu tarif ederken geçen öbür adlar varış değildir."""
    return any(m.group()[-1] in "ae" for m in re.finditer(rf"\b(?:{stems})\b", phrase))


def _variant(place: dict, key: str, story):
    """Macera ilerleyince değişen metin (``arrive_if``, ``sight_if``)."""
    return next((text for step, text in place.get(f"{key}_if", {}).items() if getattr(story, step)), place[key])


def _place(book, at, story) -> dict:
    """Yerin şu anki hâli. Karardan sonra aynı taşlarda sonuç görülür: kim gitmiş, kimin yerinde kim oturuyor."""
    place = book["places"][at]
    if not story.ending:
        return place
    settled = book["after"][story.ending]["places"][at]
    return {**place, "arrive_if": {}, "sight_if": {}, "things": [], "details": [], "sees": [], **settled}


class Vision:
    def __init__(self, store):
        self.store = store

    # --- kayıt ------------------------------------------------------------------------------
    def _state(self, db, scene) -> dict:
        return self.store.chapters._load(db, scene).get("vision", {})

    def _save(self, db, scene, state):
        whole = self.store.chapters._load(db, scene)
        self.store.chapters._save(db, scene, {**whole, "vision": state})

    @staticmethod
    def _at(book, state, story) -> str:
        if story.ending and state.get("ended") != story.ending:
            return book["endings"][story.ending]["at"]
        return state.get("at", book["start"])

    def _story(self, db, scene):
        row = self.store.adventure._row(db, scene)
        return self.store.adventure.read(row) if row else None

    def _left(self, db, scene) -> bool:
        """Masa sonraki bölümün yerine vardı mı? Oranın resmi burada değildir."""
        return bool(self.store.chapters._load(db, scene).get("there"))

    # --- kim nerede ---------------------------------------------------------------------------
    def away(self, db, scene) -> frozenset | None:
        """Açılışın kişilerinden şu an bulunulan yerde olmayanlar; ekran yoksa None."""
        book, story = vision_of(scene), None
        if book:
            story = self._story(db, scene)
        if story is None or self._left(db, scene):
            return None
        at = self._at(book, self._state(db, scene), story)
        everyone = {person["id"] for place in book["places"].values() for person in place["people"]}
        if self._state(db, scene).get("off"):
            return frozenset(everyone)
        return frozenset(everyone - {p["id"] for p in _place(book, at, story)["people"] if _holds(p, story)})

    def _people(self, place, story, scene) -> list[dict]:
        names = {entity.id: entity.name for entity in scene_entities(scene, False)}
        return [{**p, "name": p.get("name") or names[p["id"]]} for p in place["people"] if _holds(p, story)]

    # --- ekran ve DM ---------------------------------------------------------------------------
    def _now(self, scene):
        book = vision_of(scene)
        if not book:
            return None
        with self.store._transaction() as db:
            story = self._story(db, scene)
            if story is None or self._left(db, scene):
                return None
            state = self._state(db, scene)
            gone = self.store.captives.down(db, scene) | self.store._visible_deaths(db, scene)
        at = self._at(book, state, story)
        place = _place(book, at, story)
        if state.get("off"):
            # Resim son görülen yerin karanlığıdır; orada kimse, hiçbir yol ve hiçbir ses yazmaz.
            place = {
                **place,
                "name": OFF_NAME,
                "people": [],
                "ways": [],
                "hears": [],
                "sees": [],
                "details": [],
                "things": [],
                "fires": [],
            }
        people = [person for person in self._people(place, story, scene) if person["id"] not in gone]
        meeting = next((m for m in book["meet"] if m["id"] == state.get("meeting") and not story.ending), None)
        return book, story, state, at, place, people, meeting

    def screen(self, scene, told=()) -> dict | None:
        """Oyuncunun ekranı. ``told``: masada okunmuş DM satırları; adı duyulmamış kişi görünüşüyle anılır."""
        now = self._now(scene)
        if now is None:
            return None
        book, story, state, at, place, people, meeting = now
        heard = " ".join(told)
        return {
            "place": at,
            "name": place["name"],
            "art": place["art"],
            "air": place["air"],
            "focus": place["focus"],
            "fires": place["fires"],
            "light": book["endings"][story.ending]["light"] if story.ending else None,
            "visit": state.get("walks", 0),
            "off": bool(state.get("off")),
            "door": state.get("door"),
            "people": [
                {
                    "name": person["name"] if person["name"] in heard else person.get("label", person["name"]),
                    "x": person["x"],
                    "y": person["y"],
                }
                for person in people
            ],
            # Yazılar yalnız bilgi verir, tıklanmaz. Yollar manzaradır, seçenek listesi değildir.
            "ways": [{key: way[key] for key in ("label", "x", "y")} for way in place["ways"]],
            "hears": [h for h in place["hears"] if _holds(h, story)],
            "sees": [
                *(item for item in place["sees"] if _holds(item, story)),
                *(
                    {"text": d["label"], "x": d["x"], "y": d["y"]}
                    for d in place["details"]
                    if d["id"] in found(state, at)
                ),
            ],
            "meeting": {key: meeting[key] for key in ("name", "art")} if meeting else None,
        }

    def context(self, scene) -> dict | None:
        """DM'in bildiği: oyuncunun ekranındakinin aynısı, fazlası değil."""
        now = self._now(scene)
        if now is None:
            return None
        book, story, state, at, place, people, meeting = now
        if state.get("off"):
            return {
                "yer": None,
                "place_id": None,
                "kendi_yolu": state["off"],
                "ayrildigi_yer": book["places"][at]["name"],
                "buradaki_kisiler": [],
                "people_ids": [],
                "meeting_id": None,
                "found_ids": [],
                "ending_id": story.ending or None,
            }
        known = found(state, at)
        return {
            "yer": place["name"],
            "place_id": at,
            "gorunen": " ".join(_variant(place, "sight", story)),
            "duyulan": [item["text"] for item in place["hears"] if _holds(item, story)],
            "buradaki_kisiler": [person["name"] for person in people],
            "people_ids": [person["id"] for person in people],
            "yollar": [way["label"] for way in place["ways"]],
            "karsilasma": meeting["text"] if meeting else None,
            "fark_edilen": [item["know"] for item in place["details"] if item["id"] in known],
            "fark_edilmeyen": [
                {"asli": item["know"], "dolayli_iz": item["hint"]}
                for item in place["details"]
                if item["id"] not in known
            ],
            "found_ids": known,
            "ending_id": story.ending or None,
            "meeting_id": meeting["id"] if meeting else None,
        }

    # --- oyuncu sözü --------------------------------------------------------------------------
    def turn(self, scene, player, message_id, text) -> bool:
        """Yürüme, bakma, dinleme ve bu yerin açık hamleleri. True: masaya cevap yazıldı, DM ayrıca konuşmaz."""
        now = self._now(scene)
        if now is None:
            return False
        book, story, state, at, place, people, _ = now
        spoken = QUOTED.sub(" ", text)
        entities = self.store.chapters.entities(scene)
        intent = resolve(spoken, entities)
        if intent.kind in NOT_ACTING or intent.attack:
            return False
        phrase = words(spoken)
        here = {person["id"] for person in people}

        def tell(line, move=None):
            self.store.record_dm_decision(scene, player, message_id, line, None, move)
            return True

        missing = self._missing(intent, phrase, entities, here)
        if missing:
            return tell(f"{missing} {book['missing']}")
        firm = intent.kind != "question" and "?" not in spoken
        speaking = intent.kind == "npc_speech" or QUOTED.search(text)
        step = next((step for step, stems in book["acts"].items() if re.search(stems, phrase)), None)
        # Yalnız işaret, birinden rica edilerek de olur; ötekiler oyuncunun kendi elinden çıkar.
        if not story.ending and ((step == "signal") if speaking else firm):
            if step and not getattr(story, step, False):
                if book["needs"][step] and (state.get("off") or at not in book["needs"][step]):
                    return tell(book["elsewhere"][step])
                _, risk, line = next(move for move in opening_for(scene)["moves"].values() if move[0] == step)
                # Nöbetçi yukarıda, kapı açıksa merdiven zar istemez; değilse macera kuralı riski geri koyar.
                return tell(line, (step, "safe" if step == "extract" else risk, False))
        onward = book_for(scene) if story.ending else None
        if onward and self.store.chapters.sets_out(onward, phrase, spoken):
            return False  # kale geride kalıyor: yolu sonraki bölüm açar
        if firm and MOVE.search(phrase):
            own = self._own_way(book, place, phrase)
            to = self._destination(book, state, at, phrase, entities, own)
            if to and (to != at or state.get("off")):
                return self._walk(scene, player, message_id, book, to, alone=len(MINE.findall(phrase)) < 2, text=text)
            if not to and (own or self._strays(book, at, place, phrase, entities)):
                return self._stray(scene, player, message_id, book, spoken.strip())
        if speaking:
            return False
        if state.get("off"):
            return False  # yazılı metni olmayan yeri DM anlatır
        if WHERE.search(phrase):
            return tell(f"{opening_for(scene)['title']}, {place['name'].lower()}. {_variant(place, 'sight', story)[0]}")
        looking = firm and (LOOK.search(phrase) or any(pattern.search(phrase) for _, pattern in SEARCHES))
        detail = next((d for d in place["details"] if _match(d["stems"], phrase)), None) if looking else None
        if detail:
            self._find(scene, at, [detail["id"]])
            return tell(detail["know"])
        thing = next((t for t in place["things"] if _match(t["stems"], phrase) and _seen(t, story)), None)
        if thing and LOOK.search(phrase) and firm:
            return tell(thing["text"])
        if LISTEN.search(phrase):
            return tell(self._sounds(place, story))
        if (
            LOOKS_AROUND.search(phrase)
            or any(pattern.search(phrase) for _, pattern in SEARCHES)
            or (firm and LOOK.search(phrase) and not entity_mentions(spoken, entities))
        ):
            return tell(self._look(scene, player, book, at, story))
        return False

    @staticmethod
    def _missing(intent, phrase, entities, here) -> str | None:
        """Seslenilen kişi burada değilse adı."""
        if intent.kind != "npc_speech" or intent.target_id in here:
            return None
        return next((entity.name for entity in entities if entity.id == intent.target_id), None)

    @staticmethod
    def _sounds(place, story) -> str:
        heard = [item["text"] for item in place["hears"] if _holds(item, story)]
        return f"Kulağa gelenler: {', '.join(heard)}."

    def _look(self, scene, player, book, at, story) -> str:
        """İlk bakışta göze çarpan. Bu gözler burayı zaten taradıysa yeni bir şey yok, yalnız kalan izlerden biri."""
        place = _place(book, at, story)
        with self.store._transaction(write=True) as db:
            state = self._state(db, scene)
            count = state.setdefault("looks", {}).get(at, 0)
            state["looks"][at] = count + 1
            self._save(db, scene, state)
        if story.ending or player not in state.get("searched", {}).get(at, ()):
            return f"{_variant(place, 'sight', story)[0]} {self._sounds(place, story)}"
        left = [item["hint"] for item in place["details"] if item["id"] not in found(state, at)]
        more = left[count % len(left)] if left else self._sounds(place, story)
        return f"{book['nothing'][count % len(book['nothing'])]} {more}"

    def _find(self, scene, at, ids, player=None) -> list[str]:
        """Ayrıntıları görülmüş yazar; bu yerde görülmüşlerin tamamını döner."""
        with self.store._transaction(write=True) as db:
            state = self._state(db, scene)
            known = state.setdefault("found", {}).setdefault(at, [])
            known += [key for key in ids if key not in known]
            searched = state.setdefault("searched", {}).setdefault(at, [])
            if player and player not in searched:
                searched.append(player)
            self._save(db, scene, state)
        return known

    def search(self, scene, player, text) -> str | None:
        """Bu söz bakma zarı istiyorsa becerisi. Bir oyuncu bir yeri bir kez tarar."""
        phrase = words(QUOTED.sub(" ", text))
        key = next((skill for skill, pattern in SEARCHES if pattern.search(phrase)), None)
        if key is None and LOOKS_AROUND.search(phrase):
            key = "perception"
        return key if key and self.frame(scene, player, key) else None

    def frame(self, scene, player, key) -> dict | None:
        """Bu yeri taramanın kontrol kaydı; ekran yoksa, yer tarandıysa ya da beceri bakmak değilse None."""
        now = self._now(scene) if key in {"perception", "investigation", "survival"} else None
        if now is None or now[1].ending or now[2].get("off") or player in now[2].get("searched", {}).get(now[3], ()):
            return None
        return {"topic": "look:" + now[3], "dc": LOOK_DC, "advantage": False}

    def settle(self, scene, player, topic, result) -> dict:
        """Bakma zarının sonucu masaya yazılır: görülen açıkça, gözden kaçan yalnız dolaylı iziyle."""
        at = topic.partition(":")[2]
        details = vision_of(scene)["places"][at]["details"]
        roll = result["roll"]
        count = (
            len(details)
            if roll["die"] == 20
            else next((n for least, n in SEEN_AT if roll["total"] >= least), SEEN_LEAST)
        )
        known = self._find(scene, at, [item["id"] for item in details[:count]], player)
        clear = " ".join(item["know"] for item in details if item["id"] in known)
        traces = " ".join(item["hint"] for item in details if item["id"] not in known)
        told = f"{clear}\n\n{traces}" if traces else clear
        self.store.post_table_message(scene, "dm", f"internal-vision:{at}:{player}", told)
        return {"told": True}

    # --- yürümek ------------------------------------------------------------------------------
    @staticmethod
    def _own_way(book, place, phrase) -> bool:
        """Oyuncu hazır yollarda olmayan bir çıkış mı söylüyor ("çalıların arasından", "pencereden", "kaleden")?"""
        rest = PARTING.sub(" ", phrase)
        for stems in (*(way["stems"] for way in place["ways"]), *(p["stems"] for p in book["places"].values())):
            rest = re.sub(rf"\b(?:{stems})\b", " ", rest)
        return bool(OUT_OF.search(rest))

    @staticmethod
    def _strays(book, at, place, phrase, entities) -> bool:
        """Çıkış söylenmeden başka yöne gitmek ("ormana giriyorum"). Yanı başındaki şeye yaklaşmak sayılmaz."""
        return not (
            len(phrase.split()) < 2
            or NEARBY.search(phrase)
            or entity_mentions(phrase, entities)
            or any(_match(thing["stems"], phrase) for thing in place["things"])
            or any(_match(other["stems"], phrase) for other in book["places"].values())
        )

    @staticmethod
    def _destination(book, state, at, phrase, entities, own=False) -> str | None:
        """Sözün gösterdiği yer: buradan çıkan bir yol, bilinen bir yer ya da birinin yanı."""
        off = state.get("off")
        places, ways = book["places"], book["places"][at]["ways"]
        # Kendi yolundan her yere varılabilir: kalenin bir köşesine giden tek yol hazır yol değildir.
        known = set(places) if off else {at, *state.get("visited", ()), *(way["to"] for way in ways)}
        fits = _towards if own else _match
        named = next(
            (key for key, place in places.items() if (off or key != at) and fits(place["stems"], phrase)), None
        )
        if named in known:
            return named
        if BACK.search(phrase) and (off or state.get("from")):
            return at if off else state["from"]
        if off:
            return None
        person = next(iter(entity_mentions(phrase, entities)), None) if not own else None
        if person:
            beside = next((key for key in known if any(p["id"] == person.id for p in places[key]["people"])), None)
            if beside:
                return beside
        return next((way["to"] for way in ways if fits(way["stems"], phrase)), None)

    def _walk(self, scene, player, message_id, book, to, *, alone, text) -> bool:
        """Masa yeni yere geçer. ``alone``: söz yalnız yürümekse cevap budur; değilse DM kalanına cevap verir."""
        adventure = self.store.adventure
        with self.store._transaction(write=True) as db:
            row, state = adventure._row(db, scene), self._state(db, scene)
            pending = json.loads(row["pending"]) if row["pending"] else None
            if pending and pending["player"] != player:
                adventure._say(db, scene, f"walk:{message_id}", HANDS_BUSY)
                return True
            adventure.cancel_pending(db, scene, player)
            state.pop("off", None)
            story = self._story(db, scene)
            leaving = self._at(book, state, story)
            way = next((way for way in book["places"][leaving]["ways"] if way["to"] == to), None)
            state["door"] = [way["x"], way["y"]] if way else None
            place = _place(book, to, story)
            # Karardan sonra her yer yeniden ilk kez görülür.
            visited = state.setdefault("visited_after" if story.ending else "visited", [leaving])
            state["ended"] = story.ending
            line = place["again"] if to in visited else _variant(place, "arrive", story)
            state["from"] = leaving
            state["at"], state["meeting"] = to, None
            if to not in visited:
                visited.append(to)
            state["walks"] = state.get("walks", 0) + 1
            met = state.setdefault("met", [])
            meeting = next((m for m in book["meet"] if to in m["at"] and m["id"] not in met), None)
            if meeting and not story.ending and self.store._roll_d20() <= MEETING_ON:
                met.append(meeting["id"])
                state["meeting"] = meeting["id"]
                line = f"{line}\n\n{meeting['text']}"
            self._save(db, scene, state)
            adventure._say(db, scene, f"walk:{message_id}", line)
            if state["walks"] % WALKS_PER_TICK == 0 and not story.ending:
                adventure.combat(db, scene, f"walk:{message_id}")
        return alone and not QUOTED.search(text)

    def _stray(self, scene, player, message_id, book, said) -> bool:
        """Masa hazır yollardan ayrılır. Yer yazılı değildir, onu DM kurar; bu yüzden cevap burada verilmez."""
        adventure = self.store.adventure
        with self.store._transaction(write=True) as db:
            row, state = adventure._row(db, scene), self._state(db, scene)
            pending = json.loads(row["pending"]) if row["pending"] else None
            if pending and pending["player"] != player:
                adventure._say(db, scene, f"walk:{message_id}", HANDS_BUSY)
                return True
            adventure.cancel_pending(db, scene, player)
            story = self._story(db, scene)
            state.update(
                at=self._at(book, state, story),
                ended=story.ending,
                off=said[:200],
                meeting=None,
                door=None,
                walks=state.get("walks", 0) + 1,
            )
            self._save(db, scene, state)
            if state["walks"] % WALKS_PER_TICK == 0 and not story.ending:
                adventure.combat(db, scene, f"walk:{message_id}")
        return False


HANDS_BUSY = "Yanındaki kişinin eli hâlâ işte. O bitirmeden kimse yerinden ayrılmıyor."


def found(state, at) -> list[str]:
    return list(state.get("found", {}).get(at, ()))


def gives_away(turn, text) -> bool:
    """DM, oyuncunun gözünden kaçan ayrıntının aslını söylüyor mu? Dolaylı iz ve oyuncunun kendi tahmini serbesttir."""
    seen = turn.vision
    if not seen or not seen.get("place_id"):
        return False
    details = vision_of(turn.scene)["places"][seen["place_id"]]["details"]
    asked, told = words(turn.action), words(text)
    return any(
        _match(item["tell"], told) and not _match(item["tell"], asked)
        for item in details
        if item["id"] not in seen["found_ids"]
    )


def _seen(thing, story) -> bool:
    return "if_not" not in thing or not getattr(story, thing["if_not"])


# ------------------------------------------------------------------ model susunca


def reply(turn) -> str | None:
    """Kişinin yazılı sözü: sorulana değen, masada henüz duyulmamış olan. Yoksa None."""
    seen = turn.vision
    if not seen or turn.combat or turn.intent.attack:
        return None
    book = vision_of(turn.scene)
    phrase, target = words(turn.action), turn.intent.target_id
    if seen.get("kendi_yolu"):
        lines = book["off"]["go" if turn.action.strip().startswith(seen["kendi_yolu"][:40]) else "stay"]
        return next((line for line in lines if line not in turn.heard), lines[len(turn.heard) % len(lines)])
    present = seen["people_ids"]
    talk, chat = book["talk"], book["small_talk"]
    if seen["ending_id"]:
        talk, chat = {}, book["after"][seen["ending_id"]]["talk"]
    if target not in present:
        target = None
        if seen["meeting_id"] and not MINE.search(phrase):
            lines = next(m["talk"] for m in book["meet"] if m["id"] == seen["meeting_id"])
            return next((line for line in lines if line not in turn.heard), None)
        near = [npc for npc in present if npc in talk or npc in chat]
        named = next((npc for npc in near if _match(npc.split("_")[-1] + r"\w*", phrase)), None)
        if named or len(near) == 1:
            target = named or near[0]
    if target is None or target in turn.fallen_npcs:
        return None
    lines = [item["text"] for item in talk.get(target, ()) if _match(item["stems"], phrase)]
    return next((line for line in (*lines, *chat.get(target, ())) if line not in turn.heard), None)
