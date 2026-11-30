from __future__ import annotations

from rf.coupling_advisor import analyze_coupling
from rf.validation import NotchAnalysis


def notch(depth: float, width: float) -> NotchAnalysis:
    return NotchAnalysis(
        frequency_mhz=442.2,
        depth_db=depth,
        width_khz=width,
        symmetry=0.1,
        q_factor=20_000,
        possible_false_notch=False,
        parasite_count=0,
        alerts=[],
    )


def test_wide_notch_low_loss_medium_isolation() -> None:
    advice = analyze_coupling(notch(-62, 35), isolation_db=62, insertion_loss_db=1.0)
    assert advice.coupling_state == "fort"
    assert "reduire" in advice.suggestion


def test_deep_narrow_high_loss() -> None:
    advice = analyze_coupling(notch(-85, 8), isolation_db=88, insertion_loss_db=3.0)
    assert advice.coupling_state == "faible"
    assert "augmenter" in advice.suggestion


def test_low_loss_poor_isolation() -> None:
    advice = analyze_coupling(notch(-50, 20), isolation_db=55, insertion_loss_db=0.8)
    assert advice.coupling_state == "suspect"
    assert "ouvert" in advice.diagnostic


def test_excellent_isolation_high_loss() -> None:
    advice = analyze_coupling(notch(-88, 20), isolation_db=90, insertion_loss_db=3.2)
    assert advice.coupling_state == "suspect"
    assert "agressif" in advice.diagnostic


def test_balanced_coupling() -> None:
    advice = analyze_coupling(notch(-72, 22), isolation_db=76, insertion_loss_db=1.2)
    assert advice.coupling_state == "equilibre"
    assert advice.coupling_balance_score >= 70
