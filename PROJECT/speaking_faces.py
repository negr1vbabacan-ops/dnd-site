"""Konuşan yüzler: oyuncunun sözünü duyduğu ve şu an yanında olan kişiler (room-faces.js çizer).

Ayrı kayıt tutulmaz. Kimin konuştuğu oyuncunun gördüğü DM satırlarından, tavır ilişki kaydından, sözler ``deeds``
kaydından okunur. Kartın gizli alanları (dert, yalan, geçmiş) buradan hiç geçmez; bilinmeyen tavır ``None`` gider.
"""

import re
from functools import lru_cache

import gathering
from chapters import ABSENT
from npc_profiles import NPC_STATES, load_profiles
from player_intent import DEFAULT_TARGET, resolve
from reflex import words
from voice_output import NARRATOR, split_voice_chunks, voice_segments

#: Sahnede aynı anda en çok bu kadar yüz durur; en son konuşanlar kalır.
LIMIT = 5
#: Oyuncunun o kişiye karşı yaptığı, kendi okuyacağı dille.
DEEDS = {
    "soz": "Söz verdin",
    "borc": "Borçlandın",
    "iyilik": "İyilik ettin",
    "zarar": "Zarar verdin",
    "ozur": "Özür diledin",
}
STATES = {"soz": {"tutuldu": "Sözünü tuttun", "tutulmadi": "Sözünü tutmadın"}, "borc": {"tutuldu": "Borcun kapandı"}}
#: Kişi oyuncuyla arasındaki son izden ve kendi son sözünden bu kadar DM satırı sonra konuşursa onu hatırladığı görünür.
APART = 6
#: Karşılığı olan izler: ekran o an hafifçe kararır. Neyin önemli olduğu yazılmaz (D03).
WEIGHTY = {"soz", "borc", "zarar"}
#: Birine fısıldanan söz. "Gizlice yürüyorum" fısıltı değildir.
WHISPERED = re.compile(r"\b(?:fisild\w*|kulagina|kulaklarina|alcak sesle|kimse duymadan)\b")


@lru_cache(maxsize=2048)
def _speakers(text, scene) -> tuple[str, ...]:
    return tuple(dict.fromkeys(actor for actor, *_ in voice_segments(text, scene) if actor != NARRATOR))


@lru_cache(maxsize=256)
def _parts(text, scene, split=split_voice_chunks) -> tuple:
    return tuple(
        tuple(
            (None if actor == NARRATOR else actor, len(line), mood[0] if mood else "")
            for actor, line, *mood in segments
        )
        for _, segments in split(text, scene)
    )


@lru_cache(maxsize=256)
def _lines(text, scene) -> tuple[dict, ...]:
    return tuple(
        {"id": actor, "text": line, "mood": mood[0] if mood else ""}
        for actor, line, *mood in voice_segments(text, scene, directed=True)
        if actor != NARRATOR
    )


def _told(deed) -> dict:
    return {"what": STATES.get(deed["kind"], {}).get(deed["state"], DEEDS[deed["kind"]]), "said": deed["said"]}


def _recalled(deeds, told, spoke) -> dict | None:
    """Uzun aradan sonra yeniden konuşan kişinin aklındaki iz: önce kapanmamış olan, sonra en yenisi.

    ``spoke``: kişinin konuştuğu DM satırları; sonuncusu şu anki anlatımdır."""
    if not deeds or not spoke or spoke[-1] != told[-1]["id"]:
        return None
    since = max(max(deed["at"] for deed in deeds), spoke[-2] if len(spoke) > 1 else 0)
    if sum(message["id"] > since for message in told) <= APART:
        return None
    return _told(max(deeds, key=lambda deed: (deed["state"] == "acik", deed["at"])))


def _weight(traces) -> int:
    """Son ağır sözün satırı. Dövüşteki darbe sayılmaz; canını bağışlamak sayılır."""
    return max(
        (
            deed["at"]
            for deed in traces
            if deed["key"].startswith("mercy:") or (deed["kind"] in WEIGHTY and not deed["key"].startswith("hit:"))
        ),
        default=0,
    )


def _hushed(player, messages, here) -> str | None:
    """Oyuncunun son sözü bir kişiye fısıldandıysa o kişi. Masada başka söz söylenince fısıltı biter."""
    last = next((message for message in reversed(messages) if message["author"] != "dm"), None)
    if last is None or last["author"] != player or not WHISPERED.search(words(last["text"])):
        return None
    target = resolve(last["text"], tuple(here.values())).target_id
    return next((actor for actor, entity in here.items() if entity.id == target), None)


def projection(store, scene, player, messages, has_art) -> dict:
    """``people``: yüzler, konuşma sırasıyla. ``lines``: son anlatımın sözleri. ``parts``: o anlatımın ses parçaları,
    kim ne kadar konuşuyor. ``whisper``: oyuncunun fısıldadığı kişi. ``weight``: son ağır sözün satırı."""
    told = [message for message in messages if message["author"] == "dm"]
    first, spoke = {}, {}
    for message in told:
        for actor in _speakers(message["text"], scene):
            first.setdefault(actor, message["id"])
            spoke.setdefault(actor, []).append(message["id"])
    traces = store.deeds.traces(scene, player)
    if not first:
        return {"people": [], "lines": [], "parts": [], "whisper": None, "weight": _weight(traces)}
    seen = store.vision.present(scene, player)
    # DM ekranının koltuğu yoktur; savaş durumu oyuncuya sorulur.
    fight = {} if player == "dm" else store.combat_status(scene, player)
    held = {} if player == "dm" else store.captives.visible(scene, (player,))
    # Yenilip ayılan kişinin canı sıfırdır ama gözü açıktır.
    down = {npc for npc, hp in fight.items() if hp == 0 and (npc not in held or held[npc]["down"])}
    here = {
        entity.card or entity.id: entity
        for entity in store.chapters.entities(scene, player=player)
        if entity.state != ABSENT and (seen is None or entity.id in seen or entity.id in down)
    }
    moods = store.memory.relationship_states(scene, player, (player,))
    cards = load_profiles()
    around = sorted((actor for actor in first if actor in here), key=lambda actor: spoke[actor][-1])[-LIMIT:]
    people = []
    for actor in sorted(around, key=first.get):
        entity, card = here[actor], cards[actor]
        own = [deed for deed in traces if deed["own"] and deed["npc"] == entity.id]
        commoner = card.get("tier") == "figuran" or entity.id == DEFAULT_TARGET
        people.append(
            {
                "id": actor,
                "name": entity.name,
                "art": f"npc-{actor}.jpg" if has_art(f"npc-{actor}.jpg") else None,
                "look": card.get("look"),
                #: Evrende gücü bilinen kişi görkemli girer; figüran ve adsız haydut girişsiz konuşmaya katılır.
                "entrance": None if commoner else "grand" if card.get("tier") == "onemli" else "plain",
                "mood": NPC_STATES.get(moods.get(entity.id) or moods.get(actor)),
                "deeds": [_told(deed) for deed in own[-3:]],
                "recalls": _recalled(own, told, spoke[actor]),
                "down": entity.id in down,
                #: Baygın yüz solar, ölen kişinin yüzü siyaha döner.
                "dead": entity.id in down and entity.id not in held,
            }
        )
    latest = told[-1]["text"]
    split = gathering.chunks if told[-1]["id"] == store.adventure.gathered_in(scene) else split_voice_chunks
    return {
        "people": people,
        "lines": _lines(latest, scene),
        "parts": _parts(latest, scene, split),
        "whisper": _hushed(player, messages, {actor: here[actor] for actor in around}),
        "weight": _weight(traces),
    }
