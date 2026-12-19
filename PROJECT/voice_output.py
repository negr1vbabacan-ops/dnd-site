"""Stable narration and NPC delivery with a local Windows voice."""

from functools import lru_cache
import io
import json
import struct
import wave
from pathlib import Path
import re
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


@lru_cache(maxsize=1)
def voice_presets():
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "VOICE_PRESETS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def voice_segments(text: str, scene_id: str, *, directed=False):
    profiles = load_profiles()
    cast = tuple(entity for entity in scene_entities(scene_id, False) if entity.id in profiles)
    segments = []
    start = 0
    for quote in QUOTE.finditer(text):
        narration = text[start:quote.start()]
        # Only use a single attribution from the immediately preceding clause.
        clause = re.split(r"[.!?;\n]", narration)[-1]
        mentions = entity_mentions(clause, cast)
        cue = words(clause)
        if narration.strip():
            segments.append((NARRATOR, narration.strip()))
        actor = mentions[0].id if len(mentions) == 1 else NARRATOR
        if not mentions and scene_id == "alley":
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
    return {**style, "direction": combined, "rate": style.get("rate", 0) + rate,
            "pitch": style.get("pitch", 0) + pitch}


def _ssml(segments, voice_name):
    parts = []
    for actor, line, *mood in segments:
        style = delivery(actor, *mood)
        parts.append(
            f'<prosody rate="{style.get("rate", 0):+d}%" pitch="{style.get("pitch", 0):+d}%">'
            f'{escape(line)}</prosody>'
        )
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="tr-TR">'
            f'<voice name="{escape(voice_name, {chr(34): "&quot;"})}">'
            + '<break time="75ms"/>'.join(parts) + '</voice></speak>')


def split_voice_chunks(text: str, scene_id: str, *, directed: bool = True) -> list[tuple[str, tuple]]:
    """Resolve speaker/mood on complete narration first, then split into chunks."""
    cleaned = text.strip()
    if not cleaned:
        return []
    segments = voice_segments(cleaned, scene_id, directed=directed)
    if not segments:
        return [(cleaned, ((NARRATOR, cleaned),))]
    expanded = []
    for seg in segments:
        actor, line, *mood = seg
        parts = [p.strip() for p in re.split(r'(?<=[.!?…])\s+', line.strip()) if p.strip()]
        for part in (parts or [line.strip()]):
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

    voice = next((voice for voice in SpeechSynthesizer.all_voices
                  if voice.language.lower().startswith("tr")), None)
    if voice is None:
        raise RuntimeError("No local Turkish voice")
    with SpeechSynthesizer() as synth:
        synth.voice = voice
        operation = (synth.synthesize_ssml_to_stream_async(_ssml(segments, voice.display_name))
                     if any(segment[0] != NARRATOR for segment in segments)
                     else synth.synthesize_text_to_stream_async(text))
        with await operation as stream:
            with DataReader(stream.get_input_stream_at(0)) as reader:
                size = await reader.load_async(stream.size)
                audio = bytearray(size)
                reader.read_bytes(audio)
                return bytes(audio)
