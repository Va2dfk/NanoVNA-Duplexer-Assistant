from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SweepTrendSample:
    notch_mhz: float
    depth_db: float
    insertion_loss_db: float
    noise_db: float


@dataclass(frozen=True)
class TrendResult:
    direction: str
    notch_shift_khz_per_sweep: float
    depth_improvement_db: float
    insertion_loss_change_db: float
    stability_db: float
    message: str


class TrendDetector:
    def __init__(self, max_samples: int = 5) -> None:
        self.max_samples = max_samples
        self.samples: list[SweepTrendSample] = []

    def add_sample(self, sample: SweepTrendSample, target_mhz: float) -> TrendResult:
        self.samples.append(sample)
        self.samples = self.samples[-self.max_samples :]
        return self.analyze(target_mhz)

    def analyze(self, target_mhz: float) -> TrendResult:
        if len(self.samples) < 2:
            return TrendResult("stable", 0.0, 0.0, 0.0, 0.0, "Pas assez d'historique pour predire le sens.")

        first = self.samples[0]
        last = self.samples[-1]
        first_error = abs((first.notch_mhz - target_mhz) * 1000.0)
        last_error = abs((last.notch_mhz - target_mhz) * 1000.0)
        sweeps = max(len(self.samples) - 1, 1)
        shift = (last.notch_mhz - first.notch_mhz) * 1000.0 / sweeps
        depth_improvement = abs(last.depth_db) - abs(first.depth_db)
        insertion_change = last.insertion_loss_db - first.insertion_loss_db
        stability = max(sample.noise_db for sample in self.samples)

        if last_error <= 2.0:
            direction = "presque parfait"
            message = "Presque parfait."
        elif last_error < first_error:
            direction = "bon sens"
            message = "Tu vas dans le bon sens."
        elif last_error > first_error + 1.0:
            direction = "mauvais sens"
            message = "Tu t'eloignes."
        else:
            direction = "stable"
            message = "Le notch bouge peu."

        if abs(shift) > 8.0:
            direction = "trop rapide"
            message = "Ajustement trop rapide."

        return TrendResult(direction, shift, depth_improvement, insertion_change, stability, message)

