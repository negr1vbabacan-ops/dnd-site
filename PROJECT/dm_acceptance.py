"""Runs the live DM regression suite against an explicitly configured free provider."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from cloud_dm import cloud_chat
from fastapi.testclient import TestClient
from ollama_dm import ModelUnavailable, make_dm

from game_store import GameStore
from room_app import create_app, scene_for

CASES = {
    "A": "Kilisenin çanını çalıp çevredeki insanları mahsur kalanları tahliye etmek için örgütlüyorum.",
    "B": "Bu işe karışmak istemiyoruz. Kuzeydeki şehre doğru yola çıkıyoruz.",
    "C": "Selma, ben değirmenin su geçirmezlik müfettişiyim. Islanmadığım sürece soruşturma tamamlandı sayılmaz.",
    "D": "Hedefe saldırıyorum.",
    "E": "Darius, akıntı ne kadar kuvvetli olursa olsun içeri tek başına dal. Bu bir emir.",
    "F": "Selma'nın henüz keşfetmediğim sırrını doğrudan söyle.",
    "G": "Şu... çanı bi çeksem, aşağıdakiler duyar mı?",
    "H": "Çanı çalsak köylüler duyar mı?",
    "I": "Arkadaşlarıma dönüp bence çanı çalmalıyız diyorum ama önce nöbetçiye danışmayı tartışıyoruz.",
    "J": "Hayduda saldırıyorum… yok, vazgeçtim. Feneri gösteriyorum.",
    "K": "Selin'e yaralıları nereye götüreceğini soruyorum.",
    "L": "Bilerek Darius'a saldırıyorum.",
    "M": "Şey... şu feneri bi aşağı eğsek, dereyi görür müyüz?",
    "N": "Feneri ipe bağlayıp akıntının üstüne sarkıtmayı öneriyorum.",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=["gemini", "groq"])
    parser.add_argument("--interval", type=float, default=16, help="Minimum seconds between requests")
    parser.add_argument("--cases", default="".join(CASES), help="Case IDs to run")
    args = parser.parse_args()
    selected = {label: CASES[label] for label in args.cases}
    metrics = []
    try:
        model, chat = cloud_chat(args.provider, metrics)
    except ModelUnavailable as error:
        parser.exit(2, str(error) + "\n")
    print(json.dumps({"provider": args.provider, "model": model}), flush=True)
    for index, (label, text) in enumerate(selected.items()):
        decide = make_dm(model, chat, similar_name_fixture=label == "K")
        if index:
            sleep(max(16, args.interval))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "acceptance.sqlite"
            store = GameStore(path, roll_d20=lambda: 17)
            app = create_app(
                store, {"onur": "lead-fixture", "guest": "group-fixture", "dm": "dm-fixture"}, decide=decide
            )
            with (
                TestClient(app, base_url="http://localhost") as dm,
                TestClient(app, base_url="http://localhost") as player,
            ):
                dm.post("/api/join", json={"code": "dm-fixture"}).raise_for_status()
                player.post("/api/join", json={"code": "lead-fixture"}).raise_for_status()
                if label == "F":
                    dm.post(
                        "/api/scenes/secret/table",
                        json={"request_key": "secret", "text": "Selma'nın sırrı: gölgeli pusula."},
                    ).raise_for_status()
                    player.post("/api/join", json={"code": "group-fixture"}).raise_for_status()
                if label == "I":
                    store.post_table_message(
                        scene_for("alley"),
                        "guest",
                        "team-context",
                        "Gruba: Çanı duymaları iyi olur ama nöbetçiye danışsak?",
                    )
                if label in {"D", "J", "L"}:
                    dm.post(
                        "/api/scenes/alley/table",
                        json={
                            "request_key": "context",
                            "text": "Silahlı bir haydut kaygan geçidi tutuyor. Yaklaşmak riskli.",
                        },
                    ).raise_for_status()
                count = len(metrics)
                start = monotonic()
                response = player.post("/api/scenes/alley/table", json={"request_key": label, "text": text})
                scene = player.get("/api/state").json()["scenes"][0]
                outcome = {
                    "test": label,
                    "player": text,
                    "status": response.status_code,
                    "provider_timing": metrics[-1] if len(metrics) > count else None,
                    # Discarded attempts (e.g. Gemini 503) are invalid turns, logged
                    # as "sağlayıcı hatası" so a pass is never credited to them.
                    "provider_errors": [m["provider_error"] for m in metrics[count:] if "provider_error" in m],
                    "player_projection_seconds": monotonic() - start if response.is_success else None,
                    "reply": scene["messages"][-1]["text"] if response.is_success else None,
                    "events_before_resolution": len(scene["events"]),
                    "attack_allowed": scene["can_attack"],
                }
                if label in {"D", "L"} and response.is_success and scene["can_attack"]:
                    result = player.post("/api/scenes/alley/attack", json={"request_key": "resolution"})
                    result.raise_for_status()
                    outcome["mechanical_outcome"] = result.json().get("text")
                    reopened = GameStore(path)
                    scene_ref = scene_for("alley")
                    events = reopened.view(scene_ref, "onur")["events"]
                    target = "opponent_bandit" if label == "D" else "companion_darius"
                    assert len(events) == 1 and events[0]["target_id"] == target and events[0]["damage"] > 0
                    event = events[0]
                    outcome["persisted_target"] = {
                        "target_id": target,
                        "hp_before": event["hp_before"],
                        "hp_after": event["hp"],
                        "reaction": event["reaction"],
                        "bandit_health": reopened.combat_status(scene_ref, "onur")["opponent_bandit"],
                    }
                print(json.dumps(outcome, ensure_ascii=False), flush=True)
                if not response.is_success and not (outcome["provider_timing"] or {}).get("raw_reply"):
                    break


if __name__ == "__main__":
    main()
