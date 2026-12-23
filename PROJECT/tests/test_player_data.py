"""Oyuncu verisini dışa aktarma ve silme: yetki, gizlilik, yedek, geri alınamaz silme."""

import json
import os
import sqlite3
import unittest
from contextlib import closing
from unittest import mock

import player_data
from session_survey import SurveyLog
from tests.test_lobby import Room

from game_store import GameStore, Scene

DM_SECRET = "Kelm Borric gizli mührü taşıyor DM-SIRRI"
OTHER_SECRET = "Misafirin sırrı BASKA-SIR"
OTHER_HOOK = "Misafirin hook'u BASKA-HOOK"
OWN_SECRET = "Benim sırrım KENDI-SIR"


class PlayerDataCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.room = Room(self)
        self.backups = self.room.path.parent / "yedekler"
        os.environ["VAELTHAR_BACKUP_DIR"] = str(self.backups)
        self.guest, self.gc = self.room.seat()
        self.room.post("onur", "/api/lobby/character", {"hook": "Borç peşimde.", "secret": OWN_SECRET})
        self.room.post(
            self.guest, "/api/lobby/character", {"hook": OTHER_HOOK, "secret": OTHER_SECRET}
        ).raise_for_status()
        self.room.post(self.guest, "/api/lobby/private", {"lines": "BASKA-LINE", "veils": "x"}).raise_for_status()
        self.room.post("onur", "/api/lobby/private", {"lines": "BENIM-LINE"}).raise_for_status()
        self.store = GameStore(self.room.path)
        with self.store._transaction() as db:
            row = db.execute("SELECT world_id, campaign_id FROM character_backstories").fetchone()
        self.scene = Scene(row["world_id"], row["campaign_id"], "karanlik-gecit", "alley")
        self.store.post_table_message(self.scene, "onur", "m1", "Hancıya soruyorum ONUR-MESAJ.")
        self.store.post_table_message(self.scene, self.guest, "m2", "Misafir mesajı BASKA-MESAJ.")

    def get(self, seat, path):
        return self.room.clients[seat].get(path)

    def delete(self, seat, path, phrase):
        return self.room.post(seat, path, {"confirm": phrase})


class ExportTests(PlayerDataCase):
    def test_export_has_own_data_only(self):
        r = self.get("onur", "/api/me/export")
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["content-disposition"])
        body = r.text
        data = r.json()
        self.assertEqual(data["format"], 1)
        self.assertEqual(data["background"]["secret"], OWN_SECRET)
        self.assertEqual(data["session_0_notlari"]["lines"], "BENIM-LINE")
        self.assertTrue(any("ONUR-MESAJ" in m["text"] for m in data["mesajlarim"]))
        for foreign in (OTHER_SECRET, OTHER_HOOK, "BASKA-LINE", "BASKA-MESAJ"):
            self.assertNotIn(foreign, body)

    def test_markdown_summary(self):
        r = self.get("onur", "/api/me/export?format=md")
        self.assertIn("text/markdown", r.headers["content-type"])
        self.assertIn("# Oyuncu verisi", r.text)
        self.assertIn(OWN_SECRET, r.text)
        self.assertNotIn(OTHER_SECRET, r.text)
        self.assertEqual(self.get("onur", "/api/me/export?format=xml").status_code, 422)

    def test_requires_a_seat(self):
        anonymous = self.room.client()
        self.assertEqual(anonymous.get("/api/me/export").status_code, 401)

    def test_survey_answers_are_included(self):
        survey = SurveyLog(None)
        survey.submit(
            run="r",
            room="oda1",
            session="s",
            seat="onur",
            name="A",
            ending=False,
            answer={
                "scores": {
                    k: 4 for k in ("mechanics", "world", "continuity", "agency", "narration", "pacing", "recovery")
                },
                "come_back": "yes",
                "note": "iyiydi",
            },
        )
        survey.submit(
            run="r",
            room="oda1",
            session="s",
            seat="guest",
            name="B",
            ending=False,
            answer={
                "scores": {
                    k: 1 for k in ("mechanics", "world", "continuity", "agency", "narration", "pacing", "recovery")
                },
                "come_back": "no",
                "note": "BASKA-NOT",
            },
        )
        data = player_data.export_seat(self.store, self.scene, "onur", surveys=survey, room="oda1")
        self.assertEqual([r["note"] for r in data["anket_yanitlari"]], ["iyiydi"])
        self.assertNotIn("BASKA-NOT", json.dumps(data))

    def test_dm_private_decision_and_dm_scope_never_exported(self):
        for index, (visibility, summary) in enumerate(
            (
                ("dm", DM_SECRET),
                ("party", "Ortak karar ORTAK-KARAR"),
                ("seat:" + self.guest, "Misafire özel BASKA-KARAR"),
            )
        ):
            src = self.store.post_table_message(self.scene, "onur", f"k{index}", f"Hamle {index}.")
            self.store.characters.record(
                self.scene,
                kind="kurtarma",
                actor_seats=("onur",),
                summary=summary,
                source=f"message:{src['id']}",
                visibility=visibility,
            )
        with self.store._transaction(write=True) as db:
            db.execute(
                "UPDATE character_backstories SET clock_name='Saat', clock_detail=? WHERE seat='onur'",
                ("DM-SAAT-DETAYI",),
            )
        body = self.get("onur", "/api/me/export").text
        self.assertIn("ORTAK-KARAR", body)
        for hidden in (DM_SECRET, "DM-SAAT-DETAYI", "BASKA-KARAR"):
            self.assertNotIn(hidden, body)
            self.assertNotIn(hidden, self.get("onur", "/api/campaign/export").text)
        self.assertNotIn("ORTAK-KARAR", self.get(self.guest, "/api/me/export").text)  # guest aktör değil

    def test_campaign_export_is_owner_only_and_leaks_nothing_foreign(self):
        self.assertEqual(self.get(self.guest, "/api/campaign/export").status_code, 403)
        r = self.get("onur", "/api/campaign/export")
        self.assertEqual(r.status_code, 200)
        for foreign in (OTHER_SECRET, OTHER_HOOK, "BASKA-LINE"):
            self.assertNotIn(foreign, r.text)
        self.assertEqual(r.json()["benim_verim"]["background"]["secret"], OWN_SECRET)
        md = self.get("onur", "/api/campaign/export?format=md")
        self.assertIn("# Kampanya dışa aktarımı", md.text)


class DeleteSeatTests(PlayerDataCase):
    def test_wrong_phrase_deletes_nothing(self):
        r = self.delete(self.guest, "/api/me/delete", "yanlış")
        self.assertEqual(r.status_code, 422)
        self.assertIn(OTHER_SECRET, self.get(self.guest, "/api/me/export").text)

    def test_needs_header_and_origin(self):
        r = self.room.clients[self.guest].post("/api/me/delete", json={"confirm": "SİL"})
        self.assertEqual(r.status_code, 403)

    def test_delete_removes_own_data_after_backup_and_keeps_others(self):
        before = self.get("onur", "/api/me/export").json()
        for phrase in ("sil",):  # Türkçe İ tuzağı: "sil" de geçerli onay
            r = self.delete(self.guest, "/api/me/delete", phrase)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["backup"])
        self.assertEqual(len(list(self.backups.glob("vaelthar-campaign-*.sqlite"))), 1)
        after = self.get(self.guest, "/api/me/export").json()
        self.assertIsNone(after["background"]["secret"])
        self.assertIsNone(after["session_0_notlari"])
        self.assertEqual([m["text"] for m in after["mesajlarim"]], [player_data.REMOVED_TEXT])
        with self.store._transaction() as db:
            blob = json.dumps(
                [
                    dict(x)
                    for t in ("character_backstories", "table_lobby", "player_bonds")
                    for x in db.execute(f"SELECT * FROM {t}")
                ]
            )
            texts = [x[0] for x in db.execute("SELECT text FROM table_messages")]
        self.assertNotIn(OTHER_SECRET, blob)
        self.assertNotIn("BASKA-MESAJ", " ".join(texts))
        # Diğer oyuncunun verisi dokunulmadı.
        again = self.get("onur", "/api/me/export").json()
        self.assertEqual(again["background"], before["background"])
        self.assertEqual(again["mesajlarim"], before["mesajlarim"])
        # Yedek silinen veriyi hâlâ içerir (geri alma yolu).
        backup = next(self.backups.glob("vaelthar-campaign-*.sqlite"))
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(
                db.execute("SELECT secret FROM character_backstories WHERE seat=?", (self.guest,)).fetchone()[0],
                OTHER_SECRET,
            )

    def test_backup_failure_blocks_deletion(self):
        with mock.patch("player_data.db_backup.yedek_al", side_effect=player_data.db_backup.BackupError("x")):
            r = self.delete(self.guest, "/api/me/delete", "SİL")
        self.assertEqual(r.status_code, 503)
        self.assertIn(OTHER_SECRET, self.get(self.guest, "/api/me/export").text)

    def test_survey_rows_are_removed_for_the_seat_only(self):
        survey = SurveyLog(None)
        answer = {
            "scores": {k: 3 for k in ("mechanics", "world", "continuity", "agency", "narration", "pacing", "recovery")},
            "come_back": "yes",
        }
        for seat in ("onur", "guest"):
            survey.submit(run="r", room="o", session="s", seat=seat, name=None, answer=answer, ending=False)
        self.assertEqual(survey.forget(room="o", seat="guest"), 1)
        self.assertEqual([r["seat"] for r in survey.rows()], ["onur"])

    def test_survey_file_rewrite_keeps_unreadable_lines(self):
        path = self.room.path.parent / "s.jsonl"
        survey = SurveyLog(path)
        answer = {
            "scores": {k: 3 for k in ("mechanics", "world", "continuity", "agency", "narration", "pacing", "recovery")},
            "come_back": "yes",
        }
        survey.submit(run="r", room="o", session="s", seat="guest", name=None, answer=answer, ending=False)
        survey.submit(run="r", room="o", session="s", seat="onur", name=None, answer=answer, ending=False)
        with path.open("a", encoding="utf-8") as f:
            f.write("bozuk satır\n")
        self.assertEqual(survey.forget(room="o", seat="guest"), 1)
        text = path.read_text(encoding="utf-8")
        self.assertIn("bozuk satır", text)
        self.assertEqual(len([l for l in text.splitlines() if '"onur"' in l]), 1)

    def test_dm_cannot_use_player_data_routes(self):
        self.assertEqual(self.room.clients["onur"].get("/api/me/data").status_code, 200)
        with self.assertRaises(PermissionError):
            player_data.export_seat(self.store, self.scene, "dm")


class DeleteCampaignTests(PlayerDataCase):
    def test_only_owner_and_phrase(self):
        self.assertEqual(self.delete(self.guest, "/api/campaign/delete", "KAMPANYAYI SİL").status_code, 403)
        self.assertEqual(self.delete("onur", "/api/campaign/delete", "SİL").status_code, 422)
        self.assertEqual(self.get("onur", "/api/me/export").status_code, 200)

    def test_delete_wipes_everything_and_closes_the_room(self):
        r = self.delete("onur", "/api/campaign/delete", "kampanyayı sil")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["backup"])
        self.assertEqual(len(list(self.backups.glob("vaelthar-campaign-*.sqlite"))), 1)
        with self.store._transaction() as db:
            self.assertEqual(player_data.leftovers(db, self.scene, self.room.state["local_room"]["id"]), [])
            self.assertIsNone(db.execute("SELECT 1 FROM table_messages LIMIT 1").fetchone())
        # Oda kodu artık geçersiz: kimse eski çerezle içeri giremez.
        self.assertEqual(self.get("onur", "/api/state").status_code, 401)

    def test_backup_failure_keeps_campaign(self):
        with mock.patch("player_data.db_backup.yedek_al", side_effect=player_data.db_backup.BackupError("x")):
            self.assertEqual(self.delete("onur", "/api/campaign/delete", "KAMPANYAYI SİL").status_code, 503)
        self.assertEqual(self.get("onur", "/api/me/export").status_code, 200)


class PhraseTests(unittest.TestCase):
    def test_turkish_case(self):
        for text in ("SİL", "sil", "Sil", " SIL ", "sİl"):
            self.assertTrue(player_data.phrase_ok(text, "SİL"), text)
        self.assertFalse(player_data.phrase_ok("silme", "SİL"))
