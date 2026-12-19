"""Optional Fish S3 Pro Free adapter. Free-window and local fallback are mandatory."""

from asyncio import wait_for
from datetime import date, datetime, timezone
import json
import logging
import os
import re
import struct
from time import monotonic

import httpx

from voice_output import delivery, playable_wav, profile

FREE_THROUGH = date(2026, 12, 31)
FREE_MODEL = "s3-pro-free"
ENDPOINT = "https://api.fish.audio/v1/tts"
PUBLIC_MODEL_ENDPOINT = "https://api.fish.audio/model/"
SETTINGS = {"FISH_AUDIO_API_KEY", "FISH_AUDIO_FREE_CONFIRMED", "FISH_AUDIO_VOICE_IDS"}
# Measured on 2026-12-14 against the live account in PROJECT/.env: one free-model
# request costs 1.0-3.9 s (multi-speaker is the slow case), so the old 1.3 s wait
# cancelled most real clips and the chain dropped to the local Windows voice.
REQUEST_TIMEOUT = 10.0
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
        chunk = audio[position:position + 4]
        size = struct.unpack("<I", audio[position + 4:position + 8])[0]
        if chunk == b"data":
            body = audio[position + 8:]
            fixed = bytearray(audio[:position + 8])
            fixed[position + 4:position + 8] = struct.pack("<I", len(body))
            fixed.extend(body)
            fixed[4:8] = struct.pack("<I", len(fixed) - 8)
            return bytes(fixed)
        position += 8 + size + (size & 1)
    return audio


class FishVoice:
    def __init__(self):
        self.retry_after = 0

    async def synthesize(self, segments):
        if (datetime.now(timezone.utc).date() > FREE_THROUGH
                or monotonic() < self.retry_after):
            return None
        # The key alone is enough: the operator attestation flag is optional because
        # the request is pinned to the free model and the API itself refuses a paid
        # model with 402 when the account has no credit (measured 2026-12-14).
        key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
        if not key:
            return None
        try:
            voices = json.loads(os.environ.get("FISH_AUDIO_VOICE_IDS", "{}"))
        except ValueError:
            voices = {}
        if not isinstance(voices, dict):
            voices = {}
        refs = [voices.get(segment[0], profile(segment[0]).get("fish_voice", "").removeprefix(PUBLIC_MODEL_ENDPOINT))
                for segment in segments]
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
        try:
            return await wait_for(self._request(key, body), REQUEST_TIMEOUT)
        except (httpx.HTTPError, TimeoutError, ValueError) as error:
            LOG.warning("fish_tts_failed: %s", failure_reason(error))
            status = getattr(getattr(error, "response", None), "status_code", None)
            # A timeout or a dropped connection says nothing about the account, so it
            # must not mute Fish for minutes: the next clip retries after a short pause.
            transient = status is None or status >= 500
            if status == 429:
                pause = QUOTA_COOLDOWN
            elif transient:
                pause = TRANSIENT_COOLDOWN
            else:
                pause = FAILURE_COOLDOWN
            self.retry_after = monotonic() + pause
            return None

    async def _request(self, key, body):
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            async with client.stream("POST", ENDPOINT, headers={"Authorization": f"Bearer {key}", "model": FREE_MODEL},
                                     json=body) as result:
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

