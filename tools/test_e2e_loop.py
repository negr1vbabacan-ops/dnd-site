"""e2e_loop güvenlik kurallarının saf mantığı (tarayıcı yok)."""

import e2e_loop as L


def summ(cats, fail=0, warn=0, done=True):
    return {
        "kategoriler": cats,
        "ortalama": round(sum(cats.values()) / len(cats), 1),
        "kaldı": fail,
        "uyarı": warn,
        "ölçülemedi": 0,
        "tamamlandı": done,
    }


def rounds(*summaries):
    return [{"özet": s} for s in summaries]


BASE = summ({"Sığma": 80, "Gecikme": 100}, warn=1)


def test_regression_when_category_drops_more_than_limit():
    verdict, why = L.decide(rounds(BASE), summ({"Sığma": 70, "Gecikme": 100}, warn=1))
    assert verdict == L.REGRESSION and "Sığma" in why


def test_small_drop_within_limit_is_tolerated():
    assert L.decide(rounds(BASE), summ({"Sığma": 78, "Gecikme": 100}))[0] == L.CONTINUE


def test_new_failure_is_regression():
    assert L.decide(rounds(BASE), summ({"Sığma": 80, "Gecikme": 100}, fail=1, warn=1))[0] == L.REGRESSION


def test_incomplete_run_is_never_accepted():
    assert L.decide(rounds(BASE), summ({"Sığma": 100, "Gecikme": 100}, done=False))[0] == L.REGRESSION


def test_target_needs_every_category_and_no_warnings():
    assert L.decide(rounds(BASE), summ({"Sığma": 100, "Gecikme": 100}))[0] == L.TARGET
    assert L.decide(rounds(BASE), summ({"Sığma": 100, "Gecikme": 100}, warn=1))[0] != L.TARGET


def test_turn_limit_stops_after_five_turns():
    history = rounds(BASE, *[summ({"Sığma": 80 + i, "Gecikme": 100}, warn=1) for i in range(1, 5)])
    assert L.decide(history, summ({"Sığma": 90, "Gecikme": 100}, warn=1))[0] == L.TURN_LIMIT


def test_stalls_after_two_rounds_without_progress():
    history = rounds(BASE, BASE)
    assert L.decide(history, BASE)[0] == L.STALLED
    assert L.decide(rounds(BASE), BASE)[0] == L.CONTINUE


def test_summarize_ignores_unmeasured_categories():
    report = {
        "adımlar": [{"durum": "uyarı"}, {"durum": "ölçülemedi"}],
        "puan_kartı": [{"kategori": "A", "puan": 50}, {"kategori": "B", "puan": None}],
        "tamamlandı": True,
    }
    s = L.summarize(report)
    assert s["kategoriler"] == {"A": 50} and s["uyarı"] == 1 and s["ölçülemedi"] == 1
