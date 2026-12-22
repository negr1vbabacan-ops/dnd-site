"""Oturum arası etkinlikleri (DX15, DENEYIM §6.3, LB31–LB32).

Macera bitince her oyuncu bir kez seçer. Sonuç sunucu zarıyla, sabit ve gösterilmeyen
bir zorluğa karşı belirlenir (K31). Oyuncu yalnız sonuç cümlesini görür; DM bir sonraki
oturumun açılışında anlatır (``character_memory.dm_context`` → ``between_sessions``).
Başarısızlık hiçbir şey kaybettirmez.
"""

import json

from character_memory import PURSUE_DC
from lobby import BOND_NPCS, bond_npcs
from v4_turn import format_currency

ACTIVITIES = {
    "pursue_hook": "Hook'unun peşine düş",
    "work": "Çalış",
    "research": "Araştır",
    "bond": "Bir NPC ile bağ kur",
    "recover": "Dinlen ve iyileş",
}
#: "Korvath'tan başka biri" bir kişi değildir; bağ kurulacak NPC'ler adı bilinenlerdir.
DOWNTIME_NPCS = {item["id"]: item["name"] for item in BOND_NPCS if item["id"] != "korvath"}
#: Çalışmanın kazancı (chime). 1 mark = 10 chime.
WORK_PAY = {True: 20, False: 5}


def options(scene=None):
    """Oyuncunun seçim listesi: etkinlikler ve bağ kurulabilecek NPC'ler."""
    return {
        "activities": [{"id": key, "label": label} for key, label in ACTIVITIES.items()],
        "npcs": [{"id": item["id"], "name": item["name"]} for item in bond_npcs(scene)],
    }


def resolve(store, scene, seat, activity, roll, *, npc=None, campaign=None):
    """Seçimi uygular ve kaydeder. ``{activity, success, detail}`` döner (zar ve DC yok)."""
    if activity not in ACTIVITIES:
        raise ValueError("Bilinmeyen etkinlik.")
    if activity == "pursue_hook":
        result = store.characters.pursue_hook(scene, seat, roll)
        return dict(
            activity=activity,
            success=result["success"],
            filled=result["filled"],
            detail=store.characters.downtime(scene, seat)["detail"],
        )
    success = activity == "recover" or roll >= PURSUE_DC
    if activity == "bond":
        if npc not in DOWNTIME_NPCS:
            raise ValueError("Bağ kurulacak kişiyi seç.")
        name = DOWNTIME_NPCS[npc]
        detail = (
            f"{name} ile vakit geçirdin; sana biraz daha güveniyor."
            if success
            else f"{name} ile görüşemedin; kapısı bu kez kapalıydı."
        )
    elif activity == "work":
        pay = WORK_PAY[success]
        detail = (
            f"İyi bir iş buldun ve {format_currency(pay)} kazandın."
            if success
            else f"İş azdı; ancak {format_currency(pay)} kazanabildin."
        )
    elif activity == "research":
        detail = (
            "Araştırdın ve bir iz yakaladın: bir sonraki oturumda DM sana doğru bir ipucu verecek."
            if success
            else "Araştırdın ama söylentiler birbirini tutmadı; elinde yeni bir şey yok."
        )
    else:
        detail = "Dinlendin; yaraların kapandı, bir sonraki oturuma dinç başlıyorsun."
    # Claim first: a second choice in the same session is refused before any effect.
    store.characters.claim_downtime(scene, seat, activity, roll, success, detail)
    if activity == "bond" and success:
        store.memory.relationship(
            scene,
            f"internal-downtime:{scene.session_id}:{seat}",
            npc,
            seat,
            "trust",
            "Oturum arasında birlikte vakit geçirdiler.",
            audience=(seat,),
        )
    elif activity == "work" and campaign is not None:
        campaign.earn(seat, WORK_PAY[success], "Oturum arası çalışma")
    elif activity == "recover":
        _recover(store, scene, seat)
    return dict(activity=activity, success=success, detail=detail)


def _recover(store, scene, seat):
    """Uzun dinlenme: kayıtlı karakter ölü değilse can dolar, ölüm zarları sıfırlanır.
    Kâğıdı olmayan koltuğa satır yazılmaz (karakter oluşturma açık kalır)."""
    with store._transaction(write=True) as db:
        row = db.execute(
            "SELECT data FROM rules_characters WHERE world=? AND campaign=? AND player=?",
            (scene.world_id, scene.campaign_id, seat),
        ).fetchone()
        if row is None:
            return
        pc = json.loads(row["data"])
        if pc.get("dead"):
            return
        pc.update(hp=pc["max_hp"], stable=False, successes=0, failures=0)
        db.execute(
            "UPDATE rules_characters SET data=? WHERE world=? AND campaign=? AND player=?",
            (json.dumps(pc), scene.world_id, scene.campaign_id, seat),
        )
