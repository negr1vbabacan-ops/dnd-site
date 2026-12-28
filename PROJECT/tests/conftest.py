import os
from pathlib import Path

import pytest

_PROJECT_DIR = str(Path(__file__).resolve().parents[1])
_current = os.environ.get("PYTHONPATH", "")
_parts = [p for p in _current.split(os.pathsep) if p] if _current else []
if _PROJECT_DIR not in _parts:
    os.environ["PYTHONPATH"] = os.pathsep.join([_PROJECT_DIR, *_parts])


# CI'da (VAELTHAR_BLOCK_NETWORK=1) dış ağa çıkış yasak: testler gerçek sağlayıcılara
# (bulut DM, TTS, STT) gitmemeli, hepsi taklit edilmeli. Yalnız yerel adreslere izin var.
if os.environ.get("VAELTHAR_BLOCK_NETWORK") == "1":
    import socket

    _LOCAL = {"localhost", "127.0.0.1", "127.0.0.2", "127.0.0.3", "::1", "testserver"}
    _real_connect = socket.socket.connect
    _real_getaddrinfo = socket.getaddrinfo

    def _host(address):
        return address[0] if isinstance(address, tuple) else address

    def _guarded_connect(self, address):
        host = _host(address)
        if isinstance(host, str) and host not in _LOCAL and self.family != socket.AF_UNIX:
            raise RuntimeError(f"Testte dış ağ çağrısı engellendi: {address!r}")
        return _real_connect(self, address)

    def _guarded_getaddrinfo(host, *args, **kwargs):
        if host not in _LOCAL and host is not None:
            raise RuntimeError(f"Testte dış ağ çözümlemesi engellendi: {host!r}")
        return _real_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = _guarded_connect
    socket.getaddrinfo = _guarded_getaddrinfo


# Geliştiricinin kendi makinesinde .env'den gelen gerçek anahtarlar (GEMINI_API_KEY,
# FISH_AUDIO_API_KEY, VAELTHAR_FREE_TIER...) testlere sızmasın. Charon varsayılan açık
# olduğundan, anahtar varken "yerel sesi taklit et" diyen testler gerçek Gemini'ye gidip
# gerçek ses dönüyordu (yerelde kırmızı, CI'da yeşil). Her test temiz ortamla başlar;
# ortam isteyen testler kendi `patch.dict(os.environ, ...)` çağrısını yapar.
_KEEP = {"VAELTHAR_BLOCK_NETWORK"}


@pytest.fixture(autouse=True)
def _clean_provider_environment(monkeypatch, tmp_path_factory):
    for name in list(os.environ):
        if name not in _KEEP and (
            name.endswith("_API_KEY") or name.startswith("VAELTHAR_") or name.startswith("FISH_AUDIO_")
        ):
            monkeypatch.delenv(name, raising=False)
    # Yeni masa her seferinde başka bir köşede açılır; testler Karanlık Geçit'in metnine bakar.
    # Açılış seçimini sınayan test bu değişkeni siler.
    monkeypatch.setenv("VAELTHAR_OPENING", "karanlik-gecit")
    # Silme ve temizleme öncesi alınan otomatik yedek kişinin gerçek ~/Vaelthar-Backups klasörüne düşmesin.
    monkeypatch.setenv("VAELTHAR_BACKUP_DIR", str(tmp_path_factory.getbasetemp() / "yedekler"))
    # Yolda çıkan olay rastgeledir; onu sınayan test ihtimali kendi koyar (test_wanderings.py).
    monkeypatch.setattr("interludes.odds", lambda *args, **kwargs: 0)
    # Yedek ses modeli kurulu bir bilgisayarda da testler onu yüklemesin.
    monkeypatch.setattr("supertonic_voice.MODEL_DIR", tmp_path_factory.getbasetemp() / "model-yok")
