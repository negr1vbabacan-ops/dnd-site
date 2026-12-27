"""Optional Charon narration using the confirmed free Gemini account."""

import base64
import json
import logging
import os
import re
from asyncio import get_running_loop, sleep, timeout, wait_for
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
    pooled_client,
    profile,
)
from voice_stream import StreamFormatError

LOG = logging.getLogger("vaelthar.voice")

# A free-tier TTS clip takes 2-4 s, so a 4.5 s budget cancelled healthy requests and
# then parked the narrator for two minutes on what looked like a hard failure.
REQUEST_TIMEOUT = 9.0
QUOTA_COOLDOWN = 25  # three requests per minute on the free tier
# Günlük hak bitince aynı 429 gelir: üst üste gelen her 429 beklemeyi ikiye katlar, yoksa bütün gün her
# cevap önce boş bir isteği bekler.
QUOTA_COOLDOWN_MAX = 900
STREAM_GAP = 6.0  # ses başladıktan sonra iki parça arasında en çok bu kadar beklenir
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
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


class _StreamRefused(ValueError):
    """The stream answered 200 and then reported an error in one of its events."""

    def __init__(self, code):
        super().__init__(str(code))
        self.status = 429 if re.search(r"429|quota|exhausted|rate.?limit", str(code), re.I) else None


def _stream_audio(line: str) -> tuple[int, bytes]:
    """(rate, PCM) of one server-sent line; (0, b"") for every line that carries no audio."""
    if not line.startswith("data:") or line[5:].strip() in ("", "[DONE]"):
        return 0, b""
    event = json.loads(line[5:])
    if event.get("event_type") == "error" or "error" in event:
        error = event.get("error")
        raise _StreamRefused(error.get("code") if isinstance(error, dict) else "stream error")
    delta = event.get("delta")
    if not isinstance(delta, dict) or delta.get("type") != "audio" or not isinstance(delta.get("data"), str):
        return 0, b""
    # audio/l16; rate=24000; channels=1 (the documented default of a streamed answer)
    kind = str(delta.get("mime_type") or "")
    if kind and "l16" not in kind.lower() and "pcm" not in kind.lower():
        raise StreamFormatError("unexpected stream format")
    rate = re.search(r"rate=(\d+)", kind)
    return int(rate[1]) if rate else 24000, base64.b64decode(delta["data"], validate=True)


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
        self.stream_speakers = 2  # yayın hâlinde en çok kaç konuşmacı istenir; reddedilirse azalır, 0 kapatır
        self.quota_hits = 0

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

    def _body(self, cues, voice):
        """The provider request for up to two actors, or None when Gemini must not be asked now."""
        speakers = list(dict.fromkeys(cue[0] for cue in cues))
        if (
            not os.environ.get("GEMINI_API_KEY")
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
        if len(speakers) == 2:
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
        return {
            "model": "gemini-3.8-flash-lite-tts",
            "store": False,
            "input": [{"type": "user_input", "content": content}],
            "response_format": {"type": "audio", "mime_type": "audio/wav"},
            "generation_config": {"speech_config": speech_config},
        }

    def can_speak(self, cues, voice) -> bool:
        return self._body(cues, voice) is not None

    async def synthesize(self, cues, voice=None):
        """Speak up to two actors. ``voice`` is a name, or {actor: name} for a dialogue."""
        body = self._body(cues, voice)
        if body is None:
            return None
        dialogue = len({cue[0] for cue in cues}) == 2
        if dialogue and not self.two_speakers:
            return await self._separately(cues, voice)
        key = os.environ["GEMINI_API_KEY"]
        started = monotonic()
        try:
            client = pooled_client()
            for attempt in range(MAX_ATTEMPTS):
                budget = REQUEST_TIMEOUT - (monotonic() - started)
                response = await wait_for(
                    client.post(
                        ENDPOINT,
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
                self.quota_hits = 0
                return audio
        except (httpx.HTTPError, ValueError, TimeoutError) as error:
            self._failed(error)
            return None
        # A 200 with unusable audio is a provider defect, not a network blip.
        self.last_failure = "geçersiz ses verisi"
        self.retry_after = monotonic() + TRANSIENT_COOLDOWN
        return None

    def _failed(self, error, status=None):
        LOG.warning("gemini_tts_failed: %s", failure_reason(error))
        self.last_failure = failure_reason(error)
        status = status or getattr(getattr(error, "response", None), "status_code", None)
        # The free tier allows three requests per minute, so a 429 must not park the narrator
        # for long at first; only quota answers that keep coming lengthen the pause.
        pause = TRANSIENT_COOLDOWN
        if status == 429:
            if monotonic() >= self.retry_after:  # aynı anda giden parçaların 429'ları tek sayılır
                self.quota_hits += 1
            pause = min(QUOTA_COOLDOWN * 2 ** (max(self.quota_hits, 1) - 1), QUOTA_COOLDOWN_MAX)
        self.retry_after = max(self.retry_after, monotonic() + pause)

    async def stream(self, cues, voice, feed) -> bool:
        """``synthesize`` ile aynı istek, ama ses parçaları geldikçe ``feed(hız, pcm)`` ile verilir.

        ``False``: ses hiç gelmedi ya da yarıda kesildi. Bekleme süresi işlediyse ``synthesize`` de Gemini'yi atlar; işlemediyse
        (400, 503, tanınmayan yanıt) aynı sözü bütün hâlde isteyebilir."""
        speakers = len({cue[0] for cue in cues})
        body = self._body(cues, voice) if speakers <= self.stream_speakers else None
        if body is None or (speakers == 2 and not self.two_speakers):
            return False
        body = {**body, "stream": True, "response_format": {"type": "audio"}}
        fed = 0
        loop = get_running_loop()
        try:
            async with timeout(REQUEST_TIMEOUT) as limit:
                async with pooled_client().stream(
                    "POST", ENDPOINT, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body
                ) as response:
                    if response.status_code in (400, OVERLOADED_STATUS):
                        LOG.warning("gemini_tts_stream_refused: http %s", response.status_code)
                        if response.status_code == 400:
                            self.stream_speakers = speakers - 1
                        return False
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        rate, pcm = _stream_audio(line)
                        if not pcm:
                            continue
                        fed += len(pcm)
                        if fed > 3_000_000:
                            raise ValueError("Voice response too large")
                        feed(rate, pcm)
                        limit.reschedule(loop.time() + STREAM_GAP)
        except StreamFormatError as error:
            LOG.warning("gemini_tts_stream_format: %s", error)
            self.stream_speakers = 0
            return False
        except _StreamRefused as error:
            self._failed(error, error.status)
            return False
        except (httpx.HTTPError, ValueError, TimeoutError) as error:
            self._failed(error)
            return False
        if fed:
            self.quota_hits = 0
        else:
            LOG.warning("gemini_tts_stream_empty: ses bütün hâlde istenecek")
            self.stream_speakers = 0
        return fed > 0
