"""DM sesini sonuna kadar beklemeden çalmak için: sağlayıcıdan gelen ses parçaları geldikçe dinleyiciye gider.

Dinleyiciye FLAC gider, çünkü tarayıcının ses öğesi WAV'ı çalmadan önce ~240 KB (24 kHz'te beş saniyelik ses)
biriktiriyor; küçük FLAC çerçevelerinde 0,7 saniyelik ses yetiyor (Chromium'da ölçüldü). Çerçeveler sıkıştırılmaz,
yalnız paketlenir: ses birebir aynıdır ve ek bağımlılık gerekmez."""

import io
import struct
import sys
import wave
from array import array
from asyncio import Event

FRAME = 512  # çerçeve başına örnek; tarayıcı çerçeve sayısına baktığı için küçük tutulur
_RATE_CODES = {16000: 5, 22050: 6, 24000: 7, 44100: 9, 48000: 10}


def _table(poly: int, bits: int) -> tuple[int, ...]:
    top, mask, out = 1 << (bits - 1), (1 << bits) - 1, []
    for value in range(256):
        crc = value << (bits - 8)
        for _ in range(8):
            crc = ((crc << 1) ^ poly if crc & top else crc << 1) & mask
        out.append(crc)
    return tuple(out)


_CRC8, _CRC16 = _table(0x07, 8), _table(0x8005, 16)


class FlacPacker:
    """16 bit tek kanal PCM'i sıkıştırmadan (verbatim) FLAC çerçevelerine koyar."""

    def __init__(self, rate: int):
        self.rate, self.count, self.rest = rate, 0, b""

    def head(self) -> bytes:
        # Toplam uzunluk ve MD5 bilinmiyor: ikisi de 0 yazılır, biçim buna izin verir.
        info = (
            struct.pack(">HH", FRAME, FRAME)
            + bytes(6)
            + ((self.rate << 44) | (15 << 36)).to_bytes(8, "big")
            + bytes(16)
        )
        return b"fLaC" + bytes((0x80, 0, 0, len(info))) + info

    def push(self, pcm: bytes) -> bytes:
        self.rest += pcm
        size = FRAME * 2
        whole = len(self.rest) - len(self.rest) % size
        body, self.rest = self.rest[:whole], self.rest[whole:]
        return b"".join(self._frame(body[at : at + size]) for at in range(0, whole, size))

    def finish(self) -> bytes:
        return self.push(bytes(FRAME * 2 - len(self.rest))) if self.rest else b""

    def _frame(self, pcm: bytes) -> bytes:
        number = chr(self.count).encode("utf-8", "surrogatepass")
        self.count += 1
        head = bytes((0xFF, 0xF8, 0x70 | _RATE_CODES.get(self.rate, 0), 0x08)) + number + struct.pack(">H", FRAME - 1)
        crc = 0
        for byte in head:
            crc = _CRC8[crc ^ byte]
        samples = array("h", pcm)
        if sys.byteorder == "little":
            samples.byteswap()
        frame = head + bytes((crc, 0x02)) + samples.tobytes()
        crc = 0
        for byte in frame:
            crc = ((crc << 8) & 0xFFFF) ^ _CRC16[(crc >> 8) ^ byte]
        return frame + struct.pack(">H", crc)


class StreamFormatError(ValueError):
    """Ses geldi ama parça parça çalınabilecek biçimde değil; aynı söz bütün hâlde istenebilir."""


class WavReader:
    """Parça parça gelen WAV'ın başlığını okur, yalnız ses verisini verir. Yalnız 16 bit tek kanal."""

    def __init__(self):
        self.rate, self._head, self._open = 0, b"", False

    def push(self, data: bytes) -> bytes:
        if self._open:
            return data
        self._head += data
        if len(self._head) < 12:
            return b""
        if self._head[:4] != b"RIFF" or self._head[8:12] != b"WAVE":
            raise StreamFormatError("not a WAV stream")
        at = 12
        while at + 8 <= len(self._head):
            name, size = self._head[at : at + 4], struct.unpack("<I", self._head[at + 4 : at + 8])[0]
            if name == b"data":
                if not self.rate:
                    raise StreamFormatError("WAV data before its format")
                self._open = True
                return self._head[at + 8 :]
            if at + 8 + size > len(self._head):
                break
            if name == b"fmt ":
                kind, channels, self.rate, _, _, bits = struct.unpack("<HHIIHH", self._head[at + 8 : at + 24])
                if channels != 1 or bits != 16 or kind not in (1, 0xFFFE):
                    raise StreamFormatError("only 16-bit mono PCM can be streamed")
            at += 8 + size + (size & 1)
        return b""


class SilenceGate:
    """``voice_output.trim_silence``'ın akan hâli: baştaki ve sondaki ölü sessizlik atılır, aradaki duraksama kalır."""

    LEAD_MS, TAIL_MS, FADE_MS, FLOOR = 30, 110, 25, int(0.012 * 32768)

    def __init__(self, rate: int):
        self.rate, self.block = rate, max(1, rate // 100) * 2
        self.rest, self.held, self.started = b"", bytearray(), False

    def push(self, pcm: bytes) -> bytes:
        self.rest += pcm
        out = bytearray()
        while len(self.rest) >= self.block:
            part, self.rest = self.rest[: self.block], self.rest[self.block :]
            self.held += part
            samples = _samples(part)
            if max(samples) > self.FLOOR or min(samples) < -self.FLOOR:
                self.started = True
                out += self.held
                self.held.clear()
            elif not self.started:
                del self.held[: -self._bytes(self.LEAD_MS)]
        return bytes(out)

    def finish(self) -> bytes:
        if not self.started:
            return b""
        tail = _samples(bytes(self.held + self.rest[: len(self.rest) // 2 * 2])[: self._bytes(self.TAIL_MS)])
        fade = min(len(tail), self.rate * self.FADE_MS // 1000)
        for n in range(fade):
            tail[len(tail) - 1 - n] = int(tail[len(tail) - 1 - n] * n / fade)
        return _bytes(tail)

    def _bytes(self, ms: int) -> int:
        return self.rate * ms // 1000 * 2


def _samples(pcm: bytes) -> array:
    samples = array("h", pcm)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def _bytes(samples: array) -> bytes:
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


def pcm_wav(rate: int, pcm: bytes) -> bytes:
    """16 bit tek kanallı PCM'i çalınabilir WAV yapar."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", "NONE"))
        out.writeframes(pcm)
    return buffer.getvalue()


class LiveClip:
    """Üretilmekte olan bir ses. Kaç kişi dinlerse dinlesin sağlayıcıya tek istek gider."""

    def __init__(self):
        self.provider, self.started, self.done, self.whole = "", False, False, True
        self.packets: list[bytes] = []
        self._pcm = bytearray()
        self._gate = self._flac = None
        self._news = Event()

    def feed(self, provider: str, rate: int, pcm: bytes):
        """Sağlayıcıdan gelen ham parça. İlk duyulur sesle birlikte dinleyiciler başlar."""
        if self._gate is None or not self.started and (self.provider, self._gate.rate) != (provider, rate):
            self._gate, self._flac = SilenceGate(rate), FlacPacker(rate)
        self.provider = provider
        self._add(self._gate.push(pcm))

    def _add(self, pcm: bytes):
        if not pcm:
            return
        packet = self._flac.push(pcm)
        if not self.started:
            packet, self.started = self._flac.head() + packet, True
        self._pcm += pcm
        if packet:
            self.packets.append(packet)
        self._news.set()

    def wav(self) -> bytes:
        """Ses bitti: kuyruğu ekler ve önbelleğe girecek bütün WAV'ı verir."""
        self._add(self._gate.finish())
        self.packets.append(self._flac.finish())
        return pcm_wav(self._gate.rate, bytes(self._pcm))

    def close(self):
        self.done = True
        self._news.set()

    async def ready(self) -> bool:
        """İlk duyulur ses gelince ``True``; ses akmadan bittiyse ``False``."""
        while not (self.started or self.done):
            await self._wait()
        return self.started

    async def listen(self):
        at = 0
        while True:
            while at < len(self.packets):
                at += 1
                if self.packets[at - 1]:
                    yield self.packets[at - 1]
            if self.done:
                return
            await self._wait()

    async def _wait(self):
        news = self._news
        if news.is_set():
            news = self._news = Event()
        await news.wait()
