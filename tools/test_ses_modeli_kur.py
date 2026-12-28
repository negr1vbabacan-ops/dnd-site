import hashlib
import io
import sys
import tarfile
from pathlib import Path

import pytest

from tools import rehearsal_launcher
from tools import ses_modeli_kur as kur


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def source(tmp_path):
    """Yerel klasörden verilen model: hem dosya dosya hem tek pakette."""
    (tmp_path / "voice.bin").write_bytes(b"ses")
    with tarfile.open(tmp_path / "m.tar.bz2", "w:bz2") as bundle:
        info = tarfile.TarInfo("model/voice.bin")
        info.size = 3
        bundle.addfile(info, io.BytesIO(b"ses"))
    return {
        "target": tmp_path / "sesler" / "supertonic-3",
        "page": tmp_path.as_uri() + "/",
        "files": {"voice.bin": digest(tmp_path / "voice.bin")},
        "archive": (tmp_path / "m.tar.bz2").as_uri(),
        "archive_sha256": digest(tmp_path / "m.tar.bz2"),
    }


@pytest.mark.parametrize("change", [{}, {"page": "file:///yok/"}, {"archive": "file:///yok"}])
def test_the_model_lands_whole_from_either_source(source, change):
    kur.install_model(**{**source, **change})
    target = source["target"]
    assert (target / "voice.bin").read_bytes() == b"ses"
    assert [path.name for path in target.parent.iterdir()] == ["supertonic-3"]


def test_a_changed_file_is_not_installed(source):
    with pytest.raises(ValueError):
        kur.install_model(**{**source, "files": {"voice.bin": "0" * 64}, "archive_sha256": "0" * 64})
    assert list(source["target"].parent.iterdir()) == []


def test_a_blocked_or_wrong_address_falls_to_the_next(tmp_path):
    """28.12: oyunun PC'sinde PyPI bağlantısı kesiliyordu."""
    (tmp_path / "bozuk").write_bytes(b"x")
    (tmp_path / "dogru").write_bytes(b"ses")
    urls = ["file:///yok", (tmp_path / "bozuk").as_uri(), (tmp_path / "dogru").as_uri()]
    kur.fetch(urls, tmp_path / "inen", digest(tmp_path / "dogru"))
    assert (tmp_path / "inen").read_bytes() == b"ses"


def test_the_game_still_opens_without_the_internet(monkeypatch, tmp_path, capsys):
    def offline():
        raise OSError("ağ yok")

    monkeypatch.setattr(kur, "TARGET", tmp_path / "yok")
    monkeypatch.setattr(kur, "LOG", tmp_path / "kayit" / "ses-modeli.log")
    monkeypatch.setattr(kur, "install_library", offline)
    assert kur.main([]) == 1
    assert "Oyun yine açılır" in capsys.readouterr().out
    assert "OSError: ağ yok" in kur.LOG.read_text(encoding="utf-8")


def test_the_server_itself_starts_the_install(monkeypatch):
    """27.12: kurulum başlatıcıdaydı. Başlatıcı kodu güncelledi ama eski hâliyle sürdüğü için adım hiç çalışmadı."""
    started = []
    monkeypatch.setattr(rehearsal_launcher.subprocess, "Popen", lambda args, **_: started.append(args))
    rehearsal_launcher.start_voice_install()
    assert started[0][0] == sys.executable and Path(started[0][-1]).samefile(kur.__file__)
