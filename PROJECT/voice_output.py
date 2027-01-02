"""Stable narration and NPC delivery with a local Windows voice."""

import io
import json
import re
import struct
import sys
import wave
from array import array
from asyncio import get_running_loop
from dataclasses import replace
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from weakref import WeakKeyDictionary
from xml.sax.saxutils import escape

import httpx
from npc_profiles import load_profiles
from openings import DEFAULT_OPENING, load_openings
from player_intent import VISITORS, entity_mentions, possible_guests, scene_entities
from reflex import words

_CLIENTS = WeakKeyDictionary()


def pooled_client() -> httpx.AsyncClient:
    """One warm connection pool per event loop for every voice provider.

    A client per clip paid for certificates and the TLS handshake each time. Callers bound
    each request with ``wait_for``; the client's own limit must stay above that, because
    httpx's default of 5 s silently cut clips the 9-10 s budgets were meant to allow.
    """
    loop = get_running_loop()
    client = _CLIENTS.get(loop)
    if client is None or client.is_closed:
        client = _CLIENTS[loop] = httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=15,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=8, keepalive_expiry=120),
        )
    return client


NARRATOR = "dm"
# Oyuncu ses seçmez: anlatıcı sabittir, NPC sesleri cinsiyet ve kişiliğe göre atanır.
GEMINI_VOICE_DEFAULT = "Charon"
# The full prebuilt Gemini TTS catalog (30 voices). A profile may name any of them;
# anything else is rejected so a typo can never reach the provider.
GEMINI_CATALOG = {
    "zephyr": ("Zephyr", "Parlak"),
    "puck": ("Puck", "Neşeli"),
    "charon": ("Charon", "Bilgilendirici"),
    "kore": ("Kore", "Kararlı"),
    "fenrir": ("Fenrir", "Coşkulu"),
    "leda": ("Leda", "Genç"),
    "orus": ("Orus", "Sağlam"),
    "aoede": ("Aoede", "Esintili"),
    "callirrhoe": ("Callirrhoe", "Rahat"),
    "autonoe": ("Autonoe", "Berrak ve parlak"),
    "enceladus": ("Enceladus", "Nefesli"),
    "iapetus": ("Iapetus", "Net"),
    "umbriel": ("Umbriel", "Rahat"),
    "algieba": ("Algieba", "Pürüzsüz"),
    "despina": ("Despina", "Pürüzsüz"),
    "erinome": ("Erinome", "Net"),
    "algenib": ("Algenib", "Kısık"),
    "rasalgethi": ("Rasalgethi", "Bilgilendirici"),
    "laomedeia": ("Laomedeia", "Neşeli"),
    "achernar": ("Achernar", "Yumuşak"),
    "alnilam": ("Alnilam", "Kararlı"),
    "schedar": ("Schedar", "Dengeli"),
    "gacrux": ("Gacrux", "Olgun"),
    "pulcherrima": ("Pulcherrima", "Dobra"),
    "achird": ("Achird", "Dostça"),
    "zubenelgenubi": ("Zubenelgenubi", "Gündelik"),
    "vindemiatrix": ("Vindemiatrix", "Nazik"),
    "sadachbia": ("Sadachbia", "Canlı"),
    "sadaltager": ("Sadaltager", "Bilgili"),
    "sulafat": ("Sulafat", "Sıcak"),
}
# Google'ın ses tablosundaki cinsiyetler (docs.cloud.google.com/text-to-speech/docs/gemini-tts).
FEMALE_VOICES = frozenset(
    "Achernar Aoede Autonoe Callirrhoe Despina Erinome Gacrux Kore Laomedeia Leda Pulcherrima Sulafat "
    "Vindemiatrix Zephyr".split()
)
# Kişilik (profildeki delivery.direction) -> uygun sesler, en uygunu önce.
PERSONA_VOICES = {
    "female": (
        (("firm", "stern", "commanding"), ("Kore", "Pulcherrima", "Gacrux")),
        (("warm", "kind", "gentle"), ("Sulafat", "Vindemiatrix", "Achernar")),
        (("urgent", "quick", "lively", "cheerful"), ("Laomedeia", "Zephyr", "Autonoe")),
        (("dry", "old", "mature", "weary"), ("Gacrux", "Pulcherrima", "Erinome")),
        (("calm", "measured", "soft", "quiet"), ("Despina", "Achernar", "Callirrhoe")),
        (("young", "shy", "anxious"), ("Leda", "Aoede", "Autonoe")),
    ),
    "male": (
        (("firm", "stern", "commanding"), ("Orus", "Alnilam", "Iapetus")),
        (("gravelly", "gruff", "weary", "old"), ("Algenib", "Alnilam", "Schedar")),
        (("warm", "kind", "friendly", "gentle"), ("Achird", "Algieba", "Umbriel")),
        (("urgent", "quick", "lively", "cheerful"), ("Sadachbia", "Puck", "Fenrir")),
        (("dry", "formal"), ("Alnilam", "Rasalgethi", "Iapetus")),
        (("calm", "measured", "quiet"), ("Sadaltager", "Schedar", "Rasalgethi")),
        (("young", "shy", "anxious"), ("Zubenelgenubi", "Enceladus", "Puck")),
    ),
}
# Windows'ta tek Türkçe ses var; yedekte kadın karakter en azından perdeyle ayrılır.
LOCAL_FEMALE_PITCH = 20
QUOTE = re.compile(r'“([^”]+)”|"([^"]+)"|«([^»]+)»')
SPECIES = re.compile(r"\b(goblin|golem|elf|insan)\b")
# Tırnaktan sonra gelen konuşma eki: "Dur," dedi Selma.
SPEECH_TAG = re.compile(
    r"(?:de(?:di|r|yip|rken)|diye|diyor|sor(?:du|ar|uyor)|ekle(?:di|r|yip)|fisilda\w*|bagir\w*|haykir\w*|"
    r"seslen\w*|mirildan\w*|homurdan\w*|cevap\w*|yanit\w*|karsilik)\b"
)
# Kayıtlı olmayan bir konuşmacı: sözü, önceki cümledeki tanıdık kişiye yazılmaz.
STRANGER = re.compile(
    # "Birinin sepeti" ve cümle başındaki "Sesi titriyor" yeni birini anlatmaz.
    r"\b(?:yolcu|cocuk|kadin|adam|biri(?!nin\b)|(?!^)sesi|ses(?!i|len)|kalabalik|hanci|koylu|bekci|asker|yabanci|"
    r"coban|kurekci|kervanci|ihtiyar|memur|ogrenci|papagan)\w*\b|\b(?:oteki|kiz)\b"
)
EMOTIONS = (
    (re.compile(r"\b(?:fisildadi|fisildayarak|usulca)\b"), "whispering", -9, -3),
    (re.compile(r"\b(?:bagirdi|haykirdi|kizgin|ofkeyle)\b"), "urgent", 10, 4),
    (re.compile(r"\b(?:titreyerek|korkuyla|telasla)\b"), "anxious", 8, 3),
    (re.compile(r"\b(?:gulerek|neseyle|gulumseyerek)\b"), "warm", 4, 4),
)


def gemini_voice_name(name: str | None = None) -> str:
    """The narrator's voice: a catalog name (operator setting) or the default."""
    return gemini_catalog_name(name) or GEMINI_VOICE_DEFAULT


def gemini_catalog_name(name) -> str | None:
    """Canonical Gemini voice name, or None when the name is not in the catalog."""
    entry = GEMINI_CATALOG.get(str(name or "").strip().lower())
    return entry[0] if entry else None


def voice_gender(name: str) -> str:
    return "female" if name in FEMALE_VOICES else "male"


@lru_cache(maxsize=1)
def tables() -> tuple[frozenset[str], ...]:
    """Aynı oyunda karşılaşılabilecek kişiler, açılış başına bir küme (kişi kartı kimlikleriyle).

    Yolculardan (``VISITORS``) bir masaya yalnız biri düşer, bu yüzden her biri kendi kümesindedir."""
    groups = []
    for opening in load_openings():
        people = {
            entity.card or entity.id
            for entity in scene_entities(SimpleNamespace(scene_id="alley", session_id=opening), False)
        }
        people |= {person.id for person in possible_guests(SimpleNamespace(session_id=opening))}
        guests = {person.id for person in VISITORS}
        groups.extend(
            frozenset(people - guests | {guest}) for guest in (guests if opening == DEFAULT_OPENING else {""})
        )
    return tuple(groups)


def cast_apart(profiles, saved: dict[str, str], wishes) -> dict[str, str]:
    """Kişi -> ses. Aynı oyunda karşılaşılabilecek iki kişi, sesler yettikçe aynı sesi almaz.

    ``saved`` kişi kartında yazılı sesler, ``wishes(kart)`` uygun sesler (en uygunu önce). Hiçbir açılışta
    geçmeyen kart herkesle karşılaşabilir sayılır. Sesler biterse o oyunda en az duyulan ses tekrar eder."""
    known = frozenset().union(*tables())

    def meets(one, other):
        return one not in known or other not in known or any(one in group and other in group for group in tables())

    #: Çok oyunda geçen kişi önce seçer: en çok komşusu olan sona kalırsa ona ses kalmaz.
    order = sorted(profiles, key=lambda npc: (-sum(npc in group for group in tables()), npc not in saved))
    cast: dict[str, str] = {}
    for npc in order:
        near = [voice for other, voice in cast.items() if meets(npc, other)]
        pool = list(wishes(profiles[npc]))
        if npc in saved:
            pool = [saved[npc], *(voice for voice in pool if voice != saved[npc])]
        if npc in saved and saved[npc] not in near:
            cast[npc] = saved[npc]
        elif pool:
            kept = [voice for other, voice in saved.items() if meets(npc, other)]
            everyone = list(cast.values())
            # min() eşitlikte listenin başını, yani en uygunu seçer
            cast[npc] = min(pool, key=lambda v: (near.count(v), kept.count(v), everyone.count(v)))
    return cast


@lru_cache(maxsize=1)
def voice_cast() -> dict[str, str]:
    """NPC -> Gemini voice, chosen from the profile; players never pick.

    A saved ``voice_name`` stays as long as it matches the character's gender and nobody else
    in the same game has it. Everyone else gets a free voice that fits their personality.
    """
    profiles = load_profiles()
    saved = {}
    for npc, record in profiles.items():
        name = gemini_catalog_name(record.get("voice_name"))
        if name and record.get("gender", voice_gender(name)) == voice_gender(name):
            saved[npc] = name

    def wishes(record):
        gender = "female" if record.get("gender") == "female" else "male"
        direction = words(record.get("delivery", {}).get("direction", "")).split()
        fitting = [
            voice
            for cues, voices in PERSONA_VOICES[gender]
            if any(cue in direction for cue in cues)
            for voice in voices
        ]
        rest = [name for name, _ in GEMINI_CATALOG.values() if voice_gender(name) == gender]
        return [name for name in dict.fromkeys(fitting + rest) if name != GEMINI_VOICE_DEFAULT]

    return cast_apart(profiles, saved, wishes)


def npc_voice(actor: str) -> str:
    """The Gemini voice an actor always speaks with (species voice when unregistered)."""
    if actor == NARRATOR:
        return GEMINI_VOICE_DEFAULT
    return voice_cast().get(actor) or profile(actor)["gemini_voice"]


@lru_cache(maxsize=1)
def fish_library() -> dict[str, list[dict]]:
    """Fish'in herkese açık Türkçe sesleri, cinsiyete göre. Bir kişiye ait olduğu belli olan ses alınmaz."""
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "FISH_VOICES.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def fish_cast() -> dict[str, str]:
    """Kişi -> yedek servisteki (Fish) ses; Gemini'dekiyle aynı kural: bir oyunda bir ses, bir kişi."""
    profiles, library = load_profiles(), fish_library()

    def shelf(record):
        return library["female" if record.get("gender") == "female" else "male"]

    saved = {}
    for npc, record in profiles.items():
        ref = str(record.get("fish_voice") or "").rsplit("/", 1)[-1]
        if any(voice["id"] == ref for voice in shelf(record)):
            saved[npc] = ref

    def wishes(record):
        direction = set(words(record.get("delivery", {}).get("direction", "")).split())
        return [v["id"] for v in sorted(shelf(record), key=lambda v: -len(direction & set(v["fits"].split())))]

    return cast_apart(profiles, saved, wishes)


def fish_voice(actor: str) -> str:
    """The Fish voice id an actor speaks with; '' when none is known."""
    return fish_cast().get(actor) or profile(actor).get("fish_voice", "").rsplit("/", 1)[-1]


@lru_cache(maxsize=1)
def supertonic_library() -> dict:
    """Bu bilgisayarda üretilen sesler (``supertonic_voice``), cinsiyete göre.

    Modelde on hazır ses var; bir oyunda bundan çok kişi bulunur. Aynı cinsiyetten iki sesin ortası da yeni bir
    ses olduğu için ikililer de eklenir: ``sids`` sesin karıldığı hazır seslerdir, sırası ses dosyasındaki yeridir."""
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "SUPERTONIC_VOICES.json"
    presets = json.loads(path.read_text(encoding="utf-8"))
    library = {"narrator": presets["narrator"]}
    for gender in ("female", "male"):
        library[gender] = [{**voice, "sids": (voice["sid"],)} for voice in presets[gender]] + [
            {"id": f"{one['id']}+{two['id']}", "sids": (one["sid"], two["sid"]), "fits": f"{one['fits']} {two['fits']}"}
            for one, two in combinations(presets[gender], 2)
        ]
    return library


@lru_cache(maxsize=1)
def supertonic_cast() -> dict[str, str]:
    """Kişi -> bilgisayarda üretilen ses. Kural öbür servislerdekiyle aynı; anlatıcının sesi kimseye verilmez."""
    library = supertonic_library()

    def wishes(record):
        direction = set(words(record.get("delivery", {}).get("direction", "")).split())
        shelf = [
            voice
            for voice in library["female" if record.get("gender") == "female" else "male"]
            if voice["id"] != library["narrator"]
        ]
        # Hazır ses karışımdan, anlatıcıya benzemeyen karışım benzeyenden önce gelir.
        return [
            voice["id"]
            for voice in sorted(
                shelf,
                key=lambda v: (
                    len(v["sids"]),
                    library["narrator"] in v["id"],
                    -len(direction & set(v["fits"].split())),
                ),
            )
        ]

    return cast_apart(load_profiles(), {}, wishes)


def supertonic_voice(actor: str) -> str:
    """Kişinin bilgisayarda üretilen sesi; kartı olmayan kişi cinsiyetinin ilk sesiyle konuşur."""
    library = supertonic_library()
    if actor == NARRATOR:
        return library["narrator"]
    gender = "female" if profile(actor).get("gender") == "female" else "male"
    return supertonic_cast().get(actor) or library[gender][0]["id"]


def voice_runs(segments, preferred=frozenset()):
    """Group segments into provider requests of at most two speakers.

    Gemini and Fish both speak two voices in one request, so "narrator + Selma" costs a
    single call of the small free quota and still sounds like two people.
    """
    runs: list[list[tuple]] = []
    for segment in segments:
        if (
            runs
            and (segment[0] in preferred) == (runs[-1][0][0] in preferred)
            and len({item[0] for item in runs[-1]} | {segment[0]}) <= 2
        ):
            runs[-1].append(segment)
        else:
            runs.append([segment])
    return [tuple(run) for run in runs]


def _pcm16_mono(audio: bytes):
    with wave.open(io.BytesIO(audio), "rb") as wav:
        width, channels, rate = wav.getsampwidth(), wav.getnchannels(), wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    if width != 2:
        raise ValueError("only 16-bit PCM can be joined")
    samples = array("h")
    samples.frombytes(frames)
    if sys.byteorder == "big":
        samples.byteswap()
    if channels == 2:
        samples = array("h", ((samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)))
    return samples, rate


def trim_silence(audio: bytes, *, lead_ms: int = 30, tail_ms: int = 110, floor: float = 0.012) -> bytes:
    """Cut the dead air TTS engines pad around a clip, so sentences follow each other.

    Measured on the shipped narration samples: 115-145 ms of silence at the start and
    0.9-1.2 s at the end, i.e. over a second of silence between two spoken parts. Only
    16-bit PCM is touched; anything else (or a clip that is all silence) is returned
    unchanged. A short fade keeps the cut from clicking.
    """
    try:
        samples, rate = _pcm16_mono(audio)
    except (ValueError, OSError, EOFError, wave.Error):
        return audio
    limit = int(floor * 32768)
    first = next((i for i, value in enumerate(samples) if abs(value) > limit), None)
    if first is None:
        return audio
    last = len(samples) - next(i for i, value in enumerate(reversed(samples)) if abs(value) > limit)
    start = max(0, first - rate * lead_ms // 1000)
    end = min(len(samples), last + rate * tail_ms // 1000)
    if start == 0 and end == len(samples):
        return audio
    kept = samples[start:end]
    fade = min(len(kept), rate * 25 // 1000)
    for n in range(fade):
        kept[len(kept) - 1 - n] = int(kept[len(kept) - 1 - n] * n / fade)
    if sys.byteorder == "big":
        kept.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes(kept.tobytes())
    return buffer.getvalue()


def join_wavs(clips, gap_ms: int = 75) -> bytes:
    """Concatenate WAV clips from different providers into one 16-bit mono WAV.

    Gemini answers 24 kHz and Fish 44.1 kHz, so every clip is resampled (linear) to the
    highest rate before joining.
    """
    decoded = [_pcm16_mono(clip) for clip in clips]
    rate = max(item[1] for item in decoded)
    out = array("h")
    for index, (samples, source) in enumerate(decoded):
        if index:
            out.extend(array("h", bytes(2 * int(rate * gap_ms / 1000))))
        if source == rate:
            out.extend(samples)
            continue
        count = int(len(samples) * rate / source)
        step = (len(samples) - 1) / max(count - 1, 1) if len(samples) > 1 else 0
        for n in range(count):
            position = n * step
            low = int(position)
            high = min(low + 1, len(samples) - 1)
            fraction = position - low
            out.append(int(samples[low] + (samples[high] - samples[low]) * fraction))
    if sys.byteorder == "big":
        out.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes(out.tobytes())
    return buffer.getvalue()


@lru_cache(maxsize=1)
def voice_presets():
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "VOICE_PRESETS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _subject(sentence: str, cast):
    """The one person a sentence is about, or None. A bare name beats an inflected one:
    in "Selma Darius'a bakar" Selma is the subject."""
    mentions = entity_mentions(sentence, cast)
    if len(mentions) < 2:
        return mentions[0].id if mentions else None
    # Kesme işareti words() içinde boşluğa döner; ek almış adı ayırt etmek için önce işaretlenir.
    plain = words(re.sub(r"(?<=\w)['’](?=\w)", "", sentence))
    bare = [
        entity.id
        for entity in mentions
        if any(re.search(rf"\b{re.escape(words(name))}\b", plain) for name in (entity.name, *entity.aliases))
    ]
    return bare[0] if len(bare) == 1 else None


def _speaker(before: str, after: str, cast, species: bool, previous: str):
    """(actor, cue text) of a quote from the prose around it.

    ``before`` is the narration since the previous quote, ``after`` the narration up to the
    next one, ``previous`` whoever spoke last. Unclear cases stay with the narrator.
    """
    # "Dur," dedi Selma.
    tag = re.split(r"[.!?;\n]", after.lstrip(" ,-–—"))[0]
    tagged = bool(SPEECH_TAG.match(words(tag)))
    if tagged and entity_mentions(tag, cast):
        return _subject(tag, cast) or NARRATOR, words(tag)
    if tagged and STRANGER.search(words(tag)):
        return NARRATOR, words(tag)  # "Defter öyle diyor," dedi memur.
    sentences = re.split(r"[.!?;\n]", before)
    clause = words(sentences[-1])
    if species and not entity_mentions(sentences[-1], cast):
        kinds = set(SPECIES.findall(clause))
        if len(kinds) == 1:
            kind = kinds.pop()
            return {"insan": "human"}.get(kind, kind), clause
    # Selma kaşlarını çatar. "Dur."  -> en yakın cümleden geriye doğru özne aranır.
    for sentence in reversed([item for item in sentences if item.strip()]):
        if entity_mentions(sentence, cast):
            return _subject(sentence, cast) or NARRATOR, clause or words(sentence)
        if STRANGER.search(words(sentence)):
            return NARRATOR, clause
    if previous != NARRATOR:
        return previous, clause  # "A." Kapağa bakar. "B."
    # "Gel." Selma elini uzatır.
    if not before.strip() and not tagged:
        return _subject(tag, cast) or NARRATOR, clause
    return NARRATOR, clause


def voice_segments(text: str, scene, *, directed=False, others=()):
    """Kimin ne söylediği. ``scene``: ``Scene`` ya da sahne adı; konuşmacı, kişi kartının kimliğidir.

    ``others``: kartı olmayan ama adı geçince sözü tanınması istenen kişiler (yalnız ekrandaki ad için)."""
    profiles = load_profiles()
    people = (
        replace(entity, id=entity.card or entity.id)
        for entity in scene_entities(scene, False, visitors=possible_guests(scene))
    )
    cast = tuple(entity for entity in people if entity.id in profiles) + tuple(others)
    segments = []
    start = 0
    quotes = list(QUOTE.finditer(text))
    previous = NARRATOR
    for index, quote in enumerate(quotes):
        narration = text[start : quote.start()]
        after = text[quote.end() : quotes[index + 1].start() if index + 1 < len(quotes) else len(text)]
        if narration.strip():
            segments.append((NARRATOR, narration.strip()))
        actor, cue = _speaker(narration, after, cast, getattr(scene, "scene_id", scene) == "alley", previous)
        previous = actor
        line = next(group for group in quote.groups() if group is not None)
        mood = next((entry[1] for entry in EMOTIONS if entry[0].search(cue)), "")
        segments.append((actor, line, mood) if directed and mood and actor != NARRATOR else (actor, line))
        start = quote.end()
    if text[start:].strip():
        segments.append((NARRATOR, text[start:].strip()))
    return tuple(segments)


def profile(actor: str):
    catalog = voice_presets()
    record = load_profiles().get(actor)
    if record is None:
        return catalog.get(actor, catalog["other"])
    return {**catalog.get(record.get("voice_preset"), catalog["other"]), **record}


def delivery(actor: str, mood=""):
    style = profile(actor).get("delivery", {})
    change = next((entry for entry in EMOTIONS if entry[1] == mood), None)
    if not change:
        return style
    _, direction, rate, pitch = change
    base_direction = style.get("direction")
    combined = f"{base_direction}, {direction}" if base_direction and base_direction != direction else direction
    return {**style, "direction": combined, "rate": style.get("rate", 0) + rate, "pitch": style.get("pitch", 0) + pitch}


def _ssml(segments, voice_name):
    parts = []
    for actor, line, *mood in segments:
        style = delivery(actor, *mood)
        pitch = style.get("pitch", 0) + (LOCAL_FEMALE_PITCH if profile(actor).get("gender") == "female" else 0)
        parts.append(f'<prosody rate="{style.get("rate", 0):+d}%" pitch="{pitch:+d}%">{escape(line)}</prosody>')
    return (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="tr-TR">'
        f'<voice name="{escape(voice_name, {chr(34): "&quot;"})}">'
        + '<break time="75ms"/>'.join(parts)
        + '</voice></speak>'
    )


CHUNK_CHARS = 320


def split_voice_chunks(text: str, scene, *, directed: bool = True) -> list[tuple[str, tuple]]:
    """Resolve speaker/mood on complete narration first, then split into chunks."""
    cleaned = text.strip()
    if not cleaned:
        return []
    segments = voice_segments(cleaned, scene, directed=directed)
    if not segments:
        return [(cleaned, ((NARRATOR, cleaned),))]
    expanded = []
    for seg in segments:
        actor, line, *mood = seg
        parts = [p.strip() for p in re.split(r'(?<=[.!?…])\s+', line.strip()) if p.strip()]
        for part in parts or [line.strip()]:
            expanded.append((actor, part, *mood))
    chunks: list[list[tuple]] = []
    for item in expanded:
        size = len(" ".join(s[1] for s in chunks[-1])) if chunks else 0
        # Üçüncü parçadan sonrası toplanır (istek kotası), ama uzun metin tek isteğe yığılmaz: ses servisinin
        # süre ve boyut sınırını aşar.
        if chunks and (size < 24 or (len(chunks) >= 3 and size + len(item[1]) < CHUNK_CHARS)):
            chunks[-1].append(item)
        else:
            chunks.append([item])
    return [(" ".join(s[1] for s in chunk), tuple(chunk)) for chunk in chunks]


def playable_wav(audio: bytes) -> bool:
    """Validate bounded PCM data before caching a provider result."""
    if not isinstance(audio, bytes) or len(audio) < 44:
        return False
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            width, channels = wav.getsampwidth(), wav.getnchannels()
            if width not in (1, 2, 3, 4) or channels not in (1, 2) or not wav.getframerate():
                return False
            size = wav.getnframes() * width * channels
            if not size or size > len(audio) or wav.getcomptype() != "NONE":
                return False
            pcm = wav.readframes(wav.getnframes())
            silence = b"\x80" if width == 1 else b"\x00"
            return len(pcm) == size and pcm.count(silence) != size
    except (wave.Error, EOFError, ValueError, struct.error, OverflowError):
        return False


async def speak_turkish(text: str, segments=()) -> bytes:
    from winrt.windows.media.speechsynthesis import SpeechSynthesizer
    from winrt.windows.storage.streams import DataReader

    voice = next((voice for voice in SpeechSynthesizer.all_voices if voice.language.lower().startswith("tr")), None)
    if voice is None:
        raise RuntimeError("No local Turkish voice")
    with SpeechSynthesizer() as synth:
        synth.voice = voice
        operation = (
            synth.synthesize_ssml_to_stream_async(_ssml(segments, voice.display_name))
            if any(segment[0] != NARRATOR for segment in segments)
            else synth.synthesize_text_to_stream_async(text)
        )
        with await operation as stream:
            with DataReader(stream.get_input_stream_at(0)) as reader:
                size = await reader.load_async(stream.size)
                audio = bytearray(size)
                reader.read_bytes(audio)
                return bytes(audio)
