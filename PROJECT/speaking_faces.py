"""Konuşan yüzler: oyuncunun sözünü duyduğu ve şu an yanında olan kişiler (room-faces.js çizer).

Ayrı kayıt tutulmaz. Kimin konuştuğu oyuncunun gördüğü DM satırlarından, tavır ilişki kaydından, sözler ``deeds``
kaydından okunur. Kartın gizli alanları (dert, yalan, geçmiş) buradan hiç geçmez; bilinmeyen tavır ``None`` gider.
"""

from functools import lru_cache

from chapters import ABSENT
from npc_profiles import NPC_STATES, load_profiles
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


@lru_cache(maxsize=2048)
def _speakers(text, scene) -> tuple[str, ...]:
    return tuple(dict.fromkeys(actor for actor, *_ in voice_segments(text, scene) if actor != NARRATOR))


@lru_cache(maxsize=256)
def _parts(text, scene) -> tuple:
    return tuple(
        tuple(
            (None if actor == NARRATOR else actor, len(line), mood[0] if mood else "")
            for actor, line, *mood in segments
        )
        for _, segments in split_voice_chunks(text, scene, directed=True)
    )


@lru_cache(maxsize=256)
def _lines(text, scene) -> tuple[dict, ...]:
    return tuple(
        {"id": actor, "text": line, "mood": mood[0] if mood else ""}
        for actor, line, *mood in voice_segments(text, scene, directed=True)
        if actor != NARRATOR
    )


def _deeds(store, scene, player, npc) -> list[dict]:
    known = store.deeds.context(scene, player, {npc})
    return [
        {
            "what": STATES.get(deed["kind"], {}).get(deed["state"], DEEDS[deed["kind"]]),
            "said": deed["said"],
        }
        for deed in (known["records"] if known else [])
        if deed["player"] == player
    ][-3:]


def projection(store, scene, player, messages, has_art) -> dict:
    """``people``: yüzler, konuşma sırasıyla. ``lines``: son anlatımın sözleri. ``parts``: o anlatımın ses parçaları,
    kim ne kadar konuşuyor."""
    told = [message for message in messages if message["author"] == "dm"]
    first, last = {}, {}
    for message in told:
        for actor in _speakers(message["text"], scene):
            first.setdefault(actor, message["id"])
            last[actor] = message["id"]
    if not first:
        return {"people": [], "lines": [], "parts": []}
    seen = store.vision.present(scene, player)
    # DM ekranının koltuğu yoktur; savaş durumu oyuncuya sorulur.
    fight = {} if player == "dm" else store.combat_status(scene, player)
    down = {npc for npc, hp in fight.items() if hp == 0}
    here = {
        entity.card or entity.id: entity
        for entity in store.chapters.entities(scene, player=player)
        if entity.state != ABSENT and (seen is None or entity.id in seen or entity.id in down)
    }
    moods = store.memory.relationship_states(scene, player, (player,))
    cards = load_profiles()
    around = sorted((actor for actor in first if actor in here), key=last.get)[-LIMIT:]
    people = []
    for actor in sorted(around, key=first.get):
        entity, card = here[actor], cards[actor]
        people.append(
            {
                "id": actor,
                "name": entity.name,
                "art": f"npc-{actor}.jpg" if has_art(f"npc-{actor}.jpg") else None,
                "look": card.get("look"),
                #: Adı evrende bilinen güçlü kişi görkemli girer, figüran girişsiz konuşmaya katılır.
                "entrance": {"onemli": "grand", "figuran": None}.get(card.get("tier"), "plain"),
                "mood": NPC_STATES.get(moods.get(entity.id) or moods.get(actor)),
                "deeds": _deeds(store, scene, player, entity.id),
                "down": entity.id in down,
            }
        )
    latest = told[-1]["text"]
    return {"people": people, "lines": _lines(latest, scene), "parts": _parts(latest, scene)}
