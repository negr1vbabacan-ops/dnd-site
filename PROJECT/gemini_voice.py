"""Optional Charon narration using the confirmed free Gemini account."""
import base64
import logging
import os
from asyncio import sleep, wait_for
from time import monotonic

import httpx

import free_tier

from voice_output import gemini_voice_name, playable_wav, profile

LOG = logging.getLogger("vaelthar.voice")

# A free-tier TTS clip takes 2-4 s, so a 4.5 s budget cancelled healthy requests and
# then parked the narrator for two minutes on what looked like a hard failure.
REQUEST_TIMEOUT = 9.0
QUOTA_COOLDOWN = 25      # three requests per minute on the free tier
TRANSIENT_COOLDOWN = 20  # a timeout says nothing about the account
# A fast 503 ("overloaded") usually clears in under a second: one retry inside the
# same 9 s budget beats dropping straight to the Fish/local voice for 20 s.
OVERLOADED_STATUS = 503
OVERLOADED_BACKOFF = 0.6
MAX_ATTEMPTS = 2


def failure_reason(error) -> str:
    """Short, non-secret reason: HTTP status when present, otherwise the error type."""
    status = getattr(getattr(error, "response", None), "status_code", None)
    return f"http {status}" if status is not None else type(error).__name__


def wav_data(value):
    if isinstance(value, dict):
        if value.get("mime_type") == "audio/wav" and isinstance(value.get("data"), str):
            return base64.b64decode(value["data"], validate=True)
        value = value.values()
    elif not isinstance(value, list):
        return None
    return next((audio for item in value if (audio := wav_data(item))), None)


class GeminiVoice:
    def __init__(self):
        self.retry_after = 0

    async def synthesize(self, cues, voice=None):
        key = os.environ.get("GEMINI_API_KEY")
        if (not key or not free_tier.confirmed("gemini")
                or os.environ.get("VAELTHAR_CHARON") != "yes" or monotonic() < self.retry_after
                or not cues or any(cue[0] != "dm" for cue in cues)):
            return None
        body = {
            "model": "gemini-3.8-flash-lite-tts", "store": False,
            "input": [{"type":"user_input", "content":[{"type":"text", "text":" ".join(cue[1] for cue in cues),
                        "annotations":[{"type":"speech_metadata","style":profile("dm")["design"]}]}]}],
            "response_format": {"type":"audio", "mime_type":"audio/wav"},
            "generation_config": {"speech_config":[
                {"voice": gemini_voice_name(voice if voice is not None else os.environ.get("VAELTHAR_GEMINI_VOICE"))}]},
        }
        started = monotonic()
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
                for attempt in range(MAX_ATTEMPTS):
                    budget = REQUEST_TIMEOUT - (monotonic() - started)
                    response = await wait_for(client.post("https://generativelanguage.googleapis.com/v1beta/interactions",
                                              headers={"x-goog-api-key":key}, json=body), budget)
                    if (response.status_code == OVERLOADED_STATUS and attempt + 1 < MAX_ATTEMPTS
                            and REQUEST_TIMEOUT - (monotonic() - started) > OVERLOADED_BACKOFF + 2):
                        # The failed attempt is discarded; nothing from it is played.
                        LOG.warning("gemini_tts_provider_error: sağlayıcı hatası (503), yeniden deneniyor")
                        await sleep(OVERLOADED_BACKOFF)
                        continue
                    response.raise_for_status()
                    break
            audio = wav_data(response.json())
            if audio and len(audio) < 3_000_000 and playable_wav(audio):
                return audio
        except (httpx.HTTPError, ValueError, TimeoutError) as error:
            LOG.warning("gemini_tts_failed: %s", failure_reason(error))
            # The free tier allows three requests per minute, so a 429 must not park
            # the narrator for two minutes; it recovers on the next part instead.
            status = getattr(getattr(error, "response", None), "status_code", None)
            self.retry_after = monotonic() + (QUOTA_COOLDOWN if status == 429 else TRANSIENT_COOLDOWN)
            return None
        # A 200 with unusable audio is a provider defect, not a network blip.
        self.retry_after = monotonic() + TRANSIENT_COOLDOWN
        return None
