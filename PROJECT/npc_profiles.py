"""Small compiled NPC briefs for the scene's currently active cast."""

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_profiles():
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "NPC_PROFILES.json"
    return json.loads(path.read_text(encoding="utf-8"))


def active_profiles(npcs):
    profiles = load_profiles()
    return {
        npc: {
            key: value
            for key, value in profiles[npc].items()
            if key not in {"delivery", "voice_preset", "fish_voice", "voice_provider", "voice_name"}
        }
        for npc in npcs[:2]
        if npc in profiles
    }
