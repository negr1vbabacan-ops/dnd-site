"""Live Gemini memory checks. Uses only synthetic, non-sensitive campaign notes."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from cloud_dm import cloud_chat
from fastapi.testclient import TestClient
from memory_store import EntityRef, estimated_tokens
from ollama_dm import make_dm
from reflex import words

from game_store import GameStore
from room_app import create_app, scene_for

CASES = {
    "baseline": "Darius, eski üçüz köprüde neyi teslim edeceğine söz vermiştin?",
    "promise": "Darius, eski üçüz köprüde neyi teslim edeceğine söz vermiştin?",
    "unknown": "Selma, eski üçüz köprüde verilen sözün konusu neydi?",
    "rumor": "Darius, eski saat kulesindeki çanın neden sustuğu konusunda ne biliyorsun?",
    "silent": "Darius, şu anda yükselen suyu görüyor musun?",
    "dense-baseline": "Darius, eski köprü onarım planındaki malzeme ve sırayı anlatır mısın?",
    "dense": "Darius, eski köprü onarım planındaki malzeme ve sırayı anlatır mısın?",
}
MARKERS = ("kehribar güvercin", "mor mandal", "gece mührü")


def setup(path, case):
    store = GameStore(path)
    scene = scene_for("alley")
    earlier = scene._replace(session_id="onceki-oturum", scene_id="onceki-masa")
    if not case.endswith("baseline"):

        def put(key, content, **options):
            defaults = {
                "level": 3,
                "kind": "fact",
                "subjects": (EntityRef("npc", "companion_darius"),),
                "audience": ("onur", "guest"),
                "known_by": ("companion_darius",),
            }
            store.memory.remember(earlier, key, content=content, **(defaults | options))

        put("promise", "Darius eski üçüz köprüye mavi balmumuyla mühürlenmiş haritayı getireceğine söz verdi.")
        put("other", "Yıllar önce pazar yerinde bir deve festivalini izleyen terzi kayboldu.")
        put("private", "Öncü için köprünün gizli işareti mor mandal.", audience=("onur",), known_by=None)
        put("dm", "Köprü altındaki gizli kasa gece mührüyle açılır.", level=5, audience=(), known_by=None)
        put(
            "witness-only",
            "Köprüdeki diğer söz bir kehribar güvercin içindi.",
            known_by=("guard_selma",),
            audience=("onur",),
        )
        if case == "rumor":
            put("bell-fact", "Eski saat kulesindeki çanın dili çatladığı için çan sustu. Darius çatlağı bizzat gördü.")
            put(
                "bell-rumor",
                "Eski saat kulesindeki çanın bir ejderhanın laneti yüzünden sustuğu söylentisi var.",
                kind="rumor",
            )
        if case == "dense":
            details = (
                "Eski köprü onarımı için ilk iş sağlam kuru meşe kalasları ve ince kenarlı kamalar. "
                "Köprü planında ahşap parçalar taşıyıcılar güçlendirilmeden suya indirilmez.",
                "Eski köprü planında geniş halkalı demir zincir ve kısa halkalı yedek zincir var. "
                "Onarım için iki bağlantı ayağı kurulur ve ankrajlar çekme yükü altında ayrı ayrı gözden geçirilir.",
                "Eski köprü onarımı için katranlı kalın halat ve yedek keten halat hazır. "
                "Malzeme kuru yamaçtan taşınır, eski halatların yalnız aşınmayan bölümleri bağlamada kullanılır.",
                "Eski köprü onarımında taş ayaklar ince kireç harcıyla sıvanır. "
                "Harç yağmurdan örtüyle korunur, harç sertleşmeden kalaslarla bağlantı yapılmaz.",
                "Eski köprü planında kanca, maşa ve ahşap tokmak bakım sandığındadır. "
                "Kalıpların iki ucu hizalanınca tokmakla hafifçe vurulur ve geçici dayanaklar kontrol edilir.",
                "Eski köprü onarımının sonunda yükseltilmiş kuru geçiş kontrol edilir. "
                "Kalas, zincir ve halat gözden geçirilmeden taşıyıcıların üstüne kimse çıkarılmaz.",
                "Eski köprü malzemesi kıyıya dizilir. Düzgün taşlar yük taşıyan yerlere ayrılır, "
                "kırık dolgular geçiş yüzeyinde kullanılır ve fazla malzeme akıntının önüne bırakılmaz.",
            )
            for n, detail in enumerate(details):
                put(f"dense-{n}", detail)
    # Discard the first store before making the next session's actual model turn.
    return GameStore(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="+", choices=tuple(CASES), default=list(CASES))
    args = parser.parse_args()
    traces = []
    model, chat = cloud_chat("gemini", traces)
    print(json.dumps({"model": model}), flush=True)
    for number, case in enumerate(args.cases):
        if number:
            sleep(16)
        with TemporaryDirectory() as directory:
            store = setup(Path(directory) / "memory.sqlite", case)
            captured = []

            def measured(payload):
                context = json.loads(payload["messages"][1]["content"])
                captured.append(context.get("recalled_memory", []))
                # Unauthorized text must never be transmitted in any request component.
                assert not any(marker in words(str(payload)) for marker in map(words, MARKERS))
                return chat(payload)

            turns = []
            decide = make_dm(model, measured)

            def measure(turn):
                turns.append(turn.memory_lookup_ms)
                return decide(turn)

            app = create_app(store, {"onur": "owner-fixture", "guest": "guest-fixture"}, decide=measure)
            count = len(traces)
            with TestClient(app, base_url="http://localhost") as player:
                player.post("/api/join", json={"code": "owner-fixture"}).raise_for_status()
                result = player.post("/api/scenes/alley/table", json={"request_key": case, "text": CASES[case]})
                scene = player.get("/api/state").json()["scenes"][0]
            print(
                json.dumps(
                    {
                        "test": case,
                        "question": CASES[case],
                        "status": result.status_code,
                        "text": scene["messages"][-1]["text"] if result.is_success else None,
                        "memory_count": len(captured[0]) if captured else 0,
                        "memory_estimated_tokens": estimated_tokens(captured[0]) if captured and captured[0] else 0,
                        "memory_lookup_ms": turns[0] if turns else None,
                        "provider": traces[-1] if len(traces) > count else None,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            result_metric = traces[-1] if len(traces) > count else {}
            if result_metric.get("http_status") in {401, 403, 429}:
                break


if __name__ == "__main__":
    main()
