"""Optional Fish S3 Pro Free adapter. Free-window and local fallback are mandatory."""

from asyncio import wait_for
from datetime import date, datetime, timezone
import json
import logging
import os
import re
from time import monotonic

import httpx

from voice_output import delivery, playable_wav, profile

FREE_THROUGH = date(2026, 12, 31)
FREE_MODEL = "s3-pro-free"
ENDPOINT = "https://api.fish.audio/v1/tts"
PUBLIC_MODEL_ENDPOINT = "https://api.fish.audio/model/"
SETTINGS = {"FISH_AUDIO_API_KEY", "FISH_AUDIO_FREE_CONFIRMED", "FISH_AUDIO_VOICE_IDS"}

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


class FishVoice:
    def __init__(self):
        self.retry_after = 0

    async def synthesize(self, segments):
        if (datetime.now(timezone.utc).date() > FREE_THROUGH
                or os.environ.get("FISH_AUDIO_FREE_CONFIRMED") != "yes"
                or monotonic() < self.retry_after):
            return None
        key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
        if not key:
            return None
        try:
            voices = json.loads(os.environ.get("FISH_AUDIO_VOICE_IDS", "{}"))
        except ValueError:
            return None
        if not isinstance(voices, dict):
            return None
        refs = [voices.get(segment[0], profile(segment[0]).get("fish_voice", "").removeprefix(PUBLIC_MODEL_ENDPOINT))
                for segment in segments]
        if not refs or any(not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{32}", ref) for ref in refs):
            return None
        ids = tuple(dict.fromkeys(refs))
        lines = []
        for (actor, line, *mood), ref in zip(segments, refs):
            # Tags come from registered profiles. The scene prose cannot inject provider controls.
            text = line.translate(str.maketrans({c: " " for c in "<>[]"}))
            direction = delivery(actor, *mood).get("direction")
            tag = f"<|speaker:{ids.index(ref)}|>" if len(ids) > 1 else ""
            lines.append(f"{tag}{f'[{direction}] ' if direction else ''}{text}")
        body = {"text": " ".join(lines), "reference_id": list(ids) if len(ids) > 1 else ids[0],
                "language": "tr", "format": "wav"}
        try:
            return await wait_for(self._request(key, body), 1.3)
        except (httpx.HTTPError, TimeoutError, ValueError) as error:
            LOG.warning("fish_tts_failed: %s", failure_reason(error))
            self.retry_after = monotonic() + 300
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
        if not playable_wav(bytes(audio)):
            raise ValueError("Invalid voice response")
        return bytes(audio)
