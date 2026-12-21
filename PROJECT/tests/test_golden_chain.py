"""golden_conversations --chain yolu: sahte chain_chat ile (ağ yok, anahtar yok)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

import cloud_dm  # noqa: E402

_spec = importlib.util.spec_from_file_location("golden_tool", ROOT / "tools" / "golden_conversations.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)


def _fake_chat(payload):
    reply = {
        "narration": "Selma kapıyı aralar, içeriden gelen soluk ışık yüzünü aydınlatır.",
        "intent": "action",
        "target_id": None,
        "allow_attack": False,
    }
    return {"message": {"content": json.dumps(reply, ensure_ascii=False)}}


def test_chain_yolu_demeti_acar_ve_raporlar(monkeypatch, capsys):
    monkeypatch.setattr(cloud_dm, "chain_plan", lambda environ=None: [("gemini", "x")])
    monkeypatch.setattr(cloud_dm, "chain_chat", lambda *a, **k: ("chain", _fake_chat))
    tool.main(["--chain", "--max", "1", "--json"])  # TypeError('tuple' object is not callable) atmamalı
    report = json.loads(capsys.readouterr().out)
    assert report["total"] == 1


def test_chain_anahtar_yoksa_olculemedi(monkeypatch, capsys):
    monkeypatch.setattr(cloud_dm, "chain_plan", lambda environ=None: [])
    assert tool.main(["--chain"]) == 2
    assert "ÖLÇÜLEMEDİ" in capsys.readouterr().err
