"""Oturum sonu anketi (YH13 + B6): 7 başlık 1–5, kalıcı JSONL kaydı, oyuncular birbirini görmez."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import session_survey
from fastapi.testclient import TestClient
from session_survey import KEYS, SurveyLog

from game_store import GameStore
from room_app import create_app

ORIGIN = {"origin": "http://localhost"}
FULL = {key: 4 for key in KEYS}


def answer(**changes):
    return {"scores": dict(FULL), "come_back": "yes", "favorite_moment": "Darius'un kapıyı tutması.", **changes}


class SurveyDomainTests(unittest.TestCase):
    def test_seven_titles_in_the_decided_order(self):
        self.assertEqual(
            [title for _, title, _ in session_survey.QUESTIONS],
            [
                "Mekanik doğruluk",
                "Evren uyumu",
                "Karakter devamlılığı",
                "Seçime saygı",
                "Anlatım",
                "Tempo",
                "Hata sonrası toparlanma",
            ],
        )

    def test_validation_needs_every_score_in_range_and_a_return_answer(self):
        with self.assertRaises(ValueError):
            session_survey.validate(answer(scores={**FULL, "pacing": 6}))
        with self.assertRaises(ValueError):
            session_survey.validate(answer(scores={k: v for k, v in FULL.items() if k != "world"}))
        with self.assertRaises(ValueError):
            session_survey.validate(answer(come_back="sonra"))
        clean = session_survey.validate(answer(note="  çok   iyiydi  "))
        self.assertEqual(clean["note"], "çok iyiydi")

    def test_latest_answer_wins_and_survives_a_new_process(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "PLAYTEST_LOGS" / "surveys.jsonl"
            log = SurveyLog(path)
            for seat, back in (("onur", "yes"), ("guest", "maybe"), ("p3", "yes"), ("p4", "yes")):
                log.submit(
                    run="r1",
                    room="fixed",
                    session="s1",
                    seat=seat,
                    name=None,
                    answer=answer(come_back=back),
                    ending=True,
                )
            log.submit(
                run="r1",
                room="fixed",
                session="s1",
                seat="guest",
                name="Selin",
                answer=answer(come_back="yes", scores={**FULL, "pacing": 2}),
                ending=True,
            )
            reopened = SurveyLog(path)  # yeni süreç: kayıt diskte
            rows = reopened.latest(run="r1", room="fixed", session="s1")
            self.assertEqual(len(rows), 4)
            summary = session_survey.summarize(rows)
            self.assertTrue(summary["b6_met"])
            self.assertEqual(summary["come_back"], {"yes": 4, "maybe": 0, "no": 0})
            self.assertEqual(summary["averages"]["pacing"]["lowest"], 2)
            self.assertEqual(summary["weakest"][0], "pacing")

    def test_b6_fails_below_three_of_four(self):
        rows = [{"scores": FULL, "come_back": back} for back in ("yes", "yes", "maybe", "no")]
        self.assertFalse(session_survey.summarize(rows)["b6_met"])


class SurveyRoomTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.log = SurveyLog(self.dir / "surveys.jsonl")
        self.app = create_app(
            GameStore(self.dir / "t.sqlite"), {"onur": "lead", "guest": "side", "dm": "d" * 20}, survey_log=self.log
        )

    def join(self, client, code):
        client.post("/?menu=join", headers=ORIGIN, data={"code": code}, follow_redirects=False)
        return client.get("/api/survey").json()

    def test_player_submits_updates_and_sees_only_their_own_answer(self):
        with (
            TestClient(self.app, base_url="http://localhost") as onur,
            TestClient(self.app, base_url="http://localhost") as guest,
        ):
            self.assertEqual(onur.get("/api/survey").status_code, 401)
            view = self.join(onur, "lead")
            self.assertEqual(len(view["questions"]), 7)
            self.assertIsNone(view["answer"])
            headers = {**ORIGIN, "x-vaelthar-seat": view["seat"]}
            self.assertEqual(onur.post("/api/survey", json=answer(), headers=headers).status_code, 200)
            self.assertEqual(onur.post("/api/survey", json=answer(come_back="maybe"), headers=headers).status_code, 200)
            self.assertEqual(onur.get("/api/survey").json()["answer"]["come_back"], "maybe")
            # Başka oyuncu onurun yanıtını görmez.
            self.assertIsNone(self.join(guest, "side")["answer"])
        rows = [json.loads(line) for line in (self.dir / "surveys.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["come_back"] for row in rows], ["yes", "maybe"])
        self.assertEqual(rows[0]["seat"], "onur")

    def test_bad_input_cross_origin_and_dm_are_refused(self):
        with (
            TestClient(self.app, base_url="http://localhost") as onur,
            TestClient(self.app, base_url="http://localhost") as dm,
        ):
            view = self.join(onur, "lead")
            headers = {**ORIGIN, "x-vaelthar-seat": view["seat"]}
            self.assertEqual(
                onur.post("/api/survey", json=answer(scores={**FULL, "world": 0}), headers=headers).status_code, 422
            )
            self.assertEqual(
                onur.post(
                    "/api/survey",
                    json=answer(),
                    headers={"origin": "http://evil.example", "x-vaelthar-seat": view["seat"]},
                ).status_code,
                403,
            )
            self.assertEqual(onur.post("/api/survey", json=answer(), headers=ORIGIN).status_code, 403)
            self.assertEqual(onur.get("/api/dm/survey").status_code, 403)
            dm_view = self.join(dm, "d" * 20)
            self.assertFalse(dm_view["can_answer"])
            self.assertEqual(
                dm.post(
                    "/api/survey", json=answer(), headers={**ORIGIN, "x-vaelthar-seat": dm_view["seat"]}
                ).status_code,
                403,
            )
            summary = dm.get("/api/dm/survey").json()
            self.assertEqual(summary["responses"], 0)
        self.assertFalse((self.dir / "surveys.jsonl").exists())

    def test_survey_script_is_served_and_loaded_before_room_js(self):
        with TestClient(self.app, base_url="http://localhost") as client:
            self.assertEqual(client.get("/room-survey.js").status_code, 200)
        html = (Path(__file__).resolve().parents[1] / "room.html").read_text(encoding="utf-8")
        self.assertLess(html.index("/room-survey.js"), html.index('src="/room.js"'))


if __name__ == "__main__":
    unittest.main()
