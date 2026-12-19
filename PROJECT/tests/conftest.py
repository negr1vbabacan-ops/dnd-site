import os
from pathlib import Path

_PROJECT_DIR = str(Path(__file__).resolve().parents[1])
_current = os.environ.get("PYTHONPATH", "")
_parts = [p for p in _current.split(os.pathsep) if p] if _current else []
if _PROJECT_DIR not in _parts:
    os.environ["PYTHONPATH"] = os.pathsep.join([_PROJECT_DIR, *_parts])
