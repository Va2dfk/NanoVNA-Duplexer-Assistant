from __future__ import annotations

from dataclasses import dataclass

from rf.validation import NotchAnalysis


@dataclass(frozen=True)
class CouplingAdvice:
    coupling_state: str
    diagnostic: str
    suggestion: str
    explanation: str
    coupling_balance_score: int


def analyze_coupling(notch: NotchAnalysis, isolation_db: float, insertion_loss_db: float) -> CouplingAdvice:
    depth = abs(notch.depth_db)
    wide_notch = notch.width_khz >= 30.0
    narrow_notch = notch.width_khz <= 12.0
    low_loss = insertion_loss_db <= 1.5
    high_loss = insertion_loss_db > 2.5
    medium_isolation = 55.0 <= isolation_db < 70.0
    weak_isolation = isolation_db < 60.0
    excellent_isolation = isolation_db >= 85.0
    very_deep = depth >= 80.0

    if wide_notch and low_loss and medium_isolation:
        return CouplingAdvice(
            coupling_state="fort",
            diagnostic="couplage probablement trop fort",
            suggestion="reduire legerement le couplage",
            explanation="Trop de couplage peut reduire la profondeur du notch meme si la perte reste faible.",
            coupling_balance_score=_score(depth, isolation_db, insertion_loss_db, notch.width_khz, penalty=18),
        )

    if very_deep and high_loss and narrow_notch:
        return CouplingAdvice(
            coupling_state="faible",
            diagnostic="couplage possiblement trop faible ou cavite trop selective",
            suggestion="augmenter legerement le couplage ou verifier l'alignement",
            explanation="Un notch tres profond avec une forte perte et une courbe etroite indique souvent un passband trop contraint.",
            coupling_balance_score=_score(depth, isolation_db, insertion_loss_db, notch.width_khz, penalty=22),
        )

    if low_loss and weak_isolation:
        return CouplingAdvice(
            coupling_state="suspect",
            diagnostic="duplexer trop ouvert",
            suggestion="travailler la profondeur du notch avant de valider",
            explanation="La perte d'insertion est excellente, mais l'isolation est insuffisante pour proteger le recepteur.",
            coupling_balance_score=_score(depth, isolation_db, insertion_loss_db, notch.width_khz, penalty=28),
        )

    if excellent_isolation and high_loss:
        return CouplingAdvice(
            coupling_state="suspect",
            diagnostic="reglage trop agressif",
            suggestion="verifier couplage et passband",
            explanation="L'isolation est excellente, mais la perte d'insertion indique que le passband est trop attenue.",
            coupling_balance_score=_score(depth, isolation_db, insertion_loss_db, notch.width_khz, penalty=25),
        )

    return CouplingAdvice(
        coupling_state="equilibre",
        diagnostic="couplage probablement equilibre",
        suggestion="continuer le reglage fin et valider les deux sens TX/RX",
        explanation="Le compromis profondeur notch, isolation et perte d'insertion semble coherent.",
        coupling_balance_score=_score(depth, isolation_db, insertion_loss_db, notch.width_khz),
    )


def _score(depth_db: float, isolation_db: float, insertion_loss_db: float, width_khz: float, penalty: int = 0) -> int:
    depth_score = min(depth_db / 75.0 * 100.0, 100.0)
    isolation_score = min(max((isolation_db - 50.0) / 30.0 * 100.0, 0.0), 100.0)
    loss_score = min(max(100.0 - max(0.0, insertion_loss_db - 1.0) * 35.0, 0.0), 100.0)
    width_score = min(max(100.0 - abs(width_khz - 22.0) * 2.5, 0.0), 100.0)
    score = depth_score * 0.30 + isolation_score * 0.30 + loss_score * 0.25 + width_score * 0.15 - penalty
    return int(max(0, min(100, round(score))))
