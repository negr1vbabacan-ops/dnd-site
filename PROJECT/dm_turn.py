"""Server-only scene context and replaceable DM decision seam."""

import re
from dataclasses import dataclass, replace
from time import perf_counter

import addressing
import gathering
import intro
import journey_map
import own_past
from adventure import StoryState
from backstory import due
from chapter_book import all_books
from chapters import Stage
from combat_intent import fight_target
from d20_odds import AttackOdds
from interludes import YIELDS, without_opening
from memory_store import EntityRef, MemoryRecord, matches, terms
from npc_profiles import (
    SHIFTS,
    come_back,
    detect_shift,
    is_extra,
    load_profiles,
    moods,
    on_the_road,
    resolve_shift,
    scene_cast,
)
from old_words import EARLIER_CHARS, earlier, names_said, retold, returning, returns_now, wishes
from old_words import TOLD_LIMIT as TOLD_LINES
from openings import load_openings, opening_for
from player_intent import (
    LOCALS,
    VISITORS,
    Entity,
    Intent,
    card_id,
    entity_mentions,
    recent_target,
    resolve,
    scene_entities,
    visitor_for,
    with_context_target,
)
from recap import facts, plain
from reflex import words
from roll_intent import RollRequest, rule_question
from roll_intent import detect as detect_roll
from rules_room import ABILITIES
from table_rules import table_rule
from turkish_speech import MINE
from v4_campaign import public_context as v4_public_snapshot
from v4_turn import FORBIDDEN, PARTIAL, committed
from vision import reply
from voice_output import voice_segments
from whispers import heard_by

from game_store import GameStore, Scene


@dataclass(frozen=True)
class TurnContext:
    question: str
    scene: Scene
    action: str
    target_fallen: bool
    attack_odds: AttackOdds | None
    recent_dialogue: tuple[tuple[str, str], ...]
    fallen_npcs: tuple[str, ...] = ()
    previous_attacks: tuple[tuple[str, str, str], ...] = ()
    known_fallen_npcs: tuple[str, ...] | None = None
    memories: tuple[MemoryRecord, ...] = ()
    memory_lookup_ms: float = 0.0
    adventure: StoryState | None = None
    npc_context: dict | None = None
    world_minute: int | None = None
    combat: bool = False
    #: Süren savaşta karşı taraftaki kişi (rules_room.FOES anahtarı).
    foe: str | None = None
    spoken: bool = False
    player: str | None = None
    alternatives: tuple[str, ...] = ()
    player_character: dict | None = None
    v4_public_context: dict | None = None
    character_memory: dict | None = None
    #: DX16: the table's lines & veils, merged and unattributed. None when nobody wrote any.
    table_safety: dict | None = None
    #: Olaydan önceki bekleyiş (gathering.brief). Doluysa ``adventure`` None'dır: DM olayı bilmez.
    hall: dict | None = None
    #: Masadaki oyuncu satırının id'si; yalnız sunucu kayıtları (DM tur kaydı) için.
    message_id: int | None = None
    #: Oyuncu satırından çıkan zar niyeti (roll_intent.detect); yalnız ipucu/teyit.
    roll_request: RollRequest | None = None
    #: Masada bu oyuncuyu bekleyen kontrol: {"label", "origin"}. DM sonucu anlatmaz.
    pending_check: dict | None = None
    #: Az önce motorun çözdüğü kontrol: {"label", "success", "natural"}. DM buna uyar.
    resolved_check: dict | None = None
    #: Motorun az önce çözdüğü hamle, olduğu gibi: DM yalnız bunu sahneye çevirir.
    resolved_action: str | None = None
    #: Macera bu hamleyle bitti ve sonu henüz anlatılmadı.
    closing: bool = False
    #: Oyuncunun son konuştuğu kişi: "tokat attım" gibi hedefsiz saldırıyı ona bağlar.
    context_target: str | None = None
    #: Oyuncunun masa dışı (OOC) kanalına yazdığı son notlar; oyun içi söz değildir.
    ooc_notes: tuple[str, ...] = ()
    #: True: bu çağrı masa dışı kanalındaki satıra yanıt; DM kısa ve oyun dışı yanıt verir.
    ooc_reply: bool = False
    #: Son pencerenin dışında kalan, ilgili veya söz/karar içeren eski sahne satırları.
    earlier_dialogue: tuple[tuple[str, str], ...] = ()
    #: DM'in sorulan konuda daha önce anlattıkları (old_words.retold); soru değilse boş.
    told_before: tuple[str, ...] = ()
    #: Oyuncuların DM'den kalıcı istekleri: "bundan sonra kısa anlat" (old_words.wishes).
    wishes: tuple[str, ...] = ()
    #: Oyuncunun bu sahnede söyledikleri; yanındaki herkes duymuştur. DM'e sorduğu eski sözünün cevabı buradan çıkar.
    own_words: tuple[str, ...] = ()
    #: Kendiliğinden geri dönecek eski söz: (oyuncu, söz); sırası değilse None (old_words.returning).
    old_line: tuple[str, str] | None = None
    #: Sahnede şimdiye dek anılan adlar: daha önce konan ad uydurma sayılmaz.
    names_said: frozenset[str] = frozenset()
    #: Masanın hep birlikte yaşadığı, sunucunun kesinleştirdiği olaylar (recap.facts); hep DM'in önünde durur.
    happened: tuple[str, ...] = ()
    #: Oyuncuların muhataba daha önce söyledikleri: o kişi bunları bilir.
    told_to: tuple[str, ...] = ()
    #: Sahnede daha önce duyulan DM satırları; NPC aynı sözü ileride yeniden söylemesin.
    heard: tuple[str, ...] = ()
    #: Oyuncunun bu turda bir NPC'de bıraktığı iz: (npc, tür). Sunucu yanıttan sonra kaydeder.
    npc_shift: tuple[str, str] | None = None
    #: Eşya, kese ve inanış kaydı (goods.Goods.context). Açılmamış hakikat burada olmaz.
    goods: dict | None = None
    #: Konuşan oyuncunun iç sesi (whispers.heard_by). Öbür oyuncular görmez; anlatım bunu tekrarlamaz.
    inner_voice: tuple[str, ...] = ()
    #: Muhatap hâlâ kartsız bir figüran; model her tür izi önerebilir.
    extra_target: bool = False
    #: Bu masada geçide yolu düşen özgün kişi (player_intent.VISITORS).
    visitor: Entity | None = None
    #: Sahnenin bugünkü hâli: yer, konuklar, geride kalanlar, esirler (chapters.Stage).
    stage: Stage = Stage()
    #: Çözülen vuruştan sonra rakibin hâli ve derdi (combat_prose.foe_note).
    foe_note: str | None = None
    #: Doluysa bu çağrı oturum özetidir: yalnız bu olgular anlatılır (recap.facts).
    recap: tuple[str, ...] = ()
    #: Hayal gücü ekranındaki yer: görülen, duyulan, oradaki kişiler (vision.Vision.context).
    vision: dict | None = None
    #: Yanındaki kişilerle arasındaki sözler, borçlar ve zararlar (deeds.Deeds.context).
    deeds: dict | None = None
    #: DM'in bu hamlede araya girip attığı zar (interludes.Interludes); sonucu sunucu belirledi.
    interlude: dict | None = None
    #: Bu oyuncuyla aynı anda konuşanlar: (koltuk, karakter adı, söz). Tek cevap hepsini karşılar.
    together: tuple[tuple[str, str, str], ...] = ()
    #: Daha önce araya giren zarların bu oyuncunun yanında yaşanan sonuçları.
    interludes: tuple[dict, ...] = ()
    #: Oyuncunun andığı, haritasındaki küçük yerler (journey_map.said_landmarks).
    landmarks: tuple[dict, ...] = ()

    #: Oyuncunun kendisine okunabilecek geçmiş kaydı (own_past.record); secret ve gizli cümle içermez.
    own_record: dict | None = None
    #: Oyuncuların sahnede duyulan sözleri: kişi ancak bunlardan bir yakını ya da adı bilebilir.
    said_aloud: str = ""
    #: Bu söz sahneye değil masadaki DM'e: kendi geçmişini soruyor ya da "DM," diye sesleniyor.
    to_table: bool = False
    #: Oyuncunun önceki kendi sözleri, eskiden yeniye (en çok altı).
    own_lately: tuple[str, ...] = ()

    def entities(self, *, similar_name_fixture=False):
        entities = scene_entities(
            self.scene,
            self.target_fallen,
            similar_name_fixture=similar_name_fixture,
            visitors=self.stage.guests or ((self.visitor,) if self.visitor else ()),
        )
        entities = self.stage.place(entities)
        known = self.fallen_npcs if self.known_fallen_npcs is None else self.known_fallen_npcs
        return tuple(
            replace(entity, state="yerde, konuşamaz ve eylem yapamaz" if entity.id in known else "sahnede değil")
            if entity.id in self.fallen_npcs and entity.id not in self.unconscious
            else entity
            for entity in entities
        )

    @property
    def unconscious(self) -> frozenset:
        """Yerde ama hayatta: baygın yatanlar."""
        return frozenset(npc for npc, held in (self.stage.captives or {}).items() if held["down"]) - self.stage.absent

    @property
    def intent(self) -> Intent:
        return with_context_target(resolve(self.action, self.entities()), self.context_target)

    def asks_for_recall(self, intent: Intent) -> bool:
        return intent.kind == "npc_speech" and bool(
            re.search(
                r"\b(?:\w*hatirli\w*|\w*hatirla\w*|gecen oturum\w*|onceki oturum\w*|daha once|"
                r"verilen soz\w*|verdigin soz\w*|soz vermis\w*|gecmiste)\b",
                words(self.action),
            )
        )

    def unverified_recall(self, intent: Intent) -> bool:
        lived = (self.npc_context or {}).get("relationship_events", {}).get(intent.target_id)
        # Az önce konuşulan ya da masanın yaşadığı bir şey varken kişi "söyleyecek bir şeyim yok" demez.
        met = any(author != "dm" for author, _ in self.recent_dialogue)
        eventful = len(self.happened) > 1 or getattr(self.adventure, "ending", "")  # tek satır yalnız şu anki hâldir
        known = self.told_to or self.memories or self.earlier_dialogue or lived or eventful or met
        return not known and self.asks_for_recall(intent)


RECENT_WINDOW = 20
SAID_BEFORE = 3


def said_before(older, npcs, scene):
    """Yakın pencereden düşmüş satırlarda her kişinin kendi son sözleri: aynı ağız, çelişmeyen beyan."""
    lines = {}
    people = {card_id(scene, npc): npc for npc in npcs}
    for author, text in older:
        if author == "dm":
            for actor, line, *_ in voice_segments(text, scene):
                if actor in people:
                    lines.setdefault(people[actor], []).append(line[:EARLIER_CHARS])
    return {npc: said[-SAID_BEFORE:] for npc, said in lines.items()}


TOLD_LIMIT = 6


def told_to(dialogue, npc, entities, query) -> tuple[str, ...]:
    """Oyuncuların bu kişiye söyledikleri, sahnenin tamamından: soruya değenler ve en yeniler, söylenme sırasıyla.

    Adı bir kez söylenen kişiyle konuşma sürer: ardından gelen adsız söz de ona söylenmiştir."""
    if npc is None:
        return ()
    said, partner = [], {}
    for author, text in dialogue:
        if author == "dm":
            continue
        intent = resolve(text, entities)
        if intent.kind == "npc_speech":
            partner[author] = intent.target_id
        elif intent.kind != "open" or intent.target_id:
            partner[author] = None
        if partner.get(author) == npc:
            said.append(text[:EARLIER_CHARS])
    wanted = terms(query)
    best = sorted(range(len(said)), key=lambda i: (-matches(wanted, terms(said[i])) if wanted else 0, -i))[:TOLD_LIMIT]
    return tuple(said[i] for i in sorted(best))


def ooc_notes_for(history, player) -> tuple[str, ...]:
    """Oyuncunun masa dışı notları, son iki DM anlatımından bu yana (en çok 3).

    Bunlar DM'e yönergedir ("kısa anlat", "o zarı yanlış açtın"); oyun içi söz sayılmaz."""
    dm_lines = [
        entry["id"] for entry in history if entry["author"] == "dm" and entry.get("channel", "character") != "table"
    ]
    floor = dm_lines[-2] if len(dm_lines) >= 2 else 0
    notes = [
        entry["text"]
        for entry in history
        if entry["id"] > floor and entry.get("channel") == "table" and entry["author"] == player
    ]
    return tuple(note[:300] for note in notes[-3:])


def _present(store, scene, player, people) -> set[str]:
    """Oyuncunun yanındaki kişiler. Kartsız mahsur kişi yalnız hayal gücü ekranında yazar."""
    seen = store.vision.present(scene, player)
    return {entity.id for entity in people} if seen is None else set(seen)


def build_turn(
    store: GameStore,
    scene: Scene,
    player: str,
    action: str,
    *,
    memory_budget=1050,
    spoken=False,
    alternatives=(),
    current_message_id=None,
    v4_public_context=None,
    table_safety=None,
    together=(),
) -> TurnContext:
    """``together``: aynı cevapta karşılanacak öbür oyuncu sözleri (dm_queue.Line)."""
    state = store.view(scene, player)
    history = store.table_messages(scene, player)
    if current_message_id is not None:
        # Sırada bekleyen sonraki sözler henüz söylenmemiş sayılır; onların kendi turu gelecek.
        history = [entry for entry in history if entry["author"] == "dm" or entry["id"] <= current_message_id]
    if together:  # henüz cevaplanmadılar: geçmişte değil, kendi kayıtlarında dururlar
        joined = {line.id for line in together}
        history = [entry for entry in history if entry["id"] not in joined]
    health = store.combat_status(scene, player)
    adventure, _ = store.adventure.snapshot(scene)
    hall = gathering.brief(scene, adventure)
    store.scene_audience(scene, player)  # erişim denetimi
    # Yalnız yan yana duranlar aynı şeyi görür; başka yerdeki arkadaşın yaşadığı bu tura girmez.
    audience = store.vision.company(scene, player)
    stage = store.chapters.stage(scene, audience, player)
    visitor = visitor_for(scene) if adventure is not None and not (hall or stage.there) else None
    entities = stage.place(scene_entities(scene, state["hp"] == 0, visitors=stage.guests))
    channel_lines = [entry for entry in history if entry["id"] != current_message_id]
    own_entries = [
        entry for entry in channel_lines if entry["author"] == player and entry.get("channel", "character") != "table"
    ]
    own_lines = [entry["text"] for entry in own_entries]
    # Hedefsiz "Saldırıyorum!" sahnedeki düşmanadır; az önce konuşulan yoldaşa değil.
    context_target = fight_target(action, entities, stage.enemy) or recent_target(own_lines[-4:], entities)
    intent = with_context_target(resolve(action, entities), context_target)
    odds = (
        store.dm_attack_odds(scene, intent.target_id, player=player)
        if intent.attack and intent.target_id in health
        else None
    )
    if not intent.attack and state["can_attack"]:
        odds = store.dm_attack_odds(scene)
    previous_attacks = {}
    for event in state["events"]:
        target = event.get("target_id")
        if target in health:
            previous_attacks[(target, event["actor"])] = event.get(
                "reaction", "fallen" if event["hp"] == 0 else ("wounded" if event["hit"] else "defensive")
            )
    held = stage.captives or {}
    for npc in held:  # ayılan esirin "yere düştü" kaydı eskidir
        if not held[npc]["down"]:
            previous_attacks = {key: reaction for key, reaction in previous_attacks.items() if key[0] != npc}
    fallen = tuple(target for target, hp in health.items() if hp == 0)
    known = (store.known_deaths(scene, audience) | {npc for npc in held if held[npc]["down"]}) - stage.absent
    people = [
        entity
        for entity in entities
        if entity.id.startswith(("guard_", "companion_", "opponent_", "rescuer_", "worker_"))
        and entity.id not in fallen
    ]
    if stage.back:  # söz ona değilse buranın kişileri önce gelir
        people.sort(key=lambda entity: entity.id == stage.back["id"])
    addressed = [entity for entity in people if entity.id == intent.target_id and intent.kind == "npc_speech"]
    speakers = [entity.id for entity in addressed or people]
    name_terms = set().union(*(terms(" ".join((entity.name, *entity.aliases))) for entity in people))
    query = " ".join(word for word in words(action).split() if word not in name_terms)
    started = perf_counter()
    memories = store.memory.retrieve(
        scene,
        query,
        viewers=audience,
        speakers=tuple(speakers),
        subjects=tuple(EntityRef("npc", entity.id) for entity in addressed),
        budget=memory_budget,
        exclude_relationships=True,
    )
    memory_lookup_ms = (perf_counter() - started) * 1000
    shared = [
        entry
        for entry in history
        if entry["id"] != current_message_id
        and entry.get("channel", "character") != "table"
        and resolve(entry["text"], ()).kind != "out_of_character"
    ]
    dialogue = tuple(
        (entry["author"], without_opening(entry["text"]) if entry["author"] == "dm" else entry["text"])
        for entry in shared
    )
    told_lines = shared
    npc_context = None
    npc_shift = None
    extra_target = False
    if adventure is not None:
        present = {entity.id for entity in people}
        kind = detect_shift(action, intent) if intent.target_id in present else None
        if kind:
            lived = store.memory.relationship_context(scene, (intent.target_id,), player, audience)
            change = resolve_shift(kind, lived.get(intent.target_id, []))
            kind = kind if change else None
        npc_shift = (intent.target_id, kind) if kind else None
        promoted = store.memory.npcs_with_history(scene, audience) | ({intent.target_id} if kind else set())
        focus = dict.fromkeys(
            entity_id
            for entity_id in (intent.target_id, *(e.id for e in entity_mentions(action, people)), context_target)
            if entity_id in present
        )
        cast, extras = scene_cast(addressed or people, tuple(focus), promoted)
        if stage.hall is not None:
            cast = {npc: gathering.card(card, stage.hall.get(npc, {})) for npc, card in cast.items()}
        if stage.there:
            cast = {npc: on_the_road(card) if npc.startswith("companion_") else card for npc, card in cast.items()}
            if stage.back and stage.back["id"] in cast:
                cast[stage.back["id"]] = come_back(cast[stage.back["id"]], stage.back["goal"])
        extra_target = intent.target_id in present and is_extra(intent.target_id, promoted)
        if cast or extras:
            events = store.memory.relationship_context(scene, tuple(cast), player, audience)
            if npc_shift:
                events.setdefault(npc_shift[0], []).append({"change": change, "event": f"Şu an: {SHIFTS[kind][1]}"})
            npc_context = {
                "profiles": cast,
                "current_player": player,
                "relationship_events": events,
                "moods": moods(cast, events, lambda npc: card_id(scene, npc)),
            }
            table_events = {}
            for other in store.scene_seats(scene):
                if other != player:
                    for npc, seen in store.memory.relationship_context(scene, tuple(cast), other, audience).items():
                        table_events.setdefault(npc, []).extend({"player": other, **event} for event in seen[-2:])
            if table_events:
                npc_context["table_events"] = table_events
            if said := said_before(dialogue[:-RECENT_WINDOW], cast, scene):
                npc_context["said_before"] = said
            if visitor and visitor.id in present:
                card = load_profiles()[visitor.id]
                met = any(entity_mentions(text, (visitor,)) for _, text in (*dialogue, (player, action)))
                npc_context["visitor"] = {"ad": card["name"], "gorunus": card["look"], "tanisildi": met}
            if extras:
                npc_context["figuranlar"] = extras
    rules = store.rules.projection(scene, player) if scene.scene_id == "alley" else {}
    sheet = rules.get("sheet")
    player_character = None
    if sheet and sheet.get("name"):
        player_character = {key: sheet[key] for key in ("name", "species", "archetype", "background", "equipment")}
        player_character["ability_scores"] = dict(zip(ABILITIES, sheet["scores"]))
        player_character["ability_modifiers"] = dict(zip(ABILITIES, sheet["modifiers"]))
        # SRD 5.2.1 sheets: the DM names a skill the character really has (no guessing).
        # LB40: a non-SRD people also brings its look and how strangers react to it.
        for key in (
            "skills",
            "saves",
            "feats",
            "level",
            "proficiency",
            "speed",
            "lineage",
            "homeland",
            "species_note",
            "species_reaction",
            "species_lore",
        ):
            if sheet.get(key) is not None:
                player_character[key] = sheet[key]
        if store.rules.condition(scene, player) == "down":
            player_character["condition"] = "0 HP, baygın: konuşamaz, hareket edemez"
        before = [name for who, name in store.rules.fallen(scene).items() if who.startswith(player + ".")]
        if before:
            player_character["predecessor"] = (
                f"{before[-1]} öldü; bu oyuncunun o zamana kadarki sözleri ona aitti. Bu karakter hikâyeye sonradan katıldı."
            )
    lately = " ".join([action, *(entity.name for entity in addressed), *(text for _, text in dialogue[-4:])])
    pending = store.rules.pending_check(scene, player) if scene.scene_id == "alley" else None
    pending_check = (
        {"label": pending.get("label") or pending["ability"], "origin": pending.get("auto") or "dm"}
        if pending and pending["player"] == player
        else None
    )
    interlude, interludes = (
        store.interludes.context(scene, player, current_message_id) if adventure is not None else (None, ())
    )
    # Araya giren zorunlu zar o turun olayıdır; geçmişe dokunuş onunla aynı söze binmez.
    calm = adventure is not None and not rules.get("combat") and not pending
    calm = calm and (interlude is None or interlude["kind"] in YIELDS)
    touch_count = 0
    if calm:
        # Araya giren zarın kestiği dokunuş kaybolmaz, bir sonraki söze kalır.
        touch_count, broken = len(own_entries) + 1, store.interludes.broken(scene, player)
        # Başkasının turunda cevaplanan söze de geçmiş dokunmadı.
        broken |= store.answered_together(scene)
        while not due(touch_count) and touch_count > 1 and own_entries[touch_count - 2]["id"] in broken:
            touch_count -= 1
    character_memory = (
        store.characters.dm_context(scene, player, audience, tuple(speakers), focus=lately, count=touch_count) or None
    )
    if character_memory and character_memory.get("past_touch"):
        interlude = None  # isteğe bağlı zar, sırası gelen geçmişe yer açar
    own_words, old_line = (), None
    renewed = bool((player_character or {}).get("predecessor"))  # eski sözler ölen karakterindi
    if adventure is not None and not renewed:
        said = len(own_entries) + 1
        due_now = calm and returns_now(said) and not (character_memory or {}).get("past_touch")
        if due_now or intent.kind in {"question", "open"}:
            # Yanındaki arkadaşın duymadığı söz ortaya söylenmez.
            for other in set(audience) - {player}:
                heard_ids = {entry["id"] for entry in store.table_messages(scene, other)}
                shared = [entry for entry in shared if entry["id"] in heard_ids]
            own_words = tuple(entry["text"] for entry in shared if entry["author"] == player)
        if due_now:
            lines = [(entry["author"], entry["text"]) for entry in shared]
            told = [(at, text) for at, (author, text) in enumerate(lines) if author == "dm"]
            if old_line := returning(lines[:-RECENT_WINDOW], told, said):
                interlude = None
    # Açılış konuşması hikâye kanalında durmaz ama DM onu da kendisi anlattı.
    opened = intro.told(store, scene) if adventure is not None else None
    whole = ((("dm", opened["text"]),) if opened else ()) + dialogue
    split = len(whole) - len(dialogue[-RECENT_WINDOW:])
    asking = intent.kind in {"question", "open", "npc_speech"} or "?" in action
    told_before = ()
    if asking:
        # Cevap ortaya söylenir: yanındaki arkadaşın duymadığı anlatım buraya girmez.
        ears = [{entry["id"] for entry in store.table_messages(scene, other)} for other in set(audience) - {player}]
        open_lines = [line for line, entry in zip(dialogue, told_lines) if all(entry["id"] in ids for ids in ears)]
        told_before = retold(
            [text for author, text in (*whole[: len(whole) - len(dialogue)], *open_lines) if author == "dm"], action
        )
    own_record = own_past.record((store.characters.projection(scene, player) or {}).get("own"), sheet)
    before = tuple(entry["text"] for entry in own_entries[-6:])
    # Hamle bildiren söz "DM," diye başlasa da oyundur; soru ve itiraz masadadır.
    to_table = own_past.asks(action, own_record, following=bool(before) and own_past.asks(before[-1], own_record))
    to_table = to_table and intent.target_id not in {entity.id for entity in addressed}
    to_table = to_table or addressing.to_dm(action) and (intent.kind == "question" or not MINE.search(words(action)))
    return TurnContext(
        own_record=own_record,
        said_aloud=own_past.spoken_aloud([*dialogue, (player, action)]),
        to_table=bool(to_table) and not intent.attack,
        own_lately=before,
        interlude=None if to_table else interlude,
        interludes=interludes,
        landmarks=(
            journey_map.said_landmarks(scene, store.chapters.state(scene), action) if adventure is not None else ()
        ),
        question="Bu duruma göre şu an ne yapılmalı?",
        context_target=context_target,
        ooc_notes=ooc_notes_for(channel_lines, player),
        scene=scene,
        action=action,
        target_fallen=state["hp"] == 0,
        attack_odds=odds,
        # Off-table lines (channel="table") never enter the DM's in-fiction history.
        # Without this the DM read a spoken "masa dışı" line as table talk and answered
        # it in character ("Selma masa dışı sözlerine kaşlarını çatıp...").
        recent_dialogue=dialogue[-RECENT_WINDOW:],
        earlier_dialogue=earlier(whole[:split], query, told=TOLD_LINES, named=action),
        told_before=told_before,
        wishes=wishes(
            entry["text"]
            for entry in channel_lines
            if entry["author"] != "dm" and (entry.get("channel") == "table" or addressing.to_dm(entry["text"]))
        ),
        heard=tuple(text for author, text in dialogue if author == "dm")[-40:],
        own_words=own_words,
        old_line=old_line,
        names_said=names_said((*whole, *((line.seat, line.text) for line in together)))
        | (own_past.names_in(own_record) if to_table else frozenset()),
        together=tuple(
            (line.seat, (store.rules.projection(scene, line.seat).get("sheet") or {}).get("name") or "", line.text)
            for line in together
        ),
        told_to=told_to(dialogue, addressed[0].id if addressed else None, entities, query),
        happened=tuple(facts(store, scene, player)[1:]) if adventure is not None else (),
        fallen_npcs=fallen,
        known_fallen_npcs=tuple(sorted(known)),
        memories=tuple(memories),
        memory_lookup_ms=memory_lookup_ms,
        adventure=None if hall else adventure,
        hall=hall,
        npc_context=npc_context,
        npc_shift=npc_shift,
        extra_target=extra_target,
        goods=store.goods.context(scene, player, current_message_id, near=tuple(e.id for e in people))
        if adventure is not None
        else None,
        # Ekranın kullandığı aynı satırlar: DM, oyuncunun duymadığını duymuş sanmasın.
        inner_voice=tuple(item["text"] for item in heard_by(store, scene, player, history))
        if scene.scene_id == "alley"
        else (),
        deeds=store.deeds.context(scene, player, _present(store, scene, player, people), current_message_id)
        if adventure is not None
        else None,
        visitor=visitor,
        stage=stage,
        vision=store.vision.context(scene, player) if scene.scene_id == "alley" else None,
        world_minute=store.world.minute(scene) if adventure is not None else None,
        combat=rules.get("combat", False),
        foe=rules["foe"] if rules.get("combat") else None,
        player_character=player_character,
        spoken=spoken,
        alternatives=alternatives,
        player=player,
        previous_attacks=tuple((target, actor, reaction) for (target, actor), reaction in previous_attacks.items()),
        character_memory=character_memory,
        table_safety=table_safety or None,
        message_id=current_message_id,
        roll_request=detect_roll(action),
        pending_check=pending_check,
        v4_public_context=(v4_public_context if v4_public_context is not None else v4_public_snapshot(store, scene)),
    )


@dataclass(frozen=True)
class Decision:
    narration: str
    allow_attack: bool = False
    target_id: str | None = None
    adventure_move: tuple[str, str, bool] | None = None
    #: DM'in istediği yetenek kontrolü: (SRD beceri ya da yetenek anahtarı, zorluk).
    check: tuple[str, str] | None = None
    #: Figüranda kalan iz için modelin önerisi; sunucu yalnız figüran muhatapta kabul eder.
    npc_shift: str | None = None
    #: Model araya giren zarı anlattıysa sorusu ("" : soru yazmadı). None: cevap modelden gelmedi.
    interlude: str | None = None
    #: Cevap ``TurnContext.together`` sözlerini görerek yazıldı; değilse o sözler kendi turunu alır.
    covers: bool = False
    # True when the line did not come from the DM model but from a canned local
    # fallback. The table has to say that instead of presenting it as a reply.
    fallback: bool = False


def validate_turn(turn, decision):
    """Last common boundary before advancement, attack approval and playback."""
    # Never let the model confer automatic success from a claimed natural roll.
    claim = words(decision.narration)
    if re.search(r"\b(?:dogal|nat) (?:20|yirmi)\b", claim) and re.search(
        r"\b(?:imkansiz\w*|otomatik|kesin basari)\b", claim
    ):
        return Decision(PARTIAL)
    if FORBIDDEN.search(words(decision.narration)):
        return Decision("Bu bilgi masaya açık değil.")
    # An elliptical continuation may open the existing confirmation prompt only.
    move = decision.adventure_move
    if turn.intent.kind == "open" and move and move[2] and move[0] != "withdraw" and not decision.allow_attack:
        return decision
    if not committed(turn) and (move or decision.allow_attack):
        # Model planı olmuş gibi anlattı: anlatısı yayınlanmaz, oyuncuya "bu bir plan mı?" diye de sorulmaz.
        return Decision("Bu şimdilik söz olarak duruyor; çevrende hiçbir şey yerinden oynamadı.")
    return decision


def unknown_memory(name: str) -> Decision:
    return Decision(f"{name} duraksıyor. Bu konuda söyleyebileceği bir şey olmadığını belirtiyor.")


#: Yolcuların savaş açılışı; açılışın kendi kişileri OPENINGS.json'dadır.
VISITOR_FIGHTS = {
    "worker_ambroz": "Ambroz şapkasını göğsüne bastırıp geriliyor. Savaş başladı.",
    "worker_ziri": "Ziri mektubu koynuna sokup çevikçe geriliyor. Savaş başladı.",
    "worker_dorn": "Dorn sırtını kayaya veriyor, gözleri kaçacak yer arıyor. Savaş başladı.",
    "worker_urda": "Urda boş ellerini gösterip kemere doğru çekiliyor. Savaş başladı.",
    "worker_marga": "Marga çantasını önüne siper edip geri çekiliyor. Savaş başladı.",
}


LOCAL_FIGHTS = {person["id"]: person["fight"] for book in all_books().values() for person in book["people"]}


def fight_opening(scene, foe: str) -> str:
    """Savaş açılırken okunan cümle: rakip, bu masanın kişilerinden biri ya da yolcu."""
    return (opening_for(scene)["fight"] | VISITOR_FIGHTS | LOCAL_FIGHTS)[foe]


def local_dm(turn: TurnContext) -> Decision:
    """Small local fallback for the demo, independent of the background rules."""
    intent = turn.intent
    closed_npcs = set((turn.v4_public_context or {}).get("closed_npcs", ()))
    if intent.target_id and intent.target_id in closed_npcs:
        return Decision("Konuşma sona erdi. Yanıt gelmiyor.")
    if intent.target_id in turn.fallen_npcs:
        target = next(entity for entity in turn.entities() if entity.id == intent.target_id)
        if turn.known_fallen_npcs is not None and target.id not in turn.known_fallen_npcs:
            return Decision(f"{target.name} burada yok. Sana karşılık veren olmuyor.")
        if target.id in turn.unconscious:
            return Decision(f"{target.name} baygın yatıyor. Göğsü inip kalkıyor ama seni duymuyor.")
        return Decision(f"{target.name} yerde hareketsiz. Sana karşılık vermiyor.")
    if turn.unverified_recall(intent):
        target = next(entity for entity in turn.entities() if entity.id == intent.target_id)
        return unknown_memory(target.name)
    if intent.attack and turn.attack_odds is not None:
        target = next(entity for entity in turn.entities() if entity.id == intent.target_id)
        return Decision(
            f"{target.name} yaklaşan hamleye karşı savunmaya geçiyor.", allow_attack=True, target_id=intent.target_id
        )
    if intent.attack and turn.combat and intent.target_id == turn.foe:
        return Decision(fight_opening(turn.scene, turn.foe))
    if turn.stage.chapter:
        return Decision(turn.stage.chapter["idle"])
    if turn.hall:
        return Decision(turn.hall["idle"][0])
    if turn.target_fallen:
        return Decision(opening_for(turn.scene)["enemy_down"])
    if turn.scene.scene_id == "secret":
        return Decision("Köşedeki fener kısık yanıyor. Konuşacaklarını duyabilecek başka biri görünmüyor.")
    return Decision(opening_for(turn.scene)["idle"])


def local_moves(scene) -> dict[str, list[str]]:
    """Masanın kendi açılışındaki hazır hamleler: cümle -> (adım, risk, anlatı)."""
    return opening_for(scene)["moves"]


def local_adventure_dm(turn):
    action = local_moves(turn.scene).get(turn.action)
    if turn.scene.scene_id == "alley" and turn.adventure and action and not turn.combat:
        step, risk, narration = action
        if step == "extract" and turn.adventure.signal and turn.adventure.secure:
            risk = "safe"
        return Decision(narration, adventure_move=(step, risk, False))
    if turn.recap:
        return Decision(plain(list(turn.recap)), fallback=True)
    if not turn.combat and (rule := rule_question(turn.action) or table_rule(turn.action)):
        return Decision(rule)
    if said := reply(turn):
        return Decision(said)
    if turn.adventure and turn.intent.kind == "question" and not turn.adventure.ending:
        return Decision(opening_for(turn.scene)["question"])
    return local_dm(turn)


NPC_REACTIONS = {npc: lines for opening in load_openings().values() for npc, lines in opening["reactions"].items()}
NPC_REACTIONS |= {
    visitor.id: {
        "defensive": f"{visitor.name} geri sıçrayıp ellerini kaldırıyor.",
        "wounded": f"{visitor.name} sendeleyip geriye çekiliyor, yardım çağırıyor.",
        "fallen": f"{visitor.name} yere çöküp hareketsiz kalıyor.",
    }
    for visitor in (*VISITORS, *(person for people in LOCALS.values() for person in people))
}


def public_outcome(event: dict) -> dict:
    reaction = NPC_REACTIONS.get(event.get("target_id"), {}).get(event.get("reaction"))
    if reaction:
        text = reaction
    elif not event["hit"]:
        text = "Hamlen hedefe ulaşmadı."
    elif event["hp"] == 0:
        text = "Hamlen isabet etti. Hedef yere yığıldı."
    elif event["critical"]:
        text = "Temiz bir açıklık yakaladın ve güçlü bir darbe indirdin."
    else:
        text = "Hamlen isabet etti. Hedef sarsıldı ama ayakta."
    return {"event_id": event["event_id"], "text": text, "cue": "impact" if event["hit"] else "miss"}
