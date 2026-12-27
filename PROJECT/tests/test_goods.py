"""Eşya, sahte mal, inanış ve satıcı: hakikat sızmaz, oyuncu keşfederek öğrenir."""

import json

import dm_audit
import pytest
from dm_turn import Decision, build_turn
from fastapi.testclient import TestClient
from goods import NOTHING_LEFT, SELLER, START_CHIME, WARNING, find_ware, giveaway, price_words, wares
from ollama_dm import make_dm
from openings import load_openings
from player_data import export_seat
from srd52 import build_character

from game_store import GameStore
from room_app import create_app, scene_for

SCENE = scene_for("alley")
KNIFE = wares()["star_knife"]


class Table:
    """İki oyunculu masa; zar ve malın hakikati testin elinde."""

    def __init__(self, path, *, die=2, variant="fake", warn=False):
        self.die, self.turns, self.line = die, [], "Baldomar başını hafifçe eğiyor."
        self.store = GameStore(path / "goods.sqlite", roll_d20=lambda: self.die)
        self.store.goods.dice.die = lambda sides: 1 if warn and sides == 3 else sides
        self.app = create_app(self.store, {"onur": "lead", "guest": "side"}, decide=self.decide, adventure=True)
        with self.store._transaction(write=True) as db:
            self.store.goods._stock(db, SCENE)
            db.execute("UPDATE goods_wares SET variant=? WHERE ware='star_knife'", (variant,))
        self.players = {seat: TestClient(self.app, base_url="http://localhost") for seat in ("onur", "guest")}
        for client, code in zip(self.players.values(), ("lead", "side"), strict=True):
            assert client.post("/api/join", json={"code": code}).status_code == 200
        self.count = 0

    def decide(self, turn):
        self.turns.append(turn)
        return Decision(self.line)

    def say(self, text, seat="onur", key=None):
        self.count += 1
        reply = self.players[seat].post(
            "/api/scenes/alley/table", json={"text": text, "request_key": key or f"say-{self.count}"}
        )
        assert reply.status_code == 200, reply.text
        return reply.json()

    def roll(self, seat="onur"):
        self.count += 1
        return self.players[seat].post("/api/scenes/alley/rules/check", json={"request_key": f"roll-{self.count}"})

    def view(self, seat="onur"):
        return next(s for s in self.players[seat].get("/api/state").json()["scenes"] if s["id"] == "alley")

    def names(self, seat="onur"):
        return [item["name"] for item in self.view(seat)["goods"]["items"]]

    def last(self):
        return self.view()["messages"][-1]["text"]


@pytest.fixture
def table(tmp_path):
    return Table(tmp_path)


def leaked(value, variant):
    return KNIFE[variant]["truth"] in json.dumps(value, ensure_ascii=False)


def test_envanter_yalniz_gercekten_alinani_gosterir(table):
    assert table.view()["goods"] == {"items": [], "purse": "6 mark"}
    table.say("Baldomar, o bıçağı alsam ne olur?")
    table.say("Bıçağa bakıyorum.")
    assert table.names() == []
    assert "artık sende" in table.say("Baldomar, bıçağı alıyorum.")["roll_note"]
    assert table.names() == [KNIFE["plain"]]
    assert table.names("guest") == []
    assert table.view()["goods"]["purse"] == "2 mark"


def test_ayni_mesaj_iki_kez_para_almaz(table):
    for _ in range(2):
        table.say("Baldomar, merhemi alıyorum.", key="same")
    assert table.view()["goods"]["purse"] == "4 mark, 5 chime"


def test_para_yetmezse_alisveris_olmaz(table):
    table.say("Baldomar, bıçağı alıyorum.")
    assert "yetmiyor" in table.say("Baldomar, pusulayı alıyorum.")["roll_note"]
    assert table.names() == [KNIFE["plain"]]


@pytest.mark.parametrize("variant", ["true", "fake"])
def test_hakikat_acilmadan_hicbir_yere_sizmaz(tmp_path, variant):
    table = Table(tmp_path, variant=variant)
    replies = [table.say("Baldomar, bıçağı anlat."), table.say("Baldomar, bıçağı alıyorum.")]
    replies += [table.say("Bıçağı inceliyorum."), table.roll().json()]
    seen = [*replies, *(p.get("/api/state").json() for p in table.players.values())]
    seen += [export_seat(table.store, SCENE, "onur"), [turn.goods for turn in table.turns]]
    assert not leaked(seen, variant)
    assert "variant" not in json.dumps(seen)


def test_gercek_ve_sahte_mal_ekranda_ayirt_edilmez(tmp_path):
    views = []
    for variant in ("true", "fake"):
        (tmp_path / variant).mkdir()
        table = Table(tmp_path / variant, variant=variant)
        table.say("Baldomar, bıçağı alıyorum.")
        table.say("Bıçağı inceliyorum.")
        goods, rolled = table.view()["goods"], table.roll().json()
        # Anlatılan ayrıntı oyuncunun gözüyle gördüğüdür; geri kalan her şey aynıdır.
        assert goods["items"][0].pop("noticed") == KNIFE[variant]["tell"]
        views.append((goods, rolled))
    assert views[0] == views[1]


def test_kotu_insight_inandirir_ve_yeni_ayrinti_olmadan_yeniden_tartilmaz(table):
    table.say("Baldomar, bıçak gerçekten yıldızdemiri mi?")
    table.say("Insight zarı atmak istiyorum, bıçak için.")
    assert table.roll().json()["success"] is False
    assert KNIFE["claim"] in table.turns[-1].goods["inanislar"]
    assert "kararını verdi" in table.say("Baldomar'ın bıçağı için insight zarı atıyorum.")["roll_note"]
    assert "Zarı sen gördün" in table.say("Baldomar, bu bıçak sahte!")["roll_note"]


def test_iyi_insight_hakikati_yalniz_o_oyuncuya_yazar(table):
    table.die = 20
    table.say("Baldomar'ın bıçağı için insight zarı atıyorum.")
    assert table.roll().json()["success"] is True
    table.say("Baldomar, bıçağı alıyorum.")
    assert table.view()["goods"]["items"][0]["known"] == KNIFE["fake"]["truth"]
    assert not leaked(table.view("guest")["goods"], "fake")


def test_anlatilan_ayrintiyi_yakalayan_zarsiz_aciga_cikarir(table):
    table.say("Insight zarı atıyorum, Baldomar'ın bıçağı için.")
    table.roll()
    table.say("Bıçağa bakıyorum.")
    assert KNIFE["fake"]["tell"] in table.last()  # model söylemese de masa duyar
    table.say("Baldomar, bu sahte! Sapında mutfak damgası var.")
    assert KNIFE["fake"]["truth"] in table.last()


def test_ayrinti_gorulmeden_tahmin_ise_yaramaz(table):
    table.say("Baldomar, bu bıçak sahte! Sapında mutfak damgası var.")
    assert not leaked(table.view(), "fake")


def test_gercek_malda_suclama_malin_gercek_oldugunu_soylemez(tmp_path):
    table = Table(tmp_path, variant="true")
    table.say("Baldomar, bıçağa bakıyorum.")
    table.say("Baldomar, bu sahte! Şu dalga dalga pasa bak.")
    assert not leaked(table.view(), "true")


def test_gecenin_uyarisi_inanisi_yeniden_acar(tmp_path):
    table = Table(tmp_path, warn=True)
    table.say("Baldomar'ın bıçağı için insight zarı atıyorum.")
    table.roll()
    table.say("Baldomar, bıçağı anlat.")
    table.say("Baldomar, bıçak nereden geldi?")
    said = [m["text"] for m in table.view()["messages"] if WARNING in m["text"]]
    assert len(said) == 1
    table.die = 13
    assert "roll_note" not in table.say("Baldomar'ın bıçağı için insight zarı atıyorum.")
    assert table.roll().json()["roll"]["mode"] == "advantage"


def test_kullaninca_ogrenir_ve_sahteyse_parasini_geri_alir(table):
    table.say("Baldomar, bıçağı alıyorum.")
    table.say("Bıçakla ipi kesiyorum.")
    assert KNIFE["fake"]["truth"] in table.last()
    assert table.view()["goods"]["items"][0]["known"] == KNIFE["fake"]["truth"]
    table.say("Baldomar, bıçak için paramı geri ver!")
    assert table.view()["goods"] == {"items": [], "purse": "6 mark"}


def test_birakilan_esya_envanterden_cikar(table):
    table.say("Feneri alıyorum.")
    assert table.names() == ["İsli fener"]
    table.say("Feneri yere bırakıyorum.")
    assert table.names() == []


@pytest.mark.parametrize(
    "text",
    ["Bıçağı almak istiyorum.", "Bıçağı alsam mı?", "Bıçağımı elime alıyorum.", "Bıçağı elime alıp bakıyorum."],
)
def test_kesin_olmayan_soz_satin_almaz(table, text):
    table.say("Baldomar, bıçağı anlat.")
    table.say(text)
    assert table.names() == []


def test_konusuz_kotu_bilgi_zari_dm_sozunu_inanis_yapar(table):
    table.line = "İzler solda bitiyor; sola gitmişler."
    table.say("Survival zarı atıyorum, izlere bakıyorum.")
    table.roll()
    table.say("Etrafı dinliyorum.")
    assert table.line in table.turns[-1].goods["inanislar"]
    assert table.turns[-2].resolved_check["success"] is False


def test_koltuk_silinince_esya_kaydi_da_silinir(table):
    table.say("Baldomar, bıçağı alıyorum.")
    table.store.rules.forget_character(SCENE, "onur")
    assert table.view()["goods"] == {"items": [], "purse": "6 mark"}


def test_her_masada_hem_sahte_hem_gercek_mal_olur(tmp_path):
    for seed in range(12):
        store = GameStore(tmp_path / f"{seed}.sqlite", seed=seed)
        with store._transaction(write=True) as db:
            stock = store.goods._stock(db, SCENE)
        variants = {row["variant"] for key, row in stock.items() if wares()[key]["seller"]}
        assert variants == {"true", "fake"}


def test_mal_kaydi_tutarli():
    for ware in wares().values():
        for variant in ("true", "fake"):
            if variant in ware:
                assert find_ware(ware["name"]) and ware[variant]["tell"] and ware[variant]["truth"]
        assert ware["price"] <= START_CHIME
    assert price_words(15) == "bir mark beş chime"


def test_denetim_anlaticinin_ele_vermesini_yakalar(table):
    turn = build_turn(table.store, SCENE, "onur", "Baldomar, bıçağı anlat.")
    assert giveaway("Bıçağın sahte olduğu belli.", turn.goods)
    assert not giveaway("Baldomar geriliyor. “Sahte mi? Baldomar'a mı?”", turn.goods)
    assert "ware_leak" in {issue.kind for issue in dm_audit.audit("Bıçağın sahte olduğu belli.", turn)}


def test_model_tezgahi_yalniz_saticiyla_konusunca_gorur(table):
    prompts = []

    def chat(payload):
        prompts.append(json.dumps(payload, ensure_ascii=False))
        return {"message": {"content": "{}"}}

    table.say("Baldomar, bıçağı anlat.")
    table.say("Etrafı dinliyorum.", seat="guest")
    for turn in table.turns:
        try:
            make_dm("test", chat)(turn)
        except Exception:  # noqa: BLE001 - yalnız istem incelenir
            pass
    assert "tezgah" in table.turns[0].goods and "tezgah" not in table.turns[1].goods
    assert any(KNIFE["claim"] in prompt for prompt in prompts)
    assert not any(leaked(prompt, variant) for prompt in prompts for variant in ("true", "fake"))
    assert SELLER in table.turns[0].npc_context["profiles"]


def test_saticiyla_ilgisi_olmayan_bicak_satin_alinmaz(table):
    table.line = "Haydut bıçağını indiriyor."
    table.say("Haydudun bıçağını alıyorum.")
    assert table.view()["goods"] == {"items": [], "purse": "6 mark"}


def test_yere_birakilan_mal_yeniden_parayla_alinmaz(table):
    table.say("Baldomar, bıçağı alıyorum.")
    table.say("Bıçağı yere bırakıyorum.")
    table.say("Bıçağı alıyorum.")
    assert table.view()["goods"]["purse"] == "2 mark"
    assert table.names() == [KNIFE["plain"]]


def test_ad_asli_ogrenilene_kadar_iddiayi_soylemez(table):
    table.say("Baldomar, bıçağı alıyorum.")
    item = table.view()["goods"]["items"][0]
    assert item["name"] == KNIFE["plain"] and "noticed" not in item and "known" not in item
    table.say("Elimdeki bıçağı inceliyorum.")  # envanterdeki İncele düğmesinin cümlesi
    assert table.view()["goods"]["items"][0]["noticed"] == KNIFE["fake"]["tell"]
    table.say("Elimdeki bıçağı kullanıyorum.")
    item = table.view()["goods"]["items"][0]
    assert item["name"] == KNIFE["fake"]["name"] and item["known"] == KNIFE["fake"]["truth"]


#: Sage'in Magic Initiate'i Identify'ı uzun dinlenme başına bir kez ücretsiz verir.
SAGE = {
    **{"name": "Ysra", "species": "dwarf", "archetype": "fighter", "background": "sage", "equipment": "heavy"},
    **{"method": "standard_array", "bonus_mode": "2-1", "boost": "con", "minor": "int"},
    **{"str": "15", "con": "14", "dex": "13", "wis": "12", "int": "10", "cha": "8"},
    **{"class_skill_1": "perception", "class_skill_2": "survival", "mi_wizard_ability": "int"},
    **{"mi_wizard_cantrip_1": "light", "mi_wizard_cantrip_2": "mending", "mi_wizard_spell": "identify"},
}
WIZARD = SAGE | {
    **{"archetype": "wizard", "equipment": "staff", "background": "soldier", "boost": "con", "minor": "dex"},
    **{"class_skill_1": "arcana", "class_skill_2": "insight"},
}


def become(table, form, slots=0):
    """Karakteri kurar ve spell slot sayısını ayarlar."""
    from rules_room import RulesRoom

    sheet = build_character(form)
    pc = RulesRoom._fresh("onur", sheet) | {"build": sheet, "slots": slots}
    with table.store._transaction(write=True) as db:
        db.execute("INSERT OR REPLACE INTO rules_characters VALUES (?,?,?,?)", (*SCENE[:2], "onur", json.dumps(pc)))


def left(table):
    with table.store._transaction() as db:
        pc = table.store.rules._party(db, SCENE)["onur"]
    return pc["slots"], pc["free_casts"].get("identify", 0)


@pytest.mark.parametrize(("form", "slots", "after"), [(WIZARD, 1, (0, 0)), (SAGE, 0, (0, 0)), (SAGE, 1, (1, 0))])
def test_identify_asli_zarsiz_ogretir_ve_hakkini_harcar(table, form, slots, after):
    table.say("Baldomar, bıçağı alıyorum.")
    become(table, form, slots)
    table.say("Elimdeki bıçağa Identify yapıyorum.")
    item = table.view()["goods"]["items"][0]
    assert item["known"] == KNIFE["fake"]["truth"] and left(table) == after
    assert KNIFE["fake"]["truth"] in table.last()


@pytest.mark.parametrize(
    ("form", "slots", "reason"), [(WIZARD, 0, "slot"), (SAGE | {"mi_wizard_spell": "alarm"}, 1, "bilmiyor")]
)
def test_identify_bilmeyen_ya_da_hakki_biten_bir_sey_ogrenmez(table, form, slots, reason):
    table.say("Baldomar, bıçağı alıyorum.")
    become(table, form, slots)
    assert reason in table.say("Elimdeki bıçağa Identify büyüsü yapıyorum.")["roll_note"]
    assert "known" not in table.view()["goods"]["items"][0] and left(table) == (slots, 0)


@pytest.mark.parametrize("variant", ["true", "fake"])
@pytest.mark.parametrize("ware", list(wares()))
def test_bilinmeyen_esyanin_gucu_tarayiciya_gitmez(table, ware, variant):
    """Üzerindeki eşyanın aslı da, gerçek mi sahte mi olduğu da öğrenilmeden hiçbir yanıtta yoktur."""
    spec = wares()[ware]
    if variant not in spec:
        pytest.skip("tek hâli var")
    with table.store._transaction(write=True) as db:
        db.execute("UPDATE goods_wares SET owner='onur', taken=1, variant=? WHERE ware=?", (variant, ware))
    sent = table.players["onur"].get("/api/state").text
    assert spec["look"] in sent
    for side in ("true", "fake"):
        for field in ("truth", "tell"):
            assert spec.get(side, {}).get(field, "\0") not in sent
    if spec[variant]["name"] != spec["plain"]:
        assert spec[variant]["name"] not in sent


def drop_foe(table):
    with table.store._transaction(write=True) as db:
        db.execute("UPDATE scenes SET hp=0 WHERE scope=?", (json.dumps(SCENE),))


def test_rakip_ayaktayken_ustunden_esya_cikmaz(table):
    table.say("Haydudun üstünü arıyorum.")
    table.say("Düdüğü alıyorum.")
    assert table.names() == []


def test_yerdeki_rakibin_ustundeki_esya_bir_kez_bulunur(table):
    whistle = wares()["bone_whistle"]
    drop_foe(table)
    assert "artık sende" in table.say("Haydudun üstünü arıyorum.")["roll_note"]
    assert table.names() == [whistle["plain"]]
    assert whistle["look"] in table.last()
    assert whistle["true"]["truth"] not in json.dumps(table.view(), ensure_ascii=False)
    table.say("Haydudun ceplerini karıştırıyorum.", seat="guest")
    assert NOTHING_LEFT in table.last() and table.names("guest") == []
    table.say("Düdüğü çalıyorum.")
    assert table.names() == [whistle["true"]["name"]]


@pytest.mark.parametrize("text", ["Selma'nın üstünü arıyorum.", "Haydudun üstünü arasam mı?", "Çantama bakıyorum."])
def test_baska_arama_rakibin_esyasini_vermez(table, text):
    drop_foe(table)
    table.say(text)
    assert table.names() == []


def test_her_acilisin_rakibinde_bir_esya_var_ve_dugme_cumleleri_taninir():
    assert {w["foe_of"] for w in wares().values() if w.get("foe_of")} == set(load_openings())
    for key, ware in wares().items():
        assert find_ware(f"Elimdeki {ware['object']} inceliyorum.") == key
        assert find_ware(ware["plain"]) == key and find_ware(ware["true"]["name"]) == key
        assert set(ware) >= {"plain", "object", "kind"}
