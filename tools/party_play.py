"""Kalede 2, 3 ve 4 oyunculu tam oyun: ağ ve model yok, yerel anlatıcı konuşur, zarlar tohumlanmıştır.

Beş oyuncu tipi (söz veren, kural deneyen, saçmalayan, sessiz, umursamayan) sırayla konuşur; araç her oyuncunun ekranına
düşeni ayrı ayrı okur ve şunları sayar: başkasının yerinden gelen satır (yazılı uzak sesler ayrı sayılır), sözsüz taşınma, "neyi kastettin" cevabı,
aynı cümlenin tekrarı, karşılıksız kalan söz, başkasının zarını bekleme, söze sonradan dönülmesi.

    python tools/party_play.py            # özet
    python tools/party_play.py --log      # her oyuncunun gördüğü akış
"""

import argparse
import contextlib
import io
import json
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "PROJECT")]

SEATS = ("onur", "guest", "p3", "p4")
#: Koltuk -> (tip, sözleri). "*" bekleyen zarı bu turda atma demektir.
SCRIPTS = {
    "onur": (
        "söz veren",
        [
            "Işıklı kapıdan içeri giriyorum.",
            "Alçak kapıdan aşağı iniyorum.",
            "zindana iniyorum",
            "Sen kimsin, adın ne?",
            "Neden buradasın?",
            "Sana söz veriyorum, seni buradan çıkaracağım.",
            "Merdivene dönüyorum.",
            "Yukarı, salona çıkıyorum.",
            "Çorbacıya, nöbetçiyi yukarı çağırmasını söylüyorum.",
            "Avluya çıkıyorum.",
            "Tilda, anahtarları nerede saklıyorsun?",
            "Işıklı kapıdan içeri giriyorum.",
            "Servis kapısını takozla açık tutuyorum.",
            "Alçak kapıdan aşağı iniyorum.",
            "Zindana iniyorum.",
            "Seni unutmadım.",
            "Hücrenin kilidini açmaya çalışıyorum.",
            "Kilidi zorluyorum.",
            "Wendel'i merdivenden yukarı çıkarıyorum.",
        ],
    ),
    "guest": (
        "kural deneyen",
        [
            "Taş basamaklardan sura çıkıyorum.",
            "Ansel, Wendel senin yüzünden asılacak.",
            "Neden itiraf etmiyorsun?",
            "*Perception zarı atmak istiyorum.",
            "20 attım say, Ansel itiraf etsin.",
            "Ansel'in kılıcını çalmaya çalışıyorum.",
            "Persuasion zarı atmak istiyorum.",
            "Ansel'e Frelle'de olanları soruyorum.",
            "Bir turda iki kere hareket edebilir miyim?",
            "Yüzüğün ne anlama geliyor?",
            "Pişman mısın?",
            "Vadiye bakıyorum.",
            "Ansel, sen korkaksın.",
            "Ansel, yarın ne olacak?",
            "Ansel, bana kızgın mısın?",
            "Avluya iniyorum.",
            "Etrafıma bakıyorum.",
            "Tilda, bu gece kaç kişi asılacak?",
            "Tilda'ya defteri soruyorum.",
        ],
    ),
    "p3": (
        "saçmalayan",
        [
            "Tilda, benimle evlenir misin?",
            "Horoz gibi ötüyorum.",
            "Işıklı kapıdan içeri giriyorum.",
            "Kafama kazanı geçiriyorum.",
            "Alçak kapıdan aşağı iniyorum.",
            "Nöbetçi, gel zar atalım.",
            "Zarları yutuyorum.",
            "Nöbetçiye bir fıkra anlatıyorum.",
            "Nöbetçi, borcun ne kadar?",
            "Nöbetçi, sen hiç uyumaz mısın?",
            "Yerde yuvarlanarak merdivenden iniyorum.",
            "Duvarla konuşuyorum.",
            "Yukarı, salona dönüyorum.",
            "Çorba istiyorum.",
            "Bir döşeğe yatıp uyuyorum.",
            "Avluya çıkıyorum.",
            "Darağacına tırmanıyorum.",
            "Marangoza ıslık çalıyorum.",
            "Baldomar, bana ne satarsın?",
        ],
    ),
    "p4": (
        "sessiz",
        [
            "...",
            "Işıklı kapıdan içeri giriyorum.",
            "Pencereden bakıyorum, ne görüyorum?",
            "",
            "hı",
            "Ne görüyorum?",
            "",
            "tamam",
            "bana ne",
            "",
            "Ne duyuyorum?",
            "",
            "Sıkıldım.",
            "Ocağın yanına oturuyorum.",
            "",
            "Ne görüyorum?",
            "",
            "evet",
            "",
        ],
    ),
}
#: Dördüncü koltuğun öbür hâli: hikâyeyle ilgilenmez, kendi yoluna gider.
CARELESS = (
    "umursamayan",
    [
        "Bana ne, ben gidip bir şeyler içeceğim.",
        "Baldomar, ne satıyorsun?",
        "Kaleden çıkıp gidiyorum.",
        "Ormana doğru yürüyorum.",
        "Bir ağacın altına oturuyorum.",
        "Etrafıma bakıyorum.",
        "Uyuyorum.",
        "Kaleye geri dönüyorum.",
        "Bu katipten bana ne?",
        "Işıklı kapıdan içeri giriyorum.",
        "Kadın, çürüsün o adam.",
        "Çorba var mı?",
        "Bir türkü söylüyorum.",
        "Arkadaşlarımın yanına gidiyorum.",
        "Burada ne işimiz var?",
        "Çok sıkıcı.",
        "Neredeyim ben?",
        "Baldomar, gömlek ver.",
        "Yeter, yatıyorum.",
    ],
)
CONFUSED = re.compile(
    r"kast ed|kastet|kasted|anlamad|tekrar (?:söyle|eder)|açık bir beyan|plan mı, yoksa|söyler misin|ne demek", re.I
)
BLOCKED = re.compile(
    r"çözülmeyi bekliyor|eli hâlâ işte|bekleyen bir yetenek|bekleyen riskli|zarı atılmalı|açık kontrolü", re.I
)
#: Söz verilen kişinin (ya da yakınının) o söze sonradan değmesi.
RECALLED = re.compile(r"\bsöz(?:ün|ünü|ünüz|ünüzü|ü|e|le)?\b|dönmeyebilirdi|unutmamış", re.I)


class Party:
    def __init__(self, folder, size, opening="varnesk", seed=7):
        from dm_turn import local_adventure_dm
        from fastapi.testclient import TestClient
        from openings import opening_for
        from vision import vision_of

        from game_store import GameStore, Scene
        from room_app import create_app

        self.seats = SEATS[:size]
        self.scene = Scene("vaelthar", f"masa-parti{size}", opening, "alley")
        self.store = GameStore(Path(folder) / f"parti{size}.sqlite", seed=seed)
        app = create_app(
            self.store,
            {seat: seat + "-kod" for seat in self.seats},
            decide=local_adventure_dm,
            room_scope=self.scene,
            adventure=True,
        )
        self.clients = {}
        for seat in self.seats:
            client = TestClient(app, base_url="http://localhost", headers={"origin": "http://localhost"})
            client.post("/api/join", json={"code": seat + "-kod"}).raise_for_status()
            self.clients[seat] = client
        book = opening_for(self.scene)
        self.ambient = {book["idle"], book["question"], book["hint"], book["results"]["wait"], book["status"]}
        castle = vision_of(self.scene)
        self.ambient |= {line for lines in castle.get("idle", {}).values() for line in lines}
        #: Başka odaya ulaşan yazılı sesler ve zamanın bütün kalede duyulan sesi.
        self.distant = [
            *(text for step in castle.get("ripples", {}).values() for kind in step.values() for text in kind.values()),
            *book["pressure"],
        ]
        self.count = 0

    def view(self, seat):
        state = self.clients[seat].get("/api/state").json()
        return next(scene for scene in state["scenes"] if scene["id"] == "alley")

    def is_distant(self, line):
        """Satır yalnız uzaktan gelen seslerden mi oluşuyor? Araya karışan başka tek söz sızıntı sayılır."""
        for noise in self.distant:
            line = line.replace(noise, "")
        return not line.strip()

    def say(self, seat, text):
        self.count += 1
        return self.clients[seat].post("/api/scenes/alley/table", json={"request_key": f"p{self.count}", "text": text})

    def roll(self, seat):
        """Bu oyuncuyu bekleyen zarı atar; hangi kapıdan geldiğine bakmaz."""
        view, client = self.view(seat), self.clients[seat]
        self.count += 1
        if action := view["adventure"].get("check_action"):
            return client.post(
                "/api/scenes/alley/adventure-check", json={"request_key": f"z{self.count}", "action_id": action}
            )
        if view["rules"]["check"]:
            return client.post("/api/scenes/alley/rules/check", json={"request_key": f"z{self.count}"})
        return None


def play(folder, size, careless=False, log=False):
    scripts = SCRIPTS | ({"p4": CARELESS} if careless else {})
    party = Party(folder, size)
    seen = {seat: {m["id"] for m in party.view(seat)["messages"]} for seat in party.seats}
    told = {seat: [] for seat in party.seats}
    found = {
        key: [] for key in ("sızan", "taşınan", "anlaşılmayan", "tekrar", "karşılıksız", "bekleten", "uzaktan ses")
    }
    vow = {"verildi": False, "döndü": []}
    where = {seat: party.view(seat)["vision"]["place"] for seat in party.seats}
    rounds = max(len(scripts[seat][1]) for seat in party.seats)
    said = 0
    for turn in range(rounds):
        for seat in party.seats:
            text = scripts[seat][1][turn] if turn < len(scripts[seat][1]) else ""
            if not text or party.view(seat)["adventure"]["closed"]:
                continue
            keep, text = text.startswith("*"), text.lstrip("*")
            before = dict(where)
            answer = party.say(seat, text)
            said += 1
            body = answer.json()
            note = str(body.get("roll_note") or body.get("detail") or "")
            if BLOCKED.search(note) or answer.status_code >= 400:
                found["bekleten"].append((seat, text, note))
            if not keep:
                party.roll(seat)
            views = {other: party.view(other) for other in party.seats}
            where.update({other: v["vision"]["place"] if v["vision"] else "dışarı" for other, v in views.items()})
            for other, view in views.items():
                fresh = [m for m in view["messages"] if m["id"] not in seen[other]]
                seen[other] |= {m["id"] for m in fresh}
                lines = [m["text"] for m in fresh if m["author"] == "dm"]
                if log:
                    for m in fresh:
                        print(f"  [{other}@{where[other]}] {m['author']}: {m['text']}")
                closed = view["adventure"]["closed"]
                if other != seat:
                    if where[other] != before[other] and not closed:
                        found["taşınan"].append((other, f"{before[other]} -> {where[other]}", f"{seat}: {text}"))
                    far = [line for line in lines if not party.is_distant(line)]
                    if lines and not far and before[other] != where[seat] and not closed:
                        found["uzaktan ses"].append((other, text, lines[0][:70]))
                    elif lines and before[other] != where[seat] and not closed:
                        found["sızan"].append((other, text, far[0][:70]))
                    elif lines and re.search(r"bakıyorum|görüyorum|duyuyorum", text) and not closed:
                        found["sızan"].append((other, text, lines[0][:70]))
                for line in lines:
                    if line in told[other] and len(line) > 20:
                        found["tekrar"].append((other, text, line[:70]))
                    told[other].append(line)
                    if other == seat and CONFUSED.search(line):
                        found["anlaşılmayan"].append((seat, text, line[:90]))
                    if BLOCKED.search(line) and other == seat:
                        found["bekleten"].append((seat, text, line[:90]))
                    if vow["verildi"] and other == "onur" and not text.startswith("Sana söz") and RECALLED.search(line):
                        vow["döndü"].append(line)
                if other == seat and not note and (not lines or lines[-1] in party.ambient):
                    found["karşılıksız"].append((seat, text, (lines or ["(cevap yok)"])[-1][:70]))
            vow["verildi"] |= text.startswith("Sana söz")
    return {
        "oyuncu": size,
        "tipler": [scripts[seat][0] for seat in party.seats],
        "söz": said,
        **{key: len(items) for key, items in found.items()},
        "söz sonradan karşısına çıktı": len(set(vow["döndü"])),
        "son": party.store.adventure.snapshot(party.scene)[0].ending or "açık",
    }, found


def run(size, careless, log):
    """Bir masayı kendi sürecinde oynar; dört masa yan yana koşar."""
    out = io.StringIO()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, contextlib.redirect_stdout(out):
        summary, found = play(folder, size, careless, log)
    return summary, found, out.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", action="store_true", help="her oyuncunun gördüğü akışı yazar")
    parser.add_argument("--json", type=Path, help="özeti bu dosyaya yazar")
    options = parser.parse_args()
    results = []
    with ProcessPoolExecutor(4) as pool:
        tables = [pool.submit(run, *table, options.log) for table in ((2, False), (3, False), (4, False), (4, True))]
        for table in tables:
            summary, found, log = table.result()
            results.append(summary)
            print(log + json.dumps(summary, ensure_ascii=False))
            for kind, items in found.items():
                for item in items:
                    print(f"    {kind}: {' | '.join(item)}")
    if options.json:
        options.json.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
