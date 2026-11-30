from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from rf.anomaly_detector import AnomalyContext, detect_anomalies
from rf.quality_score import QualityScore, calculate_quality_score
from rf.trend_detector import SweepTrendSample, TrendDetector, TrendResult
from rf.validation import Alert, NotchAnalysis, analyze_notch, estimate_isolation_from_notch


@dataclass(frozen=True)
class AIAdvice:
    diagnostic: str
    explanation: str
    recommendation: str
    score: QualityScore
    trend: TrendResult
    alerts: list[Alert] = field(default_factory=list)


class FeedbackStore:
    def __init__(self, path: Path = Path("data/tuning_feedback.json")) -> None:
        self.path = path
        self.data = {"good": 0, "bad": 0, "notes": [], "noise_sensitivity": 2.0, "false_notch_sensitivity": 1.0}
        self.load()

    def load(self) -> None:
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def record(self, good: bool, note: str) -> None:
        self.data["good" if good else "bad"] += 1
        if note:
            self.data["notes"].append(note)
            self.data["notes"] = self.data["notes"][-50:]
        if not good:
            self.data["noise_sensitivity"] = max(1.0, float(self.data["noise_sensitivity"]) - 0.05)
            self.data["false_notch_sensitivity"] = min(1.5, float(self.data["false_notch_sensitivity"]) + 0.03)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


class AITuningAssistant:
    def __init__(self) -> None:
        self.trend_detector = TrendDetector()
        self.feedback = FeedbackStore()
        self.history: list[AIAdvice] = []

    def analyze(
        self,
        frequencies_mhz: np.ndarray,
        s21_db: np.ndarray,
        target_mhz: float,
        insertion_loss_db: float,
        calibration_confirmed: bool,
        interaction_ok: bool,
    ) -> AIAdvice:
        notch = analyze_notch(frequencies_mhz, s21_db)
        noise_db = estimate_noise(s21_db)
        isolation_db = estimate_isolation_from_notch(notch.depth_db)
        trend = self.trend_detector.add_sample(
            SweepTrendSample(notch.frequency_mhz, notch.depth_db, insertion_loss_db, noise_db),
            target_mhz,
        )
        context = AnomalyContext(insertion_loss_db, isolation_db, noise_db, calibration_confirmed, interaction_ok)
        alerts = detect_anomalies(notch, context)
        score = calculate_quality_score(target_mhz, notch, isolation_db, insertion_loss_db, trend, calibration_confirmed, interaction_ok)
        diagnostic = diagnose(target_mhz, notch, insertion_loss_db, noise_db, calibration_confirmed, interaction_ok)
        recommendation = recommend(target_mhz, notch, insertion_loss_db, trend, calibration_confirmed, interaction_ok, noise_db)
        explanation = explain_decision(target_mhz, notch, trend)
        advice = AIAdvice(diagnostic, explanation, recommendation, score, trend, alerts)
        self.history.append(advice)
        self.history = self.history[-20:]
        return advice

    def record_feedback(self, good: bool, note: str) -> None:
        self.feedback.record(good, note)


def estimate_noise(s21_db: np.ndarray) -> float:
    if s21_db.size < 5:
        return 0.0
    diff = np.diff(s21_db)
    return float(np.nanmedian(np.abs(diff - np.nanmedian(diff))) * 1.4826)


def diagnose(target_mhz: float, notch: NotchAnalysis, insertion_loss_db: float, noise_db: float, calibration_confirmed: bool, interaction_ok: bool) -> str:
    offset_khz = (notch.frequency_mhz - target_mhz) * 1000.0
    if noise_db > 2.0:
        return "Mesure trop bruitee"
    if not calibration_confirmed:
        return "Possible mauvais cable ou calibration"
    if not interaction_ok:
        return "Possible interaction entre cavites"
    if insertion_loss_db > 2.5:
        return "Insertion loss trop elevee"
    if notch.possible_false_notch:
        return "Possible faux notch"
    if abs(offset_khz) > 2.0 and abs(notch.depth_db) >= 60.0:
        return "Notch assez profond mais decentre"
    if abs(offset_khz) <= 2.0 and abs(notch.depth_db) < 60.0:
        return "Notch centre mais pas assez profond"
    if offset_khz > 2.0:
        return "Notch trop haut"
    if offset_khz < -2.0:
        return "Notch trop bas"
    return "Duplexer probablement pret"


def recommend(target_mhz: float, notch: NotchAnalysis, insertion_loss_db: float, trend: TrendResult, calibration_confirmed: bool, interaction_ok: bool, noise_db: float) -> str:
    offset_khz = (notch.frequency_mhz - target_mhz) * 1000.0
    if not calibration_confirmed:
        return "Refaire calibration NanoVNA"
    if noise_db > 2.0:
        return "Verifier les cables/adaptateurs"
    if not interaction_ok:
        return "Revenir verifier cavite 1"
    if insertion_loss_db > 2.5:
        return "Verifier le couplage et reduire la perte passante"
    if trend.direction == "bon sens":
        return "Continuer dans le meme sens"
    if trend.direction == "mauvais sens":
        return "Inverser le sens"
    if trend.direction == "trop rapide":
        return "Faire un ajustement tres fin"
    if abs(offset_khz) < 5.0:
        return "Reduire le span pour meilleur zoom"
    return "Augmenter le nombre de points"


def explain_decision(target_mhz: float, notch: NotchAnalysis, trend: TrendResult) -> str:
    offset_khz = (notch.frequency_mhz - target_mhz) * 1000.0
    side = "sous" if offset_khz < 0 else "au-dessus de"
    return (
        f"Le notch est a {notch.frequency_mhz:.6f} MHz, soit {abs(offset_khz):.1f} kHz {side} la cible. "
        f"{trend.message} Profondeur {notch.depth_db:.1f} dB, largeur {notch.width_khz:.1f} kHz."
    )

