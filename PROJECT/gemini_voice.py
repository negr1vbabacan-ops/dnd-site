"""Optional Charon narration using the confirmed free Gemini account."""

import base64
import logging
import os
from asyncio import sleep, wait_for
from time import monotonic

import free_tier
import httpx
from voice_output import (
    NARRATOR,
    delivery,
    gemini_catalog_name,
    gemini_voice_name,
    join_wavs,
    playable_wav,
    profile,
)

LOG = logging.getLogger("vaelthar.voice")

# A free-tier TTS clip takes 2-4 s, so a 4.5 s budget cancelled healthy requests and
# then parked the narrator for two minutes on what looked like a hard failure.
REQUEST_TIMEOUT = 9.0
QUOTA_COOLDOWN = 25  # three requests per minute on the free tier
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


def charon_enabled() -> bool:
    """Charon is on whenever the free Gemini account is confirmed.

    It used to need a separate VAELTHAR_CHARON=yes that nothing documented, so a
    correctly configured table silently spoke with the local Windows voice and the
    narrator choice looked broken. ``VAELTHAR_CHARON=no`` turns it off on purpose.
    """
    return os.environ.get("VAELTHAR_CHARON", "").strip().lower() not in {"no", "0", "off", "false"}


class GeminiVoice:
    def __init__(self):
        self.retry_after = 0
        self.last_failure = None
        self.two_speakers = True  # 400 gelirse kapanır, konuşmacılar ayrı istenir

    def status(self) -> dict:
        """Why the narrator is (not) speaking with Gemini; never contains the key."""
        if not os.environ.get("GEMINI_API_KEY"):
            reason = "GEMINI_API_KEY tanımlı değil"
        elif not free_tier.confirmed("gemini"):
            reason = "VAELTHAR_FREE_TIER içinde gemini onayı yok"
        elif not charon_enabled():
            reason = "VAELTHAR_CHARON=no ile kapatılmış"
        elif monotonic() < self.retry_after:
            reason = "kısa bekleme: son istek başarısız (" + (self.last_failure or "bilinmiyor") + ")"
        else:
            return {"available": True, "reason": "", "last_failure": self.last_failure}
        return {"available": False, "reason": reason, "last_failure": self.last_failure}

    @staticmethod
    def _style(speaker, mood=()):
        if speaker == NARRATOR:
            return profile(NARRATOR)["design"]
        direction = delivery(speaker, *mood).get("direction")
        return " ".join(
            part for part in (profile(speaker).get("design"), f"Ton: {direction}." if direction else "") if part
        )

    async def _separately(self, cues, voices):
        """One request per speaker, for a provider that refuses two voices at once."""
        turns = []
        for cue in cues:
            if turns and turns[-1][-1][0] == cue[0]:
                turns[-1].append(cue)
            else:
                turns.append([cue])
        clips = []
        for turn in turns:
            clip = await self.synthesize(tuple(turn), voices)
            if clip is None:
                return None
            clips.append(clip)
        try:
            return join_wavs(clips)
        except ValueError:
            return None

    async def synthesize(self, cues, voice=None):
        """Speak up to two actors. ``voice`` is a name, or {actor: name} for a dialogue."""
        key = os.environ.get("GEMINI_API_KEY")
        speakers = list(dict.fromkeys(cue[0] for cue in cues))
        if (
            not key
            or not free_tier.confirmed("gemini")
            or not charon_enabled()
            or monotonic() < self.retry_after
            or not 1 <= len(speakers) <= 2
            or (len(speakers) == 2 and not isinstance(voice, dict))
        ):
            return None
        names = {}
        for speaker in speakers:
            wanted = voice.get(speaker) if isinstance(voice, dict) else voice
            if speaker == NARRATOR:
                names[speaker] = gemini_voice_name(wanted or os.environ.get("VAELTHAR_GEMINI_VOICE"))
            else:
                # No catalog name means Fish, never a silent reassignment.
                names[speaker] = gemini_catalog_name(wanted)
        if None in names.values():
            return None
        dialogue = len(speakers) == 2
        if dialogue and not self.two_speakers:
            return await self._separately(cues, voice)
        if dialogue:
            content = [
                {
                    "type": "text",
                    "text": cue[1],
                    "annotations": [
                        {"type": "speech_metadata", "speaker": cue[0], "style": self._style(cue[0], cue[2:])}
                    ],
                }
                for cue in cues
            ]
            speech_config = {"speakers": [{"speaker": speaker, "voice": name} for speaker, name in names.items()]}
        else:
            content = [
                {
                    "type": "text",
                    "text": " ".join(cue[1] for cue in cues),
                    "annotations": [{"type": "speech_metadata", "style": self._style(speakers[0], cues[0][2:])}],
                }
            ]
            speech_config = [{"voice": names[speakers[0]]}]
        body = {
            "model": "gemini-3.8-flash-lite-tts",
            "store": False,
            "input": [{"type": "user_input", "content": content}],
            "response_format": {"type": "audio", "mime_type": "audio/wav"},
            "generation_config": {"speech_config": speech_config},
        }
        started = monotonic()
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
                for attempt in range(MAX_ATTEMPTS):
                    budget = REQUEST_TIMEOUT - (monotonic() - started)
                    response = await wait_for(
                        client.post(
                            "https://generativelanguage.googleapis.com/v1beta/interactions",
                            headers={"x-goog-api-key": key},
                            json=body,
                        ),
                        budget,
                    )
                    if (
                        response.status_code == OVERLOADED_STATUS
                        and attempt + 1 < MAX_ATTEMPTS
                        and REQUEST_TIMEOUT - (monotonic() - started) > OVERLOADED_BACKOFF + 2
                    ):
                        # The failed attempt is discarded; nothing from it is played.
                        LOG.warning("gemini_tts_provider_error: sağlayıcı hatası (503), yeniden deneniyor")
                        await sleep(OVERLOADED_BACKOFF)
                        continue
                    if dialogue and response.status_code == 400:
                        LOG.warning("gemini_tts_two_speakers_rejected: konuşmacılar ayrı istenecek")
                        self.two_speakers = False
                        return await self._separately(cues, voice)
                    response.raise_for_status()
                    break
            audio = wav_data(response.json())
            if audio and len(audio) < 3_000_000 and playable_wav(audio):
                return audio
        except (httpx.HTTPError, ValueError, TimeoutError) as error:
            LOG.warning("gemini_tts_failed: %s", failure_reason(error))
            self.last_failure = failure_reason(error)
            # The free tier allows three requests per minute, so a 429 must not park
            # the narrator for two minutes; it recovers on the next part instead.
            status = getattr(getattr(error, "response", None), "status_code", None)
            self.retry_after = monotonic() + (QUOTA_COOLDOWN if status == 429 else TRANSIENT_COOLDOWN)
            return None
        # A 200 with unusable audio is a provider defect, not a network blip.
        self.last_failure = "geçersiz ses verisi"
        self.retry_after = monotonic() + TRANSIENT_COOLDOWN
        return None
