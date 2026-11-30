from __future__ import annotations

import numpy as np

from rf.ai_tuning_assistant import AITuningAssistant, diagnose
from rf.quality_score import calculate_quality_score
from rf.trend_detector import SweepTrendSample, TrendDetector
from rf.validation import analyze_notch


def make_curve(center: float, target: float = 442.2, depth: float = -72.0, noise: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    frequencies = np.linspace(target - 0.25, target + 0.25, 401)
    s21 = -0.8 + depth * np.exp(-0.5 * ((frequencies - center) / 0.012) ** 2)
    if noise:
        s21 += noise * np.sin(np.arange(s21.size) * 2.3)
    return frequencies, s21


def test_quality_score_ready() -> None:
    frequencies, s21 = make_curve(442.2)
    notch = analyze_notch(frequencies, s21)
    trend = TrendDetector().add_sample(SweepTrendSample(notch.frequency_mhz, notch.depth_db, 1.0, 0.1), 442.2)
    score = calculate_quality_score(442.2, notch, 75, 1.0, trend, True, True)
    assert score.global_score >= 80


def test_diagnostic_notch_high_low() -> None:
    high = analyze_notch(*make_curve(442.22))
    low = analyze_notch(*make_curve(442.18))
    assert "decentre" in diagnose(442.2, high, 1.0, 0.1, True, True) or "haut" in diagnose(442.2, high, 1.0, 0.1, True, True)
    assert "decentre" in diagnose(442.2, low, 1.0, 0.1, True, True) or "bas" in diagnose(442.2, low, 1.0, 0.1, True, True)


def test_trend_good_bad_direction() -> None:
    detector = TrendDetector()
    detector.add_sample(SweepTrendSample(442.212, -60, 1.0, 0.1), 442.2)
    good = detector.add_sample(SweepTrendSample(442.207, -62, 1.0, 0.1), 442.2)
    assert good.direction in ("bon sens", "presque parfait")
    bad = detector.add_sample(SweepTrendSample(442.216, -62, 1.0, 0.1), 442.2)
    assert bad.direction in ("mauvais sens", "trop rapide")


def test_false_notch_detection() -> None:
    assistant = AITuningAssistant()
    frequencies, s21 = make_curve(442.2, depth=-10)
    advice = assistant.analyze(frequencies, s21, 442.2, 1.0, True, True)
    assert "faux notch" in advice.diagnostic.lower() or any("faux notch" in alert.message.lower() for alert in advice.alerts)


def test_noisy_curve_detection() -> None:
    assistant = AITuningAssistant()
    frequencies, s21 = make_curve(442.2, noise=4.0)
    advice = assistant.analyze(frequencies, s21, 442.2, 1.0, True, True)
    assert any("bruitee" in alert.message.lower() for alert in advice.alerts) or "bruitee" in advice.diagnostic.lower()


def test_insertion_loss_excessive() -> None:
    assistant = AITuningAssistant()
    frequencies, s21 = make_curve(442.2)
    advice = assistant.analyze(frequencies, s21, 442.2, 3.2, True, True)
    assert "Insertion loss" in advice.diagnostic or any("Insertion loss" in alert.message for alert in advice.alerts)


def test_interaction_cavities() -> None:
    assistant = AITuningAssistant()
    frequencies, s21 = make_curve(442.2)
    advice = assistant.analyze(frequencies, s21, 442.2, 1.0, True, False)
    assert "interaction" in advice.diagnostic.lower() or any("interaction" in alert.message.lower() for alert in advice.alerts)
