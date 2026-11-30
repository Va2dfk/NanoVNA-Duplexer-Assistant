from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class NotchMeasurement:
    frequency_mhz: float
    depth_db: float
    index: int


def detect_deepest_notch(frequencies_mhz: np.ndarray, s21_db: np.ndarray) -> NotchMeasurement:
    if frequencies_mhz.size == 0 or s21_db.size == 0:
        raise ValueError("Sweep data is empty.")
    if frequencies_mhz.shape != s21_db.shape:
        raise ValueError("Frequency and S21 arrays must have the same shape.")

    index = int(np.argmin(s21_db))
    return NotchMeasurement(
        frequency_mhz=float(frequencies_mhz[index]),
        depth_db=float(s21_db[index]),
        index=index,
    )


def nearest_notch(notches: list[NotchMeasurement], target_mhz: float, max_below_deepest_db: float = 20.0) -> NotchMeasurement:
    """Creux le plus proche de la cible, pour suivre la cavite qu'on regle au lieu du creux le plus
    profond. Les petites ondulations (plus de 20 dB au-dessus du creux le plus profond) sont ignorees."""
    deepest_db = min(notch.depth_db for notch in notches)
    real_notches = [notch for notch in notches if notch.depth_db <= deepest_db + max_below_deepest_db]
    return min(real_notches, key=lambda notch: abs(notch.frequency_mhz - target_mhz))


def detect_local_notches(
    frequencies_mhz: np.ndarray,
    s21_db: np.ndarray,
    max_notches: int = 5,
    min_separation_points: int = 3,
    min_prominence_db: float = 2.0,
) -> list[NotchMeasurement]:
    if frequencies_mhz.size == 0 or s21_db.size == 0:
        raise ValueError("Sweep data is empty.")
    if frequencies_mhz.shape != s21_db.shape:
        raise ValueError("Frequency and S21 arrays must have the same shape.")
    if frequencies_mhz.size < 3:
        return [detect_deepest_notch(frequencies_mhz, s21_db)]

    candidates: list[tuple[float, NotchMeasurement]] = []
    for index in range(1, s21_db.size - 1):
        value = float(s21_db[index])
        if value <= float(s21_db[index - 1]) and value <= float(s21_db[index + 1]):
            left_peak = float(np.max(s21_db[max(0, index - min_separation_points) : index + 1]))
            right_peak = float(np.max(s21_db[index : min(s21_db.size, index + min_separation_points + 1)]))
            prominence = min(left_peak - value, right_peak - value)
            if prominence >= min_prominence_db:
                candidates.append(
                    (
                        prominence,
                        NotchMeasurement(
                            frequency_mhz=float(frequencies_mhz[index]),
                            depth_db=value,
                            index=index,
                        ),
                    )
                )

    deepest = detect_deepest_notch(frequencies_mhz, s21_db)
    candidates.append((float("inf"), deepest))

    selected: list[NotchMeasurement] = []
    for _, notch in sorted(candidates, key=lambda item: item[1].depth_db):
        if all(abs(notch.index - existing.index) >= min_separation_points for existing in selected):
            selected.append(notch)
        if len(selected) >= max_notches:
            break
    return selected
