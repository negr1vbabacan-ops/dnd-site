"""Optional Fish S3 Pro Free adapter. Free-window and local fallback are mandatory."""

import json
import logging
import os
import re
import struct
from asyncio import get_running_loop, timeout, wait_for
from datetime import UTC, date, datetime
from time import monotonic

import httpx
from voice_output import delivery, playable_wav, pooled_client, profile, voice_presets
from voice_output import fish_voice as cast_voice
from voice_stream import StreamFormatError, WavReader

FREE_THROUGH = date(2026, 12, 31)
FREE_MODEL = "s3-pro-free"
ENDPOINT = "https://api.fish.audio/v1/tts"
PUBLIC_MODEL_ENDPOINT = "https://api.fish.audio/model/"
SETTINGS = {"FISH_AUDIO_API_KEY", "FISH_AUDIO_FREE_CONFIRMED", "FISH_AUDIO_VOICE_IDS", "FISH_AUDIO_ORIGINALS"}
ORIGINALS = frozenset({"dm", "companion_darius"})
# Measured on 2026-12-14 against the live account in PROJECT/.env: one free-model
# request costs 1.0-3.9 s (multi-speaker is the slow case), so the old 1.3 s wait
# cancelled most real clips and the chain dropped to the local Windows voice.
REQUEST_TIMEOUT = 10.0
STREAM_GAP = 6.0  # ses başladıktan sonra iki parça arasında en çok bu kadar beklenir
QUOTA_COOLDOWN = 60
# Network timeouts and 5xx answers are not account problems: a long mute only pushed the
# table onto the local Windows voice for five minutes after one slow clip.
TRANSIENT_COOLDOWN = 15
FAILURE_COOLDOWN = 300

LOG = logging.getLogger("vaelthar.voice")


def failure_reason(error) -> str:
    """Short, non-secret reason: HTTP status when present, otherwise the error type."""
    status = getattr(getattr(error, "response", None), "status_code", None)
    return f"http {status}" if status is not None else type(error).__name__


def load_fish_env(path):
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        if sep and name.strip() in SETTINGS:
            os.environ.setdefault(name.strip(), value.strip())


def normalized_wav(audio: bytes) -> bytes:
    """Rewrite the placeholder RIFF/data sizes Fish streams with the real ones.

    Measured live on 2026-12-14: the free model answers a valid 44.1 kHz mono WAV
    whose header still says `data` = 0xFFFFFF and 2147483520 frames because the body
    is streamed. `playable_wav` correctly rejects that (declared frames exceed the
    bytes on hand), so every clip died as "Invalid voice response" and the chain
    fell through to the local voice even with a working key.
    """
    if len(audio) < 45 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return audio
    position = 12
    while position + 8 <= len(audio):
        chunk = audio[position : position + 4]
        size = struct.unpack("<I", audio[position + 4 : position + 8])[0]
        if chunk == b"data":
            body = audio[position + 8 :]
            fixed = bytearray(audio[: position + 8])
            fixed[position + 4 : position + 8] = struct.pack("<I", len(body))
            fixed.extend(body)
            fixed[4:8] = struct.pack("<I", len(fixed) - 8)
            return bytes(fixed)
        position += 8 + size + (size & 1)
    return audio


class FishVoice:
    def __init__(self):
        self.retry_after = 0
        self.gone: set[str] = set()  # servisin tanımadığı ses kimlikleri; o kişi türünün sesiyle konuşur
        self.streams = True  # çalınamayan biçim gelirse kapanır, ses bütün hâlde istenir

    def _available_key(self):
        if datetime.now(UTC).date() > FREE_THROUGH or monotonic() < self.retry_after:
            return None
        # When set, require the same affirmative value as the launcher, even for fallback.
        confirmation = os.environ.get("FISH_AUDIO_FREE_CONFIRMED")
        if confirmation is not None and confirmation.strip().lower() != "yes":
            return None
        # The legacy fallback accepts a missing attestation because
        # the request is pinned to the free model and the API itself refuses a paid
        # model with 402 when the account has no credit (measured 2026-12-14).
        return os.environ.get("FISH_AUDIO_API_KEY", "").strip() or None

    @staticmethod
    def _overrides():
        try:
            voices = json.loads(os.environ.get("FISH_AUDIO_VOICE_IDS", "{}"))
        except ValueError:
            return {}
        return voices if isinstance(voices, dict) else {}

    def preferred_actors(self) -> frozenset[str]:
        """Ücretsiz hesap açıkça onaylanırsa Charon ve Brian önce gelir. Özel atamalar korunur."""
        if (
            os.environ.get("FISH_AUDIO_FREE_CONFIRMED", "").strip().lower() != "yes"
            or os.environ.get("FISH_AUDIO_ORIGINALS", "yes").strip().lower() != "yes"
            or not self._available_key()
        ):
            return frozenset()
        voices = self._overrides()
        return frozenset(
            actor
            for actor in ORIGINALS
            if (ref := cast_voice(actor)) and ref not in self.gone and (voices.get(actor) or ref) == ref
        )

    def _request_for(self, segments):
        """(key, body) of the provider request, or None when Fish must not be asked now."""
        key = self._available_key()
        if not key:
            return None
        voices = self._overrides()
        refs = [voices.get(segment[0]) or cast_voice(segment[0]) for segment in segments]
        refs = [
            profile(segment[0]).get("fish_voice", "").removeprefix(PUBLIC_MODEL_ENDPOINT) if ref in self.gone else ref
            for segment, ref in zip(segments, refs)
        ]
        # A missing or stale reference id must not disable the provider: the free
        # model also speaks with its own default voice when no reference is sent.
        if any(not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{32}", ref) for ref in refs):
            refs = ["" for _ in refs]
        ids = tuple(dict.fromkeys(ref for ref in refs if ref))
        lines = []
        for (actor, line, *mood), ref in zip(segments, refs):
            # Tags come from registered profiles. The scene prose cannot inject provider controls.
            text = line.translate(str.maketrans({c: " " for c in "<>[]"}))
            direction = delivery(actor, *mood).get("direction")
            tag = f"<|speaker:{ids.index(ref)}|>" if len(ids) > 1 and ref else ""
            lines.append(f"{tag}{f'[{direction}] ' if direction else ''}{text}")
        body = {"text": " ".join(lines), "language": "tr", "format": "wav"}
        if ids:
            body["reference_id"] = list(ids) if len(ids) > 1 else ids[0]
        return key, body

    async def synthesize(self, segments):
        request = self._request_for(segments)
        if request is None:
            return None
        try:
            return await wait_for(self._request(*request), REQUEST_TIMEOUT)
        except (httpx.HTTPError, TimeoutError, ValueError) as error:
            self._failed(error, request[1])
            return None

    async def stream(self, segments, feed) -> bool:
        """``synthesize`` ile aynı istek, ama ses parçaları geldikçe ``feed(hız, pcm)`` ile verilir.

        ``False``: ses hiç gelmedi ya da yarıda kesildi."""
        request = self._request_for(segments) if self.streams else None
        if request is None:
            return False
        key, body = request
        reader, fed, loop = WavReader(), 0, get_running_loop()
        try:
            async with timeout(REQUEST_TIMEOUT) as limit:
                async with pooled_client().stream(
                    "POST", ENDPOINT, headers={"Authorization": f"Bearer {key}", "model": FREE_MODEL}, json=body
                ) as result:
                    result.raise_for_status()
                    async for chunk in result.aiter_bytes():
                        pcm = reader.push(chunk)
                        if not pcm:
                            continue
                        fed += len(pcm)
                        if fed > 3_000_000:
                            raise ValueError("Voice response too large")
                        feed(reader.rate, pcm)
                        limit.reschedule(loop.time() + STREAM_GAP)
            if not fed:
                raise ValueError("Invalid voice response")
        except StreamFormatError as error:
            LOG.warning("fish_tts_stream_format: %s", error)
            self.streams = False
            return False
        except (httpx.HTTPError, TimeoutError, ValueError) as error:
            self._failed(error, body)
            return False
        return True

    def _failed(self, error, body):
        LOG.warning("fish_tts_failed: %s", failure_reason(error))
        status = getattr(getattr(error, "response", None), "status_code", None)
        # A timeout or a dropped connection says nothing about the account, so it
        # must not mute Fish for minutes: the next clip retries after a short pause.
        transient = status is None or status >= 500
        refs = body.get("reference_id") or []
        ours = {str(preset.get("fish_voice", "")).rsplit("/", 1)[-1] for preset in voice_presets().values()}
        fresh = ({refs} if isinstance(refs, str) else set(refs)) - ours
        if status in (400, 404, 422) and fresh - self.gone:
            # Sahibi sesini kaldırmış olabilir: bütün servisi susturma, o sesleri bırak.
            self.gone |= fresh
            return
        if status == 429:
            pause = QUOTA_COOLDOWN
        elif transient:
            pause = TRANSIENT_COOLDOWN
        else:
            pause = FAILURE_COOLDOWN
        self.retry_after = monotonic() + pause

    async def _request(self, key, body):
        async with pooled_client().stream(
            "POST", ENDPOINT, headers={"Authorization": f"Bearer {key}", "model": FREE_MODEL}, json=body
        ) as result:
            result.raise_for_status()
            audio = bytearray()
            async for chunk in result.aiter_bytes():
                audio.extend(chunk)
                if len(audio) > 3_000_000:
                    raise ValueError("Voice response too large")
        audio = normalized_wav(bytes(audio))
        if not playable_wav(audio):
            raise ValueError("Invalid voice response")
        return audio
