"""DM'in dinlerken çıkardığı kısa sesler ("hı hı", "dinliyorum").

Her ses anlatıcının sesiyle bir kez üretilir ve bu bilgisayarda saklanır (``PLAYTEST_LOGS/dm-nods``,
commit edilmez); sonra kota harcamaz. Üretim oyunu bekletmez: hazır olmayan ses o an çalmaz.
"""

import logging
import re
from pathlib import Path
from time import monotonic

from voice_output import playable_wav, trim_silence

LOG = logging.getLogger("uvicorn.error")
NODS = ("Hı hı.", "Dinliyorum.", "Hmm, evet.")
FOLDER = Path(__file__).resolve().parents[1] / "PLAYTEST_LOGS" / "dm-nods"
#: Ses servisinin dakikalık hakkı azdır; onay sesi DM'in cevabının önüne geçmesin.
SECONDS_BETWEEN = 60


class DmNods:
    def __init__(self, synthesize):
        self.synthesize = synthesize
        self.busy = False
        self.next_at = 0.0

    @staticmethod
    def path(index: int, voice: str) -> Path:
        return FOLDER / f"{re.sub(r'[^A-Za-z0-9]', '', voice)}-{index}.wav"

    def ready(self, index: int, voice: str) -> bytes | None:
        try:
            return self.path(index, voice).read_bytes()
        except OSError:
            return None

    def due(self) -> bool:
        return not self.busy and monotonic() >= self.next_at

    async def make(self, index: int, voice: str) -> None:
        if not self.due():
            return
        self.busy, self.next_at = True, monotonic() + SECONDS_BETWEEN
        try:
            audio = await self.synthesize((("dm", NODS[index]),), voice)
            if audio is None:
                return
            audio = trim_silence(audio)
            if not playable_wav(audio):
                return
            target = self.path(index, voice)
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(".part")
            part.write_bytes(audio)
            part.replace(target)
        except OSError as error:
            LOG.warning("dm_nod_not_saved: %s", type(error).__name__)
        finally:
            self.busy = False
