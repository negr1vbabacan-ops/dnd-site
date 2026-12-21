"""metrics_panel: yüzdelikler, eşikler, gizlilik ve CLI."""

import json

import metrics_panel as mp


def turn(duration=1000, **extra):
    return {
        "ts": "2026-12-21T10:00:00+00:00",
        "duration_ms": duration,
        "outcome": "ok",
        "provider": "gemini",
        "model": "m",
        "configured": "cloud:gemini",
        "player": "Mira",
        **extra,
    }


def test_percentile_is_nearest_rank():
    assert mp.percentile(list(range(1, 101)), 95) == 95
    assert mp.percentile([5], 95) == 5
    assert mp.percentile([], 50) is None
    assert mp.percentile([1, 2, "x", True], 50) == 1  # sayı olmayan ve bool atılır


def test_dm_latency_threshold_is_red_at_or_above_8s():
    rows = [turn(1000)] * 18 + [turn(9000)] * 2
    data = mp.compute(rows, [])
    assert data["latencies"]["dm_total_ms"]["p95"] == 9000
    assert "dm_total_ms" in data["red"]
    assert mp.compute([turn(2000)] * 10, [])["latencies"]["dm_total_ms"]["status"] == "yeşil"


def test_rates_count_fallback_audit_repeat_and_errors():
    rows = [turn()] * 6 + [
        turn(outcome="fallback"),
        turn(chain_fallback=True),
        turn(audit={"retried": True, "fallback": False, "kinds": ["unknown_name"]}),
        turn(repeated=True),
        turn(outcome="error", error="ProviderUnavailable", error_status=503),
    ]
    rates = mp.compute(rows, [])["rates"]
    assert rates["fallback_rate"]["count"] == 2
    assert rates["audit_reject_rate"]["count"] == 1
    assert rates["repeat_rate"]["count"] == 1
    assert rates["error_rate"]["count"] == 1 and rates["error_rate"]["percent"] == 9.1
    assert "error_rate" in mp.compute(rows, [])["red"]


def test_no_data_is_not_red():
    data = mp.compute([], [])
    assert data["red"] == [] and not data["has_data"]
    assert all(v["status"] == "veri yok" for v in data["latencies"].values())


def event_rows():
    base = {"session": "s1"}
    return [
        {
            **base,
            "layer": "server",
            "method": "POST",
            "path": "/api/scenes/alley/voice-floor",
            "status": 200,
            "seat": 1,
            "scene": "alley",
            "start_ms": 1000,
            "elapsed_ms": 40,
        },
        {
            **base,
            "layer": "server",
            "method": "POST",
            "path": "/api/scenes/alley/voice-floor",
            "status": 200,
            "seat": 2,
            "scene": "alley",
            "start_ms": 9000,
            "elapsed_ms": 700,
        },
        {
            **base,
            "layer": "server",
            "method": "GET",
            "path": "/api/scenes/alley/narration/5.wav",
            "status": 200,
            "seat": 1,
            "scene": "alley",
            "start_ms": 2000,
            "elapsed_ms": 1500,
        },
        {**base, "layer": "browser", "seat": 1, "name": "speech-end", "aligned_ms": 5000},
        {**base, "layer": "browser", "seat": 1, "name": "stt-final", "aligned_ms": 5900},
    ]


def test_event_metrics_command_tts_stt():
    data = mp.compute([], event_rows())
    assert data["latencies"]["command_ms"]["n"] == 2 and data["latencies"]["command_ms"]["p95"] == 700
    assert "command_ms" in data["red"]
    assert data["latencies"]["tts_ready_ms"]["p95"] == 1500
    assert data["latencies"]["stt_ms"]["p95"] == 900


def test_html_report_never_contains_player_names_or_texts():
    rows = [turn(player="GizliOyuncuAdi", error="Boom", outcome="error")]
    page = mp.render_html(mp.compute(rows, event_rows()), "2026-12-21 10:00")
    assert "GizliOyuncuAdi" not in page
    assert "Metrik paneli" in page and "gemini:m" in page  # sağlayıcı adı görünür, oyuncu adı görünmez
    assert "Boom" in page  # hata türü gösterilir


def test_cli_writes_html_and_strict_fails_on_red(tmp_path, capsys):
    turns = tmp_path / "dm_turns.jsonl"
    turns.write_text("\n".join(json.dumps(turn(9500)) for _ in range(5)) + "\n", encoding="utf-8")
    out = tmp_path / "m" / "metrics.html"
    args = ["--turns", str(turns), "--events", str(tmp_path / "yok.jsonl"), "--out", str(out)]
    assert mp.main(args) == 0
    assert out.is_file() and "KIRMIZI" in out.read_text(encoding="utf-8")
    assert mp.main(args + ["--strict"]) == 1
    assert (
        mp.main(["--turns", str(tmp_path / "yok"), "--events", str(tmp_path / "yok"), "--out", str(out), "--strict"])
        == 0
    )


def test_cli_json(tmp_path, capsys):
    code = mp.main(["--turns", str(tmp_path / "yok"), "--events", str(tmp_path / "yok"), "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["has_data"] is False
