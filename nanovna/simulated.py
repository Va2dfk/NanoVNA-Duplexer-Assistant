from __future__ import annotations

import math
import time

import numpy as np

from nanovna.device import VNADevice, VNAInfo


class SimulatedVNA(VNADevice):
    def __init__(self) -> None:
        self._running = False
        self._started_at = time.monotonic()
        self._phase = 0.0
        self.scenario = "duplexer parfait"
        self.calibration_active = False
        self.calibration_error = False
        self.calibration_steps: list[str] = []

    def start(self) -> None:
        self._running = True
        self._started_at = time.monotonic()

    def stop(self) -> None:
        self._running = False

    def sweep_s21(self, center_mhz: float, span_khz: int, points: int = 401) -> tuple[np.ndarray, np.ndarray]:
        half_span_mhz = span_khz / 2000.0
        frequencies_mhz = np.linspace(center_mhz - half_span_mhz, center_mhz + half_span_mhz, points)

        elapsed = time.monotonic() - self._started_at
        drift_khz = 1.0 * math.sin(elapsed * 0.34)
        notch_depth = -72.0
        insertion_loss = -0.8
        parasite = 0.0
        asymmetry = 0.0

        if self.scenario == "notch trop bas":
            drift_khz -= 18.0
        elif self.scenario == "notch trop haut":
            drift_khz += 18.0
        elif self.scenario == "isolation faible":
            notch_depth = -48.0
        elif self.scenario == "insertion loss trop elevee":
            insertion_loss = -3.2
        elif self.scenario == "drift thermique":
            drift_khz += elapsed * 0.45
        elif self.scenario == "interaction cavites":
            drift_khz += 5.0 * math.sin(elapsed * 1.6)
        elif self.scenario == "faux notch":
            notch_depth = -18.0
            parasite = -12.0
        elif self.scenario == "notch trop etroit":
            notch_depth = -70.0
        elif self.scenario == "bon tuning progressif":
            drift_khz += max(0.0, 25.0 - elapsed * 3.0)
        elif self.scenario == "utilisateur mauvais sens":
            drift_khz += 5.0 + elapsed * 2.5
        elif self.scenario == "notch profond mais decentre":
            drift_khz += 22.0
            notch_depth = -75.0
        elif self.scenario == "courbe bruitee":
            notch_depth = -68.0

        notch_center_mhz = center_mhz + drift_khz / 1000.0

        notch_width_mhz = max((span_khz / 1000.0) / 38.0, 0.0025)
        if self.scenario == "notch trop etroit":
            notch_width_mhz *= 0.22
        if self.scenario == "faux notch":
            notch_width_mhz *= 0.35
        if self.scenario == "interaction cavites":
            asymmetry = 0.8
        if self.scenario == "courbe bruitee":
            asymmetry = 0.25

        baseline = insertion_loss - 0.8 * np.cos((frequencies_mhz - center_mhz) / max(half_span_mhz, 0.001) * math.pi)
        left = np.exp(-0.5 * ((frequencies_mhz - notch_center_mhz) / notch_width_mhz) ** 2)
        right_width = notch_width_mhz * (1.0 + asymmetry)
        right = np.exp(-0.5 * ((frequencies_mhz - notch_center_mhz) / right_width) ** 2)
        shape = np.where(frequencies_mhz < notch_center_mhz, left, right)
        notch = notch_depth * shape
        if parasite:
            notch += parasite * np.exp(-0.5 * ((frequencies_mhz - (center_mhz + 0.09)) / (notch_width_mhz * 0.75)) ** 2)
        ripple = 1.5 * np.sin((frequencies_mhz - center_mhz) * 1000.0 / 31.0 + elapsed * 1.8)
        noise = 0.22 * np.sin(np.arange(points) * 0.71 + elapsed * 3.1)
        if self.scenario == "courbe bruitee":
            noise += 2.8 * np.sin(np.arange(points) * 2.17 + elapsed * 11.0)

        s21_db = baseline + notch + ripple + noise
        return frequencies_mhz, s21_db

    def info(self) -> VNAInfo:
        return VNAInfo(
            mode="Simulation",
            firmware="Simulated sweep generator" + (" + calibration" if self.calibration_active else ""),
            port="virtual",
            connected=self._running,
        )

    def start_calibration(self, calibration_type: str, start_hz: int = 0, stop_hz: int = 0, points: int = 0) -> None:
        self.calibration_active = False
        self.calibration_steps = []

    def capture_open(self) -> None:
        self._capture_calibration_step("OPEN")

    def capture_short(self) -> None:
        self._capture_calibration_step("SHORT")

    def capture_load(self) -> None:
        self._capture_calibration_step("LOAD")

    def capture_through(self) -> None:
        self._capture_calibration_step("THROUGH")

    def capture_isolation(self) -> None:
        self._capture_calibration_step("ISOLATION")

    def apply_calibration(self) -> None:
        if self.calibration_error:
            raise RuntimeError("Erreur calibration simulee.")
        self.calibration_active = True

    def save_to_device(self, slot: int) -> None:
        if self.calibration_error:
            raise RuntimeError("Erreur sauvegarde calibration simulee.")

    def recall_calibration(self, slot: int) -> None:
        self.calibration_active = True

    def sweep_s11(self, center_mhz: float, span_khz: int, points: int = 101) -> tuple[np.ndarray, np.ndarray]:
        half_span_mhz = span_khz / 2000.0
        frequencies_mhz = np.linspace(center_mhz - half_span_mhz, center_mhz + half_span_mhz, points)
        # Adaptation typique d'un duplexer bien regle: return loss ~20-24 dB (VSWR ~1.2).
        return frequencies_mhz, -22.0 + 2.0 * np.sin((frequencies_mhz - center_mhz) * 3.0)

    def _capture_calibration_step(self, step: str) -> None:
        if self.calibration_error:
            raise RuntimeError(f"Erreur calibration simulee a l'etape {step}.")
        self.calibration_steps.append(step)
