"""e2e_play'in tarayıcısız parçaları: rapor, puan kartı, sahte DM/STT, ses üretimi."""

import io
import wave

import e2e_play as e2e
import pytest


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
    assert stt.hear(b"x" * 1000, "audio/webm").text == "merhaba"
    with pytest.raises(STTNoSpeech):
        stt.hear(b"x" * 1000, "audio/webm")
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


def test_fast_mode_isolates_real_providers(monkeypatch):
    import asyncio

    monkeypatch.setenv("GEMINI_API_KEY", "gizli")
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "gizli")
    monkeypatch.setenv("VAELTHAR_E2E_CHROMIUM", "/x")
    import os

    import fish_voice
    import gemini_voice
    import supertonic_voice

    # Sınıf yamasını test sonunda geri al: aynı pytest sürecindeki ses testleri etkilenmesin.
    for provider in (gemini_voice.GeminiVoice, fish_voice.FishVoice, supertonic_voice.SupertonicVoice):
        for name in ("synthesize", "stream"):
            monkeypatch.setattr(provider, name, getattr(provider, name))
    e2e.isolate_providers()

    assert "GEMINI_API_KEY" not in os.environ and "FISH_AUDIO_API_KEY" not in os.environ
    assert os.environ["VAELTHAR_E2E_CHROMIUM"] == "/x"
    assert asyncio.run(gemini_voice.GeminiVoice().synthesize([], None)) is None
    assert asyncio.run(fish_voice.FishVoice().synthesize([])) is None
    assert asyncio.run(supertonic_voice.SupertonicVoice().synthesize([("dm", "Dur.")])) is None


def test_median_and_rss_helpers():
    assert e2e.median([5, 1, 3]) == 3 and e2e.median([]) == 0
    assert e2e.rss_mb() is None or e2e.rss_mb() > 0


def test_quality_steps_add_golden_and_metric_categories(tmp_path, monkeypatch):
    import metrics_panel

    monkeypatch.setattr(metrics_panel, "TURNS_PATH", tmp_path / "yok-turns.jsonl")
    monkeypatch.setattr(metrics_panel, "EVENTS_PATH", tmp_path / "yok-events.jsonl")
    run = e2e.Run(tmp_path, "hızlı")
    e2e.quality_steps(run)
    card = {row["kategori"]: row for row in e2e.score_card(run.steps)}
    assert card["Golden konuşmalar"]["adım"] == 20 and card["Golden konuşmalar"]["puan"] == 100
    assert card["Metrikler"]["ölçülen"] == 0 and card["Metrikler"]["puan"] is None  # kayıt yok: puan uydurulmaz


def test_quality_steps_metric_breach_is_a_warning_not_a_failure(tmp_path, monkeypatch):
    import json

    import metrics_panel

    turns = tmp_path / "dm_turns.jsonl"
    turns.write_text(
        "\n".join(json.dumps({"duration_ms": 20000, "outcome": "ok", "provider": "p", "model": "m"}) for _ in range(5))
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(metrics_panel, "TURNS_PATH", turns)
    monkeypatch.setattr(metrics_panel, "EVENTS_PATH", tmp_path / "yok-events.jsonl")
    run = e2e.Run(tmp_path, "hızlı")
    e2e.quality_steps(run)
    metric = {s.name: s for s in run.steps if s.category == "Metrikler"}
    assert metric["DM tamamlanma"].status == e2e.WARN
    assert not [s for s in run.steps if s.status == e2e.FAIL]
