"""Eşya, sahte mal ve inanış: hakikati sunucu tutar, oyuncu ancak keşfedince görür.

* Her malın gerçek mi sahte mi olduğu **kampanya başına** zarla belirlenir ve yalnız veritabanında
  durur. Bu dosya ile ``WARES.json`` herkese açıktır; hangi masada neyin sahte olduğunu söylemez.
* Hakikat DM modeline de verilmez. Yalnız açığa çıktığı turda (başarılı kontrol, kullanım, yakalanan
  ayrıntı) bağlama girer; model bilmediği sırrı sızdıramaz.
* Kötü zar inanış yazar: karakter yanlışa içtenlikle inanır, dünya değişmez. İnanış ancak yeni bir
  ayrıntıyla (yakalanan iz, geçen birinin uyarısı, kullanım) yeniden tartılır.
"""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import bargain
import journey_map
from dice import crypto, seeded
from npc_profiles import load_profiles
from openings import opening_id
from player_intent import DEFAULT_TARGET, card_id, entity_mentions, recent_target, resolve
from reflex import words
from v4_turn import format_currency

SCHEMA = """
CREATE TABLE IF NOT EXISTS goods_wares (
    world TEXT NOT NULL, campaign TEXT NOT NULL, ware TEXT NOT NULL,
    variant TEXT NOT NULL, owner TEXT, taken INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(world, campaign, ware)
);
CREATE TABLE IF NOT EXISTS goods_beliefs (
    world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, topic TEXT NOT NULL,
    data TEXT NOT NULL, after_id INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(world, campaign, player, topic)
);
CREATE TABLE IF NOT EXISTS goods_purses (
    world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, chime INTEGER NOT NULL,
    PRIMARY KEY(world, campaign, player)
);
CREATE TABLE IF NOT EXISTS goods_events (
    world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, message_id INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY(world, campaign, message_id)
);
"""
TABLES = ("goods_wares", "goods_beliefs", "goods_purses", "goods_events")

SELLER = "worker_peddler"
START_CHIME = 60
#: Mal ve satıcı kontrollerinin zorluğu tektir; gerçek mal da sahte mal da aynı DC'yle sınanır,
#: böylece ekrandaki sayı hiçbir şey ele vermez.
DC = 13
#: Sonucu bilgi olan beceriler: başarısızlık yanlış inanış bırakır.
KNOWING = {
    "insight",
    "investigation",
    "perception",
    "survival",
    "history",
    "arcana",
    "nature",
    "religion",
    "medicine",
    "animal_handling",
}
EXAMINING = {"investigation", "arcana", "perception", "history", "nature", "medicine", "int", "wis"}
READING = {"insight"}

BUY = re.compile(r"\b(?:satin al|al)(?:iyorum|iyoruz|dim|ayim)\b|\bparasini (?:veriyorum|oduyorum)\b")
IN_HAND = re.compile(r"\b(?:elime|elimize|geri|goze|ciddiye) al")
#: Tezgâha genel ilgi: "elinde ne var", "en iyi malını göster", "kaç para".
BROWSE = re.compile(
    r"\b(?:ne(?:ler)? (?:var|satiyo\w*)|mal\w* (?:\w+ )?(?:goster|var|bak)\w*|(?:en )?iyi (?:mal|sey)\w*|"
    r"goster\w*|ne satiyo\w*|tezgah\w*|satilik\w*|oner\w*)\b"
)
PRICE = re.compile(r"\b(?:kac(?:a| para| mark)|fiyat\w*|ne kadar(?:a|dir)?|ucret\w*|pazarlik\w*)\b")
LOOK = re.compile(r"\b(?:bak(?:iyor|ti|ayim)\w*|elime al\w*|goz gezdir\w*|kokla\w*|kokluyor\w*|yokluyor\w*)\b")
EXAMINE = re.compile(r"\b(?:incel\w*|inceli\w*|muayene\w*|kurcal\w*|kazi(?:yor|di)\w*|sina(?:yor|di)\w*|test ed\w*)\b")
USE = re.compile(
    r"\b(?:kullan(?:iyor|di)\w*|dene(?:dim|yeyim)|deniyor\w*|yak(?:iyor|ti)\w*|cak(?:iyor|ti)\w*|"
    r"sur(?:uyor|du)\w*|kes(?:iyor|ti)\w*|takip ed\w*|pesinden git\w*)\b"
)
#: Identify büyüsü: aslını zarsız öğretir. Bilen class'lar SRD 5.2.1 listesinden.
IDENTIFY = re.compile(r"\b(?:identif\w*|aydentifa\w*)\b")
IDENTIFIERS = {"bard", "wizard"}
#: Yerdeki rakibin üstünü aramak. Üstünden ne çıktığı açılışa bağlıdır (WARES.json, ``foe_of``).
SEARCH_BODY = re.compile(
    r"\b(?:ust(?:unu|une|unde\w*|lerini)|cep\w*|ceb\w*|cese[dt]\w*|kemer\w*)\b.*\b(?:ara(?:yip|yarak)?|ariyor\w*|aradi\w*|"
    r"yokl\w*|karistir\w*|bak(?:iyor|ti)\w*)\b"
)
NOTHING_LEFT = "Üstünde alınacak başka bir şey yok."
GIVE = re.compile(r"\b(?:ver(?:iyorum|dim)|uzat(?:iyorum|tim))\b")
DROP = re.compile(r"\b(?:birak(?:iyorum|tim)|(?:yere |suya |dereye )at(?:iyorum|tim)|firlat(?:iyorum|tim))\b")
REFUND = re.compile(r"\b(?:param\w*(?: \w+)? (?:geri|iade)|geri ver parami|iade (?:et\w*|ed\w*|ist\w*))\b")
ACCUSE = re.compile(
    r"\b(?:sahte\w*|taklit\w*|dolandir\w*|kandir\w*|yalan\w*|uckagit\w*|sahtekar\w*|inanmiyorum|guvenmiyorum|"
    r"gercek degil|hile\w*|numara\w*|kazik\w*)\b"
)
#: Anlatıcının açığa çıkmamış malı ele vermesi (dm_audit). Tırnaklı söz sayılmaz.
GIVEAWAY = re.compile(r"\b(?:sahte\w*|taklit\w*|dolandir\w*|uckagit\w*|sahtekar\w*|degersiz\w*)\b")

WARNING = (
    "Yoldan geçen bir arabacı dizginleri çekmeden sesleniyor: “Ondan mal alacaksanız iki kere bakın! "
    "Geçen pazar bana da yeminle sattı.”"
)
WARNING_KEYS = r"arabaci\w*"
CAUGHT = "Satıcının dili ilk kez dolanıyor; gözü mala, sonra yola kayıyor."
REFUNDED = "Satıcı söylene söylene paraları tek tek geri sayıyor."

GOODS_SCOPE = (
    "esya_kaydi sunucunun kaydıdır; kayıtta olmayan eşya, para, alışveriş veya eşya özelliği verme. "
    "Karakterin üzerinde olmayan bir şeyi varmış gibi anlatma. Bir malın iyi, sahte veya büyülü olduğunu anlatıcı "
    "söylemez ve sezdirmez; oyuncu sorarsa satıcı kendi iddiasını savunur, anlatıcı yalnız görünen ayrıntıyı verir. "
    "tezgah yalnız satıcıyla ilgilenilince anılır, liste gibi okunmaz: her seferinde tek mal öne çıkar. "
    "inanislar karakterin içtenlikle inandığı sonuçlardır ve yanlış olabilir: anlatıcı doğrulamaz, düzeltmez, "
    "yanıldığını ima etmez; oyuncu şüphelense de karakter yeni bir ayrıntı görmedikçe buna göre algılar. "
    "simdi_acilan bu turda kesinleşen bilgidir; onu açıkça ve kısa anlat. "
    "bu_tur_olan varsa anlatıda mutlaka geçsin; satış orada yazmıyorsa alışveriş olmadı: kimse para saymaz, para almaz, "
    "mal uzatmaz. "
    "Fiyatı yalnız sunucu değiştirir: satıcı pazarlıkta söylenir, över, direnir ama tezgah kaydındaki fiyattan başkasını "
    "kabul etmez ve yeni bir tutar söylemez."
)


@lru_cache(maxsize=1)
def wares():
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "WARES.json"
    return json.loads(path.read_text(encoding="utf-8"))


def find_ware(text, skip=()):
    """Metinde ilk anılan malın kimliği. ``skip``: masada henüz ortaya çıkmamış eşyalar."""
    phrase = words(text)
    hits = [
        (m.start(), key)
        for key, ware in wares().items()
        if key not in skip and (m := re.search(rf"\b(?:{ware['stem']})", phrase))
    ]
    return min(hits)[1] if hits else None


def uses(spec, phrase):
    """Eşyaya özel kullanma sözü: düdük çalınır, eldiven takılır."""
    return bool(spec.get("use") and re.search(rf"\b(?:{spec['use']})", phrase))


def price_words(chime):
    """Fiyat sözle: anlatıda rakam yasak."""
    numbers = ("", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
    mark, rest = divmod(chime, 10)
    return " ".join(f"{numbers[n]} {unit}" for n, unit in ((mark, "mark"), (rest, "chime")) if n)


@dataclass(frozen=True)
class Turn:
    """Bir oyuncu sözünün eşya etkisi. ``check``: açılacak kontrol; ``note``: yalnız konuşana."""

    note: str | None = None
    check: str | None = None


class Goods:
    def __init__(self, store):
        self.store = store
        # Masanın gizli zarı ayrı akıştır: tohumlu oyunda oyuncu zarlarının sırası değişmez.
        self.dice = crypto() if store.seed is None else seeded(store.seed + 1)

    # --- kayıt ---------------------------------------------------------------------------
    @staticmethod
    def _key(scene):
        return scene.world_id, scene.campaign_id

    def _rows(self, db, scene):
        found = db.execute("SELECT * FROM goods_wares WHERE world=? AND campaign=?", self._key(scene))
        return {row["ware"]: dict(row) for row in found if row["ware"] in wares()}

    def _stock(self, db, scene):
        """Masanın malları; ilk ihtiyaçta zarla kurulur. En az bir sahte ve bir gerçek mal olur."""
        rows = self._rows(db, scene)
        missing = [key for key in wares() if key not in rows]
        if missing:
            die = self.dice.die
            order = sorted((key for key in missing if "fake" in wares()[key]), key=lambda _: die(1000))
            fakes = set(order[: 1 + (die(2) == 2) + (die(4) == 4)])
            for key in missing:
                db.execute(
                    "INSERT OR IGNORE INTO goods_wares(world,campaign,ware,variant) VALUES (?,?,?,?)",
                    (*self._key(scene), key, "fake" if key in fakes else "true"),
                )
            rows = self._rows(db, scene)
        return rows

    def _belief(self, db, scene, player, topic):
        row = db.execute(
            "SELECT data FROM goods_beliefs WHERE world=? AND campaign=? AND player=? AND topic=?",
            (*self._key(scene), player, topic),
        ).fetchone()
        return json.loads(row["data"]) if row else {}

    # --- yol haritası (journey_map) ------------------------------------------------------------
    def _hidden(self, db, scene):
        """Bu masada bulunmayacak eşya: harita baştan açıksa ya da istenmediyse tezgâhta da yoktur."""
        state = self.store.chapters._load(db, scene)
        return set() if journey_map.findable(scene, state) else {journey_map.MAP}

    def find_map(self, db, scene, player) -> bool:
        """Harita ilk bulanın olur; başkası taşıyorsa ya da masada aranmıyorsa hiçbir şey olmaz."""
        if self._hidden(db, scene) or self._stock(db, scene)[journey_map.MAP]["taken"]:
            return False
        self._own(db, scene, journey_map.MAP, player)
        return True

    def map_carrier(self, db, scene) -> str | None:
        """Haritayı taşıyan koltuk; yere bırakılmış ya da ayrılanla gitmiş harita kimsede değildir."""
        owner = (self._rows(db, scene).get(journey_map.MAP) or {}).get("owner")
        return owner if owner in self.store.rules._party(db, scene) else None

    def map_carried(self, scene) -> bool:
        with self.store._transaction() as db:
            return self.map_carrier(db, scene) is not None

    def _believe(self, db, scene, player, topic, **change):
        data = {**self._belief(db, scene, player, topic), **change}
        latest = db.execute("SELECT MAX(id) FROM table_messages").fetchone()[0] or 0
        db.execute(
            "INSERT INTO goods_beliefs VALUES (?,?,?,?,?,?) ON CONFLICT(world,campaign,player,topic) "
            "DO UPDATE SET data=excluded.data, after_id=excluded.after_id",
            (*self._key(scene), player, topic, json.dumps(data, ensure_ascii=False), latest),
        )

    def _event(self, db, scene, message_id):
        row = db.execute(
            "SELECT data FROM goods_events WHERE world=? AND campaign=? AND message_id=?",
            (*self._key(scene), message_id),
        ).fetchone()
        return json.loads(row["data"]) if row else None

    def _campaign(self, db, scene):
        """v4_campaign kaydı; Oturum 0 kartı varsa para orada durur, ikinci bir kese olmaz."""
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v4_campaign'").fetchone():
            return None
        row = db.execute("SELECT data FROM v4_campaign WHERE scope=?", (json.dumps(scene[:2]),)).fetchone()
        return json.loads(row["data"]) if row else None

    def purse(self, db, scene, player):
        card = ((self._campaign(db, scene) or {}).get("cards") or {}).get(player)
        if card:
            return int(card.get("chime", 0))
        row = db.execute(
            "SELECT chime FROM goods_purses WHERE world=? AND campaign=? AND player=?", (*self._key(scene), player)
        ).fetchone()
        return row["chime"] if row else START_CHIME

    def _pay(self, db, scene, player, chime):
        left = self.purse(db, scene, player) - chime
        if left < 0:
            return False
        data = self._campaign(db, scene)
        if data and player in data["cards"]:
            data["cards"][player]["chime"] = left
            data["version"] += 1
            db.execute(
                "UPDATE v4_campaign SET data=? WHERE scope=?",
                (json.dumps(data), json.dumps(scene[:2])),
            )
            return True
        db.execute(
            "INSERT INTO goods_purses VALUES (?,?,?,?) ON CONFLICT(world,campaign,player) "
            "DO UPDATE SET chime=excluded.chime",
            (*self._key(scene), player, left),
        )
        return True

    def _deal(self, db, scene, player, ware):
        """Bu oyuncunun bu malda vardığı yer: konuşulan fiyat, tutmayan denemeler, kapanan pazarlık."""
        row = db.execute(
            "SELECT * FROM goods_deals WHERE world=? AND campaign=? AND player=? AND ware=?",
            (*self._key(scene), player, ware),
        ).fetchone()
        return dict(row) if row else {"price": None, "tries": 0, "closed": 0, "offer": None}

    def _bargain(self, db, scene, player, ware, **change):
        deal = {**self._deal(db, scene, player, ware), **change}
        db.execute(
            "INSERT OR REPLACE INTO goods_deals(world,campaign,player,ware,price,tries,closed,offer) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (*self._key(scene), player, ware, deal["price"], deal["tries"], deal["closed"], deal["offer"]),
        )

    def price(self, db, scene, player, ware):
        return self._deal(db, scene, player, ware)["price"] or wares()[ware]["price"]

    def _haggle(self, db, scene, player, phrase, event):
        """İndirim isteği ya da teklif: kabul, alay ya da zar. Pazarlık yoksa False."""
        ware = event["ware"]
        asking = self.price(db, scene, player, ware)
        offer = bargain.offered(phrase, asking)
        if offer is None and not bargain.HAGGLE.search(phrase):
            return False
        deal = self._deal(db, scene, player, ware)
        verdict = "roll" if offer is None else bargain.judge(offer, asking)
        if verdict == "accept":
            price = min(offer, asking)
            self._bargain(db, scene, player, ware, price=price, offer=None)
            event["must"].append([f"Satıcı elini uzatıyor: {price_words(price)}, anlaştınız.", _amount(price)])
        elif deal["closed"]:
            event["must"].append([f"Pazarlık kapandı; istediği hâlâ {price_words(asking)}.", _amount(asking)])
        elif verdict == "laugh":
            event["must"].append([f"Satıcı bu teklife gülüyor. İstediği {price_words(asking)}.", _amount(asking)])
        else:
            self._bargain(db, scene, player, ware, offer=offer)
            event["haggle"] = True
            event["check"] = "intimidation" if bargain.THREAT.search(phrase) else "persuasion"
        return True

    def _own(self, db, scene, ware, owner, taken=True):
        db.execute(
            "UPDATE goods_wares SET owner=?, taken=? WHERE world=? AND campaign=? AND ware=?",
            (owner, int(taken), *self._key(scene), ware),
        )

    def forget(self, db, scene, player, heir=None):
        """Koltuk boşalınca: eşya karakterle gider (``heir`` onun emekli kimliği), inanış ve kese silinir.
        Yol haritası masada kalır: yanındaki alır, kimse yoksa yeniden bulunabilir."""
        key = (*self._key(scene), player)
        if (self._rows(db, scene).get(journey_map.MAP) or {}).get("owner") == player:
            other = next(
                (s for s, pc in self.store.rules._party(db, scene).items() if s != player and not pc["dead"]), None
            )
            self._own(db, scene, journey_map.MAP, other, taken=other is not None)
        db.execute("UPDATE goods_wares SET owner=? WHERE world=? AND campaign=? AND owner=?", (heir, *key))
        for table in ("goods_beliefs", "goods_purses", "goods_events", *bargain.TABLES):
            db.execute(f"DELETE FROM {table} WHERE world=? AND campaign=? AND player=?", key)

    # --- oyuncu sözü -----------------------------------------------------------------------
    def turn(self, scene, player, message_id, text) -> Turn:
        """Sözün eşya sonucunu uygular. Aynı mesaj yeniden gönderilirse ikinci kez işlemez."""
        entities = self.store.chapters.entities(scene, player=player)
        if not entities:
            return Turn()
        intent = resolve(text, entities)
        story, _ = self.store.adventure.snapshot(scene)
        history = self.store.table_messages(scene, player)
        health = self.store.combat_status(scene, player)
        alive = health.get(SELLER, 1) > 0
        stage = self.store.chapters.stage(scene, (player,), player)
        held = (stage.captives or {}).get(DEFAULT_TARGET, {})
        fallen = DEFAULT_TARGET not in stage.absent and (health.get(DEFAULT_TARGET, 1) == 0 or held.get("bound", False))
        if intent.kind == "out_of_character" or self.store.rules.fight_running(scene, player):
            return Turn()
        with self.store._transaction(write=True) as db:
            done = self._event(db, scene, message_id)
            if done is None:
                done = self._resolve(db, scene, player, message_id, text, entities, intent, history, alive, fallen)
                if done["ware"] or done["person"]:
                    db.execute(
                        "INSERT INTO goods_events VALUES (?,?,?,?,?)",
                        (*self._key(scene), player, message_id, json.dumps(done, ensure_ascii=False)),
                    )
        return Turn(done.get("note"), done.get("check"))

    def _resolve(self, db, scene, player, message_id, text, entities, intent, history, alive, fallen):
        phrase = words(text)
        lines = [m for m in history if m["id"] != message_id and m.get("channel", "character") != "table"]
        own = [m["text"] for m in lines if m["author"] == player][-3:]
        mentioned = [e.id for e in entity_mentions(text, entities)]
        rows = self._rows(db, scene)
        unseen = {key for key, spec in wares().items() if spec.get("foe_of") and not (rows.get(key) or {}).get("taken")}
        unseen |= self._hidden(db, scene)
        named = find_ware(text, unseen)
        dealing = (
            SELLER in mentioned
            or any(SELLER in {e.id for e in entity_mentions(line, entities)} for line in own)
            or any("baldomar" in words(m["text"]) for m in lines[-6:])
        )
        if (
            loot := self._search_foe(db, scene, player, phrase, text, intent, mentioned, own, entities, fallen)
        ) is not None:
            return loot
        stock = self._stock(db, scene) if named else {}
        if named and wares()[named]["seller"] and not stock[named]["taken"] and not dealing:
            named = None  # başka bir bıçak ya da kutu; satıcının tezgâhı değil
        person = next((e for e in mentioned if e in load_profiles()), None) or (
            SELLER if named and wares()[named]["seller"] and not stock[named]["taken"] else None
        )
        person = person or recent_target(own, entities)
        ware = named
        if ware is None and person == SELLER:
            # "Tamam, alıyorum": son konuşulan mal.
            ware = next((w for m in reversed(lines[-6:]) if (w := find_ware(m["text"], unseen))), None)
        if ware and not stock:
            stock = self._stock(db, scene)
        browsing = person == SELLER and alive and dealing and named is None and BROWSE.search(phrase)
        if browsing and not (ware and PRICE.search(phrase)):
            stock = stock or self._stock(db, scene)
            ware = self._next_on_show(stock, lines, unseen) or ware
        event = {"ware": ware, "person": person, "player": player, "must": []}
        if browsing and ware and stock[ware]["owner"] is None and wares()[ware]["seller"]:
            # Satıcı somut bir mal çıkarır; fiyatı da sözlüdür, böylece "alıyorum" neyin alındığını bilir.
            event["must"].append([self._offer_line(ware), rf"(?:{wares()[ware]['stem']})"])
            event["must"].append([self._price_line(db, scene, player, ware), r"mark\w*|chime\w*"])
            return event
        free = ware and stock[ware]["owner"] is None and not stock[ware]["taken"] and wares()[ware]["seller"]
        if free and person == SELLER and alive and intent.kind != "hypothetical":
            haggled = self._haggle(db, scene, player, phrase, event)
            if haggled and (event.get("check") or not BUY.search(phrase)):
                return event
        if ware and person == SELLER and PRICE.search(phrase) and stock[ware]["owner"] is None:
            event["must"].append([self._price_line(db, scene, player, ware), r"mark\w*|chime\w*"])
            return event
        if ware and not alive and stock[ware]["owner"] is None and wares()[ware]["seller"]:
            return event
        firm = intent.kind in {"action", "open", "npc_speech"} and "?" not in text and not intent.attack
        if ware:
            self._handle(db, scene, player, phrase, event, stock, firm, lines, bool(named))
        if person == SELLER and alive:
            self._passer_by(db, scene, player, event, lines)
        return event

    def _search_foe(self, db, scene, player, phrase, text, intent, mentioned, own, entities, fallen):
        """Yerdeki rakibin üstünü arayan ilk kişi oradaki eşyayı bulur. Konu bu değilse None."""
        if not fallen or "?" in text or intent.attack or not SEARCH_BODY.search(phrase):
            return None
        if (mentioned and DEFAULT_TARGET not in mentioned) or intent.kind not in {"action", "open", "npc_speech"}:
            return None
        if not mentioned and recent_target(own, entities) not in {None, DEFAULT_TARGET}:
            return None
        here = opening_id(scene)
        ware = next((key for key, spec in wares().items() if spec.get("foe_of") == here), None)
        if ware is None:
            return None
        event = {"ware": ware, "person": None, "must": []}
        if self._stock(db, scene)[ware]["taken"]:
            event["must"].append([NOTHING_LEFT, None])
            return event
        spec = wares()[ware]
        self._own(db, scene, ware, player)
        event["note"] = f"{spec['plain']} artık sende."
        event["must"].append([f"Üstünden çıkan: {spec['look']}", rf"(?:{spec['stem']})"])
        if self.find_map(db, scene, player):
            chart = wares()[journey_map.MAP]
            event["note"] += f" {chart['plain']} da."
            event["must"].append([f"Koynunda bir de harita var: {chart['look']}", rf"(?:{chart['stem']})"])
        return event

    @staticmethod
    def _next_on_show(stock, lines, skip=()):
        """Henüz masada anılmamış ilk mal; hepsi anıldıysa ilk satılık mal."""
        free = [
            key for key, ware in wares().items() if ware["seller"] and stock[key]["owner"] is None and key not in skip
        ]
        told = [m["text"] for m in lines if m["author"] == "dm"]
        shown = {key for text in told for key in free if re.search(rf"\b(?:{wares()[key]['stem']})", words(text))}
        return next((key for key in free if key not in shown), free[0] if free else None)

    @staticmethod
    def _offer_line(ware):
        spec = wares()[ware]
        return f"Tezgâhta öne sürdüğü mal: {spec['name']}. {spec['look']}"

    def _price_line(self, db, scene, player, ware):
        return f"İstediği {price_words(self.price(db, scene, player, ware))}."

    @staticmethod
    def _shown(spec, row, belief):
        """Eşyanın bu oyuncuya görünen adı: aslını öğrenene kadar yalnız gözle görülen hâli."""
        return spec[row["variant"]]["name"] if belief.get("known") else spec["plain"]

    def _handle(self, db, scene, player, phrase, event, stock, firm, lines, named):
        ware, topic = event["ware"], "ware:" + event["ware"]
        spec, row = wares()[ware], stock[ware]
        variant = spec[row["variant"]]
        mine = row["owner"] == player
        offered = row["owner"] is None and (spec["seller"] is not None or not row["taken"] or named)
        belief = self._belief(db, scene, player, topic)
        shown = self._shown(spec, row, belief)
        tell_seen = any(m["author"] == "dm" and variant["tell"] in m["text"] for m in lines)

        def learn(must):
            event["reveal"] = variant["truth"]
            event["must"].append([must, None])
            self._believe(db, scene, player, topic, known=variant["truth"], belief=None, fresh=False)

        if (mine or offered) and tell_seen and ACCUSE.search(phrase) and re.search(variant["tell_keys"], phrase):
            # İyi rol: oyuncu masada anlatılan ayrıntıyı yakalayıp yüzüne vurdu. Zar gerekmez.
            if row["variant"] == "fake":
                learn(CAUGHT + " " + variant["truth"])
            elif not belief.get("known"):
                self._believe(db, scene, player, topic, fresh=True)
            return
        if mine and spec["seller"] and REFUND.search(phrase) and belief.get("known") and row["variant"] == "fake":
            self._own(db, scene, ware, None, taken=False)  # mal tezgâha döner
            paid = self.price(db, scene, player, ware)
            self._pay(db, scene, player, -paid)
            event["must"].append([REFUNDED, None])
            event["note"] = f"{shown} geri verildi. Kesene {format_currency(paid)} döndü."
            return
        if not firm:
            if ACCUSE.search(phrase):
                self._bound(belief, event)
            return
        possessive = re.search(rf"\b(?:{spec['stem']})", phrase)
        possessive = bool(possessive and re.search(r"(?:imi|umu)$", possessive.group()))
        if BUY.search(phrase) and not possessive and offered and (not IN_HAND.search(phrase) or not spec["seller"]):
            price = (
                0 if row["taken"] else self.price(db, scene, player, ware)
            )  # yere bırakılan mal yeniden satın alınmaz
            if not self._pay(db, scene, player, price):
                event["note"] = f"Kesen yetmiyor: {format_currency(price)} gerekiyor."
                event["happened"] = "Oyuncunun parası bu mala yetmedi; alışveriş olmadı."
                return
            self._own(db, scene, ware, player)
            event["note"] = f"{shown} artık sende." + (f" Kesenden {format_currency(price)} çıktı." if price else "")
            event["happened"] = f"{shown} oyuncuya geçti" + ("; para ödendi." if price else ".")
            return
        if mine and GIVE.search(phrase):
            other = self._recipient(db, scene, player, phrase)
            if other:
                self._own(db, scene, ware, other[0])
                event["note"] = f"{shown} artık {other[1]} karakterinde."
                event["happened"] = f"{shown} {other[1]} adlı karaktere geçti."
            return
        if mine and DROP.search(phrase):
            self._own(db, scene, ware, None)
            event["note"] = f"{shown} artık sende değil."
            event["happened"] = f"{shown} elden çıktı."
            return
        if not mine and not offered:
            return
        if mine and not belief.get("known") and IDENTIFY.search(phrase):
            refusal = self._cast_identify(db, scene, player)
            if refusal:
                event["note"] = refusal
                event["happened"] = "Identify büyüsü yapılamadı; eşya hakkında yeni bir şey öğrenilmedi."
            else:
                learn(variant["truth"])
            return
        if mine and not belief.get("known") and (USE.search(phrase) or uses(spec, phrase)):
            learn(variant["truth"])
            return
        if EXAMINE.search(phrase) or LOOK.search(phrase):
            if not tell_seen:
                event["must"].append([variant["tell"], None])
            if not belief.get("seen"):
                self._believe(db, scene, player, topic, seen=True)
            if EXAMINE.search(phrase) and not belief.get("known"):
                event["check"] = "investigation"
            return
        if ACCUSE.search(phrase):
            self._bound(belief, event)

    def _cast_identify(self, db, scene, player) -> str | None:
        """Ücretsiz hakkı ya da bir spell slot'u harcar; yapamıyorsa oyuncuya nedeni döner."""
        pc = self.store.rules._party(db, scene).get(player, {})
        build, free = pc.get("build", {}), pc.get("free_casts", {})
        learned = any(choice["spell"] == "identify" for choice in build.get("magic_initiate", {}).values())
        if not learned and build.get("archetype") not in IDENTIFIERS:
            return "Karakterin Identify büyüsünü bilmiyor. Eşyayı inceleyebilir ya da kullanabilirsin."
        if free.get("identify"):
            free["identify"] -= 1
        elif pc["slots"]:
            pc["slots"] -= 1
        else:
            return "Identify için spell slot'un kalmadı; Long Rest ile döner."
        db.execute(
            "UPDATE rules_characters SET data=? WHERE world=? AND campaign=? AND player=?",
            (json.dumps(pc), *self._key(scene), player),
        )
        return None

    @staticmethod
    def _bound(belief, event):
        """Oyuncu zarı gördüğü için şüpheleniyor; karakterinin elinde yeni bir neden yok."""
        if belief.get("belief") and not belief.get("fresh"):
            event["note"] = (
                "Karakterin şu an buna inanıyor. Zarı sen gördün, o görmedi; yeni bir ayrıntı yakalarsa fikri değişir."
            )

    def _recipient(self, db, scene, player, phrase):
        from rules_room import character_name

        party = self.store.rules._party(db, scene)
        others = [(seat, character_name(party, seat)) for seat in party if seat != player]
        return next(
            (o for o in others if re.search(rf"\b{re.escape(words(o[1]).split()[0])}", phrase)),
            None,
        )

    def _passer_by(self, db, scene, player, event, lines):
        """Bir kez, satıcıyla ikinci konuşmadan sonra: malın gerçeğinden bağımsız bir söylenti."""
        if self._belief(db, scene, "*", "warning") or event["must"]:
            return
        talks = db.execute(
            "SELECT COUNT(*) FROM goods_events WHERE world=? AND campaign=? AND json_extract(data,'$.person')=?",
            (*self._key(scene), SELLER),
        ).fetchone()[0]
        if talks < 2 or self.dice.die(3) != 1:
            return
        self._believe(db, scene, "*", "warning", known="söylendi")
        event["must"].append([WARNING, WARNING_KEYS])
        audience = self.store.scene_seats(scene)
        for seat in audience:
            for topic in ("npc:" + SELLER, *("ware:" + key for key, ware in wares().items() if ware["seller"])):
                known = self._belief(db, scene, seat, topic)
                if known.get("belief"):
                    self._believe(db, scene, seat, topic, fresh=True)

    # --- kontroller --------------------------------------------------------------------------
    def frame(self, scene, player, key, message_id) -> dict:
        """Açılacak kontrolün konusu, sabit DC'si ve yeni ayrıntı varsa advantage'ı.

        Aynı konu aynı yolla ikinci kez tartılmaz: karakter kararını vermiştir (ValueError)."""
        with self.store._transaction() as db:
            event = self._event(db, scene, message_id) or {}
            ware, person = event.get("ware"), event.get("person")
            topic = None
            if event.get("haggle") and key in {"persuasion", "intimidation", "deception"}:
                return {"topic": "haggle:" + ware, "dc": bargain.DC, "advantage": False}
            if ware and (key in EXAMINING or key in READING and person == SELLER):
                topic = "ware:" + ware
            elif person and key in READING:
                topic = "npc:" + person
            if topic is None:
                return {}
            belief = self._belief(db, scene, player, topic)
            fresh = bool(belief.get("fresh"))
            if belief.get("known"):
                raise ValueError("Karakterin bunun aslını zaten biliyor.")
            if key in belief.get("tried", ()) and not fresh:
                raise ValueError("Karakterin kararını verdi. Yeni bir ayrıntı yakalarsan yeniden tartabilirsin.")
        frame = {"topic": topic, "advantage": fresh and not belief.get("sure"), "fresh": fresh}
        return frame | ({"dc": DC} if ware or person == SELLER else {})

    def settle(self, scene, player, check, success, die):
        """Çözülen kontrolün bilgisini yazar; DM anlatısı için {"gercek"} ya da {"inanc"} döner."""
        topic, key = check.get("topic"), check.get("skill") or check["ability"]
        if not topic:
            if success:
                with self.store._transaction(write=True) as db:
                    db.execute(
                        "DELETE FROM goods_beliefs WHERE world=? AND campaign=? AND player=? AND topic=?",
                        (*self._key(scene), player, "skill:" + key),
                    )
            return {}
        if topic.startswith("haggle:"):
            return self._settle_haggle(scene, player, topic.partition(":")[2], success, die)
        with self.store._transaction(write=True) as db:
            truth, claim = self._facts(db, scene, topic)
            tried = sorted({*self._belief(db, scene, player, topic).get("tried", ()), key})
            if success:
                self._believe(db, scene, player, topic, known=truth, belief=None, fresh=False, tried=tried)
                return {"gercek": truth} if truth else {}
            self._believe(db, scene, player, topic, belief=claim, fresh=False, tried=tried, sure=die == 1)
            return {"inanc": claim} if claim else {}

    def _settle_haggle(self, scene, player, ware, success, die):
        with self.store._transaction(write=True) as db:
            deal, asking = self._deal(db, scene, player, ware), self.price(db, scene, player, ware)
            if success:
                price = bargain.won(asking, deal["offer"], die == 20)
                self._bargain(db, scene, player, ware, price=price, offer=None)
                line = f"Satıcı iç geçirip elini uzatıyor: {price_words(price)}."
                return {
                    "sonuc": line,
                    "zorunlu": [line, _amount(price)],
                    "fiyat": [price_words(price), [price, asking, deal["offer"]]],
                }
            tries = deal["tries"] + 1
            self._bargain(db, scene, player, ware, tries=tries, closed=int(tries >= bargain.PATIENCE), offer=None)
        line = f"Satıcı başını sallıyor; istediği hâlâ {price_words(asking)}."
        if tries >= bargain.PATIENCE:
            line += " Bu mal için pazarlığı kapatıyor."
        # Satıcının ağzından başka tutar çıkmasın: masada iki fiyat duyuluyordu.
        return {
            "sonuc": line,
            "zorunlu": [line, _amount(asking)],
            "fiyat": [price_words(asking), [asking, deal["offer"]]],
        }

    def _facts(self, db, scene, topic):
        kind, _, key = topic.partition(":")
        stock = self._stock(db, scene)
        if kind == "ware":
            spec = wares()[key]
            return spec[stock[key]["variant"]]["truth"], spec["claim"] or "Bunda olağan dışı bir şey yok."
        if key == SELLER:
            fake = next((k for k, row in stock.items() if row["variant"] == "fake"), None)
            return (
                f"Satıcı her malını aynı güvenle övmüyor: {wares()[fake]['name']} için söylediğine kendisi de inanmıyor.",
                "Satıcı sözünün eri; sattığı her şeye gerçekten kefil.",
            )
        card = load_profiles().get(card_id(scene, key), {})
        # ``cover``: kişinin derdini saklarken söylediği (NPC kartında varsa).
        return (card["worry"], card["cover"]) if card.get("cover") else (None, None)

    def believe(self, scene, player, check, narration):
        """Konusu olmayan bilgi zarı kötü geldi: DM'in anlattığı sonuç karakterin inancı olarak kalır."""
        key = check.get("skill") or check["ability"]
        if check.get("topic") or key not in KNOWING:
            return
        with self.store._transaction(write=True) as db:
            self._believe(db, scene, player, "skill:" + key, belief=narration[:240])

    # --- DM bağlamı ve görünüm --------------------------------------------------------------
    def _items(self, db, scene, player):
        items = []
        for key, row in self._rows(db, scene).items():
            if row["owner"] != player:
                continue
            spec, belief = wares()[key], self._belief(db, scene, player, "ware:" + key)
            item = {
                "name": self._shown(spec, row, belief),
                "object": spec["object"],
                "kind": spec["kind"],
                "look": spec["look"],
            }
            if belief.get("seen"):
                item["noticed"] = spec[row["variant"]]["tell"]
            if belief.get("known"):
                item["known"] = belief["known"]
            elif spec["claim"]:
                item["claim"] = spec["claim"]
            items.append(item)
        return items

    def projection(self, scene, player):
        """Oyuncunun gördüğü: yalnız üzerindeki eşya, keşfettiği ve kendisine söylenen. Hakikat alanı yok."""
        with self.store._transaction() as db:
            return {
                "items": self._items(db, scene, player),
                "purse": format_currency(self.purse(db, scene, player)),
            }

    def context(self, scene, player, message_id, near=()):
        """DM modeline giden kayıt. Açılmamış hakikat burada da yoktur."""
        from rules_room import character_name

        with self.store._transaction() as db:
            event = (self._event(db, scene, message_id) if message_id else None) or {}
            rows = self._rows(db, scene)
            prices = {key: self.price(db, scene, player, key) for key in wares()}
            beliefs = [
                json.loads(row["data"])
                for row in db.execute(
                    "SELECT data FROM goods_beliefs WHERE world=? AND campaign=? AND player=? "
                    "ORDER BY after_id DESC LIMIT 4",
                    (*self._key(scene), player),
                )
            ]
            context = {
                "uzerindeki_esyalar": [
                    {key: value for key, value in item.items() if key not in {"object", "kind"}}
                    for item in self._items(db, scene, player)
                ],
                "kese": format_currency(self.purse(db, scene, player)),
                "inanislar": [b["belief"] for b in beliefs if b.get("belief")],
            }
            hidden = self._hidden(db, scene)
            carrier = self.map_carrier(db, scene)
            if carrier and carrier != player and not hidden:
                name = character_name(self.store.rules._party(db, scene), carrier)
                context["yol_haritasi"] = f"{name} taşıyor; grup birlikte bakabilir."
        if SELLER in near and (event.get("person") == SELLER):
            context["tezgah"] = [
                {"ad": w["name"], "gorunus": w["look"], "iddia": w["claim"], "fiyat": price_words(prices[key])}
                for key, w in wares().items()
                if w["seller"] and key not in hidden and not (rows.get(key) or {}).get("taken")
            ]
        if event.get("reveal"):
            context["simdi_acilan"] = event["reveal"]
        happened = [event["happened"]] if event.get("happened") else []
        happened += [must for must, _ in event.get("must", ()) if must != event.get("reveal")]
        if happened:
            context["bu_tur_olan"] = happened
        context["acildi"] = bool(event.get("reveal")) or any(b.get("known") for b in beliefs)
        return context

    def finish(self, scene, message_id, narration):
        """Sunucunun kesinleştirdiği ayrıntı anlatıda yoksa sonuna eklenir; model unutsa da masa duyar."""
        with self.store._transaction() as db:
            event = self._event(db, scene, message_id) or {}
            narration = self._true_price(db, scene, event, narration)
        for must, keys in event.get("must", ()):
            if must not in narration and not (keys and re.search(rf"\b(?:{keys})", words(narration))):
                narration = f"{narration.rstrip()} {must}"
        return narration

    def _true_price(self, db, scene, event, narration):
        """Satıcı bu malı konuşurken kayıtta olmayan bir tutar söylediyse gerçek fiyat yazılır."""
        ware, player = event.get("ware"), event.get("player")
        if event.get("person") != SELLER or not ware or not player or not wares()[ware]["seller"]:
            return narration
        asking, offer = self.price(db, scene, player, ware), self._deal(db, scene, player, ware)["offer"]
        known = {self.price(db, scene, player, key) for key in wares()} | {spec["price"] for spec in wares().values()}
        known |= {self.purse(db, scene, player), offer}

        return bargain.true_prices(narration, price_words(asking), known)


def _amount(chime):
    """Anlatıda bu tutar geçiyor mu? (reflex.words biçiminde)"""
    return words(price_words(chime))


def giveaway(text, context) -> bool:
    """Anlatıcı, karakterin henüz bilmediği sahteliği tırnak dışında ilan etti mi?"""
    if not context or context.get("acildi"):
        return False
    return bool(GIVEAWAY.search(words(re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»', " ", text))))
