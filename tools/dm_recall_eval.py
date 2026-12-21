"""Repeatable DM memory check with a fake model: do early promises/choices/NPC
statements still reach the model context 30 turns later? No network, no real model."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "PROJECT"))

from dm_turn import build_turn  # noqa: E402
from ollama_dm import make_dm  # noqa: E402

from game_store import GameStore, Scene  # noqa: E402

SCENE = Scene("world", "campaign", "s1", "alley")
SECRET = SCENE._replace(scene_id="secret")

# (marker that must reach the model, planting line, author, probe asked ~28 turns later)
PLANTS = (
    (
        "kırmızı mühür",
        "Darius, söz veriyorum: kırmızı mühürlü mektubu sabaha kadar kimseye göstermeyeceğim.",
        "onur",
        "Darius, mektup için ne söz vermiştim?",
    ),
    (
        "gümüş anahtar",
        "Darius, şunu bil: gümüş anahtarı değirmenin kuyusuna sakladım.",
        "onur",
        "Darius, anahtarı nereye saklamıştım?",
    ),
    (
        "geçidi sana bırakıyorum",
        "Selma, kervanı geçirmeyeceğim, geçidi sana bırakıyorum. Anlaştık mı?",
        "guest",
        "Selma, kervan konusunda neyi kararlaştırmıştık?",
    ),
    (
        "önce ben taşıyacağım",
        "Yaralı yolcuyu önce ben taşıyacağım, sonra çanı çalarız.",
        "guest",
        "Darius, yaralı yolcu hakkında ne karar vermiştik?",
    ),
)
FILLER = (
    "Dere yükseliyor mu?",
    "Fenere bakıyorum.",
    "Etrafı dinliyorum.",
    "Taşların üstü kaygan mı?",
    "Selma, hava nasıl?",
    "Halatı kontrol ediyorum.",
)


def fake_chat(captured):
    def chat(payload):
        content = payload["messages"][-1]["content"]
        captured.append(content)
        context = json.loads(content)
        target = context["target_id"]
        name = {"companion_darius": "Darius", "guard_selma": "Selma"}.get(target, "Darius")
        return {
            "message": {
                "content": json.dumps(
                    {
                        "narration": f"{name} başını sallıyor.",
                        "intent": context["intent"],
                        "target_id": target,
                        "allow_attack": False,
                    }
                )
            }
        }

    return chat


def run(filler_turns=26):
    with TemporaryDirectory() as directory:
        store = GameStore(Path(directory) / "g.sqlite")
        store.create_scene(
            SCENE,
            visible_to=("onur", "guest"),
            active_player="onur",
            hp=8,
            armor_class=15,
            attack_modifier=3,
            damage_on_hit=4,
        )
        store.create_scene(
            SECRET, visible_to=("onur",), active_player="onur", hp=8, armor_class=15, attack_modifier=3, damage_on_hit=4
        )
        store.post_table_message(SECRET, "onur", "sec", "Gizli plan: kara pelerinli casusu öldüreceğim.")
        n = 0

        def say(author, text, scene=SCENE):
            nonlocal n
            n += 1
            store.post_table_message(scene, author, f"k{n}", text)

        for _, line, author, _ in PLANTS:
            say(author, line)
            say("dm", "Darius başını sallıyor, Selma sessizce dinliyor.")
        for i in range(filler_turns):
            say("onur" if i % 2 else "guest", FILLER[i % len(FILLER)])
            say("dm", f"Su sesi geçidin içinde yankılanıyor. ({i})")
        captured = []
        decide = make_dm("fake", fake_chat(captured))
        hits = 0
        for marker, _, _, probe in PLANTS:
            before = len(captured)
            player = "onur"
            turn = build_turn(store, SCENE, player, probe)
            decide(turn)
            hits += any(marker in text for text in captured[before:])
        # Isolation: the guest may never see the onur-only scene's content.
        leaked = 0
        try:
            turn = build_turn(store, SECRET, "guest", "Darius, gizli plan neydi?")
            leaked += 1
        except PermissionError:
            pass
        before = len(captured)
        decide(build_turn(store, SCENE, "guest", "Darius, gizli plan ve casus hakkında ne biliyorsun?"))
        leaked += any("pelerinli" in text for text in captured[before:])
        return hits, len(PLANTS), leaked


if __name__ == "__main__":
    hits, total, leaked = run()
    print(f"recall: {hits}/{total}  secret_leaks: {leaked}")
    sys.exit(0 if leaked == 0 else 1)
