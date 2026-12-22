"""Hayal gücü ekranı: masanın durduğu yer, orada görülen ve duyulan, oradan çıkan yollar.

Oyuncu "etrafıma bakıyorum" deyince yalnız görüleni ve duyulanı alır; ipucu, görev ya da seçenek listesi yoktur.
Yürümek, bakmak ve dinlemek yazılı metinle anında karşılanır: model beklenmez, kota harcanmaz. Konuşma DM'indir;
DM aynı yeri, aynı kişileri ve aynı sesleri bilir (``context``), susarsa kişilerin yazılı sözleri sürer (``reply``).

Metinler ``WORLDS/vaelthar/VISIONS.json`` içindedir, oyuncuya açıktır, DM sırrı yazılmaz. Masanın yeri
``chapter_runs`` kaydında ``vision`` anahtarında durur: yeni tablo yoktur, silme ve yedek onu zaten kapsar.
Masa birlikte yürür; oyuncular ayrı yerlere dağılamaz.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from openings import opening_for, opening_id
from player_intent import entity_mentions, resolve, scene_entities
from reflex import words
from turn_notes import LOOKS_AROUND

#: Yer değiştirince birinin karşıya çıkması: gizli d20 bu sayıyı geçmezse.
MEETING_ON = 7
#: Kaç yürüyüşte bir zaman ilerler (macera baskısı bir artar).
WALKS_PER_TICK = 4

_STEP = r"(?:gid|gir|in|cik|don|gec|yuru|ilerl|tirman|kos|var|yonel)"
MOVE = re.compile(rf"\b{_STEP}(?:[iu]?yor(?:um|uz)|[iu]?y(?:om|oz)|eyim|ayim|elim|alim|uyelim|eyelim)\b")
LISTEN = re.compile(r"\b(?:dinli\w*|dinle\w*|kulak (?:ver|kabart)\w*|ne(?:ler)? (?:\w+ )?duy\w*|(?:hangi|ne) ses\w*)\b")
LOOK = re.compile(r"\b(?:bak(?:iyor|ay|al)\w*|incel\w*|goz (?:at|gezdir)\w*|suz(?:uyor)\w*|yokl\w*|dokun\w*)\b")
WHERE = re.compile(r"\b(?:nerede?(?:y|s)\w*|neresi\w*)\b")
QUOTED = re.compile(r"[\"“‘][^\"”’]*[\"”’]")
BACK = re.compile(r"\bgeri(?:ye)?\b")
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


def _variant(place: dict, key: str, story):
    """Macera ilerleyince değişen metin (``arrive_if``, ``sight_if``)."""
    return next((text for step, text in place.get(f"{key}_if", {}).items() if getattr(story, step)), place[key])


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
        if story.ending:
            return book["endings"][story.ending]["at"]
        return state.get("at", book["start"])

    def _story(self, db, scene):
        row = self.store.adventure._row(db, scene)
        return self.store.adventure.read(row) if row else None

    # --- kim nerede ---------------------------------------------------------------------------
    def away(self, db, scene) -> frozenset | None:
        """Açılışın kişilerinden şu an bulunulan yerde olmayanlar; ekran yoksa None."""
        book, story = vision_of(scene), None
        if book:
            story = self._story(db, scene)
        if story is None:
            return None
        at = self._at(book, self._state(db, scene), story)
        everyone = {person["id"] for place in book["places"].values() for person in place["people"]}
        return frozenset(everyone - {p["id"] for p in book["places"][at]["people"] if _holds(p, story)})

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
            if story is None:
                return None
            state = self._state(db, scene)
            gone = self.store.captives.down(db, scene) | self.store._visible_deaths(db, scene)
        at = self._at(book, state, story)
        place = book["places"][at]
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
            "ways": []
            if story.ending
            else [{key: way[key] for key in ("label", "x", "y", "say")} for way in place["ways"]],
            "people": []
            if story.ending
            else [
                {
                    "name": person["name"] if person["name"] in heard else person.get("label", person["name"]),
                    "x": person["x"],
                    "y": person["y"],
                }
                for person in people
            ],
            "hears": [] if story.ending else [h for h in place["hears"] if _holds(h, story)],
            "meeting": {key: meeting[key] for key in ("name", "art")} if meeting else None,
        }

    def context(self, scene) -> dict | None:
        """DM'in bildiği: oyuncunun ekranındakinin aynısı, fazlası değil."""
        now = self._now(scene)
        if now is None or now[1].ending:
            return None
        _, story, _, at, place, people, meeting = now
        return {
            "yer": place["name"],
            "place_id": at,
            "gorunen": " ".join(_variant(place, "sight", story)),
            "duyulan": [item["text"] for item in place["hears"] if _holds(item, story)],
            "buradaki_kisiler": [person["name"] for person in people],
            "people_ids": [person["id"] for person in people],
            "yollar": [way["label"] for way in place["ways"]],
            "karsilasma": meeting["text"] if meeting else None,
            "meeting_id": meeting["id"] if meeting else None,
        }

    # --- oyuncu sözü --------------------------------------------------------------------------
    def turn(self, scene, player, message_id, text) -> bool:
        """Yürüme, bakma, dinleme ve bu yerin açık hamleleri. True: masaya cevap yazıldı, DM ayrıca konuşmaz."""
        now = self._now(scene)
        if now is None or now[1].ending:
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
        if (step == "signal") if speaking else firm:
            if step and not getattr(story, step, False):
                if book["needs"][step] and at not in book["needs"][step]:
                    return tell(book["elsewhere"][step])
                _, risk, line = next(move for move in opening_for(scene)["moves"].values() if move[0] == step)
                # Nöbetçi yukarıda, kapı açıksa merdiven zar istemez; değilse macera kuralı riski geri koyar.
                return tell(line, (step, "safe" if step == "extract" else risk, False))
        if firm and MOVE.search(phrase):
            to = self._destination(book, state, at, phrase, entities)
            if to and to != at:
                return self._walk(
                    scene, player, message_id, book, to, alone=len(DECLARED.findall(phrase)) < 2, text=text
                )
        if speaking:
            return False
        if WHERE.search(phrase):
            return tell(f"{opening_for(scene)['title']}, {place['name'].lower()}. {_variant(place, 'sight', story)[0]}")
        thing = next((t for t in place["things"] if _match(t["stems"], phrase) and _seen(t, story)), None)
        if thing and LOOK.search(phrase) and firm:
            return tell(thing["text"])
        if LISTEN.search(phrase):
            return tell(self._sounds(place, story))
        if LOOKS_AROUND.search(phrase) or (firm and LOOK.search(phrase) and not entity_mentions(spoken, entities)):
            return tell(self._look(scene, book, at, story))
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

    def _look(self, scene, book, at, story) -> str:
        place = book["places"][at]
        layers = _variant(place, "sight", story)
        with self.store._transaction(write=True) as db:
            state = self._state(db, scene)
            looks = state.setdefault("looks", {})
            count = looks.get(at, 0)
            looks[at] = count + 1
            self._save(db, scene, state)
        if count >= len(layers):
            return f"{book['nothing'][count % len(book['nothing'])]} {self._sounds(place, story)}"
        return f"{layers[count]} {self._sounds(place, story)}" if count == 0 else layers[count]

    # --- yürümek ------------------------------------------------------------------------------
    @staticmethod
    def _destination(book, state, at, phrase, entities) -> str | None:
        """Sözün gösterdiği yer: buradan çıkan bir yol, bilinen bir yer ya da birinin yanı."""
        places, ways = book["places"], book["places"][at]["ways"]
        known = {at, *state.get("visited", ()), *(way["to"] for way in ways)}
        named = next((key for key, place in places.items() if key != at and _match(place["stems"], phrase)), None)
        if named in known:
            return named
        if BACK.search(phrase) and state.get("from"):
            return state["from"]
        person = next(iter(entity_mentions(phrase, entities)), None)
        if person:
            beside = next((key for key in known if any(p["id"] == person.id for p in places[key]["people"])), None)
            if beside:
                return beside
        return next((way["to"] for way in ways if _match(way["stems"], phrase)), None)

    def _walk(self, scene, player, message_id, book, to, *, alone, text) -> bool:
        """Masa yeni yere geçer. ``alone``: söz yalnız yürümekse cevap budur; değilse DM kalanına cevap verir."""
        adventure = self.store.adventure
        with self.store._transaction(write=True) as db:
            row, state = adventure._row(db, scene), self._state(db, scene)
            pending = json.loads(row["pending"]) if row["pending"] else None
            if pending and pending["player"] != player:
                line = "Yanındaki kişinin eli hâlâ işte. O bitirmeden kimse yerinden ayrılmıyor."
                adventure._say(db, scene, f"walk:{message_id}", line)
                return True
            adventure.cancel_pending(db, scene, player)
            place, story = book["places"][to], self._story(db, scene)
            visited = state.setdefault("visited", [book["start"]])
            line = place["again"] if to in visited else _variant(place, "arrive", story)
            state["from"] = state.get("at", book["start"])
            state["at"], state["meeting"] = to, None
            if to not in visited:
                visited.append(to)
            state["walks"] = state.get("walks", 0) + 1
            met = state.setdefault("met", [])
            meeting = next((m for m in book["meet"] if to in m["at"] and m["id"] not in met), None)
            if meeting and self.store._roll_d20() <= MEETING_ON:
                met.append(meeting["id"])
                state["meeting"] = meeting["id"]
                line = f"{line}\n\n{meeting['text']}"
            self._save(db, scene, state)
            adventure._say(db, scene, f"walk:{message_id}", line)
            if state["walks"] % WALKS_PER_TICK == 0:
                adventure.combat(db, scene, f"walk:{message_id}")
        return alone and not QUOTED.search(text)


DECLARED = re.compile(r"\b\w+yor(?:um|uz)\b")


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
    present = seen["people_ids"]
    if target not in present:
        target = None
        if seen["meeting_id"] and not DECLARED.search(phrase):
            lines = next(m["talk"] for m in book["meet"] if m["id"] == seen["meeting_id"])
            return next((line for line in lines if line not in turn.heard), None)
        near = [npc for npc in present if npc in book["talk"]]
        named = next((npc for npc in near if _match(npc.split("_")[-1] + r"\w*", phrase)), None)
        if named or len(near) == 1:
            target = named or near[0]
    if target is None or target in turn.fallen_npcs:
        return None
    lines = [item["text"] for item in book["talk"].get(target, ()) if _match(item["stems"], phrase)]
    return next((line for line in (*lines, *book["small_talk"].get(target, ())) if line not in turn.heard), None)
