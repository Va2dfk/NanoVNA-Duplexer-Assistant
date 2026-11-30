from __future__ import annotations

from dataclasses import dataclass

from rf.validation import Alert, NotchAnalysis


@dataclass(frozen=True)
class AnomalyContext:
    insertion_loss_db: float
    isolation_db: float
    noise_db: float
    calibration_confirmed: bool
    interaction_ok: bool


def detect_anomalies(notch: NotchAnalysis, context: AnomalyContext) -> list[Alert]:
    alerts: list[Alert] = []
    if notch.possible_false_notch:
        alerts.append(Alert("CRITIQUE", "Possible faux notch"))
    if notch.parasite_count:
        alerts.append(Alert("ATTENTION", "Resonance parasite detectee"))
    if context.noise_db > 2.0:
        alerts.append(Alert("ATTENTION", "Mesure trop bruitee"))
    if context.insertion_loss_db > 2.5 and context.isolation_db >= 70.0:
        alerts.append(Alert("ATTENTION", "Isolation bonne mais passband trop attenuee"))
    if context.insertion_loss_db > 2.5:
        alerts.append(Alert("CRITIQUE", "Insertion loss trop elevee"))
    if not context.calibration_confirmed:
        alerts.append(Alert("ATTENTION", "Possible mauvais cable ou calibration"))
    if not context.interaction_ok:
        alerts.append(Alert("ATTENTION", "Possible interaction entre cavites"))
    if notch.symmetry > 0.55:
        alerts.append(Alert("CONSEIL", "Possible surcouplage"))
    return alerts

