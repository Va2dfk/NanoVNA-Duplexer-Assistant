from __future__ import annotations

from dataclasses import dataclass

from rf.trend_detector import TrendResult
from rf.validation import NotchAnalysis


@dataclass(frozen=True)
class QualityScore:
    global_score: int
    cavity_score: int
    duplexer_score: int
    alignment_score: int
    depth_score: int
    isolation_score: int
    insertion_loss_score: int
    stability_score: int
    calibration_score: int
    interaction_score: int


def clamp_score(value: float) -> int:
    return int(max(0, min(100, round(value))))


def calculate_quality_score(
    target_mhz: float,
    notch: NotchAnalysis,
    isolation_db: float,
    insertion_loss_db: float,
    trend: TrendResult,
    calibration_confirmed: bool,
    interaction_ok: bool,
) -> QualityScore:
    error_khz = abs((notch.frequency_mhz - target_mhz) * 1000.0)
    alignment = clamp_score(100 - error_khz * 8.0)
    depth = clamp_score(abs(notch.depth_db) / 70.0 * 100.0)
    isolation = clamp_score((isolation_db - 45.0) / 35.0 * 100.0)
    insertion = clamp_score(100 - max(0.0, insertion_loss_db - 0.8) * 35.0)
    stability = clamp_score(100 - trend.stability_db * 18.0)
    calibration = 100 if calibration_confirmed else 45
    interaction = 100 if interaction_ok else 55
    cavity = clamp_score(alignment * 0.45 + depth * 0.35 + stability * 0.20)
    duplexer = clamp_score(isolation * 0.35 + insertion * 0.25 + calibration * 0.20 + interaction * 0.20)
    global_score = clamp_score(cavity * 0.55 + duplexer * 0.45)
    return QualityScore(global_score, cavity, duplexer, alignment, depth, isolation, insertion, stability, calibration, interaction)

