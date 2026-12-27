import hashlib
import io
import tarfile

import pytest

from tools import ses_modeli_kur as kur


def archive(path):
    with tarfile.open(path, "w:bz2") as bundle:
        info = tarfile.TarInfo("model/voice.bin")
        info.size = 3
        bundle.addfile(info, io.BytesIO(b"ses"))
    return path.as_uri(), hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_model_lands_whole(tmp_path):
    url, digest = archive(tmp_path / "m.tar.bz2")
    target = tmp_path / "sesler" / "supertonic-3"
    kur.install_model(target, url, digest)
    assert (target / "voice.bin").read_bytes() == b"ses"
    assert [path.name for path in target.parent.iterdir()] == ["supertonic-3"]


def test_a_changed_file_is_not_installed(tmp_path):
    url, _ = archive(tmp_path / "m.tar.bz2")
    target = tmp_path / "sesler" / "supertonic-3"
    with pytest.raises(ValueError):
        kur.install_model(target, url, "0" * 64)
    assert list(target.parent.iterdir()) == []


def test_the_game_still_opens_without_the_internet(monkeypatch, tmp_path, capsys):
    def offline():
        raise OSError("ağ yok")

    monkeypatch.setattr(kur, "TARGET", tmp_path / "yok")
    monkeypatch.setattr(kur, "install_library", offline)
    assert kur.main([]) == 1
    assert "Oyun yine açılır" in capsys.readouterr().out
