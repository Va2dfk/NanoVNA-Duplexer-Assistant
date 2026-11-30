from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

import numpy as np

from rf import duplexer_rules as rules
from rf.notch_detector import NotchMeasurement, detect_deepest_notch, detect_local_notches


@dataclass(frozen=True)
class Thresholds:
    notch_depth_db: float = rules.NOTCH_DEPTH_MIN_DB
    isolation_min_db: float = rules.ISOLATION_MIN_DB
    insertion_loss_good_db: float = rules.INSERTION_LOSS_MAX_DB
    insertion_loss_warn_db: float = rules.INSERTION_LOSS_MAX_DB + rules.INSERTION_LOSS_WARN_MARGIN_DB
    notch_min_width_khz: float = 10.0
    notch_max_symmetry_error: float = 0.45
    drift_stable_khz: float = 1.0
    drift_watch_khz: float = 3.0


@dataclass(frozen=True)
class StatusValue:
    value: float
    status: str
    message: str


@dataclass(frozen=True)
class Alert:
    level: str
    message: str


@dataclass(frozen=True)
class NotchAnalysis:
    frequency_mhz: float
    depth_db: float
    width_khz: float
    symmetry: float
    q_factor: float
    possible_false_notch: bool
    parasite_count: int
    alerts: list[Alert] = field(default_factory=list)


@dataclass(frozen=True)
class DriftResult:
    total_khz: float
    per_minute_khz: float
    status: str


@dataclass(frozen=True)
class CavityResult:
    cavity: int
    notch_mhz: float
    depth_db: float
    timestamp: str


@dataclass(frozen=True)
class InteractionResult:
    ok: bool
    alerts: list[Alert]


@dataclass(frozen=True)
class FinalValidation:
    notch_tx_ok: bool
    notch_rx_ok: bool
    isolation_tx_rx: StatusValue
    isolation_rx_tx: StatusValue
    insertion_loss_tx: StatusValue
    insertion_loss_rx: StatusValue
    return_loss: StatusValue | None
    vswr: float | None
    interaction_ok: bool
    drift: DriftResult
    calibration_confirmed: bool
    final_status: str
    alerts: list[Alert]
    readiness_score: int = 0
    readiness_level: str = "Rework Required"


class CavityMemory:
    def __init__(self, drift_limit_khz: float = 2.0) -> None:
        self.drift_limit_khz = drift_limit_khz
        self.results: dict[int, CavityResult] = {}

    def validate(self, cavity: int, notch: NotchMeasurement) -> InteractionResult:
        alerts: list[Alert] = []
        for existing_id, existing in self.results.items():
            if existing_id == cavity:
                continue
            drift_khz = abs((notch.frequency_mhz - existing.notch_mhz) * 1000.0)
            if drift_khz > self.drift_limit_khz:
                alerts.append(Alert("warning", f"Interaction detectee - revalider cavite {existing_id}"))

        self.results[cavity] = CavityResult(
            cavity=cavity,
            notch_mhz=notch.frequency_mhz,
            depth_db=notch.depth_db,
            timestamp=datetime.now().isoformat(timespec="seconds"),
        )
        return InteractionResult(ok=not alerts, alerts=alerts)


class DriftTracker:
    def __init__(self, thresholds: Thresholds | None = None) -> None:
        self.thresholds = thresholds or Thresholds()
        self.samples: list[tuple[float, float]] = []

    def reset(self) -> None:
        self.samples.clear()

    def add_sample(self, elapsed_seconds: float, notch_mhz: float) -> DriftResult:
        self.samples.append((elapsed_seconds, notch_mhz))
        return self.result()

    def result(self) -> DriftResult:
        if len(self.samples) < 2:
            return DriftResult(0.0, 0.0, "stable")
        first_t, first_f = self.samples[0]
        last_t, last_f = self.samples[-1]
        total_khz = abs((last_f - first_f) * 1000.0)
        minutes = max((last_t - first_t) / 60.0, 1e-9)
        per_minute = total_khz / minutes
        if total_khz <= self.thresholds.drift_stable_khz:
            status = "stable"
        elif total_khz <= self.thresholds.drift_watch_khz:
            status = "a surveiller"
        else:
            status = "instable"
        return DriftResult(total_khz, per_minute, status)


def thresholds_from_profile(profile: dict | None) -> Thresholds:
    profile = profile or {}
    loss_max = float(profile.get("insertion_loss_threshold_db", rules.INSERTION_LOSS_MAX_DB))
    return Thresholds(
        notch_depth_db=float(profile.get("notch_threshold_db", rules.NOTCH_DEPTH_MIN_DB)),
        isolation_min_db=float(profile.get("isolation_threshold_db", rules.ISOLATION_MIN_DB)),
        insertion_loss_good_db=loss_max,
        insertion_loss_warn_db=loss_max + rules.INSERTION_LOSS_WARN_MARGIN_DB,
    )


def evaluate_isolation(value_db: float, thresholds: Thresholds | None = None) -> StatusValue:
    thresholds = thresholds or Thresholds()
    if value_db < thresholds.isolation_min_db:
        return StatusValue(value_db, "ROUGE", "Isolation insuffisante")
    if value_db < thresholds.isolation_min_db + rules.ISOLATION_ACCEPTABLE_MARGIN_DB:
        return StatusValue(value_db, "JAUNE", "Isolation acceptable")
    if value_db < rules.ISOLATION_EXCELLENT_DB:
        return StatusValue(value_db, "VERT", "Isolation tres bonne")
    return StatusValue(value_db, "VERT", "Isolation excellente")


def evaluate_insertion_loss(loss_db: float, thresholds: Thresholds | None = None) -> StatusValue:
    thresholds = thresholds or Thresholds()
    if loss_db <= thresholds.insertion_loss_good_db:
        return StatusValue(loss_db, "VERT", "OK")
    if loss_db <= thresholds.insertion_loss_warn_db:
        return StatusValue(loss_db, "JAUNE", "Cavite possiblement surcouplee")
    return StatusValue(loss_db, "ROUGE", "Perte excessive detectee")


def return_loss_to_vswr(return_loss_db: float) -> float:
    if return_loss_db <= 0:
        return float("inf")
    gamma = 10 ** (-return_loss_db / 20.0)
    if gamma >= 1.0:
        return float("inf")
    return (1.0 + gamma) / (1.0 - gamma)


def evaluate_duplexer_point(role: str, s21_db: float, thresholds: Thresholds | None = None) -> StatusValue:
    """Verdict d'une frequence du duplexer selon son role: "notch" (doit couper), "pass" (doit passer)
    ou "isolation" (entre les ports LOW et HIGH)."""
    thresholds = thresholds or Thresholds()
    attenuation_db = max(0.0, -s21_db)
    if role == "pass":
        return evaluate_insertion_loss(attenuation_db, thresholds)
    if role == "isolation":
        return evaluate_isolation(attenuation_db, thresholds)
    if attenuation_db >= thresholds.notch_depth_db:
        return StatusValue(attenuation_db, "VERT", "Coupe OK")
    if attenuation_db >= thresholds.notch_depth_db - rules.NOTCH_ACCEPTABLE_MARGIN_DB:
        return StatusValue(attenuation_db, "JAUNE", "Coupe insuffisante")
    return StatusValue(attenuation_db, "ROUGE", "Coupe tres insuffisante")


def evaluate_return_loss(return_loss_db: float) -> StatusValue:
    if return_loss_db >= 20.0:
        return StatusValue(return_loss_db, "VERT", "Return loss excellent")
    if return_loss_db >= 15.0:
        return StatusValue(return_loss_db, "JAUNE", "Return loss acceptable")
    if return_loss_db >= 10.0:
        return StatusValue(return_loss_db, "ORANGE", "Return loss temporaire seulement")
    return StatusValue(return_loss_db, "ROUGE", "VSWR/return loss a revalider")


def analyze_notch(frequencies_mhz: np.ndarray, s21_db: np.ndarray, thresholds: Thresholds | None = None) -> NotchAnalysis:
    thresholds = thresholds or Thresholds()
    notch = detect_deepest_notch(frequencies_mhz, s21_db)
    local_notches = detect_local_notches(frequencies_mhz, s21_db, max_notches=8, min_prominence_db=3.0)
    target_level = notch.depth_db + 3.0

    left_idx = notch.index
    while left_idx > 0 and s21_db[left_idx] <= target_level:
        left_idx -= 1
    right_idx = notch.index
    while right_idx < s21_db.size - 1 and s21_db[right_idx] <= target_level:
        right_idx += 1

    width_khz = max((frequencies_mhz[right_idx] - frequencies_mhz[left_idx]) * 1000.0, 0.001)
    left_width = max((frequencies_mhz[notch.index] - frequencies_mhz[left_idx]) * 1000.0, 0.001)
    right_width = max((frequencies_mhz[right_idx] - frequencies_mhz[notch.index]) * 1000.0, 0.001)
    symmetry = abs(left_width - right_width) / max(left_width, right_width)
    q_factor = notch.frequency_mhz / max(width_khz / 1000.0, 1e-9)
    parasite_count = max(len(local_notches) - 1, 0)
    possible_false = notch.depth_db > -15.0 or width_khz <= 0.01

    alerts: list[Alert] = []
    if abs(notch.depth_db) < thresholds.notch_depth_db:
        alerts.append(Alert("warning", "notch trop peu profond"))
    if width_khz < thresholds.notch_min_width_khz:
        alerts.append(Alert("warning", "notch trop etroit"))
    if symmetry > thresholds.notch_max_symmetry_error:
        alerts.append(Alert("warning", "notch asymetrique"))
    if possible_false:
        alerts.append(Alert("critical", "possible faux notch"))
    if parasite_count:
        alerts.append(Alert("info", "resonance parasite detectee"))
    if q_factor > 50_000:
        alerts.append(Alert("warning", "Q anormalement eleve"))

    return NotchAnalysis(
        frequency_mhz=notch.frequency_mhz,
        depth_db=notch.depth_db,
        width_khz=width_khz,
        symmetry=symmetry,
        q_factor=q_factor,
        possible_false_notch=possible_false,
        parasite_count=parasite_count,
        alerts=alerts,
    )


def estimate_insertion_loss(frequencies_mhz: np.ndarray, s21_db: np.ndarray, pass_frequency_mhz: float) -> float:
    window = np.abs(frequencies_mhz - pass_frequency_mhz) <= 0.025
    if not np.any(window):
        index = int(np.argmin(np.abs(frequencies_mhz - pass_frequency_mhz)))
        value = float(s21_db[index])
    else:
        value = float(np.nanmax(s21_db[window]))
    return max(0.0, -value)


def estimate_isolation_from_notch(depth_db: float) -> float:
    return max(0.0, abs(depth_db))


def final_validation(
    notch_tx: NotchAnalysis,
    notch_rx: NotchAnalysis,
    isolation_tx_rx_db: float,
    isolation_rx_tx_db: float,
    insertion_loss_tx_db: float,
    insertion_loss_rx_db: float,
    interaction_ok: bool,
    drift: DriftResult,
    calibration_confirmed: bool,
    thresholds: Thresholds | None = None,
    return_loss_db: float | None = None,
) -> FinalValidation:
    thresholds = thresholds or Thresholds()
    isolation_tx_rx = evaluate_isolation(isolation_tx_rx_db, thresholds)
    isolation_rx_tx = evaluate_isolation(isolation_rx_tx_db, thresholds)
    insertion_tx = evaluate_insertion_loss(insertion_loss_tx_db, thresholds)
    insertion_rx = evaluate_insertion_loss(insertion_loss_rx_db, thresholds)
    # Sans mesure S11, pas de valeur plutot qu'une valeur inventee.
    return_loss = evaluate_return_loss(return_loss_db) if return_loss_db is not None else None
    vswr = return_loss_to_vswr(return_loss_db) if return_loss_db is not None else None
    notch_tx_ok = abs(notch_tx.depth_db) >= thresholds.notch_depth_db
    notch_rx_ok = abs(notch_rx.depth_db) >= thresholds.notch_depth_db
    readiness_score = calculate_readiness_score(
        notch_depth_db=min(abs(notch_tx.depth_db), abs(notch_rx.depth_db)),
        isolation_db=min(isolation_tx_rx_db, isolation_rx_tx_db),
        insertion_loss_db=max(insertion_loss_tx_db, insertion_loss_rx_db),
        drift=drift,
        interaction_ok=interaction_ok,
        calibration_confirmed=calibration_confirmed,
    )
    readiness_level = readiness_level_from_score(readiness_score)

    alerts = [*notch_tx.alerts, *notch_rx.alerts]
    if not calibration_confirmed:
        alerts.append(Alert("warning", "Calibration non confirmee"))
    if not interaction_ok:
        alerts.append(Alert("warning", "Possible interaction entre cavites"))
    if insertion_tx.status == "ROUGE" or insertion_rx.status == "ROUGE":
        alerts.append(Alert("critical", "Perte insertion trop elevee"))
    if isolation_tx_rx.status == "ROUGE" or isolation_rx_tx.status == "ROUGE":
        alerts.append(Alert("critical", "Couplage suspect"))

    status = readiness_level

    return FinalValidation(
        notch_tx_ok=notch_tx_ok,
        notch_rx_ok=notch_rx_ok,
        isolation_tx_rx=isolation_tx_rx,
        isolation_rx_tx=isolation_rx_tx,
        insertion_loss_tx=insertion_tx,
        insertion_loss_rx=insertion_rx,
        return_loss=return_loss,
        vswr=vswr,
        interaction_ok=interaction_ok,
        drift=drift,
        calibration_confirmed=calibration_confirmed,
        final_status=status,
        alerts=alerts,
        readiness_score=readiness_score,
        readiness_level=readiness_level,
    )


def calculate_readiness_score(
    notch_depth_db: float,
    isolation_db: float,
    insertion_loss_db: float,
    drift: DriftResult,
    interaction_ok: bool,
    calibration_confirmed: bool,
) -> int:
    isolation_score = _scaled(isolation_db, 55.0, 85.0)
    insertion_score = 100.0 if insertion_loss_db <= 1.0 else _scaled(3.5 - insertion_loss_db, 0.0, 2.5)
    notch_score = _scaled(notch_depth_db, 45.0, 80.0)
    if drift.status == "stable":
        stability_score = 100.0
    elif drift.status == "a surveiller":
        stability_score = 70.0
    else:
        stability_score = 35.0
    interaction_score = 100.0 if interaction_ok else 55.0
    calibration_score = 100.0 if calibration_confirmed else 55.0
    score = (
        isolation_score * 0.28
        + insertion_score * 0.22
        + notch_score * 0.22
        + stability_score * 0.12
        + interaction_score * 0.08
        + calibration_score * 0.08
    )
    return int(max(0, min(100, round(score))))


def readiness_level_from_score(score: int) -> str:
    if score >= 90:
        return "Production Grade"
    if score >= 75:
        return "Field Acceptable"
    if score >= 55:
        return "Emergency / Temporary"
    return "Rework Required"


def readiness_message(level: str) -> str:
    messages = {
        "Production Grade": "excellent - pret service permanent",
        "Field Acceptable": "utilisable - performances acceptables, optimisation recommandee",
        "Emergency / Temporary": "fonctionnel minimalement - acceptable temporaire ou urgence",
        "Rework Required": "performances insuffisantes - revalidation necessaire",
    }
    return messages.get(level, "performances insuffisantes - revalidation necessaire")


def _scaled(value: float, low: float, high: float) -> float:
    if high == low:
        return 0.0
    return max(0.0, min(100.0, (value - low) / (high - low) * 100.0))


def to_dict(value: object) -> dict:
    return asdict(value)
