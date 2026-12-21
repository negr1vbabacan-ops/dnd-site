"""e2e_play'in tarayıcısız parçaları: rapor, puan kartı, sahte DM/STT, ses üretimi."""
import io
import wave

import pytest

import e2e_play as e2e


def make_steps():
    a = e2e.Step("s", "a", "Sığma")
    b = e2e.Step("s", "b", "Sığma")
    b.status = e2e.FAIL
    c = e2e.Step("s", "c", "Gecikme")
    c.warn("yavaş")
    d = e2e.Step("s", "d", "DM tekrarı")
    d.skip("sağlayıcı yok")
    return [a, b, c, d]


def test_score_card_is_objective():
    card = {row["kategori"]: row for row in e2e.score_card(make_steps())}
    assert card["Sığma"]["puan"] == 50
    assert card["Gecikme"]["puan"] == 50  # uyarı yarım puan
    assert card["DM tekrarı"]["puan"] is None  # ölçülemedi: puan uydurulmaz


def test_reports_list_human_only_and_status(tmp_path):
    run = e2e.Run(tmp_path, "hızlı")
    run.steps = make_steps()
    ver = {"klasör": "x", "mark": "m", "dal": "d", "commit": "c", "runner": "t"}
    md = e2e.render_md(run, ver, ["not"])
    page = e2e.render_html(run, ver, [])
    assert "Kullanıcı oynayarak bakacak" in md and "Kullanıcı oynayarak bakacak" in page
    assert "ölçülemedi" in md and "kaldı" in page


def test_step_context_records_failure(tmp_path):
    run = e2e.Run(tmp_path, "hızlı")
    with run.step("x", "kırılır", "Sığma") as s:
        s.check(False, "beklenen oldu")
    assert run.steps[0].status == e2e.FAIL and "beklenen oldu" in run.steps[0].detail[0]


def test_tone_wav_is_valid_speechlike_audio():
    data = e2e.tone_wav(1.0, 16000, speech_from=0.2)
    with wave.open(io.BytesIO(data)) as w:
        assert w.getframerate() == 16000 and w.getnframes() == 16000


def test_fake_stt_counts_clip_and_reports_no_speech():
    from server_stt import STTNoSpeech

    stt = e2e.FakeStt()
    stt.push("merhaba")
    assert stt.transcribe(b"x" * 1000, "audio/webm") == "merhaba"
    with pytest.raises(STTNoSpeech):
        stt.transcribe(b"x" * 1000, "audio/webm")
    assert stt.clips == [1000, 1000]


def test_recordings_come_from_eval_scenarios():
    recs = e2e.load_recordings()
    assert recs and all(isinstance(v, str) and v for v in recs.values())


def test_fake_dm_returns_recorded_answer_for_known_prompt():
    from types import SimpleNamespace

    recs = {"merhaba hancı": "Hancı başını kaldırır."}
    decide = e2e.make_fake_dm(recs)
    assert decide(SimpleNamespace(question="Merhaba hancı")).narration == "Hancı başını kaldırır."
    assert decide(SimpleNamespace(question="bilinmeyen")).narration in e2e.DEFAULT_REPLIES
