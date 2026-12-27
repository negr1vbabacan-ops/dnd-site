"""Modele önceden sorulan soru: cevap arkada yazılır, isteyen en çok belli bir süre bekler."""

from __future__ import annotations

import json
import logging
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from hashlib import sha256
from threading import Lock, Thread

LOG = logging.getLogger("vaelthar.ahead")


class Ahead:
    """``run(data)`` aynı veri için bir kez çalışır. Hata ve gecikme ``None`` demektir; oyuncu hiçbir zaman takılmaz."""

    def __init__(self, run):
        self.run = run
        self.lock = Lock()
        self.key = None
        self.future: Future | None = None

    def prepare(self, data) -> Future:
        key = sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        with self.lock:
            if key != self.key:
                self.key, self.future = key, Future()
                Thread(target=self._work, args=(self.future, data), daemon=True).start()
            return self.future

    def _work(self, future, data):
        try:
            future.set_result(self.run(data))
        except Exception as error:  # sağlayıcı, ağ ya da biçim hatası: çağıran hazır metnine döner
            LOG.info("ahead_failed: %s", type(error).__name__)
            future.set_result(None)

    def result(self, data, wait: float):
        try:
            return self.prepare(data).result(timeout=wait)
        except FutureTimeout:
            LOG.info("ahead_late: %.1f s", wait)
            return None
