from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from rf.reports import build_report_payload, export_json
from rf.validation import (
    CavityMemory,
    DriftTracker,
    Thresholds,
    analyze_notch,
    evaluate_insertion_loss,
    evaluate_isolation,
    final_validation,
    readiness_level_from_score,
    thresholds_from_profile,
)


def make_notch(center: float = 442.2, depth: float = -72.0) -> tuple[np.ndarray, np.ndarray]:
    frequencies = np.linspace(center - 0.25, center + 0.25, 401)
    s21 = -0.8 + depth * np.exp(-0.5 * ((frequencies - center) / 0.012) ** 2)
    return frequencies, s21


def test_isolation_statuses() -> None:
    assert evaluate_isolation(55).status == "ROUGE"
    assert evaluate_isolation(65).status == "JAUNE"
    assert evaluate_isolation(75).status == "VERT"
    assert "excellente" in evaluate_isolation(90).message


def test_insertion_loss_statuses() -> None:
    assert evaluate_insertion_loss(1.2).status == "VERT"
    assert evaluate_insertion_loss(2.0).status == "JAUNE"
    assert evaluate_insertion_loss(3.0).status == "ROUGE"


def test_notch_q_factor() -> None:
    frequencies, s21 = make_notch()
    analysis = analyze_notch(frequencies, s21, Thresholds(notch_depth_db=60))
    assert analysis.depth_db < -60
    assert analysis.width_khz > 0
    assert analysis.q_factor > 1000


def test_drift_detection() -> None:
    tracker = DriftTracker()
    tracker.add_sample(0, 442.2)
    result = tracker.add_sample(60, 442.204)
    assert result.total_khz > 3
    assert result.status == "instable"


def test_interaction_detection() -> None:
    frequencies, s21 = make_notch(442.2)
    first = analyze_notch(frequencies, s21)
    shifted_frequencies, shifted_s21 = make_notch(442.205)
    second = analyze_notch(shifted_frequencies, shifted_s21)
    memory = CavityMemory(drift_limit_khz=2)
    memory.validate(1, type("N", (), {"frequency_mhz": first.frequency_mhz, "depth_db": first.depth_db})())
    result = memory.validate(2, type("N", (), {"frequency_mhz": second.frequency_mhz, "depth_db": second.depth_db})())
    assert not result.ok


def test_final_validation_status() -> None:
    frequencies, s21 = make_notch()
    notch = analyze_notch(frequencies, s21)
    drift = DriftTracker().result()
    result = final_validation(notch, notch, 80, 78, 1.0, 1.1, True, drift, True)
    assert result.final_status in ("Production Grade", "Field Acceptable")
    assert result.readiness_score >= 75


def test_readiness_levels() -> None:
    assert readiness_level_from_score(95) == "Production Grade"
    assert readiness_level_from_score(80) == "Field Acceptable"
    assert readiness_level_from_score(60) == "Emergency / Temporary"
    assert readiness_level_from_score(40) == "Rework Required"


def test_report_json() -> None:
    frequencies, s21 = make_notch()
    notch = analyze_notch(frequencies, s21)
    drift = DriftTracker().result()
    validation = final_validation(notch, notch, 80, 78, 1.0, 1.1, True, drift, True)
    payload = build_report_payload("VE2MO RF Lab", "tech", "duplexer", "profile", 447.2, 442.2, validation.final_status, validation, [], validation.alerts)
    path = export_json(payload, Path("reports/test-report.json"))
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["title"] == "Duplexer Calibration Report"
    assert loaded["final_status"] in ("Production Grade", "Field Acceptable")


def test_profile_thresholds_drive_status() -> None:
    sinclair = thresholds_from_profile({"isolation_threshold_db": 80, "insertion_loss_threshold_db": 1.0, "notch_threshold_db": 75})
    assert evaluate_isolation(72, sinclair).status == "ROUGE"
    assert evaluate_insertion_loss(1.2, sinclair).status == "JAUNE"
    frequencies, s21 = make_notch(depth=-72.0)
    notch = analyze_notch(frequencies, s21, sinclair)
    result = final_validation(notch, notch, 72, 72, 1.2, 1.2, True, DriftTracker().result(), True, sinclair)
    assert not result.notch_tx_ok
    assert result.isolation_tx_rx.status == "ROUGE"
    assert result.return_loss is None and result.vswr is None
    assert thresholds_from_profile({}) == Thresholds()


def test_duplexer_point_verdicts() -> None:
    from rf.validation import evaluate_duplexer_point

    spec = Thresholds(notch_depth_db=75, isolation_min_db=75, insertion_loss_good_db=1.5, insertion_loss_warn_db=2.5)
    assert evaluate_duplexer_point("notch", -78, spec).status == "VERT"
    assert evaluate_duplexer_point("notch", -68, spec).status == "JAUNE"
    assert evaluate_duplexer_point("notch", -40, spec).status == "ROUGE"
    assert evaluate_duplexer_point("pass", -0.9, spec).status == "VERT"
    assert evaluate_duplexer_point("isolation", -60, spec).status == "ROUGE"


def test_final_validation_uses_measured_return_loss() -> None:
    frequencies, s21 = make_notch()
    notch = analyze_notch(frequencies, s21)
    result = final_validation(notch, notch, 80, 78, 1.0, 1.1, True, DriftTracker().result(), True, return_loss_db=20.0)
    assert result.return_loss is not None and result.return_loss.status == "VERT"
    assert abs(result.vswr - 1.222) < 0.01


def test_nearest_notch_follows_tuned_cavity_not_deepest() -> None:
    from rf.notch_detector import NotchMeasurement, nearest_notch

    # Cas reel du cote HIGH: creux le plus profond a 437,2 (cavite pas encore reglee), cible 442,2.
    notches = [
        NotchMeasurement(437.2, -45.4, 26),
        NotchMeasurement(442.3, -44.4, 42),
        NotchMeasurement(441.4, -41.9, 39),
        NotchMeasurement(442.0, -3.0, 41),  # petite ondulation: ignoree
    ]
    assert nearest_notch(notches, 442.2).frequency_mhz == 442.3
