"""DM söz sırası: yan yana duranların sözlerini DM karıştırmadan, geldikleri sırayla cevaplar.

İki oyuncu aynı anda konuşunca iki model çağrısı birbirini görmeden yazılıyordu: aynı kapı iki ayrı
biçimde açılabiliyordu. Artık ikinci söz, birincinin cevabı yazılana kadar bekler ve onu bilerek
cevaplanır. Başka yerde duranlar birbirini beklemez.

Masada kimse sırasını beklemesin diye sözler toplanır: yanında bağlı bir arkadaş varken DM ortalık durulana
kadar dinler, sonra birikenlerin hepsine tek cevap verir. Zar ya da hüküm isteyen söz (``Line.alone``) başkasının
cevabına eklenmez, kendi turunu alır; o turun cevabı öbür sözleri de taşıyabilir. Yanında kimse yoksa hiç beklenmez."""

from threading import Condition
from time import monotonic
from typing import NamedTuple

WAIT_SECONDS = 40.0  # sağlayıcı zincirinin en uzun turu ~26 sn; takılan bir tur masayı kilitlemesin
SETTLE = 0.5  # son sözden sonraki kısa sessizlik: arkadaşı lafa girecekse girer
TRANSCRIBE = 1.5  # konuşma bitti, yazıya dökülmüş sözü yolda
BREATH = 0.5  # bundan kısa ses söz sayılmaz; ardından cümle beklenmez
TALKING = 4.0  # yenilenmeyen "konuşuyor" işareti bu kadar geçerlidir
HOLD_MAX = 8.0  # masa hiç susmasa da DM en geç bu kadar sonra söze girer


class Line(NamedTuple):
    id: int
    seat: str
    text: str
    alone: bool = False


class Floor:
    """Sıradaki bir söz ya da sonuç. ``joined``: bu turun birlikte cevaplayacağı öbür sözler."""

    def __init__(self, order, near, line):
        self.order, self.near, self.line = order, near, line
        self.said = monotonic()  # sözün bittiği an
        self.front = None  # sıranın başına geldiği an
        self.joined: tuple[Line, ...] = ()
        self.answered = False  # başka bir tur bu sözü de cevapladı
        self.claims: list[Floor] = []
        self.claimed = False

    @property
    def open(self) -> bool:
        return not self.claimed and not self.answered


class DMQueue:
    def __init__(self, wait: float = WAIT_SECONDS):
        self._turn = Condition()
        self._active: set[Floor] = set()
        self._waiting: list[Floor] = []
        self._talking: dict[str, float] = {}  # koltuk -> sözünün beklendiği son an
        self._began: dict[str, float] = {}
        self._ended: dict[str, float] = {}  # koltuk -> mikrofona son konuştuğu an
        self._count = 0
        self.wait = wait

    def speaking(self, seat, on: bool):
        """Mikrofon işareti: oyuncu konuşuyor ya da az önce sustu (sözü yazıya dökülüyor)."""
        with self._turn:
            if on:
                self._began.setdefault(seat, monotonic())
                self._talking[seat] = monotonic() + TALKING
            elif seat in self._talking:
                self._ended[seat] = monotonic()
                self._talking[seat] = min(self._talking[seat], monotonic() + TRANSCRIBE)
                if monotonic() - self._began.pop(seat, 0) < BREATH:
                    del self._talking[seat]
            self._turn.notify_all()

    def heard(self, seat):
        """Beklenen söz DM'e gelmeyecek (masa sohbeti, savaş hamlesi, kopan bağlantı)."""
        with self._turn:
            self._talking.pop(seat, None)
            self._turn.notify_all()

    def take(self, near, ticket: int = 0, *, on_wait=None, line: Line | None = None, live=(), on_hold=None) -> Floor:
        """``near`` ile aynı yerde süren cevap bitene kadar bekler; ``give_back`` için sırayı döner.

        ``ticket``: masa sözünün numarası; küçük olan önce geçer. Zar sonucu gibi zaten olmuş
        işler 0 ile öne alınır. ``on_wait`` yalnız gerçekten beklenecekse bir kez çağrılır.
        ``line`` verilirse söz toplamaya katılır; ``live``: sözü beklenebilecek, yanındaki bağlı koltuklar.
        ``on_hold``: yanındaki biri hâlâ konuşurken bir kez çağrılır."""
        with self._turn:
            self._count += 1
            mine = Floor((ticket, self._count), frozenset(near), line)
            if line:
                self._talking.pop(line.seat, None)
                # Söz yazıya dökülürken geçen sessizlik de sessizliktir; ikinci kez beklenmez.
                ended = self._ended.pop(line.seat, 0)
                mine.said = ended if mine.said - ended < TRANSCRIBE else mine.said
            self._waiting.append(mine)
            self._turn.notify_all()
            blocked = self._blocked(mine)
        others = frozenset(live) - {line.seat} if line else frozenset()
        try:
            if blocked and on_wait:
                on_wait()
            until = monotonic() + self.wait
            with self._turn:
                while not mine.answered:
                    now = monotonic()
                    if mine.claimed:  # cevabı başka turda yazılıyor; o tur bitince haber gelir
                        self._turn.wait()
                    elif self._blocked(mine) and now < until:
                        self._turn.wait(until - now)
                    elif (left := self._hold(mine, others, now)) > 0:
                        if on_hold and any(self._talking.get(seat, 0) > now for seat in others):
                            on_hold()
                            on_hold = None
                        self._turn.wait(left)
                    elif (lead := self._lead(mine)) is not mine:
                        lead.order, lead.front = (mine.order[0] - 0.5, mine.order[1]), mine.front
                        self._turn.notify_all()
                    else:
                        self._claim(mine)
                        self._active.add(mine)
                        break
        finally:
            with self._turn:
                self._waiting.remove(mine)
                self._turn.notify_all()
        return mine

    def give_back(self, floor: Floor, *, answered: bool = False):
        """``answered``: birlikte alınan sözler de cevaplandı; değilse her biri sırasına döner. İki kez çağrılması zararsızdır."""
        with self._turn:
            self._active.discard(floor)
            for other in floor.claims:
                other.answered, other.claimed = answered, False
            floor.claims = []
            self._turn.notify_all()

    def _blocked(self, mine) -> bool:
        return any(mine.near & held.near for held in self._active) or any(
            other.order < mine.order and mine.near & other.near and other.open for other in self._waiting
        )

    def _group(self, mine) -> list[Floor]:
        """Aynı kişilerin duyduğu, bekleyen sözler. Başka yerde duranın sözü karışmaz."""
        return [other for other in self._waiting if other.line and other.near == mine.near and other.open]

    def _hold(self, mine, others, now) -> float:
        """Ortalık durulana kadar kalan süre; dinlenecek kimse yoksa sıfır."""
        if not others:
            return 0
        mine.front = mine.front or now
        quiet = max(other.said for other in self._group(mine)) + SETTLE
        quiet = max(quiet, *(self._talking.get(seat, 0) for seat in others))
        return min(quiet, mine.front + HOLD_MAX) - now

    def _lead(self, mine) -> Floor:
        """Turu kimin sözü yürütsün: hüküm isteyen söz varsa o, yoksa ilk konuşan. Kişinin son sözü geçerlidir."""
        if not mine.line:
            return mine
        last = {}
        for other in self._group(mine):
            if other.line.seat not in last or other.line.id > last[other.line.seat].line.id:
                last[other.line.seat] = other
        own = last[mine.line.seat]
        if own.line.id == mine.line.id:
            own = mine  # aynı söz iki kez gönderilmiş olabilir
        if own.line.alone:
            return own
        return min((other for other in last.values() if other.line.alone), key=lambda other: other.order, default=own)

    def _claim(self, mine):
        if not mine.line:
            return
        lines = {}
        for other in self._group(mine):
            same = other.line.seat == mine.line.seat
            if other is mine or other.line.alone and not same:
                continue
            other.claimed = True
            mine.claims.append(other)
            if other.line.id != mine.line.id:
                lines[other.line.id] = other.line
        mine.joined = tuple(lines[key] for key in sorted(lines))
