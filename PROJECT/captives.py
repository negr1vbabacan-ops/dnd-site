"""Bayıltılan ve esir alınan kişiler (SRD 5.2.1 "Knocking Out a Creature").

* Yakın dövüşte rakibi yere seren darbe, oyuncu öldürmek istediğini söylemediyse öldürmez: kişi bir canla,
  bilinçsiz kalır. Fire Bolt ve Breath Weapon bunu yapamaz; onlar öldürür.
* Baygınlık bir Short Rest (altmış dünya dakikası) sürer ya da ilk yardımla (Medicine, DC 10) biter.
* Ayılan kişi yenilmiştir: bağlanabilir, sorgulanabilir. Bildiğini bir kez, zar tutunca anlatır.
* Baygın ya da bağlı birinin işini bitirmek zar istemez; ama yalnız oyuncu bunu açıkça söylerse olur.
"""

import json
import re

from chapter_book import book_for, rivals
from combat_intent import NOT_NOW, QUOTED, wants_blood
from memory_store import EntityRef
from player_intent import DEFAULT_TARGET, NPC_TARGETS, entity_mentions, resolve
from reflex import words

SCHEMA = """
CREATE TABLE IF NOT EXISTS npc_captives (
    world TEXT NOT NULL, campaign TEXT NOT NULL, npc TEXT NOT NULL,
    scope TEXT NOT NULL, since INTEGER NOT NULL, awake INTEGER NOT NULL DEFAULT 0,
    bound INTEGER NOT NULL DEFAULT 0, talked INTEGER NOT NULL DEFAULT 0, tries INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(world, campaign, npc)
);
"""
TABLES = ("npc_captives",)

#: Short Rest.
OUT_MINUTES = 60
WAKE_DC, TALK_DC = 10, 13
#: Tutmayan ilk yardımın yediği vakit.
WAKE_MINUTES = 10

_NOW = r"[iu]yo(?:rum|ruz|m|z)"
WAKE = re.compile(
    rf"\b(?:ayilt|uyandir|kendine getir){_NOW}\b|\b(?:yuzune|suratina) (?:\w+ )?(?:su|tokat) (?:\w+ )?(?:dok|carp|serp|at){_NOW}\b"
)
BIND = re.compile(rf"\b(?:bagl|kelepcel|iple sar){_NOW}\b")
FREE = re.compile(
    rf"\b(?:coz|serbest birak|saliver){_NOW}\b|\b(?:ipleri|ellerini|bagini|baglarini) (?:\w+ )?(?:coz|kes){_NOW}\b"
)
#: Bilgi isteyen söz. Hâl hatır sorusu sorgu değildir.
PRESS = re.compile(
    r"\b(?:sorgul\w*|sorguya\w*|kim(?:in|e|den|le)?|neden|niye|nicin|patron\w*|gonder\w*|tuttu\w*|calis\w*|itiraf\w*|"
    r"anlat\w*|konus|konusacak\w*|konustur\w*|nereden|nereye|nerede|ne (?:ari|yapi|isti|bili|sakli)\w*|bildig\w*|dogruyu|plan\w*)\b"
)
#: Adı geçmeyen esire yapılan hamle ona işaret etmeli: "halatı bağlıyorum" kimseyi bağlamaz.
POINTED = re.compile(
    r"\b(?:onu|onun|ona|bunu|bunun|suna|sunu|(?:el|kol|bilek|bileg|ayag|ayak)(?:ler|lar)?[iu]ni|bogaz\w*|girtla\w*|"
    r"kafasini|kellesini|canini|kalbine|yuzune|suratina|isini|adam\w*|herif\w*|kadini|esir\w*|tutsa\w*|baygin\w*|yerdeki\w*)\b"
)
#: Ad geçmese de söz esire yöneliktir.
TO_CAPTIVE = re.compile(r"\b(?:sorgu\w*|esir\w*|seni|sana|senin|konusacak\w*|konustur\w*)\b")
SMALL_TALK = re.compile(r"\b(?:nasilsin|iyi misin|adin ne|kimsin|sen kimsin|susadin mi)\b")
THREAT = re.compile(
    r"\b(?:yoksa|tehdit\w*|korkut\w*|goster(?:irim|ecegim)|kirarim|keserim|oldururum|gebertirim|bicag\w*|kilic\w*|"
    r"son kez|bagir(?:iyorum|arak)|sallay\w*|sars\w*)\b"
)
#: Yenilmiş kişiye verilen aman; dövüş bitmiştir, zar istemez.
SPARED = re.compile(
    r"\b(?:(?:can|hayat)(?:ini|inizi) (?:\w+ )?bagisl(?:iyo|ar|aya|ad)\w*|oldurm(?:eyecegi[mz]|uyoru[mz]|uyom|ek istemiyo\w*)|"
    r"(?:birakiyo(?:rum|ruz|m)|birakalim|birak) (?:\w+ )?(?:gitsin|yasasin)|yasasin|yasamasina izin veriyo\w*)\b"
)
#: Karşılık vadeden söz advantage getirir: kişi kendini kurtaracak bir yol görür.
MERCY = re.compile(
    r"\b(?:serbest|birak(?:irim|acagim|iriz)|coz(?:erim|ecegim)|soz veriyorum|zarar vermey\w*|yaralarini\w*|"
    r"su veriyorum|anlasma\w*|anlasalim|karsiliginda|canini bagisl\w*|korurum|koruyacagim)\b"
)


class Captives:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def _key(scene):
        return scene.world_id, scene.campaign_id

    def rows(self, db, scene) -> dict[str, dict]:
        """Bayıltılmış kişiler. ``down``: hâlâ bilinçsiz."""
        minute = self.store.world.minute(scene, db)
        spared = self.store.deeds.spared(db, scene)
        return {
            row["npc"]: {
                "spared": row["npc"] in spared,
                "bound": bool(row["bound"]),
                "talked": bool(row["talked"]),
                "tries": row["tries"],
                "down": not row["awake"] and minute < row["since"] + OUT_MINUTES,
                "scope": row["scope"],
                "awake": bool(row["awake"]),
            }
            for row in db.execute("SELECT * FROM npc_captives WHERE world=? AND campaign=?", self._key(scene))
        }

    def visible(self, scene, audience) -> dict[str, dict]:
        """Yalnız izleyicinin de içinde bulunduğu sahnede bayıltılanlar (ölüm kaydıyla aynı kural)."""
        with self.store._transaction() as db:
            return {npc: row for npc, row in self.rows(db, scene).items() if self._seen(db, row, audience)}

    @staticmethod
    def _seen(db, row, audience):
        if audience is None:
            return True
        found = db.execute("SELECT visible_to FROM scenes WHERE scope=?", (row["scope"],)).fetchone()
        return found is not None and set(audience) <= set(json.loads(found["visible_to"]))

    def down(self, db, scene, audience=None) -> set[str]:
        return {npc for npc, row in self.rows(db, scene).items() if row["down"] and self._seen(db, row, audience)}

    def knock_out(self, db, scene, npc):
        """Yere seren darbe. Bağ ve daha önce anlattıkları olduğu gibi kalır."""
        db.execute(
            """INSERT INTO npc_captives(world,campaign,npc,scope,since) VALUES (?,?,?,?,?)
            ON CONFLICT(world,campaign,npc) DO UPDATE SET since=excluded.since, awake=0""",
            (*self._key(scene), npc, json.dumps(scene), self.store.world.minute(scene, db)),
        )

    def recovered(self, db, scene, npc):
        """Yolda iyileşti: ayakta ve serbest. Kayıt kalır; ona yeniden saldırılabilir."""
        self._set(db, scene, npc, awake=1, bound=0)

    def _set(self, db, scene, npc, **change):
        fields = ", ".join(f"{name}=?" for name in change)
        db.execute(
            f"UPDATE npc_captives SET {fields} WHERE world=? AND campaign=? AND npc=?",
            (*change.values(), *self._key(scene), npc),
        )

    def dead(self, db, scene, npc):
        db.execute("DELETE FROM npc_captives WHERE world=? AND campaign=? AND npc=?", (*self._key(scene), npc))

    # --- oyuncu sözü ------------------------------------------------------------------------
    def meant(self, text, entities, held, recent=None) -> str | None:
        """Söz hangi esire yönelik? Ad geçmiyorsa ve tek esir varsa odur."""
        named = [e.id for e in entity_mentions(text, entities) if e.id in (*NPC_TARGETS, DEFAULT_TARGET)]
        if named:
            return named[0] if named[0] in held else None
        if recent in held:
            return recent
        return next(iter(held)) if len(held) == 1 else None

    def order(self, text, entities, held, recent=None) -> tuple[str, str] | None:
        """(ne, kime): kill, wake, bind, free, spare, press. Sürmekte olan savaşta çağrılmaz."""
        npc = self.meant(text, entities, held, recent)
        if npc is None:
            return None
        spoken = QUOTED.sub(" ", text)
        phrase, kind, state = words(spoken), resolve(spoken, entities).kind, held[npc]
        if kind in {"out_of_character", "hypothetical", "planning", "uncertain", "correction"}:
            return None
        named = npc in {entity.id for entity in entity_mentions(text, entities)}
        firm = "?" not in spoken and not NOT_NOW.search(phrase) and bool(named or POINTED.search(phrase))
        if "?" not in spoken and (state["down"] or state["bound"]) and wants_blood(text):
            return "kill", npc
        if firm and state["down"] and WAKE.search(phrase):
            return "wake", npc
        if firm and not state["bound"] and BIND.search(phrase):
            return "bind", npc
        if firm and state["bound"] and FREE.search(phrase):
            return "free", npc
        aimed = named or recent == npc or POINTED.search(phrase) or TO_CAPTIVE.search(phrase)
        if "?" not in spoken and aimed and not state["spared"] and SPARED.search(phrase):
            return "free" if state["bound"] and re.search(r"\bgitsin\b", phrase) else "spare", npc
        if state["down"] or state["talked"] or SMALL_TALK.search(phrase) or not PRESS.search(words(text)):
            return None
        if named and kind != "action" or recent == npc or TO_CAPTIVE.search(phrase):
            return "press", npc
        return None

    def tie(self, scene, npc, bound: bool):
        with self.store._transaction(write=True) as db:
            self._set(db, scene, npc, bound=int(bound))

    def frame(self, scene, npc, what, text="", *, friendly=False) -> tuple[str, dict]:
        """Açılacak kontrol: (beceri, çerçeve). Her tutmayan sorgu esiri biraz daha yorar."""
        if what == "wake":
            return "medicine", {"topic": "wake:" + npc, "dc": WAKE_DC, "advantage": False}
        with self.store._transaction() as db:
            tries = self.rows(db, scene)[npc]["tries"]
        phrase = words(text)
        threat = bool(THREAT.search(phrase)) and not MERCY.search(phrase)
        frame = {
            "topic": "captive:" + npc,
            "dc": TALK_DC - 2 * min(tries, 3),
            "advantage": bool(MERCY.search(phrase)) or friendly and not threat,
        }
        return "intimidation" if threat else "persuasion", frame

    def lead(self, scene, npc) -> str | None:
        """Kişinin bildiği. Yalnız silahlı rakipler bir iz verir."""
        if npc in rivals():
            return rivals()[npc]["lead"]
        book = book_for(scene)
        return book["captive"]["lead"] if book and npc == DEFAULT_TARGET else None

    def settle(self, scene, topic, success, name) -> dict:
        """Çözülen kontrolün sonucu; DM'e ``gercek`` ya da ``sonuc`` olarak gider."""
        what, _, npc = topic.partition(":")
        with self.store._transaction(write=True) as db:
            row = self.rows(db, scene).get(npc)
            if row is None:
                return {}
            if what == "wake":
                if success:
                    self._set(db, scene, npc, awake=1)
                    return {"gercek": f"{name} öksürerek gözlerini açıyor; kendinde ama ayağa kalkacak hâli yok."}
                minute = self.store.world.minute(scene, db)
                self.store.world.advance(scene, f"captive:{npc}:{minute}", WAKE_MINUTES, database=db)
                return {"sonuc": f"{name} inliyor ama gözlerini açmıyor. Uğraşırken vakit geçiyor."}
            if not success:
                self._set(db, scene, npc, tries=row["tries"] + 1)
                book = book_for(scene)
                refuses = book["captive"]["refuses"] if book and npc == DEFAULT_TARGET else ""
                return {"sonuc": f"{name} konuşmuyor. {refuses}".strip()}
            lead = self.lead(scene, npc)
            self._set(db, scene, npc, talked=1)
            if lead is None:
                return {"gercek": f"{name} direnmeyi bırakıyor ve bildiği kadarını, saklamadan söylüyor."}
            audience = tuple(
                json.loads(
                    db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()[0]
                )
            )
            self.store.memory.remember(
                scene,
                "internal-captive:" + npc,
                level=3,
                kind="fact",
                content=f"{name} sorguda anlattı: {lead}",
                subjects=(EntityRef("npc", npc),),
                audience=audience,
                known_by=(npc,),
                database=db,
            )
            if npc in rivals():
                return {"gercek": f"{name} sonunda çözülüyor. {lead}"}
            self.store.chapters.learn(db, scene, book_for(scene)["captive"]["gives"])
            return {
                "gercek": f"{name} sonunda çözülüyor. {lead}",
                "zorunlu": [lead, book_for(scene)["captive"]["keys"]],
            }
