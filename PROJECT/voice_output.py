"""Stable narration and NPC delivery with a local Windows voice."""

import io
import json
import re
import struct
import sys
import wave
from array import array
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from npc_profiles import load_profiles
from player_intent import entity_mentions, scene_entities
from reflex import words

NARRATOR = "dm"
# Gemini TTS narrators offered to the table. Names are the provider's own voice
# identifiers, so the list stays short and typed instead of free text.
GEMINI_VOICE_DEFAULT = "Charon"
# Gemini TTS only speaks its own prebuilt voice catalog. "Brian" is not in it: the
# live endpoint answers 400 "No matching speaker voice found for name: Brian", so
# offering it would only ever fall back to the local Windows voice. The second slot
# is Algenib, a real catalog voice; `brian` survives as a legacy alias so an older
# saved selector value still resolves instead of silently jumping to Charon.
GEMINI_VOICES = {
    "charon": ("Charon", "Derin, ağır anlatıcı"),
    "algenib": ("Algenib", "Parlak, sıcak anlatıcı"),
}
GEMINI_VOICE_ALIASES = {"brian": "algenib"}
# The full prebuilt Gemini TTS catalog (30 voices). An NPC may be given any of them by
# name; anything else is rejected so a typo can never reach the provider.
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
AUTO_VOICE = "auto"
QUOTE = re.compile(r'“([^”]+)”|"([^"]+)"|«([^»]+)»')
SPECIES = re.compile(r"\b(goblin|golem|elf|insan)\b")
EMOTIONS = (
    (re.compile(r"\b(?:fisildadi|fisildayarak|usulca)\b"), "whispering", -9, -3),
    (re.compile(r"\b(?:bagirdi|haykirdi|kizgin|ofkeyle)\b"), "urgent", 10, 4),
    (re.compile(r"\b(?:titreyerek|korkuyla|telasla)\b"), "anxious", 8, 3),
    (re.compile(r"\b(?:gulerek|neseyle|gulumseyerek)\b"), "warm", 4, 4),
)


def gemini_voice_name(name: str | None = None) -> str:
    """Resolve a requested narrator to a supported provider voice name."""
    key = str(name or "").strip().lower()
    entry = GEMINI_VOICES.get(GEMINI_VOICE_ALIASES.get(key, key))
    return entry[0] if entry else GEMINI_VOICE_DEFAULT


def gemini_voice_choices() -> list[dict]:
    return [{"name": voice, "label": label} for voice, label in GEMINI_VOICES.values()]


def gemini_catalog_name(name) -> str | None:
    """Canonical Gemini voice name, or None when the name is not in the catalog."""
    entry = GEMINI_CATALOG.get(str(name or "").strip().lower())
    return entry[0] if entry else None


def gemini_catalog_choices() -> list[dict]:
    return [{"name": voice, "label": label} for voice, label in GEMINI_CATALOG.values()]


def npc_voice(actor: str, overrides=None) -> dict:
    """Which voice an actor speaks with: {"provider": "gemini"|"fish", "name": ...}.

    The profile carries a permanent ``voice_provider``/``voice_name`` pair, so the same
    NPC always speaks with the same voice. A table override (picked in the sound
    options) wins over it; "auto" removes the override again.
    """
    chosen = gemini_catalog_name((overrides or {}).get(actor))
    if actor != NARRATOR and chosen:
        return {"provider": "gemini", "name": chosen}
    record = load_profiles().get(actor) or {}
    saved = gemini_catalog_name(record.get("voice_name")) if record.get("voice_provider") == "gemini" else None
    if actor != NARRATOR and saved:
        return {"provider": "gemini", "name": saved}
    return {"provider": "fish", "name": record.get("voice_preset") or actor}


def voice_runs(segments, overrides=None):
    """Group consecutive segments that share one provider voice.

    The narrator always runs on the narrator slot (Gemini first). NPCs with a Gemini
    voice each get their own run; every other NPC line stays together in one Fish run,
    exactly like the old multi-speaker clip, so the free quota is spent sparingly.
    """
    runs = []
    for segment in segments:
        actor = segment[0]
        if actor == NARRATOR:
            key = ("gemini", NARRATOR)
        else:
            voice = npc_voice(actor, overrides)
            key = ("gemini", actor) if voice["provider"] == "gemini" else ("fish", "")
        if runs and runs[-1][0] == key:
            runs[-1][1].append(segment)
        else:
            runs.append((key, [segment]))
    return [(key, tuple(items)) for key, items in runs]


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


def voice_segments(text: str, scene, *, directed=False):
    """Kimin ne söylediği. ``scene``: ``Scene`` ya da sahne adı; konuşmacı, kişi kartının kimliğidir."""
    profiles = load_profiles()
    people = (replace(entity, id=entity.card or entity.id) for entity in scene_entities(scene, False))
    cast = tuple(entity for entity in people if entity.id in profiles)
    segments = []
    start = 0
    for quote in QUOTE.finditer(text):
        narration = text[start : quote.start()]
        # Only use a single attribution from the immediately preceding clause.
        clause = re.split(r"[.!?;\n]", narration)[-1]
        mentions = entity_mentions(clause, cast)
        cue = words(clause)
        if narration.strip():
            segments.append((NARRATOR, narration.strip()))
        actor = mentions[0].id if len(mentions) == 1 else NARRATOR
        if not mentions and getattr(scene, "scene_id", scene) == "alley":
            species = set(SPECIES.findall(cue))
            if len(species) == 1:
                actor = {"insan": "human"}.get(next(iter(species)), next(iter(species)))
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
        parts.append(
            f'<prosody rate="{style.get("rate", 0):+d}%" pitch="{style.get("pitch", 0):+d}%">{escape(line)}</prosody>'
        )
    return (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="tr-TR">'
        f'<voice name="{escape(voice_name, {chr(34): "&quot;"})}">'
        + '<break time="75ms"/>'.join(parts)
        + '</voice></speak>'
    )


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
        if chunks and (len(" ".join(s[1] for s in chunks[-1])) < 24 or len(chunks) >= 3):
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
