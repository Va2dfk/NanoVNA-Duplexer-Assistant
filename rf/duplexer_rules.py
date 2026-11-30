from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TuningResult:
    offset_khz: float
    status: str
    message: str
    color: str


GREEN_LIMIT_KHZ = 2.0
YELLOW_LIMIT_KHZ = 15.0

# Seuils de validation par defaut, remplaces par ceux du profil duplexer choisi.
NOTCH_DEPTH_MIN_DB = 60.0
ISOLATION_MIN_DB = 60.0
ISOLATION_ACCEPTABLE_MARGIN_DB = 10.0  # [min, min + marge) = JAUNE
ISOLATION_EXCELLENT_DB = 85.0
INSERTION_LOSS_MAX_DB = 1.5
INSERTION_LOSS_WARN_MARGIN_DB = 1.0  # (max, max + marge] = JAUNE
NOTCH_ACCEPTABLE_MARGIN_DB = 10.0  # coupe dans [seuil - marge, seuil) = JAUNE


def evaluate_notch(target_mhz: float, notch_mhz: float) -> TuningResult:
    offset_khz = (notch_mhz - target_mhz) * 1000.0
    abs_offset = abs(offset_khz)

    if abs_offset <= GREEN_LIMIT_KHZ:
        return TuningResult(
            offset_khz=offset_khz,
            status="VERT",
            message="OK cavite accordee",
            color="#1f9d55",
        )

    message = "notch trop bas" if offset_khz < 0 else "notch trop haut"
    if abs_offset <= YELLOW_LIMIT_KHZ:
        return TuningResult(
            offset_khz=offset_khz,
            status="JAUNE",
            message=message,
            color="#d99000",
        )

    return TuningResult(
        offset_khz=offset_khz,
        status="ROUGE",
        message=message,
        color="#c92a2a",
    )
