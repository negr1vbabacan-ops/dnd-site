"""DM söz sırası: yan yana duranların sözlerini DM tek tek, geldikleri sırayla cevaplar.

İki oyuncu aynı anda konuşunca iki model çağrısı birbirini görmeden yazılıyordu: aynı kapı iki ayrı
biçimde açılabiliyordu. Artık ikinci söz, birincinin cevabı yazılana kadar bekler ve onu bilerek
cevaplanır. Başka yerde duranlar birbirini beklemez."""

from threading import Condition
from time import monotonic

WAIT_SECONDS = 40.0  # sağlayıcı zincirinin en uzun turu ~26 sn; takılan bir tur masayı kilitlemesin


class DMQueue:
    def __init__(self, wait: float = WAIT_SECONDS):
        self._turn = Condition()
        self._active: dict[object, frozenset] = {}
        self._waiting: list[tuple[int, int, object, frozenset]] = []
        self._count = 0
        self.wait = wait

    def take(self, near, ticket: int = 0, *, on_wait=None):
        """``near`` ile aynı yerde süren cevap bitene kadar bekler; ``give_back`` için bir anahtar döner.

        ``ticket``: masa sözünün numarası; küçük olan önce geçer. Zar sonucu gibi zaten olmuş
        işler 0 ile öne alınır. ``on_wait`` yalnız gerçekten beklenecekse bir kez çağrılır."""
        key, near = object(), frozenset(near)
        with self._turn:
            self._count += 1
            mine = (ticket, self._count, key, near)
            self._waiting.append(mine)
            blocked = self._blocked(mine)
        try:
            if blocked and on_wait:
                on_wait()
            until = monotonic() + self.wait
            with self._turn:
                while self._blocked(mine) and (left := until - monotonic()) > 0:
                    self._turn.wait(left)
                self._active[key] = near
        finally:
            with self._turn:
                self._waiting.remove(mine)
                self._turn.notify_all()
        return key

    def give_back(self, key):
        """İki kez çağrılması zararsızdır."""
        with self._turn:
            self._active.pop(key, None)
            self._turn.notify_all()

    def _blocked(self, mine) -> bool:
        near = mine[3]
        return any(near & held for held in self._active.values()) or any(
            other[:2] < mine[:2] and near & other[3] for other in self._waiting
        )
