"""Hayal gücü ekranı: masanın durduğu yer, orada görülen ve duyulan, oradan çıkan yollar.

Oyuncu "etrafıma bakıyorum" deyince yalnız görüleni ve duyulanı alır; ipucu, görev ya da seçenek listesi yoktur.
Yürümek, bakmak ve dinlemek yazılı metinle anında karşılanır: model beklenmez, kota harcanmaz. Konuşma DM'indir;
DM aynı yeri, aynı kişileri ve aynı sesleri bilir (``context``), susarsa kişilerin yazılı sözleri sürer (``reply``).

Metinler ``WORLDS/vaelthar/VISIONS.json`` içindedir, oyuncuya açıktır, DM sırrı yazılmaz. Masanın yeri
``chapter_runs`` kaydında ``vision`` anahtarında durur: yeni tablo yoktur, silme ve yedek onu zaten kapsar.

Herkes kendi yerindedir (``where``). Bir söz ve cevabı yalnız o yerdekilerin akışına girer (``overhear``); bakmanın,
dinlemenin ve yürümenin cevabı yalnız bakana, dinleyene, yürüyene gelir. "İniyoruz" diyen yalnız kendi yerini
değiştirir; arkadaşı kendi sözüyle yürür ya da onu takip eder. Birinin yanına adıyla gidilir.

Bakmak zar ister: her yerin kolaydan zora beş ayrıntısı vardır, zar kaçının açıkça görüleceğini belirler. Kalanı
yalnız dolaylı izdir (``hint``); aslı tarayıcıya gitmez. Oyuncu izin üstüne giderse ayrıntı zarsız açılır.

Açılıştan sonraki bölümün küçük yeri de (``chapter_book.nook_for``) aynı kurallarla oynanır: tek resim, tek oda,
beş ayrıntı; hazır hamle ve hazır replik yoktur, orayı ve oradaki kişileri DM anlatır.

Hazır yerler sınır değildir. Oyuncu kendi yolunu söylerse (çalıların arası, pencere, kaleden çıkmak) masa ``off``
durumuna geçer: ekran o yerin karanlığına çekilir, orayı DM kurar. Bilinen bir yerin adını söyleyince oraya dönülür.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from chapter_book import book_keys, nook_for
from elsewhere import picture
from openings import opening_for, opening_id
from player_intent import entity_mentions, possible_guests, resolve, scene_entities
from reflex import words
from turkish_speech import MINE
from turn_notes import LOOKS_AROUND

from seats import LABELS as SEAT_LABELS

#: Yer değiştirince birinin karşıya çıkması: gizli d20 bu sayıyı geçmezse.
MEETING_ON = 7
#: Kaç yürüyüşte bir zaman ilerler (macera baskısı bir artar).
WALKS_PER_TICK = 4
#: Oyuncunun kendine ait olan durum; eski kayıtta masa birlikteydi ve bunlar en üstte dururdu.
OWN = (
    "at",
    "from",
    "off",
    "off_at",
    "door",
    "meeting",
    "ended",
    "visited",
    "visited_after",
    "found",
    "looks",
    "walks",
    "since",
)

_STEP = (
    r"(?:gid|git|gir|in|cik|don|gec|yuru|ilerl|tirman|kos|var|yonel|atl|sap|dal|sivis|suzul|surun|ayril|uzaklas|dolan)"
)
#: "iniyorum", "indim", "inicem", "ineyim": konuşurken söylenen bütün biçimler (turkish_speech.MINE ile aynı kapsam).
MOVE = re.compile(
    rf"\b{_STEP}(?:[iu]?yo(?:rum|ruz|m|z)|[dt][iu][mk]|y?[iu]?c[ae][mz]|y?[ae]c[ae](?:[mz]|g[iu][mz])|y?[ae]y[iu]m|y?[ae]l[iu]m)\b"
    r"|\b(?:yol(?:a|dan|uma|umuza)|patikadan|ileri(?:ye)?) devam (?:ed|et)\w*"
    r"|\b(?:karanlig|golge|sis|agac|cali)\w*(?: arasina)? karis(?:iyo|ti[mk]|ac|ay|al)\w*"
)
#: Yer olmayan şey: söz, karar, fikir, konu. Ondan dönmek ya da ona geçmek yürümek değildir.
_IDEA = (
    r"(?:soz|yemin|ant|vaat|vaad|karar|fikir|fikr|dusunce|inanc|niyet|plan|iddia|inat|inad|gorus|tutum|tavir|tavr|teklif|"
    r"anlasma|ittifak|dava|ilke|prensip|sart|israr|itiraz|umut|umud|hayal|ruya|uyku|ofke|hirs|hata|konu|mevzu|mesele|soru|sohbet|laf)"
)
_OWNED = r"(?:l[ae]r)?(?:[iu]?m[iu]z|[iu]?n[iu]z|[iu]?m|[iu]?n|s?[iu])?"
_FROM_IDEA, _TO_IDEA = rf"\b{_IDEA}{_OWNED}n?[dt][ae]n", rf"\b{_IDEA}{_OWNED}[ny]?[ae]"
_GENTLY = r"(?:(?:ben|biz|artik|simdi|hemen|geri|tamamen|sonunda|de|da|vazgecip|cayip|cekilip) )*"
#: Araya yer adı girerse hareket gerçektir: "kararımdan vazgeçip sura çıkıyorum".
FIGURATIVE = re.compile(
    rf"{_FROM_IDEA} {_GENTLY}{_STEP}\w*|{_TO_IDEA} {_GENTLY}(?!git|gid|yuru|kos|yonel|ilerl){_STEP}\w*"
    # "Dönüyorum sözümden"; "sura çıkıyorum, sözümden dönmüyorum" ise yürür.
    rf"|\bdon(?:uyo(?:rum|ruz|m|z)|du[mk]) {_FROM_IDEA}\b(?! \w*(?:yo(?:rum|ruz|m|z)|[dt][iu][mk])\b)"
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
REPORTED = re.compile(r"\b(?:dedi|demedi|diyen|demis|diyor(?!u[mz]\b)|soyledi|sordu)\w*\b")
BACK = re.compile(r"\bgeri(?:ye)?\b")
#: "Pencereden", "çalıların arasından", "kaleden": hazır yollarda olmayan bir çıkış noktası.
OUT_OF = re.compile(
    r"\b(?!(?:bura|ora|sura|nere|yeni|bir|ani|once|simdi|erken|tekrar|acele|kimse|ne|kapi|yol|yolun|yagmur|soguk|ruzgar"
    r"|on|icin|coktan|gercek|asker\w*|nobetci\w*|adam\w*|kadin\w*)(?:d|t)[ae]n\b)\w{2,}(?:dan|den|tan|ten)\b"
)
PARTING = re.compile(r"\byanindan ayril\w*")
#: Yerinden ayrılmadan yapılan hareket: birinin karşısına geçmek, ateşin başına çökmek.
NEARBY = re.compile(
    r"\b(?:one|karsi\w*|yan(?:i|lari)na|basina|onune|altina|dibine|kenarina|arkasina|kose\w*|ortaya|ortasina|ates\w*|asker\w*"
    r"|nobetci\w*|cocu\w*|kiz\w*|kadin\w*|adam\w*|marangoz\w*)\b"
)
#: Az önce buradan çıkan arkadaşın peşinden gitmek.
DECLINES_FOLLOW = re.compile(
    r"\b(?:(?:gel|git|gir|in|cik|don|takip et)m(?:[iu]yo(?:rum|ruz|m|z)|[ae]y[ae]c[ae]g[iu][mz]|"
    r"[ae]k istemiyo(?:rum|ruz|m|z))|kaliyo(?:rum|ruz|m|z)|kalmak istiyorum|vazgecti[mk])\b"
)
FOLLOW = re.compile(
    r"\b(?:(?:pes|arka|ard)(?:in|lar)\w*d[ae]n|(?:ben|biz) de (?:gel|in|cik|gir)\w*|bekle\w* (?:ben(?:i)? )?(?:de )?gel\w*|"
    r"(?:onu|onlari|seni|sizi) takip ed\w*)\b"
)
#: Ayrı yerdeki arkadaşlara dönmek; adıyla da gidilir.
FRIENDS = re.compile(r"\b(?:arkadas|yoldas|bizimkiler|digerler|oteki(?:ler)?|grub|grup)\w*\b")
BESIDE = re.compile(r"\b(?:yan(?:i|lari)na|yanina|bul\w*|don\w*|gid\w*|git\w*)\b")
OFF_NAME = "Yolun dışı"
#: "Arkadaşım nerede, kiminle ne konuşuyor": ayrı yerdeki oyuncu soruluyor.
FRIEND_ASKED = re.compile(r"\b(?:arkadas(?:im|lar)\w*|yoldas\w*|bizimkiler\w*|digerleri\w*|otekiler\w*)\b")
WHEREABOUTS = re.compile(
    r"\b(?:ner(?:e)?de(?:ler|dir)?|buralarda|burada m[iu]\w*|kiminle|kimle|ne halde\w*|iyi mi|hayatta mi|napiyo(?:r|lar|rlar)?|"
    r"ne (?:yapiyo|konusuyo|diyo)(?:r|lar|rlar)?|(?:gor|duy)(?:uyor|ebil|unuyor)\w*)\b"
)
#: Yanındaki arkadaşa gördüğünü anlatmak ya da sormak ("ne gördün?"): bu oyuncuların konuşmasıdır, DM araya girmez.
SHARING = re.compile(
    r"\b(?:ne(?:ler)? (?:gor|duy)d(?:un|unuz)|ne(?:ler)? oldu|neredeydin(?:iz)?|anlat(?:sana|sanize|bakalim|iyorum|ayim|acagim)?|"
    r"(?:gor|duy)d(?:um|uk)|konus(?:tum|tuk)|tanis(?:tim|tik)|ogren(?:dim|dik)|soz verdi[mk])\b"
)
TELLING = re.compile(r"\b(?:anlat|soyl)\w*|\b\w+[dt][iu][mk]\b")
#: Buluşmadan sonra bu kadar söz boyunca ad anmadan anlatılan da arkadaşadır.
CATCHING_UP = 4
#: Ayrılığın anılmaya değmesi için birinin duyup ötekinin duymadığı DM satırı.
WORTH_TELLING = 3
#: Hamle sayılmayan küçük davranışlar: her birinin bulunulan yere göre yazılı karşılığı vardır (``gestures``).
GESTURES = (
    (
        "neden",
        re.compile(
            r"\bne isimiz var\b|\b(?:neden|niye|nicin) (?:buraday|buraya gel|geldi)\w*|\bburaya (?:neden|niye|nicin)\b"
        ),
    ),
    (
        "bikkin",
        re.compile(
            r"\b(?:sikil(?:di|iyo)\w*|sikici\w*|bana ne|umurumda\w*|bos ?ver\w*|bikt\w*|yeter|of+|uf+|puf+|sacma\w*|"
            r"uykum geldi|esn(?:iyo|edi)\w*|omuz silk\w*|simdi ne ol\w*|ne bicim)\b"
        ),
    ),
    (
        "ses",
        re.compile(
            r"\b(?:ot(?:uyo|tu)\w*|(?:bagir|haykir|kisne|mele|havl|ulu|miyavl|hirl|anir)\w*|sarki\w*|turku\w*|ninni\w*|islik\w*|"
            r"kahkaha\w*|gul(?:uyo|du)\w*|agl(?:iyo|ama)\w*|alkis\w*|dans\w*|zipl\w*|hopl\w*|takla\w*|taklid\w*)\b"
        ),
    ),
    (
        "beden",
        re.compile(
            r"\b(?:acik(?:ti|iyo)\w*|ac(?:im|iz)|susa(?:di|mis)\w*|usu(?:yo|du)\w*|isin(?:iyo|di)\w*|isit(?:iyo|ti)\w*|yemek\w*|icecek\w*)\b"
        ),
    ),
    (
        "dinlenme",
        re.compile(
            r"\b(?:otur|uzan|yat|dinlen|bekl|yaslan|kestir|comel)(?:iyo|uyo|di|du|ti|ayim|eyim|aca|ece)\w*|\buyu(?:yo|du|ya)\w*|\bcok(?:uyo|tu|up)\w*"
        ),
    ),
    (
        "kisa",
        re.compile(
            r"^(?:evet|hayir|tamam\w*|olur|olmaz|peki|yok|var|ok|hi+|hm+|him+|e+|he|aynen|sey|neyse|eyvallah|bilmem|belki|)$"
        ),
    ),
)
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
    if choice := getattr(story, "choice", None):
        return {**place, "things": [], "details": [], **place["after"][choice]}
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
    def _own(state, player) -> dict:
        """Bu oyuncunun durumu. Hiç yürümemiş koltuk masanın ortak (eski) yerindedir."""
        return {key: state[key] for key in OWN if key in state} | state.get("where", {}).get(player, {})

    @classmethod
    def _today(cls, state, player, story) -> dict:
        """Oyuncunun durumu, macera bitince yeniden kurulan sabahla: yolun dışındaki de avluda uyanır."""
        own = cls._own(state, player)
        if story.ending and own.get("ended") != story.ending:
            own.update(off=None, meeting=None, door=None)
        return own

    def _keep(self, db, scene, state, player, own):
        state.setdefault("where", {})[player] = own
        self._save(db, scene, state)

    def _seats(self, db, scene) -> tuple[str, ...]:
        row = db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()
        return tuple(json.loads(row["visible_to"])) if row else ()

    @staticmethod
    def _at(book, state, story) -> str:
        if story.ending and state.get("ended") != story.ending:
            return book["endings"][story.ending]["at"]
        return state.get("at", book["start"])

    def _story(self, db, scene):
        row = self.store.adventure._row(db, scene)
        return self.store.adventure.read(row) if row else None

    def _ground(self, db, scene):
        """Masanın bastığı yer: (kitap, macera durumu). Ekran yoksa (None, None).

        Sonraki bölümün yerinde macera çoktan bitmiştir; orada durumu yalnız bölümün kararı değiştirir."""
        if not _has_screen(scene):
            return None, None
        whole = self.store.chapters._load(db, scene)
        if whole.get("there"):
            book = nook_for(self.store.chapters.key(scene, whole))
            return (book, SimpleNamespace(ending="", pressure=0, choice=whole.get("choice"))) if book else (None, None)
        book = vision_of(scene)
        story = self._story(db, scene) if book else None
        return (book, story) if story else (None, None)

    @staticmethod
    def _travellers(scene) -> set[str]:
        """Masayla yola çıkabilen kişiler; hangisinin geldiğini ``chapters.absent`` bilir."""
        kinds = ("companion_", "opponent_", "worker_", "rescuer_")
        return {entity.id for entity in scene_entities(scene, False) if entity.id.startswith(kinds)}

    # --- kim nerede ---------------------------------------------------------------------------
    def away(self, db, scene, player=None) -> frozenset | None:
        """Bu oyuncunun yanında olmayan kişiler; ekran yoksa None. ``player`` yoksa hiçbir oyuncunun yanında olmayanlar."""
        book, story = self._ground(db, scene)
        if book is None:
            return None
        state = self._state(db, scene)
        everyone = {person["id"] for place in book["places"].values() for person in place["people"]}
        seats = self._seats(db, scene)
        met = set()
        for seat in (player,) if player in seats else seats:
            own = self._today(state, seat, story)
            if not own.get("off"):
                met |= {p["id"] for p in _place(book, self._at(book, own, story), story)["people"] if _holds(p, story)}
        if book.get("small") and player in seats and self._today(state, player, story).get("off"):
            back = self.store.chapters.returned(db, scene)
            everyone |= self._travellers(scene) | (
                {back["id"]} if back else set()
            )  # tek başına çıkanın yanında yol arkadaşı da yoktur
        return frozenset(everyone - met)

    def strayed(self, db, scene, player) -> bool:
        """Oyuncu hazır yerin dışında mı?"""
        book, story = self._ground(db, scene)
        return bool(book and self._today(self._state(db, scene), player, story).get("off"))

    def _spot(self, book, state, story, seat):
        own = self._today(state, seat, story)
        return self._at(book, own, story), own.get("off")

    def near(self, db, scene, player) -> tuple[str, ...]:
        """Oyuncunun yanındaki koltuklar, kendisi dahil. Ekran yoksa bütün masa yan yanadır."""
        seats = self._seats(db, scene)
        book, story = self._ground(db, scene)
        if book is None or player not in seats:
            return seats
        state = self._state(db, scene)
        here = self._spot(book, state, story, player)
        return tuple(seat for seat in seats if self._spot(book, state, story, seat) == here)

    # --- ayrılmak ve buluşmak -------------------------------------------------------------------
    def _drift(self, book, state, story, before, movers, message_id) -> list[tuple[str, str, dict]]:
        """Yürüyüşten sonra kim kimden ayrıldı, kim kime kavuştu. Dönen: (oyuncu, arkadaşı, ayrılık kaydı)."""
        after = {seat: self._spot(book, state, story, seat) for seat in before}
        apart, met = state.setdefault("apart", {}), []
        for seat, spot in after.items():
            name = OFF_NAME if spot[1] else book["places"][spot[0]]["name"]
            mine = apart.setdefault(seat, {})
            for friend in after:
                if friend == seat:
                    continue
                if before[seat] == before[friend] and spot != after[friend]:
                    mine[friend] = {"from": message_id, "places": [name]}
                elif spot == after[friend]:
                    entry = mine.pop(friend, None)
                    if entry and before[seat] != before[friend]:
                        met.append((seat, friend, entry))
                elif friend in mine and seat in movers and name not in mine[friend]["places"]:
                    mine[friend]["places"].append(name)
        return met

    def _reunite(self, db, scene, message_id, book, met):
        """Ayrılan arkadaşlar buluştu: her biri yalnız kendi gördüğünün hatırlatmasını alır, ötekinin neyi yaşadığı söylenmez."""
        from rules_room import character_name

        whole = self.store.chapters._load(db, scene)
        party = self.store.rules._party(db, scene)
        lines = {
            row["id"]: row["author"]
            for row in db.execute("SELECT id, author FROM table_messages WHERE scope=?", (json.dumps(scene),))
        }
        spoken = set(lines.values())
        at, off = (
            self._spot(book, self._state(db, scene), self._ground(db, scene)[1], met[0][0]) if met else (None, None)
        )
        here = OFF_NAME if off else at and book["places"][at]["name"]

        def lived(seat, other, since):
            return sum(
                lines.get(int(key)) == "dm" and int(key) > since and seat in seats and other not in seats
                for key, seats in whole.get("heard", {}).items()
            )

        for seat in dict.fromkeys(seat for seat, _, _ in met):
            pairs = [
                (friend, entry)
                for who, friend, entry in met
                if who == seat
                and {seat, friend} <= spoken & set(party)
                and lived(seat, friend, entry["from"]) + lived(friend, seat, entry["from"]) >= WORTH_TELLING
            ]
            if not pairs:
                continue
            friend = " ve ".join(character_name(party, name) for name, _ in pairs)
            since = min(entry["from"] for _, entry in pairs)
            # Şimdi ikisinin de durduğu yer anlatılacak bir şey değildir.
            places = dict.fromkeys(
                _lower(place)
                for name, entry in pairs
                if lived(seat, name, entry["from"])
                for place in entry["places"]
                if place != here
            )
            line = book["reunion"]["story" if places else "blank"].format(friend=friend, places=", ".join(places))
            if self.store.deeds.vowed(db, scene, seat, since, [name for name, _ in pairs]):
                line += " " + book["reunion"]["vow"]
            if not any(line in told["text"] for told in self.store._lines(db, scene, seat)):
                self.store.adventure._say(db, scene, f"met:{message_id}:{seat}", line, seats=(seat,), own=True)
            state = self._state(db, scene)
            state.setdefault("caught_up", {})[seat] = message_id
            self._save(db, scene, state)

    def _between_friends(self, scene, player, message_id, phrase, intent) -> bool:
        """Söz yanındaki arkadaşa mı? Oyuncuların kendi konuşmasına DM cevap vermez; ikisi de satırı görür."""
        near = [seat for seat in self.company(scene, player) if seat != player]
        if not near:
            return False
        with self.store._transaction() as db:
            party, state = self.store.rules._party(db, scene), self._state(db, scene)
            if any(seat in party and _hails(phrase, party[seat], seat) for seat in near):
                return not MINE.search(TELLING.sub(" ", phrase))
            met = state.get("caught_up", {}).get(player)
            if met is None or intent.kind == "npc_speech" or intent.target_id or not SHARING.search(phrase):
                return False
            return self.store.deeds._since(db, scene, player, met) <= CATCHING_UP and not MINE.search(
                TELLING.sub(" ", phrase)
            )

    def company(self, scene, player) -> tuple[str, ...]:
        with self.store._transaction() as db:
            return self.near(db, scene, player)

    def standing(self, db, scene, player) -> set[str]:
        """Oyuncunun durduğu yerdeki kişiler."""
        (book, story), state = self._ground(db, scene), self._state(db, scene)
        at, off = self._spot(book, state, story, player)
        gone = self.store.captives.down(db, scene) | self.store._visible_deaths(db, scene)
        if book.get("small"):
            gone |= self.store.chapters.absent(db, scene, player)
        return set() if off else {p["id"] for p in _place(book, at, story)["people"] if _holds(p, story)} - gone

    def present(self, scene, player) -> list[str] | None:
        """Oyuncunun yanındaki kişiler; hayal gücü ekranı yoksa None."""
        now = self._now(scene, player)
        return None if now is None else [person["id"] for person in now[5]]

    def ripple(self, db, scene, seat, step, success) -> str:
        """Başka yerde olan işin bu koltuğun durduğu yere ulaşan sesi; ulaşmıyorsa boş."""
        book, story = self._ground(db, scene)
        if book is None:
            return ""
        at, off = self._spot(book, self._state(db, scene), story, seat)
        return "" if off else book["ripples"].get(step, {}).get("done" if success else "failed", {}).get(at, "")

    # --- kim duydu ----------------------------------------------------------------------------
    def overhear(self, db, scene, message_id, seats, *, own=False):
        """Satırı yalnız ``seats`` duydu. Herkes duyduysa kayıt tutulmaz. ``own``: yanında biri varken yalnız o gördü."""
        everyone = self._seats(db, scene)
        if not set(everyone) - set(seats):
            return
        whole = self.store.chapters._load(db, scene)
        whole.setdefault("heard", {})[str(message_id)] = sorted(seats)
        if own:
            whole.setdefault("own", []).append(message_id)
        self.store.chapters._save(db, scene, whole)

    def unheard(self, db, scene, viewer) -> set[int]:
        """Bu oyuncunun duymadığı satırların kimlikleri."""
        if viewer == "dm" or not _has_screen(scene):
            return set()
        heard = self.store.chapters._load(db, scene).get("heard", {})
        return {int(key) for key, seats in heard.items() if viewer not in seats}

    def own_lines(self, scene, player) -> set[int]:
        """Yanındaki arkadaşının görmediği, yalnız bu oyuncuya gelen satırlar."""
        with self.store._transaction() as db:
            whole = self.store.chapters._load(db, scene)
        return {line for line in whole.get("own", ()) if whole["heard"][str(line)] == [player]}

    def retire(self, scene, seat, alias, *, erase=False):
        """Koltuk boşaldı: yeni oturan, öncekinin yalnız gördüklerini okumaz; kendisi kapıdan girer."""
        with self.store._transaction(write=True) as db:
            whole = self.store.chapters._load(db, scene)
            self.store.interludes.retire(whole, seat, alias, erase=erase)
            if not _has_screen(scene):
                if whole:
                    self.store.deeds.retire(whole, seat, alias, erase=erase)
                    self.store.chapters._save(db, scene, whole)
                return
            whole["heard"] = {
                key: sorted({alias if name == seat else name for name in seats})
                for key, seats in whole.get("heard", {}).items()
            }
            whole.get("vision", {}).get("where", {}).pop(seat, None)
            whole.get("vision", {}).get("caught_up", {}).pop(seat, None)
            whole.get("vision", {}).get("apart", {}).pop(seat, None)
            for left in whole.get("vision", {}).get("apart", {}).values():
                left.pop(seat, None)
            self.store.deeds.retire(whole, seat, alias, erase=erase)
            self.store.chapters._save(db, scene, whole)

    def _people(self, place, story, scene) -> list[dict]:
        names = {entity.id: entity.name for entity in (*scene_entities(scene, False), *possible_guests(scene))}
        return [{**p, "name": p.get("name") or names[p["id"]]} for p in place["people"] if _holds(p, story)]

    # --- ekran ve DM ---------------------------------------------------------------------------
    def _now(self, scene, player):
        with self.store._transaction() as db:
            book, story = self._ground(db, scene)
            if book is None:
                return None
            state = self._today(self._state(db, scene), player, story)
            gone = self.store.captives.down(db, scene) | self.store._visible_deaths(db, scene)
            left = self.store.chapters.absent(db, scene, player) if book.get("small") else frozenset()
            back = self.store.chapters.returned(db, scene) if book.get("small") else None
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
        people = [person for person in self._people(place, story, scene) if person["id"] not in gone | left]
        if book.get("small"):
            # Yol arkadaşları da yanındadır, ama resimde yerleri yoktur: ekranda adları yazmaz.
            came = self._travellers(scene) - left - gone
            if back:
                came |= {back["id"]} - left - gone
            around = {e.id: e.name for e in (*scene_entities(scene, False), *possible_guests(scene)) if e.id in came}
            spot = {key: back[key] for key in ("label", "x", "y")} if back else {}
            people += [
                {"id": npc, "name": name, **(spot if back and npc == back["id"] else {})}
                for npc, name in around.items()
            ]
        meeting = next((m for m in book["meet"] if m["id"] == state.get("meeting") and not story.ending), None)
        return book, story, state, at, place, people, meeting

    def screen(self, scene, player, told=()) -> dict | None:
        """Oyuncunun ekranı. ``told``: okuduğu DM satırları; adı duyulmamış kişi görünüşüyle anılır."""
        now = self._now(scene, player)
        if now is None:
            return None
        book, story, state, at, place, people, meeting = now
        heard = " ".join(told)
        outside = self._outside(scene, state) if state.get("off") else None
        return {
            "place": at,
            "name": outside["name"] if outside else place["name"],
            "art": outside["art"] if outside else place["art"],
            #: Dışarının kendi resmi var: ekran kararmaz.
            "framed": bool(outside),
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
                if "x" in person
            ],
            #: Yanındaki ve başka yerdeki arkadaşlar; nerede oldukları yazmaz.
            "beside": [seat for seat in self.company(scene, player) if seat != player],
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

    def _outside(self, scene, state) -> dict | None:
        """Dışarının resmi: yola çıkış sözüne ve DM'in ona verdiği cevaba göre. Sonraki sözler resmi değiştirmez."""
        with self.store._transaction() as db:
            row = self.store.turn_reply(db, scene, state.get("off_at"))
        return picture(state["off"], row["text"] if row else "", opening_for(scene)["region"])

    def context(self, scene, player) -> dict | None:
        """DM'in bildiği: oyuncunun ekranındakinin aynısı, fazlası değil."""
        now = self._now(scene, player)
        if now is None:
            return None
        book, story, state, at, place, people, meeting = now
        friends = self._friends(scene, player)
        if state.get("off"):
            return friends | {
                "yer": None,
                "place_id": None,
                "kendi_yolu": state["off"],
                "hava": place.get("sky", "gece") if book.get("small") else "gece ve yağmur",
                "ayrildigi_yer": book["places"][at]["name"],
                "buradaki_kisiler": [],
                "people_ids": [],
                "meeting_id": None,
                "found_ids": [],
                "ending_id": story.ending or None,
            }
        known = found(state, at)
        return friends | {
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

    def _friends(self, scene, player) -> dict:
        """Masa dağıldıysa kimin yanında, kimin başka yerde olduğu; birlikteyken boş."""
        from rules_room import character_name

        near = self.company(scene, player)
        with self.store._transaction() as db:
            party = self.store.rules._party(db, scene)
        if player not in party or not set(party) - set(near):
            return {}
        return {
            "yanindaki_oyuncular": [character_name(party, seat) for seat in party if seat in near and seat != player],
            "baska_yerdeki_oyuncular": [character_name(party, seat) for seat in party if seat not in near],
        }

    # --- oyuncu sözü --------------------------------------------------------------------------
    def turn(self, scene, player, message_id, text) -> bool:
        """Yürüme, bakma, dinleme ve bu yerin açık hamleleri. True: masaya cevap yazıldı, DM ayrıca konuşmaz."""
        now = self._now(scene, player)
        if now is None:
            return False
        book, story, state, at, place, people, _ = now
        spoken = QUOTED.sub(" ", text)
        entities = self.store.chapters.entities(scene, player=player)
        intent = resolve(spoken, entities)
        if intent.kind in NOT_ACTING or intent.attack:
            return False
        phrase = words(spoken)
        firm = intent.kind != "question" and "?" not in spoken and not REPORTED.search(phrase)
        here = {person["id"] for person in people}

        def tell(line, move=None):
            # Bakanın gördüğü yalnız bakana gelir; hamleyi yanındakiler de görür.
            self.store.record_dm_decision(scene, player, message_id, line, None, move, private=move is None)
            return True

        if self._between_friends(scene, player, message_id, phrase, intent):
            return True
        # "Sözümden dönüyorum" oyuncuyu yerinden ayırmaz; aynı cümledeki gerçek hareket kalır.
        steps = " ".join(FIGURATIVE.sub(" ", words(clause)) for clause in re.split(r"[,.;:!]", spoken))
        joined = self._joins(scene, player, message_id, steps, spoken, book) if firm else None
        if joined is not None:
            return joined
        if intent.kind != "npc_speech" and (absent := self._absent(scene, player, phrase)):
            return tell(absent)
        if (
            book.get("small")
            and state.get("off")
            and at == book["start"]
            and self.store.chapters.calls_back(scene, spoken, text, intent.kind)
        ):
            self._return(scene, player)
            return False
        missing = self._missing(intent, phrase, entities, here)
        if missing:
            return tell(f"{missing} {self._fresh(scene, player, book['missing'])}")
        if book.get("small") and not state.get("off") and self.store.chapters.claims(scene, spoken, text, intent.kind):
            return False  # ipucu ve karar bölümündür
        speaking = intent.kind == "npc_speech" or QUOTED.search(text)
        step = next((step for step, stems in book["acts"].items() if re.search(stems, phrase)), None)
        # Yalnız işaret, birinden rica edilerek de olur; ötekiler oyuncunun kendi elinden çıkar.
        if not story.ending and ((step == "signal") if speaking else firm):
            if step and not getattr(story, step, False):
                if book["needs"][step] and (state.get("off") or at not in book["needs"][step]):
                    return tell(book["elsewhere"][step])
                _, risk, line = next(move for move in opening_for(scene)["moves"].values() if move[0] == step)
                if step == "withdraw" and "wendel" not in here:
                    line = book["elsewhere"][step]  # aşağıdaki adamı görmeyen, onun hâlini okumaz
                # Nöbetçi yukarıda, kapı açıksa merdiven zar istemez; değilse macera kuralı riski geri koyar.
                return tell(line, (step, "safe" if step == "extract" else risk, False))
        if self.store.chapters.heads_out(scene, phrase, spoken):
            return False  # kale geride kalıyor: yolu sonraki bölüm açar
        if firm and MOVE.search(steps):
            own = self._own_way(book, place, steps)
            to = self._destination(book, state, at, steps, entities, own)
            if to and (to != at or state.get("off")):
                alone = len(MINE.findall(phrase)) < 2
                return self._walk(scene, player, message_id, book, to, alone=alone, text=text)
            if not to and (own or self._strays(book, at, place, steps, entities)):
                return self._stray(scene, player, message_id, book, spoken.strip())
        if speaking:
            return False
        if state.get("off"):
            return False  # yazılı metni olmayan yeri DM anlatır
        if WHERE.search(phrase):
            sight = _variant(place, "sight", story)[0]
            if state.get("looks", {}).get(at):  # az önce gördüğünü ikinci kez okumaz
                sight = self._fresh(scene, player, book["nothing"])
            self._looked(scene, player, at)
            where = place["name"] if book.get("small") else f"{opening_for(scene)['title']}, {_lower(place['name'])}"
            return tell(f"{where}. {sight}")
        looking = firm and (LOOK.search(phrase) or any(pattern.search(phrase) for _, pattern in SEARCHES))
        detail = next((d for d in place["details"] if _match(d["stems"], phrase)), None) if looking else None
        if detail:
            self._find(scene, at, [detail["id"]], player)
            return tell(detail["know"])
        thing = next((t for t in place["things"] if _match(t["stems"], phrase) and _seen(t, story)), None)
        # "Pencereden bakıyorum, ne görüyorum?" da pencereye bakmaktır.
        if thing and LOOK.search(phrase) and intent.kind != "npc_speech" and (firm or LOOKS_AROUND.search(phrase)):
            return tell(self._fresh(scene, player, [thing["text"], *book["nothing"]]))
        if LISTEN.search(phrase):
            return tell(self._sounds(place, story))
        if (
            LOOKS_AROUND.search(phrase)
            or any(pattern.search(phrase) for _, pattern in SEARCHES)
            or (firm and (seen := LOOK.search(phrase)) and not entity_mentions(spoken, entities))
            and not (book.get("small") and phrase[: seen.start()].rstrip().endswith(("a", "e")))
        ):
            return tell(self._look(scene, player, book, at, story))
        return False

    def _absent(self, scene, player, phrase) -> str | None:
        """Ayrı yerdeki arkadaş sorulduysa sunucunun cevabı: nerede olduğu ve ne yaptığı söylenmez."""
        if not WHEREABOUTS.search(phrase):
            return None
        from rules_room import character_name

        near = self.company(scene, player)
        with self.store._transaction() as db:
            party = self.store.rules._party(db, scene)
        apart = [seat for seat in party if seat != player and seat not in near]
        called = [seat for seat in apart if _calls_by_name(phrase, party[seat], seat)]
        asked = called or (apart if FRIEND_ASKED.search(phrase) else [])
        if not asked:
            return None
        names = " ve ".join(character_name(party, seat) for seat in asked)
        if len(asked) > 1:
            return f"{names} yanında değil. Buradan ne görünüyorlar ne de sesleri geliyor."
        return f"{names} yanında değil. Buradan ne görünüyor ne de sesi geliyor."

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

    def _looked(self, scene, player, at) -> tuple[int, bool]:
        """Bu yere kaçıncı bakışı (sıfırdan) ve burayı zarla taramış mı."""
        with self.store._transaction(write=True) as db:
            state = self._state(db, scene)
            own = self._own(state, player)
            count = own.get("looks", {}).get(at, 0)
            own["looks"] = {**own.get("looks", {}), at: count + 1}
            self._keep(db, scene, state, player, own)
        return count, player in state.get("searched", {}).get(at, ())

    def _fresh(self, scene, player, lines) -> str:
        """Bu oyuncunun henüz okumadığı ilk cümle; hepsini okuduysa en eskide kalanı."""
        told = [m["text"] for m in self.store.table_messages(scene, player) if m["author"] == "dm"]
        last = {line: max((i for i, text in enumerate(told) if line in text), default=-1) for line in lines}
        return min(lines, key=lambda line: last[line])

    def _look(self, scene, player, book, at, story) -> str:
        """İlk bakışta göze çarpan. Bu gözler burayı zaten taradıysa yalnız kalan izlerden ve ayrıntılardan biri."""
        place = _place(book, at, story)
        count, searched = self._looked(scene, player, at)
        if not count or not (story.ending or searched):
            return f"{_variant(place, 'sight', story)[0]} {self._sounds(place, story)}"
        with self.store._transaction() as db:
            known = found(self._own(self._state(db, scene), player), at)
        left = [item["hint"] for item in place["details"] if item["id"] not in known]
        left += [thing["text"] for thing in place["things"] if _seen(thing, story)]
        return self._fresh(scene, player, [*left, *book["nothing"], self._sounds(place, story)])

    def _find(self, scene, at, ids, player, *, searched=False) -> list[str]:
        """Ayrıntıları bu oyuncu için görülmüş yazar; bu yerde gördüklerinin tamamını döner."""
        with self.store._transaction(write=True) as db:
            state = self._state(db, scene)
            own = self._own(state, player)
            known = [*found(own, at), *(key for key in ids if key not in found(own, at))]
            own["found"] = {**own.get("found", {}), at: known}
            by = state.setdefault("searched", {}).setdefault(at, [])
            if searched and player not in by:
                by.append(player)
            self._keep(db, scene, state, player, own)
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
        now = self._now(scene, player) if key in {"perception", "investigation", "survival"} else None
        if now is None or now[1].ending or now[2].get("off") or not now[4]["details"]:
            return None
        with self.store._transaction() as db:
            if player in self._state(db, scene).get("searched", {}).get(now[3], ()):
                return None
        return {"topic": "look:" + now[3], "dc": LOOK_DC, "advantage": False}

    def settle(self, scene, player, topic, result) -> dict:
        """Bakma zarının sonucu masaya yazılır: görülen açıkça, gözden kaçan yalnız dolaylı iziyle."""
        at = topic.partition(":")[2]
        details = _details(scene, at)
        roll = result["roll"]
        count = (
            len(details)
            if roll["die"] == 20
            else next((n for least, n in SEEN_AT if roll["total"] >= least), SEEN_LEAST)
        )
        known = self._find(scene, at, [item["id"] for item in details[:count]], player, searched=True)
        clear = " ".join(item["know"] for item in details if item["id"] in known)
        traces = " ".join(item["hint"] for item in details if item["id"] not in known)
        told = f"{clear}\n\n{traces}" if traces else clear
        self.store.post_table_message(scene, "dm", f"internal-vision:{at}:{player}", told, near=player, private=True)
        return {"told": True}

    # --- yürümek ------------------------------------------------------------------------------
    @staticmethod
    def _own_way(book, place, phrase) -> bool:
        """Oyuncu hazır yollarda olmayan bir çıkış mı söylüyor ("çalıların arasından", "pencereden", "kaleden")?"""
        rest = PARTING.sub(" ", phrase)
        if book.get("small"):  # tek odalı yerde "arşivden çıkıyorum" da kendi yoludur
            return bool(OUT_OF.search(rest) or re.search(r"\bdisina\b", rest))
        for stems in (*(way["stems"] for way in place["ways"]), *(p["stems"] for p in book["places"].values())):
            rest = re.sub(rf"\b(?:{stems})\b", " ", rest)
        return bool(OUT_OF.search(rest))

    @staticmethod
    def _strays(book, at, place, phrase, entities) -> bool:
        """Çıkış söylenmeden başka yöne gitmek ("ormana giriyorum"). Yanı başındaki şeye yaklaşmak
        sayılmaz; uzakta duran (``far``) ise başka yerdedir."""
        if any(thing.get("far") and _match(thing["stems"], phrase) for thing in (*place["things"], *place["details"])):
            return True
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
        if named and not own:
            return Vision._route(book, at, named)
        if BACK.search(phrase) and (off or state.get("from")):
            return at if off else state["from"]
        person = next(iter(entity_mentions(phrase, entities)), None) if not own else None
        if person:
            beside = next((key for key in known if any(p["id"] == person.id for p in places[key]["people"])), None)
            if beside:
                return beside
        if off:
            return None
        return next((way["to"] for way in ways if fits(way["stems"], phrase)), None)

    def _joins(self, scene, player, message_id, phrase, spoken, book) -> bool | None:
        """Ayrı yerdeki bir arkadaşın yanına gitmek. Söz bununla ilgili değilse None."""
        if "?" in spoken or DECLINES_FOLLOW.search(phrase):
            return None
        with self.store._transaction() as db:
            state, story = self._state(db, scene), self._ground(db, scene)[1]
            here = self._spot(book, state, story, player)
            party = self.store.rules._party(db, scene)
        spots = {seat: self._spot(book, state, story, seat) for seat in party}
        apart = [seat for seat in party if seat != player and spots[seat] != here]
        if not apart:
            return None
        friend = None
        if BESIDE.search(phrase) or MOVE.search(phrase):
            friend = next((seat for seat in apart if _calls_by_name(phrase, party[seat], seat)), None)
            if friend is None and FRIENDS.search(phrase):
                friend = max(apart, key=lambda seat: sum(spot == spots[seat] for spot in spots.values()))
        last = state.get("last") or {}
        if friend is None and FOLLOW.search(phrase) and last.get("seat") in apart and last.get("left") == here[0]:
            friend = last["seat"]
        if friend is None:
            return None
        to, off = spots[friend]
        off_at = self._own(state, friend).get("off_at") if off else None
        return self._walk(scene, player, message_id, book, to, alone=True, text="", off=off, off_at=off_at)

    @staticmethod
    def _route(book, at, to) -> str:
        """Uzaktaki bir yere giderken sıradaki kapı: arada kalan odalar atlanmaz."""
        back = {at: None}
        queue = [at]
        for place in queue:
            for way in book["places"][place]["ways"]:
                if way["to"] not in back:
                    back[way["to"]] = place
                    queue.append(way["to"])
        while back[to] not in (at, None):
            to = back[to]
        return to

    def _return(self, scene, player):
        """Yolun dışındaki oyuncu, bölümün işine dokunan sözüyle yerin içine döner."""
        with self.store._transaction(write=True) as db:
            state = self._state(db, scene)
            own = self._own(state, player)
            own.update(off=None, off_at=None)
            self._keep(db, scene, state, player, own)

    @staticmethod
    def _movers(player) -> list[str]:
        """Çoğul söz de yalnız söyleyenin hareket kararıdır; arkadaşı kendi sözüyle katılır."""
        return [player]

    def _go(self, db, scene, state, movers, message_id, change):
        """Yürüyenlerin yerini yazar. ``change(own)``: kişinin yeni durumu. Hamle sayacı masanındır."""
        self.store.adventure.cancel_pending(db, scene, movers[0])
        before = set(self.near(db, scene, movers[0]))
        book, story = self._ground(db, scene)
        spots = {seat: self._spot(book, state, story, seat) for seat in self._seats(db, scene)}
        state["last"] = {"seat": movers[0], "left": self._at(book, self._own(state, movers[0]), story)}
        for seat in movers:
            own = self._own(state, seat)
            own.update(change(own), since=message_id, walks=own.get("walks", 0) + 1)
            state.setdefault("where", {})[seat] = own
        state["steps"] = state.get("steps", state.get("walks", 0)) + 1
        met = self._drift(book, state, story, spots, movers, message_id)
        self._save(db, scene, state)
        # Gidenin sözünü hem geride kalanlar hem vardığı yerdekiler duyar.
        self.overhear(db, scene, message_id, before | set(self.near(db, scene, movers[0])))
        return met

    def _tick(self, db, scene, state, story, message_id):
        """Zaman masanındır: dört kişi ayrı ayrı dolaşınca gece dört kat hızlı bitmez."""
        if state["steps"] % (WALKS_PER_TICK * len(state["where"])) == 0 and not story.ending:
            self.store.adventure.combat(db, scene, f"walk:{message_id}")

    def _walk(self, scene, player, message_id, book, to, *, alone, text, off=None, off_at=None) -> bool:
        """Oyuncu yeni yere geçer. ``alone``: söz yalnız yürümekse cevap budur; değilse DM kalanına cevap verir."""
        adventure = self.store.adventure
        with self.store._transaction(write=True) as db:
            state, story = self._state(db, scene), self._ground(db, scene)[1]
            if self._own(state, player).get("since", 0) >= message_id:
                return alone and not QUOTED.search(text)
            leaving, _ = self._spot(book, state, story, player)
            movers = self._movers(player)
            place = _place(book, to, story)
            seen = "visited_after" if story.ending else "visited"  # karardan sonra her yer yeniden ilk kez görülür
            visits = self._own(state, player).get(seen) or [leaving]
            line = _variant(place, "arrive", story)
            if to in visits:
                told = [m["text"] for m in self.store._lines(db, scene, player) if m["author"] == "dm"]
                again = [place["again"], *place.get("again_more", ())] if not story.ending else [place["again"]]
                line = next(
                    (text for text in again if not any(text in old for old in told)),
                    again[visits.count(to) % len(again)],
                )
            met = state.setdefault("met", [])
            meeting = None if off else self.store.deeds.meets(db, scene, player, message_id, to, book)
            # Karşılaşmadan çıkan oyuncunun önüne hemen ikinci kişi çıkmaz: ilkinin sözü yerine otursun.
            fresh = self._own(state, player).get("meeting")
            if meeting is None and not fresh and not off and not story.ending:
                chance = next((m for m in book["meet"] if to in m["at"] and m["id"] not in met), None)
                meeting = chance if chance and self.store._roll_d20() <= MEETING_ON else None
            way = next((way for way in book["places"][leaving]["ways"] if way["to"] == to), None)

            def arrive(own):
                return {
                    "door": [way["x"], way["y"]] if way else None,
                    "ended": story.ending,
                    "from": leaving,
                    "at": to,
                    "off": off,
                    "off_at": off_at,
                    "meeting": meeting["id"] if meeting else None,
                    seen: [*(own.get(seen) or [leaving]), to],
                }

            if meeting:
                met.append(meeting["id"])
                line = f"{line}\n\n{meeting['text']}"
            if off:
                line = self._own_text(book, "stay", db, scene, player)
            reunited = self._go(db, scene, state, movers, message_id, arrive)
            if not off and (echo := self.store.deeds.greets(db, scene, player, message_id, to, book)):
                line = f"{line}\n\n{echo}"
            adventure._say(db, scene, f"walk:{message_id}", line, seats=movers)
            if not off and story.ending and (word := self.store.deeds.rumour(db, scene, player, to, book)):
                adventure._say(db, scene, f"word:{message_id}", word, seats=(player,), own=True)
            for seat in movers:
                self.store.rules.join(db, scene, seat)
            self._tick(db, scene, state, story, message_id)
            self._reunite(db, scene, message_id, book, reunited)
        return alone and not QUOTED.search(text)

    def _own_text(self, book, key, db, scene, player) -> str:
        told = " ".join(m["text"] for m in self.store._lines(db, scene, player))
        return next((line for line in book["off"][key] if line not in told), book["off"][key][0])

    def _stray(self, scene, player, message_id, book, said) -> bool:
        """Hazır yollardan ayrılmak. Yer yazılı değildir, onu DM kurar; bu yüzden cevap burada verilmez."""
        with self.store._transaction(write=True) as db:
            state, story = self._state(db, scene), self._ground(db, scene)[1]
            if self._own(state, player).get("since", 0) >= message_id:
                return False
            at, _ = self._spot(book, state, story, player)
            change = {
                "at": at,
                "ended": story.ending,
                "off": said[:200],
                "off_at": message_id,
                "meeting": None,
                "door": None,
            }
            movers = self._movers(player)
            self._go(db, scene, state, movers, message_id, lambda own: change)
            self._tick(db, scene, state, story, message_id)
        return False


def _has_screen(scene) -> bool:
    return bool(vision_of(scene) or any(map(nook_for, book_keys(opening_id(scene)))))


def _details(scene, at) -> list[dict]:
    """Yerin ayrıntıları; ``at`` kalenin bir köşesi ya da bölümün küçük yeridir."""
    books = (vision_of(scene), *map(nook_for, book_keys(opening_id(scene))))
    return next(book["places"][at]["details"] for book in books if book and at in book["places"])


def _lower(name: str) -> str:
    return name.replace("İ", "i").replace("I", "ı").lower()


def _hails(phrase, pc, seat) -> bool:
    """Söz bu arkadaşa adıyla seslenerek mi başlıyor ("Kael, ne gördün?")?"""
    return _calls_by_name(" ".join(phrase.split()[:1]), pc, seat) and len(phrase.split()) > 1


def _calls_by_name(phrase, pc, seat) -> bool:
    """Söz bu arkadaşın adını mı anıyor? Karakteri olmayan koltuk ekrandaki adıyla çağrılır."""
    name = words(pc.get("build", {}).get("name") or SEAT_LABELS[seat]).split()
    return bool(name) and bool(re.search(rf"\b{re.escape(name[0])}\w{{0,5}}\b", phrase))


def found(state, at) -> list[str]:
    return list(state.get("found", {}).get(at, ()))


def gives_away(turn, text) -> bool:
    """DM, oyuncunun gözünden kaçan ayrıntının aslını söylüyor mu? Dolaylı iz ve oyuncunun kendi tahmini serbesttir."""
    seen = turn.vision
    if not seen or not seen.get("fark_edilmeyen"):
        return False
    details = _details(turn.scene, seen["place_id"])
    asked, told = words(turn.action), words(text)
    return any(
        _match(item["tell"], told) and not _match(item["tell"], asked)
        for item in details
        if item["id"] not in seen["found_ids"]
    )


def _seen(thing, story) -> bool:
    return "if_not" not in thing or not getattr(story, thing["if_not"])


# ------------------------------------------------------------------ model susunca


def _unheard(turn, lines) -> str | None:
    return next((line for line in lines if line not in turn.heard), None)


def reply(turn) -> str | None:
    """Kişinin yazılı sözü: sorulana değen, bu oyuncunun henüz duymadığı. Yoksa yerin kendi sesi. Ekran yoksa None."""
    seen = turn.vision
    if not seen or turn.combat or turn.intent.attack:
        return None
    small = turn.stage.there
    book = nook_for(turn.stage.book) if small else vision_of(turn.scene)
    phrase, target = words(turn.action), turn.intent.target_id
    if seen.get("kendi_yolu"):
        lines = book["off"]["go" if turn.action.strip().startswith(seen["kendi_yolu"][:40]) else "stay"]
        return _unheard(turn, lines) or lines[len(turn.heard) % len(lines)]
    if small:
        return None  # kişilerin yazılı sözü yok; kart ve bölümün kendi cümlesi sürer
    present = seen["people_ids"]
    talk, chat = book["talk"], book["small_talk"]
    left = (turn.deeds or {}).get("now")
    if left and left["npc"] in present and not seen["ending_id"]:
        mark = book["deeds"].get(left["npc"], {}).get(left["kind"], {}).get("now")
        if mark and mark not in turn.heard:
            return mark
    if seen["ending_id"]:
        talk, chat = {}, book["after"][seen["ending_id"]]["talk"]
    near = [npc for npc in present if npc in talk or npc in chat]
    doing = MINE.search(phrase) and turn.intent.kind != "npc_speech"
    called = target in present
    if not called:
        target = None
        named = next((npc for npc in near if _match(npc.split("_")[-1] + r"\w*", phrase)), None)
        if named or len(near) == 1:
            target = named or near[0]
    if target in turn.fallen_npcs:
        target = None
    said = [
        item["text"]
        for npc in ([target] if target else near)
        for item in talk.get(npc, ())
        if _match(item["stems"], phrase)
    ]
    place = book["places"][seen["place_id"]]
    things = [] if seen["ending_id"] else [t for t in place["things"] if t.get("touch") and _match(t["stems"], phrase)]
    touched = [thing["touch"] for thing in things] if doing else []
    if not called and seen["meeting_id"] and not doing:
        # Yolda karşılaşılan kişi de oradadır: soru başkasının işine değmiyorsa o karşılık verir.
        lines = next(m["talk"] for m in book["meet"] if m["id"] == seen["meeting_id"])
        if line := _unheard(turn, (*said, *lines)):
            return line
    if (
        not called
        and not seen["ending_id"]
        and turn.intent.kind != "npc_speech"
        and not _unheard(turn, (*touched, *said))
    ):
        # Hedefi olmayan küçük davranış da görülür: önce türünün, bittiyse o yerin genel karşılığı.
        gesture = next((key for key, stems in GESTURES if stems.search(phrase)), None)
        own = book["gestures"]["kendi"][seen["place_id"]] if gesture or doing else ()
        if line := _unheard(turn, (*(book["gestures"][gesture][seen["place_id"]] if gesture else ()), *own)):
            return line
    small = () if target is None else chat.get(target, ())
    if line := _unheard(turn, (*touched, *said, *small) if doing else (*said, *small)):
        return line
    if seen["ending_id"]:
        return None
    return _unheard(turn, book["idle"][seen["place_id"]]) or min(
        book["idle"][seen["place_id"]],
        key=lambda line: max(i for i, told in enumerate(turn.heard) if line in told or told == line),
    )
